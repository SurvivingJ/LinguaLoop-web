"""The day stays inside the minutes the learner chose (ADR-093): one estimate per item
(``stamp_minutes``), tests and their pre-study fitted together (``fit_day``), and the
pre-study block sized by the test it prepares."""

import pytest

from services import prestudy
from services.study_plan_service import _test_time_estimate
from services.study_session import queue as q
from services.study_session.session import intro_review_minutes

MINUTES = {'reading': 6, 'listening': 5, 'pitch_accent': 4, 'flashcards': 0.33, 'dual_translation': 2}


def _tests(*kinds, **extra):
    return [{'id': f't{i}', 'test_type': k, 'slot_type': 'new', **extra} for i, k in enumerate(kinds)]


def _day(tests, targets, plans=None, done=(), repair=0, budget=30):
    queue = q.build_session_queue(tests, targets, list(done), 'u', '2026-12-26')
    queue = q.apply_prestudy(queue, plans or {}, list(done), 'auto')
    if repair:
        queue = q.insert_dt_repair(queue, repair, False)
    queue = q.stamp_minutes(queue, tests, lambda skill, difficulty: MINUTES[skill])
    return q.fit_day(queue, tests, budget)


def _planned(queue):
    return sum(i['minutes_est'] for i in queue if not i.get('is_bonus'))


def _plan(minutes):
    return {'plan_mode': 'full', 'unknown_share': 0.5, 'words': 5, 'minutes_est': minutes}


def _optional(queue):
    return [i['id'] for i in queue if i.get('is_bonus')]


TARGETS = {'practice_maintenance_min': 10, 'practice_acquisition_min': 3,
           'surface_counts': {'flashcards': 1, 'dual_translation': 1}}


def test_a_day_that_fits_is_left_alone():
    out = _day(_tests('reading', 'listening'), TARGETS)
    assert _optional(out) == [] and _planned(out) == pytest.approx(26.33)


def test_prestudy_and_repair_push_out_the_last_test_not_the_plan():
    tests = _tests('listening', 'reading', 'pitch_accent')
    out = _day(tests, TARGETS, plans={'t0': _plan(5)}, repair=4)
    # 15.3 of practice, cards and translation + 3 of repair: 12.7 left for listening (5 + 5)
    assert _optional(out) == ['t1', 't2'] and _planned(out) <= 31
    assert [i['tests_dropped_today'] for i in out if i['kind'] == 'prestudy'] == [2]
    assert out[-1]['deferred_for_time']


def test_a_test_goes_together_with_its_prestudy():
    tests = _tests('listening', 'reading', 'pitch_accent')
    out = _day(tests, TARGETS, plans={'t1': _plan(6)})
    # reading needs 12 with its pre-study; the tone test after it still fits
    assert _optional(out) == ['t1'] and not [i for i in out if i['kind'] == 'prestudy']


def test_a_retry_always_stays_or_else_the_first_test():
    assert _optional(_day(_tests('reading'), TARGETS, budget=5)) == []
    tests = _tests('reading', 'listening')
    assert _optional(_day(tests, TARGETS, budget=5)) == ['t1']
    tests[1]['slot_type'] = 'retry'
    assert _optional(_day(tests, TARGETS, budget=5)) == ['t0']


def test_finishing_work_never_brings_a_deferred_test_back():
    tests = _tests('listening', 'reading', 'pitch_accent')
    plans = {'t0': _plan(5)}
    before = _optional(_day(tests, TARGETS, plans=plans, repair=4))
    learned = {'t0': {**_plan(2), 'plan_mode': 'light'}}          # its words are known now
    after = _optional(_day(tests, TARGETS, plans=learned, repair=4, done=['prestudy_t0']))
    assert set(before) <= set(after)


def test_without_a_plan_nothing_is_dropped():
    tests = _tests('reading', 'listening', 'pitch_accent')
    assert _optional(_day(tests, {}, budget=0)) == []


def test_the_drill_review_chunk_is_one_practice_chunk_at_most():
    assert intro_review_minutes(0, 0) == 0
    assert intro_review_minutes(3, 0) == 2
    assert intro_review_minutes(22, 5) == 10


@pytest.mark.parametrize('test_minutes', [5, 6, 13])
def test_a_prestudy_block_is_no_longer_than_its_test(test_minutes):
    words = prestudy.words_for_block(40, 40, 'full', test_minutes)
    longest = max(test_minutes, prestudy.estimate_minutes(prestudy.MIN_BLOCK_WORDS, 3, 'full'))
    assert words >= prestudy.MIN_BLOCK_WORDS
    assert prestudy.estimate_minutes(words, words, 'full') <= longest
    assert prestudy.words_for_block(2, 2, 'full', test_minutes) == 2


class _NoRows:
    def table(self, _name):
        raise RuntimeError('no database')


def test_a_dictation_is_priced_by_its_length_like_the_sql():
    db = _NoRows()
    assert [_test_time_estimate('dictation', db, d) for d in (None, 1, 3, 9)] == [6, 6, 8, 22]


def test_the_total_reads_every_plan_the_learner_has():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from services.study_plan_settings import daily_minutes_by_language
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.execute.return_value = SimpleNamespace(
        data=[{'language_id': 1, 'daily_minutes': 30}, {'language_id': 3, 'daily_minutes': 45}])
    assert daily_minutes_by_language(db, 'u') == {'1': 30, '3': 45}
    db.table.return_value.select.return_value.eq.assert_called_once_with('user_id', 'u')
