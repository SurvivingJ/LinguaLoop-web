"""scratch_offline/nt_snapshot.py: word_assets content that lives in Storage (ADR-083) is read back."""

import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scratch_offline'))
import nt_snapshot as ns  # noqa: E402

from services import word_asset_content as wac  # noqa: E402
from services.exercise_content.backends import InMemoryBackend  # noqa: E402


@pytest.fixture
def storage():
    backend = InMemoryBackend()
    wac.set_backend(backend)
    yield backend
    wac.set_backend(None)


def _row(i, **kw):
    base = {'id': i, 'sense_id': 7, 'language_id': 1, 'asset_type': 'prompt1_core',
            'content': None, 'content_path': None, 'is_valid': True}
    base.update(kw)
    return base


def test_the_query_selects_content_path():
    assert 'content_path' in ns.TABLES['word_assets'][1]
    assert 'content_path' in ns.select('word_assets', 1)


def test_moved_rows_are_filled_from_storage_and_lose_content_path(storage):
    bundle = {'prompt1_core': {'sentences': ['a', 'b']}, 'exercises': {'x': 1}}
    path = wac.put_bundle(1, 7, bundle)
    rows = [_row(1, content_path=path),
            _row(2, asset_type='exercises', content_path=path),
            _row(3, content={'inline': True})]
    out = ns.hydrate_rows('word_assets', rows)
    assert [r['content'] for r in out] == [{'sentences': ['a', 'b']}, {'x': 1}, {'inline': True}]
    assert all('content_path' not in r for r in out)


def test_a_file_that_cannot_be_read_stops_the_run(storage):
    with pytest.raises(wac.WordAssetContentError):
        ns.hydrate_rows('word_assets', [_row(1, content_path='zh/7.0123456789abcdef.json')])


def test_other_tables_pass_through_untouched():
    rows = [{'id': 1, 'content': None, 'content_path': 'p'}]
    assert ns.hydrate_rows('tests', rows) is rows


def test_add_writes_hydrated_rows(storage, tmp_path, monkeypatch):
    monkeypatch.setattr(ns, 'SNAP', str(tmp_path))
    path = wac.put_bundle(1, 7, {'prompt1_core': {'k': 'v'}})
    result = json.dumps([{'word_assets': json.dumps([_row(1, content_path=path)])}])
    monkeypatch.setattr(sys, 'stdin', io.StringIO(result))
    ns.cmd_add(type('A', (), {'files': ['-']})())
    stored = json.loads((tmp_path / 'word_assets.json').read_text())
    assert stored == [{'id': 1, 'sense_id': 7, 'language_id': 1, 'asset_type': 'prompt1_core',
                       'content': {'k': 'v'}, 'is_valid': True}]
