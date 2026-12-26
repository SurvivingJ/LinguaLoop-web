"""Real exercise times, and one new word a day (TASK-1380).

The SQL runs in a throwaway Postgres; skipped where none is installed.
"""

import contextlib
import json
import re

import pytest

from services import intro_drill
from services.practice.session_assembly import _fit_items
from tests._temp_postgres import temp_postgres
from tests.test_ladder_priority import SCHEMA, USER, _function, _sql

BODIES = """SELECT string_agg(proname || md5(regexp_replace(prosrc, '\\s+', ' ', 'g')), ',' ORDER BY proname)
    FROM pg_proc WHERE proname IN ('ladder_due_exercises', 'get_practice_session', 'review_item_seconds',
        'learner_exercise_seconds', 'get_review_ahead_items', 'build_daily_session', 'refresh_new_word_minutes');"""


@contextlib.contextmanager
def session_postgres():
    """A database with the live practice and daily-session functions, built migration by migration."""
    with temp_postgres('speed-pg-') as p:
        p.query(SCHEMA)
        p.query("""
            CREATE TABLE weekly_plan_states (a integer);
            CREATE TABLE user_study_plans (a integer);
            ALTER TABLE dim_languages ADD new_word_minutes_est numeric;
            ALTER TABLE user_word_ladder ADD created_at timestamptz;
            CREATE TABLE exercise_attempts (user_id uuid, exercise_id uuid, sense_id integer,
                exercise_type text, time_taken_ms integer, created_at timestamptz DEFAULT now());
            INSERT INTO dim_exercise_types VALUES ('cloze', 45, NULL), ('reading', 15, NULL), ('rare', 45, NULL);""")

        def load(sql):
            p.query('SET check_function_bodies = off;' + sql)
        load(_function('ladder_mastery_reachable', 'ladder_ring_families'))
        load(_function('phase12_get_practice_session', 'ladder_compute_priority'))
        load(_function('fsrs_review_day_aest', 'get_practice_session'))
        load(_function('exercise_content_drop_column', 'get_review_ahead_items'))
        load(_function('flashcard_block_size_10_build_daily_session', 'build_daily_session'))
        load(_function('new_word_minutes_estimate', 'refresh_new_word_minutes'))
        load(_function('review_governor', 'review_item_seconds'))
        load(_function('record_exercise_attempt', 'record_exercise_attempt'))
        for name in ('ladder_priority_ring_weakness', 'practice_review_overdue_ladder',
                     'ladder_first_answer_each_day'):
            load(_sql(name))
        before = p.query(BODIES)
        load(_sql('learner_exercise_speed'))
        load(_sql('daily_new_word_reserve'))
        after = p.query(BODIES)
        load(_sql('daily_new_word_reserve_rollback'))
        load(_sql('learner_exercise_speed_rollback'))
        assert p.query(BODIES) == before != after
        load(_sql('learner_exercise_speed'))
        load(_sql('daily_new_word_reserve'))
        yield p


@pytest.fixture(scope='module')
def pg():
    with session_postgres() as p:
        yield p


@pytest.fixture
def db(pg):
    pg.query('TRUNCATE exercises, exercise_attempts, user_word_ladder, dim_word_senses;')
    return pg.query


def _answers(db, kind, n, seconds, *, lang=1, days=1):
    db(f"""WITH e AS (INSERT INTO exercises (word_sense_id, language_id, exercise_type)
                VALUES (1, {lang}, '{kind}') RETURNING id)
        INSERT INTO exercise_attempts SELECT {USER}, e.id, 1, '{kind}', {seconds * 1000},
            now() - interval '{days} days' FROM e, generate_series(1, {n});""")


def _seconds(db):
    return json.loads(db(f'SELECT learner_exercise_seconds({USER}, 1::smallint);'))


def _item(db):
    return float(db(f'SELECT review_item_seconds({USER}, 1::smallint);'))


def test_no_answers_yet_uses_the_general_estimates(db):
    assert _seconds(db) == {'cloze': 45, 'reading': 15, 'rare': 45}
    assert _item(db) == 20.0


def test_the_learners_own_times_by_type(db):
    _answers(db, 'cloze', 30, 18)
    _answers(db, 'reading', 30, 4)
    assert _seconds(db) == {'*': 13.0, 'cloze': 19, 'reading': 7, 'rare': 13}
    assert _item(db) == 13.0


def test_only_this_language_recent_and_real_practice_answers_count(db):
    _answers(db, 'cloze', 30, 18, lang=2)
    _answers(db, 'cloze', 30, 18, days=100)
    _answers(db, 'intro_ex_judge', 30, 18)
    _answers(db, 'cloze', 30, 0)
    assert '*' not in _seconds(db)


def test_a_learner_away_from_the_screen_counts_as_two_minutes(db):
    _answers(db, 'cloze', 20, 900)
    assert _item(db) == 122.0


def test_a_five_minute_review_is_filled_at_the_learners_speed(db):
    db("""INSERT INTO dim_practice_modes VALUES ('maintenance', true, '{"alpha":0,"beta":0,"gamma":0,"delta":1}');
        ALTER TABLE user_word_ladder ADD COLUMN IF NOT EXISTS intro_stage integer;
        CREATE OR REPLACE FUNCTION bkt_effective_p_known(numeric, timestamptz, numeric, integer)
            RETURNS numeric LANGUAGE sql AS 'SELECT $1';""")
    _answers(db, 'cloze', 40, 13)
    db(f"""INSERT INTO dim_word_senses SELECT g, 1 FROM generate_series(100, 160) g;
        INSERT INTO exercises (word_sense_id, language_id, exercise_type, ladder_level)
            SELECT g, 1, 'cloze', 3 FROM generate_series(100, 160) g;
        INSERT INTO user_word_ladder (user_id, sense_id, word_state, current_ring, family_confidence,
                                      review_due_at, active_levels)
            SELECT {USER}, g, 'active', 2, '{{}}', now() - interval '2 days', ARRAY[1,2,3,4]
            FROM generate_series(100, 160) g;""")
    items = json.loads(db(f"""SELECT get_practice_session({USER}, 1::smallint, 'maintenance',
        5::smallint, 0.0, false);"""))['items']
    assert len(items) == 20 and {i['expected_seconds'] for i in items} == {15}


def _split(db, *, budget, due, quota=15, started=0, shortfall=0, practice=True, per_word=3.0):
    """The practice split of the real build_daily_session body, on its own."""
    body = db("SELECT prosrc FROM pg_proc WHERE proname = 'build_daily_session';")
    part = re.search(r'    v_new_reserve := .*?    v_a_main  := .*?;\n', body, re.S)[0]
    return [float(x) for x in db(f"""
        CREATE OR REPLACE FUNCTION pg_temp.split() RETURNS text LANGUAGE plpgsql AS $t$ DECLARE
            v_practice_budget numeric := {budget}; v_due_min numeric := {due}; v_new_eff int := {quota};
            v_started_today int := {started}; v_prior_shortfall int := {shortfall};
            v_practice_in boolean := {practice}; v_mpnw numeric := {per_word};
            v_new_reserve numeric; v_r_main numeric; v_s_words int; v_a_main numeric;
        BEGIN {part} RETURN concat_ws(',', v_r_main, v_s_words); END $t$;
        SELECT pg_temp.split();""").strip().split(',')]


@pytest.mark.parametrize('case,want', [
    (dict(budget=6.44, due=12), [3.44, 1]),                   # the owner's day
    (dict(budget=6.44, due=1), [1, 1]),
    (dict(budget=20, due=2), [2, 6]),                         # spare time still goes to more words
    (dict(budget=6.44, due=12, quota=0), [6.44, 0]),          # paused by the backlog, or no quota
    (dict(budget=6.44, due=12, started=1), [6.44, 0]),        # today's word is already started
    (dict(budget=6.44, due=12, shortfall=15), [6.44, 0]),     # no word can be served
    (dict(budget=2, due=12), [2, 0]),                         # a word does not fit
    (dict(budget=6.44, due=12, practice=False), [0, 0]),
])
def test_one_new_word_is_kept_before_reviews(db, case, want):
    assert _split(db, **case) == want


def test_minutes_per_new_word_come_from_real_answers(db):
    db(f"""INSERT INTO dim_word_senses SELECT g, 1 FROM generate_series(1, 10) g;
        INSERT INTO user_word_ladder (user_id, sense_id, created_at)
            SELECT {USER}, g, now() - interval '1 day' FROM generate_series(1, 10) g;
        INSERT INTO exercise_attempts (user_id, sense_id, exercise_type, time_taken_ms, created_at)
            SELECT {USER}, g, 'intro_def_mc', 6000, now() - interval '20 hours'
            FROM generate_series(1, 10) g, generate_series(1, 8);
        SELECT refresh_new_word_minutes();""")
    assert float(db('SELECT new_word_minutes_est FROM dim_languages;')) == 2.0      # 8 answers of 15 s


@pytest.mark.parametrize('minutes,per_word,words', [(3, 3.0, 1), (5, 5.25, 1), (10, 3.0, 3), (1, 3.0, 1)])
def test_a_planned_block_teaches_the_words_it_was_planned_for(minutes, per_word, words):
    assert intro_drill.new_words_for_minutes(minutes, per_word) == words


def test_exercises_beside_the_drill_fit_the_time():
    items = [{'expected_seconds': 30}] * 10
    for minutes, keep_one, kept in ((0, False, 0), (2, False, 4), (10, True, 10), (0.1, True, 1), (-1, False, 0)):
        assert len(_fit_items(items, minutes, keep_one)) == kept, (minutes, keep_one)


def _due(stage, sid, **row):
    return {'sense_id': sid, 'intro_stage': stage, 'intro_history': [{'stage': 1}] if stage > 1 else [], **row}


def _minutes(rows, per_word=3.0):
    return sum(intro_drill.word_minutes(r['intro_stage'], per_word) for r in rows)


def test_a_drill_block_holds_only_what_fits_its_minutes():
    """22 due words were served in a 10-minute block (about 15 minutes)."""
    rows = [_due(2, i) for i in range(22)]
    alone = intro_drill.fit_rows(rows, 'maintenance', 10, 3.0, beside_exercises=False)
    beside = intro_drill.fit_rows(rows, 'maintenance', 10, 3.0, beside_exercises=True)
    assert _minutes(alone) <= 10 and len(alone) == 15
    assert _minutes(beside) <= 10 * 2 / 3 + 0.01 and len(beside) == 10      # a third is left for exercises
    assert alone == rows[:15]                                               # the others stay due, in order
    assert len(intro_drill.fit_rows([_due(1, 1)], 'auto', 1, 3.0, beside_exercises=False)) == 1


def test_new_words_come_before_reviews_in_their_own_block():
    rows = [_due(3, i) for i in range(20)] + [_due(1, 100 + i) for i in range(3)]
    acq = intro_drill.fit_rows(rows, 'acquisition', 10, 3.0, beside_exercises=False)
    assert [r['sense_id'] for r in acq if r['intro_stage'] == 1] == [100, 101, 102]
    assert _minutes(acq) <= 10
    auto = intro_drill.fit_rows(rows, 'auto', 10, 3.0, beside_exercises=False)
    assert [r['sense_id'] for r in auto if r['intro_stage'] == 1] == [100] and _minutes(auto) <= 10


@pytest.mark.parametrize('cap,served', [(None, 15), (1, 1)])
def test_the_cap_reaches_the_drill(monkeypatch, cap, served):
    rows = [{'sense_id': i, 'intro_stage': 1, 'created_at': f'{i:03}', 'intro_history': []} for i in range(37)]
    monkeypatch.setattr(intro_drill, '_today', lambda *a: None)
    monkeypatch.setattr(intro_drill, 'due_rows', lambda *a: rows)
    monkeypatch.setattr(intro_drill, 'stage1_slots', lambda *a: 15)
    monkeypatch.setattr(intro_drill, 'build_block', lambda db, u, l, chosen, **k: chosen)
    monkeypatch.setattr('services.prestudy.rated_known', lambda *a: set())
    service = type('S', (), {'db': None})()
    assert len(intro_drill.block_for_session(service, 'u', 1, 'acquisition', max_new=cap)) == served
