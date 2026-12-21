"""dim_character_components: loaded once per process, keyset-paged, file first."""

import gzip
import json

import pytest

from services.vocabulary_ladder.deterministic import lexicon as lexmod


class _Query:
    def __init__(self, table):
        self.table = table
        self.after = None
        self.n = None

    def select(self, *_):
        return self

    def gt(self, col, value):
        assert col == 'character'
        self.after = value
        return self

    def order(self, col):
        assert col == 'character'
        return self

    def limit(self, n):
        self.n = n
        return self

    def range(self, *_):  # pragma: no cover - the old OFFSET path must not come back
        raise AssertionError('OFFSET paging used')

    def execute(self):
        self.table.calls.append(self.after)
        rows = sorted(self.table.rows, key=lambda r: r['character'])
        if self.after is not None:
            rows = [r for r in rows if r['character'] > self.after]
        return type('R', (), {'data': rows[:self.n]})()


class _DB:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def table(self, name):
        assert name == 'dim_character_components'
        return _Query(self)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(lexmod, 'COMPONENTS_FILE', str(tmp_path / 'absent.json.gz'))
    monkeypatch.delenv('CHARACTER_COMPONENTS_FILE', raising=False)
    lexmod.reset_cache()
    yield
    lexmod.reset_cache()


def _rows(n):
    return [{'character': chr(0x4E00 + i), 'components': [chr(0x4E00 + i + 1)]} for i in range(n)]


def test_keyset_pages_through_the_table(monkeypatch):
    monkeypatch.setattr(lexmod, '_PAGE', 10)
    db = _DB(_rows(25))
    mapping = lexmod._load_components(db)
    assert len(mapping) == 25
    # Pages start after the last character of the previous page.
    assert db.calls == [None, chr(0x4E00 + 9), chr(0x4E00 + 19)]


def test_loaded_once_for_every_language(monkeypatch):
    monkeypatch.setattr(lexmod, '_PAGE', 10)
    db = _DB(_rows(25))
    first = lexmod._load_components(db)
    second = lexmod._load_components(db)
    assert first is second
    assert len(db.calls) == 3


def test_empty_table_is_not_cached():
    db = _DB([])
    assert lexmod._load_components(db) == {}
    db.rows = _rows(3)
    assert len(lexmod._load_components(db)) == 3


def test_unavailable_table_gives_empty():
    class Broken:
        def table(self, name):
            raise RuntimeError('relation does not exist')
    assert lexmod._load_components(Broken()) == {}


def test_file_wins_over_the_table(tmp_path, monkeypatch):
    path = tmp_path / 'components.json.gz'
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        json.dump({'张': ['弓', '长'], '章': ['立', '早']}, f, ensure_ascii=False)
    monkeypatch.setenv('CHARACTER_COMPONENTS_FILE', str(path))
    db = _DB(_rows(5))
    mapping = lexmod._load_components(db)
    assert mapping == {'张': {'弓', '长'}, '章': {'立', '早'}}
    assert db.calls == []


def test_unreadable_file_falls_back_to_table(tmp_path, monkeypatch):
    path = tmp_path / 'bad.json.gz'
    path.write_bytes(b'not gzip')
    monkeypatch.setenv('CHARACTER_COMPONENTS_FILE', str(path))
    assert len(lexmod._load_components(_DB(_rows(4)))) == 4


def test_builder_round_trip(tmp_path, monkeypatch):
    from scripts import build_character_components_file as builder
    monkeypatch.setattr(lexmod, '_PAGE', 2)
    mapping = builder.build(_DB(_rows(5)))
    out = tmp_path / 'out.json.gz'
    builder.write(mapping, str(out))
    monkeypatch.setenv('CHARACTER_COMPONENTS_FILE', str(out))
    loaded = lexmod._load_components(_DB([]))
    assert loaded == {c: set(v) for c, v in mapping.items()}
