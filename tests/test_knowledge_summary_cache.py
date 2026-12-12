"""knowledge_report_summary is cached per (user, language, day, anchors) for a few minutes."""

from datetime import date

import pytest

from services.vocabulary import knowledge_report as kr


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(kr, 'SUMMARY_TTL_S', 180.0)
    kr.reset_summary_cache()
    yield
    kr.reset_summary_cache()


def _counting(monkeypatch, result=lambda n: {'n': n}):
    calls = []

    def fake(db, name, params):
        assert name == kr.SUMMARY_RPC
        calls.append(params)
        return result(len(calls))
    monkeypatch.setattr(kr, 'call_bundle', fake)
    return calls


def test_second_read_is_served_from_cache(monkeypatch):
    calls = _counting(monkeypatch)
    d = date(2026, 12, 12)
    assert kr._cached_summary_rpc(None, 'u1', 1, d, ['a']) == {'n': 1}
    assert kr._cached_summary_rpc(None, 'u1', 1, d, ['a']) == {'n': 1}
    assert len(calls) == 1


def test_key_covers_user_language_day_and_anchors(monkeypatch):
    calls = _counting(monkeypatch)
    d = date(2026, 12, 12)
    kr._cached_summary_rpc(None, 'u1', 1, d, [])
    kr._cached_summary_rpc(None, 'u2', 1, d, [])
    kr._cached_summary_rpc(None, 'u1', 3, d, [])
    kr._cached_summary_rpc(None, 'u1', 1, date(2026, 12, 13), [])
    kr._cached_summary_rpc(None, 'u1', 1, d, ['2026-11-12'])
    assert len(calls) == 5


def test_failures_are_not_cached(monkeypatch):
    calls = _counting(monkeypatch, result=lambda n: None if n == 1 else {'ok': True})
    d = date(2026, 12, 12)
    assert kr._cached_summary_rpc(None, 'u1', 1, d, []) is None
    assert kr._cached_summary_rpc(None, 'u1', 1, d, []) == {'ok': True}
    assert len(calls) == 2


def test_cached_value_cannot_be_mutated_by_caller(monkeypatch):
    _counting(monkeypatch, result=lambda n: {'tracked': {'rows': 3}})
    d = date(2026, 12, 12)
    kr._cached_summary_rpc(None, 'u1', 1, d, [])['tracked']['rows'] = 99
    assert kr._cached_summary_rpc(None, 'u1', 1, d, [])['tracked']['rows'] == 3


def test_ttl_zero_turns_cache_off(monkeypatch):
    monkeypatch.setattr(kr, 'SUMMARY_TTL_S', 0.0)
    kr.reset_summary_cache()
    calls = _counting(monkeypatch)
    d = date(2026, 12, 12)
    kr._cached_summary_rpc(None, 'u1', 1, d, [])
    kr._cached_summary_rpc(None, 'u1', 1, d, [])
    assert len(calls) == 2
