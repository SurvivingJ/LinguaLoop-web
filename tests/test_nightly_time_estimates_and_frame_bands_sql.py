"""migrations/nightly_time_estimates_and_frame_bands.sql against a throwaway Postgres.

The tables are minimal copies of the live ones. Skipped where no Postgres binaries are installed.
"""

import json
from pathlib import Path

import pytest

from tests._temp_postgres import temp_postgres

MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'
NAME = 'nightly_time_estimates_and_frame_bands'

SCHEMA = """
CREATE TABLE dim_exercise_types (type_code text PRIMARY KEY, expected_seconds_p50 numeric);
CREATE TABLE dim_test_types (id smallint PRIMARY KEY, expected_minutes_p50 numeric(4,1));
CREATE TABLE exercise_attempts (user_id uuid, exercise_type text, time_taken_ms int, created_at timestamptz DEFAULT now());
CREATE TABLE test_attempts (user_id uuid, test_type_id smallint, duration_ms int, created_at timestamptz DEFAULT now());
CREATE FUNCTION is_time_estimate_excluded(u uuid) RETURNS boolean LANGUAGE sql AS $$ SELECT u = '00000000-0000-0000-0000-000000000009' $$;
CREATE TABLE dim_word_senses (id int PRIMARY KEY, sense_rank int NOT NULL);
CREATE TABLE calibration_anchor_pool (word_language_id smallint, definition_language_id smallint, sense_id int,
    vocab_id int, zipf_band smallint, has_embedding boolean NOT NULL);
CREATE TABLE calibration_anchor_blocklist (sense_id int PRIMARY KEY);
INSERT INTO dim_exercise_types VALUES ('cloze', NULL), ('rare', NULL);
INSERT INTO dim_test_types VALUES (1, NULL);
INSERT INTO exercise_attempts SELECT '00000000-0000-0000-0000-000000000001', 'cloze', 12000 FROM generate_series(1, 30);
INSERT INTO exercise_attempts SELECT '00000000-0000-0000-0000-000000000009', 'cloze', 900000 FROM generate_series(1, 90);
INSERT INTO exercise_attempts SELECT '00000000-0000-0000-0000-000000000001', 'rare', 5000 FROM generate_series(1, 29);
INSERT INTO test_attempts SELECT '00000000-0000-0000-0000-000000000001', 1, 100000 FROM generate_series(1, 40);
INSERT INTO dim_word_senses VALUES (1, 1), (2, 1), (3, 2), (4, 1), (5, 1), (6, 1);
-- 3 is a second sense, 4 is blocked, 5 has no embedding, 6 is the same word as 1
INSERT INTO calibration_anchor_pool VALUES (3, 2, 1, 10, 1, true), (3, 2, 2, 11, 4, true), (3, 2, 3, 12, 1, true),
    (3, 2, 4, 13, 1, true), (3, 2, 5, 14, 1, false), (3, 2, 6, 10, 1, true);
INSERT INTO calibration_anchor_blocklist VALUES (4);
"""
OUT_OF_DATE = "UPDATE knowledge_frame_bands_cache SET built_at = '-infinity' WHERE true;"


def _sql(name):
    return (MIGRATIONS / f'{name}.sql').read_text(encoding='utf-8')


@pytest.fixture(scope='module')
def server():
    with temp_postgres('frame-bands-') as pg:
        pg.query(SCHEMA + _sql('db_review_frame_bands_cache'))
        yield pg


@pytest.fixture()
def pg(server):
    server.query(_sql(NAME))
    server.query('DELETE FROM knowledge_frame_bands_cache WHERE true; UPDATE dim_exercise_types SET expected_seconds_p50 = NULL WHERE true;')
    return server


def test_exercise_seconds_are_measured_and_test_minutes_are_left_alone(pg):
    assert json.loads(pg.query('SELECT refresh_practice_time_estimates();'))['exercise_types_updated'] == 1
    assert pg.query('SELECT type_code, expected_seconds_p50::float FROM dim_exercise_types ORDER BY 1;').split() == ['cloze|12', 'rare|']
    assert pg.query('SELECT count(expected_minutes_p50) FROM dim_test_types;').strip() == '0'


def test_the_count_is_the_one_the_old_function_gave(pg):
    new = json.loads(pg.query('SELECT knowledge_frame_bands();'))
    assert new == {'3:2': [1, 0, 0, 1, 0, 0, 0]}
    pg.query(_sql(f'{NAME}_rollback'))
    assert json.loads(pg.query('SELECT knowledge_frame_bands();')) == new


def test_a_pool_change_leads_to_a_new_count(pg):
    pg.query('SELECT knowledge_frame_bands(); INSERT INTO dim_word_senses VALUES (7, 1);'
             'INSERT INTO calibration_anchor_pool VALUES (3, 2, 7, 15, 7, true);')
    assert json.loads(pg.query('SELECT knowledge_frame_bands();'))['3:2'][6] == 1
    pg.query('DELETE FROM calibration_anchor_pool WHERE sense_id = 7; DELETE FROM dim_word_senses WHERE id = 7;')


def _while_the_pool_is_locked(pg):
    holder = pg.popen('BEGIN; LOCK TABLE calibration_anchor_pool; SELECT pg_sleep(3); COMMIT;')
    try:
        pg.query("DO $$ BEGIN WHILE NOT EXISTS (SELECT 1 FROM pg_locks WHERE granted AND mode = 'AccessExclusiveLock' "
                 "AND relation = 'calibration_anchor_pool'::regclass) LOOP PERFORM pg_sleep(0.02); END LOOP; END $$;")
        return pg.query("SET statement_timeout = '300ms'; SELECT knowledge_frame_bands();", check=False)
    finally:
        holder.wait(timeout=20)


def test_the_saved_count_is_served_when_a_new_one_runs_out_of_time(pg):
    saved = json.loads(pg.query('SELECT knowledge_frame_bands();'))
    pg.query(OUT_OF_DATE)
    out = _while_the_pool_is_locked(pg)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == saved


def test_running_out_of_time_with_nothing_saved_is_still_an_error(pg):
    out = _while_the_pool_is_locked(pg)
    assert out.returncode != 0 and 'statement timeout' in out.stderr
