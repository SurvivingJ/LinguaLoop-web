"""Words the app already rates as known are not taught as new (ADR-093)."""

from types import SimpleNamespace

import pytest

from services import intro_drill, prestudy
from services.practice.new_word_admission import NewWordAdmissionMixin


class _DB:
    """Answers a read with the rows of its table, filtered by ``in_`` / ``eq``."""

    def __init__(self, **tables):
        self.tables = tables

    def table(self, name):
        rows, checks = self.tables.get(name, []), []

        class Q:
            def __getattr__(self, _m):
                return lambda *a, **k: self

            def in_(self, col, vals):
                checks.append((col, set(vals)))
                return self

            def execute(self):
                return SimpleNamespace(data=[r for r in rows if all(r.get(c) in v for c, v in checks)])
        return Q()


def _db(words, rows=(), level=None, ability=None):
    return _DB(
        dim_word_senses=[{'id': i, 'dim_vocabulary': {'frequency_rank': z}} for i, z in words.items()],
        user_vocabulary_knowledge=[
            {'word_test_correct': 0, 'word_test_wrong': 0, 'comprehension_wrong': 0, **r} for r in rows],
        user_calibration_state=[{'ability_zipf': ability}] if ability is not None else [],
        user_study_plans=[{'stated_level': level}])


WORDS = {1: 6.5, 2: 5.0, 3: 4.0, 4: None}


def test_the_prior_decides_for_a_word_without_a_row():
    assert prestudy.rated_known(_db(WORDS, level='hsk4'), 'u', 1, WORDS) == {1}
    assert prestudy.rated_known(_db(WORDS, level='hsk7'), 'u', 1, WORDS) == {1, 2, 3}   # the level sets the bar
    assert prestudy.rated_known(_db(WORDS, level='unsure'), 'u', 1, WORDS) == {1, 2}  # default ability 5.0
    assert prestudy.rated_known(_db(WORDS, ability=6.4), 'u', 1, WORDS) == {1}


@pytest.mark.parametrize('level', ['new', 'hsk1', 'n5', 'a1'])
def test_a_beginner_without_a_measurement_is_not_given_the_default_ability(level):
    assert prestudy.rated_known(_db(WORDS, level=level), 'u', 1, WORDS) == set()
    assert prestudy.rated_known(_db(WORDS, level=level, ability=5.0), 'u', 1, WORDS) == {1, 2}


def test_evidence_about_the_word_beats_the_prior():
    rows = [
        {'sense_id': 1, 'p_known': 0.3, 'word_test_wrong': 1},        # missed on its own
        {'sense_id': 3, 'p_known': 0.9, 'word_test_correct': 2},
    ]
    assert prestudy.rated_known(_db(WORDS, rows), 'u', 1, WORDS) == {2, 3}


def test_missed_comprehension_questions_do_not_outweigh_the_prior():
    """可以 was taught as new because two missed questions happened to contain it."""
    rows = [{'sense_id': 2, 'p_known': 0.35, 'comprehension_wrong': 5}]
    assert 2 in prestudy.rated_known(_db(WORDS, rows), 'u', 1, WORDS)


@pytest.mark.parametrize('table', ['exercise_attempts', 'word_quiz_results'])
def test_a_word_answered_wrong_twice_lately_is_not_known_whatever_its_rating(table):
    db = _db(WORDS, [{'sense_id': 1, 'p_known': 0.95, 'word_test_correct': 6, 'word_test_wrong': 2}])
    assert prestudy.rated_known(db, 'u', 1, [1]) == {1}          # both misses are older than the window
    db.tables[table] = [{'sense_id': 1}]
    assert prestudy.rated_known(db, 'u', 1, [1]) == {1}
    db.tables[table] = [{'sense_id': 1}] * 2
    assert prestudy.rated_known(db, 'u', 1, [1]) == set()


def test_a_failed_read_rates_nothing_as_known():
    class Down:
        def table(self, _n):
            raise RuntimeError('down')
    assert prestudy.rated_known(Down(), 'u', 1, [1]) == set()


def test_known_waiting_words_hold_no_place_in_the_quota(monkeypatch):
    monkeypatch.setattr(prestudy, 'rated_known', lambda db, u, lang, ids: {7, 8} & set(ids))
    monkeypatch.setattr('services.optional_rpc.call_bundle', lambda *a: {
        'governor': None, 'ladder': {'unstarted': 3, 'started_today': 0, 'unstarted_sense_ids': [7, 8, 9]}})
    svc = NewWordAdmissionMixin()
    svc.db = _DB(user_study_plans=[{'new_words_per_day': 5, 'timezone': 'UTC'}])
    state = svc._new_word_state('u', 1)
    assert state['unstarted'] == 1 and state['unstarted_sense_ids'] == [9]


def test_known_words_are_neither_drilled_nor_routed_into_the_drill(monkeypatch):
    monkeypatch.setattr(prestudy, 'rated_known', lambda db, u, lang, ids: {1} & set(ids))
    rows = [{'sense_id': i, 'intro_stage': 1, 'intro_history': [], 'created_at': str(i)} for i in (1, 2)]
    monkeypatch.setattr(intro_drill, '_today', lambda *a: None)
    monkeypatch.setattr(intro_drill, 'due_rows', lambda *a: rows)
    monkeypatch.setattr(intro_drill, 'stage1_slots', lambda *a: 5)
    monkeypatch.setattr(intro_drill, 'build_block', lambda db, u, lang, chosen, **k: chosen)
    service = SimpleNamespace(db=None)
    assert [r['sense_id'] for r in intro_drill.block_for_session(service, 'u', 1, 'auto')] == [2]

    monkeypatch.setattr(intro_drill, 'untaught_sense_ids', lambda db, u, ids: [1])
    monkeypatch.setattr(intro_drill, 'drillable_sense_ids', lambda db, u, ids: {1})
    monkeypatch.setattr(intro_drill, '_untaught_room', lambda *a: 5)
    payload = {'items': [{'sense_id': 1}]}
    assert intro_drill.route_untaught(service, 'u', 1, payload) == {'admitted': [], 'deferred': []}
    assert payload['items'] == [{'sense_id': 1}]           # still practised as an ordinary exercise


def test_a_rating_the_caller_just_wrote_stands_in_for_the_stored_one():
    """Frequency inference may be raising the stored rating while the cards are made."""
    db = _db(WORDS, [{'sense_id': 3, 'p_known': 0.85, 'comprehension_wrong': 1, 'word_test_correct': 1}])
    assert prestudy.rated_known(db, 'u', 1, [3]) == {3}
    assert prestudy.rated_known(db, 'u', 1, [3], p_known={3: 0.4}) == set()
