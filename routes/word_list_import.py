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

from flask import Blueprint, g

from middleware.auth import jwt_required
from services.word_list_import import batch_limits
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

_WATCHLIST_COLUMNS = (
    'id, sense_id, language_id, upload_batch_id, created_at, '
    'ladder_exercises_generated, last_matched_test_id, last_matched_at, '
    'active'
)

# Batch chunk size for the sense_id -> lemma resolution below. Mirrors
# scripts/sense_linking_common.py::lemma_sense_lookup's own chunking constant
# exactly (PostgREST `.in_()` filters have a practical URL-length ceiling well
# under 500 simple integer ids, and that helper's value is the established
# convention for this exact reverse-lookup shape elsewhere in the repo).
_LEMMA_LOOKUP_CHUNK_SIZE = 500


def _resolve_lemmas(db_client, sense_ids: list) -> dict:
    """Batch-resolve ``sense_id -> dim_vocabulary.lemma`` for a list of
    watchlist rows' sense ids, in two round trips total (not one query per
    row) regardless of how many rows the caller has.

    Mirrors ``scripts/sense_linking_common.py::lemma_sense_lookup``'s own
    two-hop batching (``dim_word_senses`` for ``sense_id -> vocab_id``, then
    ``dim_vocabulary`` for ``vocab_id -> lemma``, each chunked at 500 ids per
    ``.in_()`` call) — that helper builds the reverse index (``lemma ->
    sense_id``); this one is a forward lookup (``sense_id -> lemma``) for
    display, so the dict shape differs but the join/chunking logic is the
    same and is reused rather than re-derived.

    Returns an empty dict for an empty/None input. Any ``sense_id`` that
    can't be resolved (deleted sense, orphaned vocab row, etc.) is simply
    absent from the result — callers must treat a missing key as "unknown",
    not raise.
    """
    if not sense_ids:
        return {}

    unique_sense_ids = list({sid for sid in sense_ids if sid is not None})
    if not unique_sense_ids:
        return {}

    sense_to_vocab = {}
    for i in range(0, len(unique_sense_ids), _LEMMA_LOOKUP_CHUNK_SIZE):
        chunk = unique_sense_ids[i:i + _LEMMA_LOOKUP_CHUNK_SIZE]
        resp = (
            db_client.client.table('dim_word_senses')
            .select('id, vocab_id')
            .in_('id', chunk)
            .execute()
        )
        for row in (resp.data or []):
            sense_to_vocab[row['id']] = row['vocab_id']

    vocab_ids = list(set(sense_to_vocab.values()))
    vocab_to_lemma = {}
    for i in range(0, len(vocab_ids), _LEMMA_LOOKUP_CHUNK_SIZE):
        chunk = vocab_ids[i:i + _LEMMA_LOOKUP_CHUNK_SIZE]
        resp = (
            db_client.client.table('dim_vocabulary')
            .select('id, lemma')
            .in_('id', chunk)
            .execute()
        )
        for row in (resp.data or []):
            vocab_to_lemma[row['id']] = row['lemma']

    return {
        sense_id: vocab_to_lemma[vocab_id]
        for sense_id, vocab_id in sense_to_vocab.items()
        if vocab_id in vocab_to_lemma
    }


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
    """Return the authenticated user's `user_word_watchlist` rows, each
    annotated with a `lemma` field (the actual word text the user uploaded,
    e.g. "拖延") resolved via `sense_id -> dim_word_senses.vocab_id ->
    dim_vocabulary.lemma`. Without this the frontend has nothing but an
    internal `sense_id` to show the user, defeating the point of a watchlist
    they're meant to recognize their own words on.

    `lemma` (not e.g. `word`) was chosen to match the column name it's
    actually sourced from (`dim_vocabulary.lemma`) — consistent with this
    row already surfacing raw-ish internal names like `sense_id` and
    `language_id` rather than pre-humanized ones.
    """
    db_client = _get_db_client()
    resp = (
        db_client.client.table('user_word_watchlist')
        .select(_WATCHLIST_COLUMNS)
        .eq('user_id', g.current_user_id)
        .execute()
    )
    rows = resp.data or []

    lemma_by_sense_id = _resolve_lemmas(
        db_client, [row.get('sense_id') for row in rows],
    )
    for row in rows:
        row['lemma'] = lemma_by_sense_id.get(row.get('sense_id'))

    # Words still in the queue (pending / building / failed). Fail-soft: a
    # missing table (migration not applied) must not break the watchlist.
    try:
        queue_rows = upload_queue.open_rows_for_user(
            db_client.client, g.current_user_id,
        )
    except Exception as exc:
        logger.warning('word_upload_queue read failed: %s', exc)
        queue_rows = []

    return api_success({'watchlist': rows, 'queue': queue_rows})
