"""The review block serves overdue ladder words (TASK-1379).

Runs the real migrations in a throwaway Postgres; the tables hold only the columns the
functions read. Skipped where no Postgres is installed.
"""

import json

import pytest

from tests._temp_postgres import temp_postgres
from tests.test_ladder_priority import SCHEMA, USER, ZH, _function, _sql

MD5 = """SELECT string_agg(proname || md5(regexp_replace(prosrc, '\\s+', ' ', 'g')), ',' ORDER BY proname)
         FROM pg_proc WHERE proname IN ('get_practice_session', 'ladder_due_exercises',
                                        'practice_due_breakdown');"""
TABLES = ('user_word_ladder', 'exercises', 'exercise_attempts', 'user_flashcards',
          'user_vocabulary_knowledge', 'dim_word_senses')


@pytest.fixture(scope='module')
def pg():
    with temp_postgres('overdue-pg-') as p:
        p.query(SCHEMA)
        p.query("""
            INSERT INTO dim_practice_modes VALUES
                ('maintenance', true, '{"alpha":0,"beta":0,"gamma":0,"delta":1}');
            CREATE TABLE exercise_attempts (user_id uuid, exercise_id uuid, sense_id integer,
                created_at timestamptz DEFAULT now());
            ALTER TABLE user_word_ladder ADD intro_stage integer, ADD intro_due_date date,
                ADD intro_history jsonb DEFAULT '[]';
            -- decayed = p_known 0.5 and evidence_count 1 in these tests
            CREATE FUNCTION bkt_effective_p_known(numeric, timestamptz, numeric, integer)
                RETURNS numeric LANGUAGE sql AS 'SELECT CASE WHEN $4 = 1 THEN $1 - 0.2 ELSE $1 END';""")
        p.query(_function('ladder_mastery_reachable', 'ladder_ring_families'))
        p.query(_function('phase12_get_practice_session', 'ladder_compute_priority'))
        p.query(_function('fsrs_review_day_aest', 'get_practice_session'))
        p.query(_sql('ladder_priority_ring_weakness'))
        before = p.query(MD5)
        p.query(_sql('practice_review_overdue_ladder'))
        after = p.query(MD5)
        assert after != before
        # A second run must refuse: the body is no longer the expected one.
        again = p.query(_sql('practice_review_overdue_ladder'), check=False)
        assert again.returncode != 0 and 'not the body' in again.stderr
        p.query(_sql('practice_review_overdue_ladder_rollback'))
        assert p.query(MD5) == before
        p.query(_sql('practice_review_overdue_ladder'))
        assert p.query(MD5) == after
        yield p


@pytest.fixture
def db(pg):
    pg.query('TRUNCATE ' + ', '.join(TABLES))
    return pg.query


def _word(db, sense, *, days=None, state='active', ring=2, levels=(3, 4), copies=1, conf=None, extra=''):
    due = 'NULL' if days is None else f"date_trunc('day', now()) - interval '{days} days'"
    db(f"""INSERT INTO dim_word_senses VALUES ({sense}, 1);
        INSERT INTO exercises (word_sense_id, language_id, exercise_type, ladder_level)
            SELECT {sense}, 1, 'type_' || lv, lv FROM unnest(ARRAY{list(levels)}) lv, generate_series(1, {copies});
        INSERT INTO user_word_ladder (user_id, sense_id, word_state, current_ring, family_confidence,
                                      review_due_at, active_levels)
            VALUES ({USER}, {sense}, '{state}', {ring}, '{json.dumps(conf or {})}', {due}, ARRAY{ZH});{extra}""")


def _fading(db, sense, levels=(1, 2, 3, 4, 6)):
    db(f"""INSERT INTO exercises (word_sense_id, language_id, exercise_type, ladder_level)
            SELECT {sense}, 1, 'type_' || lv, lv FROM unnest(ARRAY{list(levels)}) lv;
        INSERT INTO user_vocabulary_knowledge VALUES ({USER}, {sense}, 1, 0.5, now(), 1);""")


def _items(db, minutes, mode='maintenance'):
    return json.loads(db(f"SELECT get_practice_session({USER}, 1::smallint, '{mode}', "
                         f"{minutes}::smallint, 0.0, false);"))['items']


def _attempt(db, exercise_id, sense, when='now()'):
    db(f"INSERT INTO exercise_attempts VALUES ({USER}, '{exercise_id}', {sense}, {when});")


def _breakdown(db):
    return json.loads(db(f"SELECT practice_due_breakdown({USER}, 1::smallint, CURRENT_DATE);"))


def test_every_overdue_word_once_longest_waiting_first(db):
    for sense in range(1, 21):
        _word(db, sense, days=sense)
    items = _items(db, 5)                        # 5 min at 45 s = 7 exercises
    assert [i['sense_id'] for i in items] == [20, 19, 18, 17, 16, 15, 14]
    assert {i['mode'] for i in items} == {'maintenance'}


def test_two_exercises_a_word_at_most_and_never_the_same_word_again_as_a_new_word(db):
    for sense in (1, 2, 3):
        _word(db, sense, days=sense, copies=5)
    _fading(db, 50)
    items = _items(db, 60)
    assert [i['sense_id'] for i in items] == [3, 2, 1, 3, 2, 1, 50, 50]
    assert len({i['exercise_id'] for i in items}) == 8
    assert all(i['mode'] == 'maintenance' for i in items)


def test_drill_words_do_not_empty_the_block(db):
    _word(db, 1, state='intro')
    db(f"INSERT INTO user_vocabulary_knowledge VALUES ({USER}, 1, 1, 0.5, now(), 1);")
    _word(db, 2, days=1)
    assert {i['sense_id'] for i in _items(db, 60)} == {2}


def test_a_ladder_word_not_due_yet_is_left_alone_and_a_mastered_one_can_fade(db):
    _word(db, 1, days=-1)
    _word(db, 2, state='mastered')
    db(f"INSERT INTO user_vocabulary_knowledge VALUES ({USER}, 1, 1, 0.5, now(), 1), "
       f"({USER}, 2, 1, 0.5, now(), 1);")
    assert {i['sense_id'] for i in _items(db, 60)} == {2}


def test_an_exercise_never_attempted_comes_first_then_the_weakest_skill(db):
    _word(db, 1, days=3, conf={'meaning_recall': 0.2, 'form_production': 0.4})
    first = _items(db, 1)[0]
    assert first['family'] == 'meaning_recall'
    _attempt(db, first['exercise_id'], 1, "now() - interval '3 days'")
    assert _items(db, 1)[0]['family'] == 'form_production'
    # Everything attempted: still served, so the word does not vanish.
    _attempt(db, _items(db, 1)[0]['exercise_id'], 1, "now() - interval '3 days'")
    assert _items(db, 1)[0]['sense_id'] == 1


def test_exercises_at_the_words_step_come_before_harder_ones(db):
    _word(db, 1, days=3, levels=(9, 1, 4, 6))        # 4 and 9 train the same skill
    order = db(f"""SELECT string_agg(ladder_level::text, ',' ORDER BY pick)
        FROM ladder_due_exercises({USER}, 1::smallint, 9);""").strip()
    assert order == '4,9,1,6'


def test_a_word_answered_today_waits_until_tomorrow(db):
    _word(db, 1, days=3, copies=3)
    _word(db, 2, days=2)
    _attempt(db, _items(db, 1)[0]['exercise_id'], 1)
    assert {i['sense_id'] for i in _items(db, 1)} == {2}
    assert sum(t['words'] for t in _breakdown(db)['ladder']) == 1


@pytest.mark.parametrize('state,ring,marker', [
    ('gated', 2, 'is_gate_marker'), ('pre_mastery', 4, 'is_stress_test_marker')])
def test_a_word_ready_for_its_test_gets_it(db, state, ring, marker):
    _word(db, 1, days=3, state=state, ring=ring)
    items = _items(db, 60)
    assert [bool(i.get(marker)) for i in items] == [False, True, False]
    assert items[1]['mode'] == 'maintenance' and items[1]['sense_id'] == 1


def test_new_words_part_is_unchanged(db):
    _word(db, 1, days=3)
    _word(db, 2, days=9)
    assert [(i['sense_id'], i['mode']) for i in _items(db, 60, 'acquisition')] == [
        (2, 'acquisition'), (2, 'acquisition'), (1, 'acquisition'), (1, 'acquisition')]


def test_breakdown_counts_what_the_session_serves(db):
    for sense in range(1, 6):
        _word(db, sense, days=sense, levels=(3,) if sense < 4 else (4,))
    _word(db, 6, state='intro', extra="UPDATE user_word_ladder SET intro_stage = 2, intro_due_date = CURRENT_DATE WHERE sense_id = 6;")
    _word(db, 7, state='intro', extra="UPDATE user_word_ladder SET intro_stage = 1, intro_due_date = CURRENT_DATE WHERE sense_id = 7;")
    db(f"""INSERT INTO user_flashcards VALUES ({USER}, 1, 1, CURRENT_DATE, 1),
        ({USER}, 60, 1, CURRENT_DATE, 1), ({USER}, 61, 1, CURRENT_DATE + 1, 1);""")
    assert _breakdown(db) == {
        'ladder': [{'ladder_level': 3, 'exercise_type': 'type_3', 'words': 3},
                   {'ladder_level': 4, 'exercise_type': 'type_4', 'words': 2}],
        'flashcards': 1,        # word 1 is already counted as a ladder word
        'drill': 1,             # a brand-new drill word is not a review
    }
    served = [i['exercise_type'] for i in _items(db, 60)][:5]
    assert sorted(served) == ['type_3'] * 3 + ['type_4'] * 2


def test_nothing_due(db):
    assert _breakdown(db) == {'ladder': [], 'flashcards': 0, 'drill': 0}
    assert _items(db, 5) == []


def test_only_the_service_role_may_run_them(pg):
    assert pg.query("""SELECT bool_and(has_function_privilege('service_role', oid, 'EXECUTE')
          AND NOT has_function_privilege('anon', oid, 'EXECUTE')
          AND NOT has_function_privilege('authenticated', oid, 'EXECUTE')) FROM pg_proc
        WHERE proname IN ('ladder_due_exercises', 'practice_due_breakdown', 'get_practice_session');""").strip() == 't'
