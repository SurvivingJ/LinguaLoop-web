"""The offline upload package carries word-asset content (ADR-083).

Content lives in Storage, which the offline run cannot reach. The capture used
to fail on the upload and drop the row, so a package held no assets at all.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CAPTURE = '''
from services.vocabulary_ladder.asset_pipeline import VocabAssetPipeline
import services.supabase_factory as sf
p = VocabAssetPipeline.__new__(VocabAssetPipeline)
p.db = sf.get_supabase_admin()
p._store_asset(7, 3, 'prompt1_core', {'sentences': [1, 2, 3]}, 'm', 'b1')
p._store_asset(7, 3, 'prompt3_transforms', {'t': 1}, 'm', 'b1')
'''


def _run(args, tmp_path):
    done = subprocess.run(
        [sys.executable, *map(str, args)], cwd=ROOT, capture_output=True, text=True,
        env={'PATH': '/usr/bin:/bin', 'LINGUADOJO_SKIP_DOTENV': '1',
             'OFFLINE_SNAP': str(tmp_path / 'snap')})
    assert done.returncode == 0, done.stderr


def test_content_survives_capture_and_packaging(tmp_path):
    snap = tmp_path / 'snap'
    snap.mkdir()
    # The sense already has an asset, so the uploader also tries to repoint it.
    (snap / 'word_assets.json').write_text(json.dumps([
        {'sense_id': 7, 'language_id': 3, 'asset_type': 'prompt2_exercises', 'content': {'old': 1}}]))
    script = tmp_path / 'capture.py'
    script.write_text(CAPTURE)
    _run(['scratch_offline/run.py', script], tmp_path)

    writes = [json.loads(line) for line in (snap / 'writes.jsonl').read_text().splitlines()]
    assert [w['op'] for w in writes] == ['upsert', 'upsert']
    assert writes[0]['payload']['content'] == {'sentences': [1, 2, 3]}

    out = tmp_path / 'package'
    _run(['scratch_offline/package_upload.py', snap / 'writes.jsonl', out], tmp_path)

    files = list((out / 'word-asset-content').rglob('*.json'))
    assert len(files) == 1
    assert json.loads(files[0].read_text()) == {
        'prompt1_core': {'sentences': [1, 2, 3]}, 'prompt3_transforms': {'t': 1}}
    path = files[0].relative_to(out / 'word-asset-content').as_posix()
    sql = (out / 'apply_all.sql').read_text()
    assert sql.count('INSERT INTO word_assets') == 2
    assert path in sql and 'storage.objects' in sql and 'UPDATE word_assets' not in sql
    assert sql.index('RAISE EXCEPTION') < sql.index('INSERT INTO word_assets')


def test_uploading_a_package_twice_is_harmless(tmp_path):
    from scratch_offline.upload_asset_files import upload
    from services import word_asset_content
    from services.exercise_content.backends import InMemoryBackend

    target = tmp_path / 'word-asset-content' / 'ja' / '7.abc.json'
    target.parent.mkdir(parents=True)
    target.write_text('{}')
    backend = InMemoryBackend()
    word_asset_content.set_backend(backend)
    try:
        assert upload(tmp_path) == (1, 0)
        assert upload(tmp_path) == (0, 1)
    finally:
        word_asset_content.set_backend(None)
    assert backend.paths() == ['ja/7.abc.json']
