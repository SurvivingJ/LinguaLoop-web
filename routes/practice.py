# routes/practice.py
"""Practice Engine routes — canonical merged surface (Phase 12).

Replaces the split between /api/exercises/session and /api/vocab-dojo/session
with a single mode-dispatched endpoint. See [[features/practice-engine.tech]]
and [[decisions/ADR-007-merge-exercises-vocab-dojo]].

Endpoints:
  GET  /api/practice/session   — fetch a session in the requested mode
  POST /api/practice/attempt   — submit an attempt, propagate BKT/FSRS/progress
  GET  /api/practice/explanations/<exercise_id> — per-option feedback (ADR-064)

Gate / stress-test marker items in the response carry only
`is_gate_marker` / `is_stress_test_marker` + `sense_id` + `gate_name`.
The FE materialises the actual battery by calling the existing
/api/vocab-dojo/gate or /stress-test endpoints (unchanged by the merger).
"""

from flask import Blueprint, request, g
import json
import logging

from middleware.auth import jwt_required as supabase_jwt_required
from routes.common import get_db
from services.attempt_timing import clamp_time_taken_ms
from utils.responses import api_errors, ApiResponse, api_success, bad_request, server_error
from utils.validation import json_body, require_language_id

logger = logging.getLogger(__name__)
practice_bp = Blueprint("practice", __name__)

# The stored answer is a few short fields; the longest so far is about 150 characters.
MAX_USER_RESPONSE_CHARS = 8000


# ---------------------------------------------------------------------------
# GET /api/practice/session?mode=...&minutes=...&language_id=...&debug=0|1
# ---------------------------------------------------------------------------

_VALID_MODES = ('acquisition', 'maintenance', 'auto')


def _service():
    # Imported on use: the service module pulls in the practice engine.
    from services.practice_session_service import get_practice_session_service
    return get_practice_session_service()


@practice_bp.route('/session', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to build practice session")
@require_language_id
def get_practice_session(language_id: int) -> ApiResponse:
    """Return today's Practice session.

    Query params:
        language_id : required (int)
        mode        : optional, one of {acquisition, maintenance, auto}
                      (default: auto)
        minutes     : optional time budget (1..180; default 15)
        debug       : optional (0|1); when 1, items include score_breakdown
        tail        : optional (0|1); 1 = optional-tail round (session-budget-settings)
    """
    mode = (request.args.get('mode') or 'auto').lower()
    if mode not in _VALID_MODES:
        return bad_request(
            f"mode must be one of {_VALID_MODES} (got {mode!r})"
        )

    minutes = request.args.get('minutes', 15, type=int)
    if minutes < 1 or minutes > 180:
        return bad_request("minutes must be between 1 and 180")

    debug = request.args.get('debug', '0') == '1'
    # session-budget-settings: tail=1 marks an optional-tail round.
    tail = (request.args.get('tail') or '0').lower() in ('1', 'true')

    payload = _service().get_session(
        user_id=g.current_user_id,
        language_id=int(language_id),
        mode=mode,
        target_minutes=minutes,
        debug=debug,
        tail=tail,
    )

    if isinstance(payload, dict) and 'error' in payload:
        code = payload.get('code', 'E_UNKNOWN')
        if code in ('E_LANG', 'E_MODE', 'E_RANGE'):
            return bad_request(payload.get('error', code))
        return server_error(payload.get('error', code))

    return api_success(payload)


# ---------------------------------------------------------------------------
# GET /api/practice/extra?language_id=&reviews=0|1&new_words=0..10&exclude=1,2
# ---------------------------------------------------------------------------

@practice_bp.route('/extra', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to build extra practice round")
@require_language_id
def get_practice_extra(language_id: int) -> ApiResponse:
    """One open-ended Practice round past today's budget (ADR-036).

    Query params:
        language_id : required (int)
        reviews     : optional (0|1); 1 = include up to 10 review items
                      (due first, then review-ahead)
        new_words   : optional (0..10); new words to learn this round, admitted
                      past the daily quota when needed
        exclude     : optional comma-separated sense ids to keep out of the
                      review half (the previous round's words)
    At least one of reviews / new_words must be requested.
    """
    reviews = _truthy(request.args.get('reviews', '0'))
    new_words = request.args.get('new_words', 0, type=int)
    from services.practice_session_service import EXTRA_NEW_WORDS_MAX
    if new_words is None or new_words < 0 or new_words > EXTRA_NEW_WORDS_MAX:
        return bad_request(f"new_words must be between 0 and {EXTRA_NEW_WORDS_MAX}")
    if not reviews and new_words == 0:
        return bad_request("request reviews=1 and/or new_words>0")
    exclude = []
    for part in (request.args.get('exclude') or '').split(','):
        part = part.strip()
        if part.isdigit():
            exclude.append(int(part))

    payload = _service().get_extra_round(
        user_id=g.current_user_id,
        language_id=int(language_id),
        reviews=reviews,
        new_words=new_words,
        exclude_sense_ids=exclude[:200],
    )
    if isinstance(payload, dict) and 'error' in payload:
        return bad_request(payload.get('error'))
    return api_success(payload)


# ---------------------------------------------------------------------------
# POST /api/practice/attempt
# ---------------------------------------------------------------------------

@practice_bp.route('/attempt', methods=['POST'])
@supabase_jwt_required
@api_errors("Failed to submit attempt")
def submit_practice_attempt() -> ApiResponse:
    """Record a Practice attempt with BKT + FSRS + Study Plan progress updates.

    Body:
        exercise_id   : required (uuid str)
        is_correct    : required (bool)
        user_response : optional (dict)
        time_taken_ms : optional (int) — render→submit elapsed for this item;
                        drives weekly practice-minute accrual (TASK-701).
        expected_seconds : optional (int) — the item's p50 time estimate;
                        credited as a fallback when time_taken_ms is missing,
                        zero, or absurdly large.
        session_mode  : optional ('acquisition'|'maintenance'); when set,
                        record_session_progress is called to bump the
                        weekly_plan_states counter for the right Practice
                        mode. Omit for non-plan-tracked attempts (e.g. admin
                        tooling).
        language_id   : optional override; otherwise looked up from
                        exercises.language_id.
        tail / is_tail: optional bool; the attempt belongs to an optional-tail
                        round (echoed from the session payload).
        exercise_context: optional 'standard' | 'gate' | 'stress_test' — an item
                        of a threshold-gate or stress-test battery moves the
                        ladder with that battery's learn/slip rates.
    """
    data = json_body()
    exercise_id = data.get('exercise_id')
    if not exercise_id:
        return bad_request("exercise_id required")

    if 'is_correct' not in data:
        return bad_request("is_correct required")

    user_response = data.get('user_response')
    if user_response is not None and not isinstance(user_response, dict):
        return bad_request("user_response must be an object")
    if user_response and len(json.dumps(user_response, ensure_ascii=False)) > MAX_USER_RESPONSE_CHARS:
        return bad_request("user_response is too large")

    # Virtual items have no DB row — accept silently for FE simplicity.
    if str(exercise_id).startswith('virtual-'):
        return api_success({
            'is_correct': bool(data.get('is_correct', False)),
            'exercise_type': data.get('exercise_type') or 'virtual',
            'virtual': True,
        })

    # Gate / stress markers should NOT be POSTed here — they flow through
    # the existing /api/vocab-dojo/gate and /stress-test endpoints.
    if data.get('is_gate_marker') or data.get('is_stress_test_marker'):
        return bad_request(
            "Gate and stress-test markers must be submitted via the "
            "existing /api/vocab-dojo/gate and /stress-test endpoints."
        )

    session_mode = data.get('session_mode')
    if session_mode is not None and session_mode not in ('acquisition', 'maintenance'):
        return bad_request("session_mode must be 'acquisition' or 'maintenance'")

    service = _service()

    # TASK-532: cloze_typed is graded on the server, not in the browser.
    # The comparison is a normalisation rule (NFKC, t2s, case, trailing
    # punctuation); duplicating it in JS would leave two implementations of
    # one rule to keep in step. The client still sends is_correct — for
    # this type it is a hint that gets overwritten.
    typed_grade = _grade_typed_if_needed(str(exercise_id), data)
    if typed_grade is not None:
        data['is_correct'] = typed_grade['is_correct']
        response = dict(data.get('user_response') or {})
        response['grading'] = typed_grade
        data['user_response'] = response

    # TASK-533: a speed-round attempt updates FSRS only. A slow-but-correct
    # answer under a clock is not evidence that a mastered word's family
    # confidence has decayed, so it must not move the ladder — see
    # speed_round.UPDATES_FAMILY_CONFIDENCE.
    if data.get('is_speed_round'):
        result = service.record_speed_round_attempt(
            user_id=g.current_user_id,
            exercise_id=str(exercise_id),
            is_correct=bool(data['is_correct']),
            time_taken_ms=clamp_time_taken_ms(data.get('time_taken_ms')),
            timed_out=bool(data.get('timed_out')),
        )
    else:
        result = service.record_attempt_with_updates(
            user_id=g.current_user_id,
            exercise_id=str(exercise_id),
            is_correct=bool(data['is_correct']),
            user_response=data.get('user_response'),
            time_taken_ms=clamp_time_taken_ms(data.get('time_taken_ms')),
            session_mode=session_mode,
            language_id=data.get('language_id'),
            expected_seconds=data.get('expected_seconds'),
            is_tail=_truthy(data.get('is_tail', data.get('tail'))),
            exercise_context=data.get('exercise_context') or 'standard',
        )

    if isinstance(result, dict) and result.get('error'):
        return server_error(result['error'])

    return api_success(result)


def _truthy(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ('1', 'true')
    return bool(v)


#: Exercise types whose correctness the server decides rather than the client.
#: Only free-input types belong here — for a multiple-choice item the correct
#: option is already in the payload, so re-deciding it server-side would add a
#: query and protect nothing.
_SERVER_GRADED_TYPES = ('cloze_typed',)


def _grade_typed_if_needed(exercise_id: str, data: dict):
    """Re-grade a free-input answer server-side, or None if not applicable.

    Returns None — meaning "leave the client's verdict alone" — for every type
    outside :data:`_SERVER_GRADED_TYPES`, and also when the item cannot be
    loaded. Failing open matters here: a learner who typed the right answer
    should not be marked wrong because a lookup failed, and the alternative
    (rejecting the attempt) loses their work entirely.
    """
    response = data.get('user_response') or {}
    typed = response.get('typed') if isinstance(response, dict) else None
    if typed is None:
        return None

    from services.exercise_content import store
    # word_sense_id is hydrate's sense key (ADR-049 §9).
    try:
        db = get_db()
        row = (
            db
            .table('exercises')
            .select(store.select_columns(
                'exercise_type, {content}, language_id, word_sense_id'))
            .eq('id', exercise_id)
            .limit(1)
            .execute()
        )
        item = (row.data or [None])[0]
    except Exception as exc:
        logger.warning("typed-grade lookup failed for %s: %s", exercise_id, exc)
        return None

    if not item or item.get('exercise_type') not in _SERVER_GRADED_TYPES:
        return None

    # Content through the exercise-content store (ADR-049). Content that
    # cannot be found fails open, like a failed lookup.
    item['id'] = exercise_id
    try:
        store.hydrate([item], language_id=item.get('language_id'), drop_missing=False)
    except Exception as exc:
        logger.warning("typed-grade content lookup failed for %s: %s", exercise_id, exc)
        return None
    if item.get('content') is None:
        return None

    from services.vocabulary_ladder.deterministic.cloze_typed import grade
    return grade(
        item.get('content') or {},
        typed,
        data.get('language_id') or item.get('language_id'),
    )


# ---------------------------------------------------------------------------
# GET /api/practice/explanations/<exercise_id>
# ---------------------------------------------------------------------------

@practice_bp.route('/explanations/<exercise_id>', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to load explanations")
def get_exercise_explanations(exercise_id: str) -> ApiResponse:
    """Why each option of an item is right or wrong, in the learner's language.

    For a spot-the-error item: each sentence's meaning, explanation and (for
    the wrong one) correction, aligned with ``content.sentences``. Generated
    once per item and language, then cached (ADR-064); a first request waits
    for the model (seconds) unless the session already started it.

    Returns ``{state, exercise_id, option_explanations?, explanation_language?}``;
    ``state`` is ``ready``, ``pending`` (ask again shortly), ``unsupported``
    (not an explainable item) or ``unavailable`` (no usable answer).
    """
    import uuid
    from services import exercise_explanations
    from services.vocabulary.gloss_lookup import get_user_definition_language_id
    try:
        exercise_id = str(uuid.UUID(exercise_id))
    except (ValueError, AttributeError):
        return bad_request("exercise_id must be a UUID")
    db = get_db()
    state, payload = exercise_explanations.get_or_generate(
        db, exercise_id, get_user_definition_language_id(db, g.current_user_id))
    return api_success({'state': state, 'exercise_id': exercise_id, **(payload or {})})


# ---------------------------------------------------------------------------
# GET /api/practice/speed-round
# ---------------------------------------------------------------------------

@practice_bp.route('/speed-round', methods=['GET'])
@supabase_jwt_required
@api_errors("Failed to compose speed round")
@require_language_id
def get_speed_round(language_id: int) -> ApiResponse:
    """Return a timed fluency battery over the learner's mastered words.

    Query params:
        language_id      : required (int)
        size             : optional battery size (10..20; default 20)
        seconds_per_item : optional per-item clock (3..30; default 8)

    An empty battery is a 200 with ``no_content_reason``, not an error: "you
    have not mastered enough words yet" is a normal state for most learners
    and the FE renders it as a nudge rather than a failure.
    """
    from services.vocabulary_ladder.speed_round import (
        DEFAULT_SECONDS_PER_ITEM, MAX_BATTERY, get_speed_round_composer,
    )

    battery = get_speed_round_composer().compose(
        user_id=g.current_user_id,
        language_id=int(language_id),
        size=request.args.get('size', MAX_BATTERY, type=int),
        seconds_per_item=request.args.get(
            'seconds_per_item', DEFAULT_SECONDS_PER_ITEM, type=int,
        ),
    )
    return api_success(battery.to_payload())


# ---------------------------------------------------------------------------
# POST /api/practice/intro/complete — new-word drill (ADR-040)
# ---------------------------------------------------------------------------

@practice_bp.route('/intro/complete', methods=['POST'])
@supabase_jwt_required
@api_errors('Failed to record intro words')
def complete_intro_words() -> ApiResponse:
    """Record finished words of an intro block and advance their sessions.

    Body: {results: [{sense_id, stage, n_words, formats: [...],
            attempts: [{pos, format, correct, idk, ms, exercise_id?, given?}],
            shown?: {pos, ms}}]}

    The server recounts each word with the drill's rules (the client's
    "passed" is never read). A word that is not the caller's intro row at that
    stage is reported ``ok: false`` (a replay of a finished word is a no-op).
    """
    data = json_body(silent=True)
    results = data.get('results')
    if not isinstance(results, list) or not results or len(results) > 40:
        return bad_request("results must be a list of 1-40 words")
    from services import intro_drill
    db = _service().db
    out = []
    for r in results:
        if not isinstance(r, dict):
            return bad_request("each result must be an object")
        try:
            sid, stage = int(r.get('sense_id')), int(r.get('stage'))
        except (TypeError, ValueError):
            return bad_request("sense_id and stage must be integers")
        if stage not in intro_drill.INTRO_TARGETS or not isinstance(r.get('attempts'), list):
            return bad_request("stage must be 1-4 and attempts a list")
        out.append(intro_drill.complete_word(db, g.current_user_id, {**r, 'sense_id': sid, 'stage': stage}))
    return api_success({'results': out})
