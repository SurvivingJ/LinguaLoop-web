"""Test prestudy: study material, sessions, evidence and Produce."""

from flask import request, g
import logging

from middleware.auth import jwt_required as supabase_jwt_required
from routes.common import get_db
from services.test_service import find_active_test
from services.vocabulary.knowledge_service import VocabularyKnowledgeService
from utils.responses import (
    api_errors, api_success, api_error, bad_request, not_found, forbidden,
)
from utils.validation import json_body

from .blueprint import tests_bp

logger = logging.getLogger("routes.tests")


# ============================================================================
# Test prestudy (wiki/features/test-prestudy.md)
# ============================================================================

# Full row for GET prestudy only: build_prestudy_payload serves the passage,
# token map and furigana/pinyin payloads, and its produce_available check
# reads vocab_token_map + transcript_hash. Every other handler takes a light
# set below -- the transcript/token-map/payload columns are the bulk of the
# row and none of them reads slug/title/audio/difficulty either (the slug
# lookup filters on slug without selecting it).
_PRESTUDY_TEST_COLUMNS = (
    'id, slug, title, language_id, transcript, audio_url, difficulty, target_age_tier, '
    'vocab_sense_ids, vocab_token_map, furigana_payload, pinyin_payload, transcript_hash'
)
# exercises / known / evidence / admit-overflow: the test's linked senses
# (on_demand_exercises, test_sense_ids -- which also keys its questions read
# on id) and its language.
_PRESTUDY_SENSE_COLUMNS = 'id, language_id, vocab_sense_ids'
# session: start_session (and the plan-date lookup) read id + language_id.
_PRESTUDY_SESSION_COLUMNS = 'id, language_id'
# produce: test_sense_ids plus choose_produce_window's token map + hash.
_PRESTUDY_PRODUCE_COLUMNS = 'id, language_id, vocab_sense_ids, vocab_token_map, transcript_hash'
# produce-available: choose_produce_window only, no sense list.
_PRESTUDY_PRODUCE_AVAILABLE_COLUMNS = 'id, language_id, vocab_token_map, transcript_hash'
_PRESTUDY_MAX_ANSWERS = 400
_PRESTUDY_MAX_EXERCISE_ANSWERS = 40


def _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_TEST_COLUMNS):
    """Active test by slug, then by uuid, with the columns the handler needs."""
    return find_active_test(db, identifier, columns)


@tests_bp.route('/<identifier>/prestudy', methods=['GET'])
@supabase_jwt_required
@api_errors('Failed to load prestudy')
def get_test_prestudy(identifier):
    """Study material for one test: passage, word map, glosses in the learner's
    language, their knowledge of each word, and ladder exercises.

    ``?mode=followup`` (after an attempt) adds ``followup_sense_ids``: the
    senses behind the questions answered wrong on the latest attempt.

    Never returns the scored questions' text, choices or answers; only each
    question's linked senses, so the page can rank the words the test turns on.
    """
    db = get_db()
    test = _find_test_for_prestudy(db, identifier)
    if not test:
        return not_found("Test not found")
    from services import prestudy
    followup = None
    if request.args.get('mode') == 'followup':
        # The attempt gate first: a learner who has not taken the test gets
        # the 400 without the gloss lookup or the whole payload build.
        attempt_id, senses = prestudy.wrong_question_senses(db, g.current_user_id, test['id'])
        if not attempt_id:
            return bad_request("Take the test before its follow-up")
        followup = (attempt_id, senses)
    from services.vocabulary.gloss_lookup import get_user_definition_language_id
    gloss_lang = get_user_definition_language_id(db, g.current_user_id)
    payload = prestudy.build_prestudy_payload(db, test, g.current_user_id, gloss_lang)
    if followup:
        attempt_id, senses = followup
        prime = prestudy.latest_prime_session(db, g.current_user_id, test['id'])
        payload['followup_sense_ids'] = senses
        payload['attempt_id'] = attempt_id
        payload['primed_sense_ids'] = (prime or {}).get('words_quizzed') or []
    return api_success(data=payload)


@tests_bp.route('/<identifier>/prestudy/exercises', methods=['GET'])
@supabase_jwt_required
@api_errors('Failed to load exercises')
def get_test_prestudy_exercises(identifier):
    """Ladder exercises for words that joined the prime's drill set on the page
    ("I don't know this"); the payload carries exercises for the drill words
    only (ADR-049 open question 1).

    ``?sense_ids=11,12,...``: 1-20 distinct ids (400 otherwise). Ids that are
    not linked to this test (``tests.vocab_sense_ids``) or not numbers are
    ignored. Returns ``{sense_ids: [served ids], exercises: {sense_id:
    [{id, type, group, level, c}]}}``, the payload's ``exercises`` shape; a
    served sense with no exercise has no key. Never queues generation.
    """
    from services import prestudy
    tokens = list(dict.fromkeys(t.strip() for t in (request.args.get('sense_ids') or '').split(',') if t.strip()))
    if not tokens or len(tokens) > prestudy.MAX_ON_DEMAND_SENSES:
        return bad_request(f"sense_ids must list 1-{prestudy.MAX_ON_DEMAND_SENSES} sense ids")
    db = get_db()
    test = _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_SENSE_COLUMNS)
    if not test:
        return not_found("Test not found")
    requested = [int(t) for t in tokens if t.isascii() and t.isdigit()]
    from services.vocabulary.gloss_lookup import get_user_definition_language_id
    served, exercises = prestudy.on_demand_exercises(
        db, test, requested,
        nl_language_id=get_user_definition_language_id(db, g.current_user_id))
    return api_success(data={'sense_ids': served, 'exercises': exercises})


@tests_bp.route('/<identifier>/prestudy/session', methods=['POST'])
@supabase_jwt_required
@api_errors('Failed to start prestudy')
def start_test_prestudy_session(identifier):
    """Open a prestudy_sessions row when the page loads.

    Body: {test_type, trigger, plan_mode, unknown_share, mode, session_block_id}.
    ``unknown_share`` is the snapshot at open and is never recomputed.
    Returns {session_id} (null until migrations/prestudy_workflow.sql is applied).
    """
    db = get_db()
    test = _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_SESSION_COLUMNS)
    if not test:
        return not_found("Test not found")
    body = json_body(silent=True)
    from services import prestudy
    load_date = None
    if body.get('session_block_id'):
        from services.day_boundary import plan_today_iso
        load_date = plan_today_iso(db, g.current_user_id, int(test['language_id']))
    session_id = prestudy.start_session(
        db, g.current_user_id, test,
        test_type=body.get('test_type') or 'reading', trigger=body.get('trigger') or 'opt_in',
        plan_mode=body.get('plan_mode'), unknown_share=body.get('unknown_share'),
        mode=body.get('mode') or 'prime', session_block_id=body.get('session_block_id'),
        load_date=load_date,
    )
    return api_success(data={'session_id': session_id})


def _record_prestudy_exercises(db, user_id, exercise_answers, allowed):
    """Ladder exercises answered in the prime -> exercise_attempts (source
    prestudy) + exercise BKT. Only exercises of this test's senses count."""
    from services.practice_session_service import get_practice_session_service
    ids = []
    by_id = {}
    for a in exercise_answers[:_PRESTUDY_MAX_EXERCISE_ANSWERS]:
        if isinstance(a, dict) and isinstance(a.get('exercise_id'), str) and a['exercise_id'] not in by_id:
            by_id[a['exercise_id']] = a
            ids.append(a['exercise_id'])
    if not ids:
        return 0
    rows = db.table('exercises').select('id, exercise_type, word_sense_id, language_id') \
        .in_('id', ids).eq('is_active', True).execute().data or []
    svc = get_practice_session_service()
    recorded = 0
    for ex in rows:
        if ex.get('word_sense_id') not in allowed:
            continue
        a = by_id.get(str(ex['id'])) or {}
        try:
            svc.record_prestudy_exercise_attempt(
                user_id, ex, bool(a.get('correct')) and not a.get('idk'),
                user_response={'given': str(a.get('given') or '')[:500], 'idk': bool(a.get('idk'))},
            )
            recorded += 1
        except Exception as e:
            logger.warning("prestudy exercise %s not recorded: %s", ex.get('id'), e)
    return recorded


@tests_bp.route('/<identifier>/prestudy/known', methods=['POST'])
@supabase_jwt_required
@api_errors('Failed to record known words')
def mark_prestudy_known(identifier):
    """"I already know this word": record the learner's self-report (ADR-078).

    Body: {sense_ids: [int, ...]} (at most prestudy.MAX_KNOWN_PER_CALL). Only
    senses of this test are written; others are ignored. The estimate rises to
    at least 0.90 and never falls; no ladder admission, no frequency inference.
    Returns {saved, sense_ids}: ``saved`` is false when the write failed, and the
    page then keeps the marks and sends them again.
    """
    db = get_db()
    test = _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_SENSE_COLUMNS)
    if not test:
        return not_found("Test not found")
    body = json_body(silent=True)
    ids = body.get('sense_ids')
    if not isinstance(ids, list) or not ids:
        return bad_request("sense_ids must be a non-empty list")
    from services import prestudy
    if len(ids) > prestudy.MAX_KNOWN_PER_CALL:
        return bad_request(f"at most {prestudy.MAX_KNOWN_PER_CALL} sense_ids")
    written = prestudy.record_self_reported_known(
        db, g.current_user_id, int(test['language_id']), ids, prestudy.test_sense_ids(db, test))
    return api_success(data={'saved': written is not None, 'sense_ids': written or []})


@tests_bp.route('/<identifier>/prestudy/evidence', methods=['POST'])
@supabase_jwt_required
@api_errors('Failed to record prestudy answers')
def submit_test_prestudy_evidence(identifier):
    """Record a finished prime (or post-test follow-up) in one call.

    Body: {session_id?, mode?: 'prime'|'followup', answers: [{sense_id, correct,
    idk, stage}], exercise_answers?: [{exercise_id, correct, idk, given}],
    metrics?: {...}}.

    * Word answers: one word-test evidence point per sense (majority of its
      answers; "I don't know" counts as wrong). The prime writes with
      side_effects=False (no ladder admission, no new-word quota); the
      follow-up writes with side effects, so its senses enter Queue A1 as the
      post-test quiz's do.
    * Exercise answers: exercise_attempts tagged source=prestudy + exercise BKT.
    * Session: measurement record, minutes to the ledger (kind prestudy),
      next-day review rows, generation requests for primed words that have no
      exercises.
    Only senses of this test are accepted.
    """
    db = get_db()
    test = _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_SENSE_COLUMNS)
    if not test:
        return not_found("Test not found")
    body = json_body(silent=True)
    answers = body.get('answers') or []
    exercise_answers = body.get('exercise_answers') or []
    if not isinstance(answers, list) or not isinstance(exercise_answers, list):
        return bad_request("answers and exercise_answers must be lists")
    if not answers and not exercise_answers and not body.get('session_id'):
        return bad_request("answers must be a non-empty list")
    if len(answers) > _PRESTUDY_MAX_ANSWERS:
        return bad_request(f"at most {_PRESTUDY_MAX_ANSWERS} answers")
    from services import prestudy
    user_id = g.current_user_id
    language_id = int(test['language_id'])
    allowed = prestudy.test_sense_ids(db, test)
    # Words the learner marked "I already know this" (ADR-078): the self-report is
    # their evidence, so earlier answers about them are not written (the last
    # statement wins), they are never admitted as new words, and nothing is generated.
    in_metrics = body.get('metrics') if isinstance(body.get('metrics'), dict) else {}
    marked_known = set(prestudy._sense_list(in_metrics.get('marked_known_sense_ids'), allowed))
    allowed_evidence = allowed - marked_known
    session = prestudy.get_session(db, user_id, body.get('session_id'))
    if session and session.get('test_id') != test['id']:
        session = None
    mode = 'followup' if (body.get('mode') == 'followup' or (session or {}).get('mode') == 'followup') else 'prime'

    rows = prestudy.evidence_rows(answers, allowed_evidence)
    updates = []
    if rows:
        updates = VocabularyKnowledgeService(db).update_from_word_tests_batch(
            user_id=user_id, language_id=language_id,
            results=rows, side_effects=(mode == 'followup'),
        ) or []
    n_ex = _record_prestudy_exercises(db, user_id, exercise_answers, allowed_evidence) if exercise_answers else 0

    out = {'updates': updates, 'recorded': len(rows), 'exercises_recorded': n_ex, 'session': None}
    if session and session.get('status') == 'open':
        reasons = prestudy.followups_from_answers(answers, allowed_evidence)
        if mode == 'followup':
            prime = prestudy.latest_prime_session(db, user_id, test['id'])
            reasons.update(prestudy.primed_missed((prime or {}).get('words_quizzed'), answers, allowed))
        metrics = body.get('metrics') if isinstance(body.get('metrics'), dict) else {}
        out['session'] = prestudy.complete_session(db, user_id, session, metrics, allowed, reasons)
        if mode == 'prime':
            # Primed words with no ladder exercises -> generation (reason prestudy)
            quizzed = [int(s) for s in (metrics.get('words_quizzed') or []) if str(s).isdigit()]
            quizzed = [s for s in quizzed if s in allowed and s not in marked_known]
            have = prestudy.senses_with_exercises(db, quizzed) if quizzed else set()
            out['generation_queued'] = prestudy.request_generation(
                db, quizzed, language_id, {str(s): [True] for s in have})
    if mode == 'prime':
        # New-word drill (ADR-040): drilled words enter the ladder's intro
        # drill; a word that met session 1's target in the prime starts at
        # session 2. Words over today's quota come back as `overflow`.
        try:
            from services import intro_drill
            from services.practice_session_service import PracticeSessionService
            metrics = body.get('metrics') if isinstance(body.get('metrics'), dict) else {}
            drilled = [int(s) for s in (metrics.get('words_quizzed') or [])
                       if str(s).isdigit() and int(s) in allowed_evidence]
            met = {int(s) for s in (metrics.get('met_sense_ids') or []) if str(s).isdigit()}
            out['intro'] = intro_drill.admit_prestudy(
                PracticeSessionService(db), user_id, language_id, drilled, met)
        except Exception as e:
            logger.warning("prestudy intro admission failed for %s: %s", identifier, e)
    return api_success(data=out)


@tests_bp.route('/<identifier>/prestudy/admit-overflow', methods=['POST'])
@supabase_jwt_required
@api_errors('Failed to add words')
def admit_prestudy_overflow(identifier):
    """'Add them all now': start the prime's over-quota words today.

    Body: {sense_ids: [...]}. Only words of this test that the prime queued in
    the last 6 hours qualify (services.intro_drill.overload).
    """
    db = get_db()
    test = _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_SENSE_COLUMNS)
    if not test:
        return not_found("Test not found")
    body = json_body(silent=True)
    ids = body.get('sense_ids')
    if not isinstance(ids, list) or not ids or len(ids) > 200:
        return bad_request("sense_ids must be a list of 1-200 ids")
    from services import prestudy, intro_drill
    allowed = prestudy.test_sense_ids(db, test)
    ids = [int(s) for s in ids if str(s).isdigit() and int(s) in allowed]
    done = intro_drill.overload(db, g.current_user_id, int(test['language_id']), ids)
    return api_success(data={'started': done})


@tests_bp.route('/<identifier>/prestudy/produce', methods=['POST'])
@supabase_jwt_required
@api_errors('Failed to start Produce')
def start_test_prestudy_produce(identifier):
    """Produce: open a dual-translation passage on the window of this test with
    the most primed senses (tie-break: senses behind wrong questions, then
    shorter). Requires an attempt (DT's rule). Body: {l1_language_id?}.

    Returns the object ``routes.dual_translation.open_range_passage`` builds
    plus ``sentence_start``/``sentence_end``; 422 NO_WINDOW when no 2-4
    sentence window has usable references in the learner's language.
    """
    db = get_db()
    test = _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_PRODUCE_COLUMNS)
    if not test:
        return not_found("Test not found")
    from services import prestudy
    from services.vocabulary.gloss_lookup import get_user_definition_language_id
    user_id = g.current_user_id
    body = json_body(silent=True)
    try:
        requested = int(body.get('l1_language_id') or get_user_definition_language_id(db, user_id) or 2)
    except (TypeError, ValueError):
        return bad_request("l1_language_id must be a language id")
    l1 = prestudy.resolve_produce_l1(int(test['language_id']), requested)
    if not l1:
        return api_error("No reference language for this test", 422, error_code="NO_WINDOW")
    attempt_id, wrong = prestudy.wrong_question_senses(db, user_id, test['id'])
    if not attempt_id:
        return forbidden("Take the test before Produce")
    prime = prestudy.latest_prime_session(db, user_id, test['id'])
    primed = [int(s) for s in ((prime or {}).get('words_quizzed') or [])]
    if not primed:
        # prime skipped or not recorded: target the words the client says
        # were unknown (still restricted to this test's senses below)
        primed = [int(s) for s in (body.get('fallback_sense_ids') or []) if str(s).isdigit()][:24]
    allowed = prestudy.test_sense_ids(db, test)
    primed = [s for s in primed if s in allowed][:24]
    window = prestudy.choose_produce_window(db, test, l1, primed, wrong)
    if not window:
        return api_error("No sentence window with references in your language", 422, error_code="NO_WINDOW")
    from routes.dual_translation import open_range_passage
    return open_range_passage(
        db, user_id, str(test['id']), window[0], window[1], l1, primed,
        extra={'sentence_start': window[0], 'sentence_end': window[1], 'test_id': test['id']},
    )


@tests_bp.route('/<identifier>/prestudy/produce-available', methods=['GET'])
@supabase_jwt_required
@api_errors('Failed to check Produce')
def get_test_prestudy_produce_available(identifier):
    """Whether Produce (POST .../prestudy/produce) can open a passage on this
    test for the learner: {produce_available, l1_language_id}.

    The result screen's fallback when it has no answer already (the prestudy
    payload carries the same flag, and the prestudy page leaves it in
    sessionStorage for the result screen). Same rule as the produce route
    (prestudy.produce_available -> choose_produce_window); two reads.
    """
    db = get_db()
    test = _find_test_for_prestudy(db, identifier, columns=_PRESTUDY_PRODUCE_AVAILABLE_COLUMNS)
    if not test:
        return not_found("Test not found")
    from services import prestudy
    from services.vocabulary.gloss_lookup import get_user_definition_language_id
    l1 = prestudy.resolve_produce_l1(int(test['language_id']),
                                     get_user_definition_language_id(db, g.current_user_id))
    return api_success(data={'produce_available': prestudy.produce_available(db, test, l1),
                             'l1_language_id': l1})
