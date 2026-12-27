"""Call an RPC whose failure only degrades part of a page, or that is worth a second try.

Used where one database function returns several reads at once (the daily
session, the knowledge report, the Knowledge Path). Callers treat None as
"not available this time" and hide or skip that part.

``call_twice`` is for a function that answers in about 100 ms but now and then stalls for seconds (a cold
cache, a lost connection): the first try is cut short and the second usually answers at once.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Dict, Optional

import httpx
from postgrest.exceptions import APIError

logger = logging.getLogger(__name__)

FIRST_TRY_S = 4.0
_STATEMENT_TIMEOUT = '57014'


def call_bundle(db, name: str, params: Dict[str, Any]) -> Optional[dict]:
    """The RPC's jsonb result as a dict, or None (error, or not a dict)."""
    try:
        data = db.rpc(name, params).execute().data
    except Exception as exc:  # network, missing function, SQL error
        logger.warning('%s failed: %s', name, exc)
        return None
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    return data if isinstance(data, dict) else None


@contextmanager
def _time_limit(db, seconds: float):
    """Give this thread's client another request timeout for the block (clients are per thread)."""
    session = db.postgrest.session
    before = session.timeout
    session.timeout = seconds
    try:
        yield
    finally:
        session.timeout = before


def _stalled(exc: Exception) -> bool:
    return (isinstance(exc, httpx.TransportError)
            or isinstance(exc, APIError) and exc.code == _STATEMENT_TIMEOUT)


def call_twice(db, name: str, params: Dict[str, Any], *, second_params: Optional[Dict[str, Any]] = None) -> Any:
    """The RPC's data. A first try that stalls is given up after ``FIRST_TRY_S`` and made once more, with
    ``second_params`` when given. The first may still complete in the database, so the function must be
    safe to call twice. Any other error, and the second try's, is raised."""
    try:
        with _time_limit(db, FIRST_TRY_S):
            return db.rpc(name, params).execute().data
    except Exception as exc:
        if not _stalled(exc):
            raise
        logger.warning('%s stalled, trying again: %s', name, str(exc)[:160] or type(exc).__name__)
    return db.rpc(name, second_params or params).execute().data
