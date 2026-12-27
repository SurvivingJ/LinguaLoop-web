# routes/word_list_import.py
"""Word-list upload API (ADR-082).

``POST /api/word-list/submit``
    Validates the submitted words + language and queues them in
    ``word_upload_queue``, returning an ``upload_batch_id`` immediately. A
    pool job then runs ``services.word_list_import.queue.advance`` for the
    batch: a dictionary lookup only (no LLM, no new dictionary rows), which
    finishes words whose assets all exist already. The rest wait for the
    operator's offline build (``scripts/word_upload_queue.py``), which writes
    the watchlist rows.

``GET /api/word-list/watchlist``
    Returns the authenticated user's ``user_word_watchlist`` rows (ladder
    status, most recent match, active flag, and a resolved ``lemma`` — the
    actual word text, joined in from ``dim_word_senses``/``dim_vocabulary``
    since the watchlist row itself only stores ``sense_id``) plus their open
    queue rows.

Admission control (see ``batch_limits``): a per-user daily batch cap counted
from the queue/watchlist tables, and per-word validation
(``services.word_list_import.validation``). Over-quota requests get a 429.

Auth follows ``routes/test_intros.py``'s convention exactly: the
``@jwt_required`` decorator, ``g.current_user_id`` for the caller's identity,
and the same ``utils.responses`` success/error helpers.
"""

import logging
from uuid import uuid4

from datetime import datetime, timedelta, timezone

from flask import Blueprint, g, request

from middleware.auth import jwt_required
from services.concurrency import run_parallel
from services.word_list_import import batch_limits
from services.vocabulary.usual_spelling import shown
from services.word_list_import import queue as upload_queue
from services.word_list_import.validation import clean_words
from utils.responses import (
    ApiResponse, api_error, api_success, bad_request,
)
from utils.validation import json_body

logger = logging.getLogger(__name__)

word_list_import_bp = Blueprint(
    'word_list_import', __name__, url_prefix='/api/word-list',
)

# Cap on list size per submission: 50 is generous for a real vocabulary
# list while bounding the operator's offline build per batch.
MAX_WORDS_PER_SUBMIT = 50

_limiter = batch_limits.BatchLimiter()
_pool = batch_limits.WorkerPool()

_REJECTION_MESSAGES = {
    batch_limits.REJECT_IN_FLIGHT: (
        'A word list is still being processed. Please wait for it to finish '
        'before submitting another.'
    ),
    batch_limits.REJECT_DAILY_CAP: (
        'Daily word-list limit reached. Please try again tomorrow.'
    ),
}


def _too_many(reason: str) -> ApiResponse:
    return api_error(_REJECTION_MESSAGES[reason], 429, 'RATE_LIMITED')


# Watchlist cap. The client renders every row (newest first) and counts
# recent-batch progress from them, and submissions are capped at
# MAX_WORDS_PER_SUBMIT, so 500 covers many batches in one response while
# staying well under PostgREST's ~1000-row ceiling, past which it used to
# truncate silently -- with no ORDER BY, an arbitrary subset. Callers may
# ask for up to 1000; the response says when rows were cut. (Queue rows
# are already capped at 500 in upload_queue.open_rows_for_user.)
DEFAULT_WATCHLIST_LIMIT = 500
MAX_WATCHLIST_LIMIT = 1000


def _parse_watchlist_limit() -> int:
    """`limit` query param, clamped like routes/tests/catalog.py's:
    missing/invalid/0 -> default, otherwise clamped to [1, MAX]."""
    raw = request.args.get(
        'limit', DEFAULT_WATCHLIST_LIMIT, type=int,
    ) or DEFAULT_WATCHLIST_LIMIT
    return min(max(raw, 1), MAX_WATCHLIST_LIMIT)


# `lemma` rides along in the same query via the sense_id FK
# (migrations/user_word_watchlist_schema.sql: sense_id -> dim_word_senses,
# whose vocab_id -> dim_vocabulary), the nested-embed pattern
# routes/flashcards.py already uses -- replacing two extra chunked
# `.in_()` round trips that re-resolved sense -> vocab -> lemma per load.
_WATCHLIST_COLUMNS = (
    'id, sense_id, language_id, upload_batch_id, created_at, '
    'ladder_exercises_generated, last_matched_test_id, last_matched_at, '
    'active, dim_word_senses(dim_vocabulary(lemma))'
)


def _get_db_client():
    """Factory for the ``TestDatabaseClient`` this route needs (language
    lookup, watchlist query) — a thin, monkeypatchable seam so tests never
    need a live Supabase admin client, matching this repo's existing
    lazy-factory test seams (e.g. ``routes.tests.get_test_service``)."""
    from services.test_generation.database_client import TestDatabaseClient
    return TestDatabaseClient()






def _advance_batch_in_background(upload_batch_id):
    """Pool job for a queued batch: lookup-only advance (no LLM)."""
    try:
        db_client = _get_db_client()
        upload_queue.advance(
            db_client.client, upload_batch_id=upload_batch_id,
            db_client=db_client,
        )
    except Exception:
        logger.exception('Queue advance failed for batch %s', upload_batch_id)


def _submit_to_queue(db_client, user_id, words, language_id) -> ApiResponse:
    """Store the words, answer 202, look them up in the background. The
    daily batch cap counts queued batches from the table, so it holds
    across workers and restarts."""
    db = db_client.client
    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    rejection = _limiter.reserve(
        user_id,
        known_batches_today=max(
            batch_limits.count_recent_batches(db, user_id),
            upload_queue.count_recent_queue_batches(db, user_id, since),
        ),
    )
    if rejection:
        return _too_many(rejection)

    upload_batch_id = str(uuid4())
    try:
        queued = upload_queue.enqueue_words(
            db, user_id, language_id, words, upload_batch_id,
            upload_queue.gloss_language_for(db, user_id, language_id),
        )
    except Exception:
        logger.exception('Word-list enqueue failed for user %s', user_id)
        _limiter.release(user_id, refund=True)
        return api_error(
            'Word-list uploads are unavailable right now. Please try again later.',
            503, 'WORD_QUEUE_UNAVAILABLE',
        )
    # Nothing keeps running for this user, so the in-flight slot is freed now.
    _limiter.release(user_id, refund=(queued == 0))

    if queued:
        # Best effort: the hourly scheduler job advances the batch otherwise.
        _pool.submit(lambda: _advance_batch_in_background(upload_batch_id))

    return api_success({
        'upload_batch_id': upload_batch_id,
        'mode': 'queue',
        'queued': queued,
        'already_queued': len(words) - queued,
    }, status_code=202)


@word_list_import_bp.route('/submit', methods=['POST'])
@jwt_required
def submit() -> ApiResponse:
    """Validate words + language, then queue them; return an
    ``upload_batch_id`` immediately."""
    body = json_body(silent=True)
    words = body.get('words')
    language = body.get('language')

    if not isinstance(words, list) or not words:
        return bad_request('words must be a non-empty list')
    if len(words) > MAX_WORDS_PER_SUBMIT:
        return bad_request(
            f'words must not exceed {MAX_WORDS_PER_SUBMIT} per submission',
        )
    if not language or not isinstance(language, str):
        return bad_request('language is required')

    db_client = _get_db_client()
    lang_config = db_client.get_language_config_by_code(language)
    if not lang_config:
        return bad_request(f'Unsupported language: {language!r}')

    words, problem = clean_words(words, language)
    if problem:
        return bad_request(f'Invalid word list: {problem}')

    return _submit_to_queue(db_client, g.current_user_id, words, lang_config.id)


@word_list_import_bp.route('/watchlist', methods=['GET'])
@jwt_required
def watchlist() -> ApiResponse:
    """Return the authenticated user's `user_word_watchlist` rows, newest
    first, each annotated with a `lemma` field (the actual word text the
    user uploaded, e.g. "拖延") embedded via `sense_id ->
    dim_word_senses.vocab_id -> dim_vocabulary.lemma`. Without this the
    frontend has nothing but an internal `sense_id` to show the user,
    defeating the point of a watchlist they're meant to recognize their
    own words on. `lemma` is None when the join can't resolve (deleted
    sense, orphaned vocab row), as before the embed replaced the manual
    two-query resolution.

    `lemma` (not e.g. `word`) was chosen to match the column name it's
    actually sourced from (`dim_vocabulary.lemma`) — consistent with this
    row already surfacing raw-ish internal names like `sense_id` and
    `language_id` rather than pre-humanized ones.

    Query params:
        limit: optional, default 500, clamped to [1, 1000] (see
            DEFAULT_WATCHLIST_LIMIT). One extra row is fetched to report
            `truncated` when older rows were cut.
    """
    # Captured before run_parallel: pool threads run outside the request
    # context. Sharing the client object across them is safe --
    # TestDatabaseClient.client is get_supabase_admin(), the per-thread
    # proxy (services/supabase_factory._PerThreadClient), so each pool
    # thread talks over its own underlying connection.
    db = _get_db_client().client
    user_id = g.current_user_id
    limit = _parse_watchlist_limit()

    def _read_watchlist():
        resp = (
            db.table('user_word_watchlist')
            .select(_WATCHLIST_COLUMNS)
            .eq('user_id', user_id)
            .order('created_at', desc=True)
            .limit(limit + 1)
            .execute()
        )
        return resp.data or []

    def _read_queue():
        # Words still in the queue (pending / building / failed).
        # Fail-soft: a missing table (migration not applied) must not
        # break the watchlist.
        try:
            return upload_queue.open_rows_for_user(db, user_id)
        except Exception as exc:
            logger.warning('word_upload_queue read failed: %s', exc)
            return []

    # Independent reads side by side; a watchlist failure still fails the
    # request (run_parallel propagates it), the queue stays fail-soft.
    rows, queue_rows = run_parallel(_read_watchlist, _read_queue)

    truncated = len(rows) > limit
    rows = rows[:limit]
    for row in rows:
        sense = row.pop('dim_word_senses', None) or {}
        vocab = sense.get('dim_vocabulary') or {}
        row['lemma'] = shown(vocab.get('lemma'), row.get('language_id'))

    return api_success({
        'watchlist': rows, 'queue': queue_rows,
        'truncated': truncated, 'limit': limit,
    })
