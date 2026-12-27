"""word_assets.content in Storage (ADR-083): modes, hydration, writes, backfill."""

import copy
import json

import pytest

from services import word_asset_content as wac
from services.exercise_content.backends import InMemoryBackend


# ---------------------------------------------------------------------------
# A tiny in-memory word_assets table behind the supabase-py query shape
# ---------------------------------------------------------------------------

class _Q:
    def __init__(self, table, op='select', values=None):
        self.t, self.op, self.values = table, op, values
        self.filters, self._limit, self._order = [], None, []
        self._negate = False

    # chain
    def select(self, cols):
        self.cols = [c.strip() for c in cols.split(',')]
        return self

    @property
    def not_(self):
        self._negate = True
        return self

    def _add(self, fn):
        neg, self._negate = self._negate, False
        self.filters.append((lambda r: not fn(r)) if neg else fn)
        return self

    def eq(self, c, v):
        return self._add(lambda r: r.get(c) == v)

    def in_(self, c, vs):
        return self._add(lambda r: r.get(c) in vs)

    def gt(self, c, v):
        return self._add(lambda r: r.get(c) > v)

    def is_(self, c, v):
        assert v == 'null'
        return self._add(lambda r: r.get(c) is None)

    def order(self, c):
        self._order.append(c)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        rows = [r for r in self.t.rows if all(f(r) for f in self.filters)]
        if self.op == 'update':
            for r in rows:
                r.update(copy.deepcopy(self.values))
            return type('R', (), {'data': rows})()
        for c in reversed(self._order):
            rows.sort(key=lambda r: r[c])
        if self._limit:
            rows = rows[:self._limit]
        out = [{c: copy.deepcopy(r.get(c)) for c in self.cols} for r in rows]
        return type('R', (), {'data': out})()


class _Table:
    def __init__(self, rows):
        self.rows = rows

    def select(self, cols):
        return _Q(self).select(cols)

    def update(self, values, returning=None):
        return _Q(self, 'update', values)


class FakeDB:
    def __init__(self, rows):
        self.t = _Table(rows)
        self.rpcs = []

    def table(self, name):
        assert name == 'word_assets'
        return self.t

    def rpc(self, name, params):
        self.rpcs.append((name, params))
        if name == 'word_assets_move_content':
            n = 0
            for r in self.t.rows:
                exp = params['p_expected']
                if (r['sense_id'] == params['p_sense_id'] and r['content'] is not None
                        and r['asset_type'] in exp and r['content'] == exp[r['asset_type']]):
                    if r['asset_type'] == 'prompt1_core':
                        r['sentence_n'] = len(r['content'].get('sentences') or [])
                    r['content'], r['content_path'] = None, params['p_path']
                    n += 1
            return type('R', (), {'execute': lambda self: type('X', (), {'data': n})()})()
        raise AssertionError(name)


def _row(i, sense, atype, content, lang=1, path=None):
    return {'id': i, 'sense_id': sense, 'language_id': lang, 'asset_type': atype,
            'content': content, 'content_path': path, 'sentence_n': None}


@pytest.fixture
def store(monkeypatch):
    b = InMemoryBackend()
    wac.set_backend(b)
    yield b
    wac.reset_state()


# ---------------------------------------------------------------------------
# Modes and columns
# ---------------------------------------------------------------------------

def test_columns_always_name_content_path():
    assert wac.columns('asset_type, content') == 'asset_type, content, content_path'


def test_paths_are_content_addressed():
    a = wac.encode({'x': {'b': 1, 'a': 2}})
    assert a == wac.encode({'x': {'a': 2, 'b': 1}})  # key order does not matter
    p = wac.path_for(3, 42, a)
    assert p.startswith('ja/42.') and p.endswith('.json')
    assert p != wac.path_for(3, 42, wac.encode({'x': 1}))


# ---------------------------------------------------------------------------
# Hydration
# ---------------------------------------------------------------------------

def test_hydrate_fills_null_content_and_inline_wins(store):
    path = wac.put_bundle(1, 7, {'prompt1_core': {'s': 1}, 'llm_types_A': {'t': 2}})
    rows = [_row(1, 7, 'prompt1_core', None, path=path),
            _row(2, 7, 'llm_types_A', {'inline': True}, path=path)]
    wac.hydrate(rows)
    assert rows[0]['content'] == {'s': 1}
    assert rows[1]['content'] == {'inline': True}
    assert store.calls_for('get') == [path]  # one read per file


def test_hydrated_values_are_private_copies(store):
    path = wac.put_bundle(1, 7, {'prompt1_core': {'s': [1]}})
    a = wac.hydrate([_row(1, 7, 'prompt1_core', None, path=path)])[0]
    a['content']['s'].append(2)
    b = wac.hydrate([_row(1, 7, 'prompt1_core', None, path=path)])[0]
    assert b['content'] == {'s': [1]}


def test_missing_file_leaves_none_or_raises_when_strict(store):
    rows = [_row(1, 7, 'prompt1_core', None, path='zh/7.0000000000000000.json')]
    assert wac.hydrate(rows)[0]['content'] is None
    with pytest.raises(wac.WordAssetContentError):
        wac.hydrate([_row(1, 7, 'prompt1_core', None, path='zh/7.0000000000000000.json')], strict=True)


def test_tampered_file_is_refused(store):
    good = wac.encode({'prompt1_core': {'s': 1}})
    path = wac.path_for(1, 7, good)
    store.seed(path, wac.encode({'prompt1_core': {'s': 'evil'}}))
    assert wac.hydrate([_row(1, 7, 'prompt1_core', None, path=path)])[0]['content'] is None


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------

def test_a_new_asset_goes_to_storage_and_the_row_keeps_only_its_path(store):
    db = FakeDB([])
    fields = wac.fields_for_rows(db, 1, 1, {'prompt1_core': {'sentences': [1, 2]}})['prompt1_core']
    assert fields['content'] is None and fields['sentence_n'] == 2
    assert wac.read_bundle(fields['content_path']) == {'prompt1_core': {'sentences': [1, 2]}}


def test_the_sense_file_is_rewritten_and_siblings_are_repointed(store):
    old = wac.put_bundle(1, 7, {'prompt1_core': {'sentences': [1]}, 'llm_types_A': {'old': 1}})
    db = FakeDB([_row(1, 7, 'prompt1_core', None, path=old),
                 _row(2, 7, 'llm_types_A', None, path=old),
                 _row(3, 7, 'prompt2_exercises_A', {'inline': 1})])
    fields = wac.fields_for_rows(db, 7, 1, {'llm_types_A': {'new': 2}})['llm_types_A']
    new = fields['content_path']
    assert fields['content'] is None and new != old
    assert wac.read_bundle(new) == {'prompt1_core': {'sentences': [1]}, 'llm_types_A': {'new': 2},
                                    'prompt2_exercises_A': {'inline': 1}}
    by_type = {r['asset_type']: r for r in db.t.rows}
    assert by_type['prompt1_core']['content_path'] == new
    assert by_type['prompt2_exercises_A']['content_path'] == new
    assert by_type['prompt2_exercises_A']['content'] is None
    assert store.exists(old)  # never deleted here


def test_a_write_refuses_when_a_sibling_cannot_be_read(store):
    db = FakeDB([_row(1, 7, 'prompt1_core', None, path='zh/7.0000000000000000.json')])
    with pytest.raises(wac.WordAssetContentError):
        wac.fields_for_rows(db, 7, 1, {'llm_types_A': {'new': 2}})
    assert store.paths() == []
    assert db.t.rows[0]['content_path'] == 'zh/7.0000000000000000.json'


def test_a_batch_of_assets_writes_one_file(store):
    db = FakeDB([_row(1, 7, 'prompt1_core', None, path=wac.put_bundle(1, 7, {'prompt1_core': {'s': 1}}))])
    before = len(store.paths())
    fields = wac.fields_for_rows(db, 7, 1, {'llm_types_A': {'a': 1}, 'llm_types_B': {'b': 2}})
    assert len(store.paths()) == before + 1
    paths = {f['content_path'] for f in fields.values()} | {db.t.rows[0]['content_path']}
    assert len(paths) == 1
    assert wac.read_bundle(paths.pop()) == {'prompt1_core': {'s': 1}, 'llm_types_A': {'a': 1},
                                            'llm_types_B': {'b': 2}}


# ---------------------------------------------------------------------------
# Renderer: an unreadable asset is treated as missing
# ---------------------------------------------------------------------------

def test_renderer_load_assets_hydrates_and_drops_unreadable(store):
    from services.vocabulary_ladder.exercise_renderer import LadderExerciseRenderer
    path = wac.put_bundle(1, 7, {'prompt1_core': {'s': 1}})
    db = FakeDB([dict(_row(1, 7, 'prompt1_core', None, path=path), is_valid=True),
                 dict(_row(2, 7, 'llm_types_A', None, path='zh/7.0000000000000000.json'), is_valid=True)])
    r = LadderExerciseRenderer.__new__(LadderExerciseRenderer)
    r.db = db
    assert r._load_assets(7) == {'prompt1_core': {'s': 1}}


def test_renderer_reads_asset_ids_from_the_same_query(store):
    """DB review fix 12: one word_assets read per render, not two."""
    from services.vocabulary_ladder.exercise_renderer import LadderExerciseRenderer
    path = wac.put_bundle(1, 7, {'prompt1_core': {'s': 1}})
    db = FakeDB([dict(_row(1, 7, 'prompt1_core', None, path=path), is_valid=True),
                 dict(_row(2, 7, 'llm_types_A', None, path='zh/7.0000000000000000.json'), is_valid=True)])
    calls = []
    real_table = db.table
    db.table = lambda name: calls.append(name) or real_table(name)
    r = LadderExerciseRenderer.__new__(LadderExerciseRenderer)
    r.db = db
    r._load_assets(7)
    # The unreadable asset is left out of the content but keeps its id.
    assert r._load_asset_ids(7) == {'prompt1_core': 1, 'llm_types_A': 2}
    assert calls == ['word_assets']
    # Another sense is not answered from this one's ids.
    assert r._load_asset_ids(8) == {}
    assert calls == ['word_assets', 'word_assets']


# ---------------------------------------------------------------------------
# Backfill
# ---------------------------------------------------------------------------

def _seeded_db():
    rows = []
    i = 0
    for sense in (5, 6, 9):
        for atype in ('prompt1_core', 'llm_types_A'):
            i += 1
            content = {'sentences': [1, 2, 3]} if atype == 'prompt1_core' else {'k': sense}
            rows.append(_row(i, sense, atype, content, lang=3))
    return FakeDB(rows)


def test_backfill_groups_rows_by_sense_across_pages(monkeypatch):
    from scripts import backfill_word_asset_content as bf
    monkeypatch.setattr(bf, 'PAGE', 3)
    monkeypatch.setattr(bf, '_has_path_column', True)
    groups = [(sid, [r['id'] for r in rows]) for sid, rows in bf.iter_senses(_seeded_db())]
    assert groups == [(5, [1, 2]), (6, [3, 4]), (9, [5, 6])]


def test_backfill_dry_run_writes_nothing(monkeypatch, store):
    from scripts import backfill_word_asset_content as bf
    monkeypatch.setattr(bf, '_has_path_column', True)
    db = _seeded_db()
    before = copy.deepcopy(db.t.rows)
    assert bf.run_move(db, type('A', (), {'apply': False, 'max_senses': None, 'after_sense': None})()) == 0
    assert db.t.rows == before and store.paths() == [] and db.rpcs == []


def test_backfill_apply_then_verify_then_restore(monkeypatch, store):
    from scripts import backfill_word_asset_content as bf
    monkeypatch.setattr(bf, '_has_path_column', True)
    db = _seeded_db()
    original = {(r['sense_id'], r['asset_type']): copy.deepcopy(r['content']) for r in db.t.rows}
    args = type('A', (), {'apply': True, 'max_senses': None, 'after_sense': None})()

    assert bf.run_move(db, args) == 0
    assert all(r['content'] is None and r['content_path'] for r in db.t.rows)
    assert {r['sentence_n'] for r in db.t.rows if r['asset_type'] == 'prompt1_core'} == {3}
    assert len(store.paths()) == 3                      # one file per sense
    assert all(p.startswith('ja/') for p in store.paths())

    assert bf.run_verify(db, args) == 0
    hydrated = wac.hydrate(copy.deepcopy(db.t.rows), strict=True)
    assert {(r['sense_id'], r['asset_type']): r['content'] for r in hydrated} == original


def test_backfill_after_sense_starts_the_listing_there(monkeypatch, store):
    from scripts import backfill_word_asset_content as bf
    monkeypatch.setattr(bf, '_has_path_column', True)
    db = _seeded_db()
    args = type('A', (), {'apply': True, 'max_senses': None, 'after_sense': 5})()
    assert bf.run_move(db, args) == 0
    assert {r['sense_id'] for r in db.t.rows if r['content'] is None} == {6, 9}


def test_backfill_leaves_a_row_that_changed_after_the_read(monkeypatch, store):
    from scripts import backfill_word_asset_content as bf
    db = _seeded_db()
    rows = [r for r in db.t.rows if r['sense_id'] == 5]
    snapshot = copy.deepcopy(rows)
    rows[1]['content'] = {'regenerated': True}          # a regen lands between read and move
    _, _, moved = bf.move_sense(db, 5, snapshot, apply=True)
    assert moved == 1
    assert rows[1]['content'] == {'regenerated': True} and rows[1]['content_path'] is None


def test_verify_flags_a_broken_pointer(monkeypatch, store):
    from scripts import backfill_word_asset_content as bf
    monkeypatch.setattr(bf, '_has_path_column', True)
    db = FakeDB([_row(1, 5, 'prompt1_core', None, path='zh/5.0000000000000000.json')])
    assert bf.run_verify(db, type('A', (), {'max_senses': None})()) == 1


def test_bundle_json_round_trips_cjk():
    data = wac.encode({'prompt1_core': {'s': '汉字かな'}})
    assert '汉字かな' in data.decode('utf-8')
    assert json.loads(data) == {'prompt1_core': {'s': '汉字かな'}}


def test_orphans_deletes_only_old_unreferenced_files(monkeypatch, store, capsys):
    from datetime import datetime, timedelta, timezone
    from scripts import backfill_word_asset_content as bf
    monkeypatch.setattr(bf, '_has_path_column', True)
    used, old, new = 'ja/5.aaaa.json', 'ja/5.bbbb.json', 'zh/6.cccc.json'
    long_ago = datetime.now(timezone.utc) - timedelta(days=1)
    store.seed(used, b'{}', created_at=long_ago)
    store.seed(old, b'{}', created_at=long_ago)
    store.seed(new, b'{}')
    db = FakeDB([_row(1, 5, 'prompt1_core', None, lang=3, path=used)])

    assert bf.run_orphans(db, type('A', (), {'apply': False})()) == 0
    assert sorted(store.paths()) == [used, old, new]
    assert bf.run_orphans(db, type('A', (), {'apply': True})()) == 0
    assert sorted(store.paths()) == [used, new]
    assert '1 unreferenced; 1 more left because they are new' in capsys.readouterr().out


def test_the_pipeline_writes_one_file_for_a_batch_of_rows(store):
    from services.vocabulary_ladder.asset_pipeline import VocabAssetPipeline
    upserts = []

    class DB(FakeDB):
        def table(self, name):
            table = super().table(name)
            table.upsert = lambda row, **kw: type('B', (), {'execute': lambda self: upserts.append(row)})()
            return table

    pipeline = VocabAssetPipeline.__new__(VocabAssetPipeline)
    pipeline.db = DB([])
    pipeline._store_assets(7, 1, 'batch', [
        {'asset_type': kind, 'content': {'k': kind}, 'model_used': 'm'}
        for kind in ('prompt1_core', 'llm_types_A', 'llm_types_B')])
    assert len(store.paths()) == 1
    assert [r['asset_type'] for r in upserts] == ['prompt1_core', 'llm_types_A', 'llm_types_B']
    assert {r['content_path'] for r in upserts} == set(store.paths())
