"""Flashcards in 10-card blocks spread between tests, and measured minutes in the planner (ADR-072).

Owner, 2026-12-01: "split flashcards ... so you might do 10 to start, then 10 after a test, etc."; minimum of
8 samples; tests left alone; weekly counts left alone.

  1. the queue: 10-card blocks, the first leads, the others follow tests, deterministic, nothing lost;
  2. the planner's Python mirror reads the measured surface minutes in the same order as the SQL;
  3. the block-size migration changes exactly the constant, mirrors the Python, and is guarded and reversible.
"""

import hashlib
import re
from collections import Counter
from pathlib import Path

import pytest

from config import Config
from services import study_plan_service as sps
from services.study_session import queue as q
from services.study_session.queue import (
    _FLASHCARD_CARDS_PER_BLOCK,
    _interleave_flashcards,
    build_session_queue,
)

REPO = Path(__file__).resolve().parents[1]
BLOCK_SQL = (REPO / 'migrations' / 'flashcard_block_size_10_build_daily_session.sql').read_text(encoding='utf-8')
BLOCK_ROLLBACK = (REPO / 'migrations' / 'flashcard_block_size_10_build_daily_session_rollback.sql').read_text(encoding='utf-8')
POOL_SQL = (REPO / 'migrations' / 'surface_pool_cap_build_daily_session.sql').read_text(encoding='utf-8')


def _tests(n, kind='reading'):
    return [{'id': f't{i}', 'slug': f't{i}', 'test_type': kind if i % 2 == 0 else 'listening'} for i in range(n)]


def _kinds(queue):
    return [i['kind'] for i in queue]


# ---------------------------------------------------------------------------
# 1. the queue
# ---------------------------------------------------------------------------

def test_a_block_is_ten_cards():
    assert _FLASHCARD_CARDS_PER_BLOCK == 10
    items = q.build_surface_items({'surface_counts': {'flashcards': 3}}, [])
    assert [i['cards'] for i in items] == [10, 10, 10]
    assert [i['id'] for i in items] == ['flashcards_1', 'flashcards_2', 'flashcards_3']


def test_the_first_block_leads_and_the_others_follow_tests():
    queue = build_session_queue(_tests(3), {'surface_counts': {'flashcards': 4}}, [], 'u', '2026-12-01')
    kinds = _kinds(queue)
    assert kinds[0] == 'flashcards'
    # 4 blocks and 3 tests: one block after each test
    assert [k for k in kinds] == ['flashcards', 'test', 'flashcards', 'test', 'flashcards', 'test', 'flashcards']
    assert [i['id'] for i in queue if i['kind'] == 'flashcards'] == [f'flashcards_{n}' for n in (1, 2, 3, 4)]


def test_two_blocks_and_six_tests_put_the_second_in_the_middle():
    queue = build_session_queue(_tests(6), {'surface_counts': {'flashcards': 2}}, [], 'u', '2026-12-01')
    kinds = _kinds(queue)
    assert kinds[0] == 'flashcards'
    second = [i for i, k in enumerate(kinds) if k == 'flashcards'][1]
    assert kinds[:second].count('test') == 3 and kinds[second - 1] == 'test'    # right after the 3rd test


def test_a_single_block_is_unchanged_it_still_leads():
    queue = build_session_queue(_tests(2), {'surface_counts': {'flashcards': 1}}, [], 'u', '2026-12-01')
    assert _kinds(queue) == ['flashcards', 'test', 'test']


def test_no_tests_anchors_on_the_other_items_instead():
    targets = {'surface_counts': {'flashcards': 3}, 'practice_maintenance_min': 20}
    queue = build_session_queue([], targets, [], 'u', '2026-12-01')
    kinds = _kinds(queue)
    assert kinds.count('flashcards') == 3 and kinds.count('practice') == 2
    assert kinds[0] == 'flashcards'


def test_blocks_are_never_dropped_or_reordered_and_the_other_items_keep_their_order():
    for n_tests in (0, 1, 2, 5, 9):
        for n_blocks in (1, 2, 3, 6):
            rest = [{'kind': 'test', 'id': f't{i}'} for i in range(n_tests)] + \
                   [{'kind': 'practice', 'id': 'practice_maint_1'}]
            blocks = [{'kind': 'flashcards', 'id': f'flashcards_{k}'} for k in range(1, n_blocks + 1)]
            out = _interleave_flashcards(blocks, rest)
            assert [i['id'] for i in out if i['kind'] == 'flashcards'] == [b['id'] for b in blocks]
            assert [i['id'] for i in out if i['kind'] != 'flashcards'] == [r['id'] for r in rest]
            assert Counter(i['id'] for i in out) == Counter([b['id'] for b in blocks] + [r['id'] for r in rest])


def test_the_order_is_deterministic_so_resume_never_reshuffles():
    args = (_tests(5), {'surface_counts': {'flashcards': 3, 'dual_translation': 2}}, [], 'u', '2026-12-01')
    assert [i['id'] for i in build_session_queue(*args)] == [i['id'] for i in build_session_queue(*args)]


def test_completed_blocks_stay_in_place():
    queue = build_session_queue(_tests(3), {'surface_counts': {'flashcards': 3}}, ['flashcards_2'], 'u', '2026-12-01')
    done = {i['id']: i['is_completed'] for i in queue if i['kind'] == 'flashcards'}
    assert done == {'flashcards_1': False, 'flashcards_2': True, 'flashcards_3': False}


def test_prestudy_is_still_inserted_before_each_test_and_blocks_stay_after_it():
    from services.study_session.queue import apply_prestudy
    queue = build_session_queue(_tests(3), {'surface_counts': {'flashcards': 3}}, [], 'u', '2026-12-01')
    plans = {t['id']: {'plan_mode': 'full', 'unknown_share': 0.5, 'minutes_est': 3}
             for t in queue if t['kind'] == 'test'}
    out = apply_prestudy(queue, plans, [], 'auto', 12.0)
    kinds = _kinds(out)
    for i, k in enumerate(kinds):
        if k == 'test':
            assert kinds[i - 1] == 'prestudy'
    assert kinds[0] == 'flashcards' and kinds.count('flashcards') == 3


# ---------------------------------------------------------------------------
# 2. the planner's Python mirror reads the measured surface minutes
# ---------------------------------------------------------------------------

class _Db:
    """A client whose tables answer from a dict; a missing table raises, like a database without it."""

    def __init__(self, tables):
        self.tables, self.reads = tables, []

    def table(self, name):
        self.reads.append(name)
        if name not in self.tables:
            raise RuntimeError(f'relation "{name}" does not exist')
        self._rows = self.tables[name]
        return self

    def select(self, *_a, **_k):
        return self

    def execute(self):
        rows = self._rows

        class R:
            data = rows
        return R()


def _fresh(tables):
    return _Db(tables)       # a new object each time: the caches are keyed by client


def test_a_measured_surface_estimate_wins_over_the_seed():
    db = _fresh({'dim_test_types': [], 'surface_time_estimates': [
        {'skill': 'flashcards', 'estimate_minutes': 0.73}, {'skill': 'dual_translation', 'estimate_minutes': 4.4}]})
    assert sps._test_time_estimate('flashcards', db) == 0.73
    assert sps._test_time_estimate('dual_translation', db) == 4.4


def test_without_a_measurement_the_seed_stands():
    db = _fresh({'dim_test_types': [], 'surface_time_estimates': []})
    assert sps._test_time_estimate('flashcards', db) == float(Config.TEST_TYPE_MINUTES['flashcards']) == 4.7
    assert sps._test_time_estimate('dual_translation', db) == 12.0


def test_a_missing_table_falls_back_to_the_seed_and_is_not_queried_again_straight_away():
    db = _fresh({'dim_test_types': []})                  # surface_time_estimates does not exist yet
    for _ in range(5):
        assert sps._test_time_estimate('flashcards', db) == 4.7
    assert db.reads.count('surface_time_estimates') == 1


def test_tests_never_read_the_surface_table():
    db = _fresh({'dim_test_types': [{'type_code': 'reading', 'expected_minutes_p50': None}]})
    assert sps._test_time_estimate('reading', db) == float(Config.TEST_TYPE_MINUTES['reading'])
    assert 'surface_time_estimates' not in db.reads


def test_the_test_type_p50_still_comes_first():
    db = _fresh({'dim_test_types': [{'type_code': 'flashcards', 'expected_minutes_p50': 2.0}],
                 'surface_time_estimates': [{'skill': 'flashcards', 'estimate_minutes': 0.5}]})
    assert sps._test_time_estimate('flashcards', db) == 2.0


@pytest.mark.parametrize('bad', [None, 0, -1, float('nan'), float('inf')])
def test_junk_measured_values_are_ignored(bad):
    db = _fresh({'dim_test_types': [], 'surface_time_estimates': [{'skill': 'flashcards', 'estimate_minutes': bad}]})
    assert sps._test_time_estimate('flashcards', db) == 4.7


def test_the_refresh_job_returns_the_rpc_summary_or_an_error_dict(monkeypatch):
    class Rpc:
        def __init__(self, data=None, boom=False):
            self.data, self.boom = data, boom

        def rpc(self, name, args):
            assert name == 'refresh_measured_time_estimates' and args == {}
            return self

        def execute(self):
            if self.boom:
                raise RuntimeError('down')
            return self

    monkeypatch.setattr(sps, 'get_supabase_admin', lambda: Rpc({'flashcards': {'n': 52}}))
    assert sps._refresh_measured_time_estimates() == {'flashcards': {'n': 52}}
    monkeypatch.setattr(sps, 'get_supabase_admin', lambda: Rpc(boom=True))
    assert sps._refresh_measured_time_estimates() == {'error': 'down'}


# ---------------------------------------------------------------------------
# 3. the block-size migration
# ---------------------------------------------------------------------------

def _body(sql):
    return re.search(r'AS \$function\$(.*?)\$function\$;', sql, re.S).group(1)


def test_block_size_migration_changes_exactly_the_constant_and_its_comments():
    old, new = Counter(_body(BLOCK_ROLLBACK).splitlines()), Counter(_body(BLOCK_SQL).splitlines())
    assert [l.strip() for l in (old - new).elements() if 'c_cards_per_block' in l] == ['c_cards_per_block constant int := 15;']
    assert [l.strip() for l in (new - old).elements() if 'c_cards_per_block' in l and ':=' in l] == ['c_cards_per_block constant int := 10;']
    assert len(list((old - new).elements())) == 4 and len(list((new - old).elements())) == 5


def test_the_rollback_is_the_body_applied_by_the_pool_cap_migration():
    assert hashlib.md5(_body(BLOCK_ROLLBACK).encode()).hexdigest() == 'a6996f445144e14c04e9392c80a818c3'
    assert _body(BLOCK_ROLLBACK) == _body(POOL_SQL)


def test_the_header_hash_is_the_real_one_and_the_guard_names_both_hashes():
    new = hashlib.md5(_body(BLOCK_SQL).encode()).hexdigest()
    assert new in BLOCK_SQL
    assert "md5(replace(prosrc, E'\\r\\n', E'\\n')) IN ('a6996f445144e14c04e9392c80a818c3'" in BLOCK_SQL
    assert 'NOT APPLIED' in BLOCK_SQL.splitlines()[2]


def test_the_sql_block_size_mirrors_python_and_the_seed_and_measured_units():
    from services import time_estimates as te
    sql = int(re.search(r'c_cards_per_block constant int := (\d+);', _body(BLOCK_SQL)).group(1))
    assert sql == _FLASHCARD_CARDS_PER_BLOCK == te.SURFACE_SOURCES['flashcards']['units_per_slot'] == 10
    # the seed is 10 cards at the old ~28 s a card
    assert Config.TEST_TYPE_MINUTES['flashcards'] == pytest.approx(10 * 28 / 60, abs=0.05)


@pytest.mark.parametrize('sql', [BLOCK_SQL, BLOCK_ROLLBACK], ids=['migration', 'rollback'])
def test_acl_and_security_are_unchanged_and_both_files_parse(sql):
    assert 'SECURITY DEFINER' in sql and "SET search_path TO 'public', 'pg_temp'" in sql
    assert ('REVOKE ALL ON FUNCTION public.build_daily_session(uuid, smallint, date) '
            'FROM PUBLIC, anon, authenticated;') in sql
    assert ('GRANT EXECUTE ON FUNCTION public.build_daily_session(uuid, smallint, date) '
            'TO service_role;') in sql
    pglast = pytest.importorskip('pglast')
    assert pglast.parse_sql(sql)
    pglast.parse_plpgsql('CREATE FUNCTION t() RETURNS int LANGUAGE plpgsql AS $x$' + _body(sql) + '$x$')
