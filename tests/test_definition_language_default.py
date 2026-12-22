"""An unset native language means English explanations, not explanations in
the language being learned (2026-11-11)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.vocabulary.gloss_lookup import (
    get_cached_native_language_id, get_user_definition_language_id,
)


def _db(native=None, fail=False):
    db = MagicMock()
    chain = db.table.return_value.select.return_value.eq.return_value.limit.return_value
    if fail:
        chain.execute.side_effect = RuntimeError('down')
    else:
        rows = [] if native is ... else [{'native_language_id': native}]
        chain.execute.return_value = SimpleNamespace(data=rows)
    return db


def test_set_native_language_is_used():
    assert get_user_definition_language_id(_db(3), 'u') == 3


def test_unset_native_language_defaults_to_english():
    assert get_user_definition_language_id(_db(None), 'u') == 2


def test_read_failure_defaults_to_english():
    assert get_user_definition_language_id(_db(fail=True), 'u') == 2


def test_no_users_row_defaults_to_english():
    assert get_user_definition_language_id(_db(...), 'u') == 2


# The shared cached read under it: no default applied, so callers with
# their own fallback (dual translation, particle drill, word queue) keep
# theirs; raise_on_error is dual translation's propagate-the-error rule.

def test_cached_native_language_applies_no_default():
    # Distinct user ids: the read is cached per user, so reusing one id
    # would return the first value for every later assertion.
    assert get_cached_native_language_id(_db(3), 'u-set') == 3
    assert get_cached_native_language_id(_db(None), 'u-unset') is None
    assert get_cached_native_language_id(_db(...), 'u-missing') is None


def test_cached_native_language_swallows_read_failure_by_default():
    assert get_cached_native_language_id(_db(fail=True), 'u') is None


def test_cached_native_language_can_raise_on_read_failure():
    with pytest.raises(RuntimeError, match='down'):
        get_cached_native_language_id(_db(fail=True), 'u', raise_on_error=True)


def test_cached_native_language_reads_users_once():
    db = _db(3)
    assert get_cached_native_language_id(db, 'u') == 3
    assert get_cached_native_language_id(db, 'u') == 3
    assert db.table.call_count == 1
