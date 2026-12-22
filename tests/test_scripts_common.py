"""scripts/_common.py: the shared start-up helpers, and the dry-run default of the two
scripts that used to write without asking."""

import os
import sys

import pytest

from scripts import _common


class _Query:
    def __init__(self, rows, calls):
        self.rows, self.calls = rows, calls

    def range(self, start, end):
        self.calls.append((start, end))
        self.window = self.rows[start:end + 1]
        return self

    def execute(self):
        return type('Result', (), {'data': self.window})()


@pytest.mark.parametrize('total', [0, 4, 5, 6, 10, 11])
def test_paginate_yields_every_row_and_stops_on_a_short_page(total):
    rows, calls = list(range(total)), []
    assert list(_common.paginate(lambda: _Query(rows, calls), page_size=5)) == rows
    assert calls == [(i * 5, i * 5 + 4) for i in range(total // 5 + 1)]


def test_paginate_builds_a_fresh_query_per_page():
    built = []

    def make():
        built.append(_Query(list(range(7)), []))
        return built[-1]

    list(_common.paginate(make, page_size=3))
    assert len(built) == 3 and len({id(q) for q in built}) == 3


def test_base_parser_is_dry_run_unless_apply_is_passed():
    parser = _common.base_parser('demo')
    assert parser.parse_args([]).apply is False
    assert parser.parse_args(['--apply']).apply is True


@pytest.mark.parametrize('argv, apply, dry_run, flag', [
    ([], False, True, False),
    (['--dry-run'], False, True, True),
    (['--apply'], True, False, False),
])
def test_base_parser_dry_run_is_an_alias_for_the_default(argv, apply, dry_run, flag):
    args = _common.base_parser('demo').parse_args(argv)
    assert (args.apply, args.dry_run, args.dry_run_flag) == (apply, dry_run, flag)


def test_base_parser_rejects_apply_with_dry_run():
    with pytest.raises(SystemExit) as exc:
        _common.base_parser('demo').parse_args(['--apply', '--dry-run'])
    assert exc.value.code == 2


def test_base_parser_extra_dry_run_spelling():
    parser = _common.base_parser('demo', dry_run_flags=('--dry-run', '-d'))
    assert parser.parse_args(['-d']).dry_run_flag is True
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(['-d', '--apply'])
    assert exc.value.code == 2


def test_apply_flags_on_one_sub_command():
    parser = _common.ApplyArgumentParser()
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('status')
    _common.add_apply_flags(sub.add_parser('render'))
    assert parser.parse_args(['render']).dry_run is True
    assert parser.parse_args(['render', '--apply']).dry_run is False
    assert not hasattr(parser.parse_args(['status']), 'dry_run')
    for argv in (['render', '--apply', '--dry-run'], ['status', '--apply']):
        with pytest.raises(SystemExit) as exc:
            parser.parse_args(argv)
        assert exc.value.code == 2


def test_add_apply_flags_needs_the_checking_parser():
    import argparse
    with pytest.raises(TypeError):
        _common.add_apply_flags(argparse.ArgumentParser())


def test_bootstrap_puts_repo_root_on_path_and_can_leave_logging_alone(monkeypatch):
    import logging
    monkeypatch.setattr(sys, 'path', [p for p in sys.path if p != _common.ROOT])
    configured = []
    monkeypatch.setattr(logging, 'basicConfig', lambda **kw: configured.append(kw))
    assert _common.bootstrap(log_level=None) == _common.ROOT
    assert sys.path[0] == _common.ROOT and configured == []
    _common.bootstrap()
    assert configured == [{'level': logging.INFO, 'format': _common.LOG_FORMAT}]
    assert os.path.isdir(os.path.join(_common.ROOT, 'scripts'))


def test_admin_db_initialises_the_factory_once_and_returns_the_admin_client(monkeypatch):
    from services import supabase_factory
    state = {'ready': False, 'inits': 0}

    def initialize():
        state['inits'] += 1
        state['ready'] = True

    monkeypatch.setattr(supabase_factory.SupabaseFactory, 'is_initialized', lambda: state['ready'])
    monkeypatch.setattr(supabase_factory.SupabaseFactory, 'initialize', initialize)
    monkeypatch.setattr(supabase_factory, 'get_supabase_admin', lambda: 'client')
    assert _common.admin_db() == 'client' and _common.admin_db() == 'client'
    assert state['inits'] == 1


class _RecordingDB:
    def __init__(self):
        self.writes = []

    def table(self, name):
        db = self

        class _T:
            def update(self, payload, returning=None):
                db.writes.append((name, payload))
                return self

            def eq(self, *a):
                return self

            def execute(self):
                return type('Result', (), {'data': []})()
        return _T()


def _token_map_runner(monkeypatch, apply):
    pytest.importorskip('jieba')
    from scripts import backfill_token_maps as mod
    runner = mod.TokenMapBackfillRunner.__new__(mod.TokenMapBackfillRunner)
    runner.apply, runner.language_code, runner.language_id = apply, 'zh', 1
    runner.limit, runner.force, runner.create_missing = 0, False, True
    runner.sense_generator = None
    runner.db = _RecordingDB()
    runner.stats = {'processed': 0, 'skipped': 0, 'failed': 0, 'matched_reverse': 0,
                    'matched_cache': 0, 'unmatched': 0, 'created': 0}
    created = []
    monkeypatch.setattr(runner, '_preload_caches', lambda: None)
    monkeypatch.setattr(runner, '_get_tests', lambda: [
        {'id': 't1', 'slug': 's1', 'transcript': 'abc', 'vocab_sense_ids': []}])
    monkeypatch.setattr(runner, '_build_token_map', lambda transcript, ids: ([['abc', 0]], [(0, 'abc')]))
    monkeypatch.setattr(runner, '_create_vocab_and_sense', lambda lemma, transcript: created.append(lemma) or 7)
    return runner, created


def test_backfill_token_maps_writes_nothing_without_apply(monkeypatch):
    runner, created = _token_map_runner(monkeypatch, apply=False)
    assert runner.run() is True
    assert runner.db.writes == [] and created == []
    assert runner.stats['processed'] == 1


def test_backfill_token_maps_writes_with_apply(monkeypatch):
    runner, created = _token_map_runner(monkeypatch, apply=True)
    assert runner.run() is True
    assert created == ['abc']
    assert runner.db.writes == [('tests', {'vocab_token_map': [['abc', 7]]})]


class _BulkDB:
    """Records bulk_update calls; refuses any chunk that holds ``bad_id``."""

    def __init__(self, bad_id=None):
        self.bad_id, self.calls = bad_id, []

    def rpc(self, name, params):
        assert name == 'bulk_update'
        self.calls.append((params['p_table'], [r['id'] for r in params['p_rows']]))
        return self

    def execute(self):
        ids = self.calls[-1][1]
        if self.bad_id in ids:
            raise RuntimeError('refused')
        return type('Result', (), {'data': len(ids)})()


def test_bulk_update_sends_chunks_and_goes_on_after_a_refused_one():
    rows = [{'id': i, 'reading': str(i)} for i in range(7)]
    db = _BulkDB(bad_id=4)
    assert _common.bulk_update(db, 'dim_vocabulary', rows, chunk=3) == (4, 3)
    assert db.calls == [('dim_vocabulary', [0, 1, 2]), ('dim_vocabulary', [3, 4, 5]), ('dim_vocabulary', [6])]
    assert _common.bulk_update(_BulkDB(), 'dim_vocabulary', []) == (0, 0)


def test_strict_bulk_update_stops_at_a_refused_chunk():
    db = _BulkDB(bad_id=1)
    with pytest.raises(RuntimeError, match='refused'):
        _common.bulk_update(db, 'tests', [{'id': i, 'x': 1} for i in range(4)], chunk=2, strict=True)
    assert len(db.calls) == 1


def test_bulk_update_names_the_function_the_migration_creates():
    sql = open(os.path.join(_common.ROOT, 'migrations', 'bulk_update_rpc.sql'), encoding='utf-8').read()
    assert 'FUNCTION public.bulk_update(p_table text, p_rows jsonb)' in sql
