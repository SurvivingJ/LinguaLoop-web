"""Local-day boundary resolution (TASK-716 / [[decisions/ADR-022-local-day-boundary]]).

THE SINGLE PLACE the application derives "today" for study-plan purposes.

Before this module, `routes/study_session.py::_today_iso()` and
`services/test_service.py` each computed `datetime.now(timezone.utc).date()`
independently, so the daily load rolled over at UTC midnight — 07:00-09:00
local for the primary ZH/JA audience — while `user_study_plans.timezone` was
collected and never read. Two independent derivations is also how one request
ends up with two different "today"s; ADR-022 requires exactly one helper.

Contract
--------
* ``resolve_zone`` NEVER raises. An unknown, malformed, empty or non-string
  timezone falls back to UTC. This is deliberate: V1 plan validation accepted
  any non-empty string, so garbage is already stored, and a resolver that
  throws would take the whole session down — cf.
  [[decisions/ADR-020-late-symbolic-resolution-must-fail-safe]].
* ``plan_today_iso`` is the call-site helper: it reads the plan timezone for
  (user, language) and returns that learner's local ISO date. A missing plan,
  a DB error, or an unusable timezone all degrade to the UTC date rather than
  failing the request.

The SQL side mirrors this in ``public.resolve_plan_timezone(text)`` and
``public.plan_local_date(uuid, smallint, timestamptz)`` — see
migrations/task716_local_day_boundary.sql. Both sides must agree; the Python
helper is authoritative for route/service code, the SQL helper for RPC bodies
(``record_session_progress``) that have no Python caller.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timezone
from typing import Any, Optional

try:  # Python 3.9+
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - the app targets 3.11
    ZoneInfo = None  # type: ignore[assignment]


logger = logging.getLogger(__name__)

#: Fallback used whenever a plan has no timezone or an unusable one.
DEFAULT_TIMEZONE = "UTC"

_UTC = timezone.utc


def is_valid_timezone(tz_name: Any) -> bool:
    """True when ``tz_name`` names a zone the runtime can actually load.

    Used by ``PUT /api/study-plan`` to reject garbage at the edge. The resolver
    below still fails safe, so this is a usability guard, not a safety one.
    """
    if not isinstance(tz_name, str) or not tz_name.strip():
        return False
    if ZoneInfo is None:  # pragma: no cover
        return tz_name.strip().upper() == "UTC"
    try:
        ZoneInfo(tz_name.strip())
        return True
    except Exception:
        return False


def resolve_zone(tz_name: Any):
    """Return a tzinfo for ``tz_name``, falling back to UTC. Never raises."""
    if not isinstance(tz_name, str) or not tz_name.strip():
        return _UTC
    name = tz_name.strip()
    if ZoneInfo is None:  # pragma: no cover
        return _UTC
    try:
        return ZoneInfo(name)
    except Exception:
        # Invalid IANA name (a typo, a UI-locale string like "es", a raw
        # offset). Log rather than raise — a bad stored string must never take
        # down the daily session.
        logger.warning(
            "Unresolvable plan timezone %r; falling back to %s", name, DEFAULT_TIMEZONE
        )
        return _UTC


def local_date(tz_name: Any, now: Optional[datetime] = None) -> date:
    """The calendar date it is *right now* in ``tz_name`` (UTC on failure)."""
    moment = now or datetime.now(_UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_UTC)
    return moment.astimezone(resolve_zone(tz_name)).date()


def local_day_start_utc(tz_name: Any, now: Optional[datetime] = None) -> datetime:
    """UTC instant of 00:00 on the learner's current local date.

    Falls back to UTC midnight on an unusable zone (``resolve_zone`` never
    raises). Used as the "started today" boundary for the new-word quota
    ([[features/session-budget-settings.tech]]).
    """
    moment = now or datetime.now(_UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_UTC)
    zone = resolve_zone(tz_name)
    local = moment.astimezone(zone)
    # Build local midnight from the wall-clock date, then convert; ZoneInfo
    # resolves the offset for that wall time, so DST days are handled.
    midnight = datetime.combine(local.date(), time.min, tzinfo=zone)
    return midnight.astimezone(_UTC)


def local_today_iso(tz_name: Any, now: Optional[datetime] = None) -> str:
    """ISO ``YYYY-MM-DD`` for the current local date in ``tz_name``."""
    return local_date(tz_name, now).isoformat()


def plan_row(db, user_id: str, language_id: int) -> Optional[dict]:
    """The whole ``user_study_plans`` row for (user, language), or None.

    Memoised per GET request (services.request_cache): one daily-session
    request used to read this row up to six times, one round trip each.
    Raises on a database error (never cached), so each caller keeps its own
    fail-safe handling.
    """
    from services.request_cache import memo

    def _load() -> Optional[dict]:
        resp = (
            db.table("user_study_plans")
            .select("*")
            .eq("user_id", user_id)
            .eq("language_id", language_id)
            .limit(1)
            .execute()
        )
        data = getattr(resp, "data", None)
        return dict(data[0]) if data else None

    row = memo(("plan_row", str(user_id), str(language_id)), _load)
    # A copy, so a caller that edits its row cannot change what the next sees.
    return dict(row) if row is not None else None


def remember_plan_row(user_id: str, language_id: int, row: Optional[dict]) -> None:
    """Seed ``plan_row``'s per-request memo with a row read on a pool thread
    (where the request cache is out of reach). No-op outside a GET request."""
    from services.request_cache import put
    put(("plan_row", str(user_id), str(language_id)), dict(row) if row is not None else None)


def plan_timezone(db, user_id: str, language_id: int) -> str:
    """The learner's configured timezone for (user, language), or ``UTC``.

    Cached per process for ``user_settings_cache.TTL_S``; PUT /api/study-plan
    forgets it. Any failure — no plan row, NULL timezone, network error — yields the UTC
    default. Callers never have to handle an exception from this.
    """
    from services import user_settings_cache
    cached = user_settings_cache.timezone(user_id, language_id)
    if cached:
        return cached
    try:
        row = plan_row(db, user_id, language_id)
    except Exception as exc:
        logger.warning(
            "plan_timezone lookup failed for user=%s lang=%s: %s; using %s",
            user_id, language_id, exc, DEFAULT_TIMEZONE,
        )
        return DEFAULT_TIMEZONE

    if not row:
        return DEFAULT_TIMEZONE
    tz = row.get("timezone")
    # Kept per process for a few minutes (services/user_settings_cache.py):
    # POSTs read it on every call and the request cache only covers GETs.
    user_settings_cache.remember_timezone(user_id, language_id, tz)
    return tz or DEFAULT_TIMEZONE


def plan_today_iso(
    db, user_id: str, language_id: int, now: Optional[datetime] = None
) -> str:
    """Today's ISO date for this learner's plan timezone (ADR-022).

    This is the value that keys ``daily_test_loads (user_id, language_id,
    load_date)``. The uniqueness *shape* is unchanged; its derivation is now
    per-user, which is the risk ADR-022 accepts.
    """
    return local_today_iso(plan_timezone(db, user_id, language_id), now)


def plan_today(
    db, user_id: str, language_id: int, now: Optional[datetime] = None
) -> date:
    """``plan_today_iso`` as a ``date`` (for week-start arithmetic)."""
    return local_date(plan_timezone(db, user_id, language_id), now)


# ---------------------------------------------------------------------------
# FSRS review day (TASK-1211)
# ---------------------------------------------------------------------------
#: THE ONE PYTHON PLACE the flashcard (FSRS) review day's time zone is set.
#: Every FSRS date in the app (``user_flashcards.due_date`` / ``last_review``
#: written, and "due today" read) uses the calendar of this zone, for every
#: learner, independent of the study plan's own ``timezone`` (which governs
#: only plan / day-slot accounting). Owner decision 2026-11-23: "Use
#: Sydney time", i.e. Australia/Sydney (UTC+11 in daylight saving, first Sunday
#: in October to first Sunday in April; UTC+10 otherwise).
#: The SQL mirror is ``public.review_today()`` in
#: migrations/fsrs_review_day_aest.sql; change both together.
REVIEW_TIMEZONE = "Australia/Sydney"


def _utcnow() -> datetime:
    """The current instant (UTC). A seam for tests: the suite has no freezegun."""
    return datetime.now(_UTC)


def review_today(now: Optional[datetime] = None) -> date:
    """Today's date on the FSRS review calendar (``REVIEW_TIMEZONE``).

    No database round trip. Writers stamp this as the review date; readers
    treat ``due_date <= review_today()`` as due.
    """
    return local_date(REVIEW_TIMEZONE, now or _utcnow())


def review_today_iso(now: Optional[datetime] = None) -> str:
    """``review_today`` as ISO ``YYYY-MM-DD``."""
    return review_today(now).isoformat()


def utc_today_iso(now: Optional[datetime] = None) -> str:
    """The pre-ADR-022 behaviour, kept explicit for callers that genuinely
    want a global date (cron sweeps) rather than a learner-local one."""
    return (now or datetime.now(_UTC)).astimezone(_UTC).date().isoformat()
