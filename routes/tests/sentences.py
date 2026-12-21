"""Sentence spans of a test with the learner's L1 references."""

from flask import request, g
import logging

from middleware.auth import jwt_required as supabase_jwt_required
from routes.common import get_db
from services.concurrency import run_parallel
from services.day_boundary import local_day_start_utc, plan_timezone
from services.dual_translation.sentence_refs import LANG_ID as SENTENCE_L1_IDS
from services.test_service import find_active_test
from services.vocabulary.gloss_lookup import (
    get_cached_native_language_id, remember_user_definition_language_id,
)
from utils.responses import (
    api_errors, api_success, api_error, bad_request, not_found,
)

from .blueprint import tests_bp

logger = logging.getLogger("routes.tests")


# ============================================================================
# TASK-909 — sentence spans + L1 references (ADR-037)
# ============================================================================

# Fallback L1 while users.native_language_id is unset for most rows — id 2 =
# English (config.py LANGUAGES); mirrors routes/dual_translation.py.
_DEFAULT_L1_LANGUAGE_ID = 2

_SENTENCE_COLUMNS = 'id, idx, l2_text, char_start, char_end, token_start, token_end, transcript_hash'


def _find_test_for_sentences(db, identifier):
    """Active test by slug, then by uuid; the columns the sentences endpoint needs."""
    return find_active_test(db, identifier, 'id, slug, language_id, transcript_hash')


def _resolve_sentence_l1(db, user_id, l1_code):
    """``?l1=<code>`` -> dim_languages id; absent -> users.native_language_id,
    else English. Unknown codes return None (400 at the route).

    The native lookup goes through ``get_cached_native_language_id``: the
    same question (users.native_language_id), but shared with every other
    native-language reader and cached per process / per GET request. The
    English fallback stays this module's own (not the definition-language
    Config default), and read errors fall back to it as before. Safe on a
    pool thread: the request memo is context-guarded (a pool thread just
    reads through), and the route seeds the memo back on the request thread."""
    if l1_code:
        return SENTENCE_L1_IDS.get(str(l1_code).lower())
    try:
        native = get_cached_native_language_id(db, user_id)
        if native:
            return int(native)
    except Exception as e:  # best-effort; the default is always usable
        logger.warning("native_language_id lookup failed for %s: %s", user_id, e)
    return _DEFAULT_L1_LANGUAGE_ID


def _has_attempt_today(db, user_id, test_id, language_id):
    """True when the user has a ``test_attempts`` row for this test since the
    start of their local day (ADR-022) — the same check
    ``TestService.mark_daily_test_complete`` makes. This is the ``?mode=produce``
    withholding rule: before today's attempt is submitted the L2 text stays
    hidden, exactly as ``?mode=dictation`` hides the transcript."""
    day_start = local_day_start_utc(plan_timezone(db, user_id, language_id))
    resp = (
        db.table('test_attempts').select('id')
        .eq('user_id', user_id).eq('test_id', test_id)
        .gte('created_at', day_start.isoformat())
        .limit(1).execute()
    )
    return bool(resp.data)


def _load_sentence_rows(db, test_id):
    resp = (
        db.table('test_sentences').select(_SENTENCE_COLUMNS)
        .eq('test_id', test_id).order('idx').execute()
    )
    return resp.data or []


def _load_active_references(db, sentence_ids, l1_language_id):
    """``{sentence_id: {l1_text, tightness, review_verdict}}`` for the active
    reference of each sentence in this L1 (at most one active per pair)."""
    if not sentence_ids:
        return {}
    resp = (
        db.table('test_sentence_references')
        .select('sentence_id, l1_text, tightness, review_verdict')
        .in_('sentence_id', list(sentence_ids))
        .eq('l1_language_id', l1_language_id)
        .eq('is_active', True)
        .execute()
    )
    return {row['sentence_id']: row for row in (resp.data or [])}


def build_sentence_payload(rows, references, withhold_l2):
    """Shape the endpoint's ``sentences`` list from ``test_sentences`` rows and
    the active-reference map. ``l2_text`` is dropped when ``withhold_l2``."""
    out = []
    for row in rows:
        ref = references.get(row.get('id'))
        item = {
            'idx': row['idx'],
            'char_start': row['char_start'],
            'char_end': row['char_end'],
            'token_start': row.get('token_start'),
            'token_end': row.get('token_end'),
            'reference': (
                {'l1_text': ref['l1_text'], 'tightness': ref.get('tightness')} if ref else None
            ),
        }
        if not withhold_l2:
            item['l2_text'] = row['l2_text']
        out.append(item)
    return out


@tests_bp.route('/<identifier>/sentences', methods=['GET'])
@supabase_jwt_required
@api_errors('Failed to load sentences')
def get_test_sentences(identifier):
    """Sentence spans of a test with the learner's L1 references (TASK-909).

    ``?l1=<code>`` picks the reference language (default: the user's native
    language, else English). ``?mode=produce`` withholds ``l2_text`` until the
    user has submitted an attempt today — the Produce stage must not leak the
    passage before the test. 404 unknown test; 409 when the sentence rows were
    segmented from a different transcript than the one now stored (stale —
    the backfill script re-segments); an empty ``sentences`` list means the
    test has no rows yet (the client falls back to its own split).
    """
    db = get_db()
    user_id = g.current_user_id
    l1_code = request.args.get('l1')
    mode = (request.args.get('mode') or '').lower()

    test = _find_test_for_sentences(db, identifier)
    if not test:
        return not_found("Test not found")
    test_id, language_id = test['id'], test.get('language_id')

    # An explicit ?l1 code resolves from a dict (no round trip), so an
    # unknown code still 400s before any other read. Without one, the native
    # lookup is a read like the others and joins the parallel batch.
    l1_language_id = _resolve_sentence_l1(db, user_id, l1_code) if l1_code else None
    if l1_code and l1_language_id is None:
        return bad_request("Unknown l1 language code")

    # Independent reads, one batch: L1 (when not given), the sentence rows,
    # and — produce mode only — today's-attempt check (its plan-timezone read
    # is process-cached and fail-soft, so it is pool-safe). References need
    # the rows and the L1, so they stay after. Captured ids only inside the
    # callables: they run outside the request context.
    reads = {}
    if not l1_code:
        reads['l1'] = lambda: _resolve_sentence_l1(db, user_id, None)
    reads['rows'] = lambda: _load_sentence_rows(db, test_id)
    if mode == 'produce':
        reads['attempted'] = lambda: _has_attempt_today(db, user_id, test_id, language_id)
    fetched = dict(zip(reads, run_parallel(*reads.values())))
    if not l1_code:
        l1_language_id = fetched['l1']
        # The pool thread could not reach the request memo; seed it here so
        # later reads in this GET reuse the value. Only a stored native
        # language is seeded — the English fallback is not a stored value,
        # and seeding it would mask the definition-language default.
        if l1_language_id != _DEFAULT_L1_LANGUAGE_ID:
            remember_user_definition_language_id(user_id, l1_language_id)
    rows = fetched['rows']

    stored_hash = test.get('transcript_hash')
    if rows and stored_hash and any(r.get('transcript_hash') != stored_hash for r in rows):
        return api_error(
            "Sentence rows are stale for this transcript", 409, error_code="SENTENCES_STALE",
        )

    withhold = mode == 'produce' and not fetched['attempted']

    references = _load_active_references(db, [r['id'] for r in rows], l1_language_id)
    return api_success(data={
        'test_id': test['id'],
        'l1_language_id': l1_language_id,
        'l2_withheld': withhold,
        'sentences': build_sentence_payload(rows, references, withhold),
    })
