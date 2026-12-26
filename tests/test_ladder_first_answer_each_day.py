"""The ladder counts the first answer to an exercise on each day (TASK-1381).

Runs the real record_exercise_attempt and ladder_apply_progress in a throwaway Postgres.
A day passes by moving the stored dates back. Skipped where no Postgres is installed.
"""

import json

import pytest

from services.vocabulary_ladder.config import LADDER_LEVELS
from tests._temp_postgres import temp_postgres
from tests.test_ladder_mastery import SCHEMA, USER
from tests.test_ladder_priority import _function, _sql

ACTIVE = [1, 2, 3, 4, 6, 7, 9]


@pytest.fixture(scope='module')
def pg():
    with temp_postgres('firstday-pg-') as p:
        p.query(SCHEMA)
        p.query("""
            ALTER TABLE exercises ADD word_sense_id integer DEFAULT 1, ADD is_active boolean DEFAULT true,
                ADD content_version integer, ADD attempt_count integer, ADD correct_count integer;
            CREATE TABLE dim_exercise_types (type_code text, expected_seconds integer, expected_seconds_p50 numeric);
            CREATE TABLE exercise_attempts (id uuid DEFAULT gen_random_uuid(), user_id uuid, exercise_id uuid,
                user_response jsonb, is_correct boolean, time_taken_ms integer, exercise_type text,
                sense_id integer, is_first_attempt boolean, created_at timestamptz,
                p_known_before numeric, p_known_after numeric);
            CREATE TABLE prestudy_followups (user_id uuid, sense_id integer, completed_at timestamptz);
            CREATE TABLE user_flashcards (id integer, user_id uuid, sense_id integer, stability real,
                difficulty real, due_date date, last_review date, reps integer, lapses integer, state text);
            CREATE TABLE bkt_calls (n serial);
            CREATE FUNCTION update_vocabulary_from_word_test(uuid, integer, boolean, smallint, text)
                RETURNS TABLE (out_sense_id integer, out_p_known_before numeric, out_p_known_after numeric,
                               out_status text) LANGUAGE sql AS
                'INSERT INTO bkt_calls DEFAULT VALUES; SELECT $2, 0.1, 0.2, ''learning''::text';""")
        p.query(_sql('ladder_mastery_reachable_rollback'))
        p.query(_sql('ladder_mastery_reachable'))
        p.query(_function('record_exercise_attempt', 'record_exercise_attempt'))
        p.query(_function('practice_review_overdue_ladder', 'ladder_due_exercises'))
        p.query(_sql('ladder_first_answer_each_day'))
        yield p


@pytest.fixture
def db(pg):
    pg.query(f"""TRUNCATE exercises, exercise_attempts, user_word_ladder, bkt_calls;
        INSERT INTO exercises (exercise_type, ladder_level, language_id) VALUES ('t3', 3, 1), ('t4', 4, 1);
        INSERT INTO user_word_ladder (user_id, sense_id, active_levels, current_ring, review_due_at)
            VALUES ({USER}, 1, ARRAY{ACTIVE}, 2, CURRENT_DATE - 1);""")
    return pg.query


def _answer(db, level, right=True):
    out = json.loads(db(f"""SELECT record_exercise_attempt({USER},
        (SELECT id FROM exercises WHERE ladder_level = {level} LIMIT 1), {right});"""))
    assert not out['warnings'], out['warnings']
    return out


def _next_day(db):
    db("""UPDATE exercise_attempts SET created_at = created_at - interval '1 day';
        UPDATE user_word_ladder SET review_due_at = review_due_at - interval '1 day',
            family_success_dates = COALESCE((
                SELECT jsonb_object_agg(k, (SELECT jsonb_agg(to_jsonb((d::date - 1)::text))
                                            FROM jsonb_array_elements_text(v) d))
                FROM jsonb_each(family_success_dates) e(k, v)), '{}');""")


def test_a_word_with_one_exercise_a_skill_moves_up_over_several_days(db):
    for day in range(1, 7):
        got = [_answer(db, level)['ladder'] for level in (3, 4)][-1]
        if got['gate_pending']:
            break
        _next_day(db)
    assert got['gate_pending'] == 'gate_a' and day == 4


def test_the_knowledge_score_counts_only_the_first_answer_ever(db):
    assert _answer(db, 3)['is_first_attempt'] is True
    _next_day(db)
    again = _answer(db, 3)
    assert again['is_first_attempt'] is False and again['bkt_update'] is None
    assert again['ladder']['family_confidence']['meaning_recall'] > 0.23
    assert db('SELECT count(*) FROM bkt_calls;').strip() == '1'


@pytest.mark.parametrize('first', [True, False])
def test_a_second_try_on_the_same_day_changes_nothing(db, first):
    _answer(db, 3, first)
    row = db('SELECT * FROM user_word_ladder;')
    assert _answer(db, 3, True)['ladder'] == {'skipped': 'retry'}
    assert db('SELECT * FROM user_word_ladder;') == row


def test_an_answer_on_a_later_day_moves_the_review_date(db):
    _answer(db, 3)
    _next_day(db)
    overdue = 'SELECT review_due_at <= now() FROM user_word_ladder;'
    assert db(overdue).strip() == 't'
    _answer(db, 3, False)
    assert db(overdue).strip() == 'f'


def _order(db):
    return db(f"""SELECT string_agg(ladder_level::text, ',' ORDER BY pick)
        FROM ladder_due_exercises({USER}, 1::smallint, 9);""").strip()


def test_a_needed_skill_comes_back_before_an_easier_unseen_exercise(db):
    assert LADDER_LEVELS[1]['family'] == 'form_recognition'
    db("INSERT INTO exercises (exercise_type, ladder_level, language_id) VALUES ('t1', 1, 1);")
    _answer(db, 3)
    _answer(db, 4)
    _next_day(db)
    db("""UPDATE exercise_attempts SET created_at = created_at - interval '1 day' WHERE exercise_type = 't4';""")
    assert _order(db) == '4,3,1'           # equal skills: seen longest ago first
    db("""UPDATE user_word_ladder SET family_confidence = '{"meaning_recall": 0.2, "form_production": 0.4}';""")
    assert _order(db) == '3,4,1'           # else the weakest skill
