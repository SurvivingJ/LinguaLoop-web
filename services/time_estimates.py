"""Measured time estimates for planned slots (ADR-072).

The arithmetic here is MIRRORED in SQL: ``refresh_measured_time_estimates()`` (migrations/
measured_time_estimates.sql) computes it nightly into ``surface_time_estimates``, which the SQL
``test_time_estimate`` and the Python ``_test_time_estimate`` (services/study_plan_service.py) read. The
planner does not import this module; it is the tested reference that the audit script uses and that
``tests/test_time_estimates.py`` pins the SQL constants against.

Why it exists: the seeds are far off (a flashcard block is budgeted at 7 minutes and takes about 40
seconds; a translation passage at 12 minutes and takes about a minute), and the nightly job that
should replace them has never stored a value. It never covered flashcards or translation at all, and
it needs 30 samples per type in 30 days.

Three rules, each a decision in the ADR:

  * The dedicated test account is NEVER a sample. Its sessions are scripted or developer clicking, not
    learner behaviour (a scripted run reviewed cards at 1 second each). Excluded by user id and by email
    domain, so a second test account is excluded too.
  * A measurement does not replace the seed outright. With few samples it is blended in:
    ``(n * observed + prior_weight * seed) / (n + prior_weight)``; below ``min_samples`` the seed stands.
  * Estimates are a high-ish quantile (p75), not the median: a plan that is a little long is better than
    one the learner cannot finish. Skipped items never produce a sample (they have no ledger row).
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set

#: Email domains that mark a test account (the dedicated account is claude-test@testing-linguadojo.com).
TEST_ACCOUNT_EMAIL_DOMAINS = ('testing-linguadojo.com',)

#: The plannable surfaces. ``units_per_slot`` turns a per-event sample into minutes per budgeted slot:
#: a flashcards slot is one 15-card block, a dual-translation slot is one passage.
SURFACE_SOURCES: Dict[str, Dict[str, Any]] = {
    'flashcards': {'kind': 'flashcard', 'source_table': 'flashcard_review', 'units_per_slot': 10},
    'dual_translation': {'kind': 'dual_translation', 'source_table': 'dt_submission', 'units_per_slot': 1},
}

DEFAULT_QUANTILE = 0.75
# Owner, 2026-12-01: a minimum of 8 samples. Prior weight 3 (my default, pending the owner): the seed is a
# known-bad guess for these two surfaces, so a measurement should outweigh it quickly.
DEFAULT_MIN_SAMPLES = 8
DEFAULT_PRIOR_WEIGHT = 3.0
DEFAULT_FLOOR_MINUTES = 0.25
DEFAULT_MAX_MULTIPLE_OF_SEED = 3.0


# ---------------------------------------------------------------------------
# who is a sample
# ---------------------------------------------------------------------------

def is_test_account(
    user_id: Optional[str],
    email: Optional[str] = None,
    *,
    excluded_ids: Iterable[str] = (),
    domains: Sequence[str] = TEST_ACCOUNT_EMAIL_DOMAINS,
) -> bool:
    """True for the dedicated test account, by id or by email domain."""
    if user_id and str(user_id).lower() in {str(i).lower() for i in excluded_ids}:
        return True
    if email and '@' in email:
        domain = email.rsplit('@', 1)[1].strip().lower()
        return any(domain == d.lower() for d in domains)
    return False


def excluded_ids_from_env(env: Optional[Mapping[str, str]] = None) -> Set[str]:
    """User ids the environment names as test accounts (``TEST_USER_ID``)."""
    env = os.environ if env is None else env
    value = (env.get('TEST_USER_ID') or '').strip().lower()
    return {value} if value else set()


# ---------------------------------------------------------------------------
# samples -> an estimate
# ---------------------------------------------------------------------------

def quantile(values: Sequence[float], q: float) -> Optional[float]:
    """Linear-interpolated quantile (the same definition as SQL ``percentile_cont``)."""
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    pos = max(0.0, min(1.0, q)) * (len(ordered) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def usable_seconds(
    rows: Iterable[Mapping[str, Any]],
    *,
    excluded_ids: Iterable[str] = (),
    email_by_user: Optional[Mapping[str, str]] = None,
    max_seconds: Optional[float] = None,
) -> Dict[str, Any]:
    """Filter ledger-style rows (``user_id``, ``seconds``) down to usable samples.

    Drops: the test account (by id or email domain), non-positive or non-numeric seconds, and anything above
    ``max_seconds`` (an idle tab is not study time; one real repair item recorded over 600,000 seconds).
    Returns ``{'seconds': [...], 'excluded_test_account': n, 'dropped_invalid': n}``.
    """
    excluded = {str(i).lower() for i in excluded_ids}
    emails = {str(k).lower(): v for k, v in (email_by_user or {}).items()}
    kept: List[float] = []
    test_rows = invalid = 0
    for row in rows:
        uid = str(row.get('user_id') or '').lower()
        if is_test_account(uid, emails.get(uid), excluded_ids=excluded):
            test_rows += 1
            continue
        try:
            seconds = float(row.get('seconds'))
        except (TypeError, ValueError):
            invalid += 1
            continue
        if not (seconds > 0) or (max_seconds is not None and seconds > max_seconds):
            invalid += 1
            continue
        kept.append(seconds)
    return {'seconds': kept, 'excluded_test_account': test_rows, 'dropped_invalid': invalid}


@dataclass(frozen=True)
class Estimate:
    """One skill's budgeted minutes per slot and where it came from."""
    minutes: float
    seed_minutes: float
    n: int
    observed_minutes: Optional[float]
    source: str            # 'seed' (too few samples) or 'blended'


def blend(seed: float, observed: float, n: int, prior_weight: float = DEFAULT_PRIOR_WEIGHT) -> float:
    """Shrink a measurement toward the seed by sample size (n=0 -> seed, n >> prior_weight -> observed)."""
    return (n * observed + prior_weight * seed) / (n + prior_weight)


def estimate_minutes(
    seed_minutes: float,
    seconds: Sequence[float],
    *,
    units_per_slot: float = 1.0,
    q: float = DEFAULT_QUANTILE,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    prior_weight: float = DEFAULT_PRIOR_WEIGHT,
    floor_minutes: float = DEFAULT_FLOOR_MINUTES,
    max_multiple_of_seed: float = DEFAULT_MAX_MULTIPLE_OF_SEED,
) -> Estimate:
    """Minutes per budgeted slot, from per-event ``seconds`` samples.

    ``units_per_slot`` is how many events make one slot (15 cards per flashcards block). Fewer than
    ``min_samples`` samples -> the seed, unchanged. Otherwise the ``q`` quantile is blended with the seed and
    clamped to ``[floor_minutes, seed * max_multiple_of_seed]`` so one odd week cannot zero or explode a plan.
    """
    n = len(seconds)
    q_s = quantile(seconds, q)
    observed = None if q_s is None else q_s * units_per_slot / 60.0
    if n < min_samples or observed is None:
        return Estimate(float(seed_minutes), float(seed_minutes), n, observed, 'seed')
    blended = blend(float(seed_minutes), observed, n, prior_weight)
    clamped = max(floor_minutes, min(float(seed_minutes) * max_multiple_of_seed, blended))
    return Estimate(round(clamped, 2), float(seed_minutes), n, round(observed, 3), 'blended')
