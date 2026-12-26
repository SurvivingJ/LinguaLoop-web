"""scripts/apply_zh_hsk_exercises.py finds live meanings, never overwrites, and its pack is whole."""

import copy
import json
from types import SimpleNamespace

import pytest

from scripts import apply_zh_hsk_exercises as mod


class Query:
    def __init__(self, rows):
        self.rows = rows

    def select(self, *_):
        return self

    def limit(self, n):
        return Query(self.rows[:n])

    def eq(self, key, value):
        return Query([r for r in self.rows if r[key] == value])

    def in_(self, key, values):
        return Query([r for r in self.rows if r[key] in values])

    def execute(self):
        return self

    @property
    def data(self):
        return self.rows


class DB:
    def __init__(self, **tables):
        self.tables = tables

    def table(self, name):
        return Query(self.tables.get(name, []))


def _sense(sid, definition, rank=1):
    return {'id': sid, 'vocab_id': 1, 'definition': definition, 'sense_rank': rank,
            'definition_language_id': 1, 'definition_level': 'standard'}


def _db(**extra):
    return DB(dim_vocabulary=[{'id': 1, 'lemma': '月', 'language_id': 1}],
              dim_word_senses=[_sense(5, 'a'), _sense(6, 'b', 2)], **extra)


def test_resolve_by_id_or_definition():
    index = [{'word': '月', 'level': '1', 'sense_id': 5}, {'word': '月', 'level': '1', 'definition': 'b'},
             {'word': '月', 'level': '1', 'definition': 'gone'}, {'word': '无', 'level': '1', 'sense_id': 5}]
    found, missing = mod.resolve(_db(), index)
    assert [s['id'] for _, s in found] == [5, 6]
    assert missing == index[2:]


def test_taken_by_content_or_by_questions():
    db = _db(word_assets=[{'sense_id': 5, 'asset_type': 'prompt1_core'}],
             exercises=[{'id': 'x', 'word_sense_id': 6}])
    assert mod.taken(db, [5, 6, 7]) == {5, 6}


@pytest.fixture(autouse=True)
def _hsk_pack():
    yield
    mod.use_pack('hsk')


@pytest.mark.parametrize('pack', sorted(mod.PACKS))
def test_new_sets_are_whole(pack):
    mod.use_pack(pack)
    assert {e['level'] for e in mod.read_index()} <= set(mod.PACKS[pack][2])
    seen = set()
    for row in mod.read_new():
        key = (row['word'], row.get('sense_id'), row.get('definition'))
        assert key not in seen and bool(row.get('sense_id')) != bool(row.get('definition')), key
        seen.add(key)
        assert not mod.problems(row['assets']), key


def test_index_and_corrections_agree():
    index = mod.read_index()
    stored = {e['sense_id'] for e in index if e['stored']}
    assert stored and len(stored) == sum(e['stored'] for e in index)
    fixes = list(mod.read_jsonl('corrections.jsonl'))
    assert {f['sense_id'] for f in fixes} <= stored
    assert {f['asset_type'] for f in fixes} <= set(mod.ASSET_TYPES)
    assert len({(f['sense_id'], f['asset_type']) for f in fixes}) == len(fixes)


def test_stored_sets_pass_the_app_checks():
    corrected = [f['sense_id'] for f in mod.read_jsonl('corrections.jsonl')][:5]
    sets = mod.load_stored(set(corrected))
    assert set(sets) == set(corrected)
    for assets in sets.values():
        assert not mod.problems(assets)
    broken = copy.deepcopy(next(iter(sets.values())))
    broken['prompt2_exercises_A']['level_3']['options'].pop()
    assert mod.problems(broken)


def test_judging_includes_content_that_was_already_loaded(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, 'read_index', lambda: [])
    loaded = mod.read_already_loaded()
    done = loaded[0]['sense_id']
    args = SimpleNamespace(level=None, limit=None, out=str(tmp_path), batch_size=1000)
    assert mod.cmd_judging(DB(exercises=[{'id': 'x', 'word_sense_id': done}]), args) == 0
    listed = json.loads((tmp_path / 'run_001/07_upload/batch_001.exercises.json').read_text())
    assert {r['sense_id'] for r in listed} == {e['sense_id'] for e in loaded} - {done}
