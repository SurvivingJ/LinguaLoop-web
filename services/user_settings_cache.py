"""Per-process cache of two settings almost every request reads: a learner's
plan timezone and native language.

``services.request_cache`` already shares them within one GET, but a POST
(test submit hooks, daily-load completion, practice attempts, dual
translation) read them again each time: ``mark_daily_test_complete`` alone
read the plan row twice (efficiency review 2026-12-19). Both change only when
the learner edits their settings, and both routes that write them call
``forget``. Anything written some other way (a script, SQL) shows within
``TTL_S``.

Only values that were found are kept: a learner with no plan row or no native
language set is read from the database every time, so the first save shows at
once.
"""

from __future__ import annotations

import threading
import time
from typing import Hashable, Optional

TTL_S = 300
_MAX_ENTRIES = 20000

_values: dict[Hashable, tuple[float, object]] = {}
_lock = threading.Lock()


def _get(key: Hashable):
    now = time.monotonic()
    with _lock:
        hit = _values.get(key)
        if hit is None:
            return None
        if now - hit[0] > TTL_S:
            _values.pop(key, None)
            return None
        return hit[1]


def _put(key: Hashable, value) -> None:
    if value is None:
        return
    with _lock:
        if len(_values) >= _MAX_ENTRIES:
            _values.clear()  # crude, rare: a few thousand reads repopulate it
        _values[key] = (time.monotonic(), value)


def timezone(user_id, language_id) -> Optional[str]:
    return _get(('tz', str(user_id), str(language_id)))


def remember_timezone(user_id, language_id, tz: Optional[str]) -> None:
    _put(('tz', str(user_id), str(language_id)), tz)


def native_language(user_id) -> Optional[int]:
    return _get(('native', str(user_id)))


def remember_native_language(user_id, language_id: Optional[int]) -> None:
    _put(('native', str(user_id)), language_id)


def forget(user_id, language_id=None) -> None:
    """Drop this learner's entries (all languages when ``language_id`` is None)."""
    uid = str(user_id)
    with _lock:
        for key in list(_values):
            if key[1] != uid:
                continue
            if language_id is None or key[0] == 'native' or key[2] == str(language_id):
                _values.pop(key, None)


def clear() -> None:
    with _lock:
        _values.clear()
