"""The transactional writes of a Dual Translation submission (ADR-061).

``migrations/dt_transactional_save.sql`` adds two RPCs: ``dt_save_graded_submission`` (the
reproduction, the dt_error_instance rows and the dt_grade in one transaction, serialised per
submission by an advisory lock) and ``dt_save_repair_session`` (a repair session with its items
in one transaction, same lock idea). This module calls them and reports "not deployed" so the
callers can keep the old statement-by-statement write until the migration is applied.

Only a *missing function* (PostgREST PGRST202) counts as "not deployed". Any other error is a
real failure of the write and is raised: a write that failed inside the transaction left nothing
behind, and silently retrying it a second way could hide that.

``DT_TRANSACTIONAL_SAVE=off`` forces the old path (an emergency switch; default ``auto``).
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

MISSING_RECHECK_S = 600
_missing_until: Dict[str, float] = {}


def enabled() -> bool:
    return os.environ.get('DT_TRANSACTIONAL_SAVE', 'auto').strip().lower() != 'off'


def _is_missing_function(exc: BaseException) -> bool:
    text = str(exc)
    return ('PGRST202' in text or 'Could not find the function' in text
            or getattr(exc, 'code', None) == 'PGRST202')


def call(db, name: str, params: Dict[str, Any]) -> Tuple[bool, Optional[dict]]:
    """``(True, result)`` when the RPC ran, ``(False, None)`` when it is not deployed (or is
    switched off). Raises on any other error."""
    if not enabled() or _missing_until.get(name, 0.0) > time.monotonic():
        return False, None
    try:
        data = db.rpc(name, params).execute().data
    except AttributeError:
        return False, None  # a client without .rpc (tests' bare fakes)
    except Exception as exc:
        if _is_missing_function(exc):
            _missing_until[name] = time.monotonic() + MISSING_RECHECK_S
            logger.warning(
                '%s is not deployed: writing the Dual Translation submission statement by '
                'statement (migrations/dt_transactional_save.sql not applied). Retrying in %d s.',
                name, MISSING_RECHECK_S)
            return False, None
        raise
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict):
        raise RuntimeError(f'{name} returned an unusable result: {data!r:.200}')
    return True, data


def reset() -> None:
    """Forget remembered-missing functions (tests)."""
    _missing_until.clear()


def save_graded_submission(db, *, submission_id: int, reproduction: str,
                           idempotency_key: Optional[str], error_rows: list,
                           scores: Any, overall_band: int, diff: Any,
                           grader_trace: Any) -> Optional[bool]:
    """True: saved. False: a grade was already stored (nothing was written; serve the stored
    grade). None: the RPC is not deployed, use the old write."""
    ok, data = call(db, 'dt_save_graded_submission', {
        'p_submission_id': submission_id,
        'p_reproduction': reproduction,
        'p_idempotency_key': idempotency_key,
        'p_errors': error_rows or [],
        'p_scores': scores,
        'p_overall_band': overall_band,
        'p_diff': diff,
        'p_grader_trace': grader_trace,
    })
    if not ok:
        return None
    saved = data.get('saved')
    if not isinstance(saved, bool):
        raise RuntimeError('dt_save_graded_submission returned an unusable result')
    return saved


def save_repair_session(db, session_row: dict, item_rows: list) -> Optional[dict]:
    """The session row (existing or new), its items inserted when it had none. None: the RPC is
    not deployed, use the old write."""
    ok, data = call(db, 'dt_save_repair_session', {'p_session': session_row, 'p_items': item_rows})
    if not ok:
        return None
    session = data.get('session')
    if not isinstance(session, dict) or not isinstance(session.get('id'), int):
        raise RuntimeError('dt_save_repair_session returned an unusable session row')
    return session
