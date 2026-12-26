"""Every DB read/write of guided repair (tech 3, 9). Each function is a
monkeypatch boundary for tests; nothing else in the package touches ``db``
except ``budget`` and ``sentences.l1_prompts``.

Supabase query-builder chains, as in ``routes/dual_translation.py``.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

logger = logging.getLogger(__name__)

SESSION_COLUMNS = (
    "id, submission_id, user_id, l2_language_id, l1_language_id, status, n_sentences, n_flagged, "
    "n_steps, grade_tier, prompt_version, hint_version, settings, closed_early, total_ms, "
    "created_at, finished_at"
)
ITEM_COLUMNS = "*"
SUBMISSION_COLUMNS = "id, user_id, passage_id, l1_language_id, reproduction, created_at"
PASSAGE_COLUMNS = ("id, l2_text, l2_language_id, age_tier, status, source_ref_id, "
                   "sentence_start, sentence_end")
ERROR_COLUMNS = (
    "id, sentence_index, span_reproduction, span_reference, subtype, severity, confidence, "
    "confidence_label, span_source, correction_source, learner_form, corrected_form, "
    "explanation, model_note, explanation_source"
)


class DuplicateCheck(Exception):
    """An event with this (item_id, client_check_id) already exists."""


# ── availability: migrations/dt_guided_self_repair.sql not applied ─────────
# Until the owner applies the migration every insert into dt_repair_session
# fails. The submit hook must then serve today's result without logging an
# error on every submission: the first failure that names a missing repair table
# marks the tables unavailable for MISSING_TABLES_RETRY_S (the hooks and the
# daily-block count skip the DB entirely meanwhile), and is logged ONCE per
# process as a warning. After the pause the tables are probed again, so applying
# the migration needs no restart.
MISSING_TABLES_RETRY_S = 600
_availability = {"unavailable_until": 0.0, "warned": False}


def is_missing_table_error(exc: BaseException) -> bool:
    """PostgREST's answer for a table that does not exist: PGRST205 ("Could not
    find the table 'public.dt_repair_session' in the schema cache") or Postgres
    42P01 ("relation ... does not exist")."""
    text = str(exc)
    if "PGRST205" in text or "42P01" in text:
        return True
    return "dt_repair_" in text and ("does not exist" in text or "Could not find the table" in text)


def tables_available() -> bool:
    return time.monotonic() >= _availability["unavailable_until"]


def note_missing_tables(exc: BaseException) -> None:
    _availability["unavailable_until"] = time.monotonic() + MISSING_TABLES_RETRY_S
    if not _availability["warned"]:
        _availability["warned"] = True
        logger.warning(
            "dt_repair: the guided-repair tables are missing (%s). Is "
            "migrations/dt_guided_self_repair.sql applied? Submissions get today's result view; "
            "retrying every %d s. Logged once per process.", exc, MISSING_TABLES_RETRY_S)
    else:
        logger.debug("dt_repair: repair tables still missing: %s", exc)


def reset_availability() -> None:
    """Tests: forget a recorded missing-tables failure."""
    _availability.update(unavailable_until=0.0, warned=False)
    _drill_kind["warned"] = False


# ── availability: migrations/dt_repair_drill_event.sql not applied ──────────
# Until the owner applies it, dt_repair_event.kind does not allow 'drill_finished' and
# that insert fails with a CHECK violation. The drill must still work: the caller
# answers success with nothing written, and the first such failure is logged once per
# process (not on every drill).
_drill_kind = {"warned": False}


def is_unknown_kind_error(exc: BaseException) -> bool:
    """Postgres 23514 on the ``kind`` CHECK of dt_repair_event (PostgREST: 'new row for
    relation "dt_repair_event" violates check constraint "dt_repair_event_kind_check"')."""
    text = str(exc)
    if "dt_repair_event_kind_check" in text:
        return True
    return "23514" in text and "dt_repair_event" in text


def note_unknown_kind(exc: BaseException) -> None:
    if not _drill_kind["warned"]:
        _drill_kind["warned"] = True
        logger.warning(
            "dt_repair: dt_repair_event does not accept kind 'drill_finished' (%s). Is "
            "migrations/dt_repair_drill_event.sql applied? Drill results are not recorded; "
            "the learner is not affected. Logged once per process.", exc)
    else:
        logger.debug("dt_repair: drill_finished still not accepted: %s", exc)


def _one(resp) -> Optional[dict]:
    data = getattr(resp, "data", None) or []
    return data[0] if data else None


# ── existing tables (read only) ─────────────────────────────────────────────

def get_submission(db, submission_id: int) -> Optional[dict]:
    return _one(db.table("dt_submission")
                .select(SUBMISSION_COLUMNS)
                .eq("id", submission_id).limit(1).execute())


def get_submissions(db, submission_ids) -> dict:
    """{id: submission} in one query."""
    return _by_id(db.table("dt_submission").select(SUBMISSION_COLUMNS), "id", submission_ids)


def get_passage(db, passage_id: int) -> Optional[dict]:
    return _one(db.table("dt_passage").select(PASSAGE_COLUMNS).eq("id", passage_id).limit(1).execute())


def get_passages(db, passage_ids) -> dict:
    """{id: passage} in one query."""
    return _by_id(db.table("dt_passage").select(PASSAGE_COLUMNS), "id", passage_ids)


def _by_id(query, column: str, ids) -> dict:
    ids = sorted(set(ids))
    return {r[column]: r for r in (query.in_(column, ids).execute().data or [])} if ids else {}


def get_error_rows(db, submission_id: int) -> list:
    """dt_error_instance rows with ids and the grading-asset columns. Raises when
    the asset columns are missing (the caller treats that as ineligible)."""
    return (db.table("dt_error_instance").select(ERROR_COLUMNS)
            .eq("submission_id", submission_id).execute()).data or []


def get_error_rows_for(db, submission_ids) -> dict:
    """{submission_id: its error rows} in one query; every id asked for has an entry."""
    out: dict = {sid: [] for sid in submission_ids}
    if out:
        for row in (db.table("dt_error_instance").select("submission_id, " + ERROR_COLUMNS)
                    .in_("submission_id", sorted(out)).execute()).data or []:
            out[row["submission_id"]].append(row)
    return out


# ── dt_repair_session ───────────────────────────────────────────────────────

def get_session(db, session_id: int) -> Optional[dict]:
    return _one(db.table("dt_repair_session").select(SESSION_COLUMNS)
                .eq("id", session_id).limit(1).execute())


def get_session_by_submission(db, submission_id: int) -> Optional[dict]:
    return _one(db.table("dt_repair_session").select(SESSION_COLUMNS)
                .eq("submission_id", submission_id).limit(1).execute())


def update_session(db, session_id: int, fields: dict) -> None:
    db.table("dt_repair_session").update(fields).eq("id", session_id).execute()


def open_sessions(db, user_id: str, limit: int = 20) -> list:
    return (db.table("dt_repair_session").select(SESSION_COLUMNS)
            .eq("user_id", user_id).eq("status", "open")
            .order("created_at").limit(limit).execute()).data or []


# ── dt_repair_item ──────────────────────────────────────────────────────────

def get_item(db, item_id: int) -> Optional[dict]:
    return _one(db.table("dt_repair_item").select(ITEM_COLUMNS).eq("id", item_id).limit(1).execute())


def get_items(db, session_id: int) -> list:
    return (db.table("dt_repair_item").select(ITEM_COLUMNS)
            .eq("session_id", session_id).order("id").execute()).data or []


def update_item(db, item_id: int, fields: dict) -> None:
    db.table("dt_repair_item").update(fields).eq("id", item_id).execute()


def update_items(db, item_ids: list, fields: dict) -> None:
    """The same change to several items, in one query."""
    db.table("dt_repair_item").update(fields).in_("id", item_ids).execute()


def due_candidates(db, user_id: str, l2_language_id: int) -> list:
    """Every queue_status='due' item of (user, L2); the due predicate and the
    ordering are applied in Python (scheduling.is_due / due_order_key)."""
    return (db.table("dt_repair_item").select(ITEM_COLUMNS)
            .eq("user_id", user_id).eq("l2_language_id", l2_language_id)
            .eq("queue_status", "due").execute()).data or []


def expire_items(db, user_id: str, l2_language_id: int, now_iso: str) -> None:
    (db.table("dt_repair_item").update({"queue_status": "expired"})
     .eq("user_id", user_id).eq("l2_language_id", l2_language_id)
     .eq("queue_status", "due").lte("expires_at", now_iso).execute())


def acquire_check_lock(db, item_id: int, now_iso: str, until_iso: str) -> bool:
    """Tech 4.6 step 1: conditional UPDATE; acquired iff a row came back."""
    resp = (db.table("dt_repair_item").update({"check_lock_until": until_iso})
            .eq("id", item_id)
            .or_(f"check_lock_until.is.null,check_lock_until.lt.{now_iso}")
            .execute())
    return bool(getattr(resp, "data", None))


def release_check_lock(db, item_id: int) -> None:
    db.table("dt_repair_item").update({"check_lock_until": None}).eq("id", item_id).execute()


# ── dt_grading_call ─────────────────────────────────────────────────────────

def insert_grading_call(db, row: dict) -> None:
    db.table("dt_grading_call").insert(row).execute()


# ── dt_repair_event ─────────────────────────────────────────────────────────

def insert_event(db, row: dict) -> Optional[dict]:
    try:
        return _one(db.table("dt_repair_event").insert(row).execute())
    except Exception as exc:
        text = str(exc)
        if row.get("client_check_id") and ("23505" in text or "duplicate key" in text.lower()):
            raise DuplicateCheck(text) from exc
        raise


def get_check_event(db, item_id: int, client_check_id: str) -> Optional[dict]:
    return _one(db.table("dt_repair_event").select("*")
                .eq("item_id", item_id).eq("client_check_id", client_check_id)
                .limit(1).execute())


def get_drill_event(db, item_id: int, sitting: int) -> Optional[dict]:
    """The ``drill_finished`` event of this item's sitting, if one was written (one per drill)."""
    return _one(db.table("dt_repair_event").select("*")
                .eq("item_id", item_id).eq("kind", "drill_finished").eq("sitting", sitting)
                .limit(1).execute())


def check_events(db, item_id: int, sitting: int) -> list:
    """This sitting's ``revision_checked`` events of an item, oldest first: the
    learner's checked attempts (text, result, result_detail)."""
    return (db.table("dt_repair_event").select("text, result, result_detail")
            .eq("item_id", item_id).eq("kind", "revision_checked").eq("sitting", sitting)
            .order("id").execute()).data or []


def last_episode_event(db, item_id: int) -> Optional[dict]:
    return _one(db.table("dt_repair_event").select("*")
                .eq("item_id", item_id).eq("kind", "episode_closed")
                .order("id", desc=True).limit(1).execute())
