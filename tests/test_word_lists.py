"""Exam word lists: the Storage reader (services/vocabulary/word_lists.py), the builder's matching
rules (scripts/build_word_lists.py), list coverage in the summary and the goal-path routes
(report tech §2.8, §6.2, §8; ADR-054).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import routes.knowledge as knowledge_routes
from middleware.auth import clear_auth_cache
from scripts import build_word_lists as builder
from services import optional_rpc
from services.exercise_content.backends import InMemoryBackend
from services.exercise_content.store import ContentStorageError
from services.vocabulary import knowledge_path, knowledge_report as kr, word_lists
from tests._knowledge_fakes import FRAMES, USER, FakeDB, de6_summary_rpc, tier_row

AUTH = {'Authorization': 'Bearer learner-token'}
PATH = 'word-lists/jlpt_waller/v1.json'


def _doc(**overrides) -> dict:
    """A small JLPT file: N5 = four words (one not in the dictionary), N4 = one."""
    doc = {
        'schema': 1, 'list_code': 'jlpt_waller', 'name': 'JLPT', 'edition': 'community lists',
        'is_official': False, 'language_id': 3, 'level_codes': ['N5', 'N4'],
        'source_url': 'https://example.org/jlpt', 'source_sha256': 'a' * 64, 'licence': 'CC BY',
        'attribution': 'JLPT words: Jonathan Waller (CC BY).', 'allow_export': True,
        'built_at': '2026-12-22T00:00:00Z', 'built_from': {},
        'entries': [[1, '猫', 'ねこ', 1, 1], [1, '犬', 'いぬ', 2, 1], [1, '鳥', 'とり', 3, 1],
                    [1, '謎', 'なぞ', None, None], [2, '川', 'かわ', 4, 1]],
    }
    doc.update(overrides)
    return doc


def _store(doc=None, path=PATH):
    backend = InMemoryBackend()
    if doc is not None:
        backend.seed(path, json.dumps(doc).encode('utf-8'))
    clock = [0.0]
    return word_lists.WordListStore(backend, clock=lambda: clock[0]), backend, clock


# ---------------------------------------------------------------- reader

def test_latest_takes_the_highest_version_as_a_number_and_caches_it():
    store, backend, clock = _store(_doc(), 'word-lists/jlpt_waller/v9.json')
    backend.seed('word-lists/jlpt_waller/v10.json', json.dumps(_doc(name='JLPT 10')).encode())
    backend.seed('word-lists/jlpt_waller/notes.txt', b'x')
    first = store.latest('jlpt_waller')
    assert (first.version, first.name) == (10, 'JLPT 10')
    assert store.latest('jlpt_waller') is first
    assert backend.calls_for('list') == ['word-lists/jlpt_waller']
    clock[0] += word_lists.RECHECK_S
    assert store.latest('jlpt_waller') is first                 # same version: not downloaded again
    assert len(backend.calls_for('get')) == 1


def test_no_file_is_none_and_is_looked_for_again_soon():
    store, backend, clock = _store()
    assert store.latest('jlpt_waller') is None
    backend.seed(PATH, json.dumps(_doc()).encode())
    assert store.latest('jlpt_waller') is None
    clock[0] += word_lists.RETRY_AFTER_FAILURE_S
    assert store.latest('jlpt_waller').version == 1


def test_a_storage_failure_serves_the_cached_file_or_raises():
    store, backend, clock = _store(_doc())
    backend.fail_next('list', ContentStorageError('down'))
    with pytest.raises(word_lists.WordListsUnavailable):
        store.latest('jlpt_waller')
    with pytest.raises(word_lists.WordListsUnavailable):
        store.latest('jlpt_waller')                             # inside the retry window: no new call
    assert len(backend.calls_for('list')) == 1
    clock[0] += word_lists.RETRY_AFTER_FAILURE_S
    cached = store.latest('jlpt_waller')
    clock[0] += word_lists.RECHECK_S
    backend.fail_next('list', ContentStorageError('down'))
    assert store.latest('jlpt_waller') is cached


@pytest.mark.parametrize('bad', [
    {'schema': 2}, {'list_code': 'hsk30_2025'}, {'language_id': 1}, {'entries': []},
    {'entries': [[3, '猫', None, 1, 1]]}, {'entries': [[1, '猫', None, 1, None]]},
])
def test_an_invalid_file_is_never_served(bad):
    store, _, _ = _store(_doc(**bad))
    with pytest.raises(word_lists.WordListsUnavailable):
        store.latest('jlpt_waller')


def test_an_unregistered_list_has_no_folder():
    with pytest.raises(ValueError):
        word_lists.folder_of('../exercise-content')


def test_word_list_totals_and_arrays():
    store, _, _ = _store(_doc())
    wl = store.latest('jlpt_waller')
    assert wl.totals() == [(4, 1), (1, 0)]
    assert wl.bucket_arrays() == ([1, 2, 3, 4], [1, 1, 1, 2])
    assert wl.level_vocab_ids(1) == [1, 2, 3]


# ---------------------------------------------------------------- builder

ROWS = [
    {'id': 1, 'lemma': '猫', 'reading': 'ねこ', 'frequency_rank': 4.0},
    {'id': 2, 'lemma': 'いい', 'reading': 'いい', 'frequency_rank': 5.0},
    {'id': 3, 'lemma': '円', 'reading': 'えん', 'frequency_rank': 4.5},
    {'id': 4, 'lemma': '取り消す', 'reading': 'とりけす', 'frequency_rank': 3.0},
    {'id': 5, 'lemma': 'かわいい', 'reading': 'かわいい', 'frequency_rank': 4.2},
    {'id': 6, 'lemma': '柿', 'reading': 'かき', 'frequency_rank': 2.0},
]


@pytest.mark.parametrize('form,reading,expected', [
    ('猫', 'ねこ', (1, 1)),
    ('いい; よい', 'いい; よい', (2, 2)),
    ('～円', 'えん', (3, 1)),
    ('えん', 'えん', (3, 3)),
    ('取消す', 'とりけす', (4, 4)),
    ('可愛い', 'かわいい', (5, 5)),
    ('牡蠣', 'かき', (None, None)),                              # a homophone is not the word
])
def test_japanese_matching(form, reading, expected):
    assert builder.Dictionary(ROWS).match_ja(form, reading) == expected


@pytest.mark.parametrize('form,expected', [
    ('爸爸|爸', (1, 1)), ('没（有）', (3, 1)), ('本1', (4, 1)), ('面条儿', (5, 6)), ('二', (None, None)),
])
def test_chinese_matching(form, expected):
    rows = [{'id': i, 'lemma': lemma, 'reading': None, 'frequency_rank': 3.0}
            for i, lemma in ((1, '爸爸'), (3, '没有'), (4, '本'), (5, '面条'))]
    assert builder.Dictionary(rows).match_zh(form) == expected


def test_build_orders_a_level_by_frequency_and_keeps_one_item_per_headword():
    source = [(2, '猫', 'ねこ'), (1, '柿', 'かき'), (1, '謎', 'なぞ'), (1, '猫', 'ねこ')]
    doc = builder.build('jlpt_waller', source, 'b' * 64, ROWS, '2026-12-22T00:00:00Z')
    word_lists.validate_word_list(doc, 'jlpt_waller')
    assert [(e[0], e[1], e[3]) for e in doc['entries']] == [(1, '猫', 1), (1, '柿', 6), (1, '謎', None)]
    assert doc['built_from'] == {'dictionary_max_vocab_id': 6, 'dictionary_lemma_count': 6}


def test_a_dictionary_word_is_listed_once_and_a_sound_alike_is_not_it():
    rows = [{'id': 1, 'lemma': 'そう', 'reading': 'そう', 'frequency_rank': 6.0},
            {'id': 2, 'lemma': '人', 'reading': 'ひと', 'frequency_rank': 5.0},
            {'id': 3, 'lemma': 'そば', 'reading': 'そば', 'frequency_rank': 4.0}]
    source = [(1, 'そう', 'そう'), (1, '人', 'ひと'), (1, '～人', '～じん'), (2, '僧', 'そう'),
              (2, '蕎麦', 'そば')]
    doc = builder.build('jlpt_waller', source, 'b' * 64, rows, '2026-12-22T00:00:00Z')
    word_lists.validate_word_list(doc, 'jlpt_waller')
    assert [(e[1], e[3], e[4]) for e in doc['entries']] == [
        ('そう', 1, 2), ('人', 2, 1),        # ～人 is the same dictionary word: listed once
        ('蕎麦', 3, 5),                      # nothing else spells そば, so the kana match stands
        ('僧', None, None)]                  # そう is spelled out above: the monk is another word


def test_the_pinned_mockup_parses_to_both_lists():
    path = builder.ROOT / 'wiki' / 'demos' / 'knowledge-report-goal-path.html'
    for code, size in (('hsk30_2025', 10896), ('jlpt_waller', 8034)):
        entries, digest = builder.read_source(path, code)
        assert len(entries) == size and digest == builder.MOCKUP_SHA256
        assert {level for level, _, _ in entries} == set(range(1, len(builder.SOURCES[code]['level_codes']) + 1))


# ---------------------------------------------------------------- coverage and level words

def _buckets(params):
    levels = sorted(set(params['p_level_idx']))
    return {'levels': [{'level_idx': i, 'in_dictionary': params['p_level_idx'].count(i),
                        'rated_known': 1 if i == 1 else 0, 'seen_not_rated': 1 if i == 1 else 0,
                        'no_evidence': params['p_level_idx'].count(i) - (2 if i == 1 else 0),
                        'other_meaning_only': 0} for i in levels]}


def _row(vocab_id, **kw):
    return {'vocab_id': vocab_id, 'lemma': f'word{vocab_id}', 'reading': 'よみ', 'gloss': 'meaning',
            'state': 'checked', 'app_rates_known': False, 'checks_correct': 0, 'checks_wrong': 0,
            'missed_recent': False, **kw}


def _db(rows=(), **rpc):
    results = {
        'knowledge_report_summary': de6_summary_rpc(), 'knowledge_frame_bands': FRAMES,
        'knowledge_list_buckets': _buckets,
        'knowledge_report_words': {'rows': list(rows), 'matching': len(rows), 'next_cursor': None},
        **rpc,
    }
    return FakeDB(rpc_results=results, tables={
        'users': [tier_row()],
        'dim_vocabulary': [{'id': 1, 'lemma': '猫', 'reading': 'ねこ'}, {'id': 2, 'lemma': '犬', 'reading': 'いぬ'},
                           {'id': 3, 'lemma': '鳥', 'reading': 'とり'}],
        'dim_word_senses': [
            {'id': 30, 'vocab_id': 3, 'sense_rank': 1, 'definition': 'とりの せつめい',
             'definition_language_id': 3, 'definition_level': 'simple', 'pronunciation': None},
            {'id': 31, 'vocab_id': 3, 'sense_rank': 1, 'definition': 'bird',
             'definition_language_id': 2, 'definition_level': 'standard', 'pronunciation': None}],
    })


@pytest.fixture()
def jlpt():
    store, backend, _ = _store(_doc())
    word_lists.set_default_store(store)
    optional_rpc.reset()
    kr.reset_frame_cache()
    yield backend
    optional_rpc.reset()
    kr.reset_frame_cache()


def test_the_summary_carries_each_level_of_the_list(jlpt, monkeypatch):
    monkeypatch.setattr(kr, '_billing_entitlements', lambda: None)
    db = _db()
    s = kr.summary(db, USER, 3, now=datetime(2026, 11, 17, tzinfo=timezone.utc))
    (lst,) = s['lists']
    assert s['lists_unavailable'] is False
    assert (lst['list_code'], lst['title'], lst['level_codes']) == ('jlpt_waller', 'JLPT', ['N5', 'N4'])
    assert lst['levels'][0] == {'level': 'N5', 'items': 4, 'in_dictionary': 3, 'not_in_dictionary': 1,
                                'rated_known': 1, 'seen_not_rated': 1, 'no_evidence': 1,
                                'other_meaning_only': 0}
    assert s['pro_teaser']['next_level'] == 'N5' and s['pro_teaser']['missing_next_level'] == 2
    assert db.rpc_calls('knowledge_list_buckets')[0]['p_vocab_ids'] == [1, 2, 3, 4]


@pytest.mark.parametrize('failure', ['storage', 'rpc', 'mismatch'])
def test_list_failures_leave_the_rest_of_the_summary(jlpt, failure):
    db = _db()
    if failure == 'storage':
        jlpt.fail_next('list', ContentStorageError('down'))
    elif failure == 'rpc':
        db.rpc_errors['knowledge_list_buckets'] = "{'code': 'PGRST202'}"
    else:
        db.rpc_results['knowledge_list_buckets'] = {'levels': []}
    assert kr.list_coverage(db, USER, 3) == ([], True)


def test_level_words_splits_the_level_into_buckets(jlpt):
    rows = [_row(1, state='missed_last', app_rates_known=True, checks_correct=3, checks_wrong=1,
                 missed_recent=True)]
    wl = word_lists.default_store().latest('jlpt_waller')
    out = knowledge_path.level_words(_db(rows), USER, wl, 1, None, 0, 50)
    assert out['counts'] == {'unseen': 2, 'seen': 0, 'known': 1, 'missed': 1}
    assert (out['bucket'], out['total']) == ('unseen', 2)
    assert out['rows'] == [{'vocab_id': 2, 'word': '犬', 'gloss': None, 'reading': 'いぬ'},
                           {'vocab_id': 3, 'word': '鳥', 'gloss': 'bird', 'reading': 'とり'}]
    missed = knowledge_path.level_words(_db(rows), USER, wl, 1, 'missed', 0, 50)
    assert missed['rows'] == [{'vocab_id': 1, 'word': 'word1', 'gloss': 'meaning', 'reading': 'よみ'}]


def test_read_next_counts_each_tests_words(jlpt):
    db = _db([_row(1, state='rated_known'), _row(2)],
             get_recommended_tests=[{'test_id': 't1', 'test_type': 'dictation'},
                                    {'test_id': 't2', 'test_type': 'reading'}])
    db.tables['tests'] = [{'id': 't2', 'slug': 'walk', 'title': 'A walk', 'difficulty': 2,
                           'vocab_sense_ids': [10, 11, 20, 30]}]
    db.tables['dim_word_senses'] = [{'id': 10, 'vocab_id': 1}, {'id': 11, 'vocab_id': 1},
                                    {'id': 20, 'vocab_id': 2}, {'id': 30, 'vocab_id': 3}]
    assert knowledge_path.read_next(db, USER, 3) == [
        {'slug': 'walk', 'title': 'A walk', 'test_type': 'reading', 'difficulty': 2,
         'total': 3, 'known': 1, 'seen': 1, 'new': 1}]


def test_activity_adds_the_rated_known_trend(jlpt):
    db = _db(knowledge_report_activity={'hours': [['2026-12-20T03:00:00Z', 2, 1]]})
    db.tables['user_knowledge_snapshots'] = [
        {'user_id': USER, 'language_id': 3, 'snapshot_date': '2026-05-01', 'rated_known_words': 5},
        {'user_id': USER, 'language_id': 3, 'snapshot_date': '2026-12-15', 'rated_known_words': 60}]
    out = knowledge_path.activity(db, USER, 3, now=datetime(2026, 12, 22, tzinfo=timezone.utc))
    assert out == {'hours': [['2026-12-20T03:00:00Z', 2, 1]], 'rated': [['2026-12-15', 60]]}


# ---------------------------------------------------------------- routes

@pytest.fixture()
def api(app, client, mock_supabase, monkeypatch, jlpt):
    clear_auth_cache()
    mock_supabase.auth.get_user.return_value = SimpleNamespace(
        user=SimpleNamespace(id=USER, email='learner@example.com'))
    monkeypatch.setattr(kr, '_billing_entitlements', lambda: None)
    db = _db(get_recommended_tests=[], knowledge_report_activity={'hours': []})
    monkeypatch.setattr(knowledge_routes, 'get_db', lambda: db)
    yield SimpleNamespace(db=db, backend=jlpt, get=lambda path: client.get(path, headers=AUTH))
    clear_auth_cache()


def test_level_words_route(api):
    resp = api.get('/api/knowledge/lists/jlpt_waller/words?language_id=3&level=N5&limit=1')
    body = resp.get_json()
    assert resp.status_code == 200 and resp.headers['Cache-Control'] == 'private, no-store'
    assert (body['bucket'], body['total'], len(body['rows']), body['level']) == ('unseen', 3, 1, 'N5')


@pytest.mark.parametrize('query,status', [
    ('jlpt_waller/words?language_id=3&level=N1', 400),
    ('jlpt_waller/words?language_id=3&level=N5&bucket=other', 400),
    ('jlpt_waller/words?language_id=3&level=N5&limit=51', 400),
    ('jlpt_waller/words?language_id=1&level=N5', 404),
    ('hsk30_2025/words?language_id=1&level=1', 404),            # registered, no file yet
])
def test_level_words_route_rejects(api, query, status):
    assert api.get(f'/api/knowledge/lists/{query}').status_code == status


def test_level_words_route_when_storage_is_down(api):
    api.backend.fail_next('list', ContentStorageError('down'))
    body = api.get('/api/knowledge/lists/jlpt_waller/words?language_id=3&level=N5').get_json()
    assert body['lists_unavailable'] is True and body['rows'] == []


def test_the_other_reads(api):
    assert api.get('/api/knowledge/activity?language_id=3').get_json()['hours'] == []
    assert api.get('/api/knowledge/read-next?language_id=3').get_json()['tests'] == []
    body = api.get('/api/knowledge/missed?language_id=3').get_json()
    assert body['total'] == 0 and body['rows'] == []
    assert api.db.rpc_calls('knowledge_report_words')[-1]['p_filters'] == {'missed_recent': True}


def test_a_missing_report_function_is_503(api):
    api.db.rpc_errors['knowledge_report_activity'] = "{'code': 'PGRST202'}"
    assert api.get('/api/knowledge/activity?language_id=3').status_code == 503
