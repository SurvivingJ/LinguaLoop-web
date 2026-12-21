"""TASK-1330 — GET /api/tests/<identifier>/shadowing.

Route-level tests through the Flask client with the DB-touching helpers
monkeypatched on the route module (as tests/test_sentence_endpoints.py). The
test_sentence_audio table is not applied live yet; everything here is mocked.
"""

import json

import routes.tests.shadowing as sh
from services.concurrency import run_parallel as _real_run_parallel
from services.shadowing import line_text_hash

TEST = {
    'id': 't1', 'slug': 'cats', 'title': 'Cats', 'language_id': 3,
    'transcript': '本を読む。猫がいる。', 'transcript_hash': 'h1',
    'audio_url': 'https://cdn.example/cats.mp3',
    'furigana_payload': {'transcript': [
        {'kind': 'ruby', 'base': '本', 'rt': 'ほん'}, {'kind': 'plain', 'text': 'を'},
        {'kind': 'ruby', 'base': '読', 'rt': 'よ'}, {'kind': 'plain', 'text': 'む。'},
        {'kind': 'ruby', 'base': '猫', 'rt': 'ねこ'}, {'kind': 'plain', 'text': 'がいる。'},
    ]},
    'dim_languages': {'language_code': 'ja'},
}
ROWS = [
    {'id': 101, 'idx': 0, 'l2_text': '本を読む。', 'char_start': 0, 'char_end': 5,
     'transcript_hash': 'h1'},
    {'id': 102, 'idx': 1, 'l2_text': '猫がいる。', 'char_start': 5, 'char_end': 10,
     'transcript_hash': 'h1'},
]


def _json(resp):
    return json.loads(resp.data)


def _wire(monkeypatch, *, test=TEST, rows=ROWS, refs=None, clips=None, withheld=False):
    monkeypatch.setattr(sh, '_load_test', lambda db, ident: dict(test) if test else None)
    monkeypatch.setattr(sh, '_transcript_withheld_for', lambda db, uid, t: withheld)
    monkeypatch.setattr(sh, '_load_sentence_rows', lambda db, tid: rows)
    monkeypatch.setattr(sh, '_resolve_sentence_l1', lambda db, uid, code: 2)
    monkeypatch.setattr(sh, '_transcript_hash',
                        lambda db, tid: (test or {}).get('transcript_hash'))
    monkeypatch.setattr(sh, '_load_active_references', lambda db, ids, l1: refs or {})
    monkeypatch.setattr(sh, '_load_clip_rows', lambda db, ids: clips or [])


def _count_batches(monkeypatch):
    """Record run_parallel batch sizes while delegating to the real pool."""
    batches = []

    def counting(*calls):
        batches.append(len(calls))
        return _real_run_parallel(*calls)

    monkeypatch.setattr(sh, 'run_parallel', counting)
    return batches


def test_401_without_jwt(client):
    assert client.get('/api/tests/cats/shadowing').status_code == 401


def test_404_unknown_test(client, auth_headers, monkeypatch):
    _wire(monkeypatch, test=None)
    assert client.get('/api/tests/nope/shadowing', headers=auth_headers).status_code == 404


def test_409_while_todays_dictation_is_pending(client, auth_headers, monkeypatch):
    _wire(monkeypatch, withheld=True)
    resp = client.get('/api/tests/cats/shadowing', headers=auth_headers)
    assert resp.status_code == 409
    assert _json(resp)['error_code'] == 'DICTATION_PENDING'
    # Rows are read alongside the withheld check now; none of the text may
    # leak into the 409 body.
    assert '本を読む' not in resp.get_data(as_text=True)
    assert 'lines' not in _json(resp)


def test_reads_run_in_two_parallel_batches(client, auth_headers, monkeypatch):
    _wire(monkeypatch, refs={101: {'l1_text': 'I read a book.'}})
    batches = _count_batches(monkeypatch)
    resp = client.get('/api/tests/cats/shadowing', headers=auth_headers)
    assert resp.status_code == 200
    # withheld + rows + L1 + transcript hash, then references + clips.
    assert batches == [4, 2]
    data = _json(resp)
    assert [ln['text'] for ln in data['lines']] == ['本を読む。', '猫がいる。']
    assert data['lines'][0]['reference'] == 'I read a book.'


def test_unreadable_transcript_hash_uses_rows_as_they_are(client, auth_headers, monkeypatch):
    stale = [dict(r, transcript_hash='old') for r in ROWS]
    _wire(monkeypatch, rows=stale)
    monkeypatch.setattr(sh, '_transcript_hash', lambda db, tid: None)
    data = _json(client.get('/api/tests/cats/shadowing', headers=auth_headers))
    assert data['sentences_source'] == 'server'


def test_clip_table_missing_still_serves_lines(client, auth_headers, monkeypatch):
    real_load_clips = sh._load_clip_rows
    _wire(monkeypatch)

    class Boom:
        def table(self, name):
            raise RuntimeError('relation "test_sentence_audio" does not exist')

    monkeypatch.setattr(sh, '_load_clip_rows', lambda db, ids: real_load_clips(Boom(), ids))
    resp = client.get('/api/tests/cats/shadowing', headers=auth_headers)
    assert resp.status_code == 200
    data = _json(resp)
    assert data['clips_ready'] == 0
    assert [ln['text'] for ln in data['lines']] == ['本を読む。', '猫がいる。']


def test_lines_with_readings_references_and_no_clips(client, auth_headers, monkeypatch):
    _wire(monkeypatch, refs={101: {'l1_text': 'I read a book.'}})
    resp = client.get('/api/tests/cats/shadowing', headers=auth_headers)
    assert resp.status_code == 200
    data = _json(resp)
    assert data['language'] == 'ja'
    assert data['sentences_source'] == 'server'
    assert data['clips_ready'] == 0
    assert [ln['text'] for ln in data['lines']] == ['本を読む。', '猫がいる。']
    first = data['lines'][0]
    assert first['reference'] == 'I read a book.'
    assert first['reading'][0] == {'b': '本', 'r': 'ほん'}
    assert first['clips'] == {}
    assert data['lines'][1]['reference'] is None


def test_fresh_clips_are_returned_and_stale_ones_dropped(client, auth_headers, monkeypatch):
    clips = [
        {'sentence_id': 101, 'chunk_idx': 0, 'speed': 1.0, 'audio_url': 'https://a/0.mp3',
         'duration_ms': 1500, 'text_hash': line_text_hash('本を読む。')},
        {'sentence_id': 102, 'chunk_idx': 0, 'speed': 1.0, 'audio_url': 'https://a/1.mp3',
         'duration_ms': 1500, 'text_hash': 'stale'},
    ]
    _wire(monkeypatch, clips=clips)
    data = _json(client.get('/api/tests/cats/shadowing', headers=auth_headers))
    assert data['clips_ready'] == 1
    assert data['lines'][0]['clips']['1']['url'] == 'https://a/0.mp3'
    assert data['lines'][1]['clips'] == {}


def test_stale_or_missing_rows_fall_back_to_a_split(client, auth_headers, monkeypatch):
    stale = [dict(r, transcript_hash='old') for r in ROWS]
    _wire(monkeypatch, rows=stale)
    data = _json(client.get('/api/tests/cats/shadowing', headers=auth_headers))
    assert data['sentences_source'] == 'split'
    assert [ln['text'] for ln in data['lines']] == ['本を読む。', '猫がいる。']
    assert all(ln['clips'] == {} for ln in data['lines'])


def test_clip_read_error_means_no_clips():
    class Boom:
        def table(self, name):
            raise RuntimeError('relation "test_sentence_audio" does not exist')

    assert sh._load_clip_rows(Boom(), [1, 2]) == []
    assert sh._load_clip_rows(Boom(), [None]) == []
    assert sh._transcript_hash(Boom(), 't1') is None
