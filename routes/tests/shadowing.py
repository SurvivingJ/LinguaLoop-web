"""Shadowing drill data: the test's sentence lines with reading aids, L1
references and per-line clips (TASK-1330, ADR-080).

GET /api/tests/<identifier>/shadowing — see wiki/features/shadowing.tech.md.
"""

import logging

from flask import g

from middleware.auth import jwt_required as supabase_jwt_required
from routes.common import get_db
from services.concurrency import run_parallel
from services.shadowing import (
    attach_clips, build_lines, client_split_sentences, normalize_language_code,
    reading_annotations, reading_for_span,
)
from services.test_service import get_test_content
from services.vocabulary.gloss_lookup import remember_user_definition_language_id
from utils.responses import api_errors, api_error, api_success, not_found

from .blueprint import tests_bp
from .catalog import _transcript_withheld_for, normalize_audio_url
from .sentences import _load_active_references, _load_sentence_rows, _resolve_sentence_l1

logger = logging.getLogger("routes.tests")

_CLIP_COLUMNS = 'sentence_id, chunk_idx, speed, audio_url, duration_ms, text_hash'


def _load_clip_rows(db, sentence_ids):
    """Rows of ``test_sentence_audio`` for these sentences. Best effort: until
    ``migrations/shadowing_sentence_audio.sql`` is applied the table does not
    exist, and any read error means "no clips" (the player then uses the
    device's own voice)."""
    ids = [i for i in sentence_ids if i is not None]
    if not ids:
        return []
    try:
        resp = (
            db.table('test_sentence_audio').select(_CLIP_COLUMNS)
            .in_('sentence_id', ids).execute()
        )
        return resp.data or []
    except Exception as e:  # missing table, network: fall back, never fail the drill
        logger.info("shadowing clips unavailable: %s", e)
        return []


def _load_test(db, identifier):
    """The open-test row (cached content: transcript, reading payloads, audio),
    or None. A copy: the cached content dict is shared between requests.

    ``transcript_hash`` is not among ``get_test_content``'s columns (and that
    cached row must not be mutated to add it), so it is read separately by
    ``_transcript_hash`` — in the route's first parallel batch, where it
    overlaps the withheld check, the sentence rows and the L1 lookup."""
    found = get_test_content(db, identifier)
    if not found:
        return None
    return dict(found[0]['test'])


def _transcript_hash(db, test_id):
    """The test's stored ``transcript_hash`` for the stale check, or None
    when unreadable (no stale check: the rows are used as they are)."""
    try:
        h = db.table('tests').select('transcript_hash').eq('id', test_id).limit(1).execute()
        return (h.data or [{}])[0].get('transcript_hash')
    except Exception as e:
        logger.warning("transcript_hash lookup failed for %s: %s", test_id, e)
        return None


def _usable_sentence_rows(test, rows):
    """The test's ``test_sentences`` rows, or a split of the transcript when
    it has none or they were cut from an older transcript (stale)."""
    stored_hash = test.get('transcript_hash')
    stale = rows and stored_hash and any(r.get('transcript_hash') != stored_hash for r in rows)
    if rows and not stale:
        return rows, 'server'
    return client_split_sentences(test.get('transcript') or ''), 'split'


def build_shadowing_payload(test, language_code, sentence_rows, references, clip_rows):
    """The endpoint's ``lines`` list (pure; unit-tested)."""
    transcript = test.get('transcript') or ''
    lines = build_lines(sentence_rows, language_code)
    annots = reading_annotations(
        language_code, transcript, test.get('pinyin_payload'), test.get('furigana_payload'),
    )
    with_clips = attach_clips(lines, clip_rows)
    out = []
    for line in lines:
        ref = references.get(line['sentence_id']) if line['sentence_id'] is not None else None
        out.append({
            'sentence_idx': line['sentence_idx'],
            'chunk_idx': line['chunk_idx'],
            'chunk_count': line['chunk_count'],
            'text': line['text'],
            'reading': (
                reading_for_span(transcript, annots, line['char_start'], line['char_end'])
                if annots else None
            ),
            # The whole sentence's translation, on every chunk of it.
            'reference': ref['l1_text'] if ref else None,
            'clips': line['clips'],
        })
    return out, with_clips


@tests_bp.route('/<identifier>/shadowing', methods=['GET'])
@supabase_jwt_required
@api_errors('Failed to load shadowing')
def get_test_shadowing(identifier):
    """Lines to shadow for one test.

    200 ``{test_id, slug, title, language, audio_url, sentences_source,
    clips_ready, lines: [...]}`` (``clips_ready``: how many lines have a
    natural-speed clip). 404 unknown test. 409 ``DICTATION_PENDING`` while
    today's plan has this test as an unfinished dictation: shadowing shows the
    text, which would give the dictation away.
    """
    db = get_db()
    test = _load_test(db, identifier)
    if not test:
        return not_found("Test not found")
    user_id = g.current_user_id
    test_id = test['id']

    # Independent reads, one batch: the dictation-withheld check, the
    # sentence rows, the L1 lookup and the transcript hash (the stale check
    # needs rows + hash together, but neither read needs the other). The
    # withheld result still gates the response below — rows read alongside
    # it are discarded on a 409, never serialised. Captured ids only inside
    # the callables: they run outside the request context.
    withheld, rows, l1_language_id, transcript_hash = run_parallel(
        lambda: _transcript_withheld_for(db, user_id, test),
        lambda: _load_sentence_rows(db, test_id),
        lambda: _resolve_sentence_l1(db, user_id, None),
        lambda: _transcript_hash(db, test_id),
    )
    # The pool thread could not reach the request memo; seed it here so
    # later reads in this GET reuse the L1 value.
    remember_user_definition_language_id(user_id, l1_language_id)
    if withheld:
        return api_error(
            "Finish today's dictation of this test first", 409,
            error_code="DICTATION_PENDING",
        )
    test['transcript_hash'] = transcript_hash

    lang = normalize_language_code((test.get('dim_languages') or {}).get('language_code'))
    rows, source = _usable_sentence_rows(test, rows)
    sentence_ids = [r.get('id') for r in rows if r.get('id') is not None]
    # References (need sentence ids + L1) and clips (need sentence ids) are
    # independent of each other; clips stay fail-soft inside _load_clip_rows.
    references, clip_rows = run_parallel(
        lambda: _load_active_references(db, sentence_ids, l1_language_id) if sentence_ids else {},
        lambda: _load_clip_rows(db, sentence_ids),
    )

    lines, with_clips = build_shadowing_payload(test, lang, rows, references, clip_rows)
    normalize_audio_url(test)
    return api_success(data={
        'test_id': test['id'],
        'slug': test.get('slug'),
        'title': test.get('title'),
        'language': lang,
        'audio_url': test.get('audio_url'),
        'sentences_source': source,
        'clips_ready': with_clips,
        'lines': lines,
    })
