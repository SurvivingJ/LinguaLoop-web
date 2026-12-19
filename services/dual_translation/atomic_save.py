"""The transactional writes of a Dual Translation submission (ADR-061).

``migrations/dt_transactional_save.sql`` adds two RPCs: ``dt_save_graded_submission`` (the
reproduction, the dt_error_instance rows and the dt_grade in one transaction, serialised per
submission by an advisory lock) and ``dt_save_repair_session`` (a repair session with its items
in one transaction, same lock idea). This module is the only way a graded submission and its
repair session are written.

There is no switch and no second write path: **apply the migration before the code that calls
it is deployed.** A missing function fails the request with a message that names the migration
(the grade is then not stored, and the learner's retry grades again), as does any other error.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

MIGRATION = 'migrations/dt_transactional_save.sql'


def call(db, name: str, params: Dict[str, Any]) -> dict:
    """Run one of the save functions and return its JSON result (a dict). Raises on any error."""
    try:
        data = db.rpc(name, params).execute().data
    except Exception as exc:
        text = str(exc)
        if 'PGRST202' in text or 'Could not find the function' in text \
                or getattr(exc, 'code', None) == 'PGRST202':
            raise RuntimeError(f'{name} does not exist in the database: apply {MIGRATION} '
                               f'before deploying this code ({text[:200]})') from exc
        raise
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict):
        raise RuntimeError(f'{name} returned an unusable result: {data!r:.200}')
    return data


def save_graded_submission(db, *, submission_id: int, reproduction: str,
                           idempotency_key: Optional[str], error_rows: list,
                           scores: Any, overall_band: int, diff: Any,
                           grader_trace: Any) -> bool:
    """True: saved. False: a grade was already stored, nothing was written (serve the stored
    grade)."""
    data = call(db, 'dt_save_graded_submission', {
        'p_submission_id': submission_id,
        'p_reproduction': reproduction,
        'p_idempotency_key': idempotency_key,
        'p_errors': error_rows or [],
        'p_scores': scores,
        'p_overall_band': overall_band,
        'p_diff': diff,
        'p_grader_trace': grader_trace,
    })
    saved = data.get('saved')
    if not isinstance(saved, bool):
        raise RuntimeError('dt_save_graded_submission returned an unusable result')
    return saved


def save_repair_session(db, session_row: dict, item_rows: list) -> dict:
    """The session row (existing or new), its items inserted when it had none."""
    data = call(db, 'dt_save_repair_session', {'p_session': session_row, 'p_items': item_rows})
    session = data.get('session')
    if not isinstance(session, dict) or not isinstance(session.get('id'), int):
        raise RuntimeError('dt_save_repair_session returned an unusable session row')
    return session
