"""Request-path savings from the efficiency review (2026-12-19).

* An empty new-word intake is remembered, so session loads stop re-running it.
* A test submit reports that it marked the daily-load slot.
* The plan timezone and native language are cached per process.
* GET /api/study-session/word-stats returns only the start card's figures.
"""

import types
from concurrent.futures import Future

from services import attempts, day_boundary, user_settings_cache
from services.practice import new_word_admission as nwa
from services.practice_session_service import PracticeSessionService


# ---------------------------------------------------------------------------
# Empty-intake memo
# ---------------------------------------------------------------------------

def _svc(monkeypatch, *, effective=5, unstarted=0, started=0):
    svc = PracticeSessionService.__new__(PracticeSessionService)
    svc.db = object()
    monkeypatch.setattr(svc, 'new_word_state', lambda u, l: {
        'effective': effective, 'unstarted': unstarted, 'started_today': started})
    monkeypatch.setattr(nwa, 'plan_today_iso', lambda db, u, l: '2026-12-19')
    return svc


def test_an_empty_intake_is_not_run_again(monkeypatch):
    svc = _svc(monkeypatch)
    key = ('u1', 1, '2026-12-19', 5, 5)
    nwa._remember_empty_intake(key)
    monkeypatch.setattr(svc, '_nominate_new_words',
                        lambda *a: (_ for _ in ()).throw(AssertionError('intake re-ran')))
    assert svc._admit_daily_new_words('u1', 1, {'admitted': [], 'needs_rebuild': False}) == \
        {'admitted': [], 'needs_rebuild': False}


def test_a_changed_quota_or_new_evidence_runs_intake_again(monkeypatch):
    nwa._remember_empty_intake(('u1', 1, '2026-12-19', 5, 5))
    assert nwa._intake_was_empty(('u1', 1, '2026-12-19', 5, 5))
    assert not nwa._intake_was_empty(('u1', 1, '2026-12-19', 6, 6))   # E changed: another key
    nwa.forget_empty_intake('u1')
    assert not nwa._intake_was_empty(('u1', 1, '2026-12-19', 5, 5))


def test_the_memo_expires(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(nwa.time, 'monotonic', lambda: clock[0])
    nwa._remember_empty_intake(('u1', 1, 'd', 5, 5))
    clock[0] += nwa.INTAKE_EMPTY_TTL_S + 1
    assert not nwa._intake_was_empty(('u1', 1, 'd', 5, 5))


def test_test_submit_forgets_the_memo(monkeypatch):
    nwa._remember_empty_intake(('u1', 1, 'd', 5, 5))
    monkeypatch.setattr(attempts, 'TestService', lambda supabase_admin: types.SimpleNamespace(
        mark_daily_slot_complete_on_submit=lambda u, l, t: True))
    assert attempts.complete_daily_slot(object(), 'u1', 1, 't1') is True
    assert not nwa._intake_was_empty(('u1', 1, 'd', 5, 5))


# ---------------------------------------------------------------------------
# daily_slot_completed
# ---------------------------------------------------------------------------

def _future(value, slot=False):
    f = Future()
    f.set_result(value)
    if slot:
        f.daily_slot = True
    return f


def test_daily_slot_completed_reads_the_slot_future():
    assert attempts.daily_slot_completed([_future(None), _future(True, slot=True)]) is True
    assert attempts.daily_slot_completed([_future(True), _future(False, slot=True)]) is False
    assert attempts.daily_slot_completed([_future(None)]) is False


def test_complete_daily_slot_reports_failure_as_false(monkeypatch):
    def boom(supabase_admin):
        raise RuntimeError('db down')
    monkeypatch.setattr(attempts, 'TestService', boom)
    assert attempts.complete_daily_slot(object(), 'u1', 1, 't1') is False
    assert attempts.complete_daily_slot(object(), None, 1, 't1') is False


# ---------------------------------------------------------------------------
# Per-process settings cache
# ---------------------------------------------------------------------------

def test_plan_timezone_is_read_once_per_ttl(monkeypatch):
    reads = []
    monkeypatch.setattr(day_boundary, 'plan_row',
                        lambda db, u, l: reads.append(u) or {'timezone': 'Asia/Tokyo'})
    assert day_boundary.plan_timezone(None, 'u1', 3) == 'Asia/Tokyo'
    assert day_boundary.plan_timezone(None, 'u1', 3) == 'Asia/Tokyo'
    assert reads == ['u1']
    user_settings_cache.forget('u1', 3)
    day_boundary.plan_timezone(None, 'u1', 3)
    assert reads == ['u1', 'u1']


def test_missing_plan_is_not_cached(monkeypatch):
    reads = []
    monkeypatch.setattr(day_boundary, 'plan_row', lambda db, u, l: reads.append(u) or None)
    assert day_boundary.plan_timezone(None, 'u1', 3) == day_boundary.DEFAULT_TIMEZONE
    day_boundary.plan_timezone(None, 'u1', 3)
    assert len(reads) == 2


def test_cache_entries_expire_and_forget_by_user(monkeypatch):
    clock = [50.0]
    monkeypatch.setattr(user_settings_cache.time, 'monotonic', lambda: clock[0])
    user_settings_cache.remember_timezone('u1', 1, 'UTC')
    user_settings_cache.remember_timezone('u1', 3, 'Asia/Tokyo')
    user_settings_cache.remember_native_language('u1', 2)
    user_settings_cache.forget('u1', 1)
    assert user_settings_cache.timezone('u1', 1) is None
    assert user_settings_cache.timezone('u1', 3) == 'Asia/Tokyo'
    assert user_settings_cache.native_language('u1') is None    # native is dropped with any language
    clock[0] += user_settings_cache.TTL_S + 1
    assert user_settings_cache.timezone('u1', 3) is None


def test_native_language_cached_per_process(monkeypatch):
    from services.vocabulary import gloss_lookup
    reads = []
    monkeypatch.setattr(gloss_lookup, '_read_native_language_id',
                        lambda db, u, **_kw: reads.append(u) or 2)
    assert gloss_lookup.get_user_definition_language_id(None, 'u1') == 2
    assert gloss_lookup.get_user_definition_language_id(None, 'u1') == 2
    assert reads == ['u1']


# ---------------------------------------------------------------------------
# word stats without a session build
# ---------------------------------------------------------------------------

def test_word_stats_only_uses_state_and_minutes_per_word():
    from services.study_session import session
    state = {'level': 'normal', 'governor': {'due_items': 12, 'due_words': 4, 'item_seconds': 30},
             'quota': 6, 'effective': 5, 'started_today': 2, 'unstarted': 10, 'excluded': []}
    practice = types.SimpleNamespace(new_word_state=lambda u, l: state)
    stats = session.word_stats_only('u1', 1, practice_service=practice, mpnw=lambda: 2.0)
    assert stats['reviews_due'] == 4 and stats['review_minutes'] == 6.0
    assert stats['new_words_left'] == 3 and stats['new_words_minutes'] == 6


def test_word_stats_only_without_state_is_none():
    from services.study_session import session
    practice = types.SimpleNamespace(new_word_state=lambda u, l: None)
    assert session.word_stats_only('u1', 1, practice_service=practice, mpnw=lambda: 2.0) is None


def test_due_by_type_reads_one_rpc_and_survives_a_failure():
    from services.study_session import session
    calls = []
    answer = {'ladder': [], 'flashcards': 0, 'drill': 2}

    def rpc(name, params):
        calls.append((name, params))
        return types.SimpleNamespace(execute=lambda: types.SimpleNamespace(data=answer))

    db = types.SimpleNamespace(rpc=rpc)
    assert session.due_by_type(db, 'u1', 3, '2026-12-23') == answer
    assert calls == [('practice_due_breakdown',
                      {'p_user_id': 'u1', 'p_language_id': 3, 'p_date': '2026-12-23'})]
    assert session.due_by_type(types.SimpleNamespace(), 'u1', 3, '2026-12-23') is None
