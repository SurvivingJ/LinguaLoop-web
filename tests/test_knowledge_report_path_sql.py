"""migrations/knowledge_report_path.sql run on a throwaway Postgres (skipped without binaries).

knowledge_list_buckets must count a level's words the way the summary rates them (report tech §2.4,
§2.8); knowledge_report_activity returns the learner's direct checks per UTC hour.
"""
from __future__ import annotations

import json
from pathlib import Path

from tests._temp_postgres import temp_postgres

MIGRATION = Path(__file__).resolve().parents[1] / 'migrations' / 'knowledge_report_path.sql'
ME = '11111111-1111-1111-1111-111111111111'
OTHER = '22222222-2222-2222-2222-222222222222'

SCHEMA = """
CREATE TABLE dim_word_senses (id integer PRIMARY KEY, vocab_id integer, sense_rank smallint,
                              word_language_id smallint);
CREATE TABLE user_vocabulary_knowledge (user_id uuid, language_id smallint, sense_id integer,
    p_known numeric, status text, evidence_count integer, word_test_correct integer,
    word_test_wrong integer, last_evidence_at timestamptz);
CREATE TABLE exercise_attempts (user_id uuid, sense_id integer, is_correct boolean,
    is_first_attempt boolean, created_at timestamptz);
CREATE TABLE word_quiz_results (user_id uuid, sense_id integer, is_correct boolean,
    created_at timestamptz);
"""

# Words: 1 rated known (two definition-language rows), 2 seen (more wrong than right), 3 untouched,
# 4 only a second meaning, 5 marked unknown, 6 high rating but no direct check.
DATA = f"""
INSERT INTO dim_word_senses VALUES
  (10,1,1,3),(11,1,1,3),(20,2,1,3),(40,4,2,3),(50,5,1,3),(60,6,1,3),(90,9,1,1);
INSERT INTO user_vocabulary_knowledge VALUES
  ('{ME}',3,10,0.40,'learning',1,1,0,'2026-12-01'),
  ('{ME}',3,11,0.90,'known',2,2,1,'2026-12-10'),
  ('{ME}',3,20,0.90,'known',3,1,2,'2026-12-10'),
  ('{ME}',3,40,0.90,'known',1,1,0,'2026-12-10'),
  ('{ME}',3,50,0.95,'user_marked_unknown',1,3,0,'2026-12-10'),
  ('{ME}',3,60,0.95,'known',1,0,0,'2026-12-10'),
  ('{OTHER}',3,20,0.99,'known',9,9,0,'2026-12-10');
INSERT INTO exercise_attempts VALUES
  ('{ME}',10,true,true,'2026-12-20 03:10+00'),
  ('{ME}',10,false,true,'2026-12-20 03:50+00'),
  ('{ME}',10,false,false,'2026-12-20 03:55+00'),
  ('{ME}',90,true,true,'2026-12-20 03:10+00'),
  ('{ME}',10,true,true,'2026-08-01 00:00+00'),
  ('{OTHER}',10,true,true,'2026-12-20 03:10+00');
INSERT INTO word_quiz_results VALUES ('{ME}',20,false,'2026-12-21 23:30+10');
"""


def _json(pg, sql):
    return json.loads(pg.query(sql).strip())


def test_buckets_and_activity():
    with temp_postgres() as pg:
        pg.query(SCHEMA)
        pg.query(MIGRATION.read_text(encoding='utf-8'))
        pg.query(DATA)

        out = _json(pg, f"SELECT knowledge_list_buckets('{ME}', 3::smallint, "
                        "'{1,2,3,4,5,6,1}'::integer[], '{1,1,1,1,1,1,2}'::smallint[]);")
        assert out['levels'] == [
            {'level_idx': 1, 'in_dictionary': 6, 'rated_known': 1, 'seen_not_rated': 3,
             'no_evidence': 2, 'other_meaning_only': 1},
            {'level_idx': 2, 'in_dictionary': 1, 'rated_known': 1, 'seen_not_rated': 0,
             'no_evidence': 0, 'other_meaning_only': 0},
        ]
        assert _json(pg, f"SELECT knowledge_list_buckets('{ME}', 3::smallint, '{{}}', '{{}}');") == {'levels': []}
        bad = pg.query(f"SELECT knowledge_list_buckets('{ME}', 3::smallint, '{{1,2}}', '{{1}}');", check=False)
        assert bad.returncode != 0 and 'list_arrays_mismatch' in bad.stderr

        hours = _json(pg, f"SELECT knowledge_report_activity('{ME}', 3::smallint, 91, '2026-12-22+00');")['hours']
        # Retries, another language, another learner and answers older than 91 days are not counted.
        assert hours == [['2026-12-20T03:00:00Z', 2, 1], ['2026-12-21T13:00:00Z', 1, 1]]

        for role, allowed in (('anon', False), ('authenticated', False), ('service_role', True)):
            granted = pg.query(
                f"SELECT has_function_privilege('{role}', "
                "'knowledge_list_buckets(uuid,smallint,integer[],smallint[])', 'EXECUTE') AND "
                f"has_function_privilege('{role}', "
                "'knowledge_report_activity(uuid,smallint,integer,timestamptz)', 'EXECUTE');").strip()
            assert granted == ('t' if allowed else 'f'), role
