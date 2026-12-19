"""get_template_config / get_template_text cache per client for the TTL (efficiency review 2026-12-19)."""

import pytest

from services import prompt_service as ps


class _DB:
    pass


def _counting(monkeypatch, name, value):
    calls = []

    def fetch(db, task, lang):
        calls.append((task, lang))
        if isinstance(value, Exception):
            raise value
        return value
    monkeypatch.setattr(ps, name, fetch)
    return calls


def test_config_is_read_once_per_ttl_and_copied(monkeypatch):
    calls = _counting(monkeypatch, '_fetch_template_config', {'model': 'm', 'template': 't'})
    db = _DB()
    first = ps.get_template_config(db, 'task', 1)
    first['model'] = 'changed by a caller'
    assert ps.get_template_config(db, 'task', 1)['model'] == 'm'
    assert ps.get_template_config(db, 'task', 3)['model'] == 'm'
    assert calls == [('task', 1), ('task', 3)]


def test_text_is_cached_and_errors_are_not(monkeypatch):
    calls = _counting(monkeypatch, '_fetch_active_template_text', RuntimeError('no row'))
    db = _DB()
    with pytest.raises(RuntimeError):
        ps.get_template_text(db, 'task', 1)
    with pytest.raises(RuntimeError):
        ps.get_template_text(db, 'task', 1)
    assert len(calls) == 2


def test_ttl_expiry_and_zero_disables(monkeypatch):
    calls = _counting(monkeypatch, '_fetch_template_config', {'model': 'm'})
    db = _DB()
    clock = [100.0]
    monkeypatch.setattr(ps.time, 'monotonic', lambda: clock[0])
    ps.get_template_config(db, 'task', 1)
    clock[0] += ps.TEMPLATE_CACHE_TTL_SECONDS + 1
    ps.get_template_config(db, 'task', 1)
    monkeypatch.setattr(ps, 'TEMPLATE_CACHE_TTL_SECONDS', 0)
    ps.get_template_config(db, 'task', 1)
    assert len(calls) == 3


def test_test_generation_client_shares_dimension_rows(monkeypatch):
    from unittest.mock import MagicMock
    from services.test_generation import database_client as dc
    reads = []
    client = MagicMock()

    def table(name):
        reads.append(name)
        q = MagicMock()
        q.select.return_value = q
        q.eq.return_value = q
        q.execute.return_value = MagicMock(data=[{'id': 1, 'type_code': 'reading', 'requires_audio': False}])
        return q
    client.table.side_effect = table
    monkeypatch.setattr(dc, 'get_supabase_admin', lambda: client)
    a, b = dc.TestDatabaseClient(), dc.TestDatabaseClient()
    assert a.get_active_test_types() == b.get_active_test_types()
    assert reads == ['dim_test_types']
    b.clear_caches()
    a.get_active_test_types()
    assert reads == ['dim_test_types', 'dim_test_types']
