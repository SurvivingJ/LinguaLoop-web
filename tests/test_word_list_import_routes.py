"""Tests for routes/word_list_import.py — Step 7 of
wiki/tasklist/word-list-import.plan.md.

`POST /api/word-list/submit` must return an `upload_batch_id` promptly
without blocking on the (slow, LLM-backed) upload pipeline — proven here by
making the mocked `process_word_list_upload` block on an Event and asserting
the HTTP response comes back before that Event is ever set.

`GET /api/word-list/watchlist` must scope results to the authenticated
user — proven with two different users' rows seeded into a fake table and
asserting only the current user's rows come back.

Auth follows routes/test_intros.py's own convention exactly (`@jwt_required`,
`g.current_user_id`) — a missing/invalid token must behave identically to
that decorator's own behavior (401, `{'error': ...}` shape from
middleware.auth._authenticate), not a custom shape invented here.

`process_word_list_upload`, the db-client factory, and the openai-client
factory are all mocked — no real database, no real LLM calls, no network.
"""

import copy
import threading
import time

import pytest
from gotrue.errors import AuthApiError

import routes.word_list_import as wli


# ---------------------------------------------------------------------------
# Minimal fake db client — controls get_language_config_by_code() and the
# `user_word_watchlist` table query surface, matching the fake shapes already
# established in tests/test_word_list_upload_handler.py.
# ---------------------------------------------------------------------------


class _Resp:
    def __init__(self, data):
        self.data = data


class _FakeWatchlistQuery:
    """Fake for the watchlist query, including the embedded
    `dim_word_senses(dim_vocabulary(lemma))` join: seeded sense/vocab rows
    are folded into each returned row the way PostgREST embeds them (None
    when the sense -- or its vocab row -- can't resolve), so route tests
    exercise the real flattening instead of a second lookup query."""

    def __init__(self, rows, sense_rows=None, vocab_rows=None):
        self._rows = rows
        self._sense_rows = sense_rows or []
        self._vocab_rows = vocab_rows or []
        self._filters = []
        self.select_columns = None
        self.order_by = None
        self.limit_value = None

    def select(self, columns=None, *_a, **_kw):
        self.select_columns = columns
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def order(self, col, desc=False):
        self.order_by = (col, desc)
        return self

    def limit(self, n):
        self.limit_value = n
        return self

    def execute(self):
        matched = [
            copy.deepcopy(r) for r in self._rows
            if all(r.get(c) == v for c, v in self._filters)
        ]
        if self.order_by:
            col, desc = self.order_by
            matched.sort(
                key=lambda r: (r.get(col) is None, r.get(col)),
                reverse=desc,
            )
        if self.limit_value is not None:
            matched = matched[:self.limit_value]
        vocab_by_id = {r['id']: r for r in self._vocab_rows}
        sense_by_id = {r['id']: r for r in self._sense_rows}
        for row in matched:
            sense = sense_by_id.get(row.get('sense_id'))
            if sense is None:
                row['dim_word_senses'] = None
                continue
            vocab = vocab_by_id.get(sense.get('vocab_id'))
            row['dim_word_senses'] = {
                'dim_vocabulary': (
                    {'lemma': vocab['lemma']} if vocab else None
                ),
            }
        return _Resp(matched)


class _FakeSupabase:
    def __init__(self, watchlist_rows=None, sense_rows=None, vocab_rows=None):
        self._watchlist_rows = watchlist_rows or []
        self._sense_rows = sense_rows or []
        self._vocab_rows = vocab_rows or []
        self.table_calls = []
        self.watchlist_queries = []

    def table(self, name):
        self.table_calls.append(name)
        if name == 'user_word_watchlist':
            query = _FakeWatchlistQuery(
                self._watchlist_rows, self._sense_rows, self._vocab_rows,
            )
            self.watchlist_queries.append(query)
            return query
        raise AssertionError(f'unexpected table: {name}')


class _LangConfig:
    def __init__(self, id_):
        self.id = id_


class FakeDBClient:
    def __init__(self, configured_languages=('en',), watchlist_rows=None,
                 sense_rows=None, vocab_rows=None):
        self.client = _FakeSupabase(watchlist_rows, sense_rows, vocab_rows)
        self._configured_languages = set(configured_languages)

    def get_language_config_by_code(self, code):
        if code not in self._configured_languages:
            return None
        return _LangConfig(2)


AUTH_HEADERS = {'Authorization': 'Bearer fake-jwt-token-for-testing'}


@pytest.fixture(autouse=True)
def _inline_mode(monkeypatch):
    """These tests cover the inline path (WORD_LIST_INLINE_GENERATION=true);
    the queue path, the default, is tested in tests/test_word_upload_queue_routes.py."""
    from config import Config
    monkeypatch.setattr(Config, 'WORD_LIST_INLINE_GENERATION', True)


@pytest.fixture(autouse=True)
def _fresh_limits(monkeypatch):
    """Submission quotas are process-wide; give each test its own."""
    from services.word_list_import import batch_limits
    monkeypatch.setattr(wli, '_limiter', batch_limits.BatchLimiter())


# ---------------------------------------------------------------------------
# POST /api/word-list/submit
# ---------------------------------------------------------------------------


def test_submit_returns_batch_id_promptly_without_blocking(client, monkeypatch):
    """The HTTP response must come back before the (mocked) slow upload
    pipeline finishes — proves the background-thread dispatch actually
    happens instead of running inline."""
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)
    monkeypatch.setattr(wli, '_get_openai_client', lambda: None)

    started = threading.Event()
    release = threading.Event()
    calls = []

    def slow_upload(user_id, words, language_code, db_client, openai_client,
                     upload_batch_id=None):
        calls.append((user_id, words, language_code, upload_batch_id))
        started.set()
        release.wait(timeout=5)
        return {'upload_batch_id': upload_batch_id, 'results': []}

    monkeypatch.setattr(wli, 'process_word_list_upload', slow_upload)

    t0 = time.time()
    resp = client.post(
        '/api/word-list/submit',
        json={'words': ['run', 'walk'], 'language': 'en'},
        headers=AUTH_HEADERS,
    )
    elapsed = time.time() - t0

    assert resp.status_code == 202
    body = resp.get_json()
    assert body['status'] == 'success'
    assert 'upload_batch_id' in body and body['upload_batch_id']
    # The response must not have waited for `release` to be set.
    assert elapsed < 2.0, f'submit blocked on the upload pipeline ({elapsed}s)'

    # Now let the background call actually happen and confirm it was
    # dispatched with the batch id already handed back to the client.
    assert started.wait(timeout=5), 'background upload never started'
    release.set()
    time.sleep(0.05)
    assert len(calls) == 1
    assert calls[0][3] == body['upload_batch_id']


def test_submit_rejects_empty_words_list(client, monkeypatch):
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.post(
        '/api/word-list/submit',
        json={'words': [], 'language': 'en'},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 400
    assert 'error' in resp.get_json()


def test_submit_rejects_missing_words_key(client, monkeypatch):
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.post(
        '/api/word-list/submit',
        json={'language': 'en'},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 400


def test_submit_rejects_non_string_word_entries(client, monkeypatch):
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.post(
        '/api/word-list/submit',
        json={'words': ['run', 123], 'language': 'en'},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 400


def test_submit_rejects_oversized_word_list(client, monkeypatch):
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    too_many = [f'word{i}' for i in range(wli.MAX_WORDS_PER_SUBMIT + 1)]
    resp = client.post(
        '/api/word-list/submit',
        json={'words': too_many, 'language': 'en'},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 400


def test_submit_rejects_unconfigured_language(client, monkeypatch):
    fake_db = FakeDBClient(configured_languages=('en', 'zh', 'ja'))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.post(
        '/api/word-list/submit',
        json={'words': ['run'], 'language': 'zz'},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 400
    assert 'zz' in resp.get_json()['error']


def test_submit_rejects_missing_language(client, monkeypatch):
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.post(
        '/api/word-list/submit',
        json={'words': ['run']},
        headers=AUTH_HEADERS,
    )
    assert resp.status_code == 400


def test_submit_rejects_missing_auth(client, monkeypatch):
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.post(
        '/api/word-list/submit',
        json={'words': ['run'], 'language': 'en'},
    )
    assert resp.status_code == 401
    assert resp.get_json()['error'] == 'Token missing'


def test_submit_rejects_invalid_auth(client, app, monkeypatch):
    """The shared `mock_supabase` fixture accepts any token by default, so
    an invalid-token case must explicitly arrange for auth.get_user() to
    fail the way real Supabase does for a bad JWT."""
    fake_db = FakeDBClient(configured_languages=('en',))
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)
    app.mock_supabase.auth.get_user.side_effect = AuthApiError(
        'invalid jwt', 401, 'bad_jwt',
    )

    resp = client.post(
        '/api/word-list/submit',
        json={'words': ['run'], 'language': 'en'},
        headers={'Authorization': 'Bearer not-a-real-token'},
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# GET /api/word-list/watchlist
# ---------------------------------------------------------------------------


def test_watchlist_returns_only_current_users_rows(client, monkeypatch):
    rows = [
        {
            'id': 1, 'user_id': 'test-user-id-123', 'sense_id': 10,
            'language_id': 2, 'upload_batch_id': 'batch-a',
            'created_at': '2026-09-01T00:00:00Z',
            'ladder_exercises_generated': True,
            'last_matched_test_id': None, 'last_matched_at': None,
            'active': True,
        },
        {
            'id': 2, 'user_id': 'some-other-user', 'sense_id': 11,
            'language_id': 2, 'upload_batch_id': 'batch-b',
            'created_at': '2026-09-01T00:00:00Z',
            'ladder_exercises_generated': False,
            'last_matched_test_id': None, 'last_matched_at': None,
            'active': True,
        },
    ]
    fake_db = FakeDBClient(watchlist_rows=rows)
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.get('/api/word-list/watchlist', headers=AUTH_HEADERS)

    assert resp.status_code == 200
    body = resp.get_json()
    assert body['status'] == 'success'
    assert len(body['watchlist']) == 1
    assert body['watchlist'][0]['id'] == 1
    assert body['watchlist'][0]['sense_id'] == 10
    # The other user's row (sense_id=11) must never leak into this response.
    assert all(row['sense_id'] != 11 for row in body['watchlist'])


def test_watchlist_rows_include_resolved_lemma_text(client, monkeypatch):
    """Each row must carry the actual word text (e.g. '拖延'), embedded via
    sense_id -> dim_word_senses.vocab_id -> dim_vocabulary.lemma in the
    watchlist query itself -- not just a bare sense_id the frontend can't
    render anything meaningful from, and not extra lookup queries."""
    rows = [
        {
            'id': 1, 'user_id': 'test-user-id-123', 'sense_id': 10,
            'language_id': 2, 'upload_batch_id': 'batch-a',
            'created_at': '2026-09-01T00:00:00Z',
            'ladder_exercises_generated': True,
            'last_matched_test_id': None, 'last_matched_at': None,
            'active': True,
        },
        {
            'id': 2, 'user_id': 'test-user-id-123', 'sense_id': 20,
            'language_id': 2, 'upload_batch_id': 'batch-a',
            'created_at': '2026-09-01T00:00:00Z',
            'ladder_exercises_generated': False,
            'last_matched_test_id': None, 'last_matched_at': None,
            'active': True,
        },
    ]
    sense_rows = [
        {'id': 10, 'vocab_id': 100},
        {'id': 20, 'vocab_id': 200},
    ]
    vocab_rows = [
        {'id': 100, 'lemma': '拖延'},
        {'id': 200, 'lemma': 'procrastinate'},
    ]
    fake_db = FakeDBClient(
        watchlist_rows=rows, sense_rows=sense_rows, vocab_rows=vocab_rows,
    )
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.get('/api/word-list/watchlist', headers=AUTH_HEADERS)

    assert resp.status_code == 200
    body = resp.get_json()
    by_sense_id = {row['sense_id']: row for row in body['watchlist']}
    assert by_sense_id[10]['lemma'] == '拖延'
    assert by_sense_id[20]['lemma'] == 'procrastinate'
    # The embedded join is flattened away: no nested key leaks to clients.
    assert all('dim_word_senses' not in row for row in body['watchlist'])
    query = fake_db.client.watchlist_queries[0]
    assert 'dim_word_senses(dim_vocabulary(lemma))' in query.select_columns
    # Lemma came from the embed: no dim_word_senses/dim_vocabulary queries.
    assert 'dim_word_senses' not in fake_db.client.table_calls
    assert 'dim_vocabulary' not in fake_db.client.table_calls
    assert body['truncated'] is False
    assert body['limit'] == 500
    # This fake has no queue table: the fail-soft queue read yields [].
    assert body['queue'] == []


def test_watchlist_row_lemma_is_none_when_join_unresolvable(client, monkeypatch):
    """A sense_id with no matching dim_word_senses row (deleted sense,
    orphaned watchlist row, etc.) must not error the whole endpoint -- the
    row's `lemma` is simply None so the frontend can fall back to the
    sense-id display."""
    rows = [
        {
            'id': 1, 'user_id': 'test-user-id-123', 'sense_id': 999,
            'language_id': 2, 'upload_batch_id': 'batch-a',
            'created_at': '2026-09-01T00:00:00Z',
            'ladder_exercises_generated': True,
            'last_matched_test_id': None, 'last_matched_at': None,
            'active': True,
        },
    ]
    fake_db = FakeDBClient(watchlist_rows=rows, sense_rows=[], vocab_rows=[])
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.get('/api/word-list/watchlist', headers=AUTH_HEADERS)

    assert resp.status_code == 200
    body = resp.get_json()
    assert body['watchlist'][0]['lemma'] is None


def test_watchlist_empty_for_user_with_no_rows(client, monkeypatch):
    rows = [
        {
            'id': 2, 'user_id': 'some-other-user', 'sense_id': 11,
            'language_id': 2, 'upload_batch_id': 'batch-b',
            'created_at': '2026-09-01T00:00:00Z',
            'ladder_exercises_generated': False,
            'last_matched_test_id': None, 'last_matched_at': None,
            'active': True,
        },
    ]
    fake_db = FakeDBClient(watchlist_rows=rows)
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.get('/api/word-list/watchlist', headers=AUTH_HEADERS)

    assert resp.status_code == 200
    assert resp.get_json()['watchlist'] == []


def _watchlist_row(i, created_at):
    return {
        'id': i, 'user_id': 'test-user-id-123', 'sense_id': 10 + i,
        'language_id': 2, 'upload_batch_id': 'batch-a',
        'created_at': created_at,
        'ladder_exercises_generated': True,
        'last_matched_test_id': None, 'last_matched_at': None,
        'active': True,
    }


def test_watchlist_newest_first_capped_with_truncated_flag(
        client, monkeypatch):
    rows = [
        _watchlist_row(1, '2026-09-01T00:00:00Z'),
        _watchlist_row(2, '2026-09-03T00:00:00Z'),
        _watchlist_row(3, '2026-09-02T00:00:00Z'),
    ]
    fake_db = FakeDBClient(watchlist_rows=rows)
    monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)

    resp = client.get('/api/word-list/watchlist?limit=2',
                      headers=AUTH_HEADERS)

    assert resp.status_code == 200
    body = resp.get_json()
    assert [row['id'] for row in body['watchlist']] == [2, 3]
    assert body['truncated'] is True
    assert body['limit'] == 2
    query = fake_db.client.watchlist_queries[0]
    assert query.order_by == ('created_at', True)
    # One extra row fetched purely to detect truncation.
    assert query.limit_value == 3


def test_watchlist_limit_clamping_matches_catalog_convention(
        client, monkeypatch):
    # Missing/invalid/0 -> default 500; otherwise clamped to [1, 1000].
    cases = [
        ('', 500), ('?limit=abc', 500), ('?limit=0', 500),
        ('?limit=-3', 1), ('?limit=99999', 1000), ('?limit=15', 15),
    ]
    for query_string, expected in cases:
        fake_db = FakeDBClient(
            watchlist_rows=[_watchlist_row(1, '2026-09-01T00:00:00Z')],
        )
        monkeypatch.setattr(wli, '_get_db_client', lambda: fake_db)
        resp = client.get(f'/api/word-list/watchlist{query_string}',
                          headers=AUTH_HEADERS)
        assert resp.status_code == 200, query_string
        body = resp.get_json()
        assert body['limit'] == expected, query_string
        assert body['truncated'] is False, query_string
        assert fake_db.client.watchlist_queries[0].limit_value == expected + 1


def test_watchlist_rejects_missing_auth(client):
    resp = client.get('/api/word-list/watchlist')
    assert resp.status_code == 401
    assert resp.get_json()['error'] == 'Token missing'


def test_watchlist_rejects_invalid_auth(client, app):
    app.mock_supabase.auth.get_user.side_effect = AuthApiError(
        'invalid jwt', 401, 'bad_jwt',
    )
    resp = client.get(
        '/api/word-list/watchlist',
        headers={'Authorization': 'Bearer not-a-real-token'},
    )
    assert resp.status_code == 401
