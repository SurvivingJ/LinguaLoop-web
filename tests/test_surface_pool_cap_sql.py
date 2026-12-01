"""surface_pool_cap_build_daily_session.sql - a surface is never requested beyond what it can deliver.

The migration is a patch of the LIVE build_daily_session body (migrations/fsrs_review_day_aest.sql,
live md5 5043bd19... with CRLF == 528cc8d4... with LF). These tests pin that it changes only what it
says it changes, that the pool is computed before budgeting, and that the rollback restores the live
body byte for byte. There is no database here: behaviour on real data was checked separately.
"""

import hashlib
import re
from collections import Counter
from pathlib import Path

import pytest

MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations'
NEW_SQL = (MIGRATIONS / 'surface_pool_cap_build_daily_session.sql').read_text(encoding='utf-8')
ROLLBACK_SQL = (MIGRATIONS / 'surface_pool_cap_build_daily_session_rollback.sql').read_text(encoding='utf-8')
BASE_SQL = (MIGRATIONS / 'fsrs_review_day_aest.sql').read_text(encoding='utf-8')

LIVE_BODY_MD5_LF = '528cc8d4c0fb5cf3eed3ce29c5834959'
LIVE_BODY_MD5_CRLF = '5043bd197bd3249b3a07f9f122de0563'


def _body(sql: str, name: str = 'build_daily_session') -> str:
    m = re.search(
        r'FUNCTION\s+public\.' + name + r'\(.*?AS \$function\$(.*?)\$function\$;', sql, re.S)
    assert m, f'{name} body not found'
    return m.group(1)


NEW_BODY = _body(NEW_SQL)
OLD_BODY = _body(ROLLBACK_SQL)


# ---------------------------------------------------------------------------
# what the file is
# ---------------------------------------------------------------------------

def test_the_rollback_is_exactly_the_live_body():
    assert hashlib.md5(OLD_BODY.encode()).hexdigest() == LIVE_BODY_MD5_LF
    assert hashlib.md5(OLD_BODY.replace('\n', '\r\n').encode()).hexdigest() == LIVE_BODY_MD5_CRLF
    assert OLD_BODY == _body(BASE_SQL)


def test_the_new_body_md5_in_the_header_is_the_real_one():
    md5 = hashlib.md5(NEW_BODY.encode()).hexdigest()
    assert md5 in NEW_SQL, 'header md5 is stale: regenerate the migration'


def test_marked_applied_and_guarded_against_drift():
    assert 'APPLIED 2026-12-01' in '\n'.join(NEW_SQL.splitlines()[:5])
    assert 'NOT APPLIED' not in NEW_SQL.splitlines()[2]
    assert 'has drifted from the body this migration was built on' in NEW_SQL
    assert LIVE_BODY_MD5_CRLF in NEW_SQL and LIVE_BODY_MD5_LF in NEW_SQL
    assert NEW_SQL.count('BEGIN;') == 1 and NEW_SQL.rstrip().endswith('COMMIT;')


@pytest.mark.parametrize('sql', [NEW_SQL, ROLLBACK_SQL], ids=['migration', 'rollback'])
def test_function_header_and_acl_are_unchanged(sql):
    assert 'SECURITY DEFINER' in sql
    assert "SET search_path TO 'public', 'pg_temp'" in sql
    assert ('REVOKE ALL ON FUNCTION public.build_daily_session(uuid, smallint, date) '
            'FROM PUBLIC, anon, authenticated;') in sql
    assert ('GRANT EXECUTE ON FUNCTION public.build_daily_session(uuid, smallint, date) '
            'TO service_role;') in sql


# ---------------------------------------------------------------------------
# it changes only what it says it changes
# ---------------------------------------------------------------------------

def test_only_the_intended_old_lines_are_removed():
    old, new = Counter(OLD_BODY.splitlines()), Counter(NEW_BODY.splitlines())
    removed = [line.strip() for line in (old - new).elements()]
    assert sorted(removed) == sorted([
        'FROM jsonb_each_text(v_state.target_counts) AS tc(skill_key, target_text),',   # candidates FROM
        'GREATEST(0,',
        'target_text::int',
        '- COALESCE((v_state.completed_counts->>skill_key)::int, 0)',
        ')',
        'sb.count,',                                                                    # hydration LEAST(...)
        'CASE sb.skill',
        'END',
        'FROM pg_temp.surface_budget sb;',
    ])


def test_the_pool_expressions_are_moved_not_rewritten():
    """The two pool queries must exist verbatim, once each, exactly as they were."""
    for marker in ("WHEN 'flashcards' THEN (", "WHEN 'dual_translation' THEN (", 'WITH l1 AS ('):
        assert OLD_BODY.count(marker) == 1
        assert NEW_BODY.count(marker) == 1
    old_branches = OLD_BODY[OLD_BODY.index("WHEN 'flashcards' THEN ("):OLD_BODY.index('ELSE 0\n               END\n           )\n    FROM pg_temp.surface_budget')]
    assert old_branches in NEW_BODY


# ---------------------------------------------------------------------------
# the point of the change
# ---------------------------------------------------------------------------

def test_the_pool_is_computed_before_the_candidates_and_the_greedy_pass():
    pool = NEW_BODY.index('CREATE TEMP TABLE pg_temp.surface_pool')
    cand_table = NEW_BODY.index('CREATE TEMP TABLE pg_temp.candidates')
    cand_insert = NEW_BODY.index('INSERT INTO pg_temp.candidates')
    greedy = NEW_BODY.index('ORDER BY per_min_value DESC, seq')
    assert pool < cand_table < cand_insert < greedy


def test_candidates_cap_a_surface_at_its_pool_and_leave_tests_unbounded():
    ins = NEW_BODY[NEW_BODY.index('INSERT INTO pg_temp.candidates'):
                   NEW_BODY.index('WHERE skill_key <> ALL(v_excluded);   -- session-modules')]
    assert 'LEFT JOIN pg_temp.surface_pool sp ON sp.skill = tc.skill_key' in ins
    assert 'LEAST(' in ins
    assert 'WHEN' not in ins or 'CASE WHEN skill_key = ANY(c_surface_skills)' in ins
    assert 'THEN COALESCE(sp.pool, 0)' in ins          # a surface with no pool row gets none
    assert 'ELSE 2147483647' in ins                    # tests have no pool: unbounded


def test_only_surfaces_in_this_weeks_plan_and_not_excluded_are_evaluated():
    pool_insert = NEW_BODY[NEW_BODY.index('INSERT INTO pg_temp.surface_pool'):
                           NEW_BODY.index("SELECT COALESCE(jsonb_object_agg(skill, pool)")]
    assert 'FROM unnest(c_surface_skills) AS sk(skill)' in pool_insert
    assert 'v_state.target_counts ? sk.skill' in pool_insert
    assert 'sk.skill <> ALL(v_excluded)' in pool_insert


def test_hydration_reads_the_same_pool_as_a_safety_clamp():
    hyd = NEW_BODY[NEW_BODY.index('INSERT INTO pg_temp.surface_counts'):
                   NEW_BODY.index('-- Shortfall bookkeeping')]
    assert 'LEAST(sb.count, COALESCE(sp.pool, 0))' in hyd
    assert 'LEFT JOIN pg_temp.surface_pool sp ON sp.skill = sb.skill' in hyd
    assert 'user_flashcards' not in hyd and 'dt_submission' not in hyd   # no second copy of the queries


def test_the_pool_is_recorded_in_the_stored_targets_and_the_returned_json():
    assert "'surface_pool',             v_surface_pool," in NEW_BODY       # daily_session_targets
    assert "'surface_pool',           v_surface_pool," in NEW_BODY         # RETURN jsonb
    assert "v_surface_pool     jsonb := '{}'::jsonb;" in NEW_BODY


def test_the_flashcard_block_size_still_mirrors_the_python_constant():
    from routes.study_session import _FLASHCARD_CARDS_PER_BLOCK
    m = re.search(r'c_cards_per_block constant int := (\d+);', NEW_BODY)
    assert int(m.group(1)) == _FLASHCARD_CARDS_PER_BLOCK


# ---------------------------------------------------------------------------
# the real PostgreSQL parser (skipped where pglast is not installed)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('sql', [NEW_SQL, ROLLBACK_SQL], ids=['migration', 'rollback'])
def test_both_files_parse_with_the_postgres_parser(sql):
    pglast = pytest.importorskip('pglast')
    assert pglast.parse_sql(sql)
    body = _body(sql)
    assert pglast.parse_plpgsql(
        'CREATE FUNCTION t() RETURNS int LANGUAGE plpgsql AS $x$' + body + '$x$')
