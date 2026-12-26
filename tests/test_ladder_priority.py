"""Which ladder word comes first (TASK-1373), and the frame-band cache clear (TASK-1377).

Runs the real migrations in a throwaway Postgres: the session function is the one
in use, its tables hold only the columns it reads. Skipped where no Postgres is installed.
"""

import json
import re
from pathlib import Path

import pytest

from services.vocabulary_ladder.config import LADDER_LEVELS
from tests._temp_postgres import temp_postgres

MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'


def _sql(name):
    return (MIGRATIONS / f'{name}.sql').read_text(encoding='utf-8')


def _function(name, function):
    return re.search(r'CREATE OR REPLACE FUNCTION\s+(?:public\.)?' + function
                     + r'\s*\(.*?AS (\$\w*\$).*?\1\s*;', _sql(name), re.S)[0]


USER = "'00000000-0000-0000-0000-000000000001'::uuid"
ZH = [1, 2, 3, 4, 6, 7, 9]          # no collocation
SCHEMA = """
CREATE TABLE dim_languages (id smallint, is_active boolean);
INSERT INTO dim_languages VALUES (1, true);
CREATE TABLE dim_practice_modes (name text, is_active boolean, default_weights jsonb);
INSERT INTO dim_practice_modes VALUES
    ('acquisition', true, '{"alpha":0,"beta":0,"gamma":0,"delta":1}');
CREATE TABLE dim_vocabulary (id integer, language_id smallint);
INSERT INTO dim_vocabulary VALUES (1, 1);
CREATE TABLE dim_word_senses (id integer, vocab_id integer);
CREATE TABLE dim_exercise_types (type_code text, expected_seconds integer, expected_seconds_p50 numeric);
CREATE TABLE exercises (id uuid DEFAULT gen_random_uuid(), word_sense_id integer, language_id smallint,
    exercise_type text, ladder_level integer, is_active boolean DEFAULT true, content_version integer,
    irt_discrimination numeric, irt_difficulty numeric);
CREATE TABLE user_flashcards (user_id uuid, sense_id integer, language_id smallint, due_date date,
    stability numeric);
CREATE TABLE user_vocabulary_knowledge (user_id uuid, sense_id integer, language_id smallint,
    p_known numeric, last_evidence_at timestamptz, evidence_count integer);
CREATE TABLE user_exercise_history (user_id uuid, exercise_id uuid, session_date date);
CREATE TABLE user_word_ladder (user_id uuid, sense_id integer, word_state text, current_ring integer,
    family_confidence jsonb, review_due_at timestamptz, last_exercised_family text, active_levels integer[]);
CREATE FUNCTION irt_compute_user_theta(uuid, smallint) RETURNS numeric LANGUAGE sql AS 'SELECT 0.0';
CREATE FUNCTION review_today() RETURNS date LANGUAGE sql STABLE AS 'SELECT CURRENT_DATE';
CREATE FUNCTION practice_unified_score(numeric, numeric, numeric, numeric, date, numeric, date,
    numeric, numeric, numeric, numeric, numeric) RETURNS numeric LANGUAGE sql AS 'SELECT $8';
CREATE FUNCTION ladder_get_family(p_level integer) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE p_level %s END $$;
""" % ' '.join(f"WHEN {lv} THEN '{i['family']}'" for lv, i in LADDER_LEVELS.items())


@pytest.fixture(scope='module')
def psql():
    with temp_postgres('priority-pg-') as pg:
        pg.query(SCHEMA)
        pg.query(_function('ladder_mastery_reachable', 'ladder_ring_families'))
        pg.query(_function('phase12_get_practice_session', 'ladder_compute_priority'))
        pg.query(_function('fsrs_review_day_aest', 'get_practice_session'))
        # There and back and there again: the rollback restores what it says it does.
        md5 = """SELECT string_agg(md5(regexp_replace(prosrc, '\\s+', ' ', 'g')) || provolatile::text, ','
                 ORDER BY proname) FROM pg_proc WHERE proname IN
                 ('ladder_compute_priority', 'get_practice_session');"""
        before = pg.query(md5)
        pg.query(_sql('ladder_priority_ring_weakness'))
        assert pg.query(md5) != before
        pg.query(_sql('ladder_priority_ring_weakness_rollback'))
        assert pg.query(md5) == before
        pg.query(_sql('ladder_priority_ring_weakness'))
        yield pg.query


def _weakness(psql, ring, confidence, levels):
    lv = 'NULL' if levels is None else f"ARRAY{levels}::integer[]"
    return round(4 * float(psql(
        f"SELECT ladder_compute_priority({ring}, 'active', '{json.dumps(confidence)}', now(), 'x', {lv});")), 3)


NEAR = {f: 0.69 for f in ('form_recognition', 'meaning_recall', 'form_production',
                          'semantic_discrimination', 'contextual_use')}


@pytest.mark.parametrize('ring,confidence,levels,expected', [
    (2, {}, ZH, 0.40),
    (2, {'meaning_recall': 0.40}, ZH, 0.25),
    (2, {'meaning_recall': 0.30, 'form_production': 0.30}, ZH, 0.20),
    (4, NEAR, ZH, 0.03),
    (2, {'meaning_recall': 0.50, 'form_production': 0.50}, ZH, 0),          # ring cleared
    (2, {'meaning_recall': 0.90, 'form_production': 0.50}, ZH, 0),          # no credit above the goal
    (2, {'meaning_recall': 0.50, 'form_production': 0.50}, list(range(1, 10)), 0.133),  # en, collocation
    (2, {'meaning_recall': 0.20}, [1, 2, 3, 6, 7], 0.30),                   # function word
    (3, {}, ZH, 0.55),
    (2, {}, None, 0.40), (2, {}, [], 0.40),                                 # missing levels: all nine
    (2, {}, [1, 2], 0),                                                     # the ring asks for nothing
])
def test_weakness_is_the_average_gap_of_the_ring(psql, ring, confidence, levels, expected):
    assert _weakness(psql, ring, confidence, levels) == expected


def test_only_the_new_version_remains_for_the_service_role(psql):
    assert psql("""SELECT pronargs, provolatile, has_function_privilege('service_role', oid, 'EXECUTE'),
        has_function_privilege('anon', oid, 'EXECUTE') FROM pg_proc
        WHERE proname = 'ladder_compute_priority';""").strip() == '6|s|t|f'


def test_session_serves_the_weakest_then_the_longest_waiting(psql):
    words = [   # sense, days due, confidence
        (1, 10, {'meaning_recall': 0.45, 'form_production': 0.45}),
        (2, 10, {'meaning_recall': 0.45}),
        (3, 10, {}), (4, 30, {}), (5, 20, {}), (6, 20, {}),
    ]
    for sense, days, conf in words:
        psql(f"""INSERT INTO dim_word_senses VALUES ({sense}, 1);
            INSERT INTO exercises (word_sense_id, language_id, exercise_type, ladder_level)
                SELECT {sense}, 1, 't', unnest(ARRAY[3, 4]);
            INSERT INTO user_word_ladder VALUES ({USER}, {sense}, 'active', 2, '{json.dumps(conf)}',
                date_trunc('day', now()) - interval '{days} days', 'x', ARRAY{ZH});""")
    got = json.loads(psql(f"SELECT get_practice_session({USER}, 1::smallint, 'acquisition', "
                          "60::smallint, 0.0, false);"))
    order = [i['sense_id'] for i in got['items']]
    assert order == [4, 4, 5, 5, 6, 6, 3, 3, 2, 2, 1, 1]


def test_frame_band_cache_clear_names_a_filter_and_empties_the_cache(psql):
    psql("""CREATE TABLE knowledge_frame_bands_cache (id boolean);
            CREATE TABLE calibration_anchor_blocklist (sense_id integer);""")
    psql(_sql('frame_bands_cache_clear_where'))
    psql("""CREATE TRIGGER t AFTER INSERT ON calibration_anchor_blocklist
            FOR EACH STATEMENT EXECUTE FUNCTION knowledge_frame_bands_cache_clear();
            INSERT INTO knowledge_frame_bands_cache VALUES (true);
            INSERT INTO calibration_anchor_blocklist VALUES (1);""")
    assert psql('SELECT count(*) FROM knowledge_frame_bands_cache;').strip() == '0'
    # Supabase refuses a DELETE without WHERE for API callers; plain Postgres does not.
    assert 'knowledge_frame_bands_cache WHERE true;' in _sql('frame_bands_cache_clear_where')
