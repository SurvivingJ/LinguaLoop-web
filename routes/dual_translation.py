# routes/dual_translation.py
"""Dual Translation routes (TASK-607) — serve + grade L1->L2 reproductions.

Endpoints:
  GET  /api/dual-translation/next               — serve the next passage
  POST /api/dual-translation/<id>/submit        — grade a reproduction
  GET  /api/dual-translation/profile            — error-profile dashboard

This module owns the dt_submission/dt_grade/dt_error_instance persistence;
the actual grading is delegated wholesale to
``services.dual_translation.grader_cascade.grade_submission`` (TASK-606),
which is a pure function of (gold, reproduction, config) and never touches
the DB itself. Mistakes are practised through guided self-repair
(``services.dual_translation.repair``). The older spaced "error card" queue
(``dt_card``) was retired 2026-12-18 (ADR-062, part 1); its tables are kept,
unused.

dt_* tables have no RLS yet (TASK-602 notes: "ownership enforcement ... is
called out in the tech spec as an application-layer" concern) — every
submission read here re-checks ``user_id`` by hand before returning
anything.

L1 resolution: no table recorded a learner's native language before this
task (``user_languages`` is the L2 *study*-language enrollment table, not
an L1 designation). ``users.native_language_id`` was added alongside this
task (see migrations/add_users_native_language.sql) specifically so
``GET /next`` has somewhere real to read it from; it is nullable and
defaults to English until an onboarding UI sets it.
"""

import hashlib
import logging
import time
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from flask import Blueprint, request, g, current_app

from config import Config
from middleware.auth import jwt_required as supabase_jwt_required
from services.dimension_service import DimensionService
from services.dual_translation import atomic_save
from services.dual_translation import primed_token
from services.dual_translation import output_sanitizer
from services.dual_translation import provider_errors
from services.dual_translation import profile_view
from services.dual_translation import word_known
from services.concurrency import read_chunks, run_parallel
from services.dual_translation.grader_cascade import grade_submission, get_active_rubric
from services.dual_translation.repair import budget as repair_budget
from services.dual_translation.repair import hooks as repair_hooks
from services.dual_translation.passage_builder import (
    SOURCE_KIND, DEFAULT_STATUS, MAX_WINDOW, difficulty_to_age_tier, join_sentences,
)
from services.dual_translation.sentence_refs import LANG_CODE as _LANG_CODE, FLOOR_OVERRIDE_REVIEWS
from services.vocabulary.knowledge_service import VocabularyKnowledgeService
from services.study_time import clamp_active_ms, credit_study_time
from utils.responses import (
    ApiResponse, api_success, api_error, bad_request, not_found, forbidden, server_error,
)

logger = logging.getLogger(__name__)
dual_translation_bp = Blueprint("dual_translation", __name__)

# GET /next retries (2026-11-30): a passage the learner translated and got
# wrong comes back, ahead of anything new, once the wait is over. "Wrong" is a
# latest overall band at or below DT_RETRY_BAND_MAX; the wait is
# DT_RETRY_AFTER_HOURS since that grade; a passage stops coming back after
# DT_RETRY_MAX_GRADES graded tries in all (the first one plus the retries) or
# as soon as a try reaches a band above the cutoff. A skipped passage is never
# re-served. DT_RETRY_WRONG=false turns retries off.
DT_RETRY_WRONG = os.environ.get('DT_RETRY_WRONG', 'true').strip().lower() in ('1', 'true', 'yes', 'on')
DT_RETRY_BAND_MAX = max(1, int(os.environ.get('DT_RETRY_BAND_MAX', '3')))
DT_RETRY_AFTER_HOURS = max(0, int(os.environ.get('DT_RETRY_AFTER_HOURS', '20')))
DT_RETRY_MAX_GRADES = max(2, int(os.environ.get('DT_RETRY_MAX_GRADES', '3')))
# Retry candidates whose grade count is read per call (oldest first).
_RETRY_CANDIDATE_READ = 8

# Fallback L1 while users.native_language_id is still unset for most rows
# (no onboarding UI captures it yet) — id 2 = English (config.py LANGUAGES).
DEFAULT_L1_LANGUAGE_ID = 2

# GET /next 404 error codes: the learner has no eligible content in this
# language at all (take a test first) vs. has had every eligible passage graded.
NO_PASSAGES = 'NO_PASSAGES'
ALL_DONE = 'ALL_DONE'

# GET /next sentence-window fallback: at most this many attempted tests are
# examined per call (two small reads each), which bounds the call's latency for
# a learner with many attempted tests whose sentences have no references.
MAX_WINDOW_TESTS_PER_CALL = 40

# ADR-018: naturalness is de-emphasized everywhere and hidden outright in the
# rubric "feed-up" at the lowest age tiers, to avoid demotivation.
_NATURALNESS_HIDDEN_AGE_TIERS = (1, 2)

# Review A-01: a second submit of a submission that is being graded in this
# process waits (at most this long) for the first to finish, then normally finds
# its grade through _cached_grade instead of paying the grader again. Past the
# wait the request proceeds exactly as it would have without the lock.
_SUBMIT_LOCK_WAIT_S = 90
_submit_locks: dict = {}  # submission_id -> [threading.Lock, holders + waiters]
_submit_locks_guard = threading.Lock()

# Cross-worker claim-before-grade: the in-process lock above cannot see a
# duplicate submit on another gunicorn worker, which used to pay the grader
# a second time (the stored grade still won at save). A submit now claims
# the submission row first (dt_submission.grading_claimed_at/token,
# migrations/dt_grading_claim.sql) with a conditional update only one
# worker can win; the loser waits like a same-process duplicate — for the
# stored grade, or for the claim to clear — up to _SUBMIT_LOCK_WAIT_S, then
# proceeds exactly as it would have without the claim. The claim is a
# lease: older than _CLAIM_LEASE_S it may be taken over, so a worker that
# dies mid-grade cannot stick the submission. The lease is longer than a
# whole grading chain's model timeouts (single-call 2x30 s + v2 2x120 s +
# explainer/DB reads), so a live grader is not taken over in practice; if
# it ever is, correctness still holds (dt_grade.submission_id UNIQUE +
# the transactional save), only the double-pay returns for that submit.
# The in-process lock stays: it wakes a same-process waiter the moment the
# holder finishes (no polling), and it is the only guard while the claim
# columns are unavailable (migration not yet applied — see _try_claim).
_CLAIM_LEASE_S = 600
_CLAIM_POLL_S = 1.0
# While the claim columns are missing they are treated as unavailable for
# this long (logged once per process), mirroring _ASSET_COLUMN_RETRY_S, so
# applying the migration needs no restart.
_CLAIM_COLUMN_RETRY_S = 600
_claim_columns_state = {'unavailable_until': 0.0, 'logged': False}


# ============================================================================
# GET /next
# ============================================================================

@dual_translation_bp.route('/next', methods=['GET'])
@supabase_jwt_required
def get_next() -> ApiResponse:
    """Serve the next dual-translation passage for the authenticated user.

    Query:
      ``language_id`` — the learner's selected study language (the L2 the
        passage is in). Validated against Config.VALID_LANGUAGE_IDS (400
        otherwise). When absent (an older cached client), the language of the
        learner's most recent test attempt is used.
      ``reserve=1`` — TASK-989: when nothing new is left, serve an already
        graded passage again (least recently graded first). The repeat is
        recorded as a repeat at submit (``_repeat_of``) and kept out of the
        error profile, the guided-repair queue and target-word evidence.
      ``test_id`` — only passages of this test (the test preview page's
        "Translate a passage from this test").

    Selection (``_choose_next``, 2026-11-17; retries added and skipped passages
    dropped 2026-11-30): only sentence windows (ADR-037) whose sentences all
    have a reviewed reference in the learner's L1 (no live generation), never
    one the learner has had graded (except a retry or with ``reserve``):

      0. the passage the learner was last shown and neither translated nor
         skipped (``resumed`` in the answer) — not with ``reserve``;
      0b. a retry (``retry`` and ``repeat_of`` in the answer): a passage graded
         at or below ``DT_RETRY_BAND_MAX`` at least ``DT_RETRY_AFTER_HOURS`` ago
         and graded fewer than ``DT_RETRY_MAX_GRADES`` times, oldest grade
         first — not with ``reserve``;
      1. a new sentence window of a test the learner attempted;
      2. a new sentence window of a test the learner has NOT attempted, nearest
         the learner's level first (``from_untaken_test`` in the answer — the
         client says so, because the passage shows part of that test);
      3. with ``reserve``: a graded passage, least recently graded first.

    A passage the learner skipped is never served again.

    404 ``ALL_DONE`` when nothing is left and the learner has had a passage
    graded in this language (the client then offers ``reserve``);
    ``NO_PASSAGES`` when nothing is eligible at all.

    TASK-990: the reads come from one database call (``dt_next_inputs``) with a
    per-table fallback. TASK-991: a passage the learner was served and never
    started reuses that open submission instead of inserting a new empty row.
    """
    try:
        db = current_app.supabase_service
        if not db:
            return server_error("Database service not configured")

        user_id = g.current_user_id

        raw_language = request.args.get('language_id')
        if raw_language not in (None, ''):
            try:
                l2_language_id = int(raw_language)
            except (TypeError, ValueError):
                return bad_request("language_id must be an integer")
            if l2_language_id not in Config.VALID_LANGUAGE_IDS:
                return bad_request("language_id is not a supported study language")
        else:
            l2_language_id = None
        reserve = request.args.get('reserve') in ('1', 'true')
        only_test = (request.args.get('test_id') or '').strip() or None
        if only_test is not None and not _looks_like_uuid(only_test):
            return bad_request("test_id must be a test id")
        if only_test is not None:
            # The test decides the language: the preview page links here without
            # knowing the learner's selected study language, which may differ
            # (a Japanese test opened while Chinese is selected).
            scoped_test = _get_test_for_passage(db, only_test)
            if not scoped_test:
                return api_error(
                    "No dual-translation passage available yet", 404, error_code=NO_PASSAGES,
                )
            l2_language_id = int(scoped_test['language_id'])

        inputs = _next_inputs(db, user_id, l2_language_id)
        l2_language_id = inputs.l2
        if l2_language_id is None:
            return api_error(
                "No dual-translation passage yet - choose a study language first", 404,
                error_code=NO_PASSAGES,
            )
        choice = _choose_next(db, user_id, inputs.l1, l2_language_id, None,
                              reserve=reserve, test_id=only_test, inputs=inputs)
        if choice['kind'] == 'none':
            if choice.get('all_done'):
                return api_error(
                    "You have translated every passage available to you in this language",
                    404, error_code=ALL_DONE,
                )
            return api_error(
                "No dual-translation passage available yet", 404, error_code=NO_PASSAGES,
            )
        return _serve_choice(db, user_id, inputs, choice)

    except Exception as e:
        logger.error("Error fetching next dual-translation passage: %s", e, exc_info=True)
        return server_error("Failed to fetch next passage")


@dual_translation_bp.route('/test-available', methods=['GET'])
@supabase_jwt_required
def get_test_available() -> ApiResponse:
    """Can the learner translate a passage from this test right now?

    Query: ``test_id`` or ``slug`` (the preview page knows only the slug).
    ``{available, test_id, l1_language_id}``. Same rule
    as the prestudy Produce stage (``services.prestudy.produce_available``: a
    two-sentence window whose references in the learner's L1 all exist and clear
    the tightness floor), with the dual-translation L1 (``users.native_language_id``,
    English when unset). Never fails: any read error answers ``available: false``.
    """
    try:
        db = current_app.supabase_service
        if not db:
            return server_error("Database service not configured")
        test_id = (request.args.get('test_id') or '').strip()
        slug = (request.args.get('slug') or '').strip()
        if test_id:
            if not _looks_like_uuid(test_id):
                return bad_request("test_id must be a test id")
            test = _get_test_for_passage(db, test_id)
        elif slug and len(slug) <= 200:
            rows = (
                db.table('tests').select('id, language_id, difficulty, transcript_hash')
                .eq('slug', slug).eq('is_active', True).limit(1).execute()
            ).data or []
            test = rows[0] if rows else None
        else:
            return bad_request("test_id or slug required")
        if not test:
            return not_found("Test not found")
        l1 = _resolve_l1_language_id(db, g.current_user_id)
        out = {'available': False, 'test_id': str(test['id']), 'l1_language_id': l1}
        if int(l1) != int(test['language_id']):
            from services import prestudy
            out['available'] = prestudy.produce_available(db, test, int(l1))
        return api_success(out)
    except Exception as e:
        logger.warning("dual-translation test availability failed: %s", e)
        return api_success({'available': False})


def _looks_like_uuid(value: str) -> bool:
    import uuid as _uuid
    try:
        _uuid.UUID(str(value))
        return True
    except (TypeError, ValueError, AttributeError):
        return False


# ============================================================================
# POST /<submission_id>/submit
# ============================================================================

@dual_translation_bp.route('/<int:submission_id>/submit', methods=['POST'])
@supabase_jwt_required
def submit(submission_id: int) -> ApiResponse:
    """Grade a reproduction against its passage gold.

    Body: {reproduction: str, idempotency_key: str (optional)}.
    Idempotent: if this submission already has a persisted dt_grade, that
    grade is returned as-is rather than re-grading (dt_grade.submission_id
    is UNIQUE — a submission can only ever be graded once).
    """
    lock = None
    claim_token = None
    try:
        db = current_app.supabase_service
        if not db:
            return server_error("Database service not configured")

        # silent: a malformed body is a 400 below, not an exception -> 500.
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            data = {}
        reproduction = data.get('reproduction')
        idempotency_key = data.get('idempotency_key')
        primed = data.get('primed_token')

        if not reproduction or not isinstance(reproduction, str):
            return bad_request("reproduction required")
        # Invisible/control characters out before grading, so the stored text,
        # the spans and the graded text are the same string (NUL would also fail
        # the dt_submission write). Markup is kept: it is the learner's text.
        reproduction = output_sanitizer.clean_learner_text(reproduction)
        if not reproduction:
            return bad_request("reproduction required")
        if len(reproduction) > output_sanitizer.MAX_REPRODUCTION_CHARS:
            return api_error(
                f"Your translation is longer than {output_sanitizer.MAX_REPRODUCTION_CHARS} characters",
                400, error_code="REPRODUCTION_TOO_LONG",
            )

        submission_row = _get_submission(db, submission_id)
        if not submission_row:
            return not_found("Submission not found")

        if submission_row['user_id'] != g.current_user_id:
            return forbidden("This submission does not belong to you")

        # A-01: a concurrent submit of this submission in this process finishes
        # first; this one then normally takes the cached path below.
        lock = _SubmissionLock(submission_id)
        lock.acquire()

        cached = _cached_grade(db, submission_id)
        if cached is not None:
            return _cached_response(db, g.current_user_id, submission_id, cached)

        # Claim-before-grade across workers: win the submission's grading
        # claim, or wait for the worker that holds it (its stored grade is
        # then served like a cached re-submit). claim_token is None when
        # the claim is unavailable (columns missing / disabled) or the
        # wait ran out — grading then proceeds as it did before the claim
        # existed, guarded by the in-process lock and the save transaction.
        claim_token, claim_cached = _claim_or_wait(db, submission_id)
        if claim_cached is not None:
            return _cached_response(db, g.current_user_id, submission_id, claim_cached)

        # A-28: the reads grading needs depend only on submission_row, so they
        # run as one concurrent wave (outside the request context: ids captured
        # here). Each result is unpacked in the order the reads used to run, so
        # a failure surfaces exactly where and how it did when they were serial.
        user_id = g.current_user_id
        passage_read, repeat_read, tokens_read = run_parallel(
            _outcome(lambda: _get_passage(db, submission_row['passage_id'])),
            # TASK-989: a passage this learner already had graded (re-served on
            # request) is graded and shown as usual but recorded as a repeat.
            _outcome(lambda: _repeat_of(db, user_id, submission_row)),
            _outcome(lambda: _tokens_used_today(db, user_id)),
        )

        passage = _result(passage_read)
        if not passage:
            return server_error("Passage for this submission no longer exists")

        if passage['status'] != 'active':
            return api_error("This passage has been retired", 400, error_code="PASSAGE_RETIRED")

        repeat_of = _result(repeat_read)

        # TASK-601: budget gate. At/over the per-user/day token budget, cap
        # the cascade to Tier 0+1 rather than skip grading — grade_submission
        # never hard-fails on this, it just fails Tier 2's dimensions open.
        max_tier = 'tier1' if _result(tokens_read) >= Config.DT_DAILY_TOKEN_BUDGET else 'tier2'

        # TASK-910: the prestudy Produce stage echoes the signed primed-sense
        # token issued by open_range_passage; its senses become the
        # grader's target words. A bad token is a 400, never a silent drop —
        # the per-word rows are the whole point of that stage.
        target_ctx = None
        if primed is not None:
            try:
                target_ids = primed_token.load(primed, g.current_user_id, passage['id'])
            except primed_token.PrimedTokenError as e:
                return bad_request(str(e))
            if target_ids:
                target_ctx = _target_word_context(db, passage, target_ids)

        with provider_errors.capture() as grading_calls:
            contract = grade_submission(
                db,
                passage_id=passage['id'],
                gold_l2=passage['l2_text'],
                reproduction=reproduction,
                l2_language_id=passage['l2_language_id'],
                l1_language_id=submission_row['l1_language_id'],
                age_tier=passage['age_tier'],
                max_tier=max_tier,
                **(target_ctx or {}),
            )

        # ADR-044: the single-call grader's per-model-call records are storage
        # material, not part of the response contract — take them off before the
        # contract is returned or persisted. With the configured flow's failed
        # calls they become dt_grading_call rows on every exit below, including
        # those that store no grade (the only record of why grading failed).
        call_records = output_sanitizer.sanitize_assets(_grading_call_records(
            contract, contract.pop('grading_assets', None), grading_calls,
            passage['l2_language_id'],
        ))

        # The grading provider refused every call (key limit / no credits /
        # bad key / daily quota) and no model answered: nothing graded this
        # submission and an immediate retry would be refused the same way. Say
        # so with a stable code instead of returning an empty provisional grade
        # (whose UI invites a retry), and save no grade — the submission stays
        # ungraded, so a later submit grades it normally.
        if grading_calls.refused_without_answer():
            _persist_grading_assets(db, submission_id, call_records)
            logger.error(
                "DT grading unavailable: provider refused every grading call "
                "(user=%s submission=%s passage=%s l2=%s max_tier=%s): %s",
                g.current_user_id, submission_id, passage['id'], passage['l2_language_id'],
                max_tier, grading_calls.summary(),
            )
            return api_error(
                "Grading is temporarily unavailable. Your translation was not graded; "
                "please try again later.",
                503, error_code=provider_errors.ERROR_CODE,
            )

        # TASK-628: a v2 grade with no scores (both the Detector and the Verifier
        # failed) is provisional and carries no evidence. Persisting it would poison
        # the idempotency cache — dt_grade.submission_id is UNIQUE, so _cached_grade
        # would then serve that empty grade forever (the TASK-633/ADR-019 hazard).
        # Skip persistence so the learner's retry re-grades; the provisional contract
        # still returns, and the UI shows the "grading incomplete — retry" notice.
        if contract.get('overall_band') is None:
            _persist_grading_assets(db, submission_id, call_records)
            return api_success(contract)

        # A grade that is not well-formed (a band outside 1-4, a malformed span)
        # is never stored half-valid: it is answered as provisional, unsaved,
        # exactly like a grade with no scores, so a retry grades it again.
        problems = output_sanitizer.contract_problems(contract)
        if problems:
            logger.error("DT grade for submission %s not stored, malformed: %s", submission_id, problems[:5])
            _persist_grading_assets(db, submission_id, call_records)
            contract = output_sanitizer.sanitize_contract(contract)
            contract['provisional'] = True
            return api_success(contract)

        # D (2026-11-17): every model-derived string is plain text with a
        # documented cap and no NUL/control characters before it is stored or
        # returned, whatever model produced it.
        contract = output_sanitizer.sanitize_contract(contract)

        try:
            if repeat_of:
                saved = _persist_grade(db, submission_id, reproduction, idempotency_key, contract,
                                       repeat_of=repeat_of)
            else:
                saved = _persist_grade(db, submission_id, reproduction, idempotency_key, contract)
        except Exception as e:
            # The save is one transaction, so a failure here left nothing behind, unless the
            # failure is a lost answer (a timeout after the commit) or the other request's grade
            # landed meanwhile: then the stored grade is the right answer, as for a cached
            # re-submit. With no stored grade the failure is real and stays a 500 (the learner's
            # retry grades again).
            stored = _cached_grade(db, submission_id)
            if stored is None:
                raise
            logger.warning(
                "DT submission %s was graded by a concurrent submit; serving the stored "
                "grade (this request's grade not stored: %s)", submission_id, e,
            )
            return _cached_response(db, g.current_user_id, submission_id, stored)
        if saved is False:
            # ADR-061: a concurrent submit stored its grade first; nothing of this request was
            # written (not even its reproduction). Serve the stored grade, as a cached re-submit.
            stored = _cached_grade(db, submission_id)
            if stored is None:
                raise RuntimeError("dt_save_graded_submission reported a stored grade that "
                                   "cannot be read back")
            logger.info("DT submission %s was graded by a concurrent submit; serving the "
                        "stored grade", submission_id)
            return _cached_response(db, g.current_user_id, submission_id, stored)
        _persist_grading_assets(db, submission_id, call_records)

        if repeat_of:
            # A repeat's errors are kept on dt_grade only (see _persist_grade): no
            # dt_error_instance rows (error profile / recurrence trends / cards),
            # no guided-repair session or queue items, no target-word BKT evidence.
            contract['repeat_of'] = _public_repeat(repeat_of)
            response = contract
        else:
            # Guided self-repair (wiki/features/dt-guided-self-repair.tech.md 3.3): the
            # response to send. Never raises; not eligible / any failure -> `contract`
            # itself. The side effects below keep reading the unredacted `contract`.
            response = repair_hooks.after_grade(
                db, user_id=g.current_user_id, submission_row=submission_row, passage=passage,
                contract=contract, reproduction=reproduction,
            )

        # TASK-910: one production-evidence row per primed sense. Not part of
        # _persist_grade (whose ordering contract is about dt_grade caching);
        # best-effort, like the dictation BKT write.
        if contract.get('target_words'):
            # A repeat records no target-word BKT evidence (the learner has seen
            # this passage's gold before), but the prestudy bookkeeping below
            # still runs: prestudy Produce chooses its window by primed senses,
            # not by what the learner already translated, so a Produce on a
            # window first met through GET /next is a repeat, and its prime
            # session must still get its Produce result and follow-ups.
            if not repeat_of:
                _record_target_word_evidence(
                    db, g.current_user_id, passage['l2_language_id'], submission_id,
                    contract['target_words'],
                )
            # Test prestudy: store the Produce result on the prime session and
            # send omitted primed words to next-day review. Best-effort.
            if passage.get('source_ref_id'):
                from services import prestudy
                prestudy.record_produce(
                    db, g.current_user_id, str(passage['source_ref_id']),
                    passage['l2_language_id'], submission_id, contract['target_words'],
                )

        # Weekly minutes: credit once, on the first persisted grading only
        # (the cached path above returns early). Best-effort, clamped to 900 s.
        credit_study_time(
            db, g.current_user_id, passage['l2_language_id'], 'dual_translation',
            clamp_active_ms('dual_translation', data.get('active_ms')),
            'dt_submission', submission_id,
        )

        # TASK-610: systematic errors are synthesised OFF the hot path by the
        # nightly job (scripts/dt_nightly_synthesis.py), which reads these
        # dt_error_instance rows directly and clusters/promotes them into
        # dt_error_profile_entry — there is no submit-time enqueue step.

        return api_success(response)

    except Exception as e:
        logger.error("Error submitting dual-translation reproduction %s: %s", submission_id, e)
        return server_error("Failed to submit reproduction")
    finally:
        # Release before the lock: a same-process waiter then finds the
        # claim already clear (or the grade stored) instead of polling.
        # Every exit releases — graded, provisional, refused, or error —
        # so an immediate retry can claim and grade; only a dead worker
        # leaves a claim behind, and the lease expires it.
        if claim_token is not None:
            _release_claim(db, submission_id, claim_token)
        if lock is not None:
            lock.release()


def _cached_response(db, user_id: str, submission_id: int, cached: dict) -> ApiResponse:
    """The answer to a submit of an already graded submission."""
    if cached.get('repeat_of'):
        return api_success(cached)  # a repeat never has a repair session
    # Guided self-repair: the existing session (redacted while open), or
    # one created now if grading succeeded but the session was not.
    return api_success(repair_hooks.for_cached(db, user_id, submission_id, cached))


def _outcome(call):
    """Wrap a read for run_parallel: return (True, value) or (False, exception)
    instead of raising, so the caller can re-raise in the serial order."""
    def run():
        try:
            return True, call()
        except Exception as e:  # noqa: BLE001 - re-raised by _result
            return False, e
    return run


def _result(outcome):
    ok, value = outcome
    if not ok:
        raise value
    return value


class _SubmissionLock:
    """Per-submission in-process lock for submit (see _SUBMIT_LOCK_WAIT_S)."""

    def __init__(self, submission_id: int):
        self._id = submission_id
        self._acquired = False
        with _submit_locks_guard:
            self._entry = _submit_locks.setdefault(submission_id, [threading.Lock(), 0])
            self._entry[1] += 1

    def acquire(self) -> None:
        self._acquired = self._entry[0].acquire(timeout=_SUBMIT_LOCK_WAIT_S)
        if not self._acquired:
            logger.warning("DT submit %s: still being graded after %d s; grading anyway",
                           self._id, _SUBMIT_LOCK_WAIT_S)

    def release(self) -> None:
        if self._acquired:
            self._acquired = False
            self._entry[0].release()
        with _submit_locks_guard:
            self._entry[1] -= 1
            if self._entry[1] <= 0 and _submit_locks.get(self._id) is self._entry:
                del _submit_locks[self._id]


def _submit_lock_waiters(submission_id: int) -> int:
    """Requests holding or waiting for a submission's submit lock (tests)."""
    with _submit_locks_guard:
        entry = _submit_locks.get(submission_id)
        return entry[1] if entry else 0


def _claim_usable() -> bool:
    return (Config.DT_GRADING_CLAIM
            and time.monotonic() >= _claim_columns_state['unavailable_until'])


def _claim_columns_failed(error: Exception) -> None:
    """Record that a statement naming the claim columns failed because they
    do not exist yet (migration not applied): claim attempts pause for
    _CLAIM_COLUMN_RETRY_S and the problem is logged once per process,
    mirroring _asset_columns_failed. Submits meanwhile fall back to the
    in-process lock alone — the pre-claim behaviour."""
    _claim_columns_state['unavailable_until'] = time.monotonic() + _CLAIM_COLUMN_RETRY_S
    if not _claim_columns_state['logged']:
        _claim_columns_state['logged'] = True
        logger.error(
            "DT grading-claim columns unavailable (%s). Is "
            "migrations/dt_grading_claim.sql applied? Submits still grade, "
            "guarded by the in-process lock only; retrying every %d s. "
            "Logged once per process.", error, _CLAIM_COLUMN_RETRY_S,
        )


def _try_claim(db, submission_id: int, token: str) -> str:
    """One atomic claim attempt -> 'claimed' | 'held' | 'unavailable'.

    The claim is a conditional update on the submission row — set the
    claim only while it is empty, or while it is stale (older than the
    lease) — so exactly one worker wins however many race. 'held' means
    another worker's fresh claim is in place. 'unavailable' means the
    claim cannot be used right now (disabled, columns missing, or the
    update/read did not produce a usable answer): the caller grades
    without it, as submits did before the claim existed. A claim failure
    must never fail the submit itself — correctness never depended on it
    (dt_grade.submission_id is UNIQUE and the save is one transaction)."""
    if not _claim_usable():
        return 'unavailable'
    now = datetime.now(timezone.utc)
    values = {'grading_claimed_at': now.isoformat(), 'grading_claim_token': token}
    cutoff = (now - timedelta(seconds=_CLAIM_LEASE_S)).isoformat()
    for _attempt in range(2):  # second pass: the claim cleared under us
        try:
            claimed = (db.table('dt_submission').update(values)
                       .eq('id', submission_id)
                       .is_('grading_claimed_at', 'null')
                       .execute().data)
            if not claimed:
                claimed = (db.table('dt_submission').update(values)
                           .eq('id', submission_id)
                           .lt('grading_claimed_at', cutoff)
                           .execute().data)
        except Exception as e:
            if _looks_like_missing_relation(e):
                _claim_columns_failed(e)
            else:
                logger.warning("DT grading claim for submission %s failed, "
                               "grading without it: %s", submission_id, e)
            return 'unavailable'
        if claimed:
            return 'claimed' if isinstance(claimed, list) else 'unavailable'
        # Neither update landed: another claim is in place, or it cleared
        # between the two updates. Read it to tell held from retryable.
        try:
            rows = (db.table('dt_submission')
                    .select('grading_claimed_at, grading_claim_token')
                    .eq('id', submission_id).limit(1).execute().data)
        except Exception as e:
            if _looks_like_missing_relation(e):
                _claim_columns_failed(e)
            else:
                logger.warning("DT grading claim read for submission %s failed, "
                               "grading without it: %s", submission_id, e)
            return 'unavailable'
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            # The submission row was read moments ago; no usable row here
            # means the claim cannot be reasoned about — grade without it.
            return 'unavailable'
        row = rows[0]
        if row.get('grading_claim_token') == token:
            return 'claimed'
        claimed_at = _parse_iso(row.get('grading_claimed_at'))
        if claimed_at is not None and claimed_at > now - timedelta(seconds=_CLAIM_LEASE_S):
            return 'held'
        # Empty or stale after all: loop and claim it.
    return 'held'


def _claim_or_wait(db, submission_id: int):
    """Claim the submission for grading, waiting out another worker's claim.

    Returns (token, None) when this request holds the claim, (None, cached)
    when the holder's stored grade appeared while waiting (serve it like a
    cached re-submit), and (None, None) when grading should proceed
    without a claim: the claim is unavailable, or the wait ran out with
    the holder still grading (the in-process lock's past-the-wait
    behaviour — grade anyway; the save transaction keeps it correct)."""
    token = uuid.uuid4().hex
    deadline = time.monotonic() + _SUBMIT_LOCK_WAIT_S
    while True:
        outcome = _try_claim(db, submission_id, token)
        if outcome == 'claimed':
            return token, None
        if outcome == 'unavailable':
            return None, None
        cached = _cached_grade(db, submission_id)
        if cached is not None:
            return None, cached
        if time.monotonic() >= deadline:
            logger.warning("DT submit %s: another worker still holds the grading "
                           "claim after %d s; grading anyway",
                           submission_id, _SUBMIT_LOCK_WAIT_S)
            return None, None
        time.sleep(_CLAIM_POLL_S)


def _release_claim(db, submission_id: int, token: str) -> None:
    """Clear this request's claim. Matched on the token, so a grader whose
    lease was taken over cannot clear the new holder's claim. Best-effort:
    a failed release leaves a claim the lease expires."""
    try:
        (db.table('dt_submission')
         .update({'grading_claimed_at': None, 'grading_claim_token': None})
         .eq('id', submission_id).eq('grading_claim_token', token)
         .execute())
    except Exception as e:
        logger.warning("DT grading claim release for submission %s failed "
                       "(lease will expire it): %s", submission_id, e)


@dual_translation_bp.route('/<int:submission_id>/skip', methods=['POST'])
@supabase_jwt_required
def skip(submission_id: int) -> ApiResponse:
    """"Skip this passage": mark the learner's open submission as skipped so
    GET /next stops resuming it and moves on. The passage comes back later,
    after everything not yet seen (``_choose_next`` step 3).

    Only an open submission can be skipped: the learner's own, with no grade
    and nothing stored as its reproduction. Skipping twice is a no-op (200).
    """
    try:
        db = current_app.supabase_service
        if not db:
            return server_error("Database service not configured")
        user_id = g.current_user_id
        rows = (
            db.table('dt_submission').select('id, user_id, reproduction')
            .eq('id', submission_id).eq('user_id', user_id).limit(1).execute()
        ).data or []
        if not rows:
            return api_error("Submission not found", 404)
        graded = (
            db.table('dt_grade').select('submission_id').eq('submission_id', submission_id)
            .limit(1).execute()
        ).data
        if (rows[0].get('reproduction') or '') or graded:
            return api_error("This passage has already been translated", 409, error_code='ALREADY_SUBMITTED')
        db.table('dt_submission').update(
            {'skipped_at': datetime.now(timezone.utc).isoformat()}
        ).eq('id', submission_id).eq('user_id', user_id).execute()
        return api_success({'skipped': True, 'submission_id': submission_id})
    except Exception as e:
        logger.error("Error skipping dual-translation submission %s: %s", submission_id, e, exc_info=True)
        return server_error("Failed to skip passage")


# ============================================================================
# Range passage (TASK-909, ADR-037)
# ============================================================================

def open_range_passage(db, user_id: str, test_id: str, start: int, end: int, l1_language_id: int,
                       primed_ids: list, extra: Optional[dict] = None) -> ApiResponse:
    """Find or create the ``dt_passage`` for a sentence range of a test and open
    a submission on it. Called by the prestudy Produce route
    (POST /api/tests/<id>/prestudy/produce), which picks the window itself
    (indices inclusive, into ``test_sentences.idx``). ``extra`` keys are merged
    into the success payload.

    * 403 when the user has no attempt on the test (DT's existing rule:
      passages come only from attempted tests);
    * 422 when any sentence in the range lacks an active ``pass``/``rewritten``
      reference in that L1 (``missing_idx`` names them), or the range has no
      sentence rows;
    * 409 when the sentence rows are stale for the stored transcript, or the
      window's passage was retired.

    The passage is keyed by ``(source_ref_id, sentence_start, sentence_end)``
    (partial unique index) so the same range always yields the same
    ``passage_id``; ``l2_text`` is never returned. The primed senses are not
    stored: they come back signed as ``primed_token``, which the client echoes
    on ``POST /<submission_id>/submit`` (see services/dual_translation/primed_token.py).
    A ``dt_submission`` row is created too (as ``GET /next`` does), because the
    submit route grades a submission, not a passage.
    """
    n_sentences = end - start + 1
    if n_sentences > MAX_WINDOW:
        return api_error(
            f"A passage is at most {MAX_WINDOW} sentences", 422, error_code="WINDOW_TOO_LONG",
        )
    if not _user_has_attempted(db, user_id, test_id):
        return forbidden("Dual translation passages come only from tests you have attempted")

    test = _get_test_for_passage(db, test_id)
    if not test:
        return not_found("Test not found")
    if l1_language_id == int(test['language_id']):
        return bad_request("l1_language_id must differ from the test's language")

    sentences = _get_sentence_range(db, test_id, start, end)
    if len(sentences) != n_sentences:
        return api_error(
            "No sentence rows for this range", 422, error_code="SENTENCES_MISSING",
        )
    stored_hash = test.get('transcript_hash')
    if stored_hash and any(sr.get('transcript_hash') != stored_hash for sr in sentences):
        return api_error(
            "Sentence rows are stale for this transcript", 409, error_code="SENTENCES_STALE",
        )

    refs = _get_usable_references(db, [sr['id'] for sr in sentences], l1_language_id)
    missing = [sr['idx'] for sr in sentences if sr['id'] not in refs]
    if missing:
        return api_error(
            "A sentence in this range has no reference in that language", 422,
            error_code="REFERENCE_MISSING", details={'missing_idx': missing},
        )

    l2_code = _LANG_CODE.get(int(test['language_id']), 'en')
    l1_code = _LANG_CODE.get(l1_language_id, 'en')
    passage = _find_or_create_range_passage(
        db, test, start, end,
        l2_text=join_sentences([sr['l2_text'] for sr in sentences], l2_code),
    )
    if not passage:
        return server_error("Failed to create passage")
    if passage.get('status') not in (None, 'active'):
        # TASK-991: an existing window passage that was retired is never opened
        # (submit would answer PASSAGE_RETIRED after the learner wrote it).
        return api_error("This passage has been retired", 409, error_code="PASSAGE_RETIRED")
    l1_text = join_sentences([refs[sr['id']]['l1_text'] for sr in sentences], l1_code)

    correction_style = Config.resolve_correction_style(user_id)
    submission_resp = db.table('dt_submission').insert({
        'user_id': user_id,
        'passage_id': passage['id'],
        'l1_language_id': l1_language_id,
        'reproduction': '',
        'correction_style': correction_style,
    }).execute()
    if not submission_resp.data:
        return server_error("Failed to create submission")

    return api_success({
        **(extra or {}),
        'passage_id': passage['id'],
        'l1_text': l1_text,
        'n_sentences': n_sentences,
        'submission_id': submission_resp.data[0]['id'],
        'age_tier': passage['age_tier'],
        'rubric_descriptors': _rubric_descriptors_for(db, passage['age_tier'], l2_code),
        'correction_style': correction_style,
        'primed_token': primed_token.issue(user_id, passage['id'], primed_ids),
    })


def _user_has_attempted(db, user_id: str, test_id: str) -> bool:
    resp = (
        db.table('test_attempts').select('id')
        .eq('user_id', user_id).eq('test_id', test_id).limit(1).execute()
    )
    return bool(resp.data)


def _get_test_for_passage(db, test_id: str) -> Optional[dict]:
    resp = (
        db.table('tests').select('id, language_id, difficulty, transcript_hash')
        .eq('id', test_id).eq('is_active', True).limit(1).execute()
    )
    return resp.data[0] if resp.data else None


def _get_sentence_range(db, test_id: str, start: int, end: int) -> list:
    resp = (
        db.table('test_sentences')
        .select('id, idx, l2_text, token_start, token_end, transcript_hash')
        .eq('test_id', test_id).gte('idx', start).lte('idx', end).order('idx').execute()
    )
    return resp.data or []


_USABLE_VERDICTS = ('pass', 'rewritten')


def _get_usable_references(db, sentence_ids: list, l1_language_id: int) -> dict:
    """``{sentence_id: row}`` for active references with a usable review verdict."""
    if not sentence_ids:
        return {}
    resp = (
        db.table('test_sentence_references')
        .select('sentence_id, l1_text, tightness, review_verdict, faithful_reviews')
        .in_('sentence_id', sentence_ids)
        .eq('l1_language_id', l1_language_id)
        .eq('is_active', True)
        .in_('review_verdict', list(_USABLE_VERDICTS))
        .execute()
    )
    return {
        row['sentence_id']: row for row in (resp.data or [])
        if row.get('review_verdict') in _USABLE_VERDICTS
    }


def _find_or_create_range_passage(db, test: dict, start: int, end: int, *, l2_text: str,
                                  known_absent: bool = False) -> Optional[dict]:
    """The ``dt_passage`` for (test, start, end): existing row, else inserted.
    A lost race on the partial unique index re-reads the winner's row.
    ``known_absent``: the caller just read that no such row exists (GET /next's
    read bundle), so the select is skipped."""
    if not known_absent:
        existing = _select_range_passage(db, str(test['id']), start, end)
        if existing:
            return existing
    payload = {
        'l2_language_id': test['language_id'],
        'source_kind': SOURCE_KIND,
        'source_ref_id': str(test['id']),
        'l2_text': l2_text,
        'age_tier': difficulty_to_age_tier(test.get('difficulty')),
        'register': None,
        'status': DEFAULT_STATUS,
        'sentence_start': start,
        'sentence_end': end,
    }
    try:
        resp = db.table('dt_passage').insert(payload).execute()
        if resp.data:
            return resp.data[0]
    except Exception as e:
        logger.info("dt_passage range insert lost a race or failed (%s); re-reading", e)
    return _select_range_passage(db, str(test['id']), start, end)


def _select_range_passage(db, source_ref_id: str, start: int, end: int) -> Optional[dict]:
    resp = (
        db.table('dt_passage').select('id, age_tier, l2_language_id, status')
        .eq('source_ref_id', source_ref_id)
        .eq('sentence_start', start).eq('sentence_end', end)
        .limit(1).execute()
    )
    return resp.data[0] if resp.data else None


# ============================================================================
# TASK-910 — target words (per-word production evidence)
# ============================================================================

def _target_word_context(db, passage: dict, target_ids: list) -> dict:
    """The ``grade_submission`` kwargs for target-word classification: the
    token-map slice covering the passage's sentence range and the senses'
    lemmas. A passage without range columns (a pre-ADR-037 window) gets the
    whole test's token map — surfaces are then located in the gold by text."""
    token_map: list = []
    lemmas: dict = {}
    try:
        test_resp = (
            db.table('tests').select('vocab_token_map')
            .eq('id', passage.get('source_ref_id')).limit(1).execute()
        )
        full_map = (test_resp.data[0].get('vocab_token_map') if test_resp.data else None) or []
        start, end = passage.get('sentence_start'), passage.get('sentence_end')
        if full_map and start is not None and end is not None:
            rows = _get_sentence_range(db, passage['source_ref_id'], int(start), int(end))
            spans = [r for r in rows if r.get('token_start') is not None and r.get('token_end') is not None]
            if spans and len(spans) == len(rows):
                token_map = full_map[int(spans[0]['token_start']):int(spans[-1]['token_end'])]
            else:
                token_map = full_map
        else:
            token_map = full_map
        sense_resp = (
            db.table('dim_word_senses').select('id, dim_vocabulary(lemma)')
            .in_('id', [int(t) for t in target_ids]).execute()
        )
        for row in (sense_resp.data or []):
            lemma = (row.get('dim_vocabulary') or {}).get('lemma')
            if lemma:
                lemmas[int(row['id'])] = lemma
    except Exception as e:
        logger.warning("target-word context lookup failed (non-fatal): %s", e)
    return {
        'target_sense_ids': [int(t) for t in target_ids],
        'target_token_map': token_map,
        'target_lemmas': lemmas,
    }


def _record_target_word_evidence(db, user_id: str, language_id: int, submission_id: int, rows: list) -> None:
    """One ``user_vocabulary_knowledge`` evidence point per primed sense via
    the batch BKT RPC with ``side_effects=False`` (no flashcard creation, no
    ladder seeding, no frequency inference): Produce is evidence, never
    admission ([[features/test-prestudy]]). Never raises.

    TODO(TASK-910): no exercise_attempts row is written. exercise_attempts has
    no `source` column and `exercise_id` is the only link to an exercise
    (migrations/create_all_tables.sql); a write path for non-exercise sources
    (`source = 'prestudy_produce'`) does not exist yet. Add the column + a
    nullable-exercise insert path, then record one row per sense here.
    Omitted senses go to next-day review through ``prestudy.record_produce``
    (called by the submit route after this).
    """
    results = [
        {'sense_id': int(r['sense_id']), 'is_correct': bool(r.get('is_correct'))}
        for r in (rows or []) if r.get('sense_id')
    ]
    if not results:
        return
    try:
        updated = VocabularyKnowledgeService(db).update_from_word_tests_batch(
            user_id=user_id, language_id=language_id, results=results, side_effects=False,
        )
        logger.info(
            "DT target words: user=%s submission=%s %d senses -> %d BKT rows",
            user_id, submission_id, len(results), len(updated or []),
        )
    except Exception as e:
        logger.warning("DT target-word evidence write failed (non-fatal): %s", e)


# ============================================================================
# GET /profile
# ============================================================================

@dual_translation_bp.route('/profile', methods=['GET'])
@supabase_jwt_required
def get_profile() -> ApiResponse:
    """Error-profile dashboard (TASK-611).

    Returns this user's ``dt_error_profile_entry`` rows — one per subtype
    cluster the TASK-610 nightly synthesis has produced — ranked by
    ``severity_rank`` (frequency × severity) with each row's trend snapshot.
    Self-regulation surface: the UI is expected to gamify the *shrinking
    profile* (counts trending down, subtypes reaching ``resolved``), never
    the raw score.
    """
    try:
        db = current_app.supabase_service
        if not db:
            return server_error("Database service not configured")

        entries = _fetch_profile_entries(db, g.current_user_id)
        return api_success({'entries': entries})

    except Exception as e:
        logger.error("Error fetching error profile for %s: %s", g.current_user_id, e)
        return server_error("Failed to fetch error profile")


@dual_translation_bp.route('/profile/<l2>/<subtype>', methods=['GET'])
@supabase_jwt_required
def get_profile_detail(l2: str, subtype: str) -> ApiResponse:
    """One mistake type of the error profile, opened: its plain-language meaning,
    the learner's own recent mistakes of that type with corrections, the words to
    learn (word-level types), written correct examples, and sentences from tests
    the learner has taken that use the corrected words. Reads only."""
    if l2 not in profile_view.L2_CODES:
        return bad_request("Unknown study language")
    if subtype not in profile_view.explainers():
        return bad_request("Unknown mistake type")
    try:
        db = current_app.supabase_service
        if not db:
            return server_error("Database service not configured")
        l2_id = DimensionService.get_language_id(l2)
        if not l2_id:
            return bad_request("Unknown study language")
        l1_id = _resolve_l1_language_id(db, g.current_user_id)
        data = profile_view.detail(
            db, user_id=g.current_user_id, subtype=subtype, l2_code=l2, l2_language_id=l2_id,
            l1_code=DimensionService.get_language_code(l1_id), l1_language_id=l1_id)
        return api_success(data)
    except Exception as e:
        logger.error("Error fetching error-profile detail %s/%s for %s: %s", l2, subtype, g.current_user_id, e)
        return server_error("Failed to fetch this part of your error profile")


@dual_translation_bp.route('/word-known', methods=['POST'])
@supabase_jwt_required
def post_word_known() -> ApiResponse:
    """The learner's answer to "did you know this word?" for their wrong-word
    mistakes: body ``{error_ids: [int], answer: 'new' | 'mixed'}``. Saved on the
    mistakes and, when the word is in the dictionary, as vocabulary evidence
    (services/dual_translation/word_known.py). No flashcards are added."""
    body = request.get_json(silent=True) or {}
    try:
        db = current_app.supabase_service
        if not db:
            return server_error("Database service not configured")
        data = word_known.answer(db, user_id=g.current_user_id, error_ids=body.get('error_ids'),
                                 answer=body.get('answer'))
        return api_success(data)
    except word_known.WordKnownError as e:
        if e.status == 404:
            return not_found(e.message)
        return bad_request(e.message)
    except Exception as e:
        logger.error("Error saving word-known answer for %s: %s", g.current_user_id, e)
        return server_error("Couldn't save your answer")


# ============================================================================
# HELPERS — each is a boundary tests can monkeypatch independently
# ============================================================================

def _resolve_l1_language_id(db, user_id: str) -> int:
    """The learner's L1, from users.native_language_id. Falls back to
    English: no onboarding UI sets this column yet, so most rows are NULL.

    Reads through the shared cached resolver (per-process + request memo);
    ``raise_on_error`` keeps this route's old contract that a database
    error propagates instead of silently serving English passages."""
    from services.vocabulary.gloss_lookup import get_cached_native_language_id
    native = get_cached_native_language_id(db, user_id, raise_on_error=True)
    return native if native else DEFAULT_L1_LANGUAGE_ID


def _read_all_pages(make_query) -> list:
    """Every row of a select, read page by page. PostgREST caps one response
    at ``_POSTGREST_ROW_CAP`` rows, so an unpaged read of a table that grows
    per learner (dt_submission gains a row on every GET /next) silently
    truncates. ``make_query()`` must return a fresh, totally ordered select."""
    rows: list = []
    start = 0
    while True:
        page = make_query().range(start, start + _POSTGREST_ROW_CAP - 1).execute().data or []
        rows += page
        if len(page) < _POSTGREST_ROW_CAP:
            return rows
        start += _POSTGREST_ROW_CAP


def _attempted_tests(db, user_id: str) -> list:
    """This user's test attempts as ``[{test_id, language_id, created_at}]``,
    most recent first (one row per attempt; a test can repeat)."""
    return _read_all_pages(lambda: (
        db.table('test_attempts').select('id, test_id, language_id, created_at')
        .eq('user_id', user_id).order('created_at', desc=True).order('id', desc=True)
    ))


def _latest_attempt_language(attempts: list) -> Optional[int]:
    """GET /next with no ``language_id``: the study language of the learner's
    most recent test attempt, or None when they have none."""
    for row in attempts:
        if row.get('language_id'):
            return int(row['language_id'])
    return None


def _rotation_key(user_id: str, item, salt: int) -> str:
    """Deterministic-but-varied order: a stable hash of (user, item, salt). The
    salt is the number of passages this learner has been served, so the order
    is reproducible for a given state and changes after every serve."""
    return hashlib.sha256(f"{user_id}|{item}|{salt}".encode('utf-8')).hexdigest()


def _served_history(db, user_id: str, l1_language_id: Optional[int] = None) -> dict:
    """``{passage_id: {last_served, graded, last_graded_at, band, open_id}}``
    over all of this user's dt_submission rows (a passage served twice keeps its
    latest serve). ``open_id``: the newest submission on the passage with no
    grade and no reproduction yet (in ``l1_language_id`` when given) — GET /next
    reuses it instead of inserting another empty row (TASK-991).
    ``open_skipped``: the learner pressed "Skip this passage" on that open
    submission; an open submission that was not skipped is the passage GET /next
    resumes."""
    subs = _read_all_pages(lambda: (
        db.table('dt_submission').select('id, passage_id, created_at, reproduction, l1_language_id, skipped_at')
        .eq('user_id', user_id).order('id')
    ))
    grades: dict = {}
    sub_ids = [row['id'] for row in subs]
    for r in read_chunks(lambda part: (
        db.table('dt_grade').select('submission_id, created_at, overall_band')
        .in_('submission_id', part).execute()
    ).data, sub_ids):
        grades[r['submission_id']] = r
    history: dict = {}
    for row in subs:
        pid = row['passage_id']
        entry = history.setdefault(pid, {'last_served': '', 'graded': False, 'last_graded_at': None,
                                         'band': None, 'open_id': None, 'open_skipped': False})
        served = str(row.get('created_at') or '')
        if served > entry['last_served']:
            entry['last_served'] = served
        grade = grades.get(row['id'])
        if grade is not None:
            entry['graded'] = True
            at = str(grade.get('created_at') or '')
            if entry['last_graded_at'] is None or at >= entry['last_graded_at']:
                entry['last_graded_at'] = at
                entry['band'] = grade.get('overall_band')
        elif not (row.get('reproduction') or '') and (
                l1_language_id is None or row.get('l1_language_id') in (None, l1_language_id)):
            if entry['open_id'] is None or row['id'] > entry['open_id']:
                entry['open_id'] = row['id']
                entry['open_skipped'] = bool(row.get('skipped_at'))
    return history


def _choose_next(db, user_id: str, l1_language_id: int, l2_language_id: int,
                 attempts: Optional[list], *, reserve: bool = False,
                 test_id: Optional[str] = None, inputs: Optional['_NextInputs'] = None) -> dict:
    """Pick what GET /next serves. Returns one of

    * ``{'kind': 'range', 'test_id', 'start', 'end'}`` — a sentence window to
      open, new or served before (``_serve_choice``; ``open_range_passage``
      for other callers);
    * ``{'kind': 'none', 'all_done': bool}`` — nothing eligible; ``all_done``
      when the learner has had a passage of this language graded.

    A passage or window from a test the learner has not attempted also carries
    ``'untaken': True``; a re-served graded passage (``reserve``) carries
    ``'repeat_of': {'graded_at', 'band'}``. The order is in get_next's docstring.

    ``inputs`` is the read bundle (``_next_inputs``); without it the per-table
    reads are used, starting from ``attempts`` (test_attempts rows).
    """
    if inputs is None:
        inputs = _TableInputs(db, user_id, l1_language_id, l2_language_id, attempts)
    if l1_language_id == l2_language_id:
        return {'kind': 'none', 'all_done': False}
    l2 = int(l2_language_id)
    history = inputs.history
    only = str(test_id) if test_id else None

    def in_scope(test) -> bool:
        return only is None or str(test) == only

    # Served windows (graded or not) and retired range passages are never part
    # of a new window.
    blocked = _served_ranges(list(inputs.passages.values()))

    # 0. Resume: a passage the learner was shown and neither translated nor
    # skipped comes back until they do one or the other (newest first). An
    # explicit re-serve request is not a resume.
    if not reserve:
        pending = [pid for pid, h in history.items() if h.get('open_id') and not h.get('open_skipped')]
        pending.sort(key=lambda pid: history[pid]['open_id'], reverse=True)
        hit = _first_servable(inputs, pending, l2, in_scope)
        if hit:
            choice, pid = hit
            choice['resumed'] = True
            if history[pid]['graded']:
                choice['repeat_of'] = {'graded_at': history[pid].get('last_graded_at'),
                                       'band': history[pid].get('band')}
            return choice

    # 0b. Retry: a passage the learner translated and got wrong (latest band at
    # or below DT_RETRY_BAND_MAX) comes back once its wait is over, ahead of new
    # windows. A skipped passage is never part of this or of anything below.
    if not reserve:
        hit = _retry_hit(db, user_id, inputs, l2, in_scope)
        if hit:
            choice, pid = hit
            choice['retry'] = True
            choice['repeat_of'] = {'graded_at': history[pid].get('last_graded_at'),
                                   'band': history[pid].get('band')}
            return choice

    # 1. A new window of an attempted test (ADR-037 sentence references).
    taken_tests = inputs.taken_tests(only)
    window = _first_window(inputs, taken_tests, l2, blocked)
    if window:
        return {'kind': 'range', **window}

    # 2. A new window of a test not attempted yet, nearest the learner's level.
    untaken_tests = inputs.untaken_tests(only)
    window = _first_window(inputs, untaken_tests, l2, blocked)
    if window:
        return {'kind': 'range', **window, 'untaken': True}

    # A passage served and skipped is not served again (2026-11-30, owner
    # decision; it used to come back here, least recently served first). Its
    # window stays out of every new window through ``blocked`` above.

    graded = [pid for pid, h in history.items() if h['graded']
              and int((inputs.passages.get(pid) or {}).get('l2_language_id') or 0) == l2
              and in_scope((inputs.passages.get(pid) or {}).get('source_ref_id'))]

    # 4. TASK-989: re-serve on request, least recently graded first.
    if reserve and graded:
        graded.sort(key=lambda pid: (history[pid].get('last_graded_at') or '', pid))
        hit = _first_servable(inputs, graded, l2, in_scope)
        if hit:
            choice, pid = hit
            choice['repeat_of'] = {'graded_at': history[pid].get('last_graded_at'),
                                   'band': history[pid].get('band')}
            return choice

    # "All done" only when the learner has had a passage of THIS language
    # graded; graded work in another language says nothing about this one,
    # which then simply has nothing eligible (NO_PASSAGES).
    return {'kind': 'none', 'all_done': bool(graded)}


def _parse_iso(value) -> Optional[datetime]:
    """An ISO timestamp from PostgREST/the RPC as an aware datetime, or None."""
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _graded_try_counts(db, user_id: str, passage_ids: list) -> dict:
    """``{passage_id: number of this learner's graded submissions}``, read in
    chunks. Only called when a retry is due."""
    subs = read_chunks(lambda part: _read_all_pages(lambda: (
        db.table('dt_submission').select('id, passage_id')
        .eq('user_id', user_id).in_('passage_id', part).order('id')
    )), passage_ids)
    by_sub = {s['id']: s['passage_id'] for s in subs}
    counts: dict = {}
    for r in read_chunks(lambda part: (
        db.table('dt_grade').select('submission_id').in_('submission_id', part).execute()
    ).data, list(by_sub)):
        pid = by_sub.get(r['submission_id'])
        if pid is not None:
            counts[pid] = counts.get(pid, 0) + 1
    return counts


def _retry_hit(db, user_id: str, inputs: '_NextInputs', l2: int, in_scope,
               now: Optional[datetime] = None) -> Optional[tuple]:
    """The passage to retry, as ``(choice, passage_id)``, or None.

    Due: graded, latest band at or below ``DT_RETRY_BAND_MAX``, graded at least
    ``DT_RETRY_AFTER_HOURS`` ago (a grade without a usable timestamp is not
    due), no skipped open submission (the learner skipped the retry), and fewer
    than ``DT_RETRY_MAX_GRADES`` graded tries. Oldest grade first. Any failure
    reading the try counts means no retry this call, never a failed /next."""
    if not DT_RETRY_WRONG:
        return None
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(hours=DT_RETRY_AFTER_HOURS)
    due = []
    for pid, h in inputs.history.items():
        if not h.get('graded') or h.get('open_skipped'):
            continue
        try:
            band = int(h.get('band'))
        except (TypeError, ValueError):
            continue
        when = _parse_iso(h.get('last_graded_at'))
        if band > DT_RETRY_BAND_MAX or when is None or when > cutoff:
            continue
        due.append((when, pid))
    if not due:
        return None
    due.sort(key=lambda x: (x[0], x[1]))
    ordered = [pid for _, pid in due]
    try:
        counts = _graded_try_counts(db, user_id, ordered)
    except Exception as e:  # noqa: BLE001 - serve something new instead
        logger.warning("DT /next could not count graded tries for retries: %s", e)
        return None
    ordered = [pid for pid in ordered if counts.get(pid, 0) < DT_RETRY_MAX_GRADES]
    return _first_servable(inputs, ordered, l2, in_scope)


def _first_window(inputs: '_NextInputs', tests: list, l2: int, blocked: dict) -> Optional[dict]:
    """The first fresh window over ``tests`` (in order), reading their
    materials a batch at a time and stopping at the first batch with one."""
    for i in range(0, len(tests), _WINDOW_TEST_BATCH):
        batch = tests[i:i + _WINDOW_TEST_BATCH]
        materials = inputs.materials(batch)
        window = _next_sentence_window(batch, materials, l2, _merge_ranges(blocked, inputs.retired_ranges()))
        if window:
            return window
    return None


def _merge_ranges(a: dict, b: dict) -> dict:
    out = {k: set(v) for k, v in a.items()}
    for k, v in b.items():
        out.setdefault(k, set()).update(v)
    return out


def _first_servable(inputs: '_NextInputs', passage_ids: list, l2: int, in_scope) -> Optional[tuple]:
    """The first of ``passage_ids`` (already ordered) that can be served again:
    active, in this language and scope, and a window whose sentences all still
    have usable references. Returns ``(choice, passage_id)``.

    A dt_passage row with no sentence range (the old whole-passage pool, deleted
    2026-11-17) is never chosen: this is the only place a served passage id
    becomes a choice (resume, skipped, reserve), it skips any row without
    sentence_start/sentence_end, and new choices are always sentence windows."""
    for pid in passage_ids:
        passage = inputs.passages.get(pid)
        if not passage or passage.get('status') != 'active':
            continue
        if int(passage.get('l2_language_id') or 0) != l2 or not in_scope(passage.get('source_ref_id')):
            continue
        if passage.get('sentence_start') is None or passage.get('sentence_end') is None:
            continue
        if int(passage['sentence_end']) - int(passage['sentence_start']) + 1 > MAX_WINDOW:
            continue  # an older, longer window is never served again
        test = inputs.test_meta(passage.get('source_ref_id'))
        if not test:
            continue
        if _range_still_servable(passage, inputs.materials([test])):
            out = {'kind': 'range', 'test_id': str(passage['source_ref_id']),
                   'start': int(passage['sentence_start']), 'end': int(passage['sentence_end'])}
            if str(passage.get('source_ref_id')) not in inputs.attempted:
                out['untaken'] = True
            return out, pid
    return None


# ----------------------------------------------------------------------------
# GET /next read bundle (TASK-990)
# ----------------------------------------------------------------------------

# How long the per-table reads are used without retrying the bundle after it
# was found missing (migrations/dt_next_inputs.sql not applied) or failing.
_NEXT_INPUTS_RETRY_S = 600
_next_inputs_state = {'unavailable_until': 0.0, 'logged': False}


class _NextInputs:
    """Everything ``_choose_next`` reads, behind one interface. Two sources:
    ``_RpcInputs`` (one call to ``dt_next_inputs``) and ``_TableInputs`` (the
    per-table reads, used before that migration is applied, when it fails, and
    by the unit tests' filtering fake DB).

    Attributes: ``l1``, ``l2`` (resolved), ``salt`` (passages ever served),
    ``attempted`` (set of attempted test ids, as str), ``history``
    (``{passage_id: {last_served, graded, last_graded_at, band, open_id}}``)
    and ``passages`` (``{passage_id: dt_passage row without text}`` for every
    served passage)."""

    source = 'none'
    # Tests examined per call (None: all). The per-table path caps it to bound
    # its reads; the bundle has every candidate's materials already.
    max_tests: Optional[int] = None
    l1: int
    l2: Optional[int]
    salt: int
    attempted: set
    history: dict
    passages: dict

    # -- overridden ---------------------------------------------------------
    def candidate_tests(self, attempted: bool) -> list:
        """Active tests in l2 (``{id, language_id, transcript_hash, difficulty,
        elo}``) that were (not) attempted, unordered."""
        raise NotImplementedError

    def materials(self, tests: list) -> dict:
        raise NotImplementedError

    def range_passage(self, test_id: str, start: int, end: int) -> Optional[dict]:
        raise NotImplementedError

    def window_texts(self, db, sentence_ids: list) -> dict:
        """``{sentence_id: (l2_text, l1_text)}``."""
        return _read_window_texts(db, sentence_ids, self.l1)

    # -- shared -------------------------------------------------------------
    def taken_tests(self, only: Optional[str] = None) -> list:
        """Attempted candidate tests (only ``only`` when given), in rotation
        order, capped at ``max_tests``."""
        tests = sorted((t for t in self.candidate_tests(True) if only is None or str(t['id']) == only),
                       key=lambda t: _rotation_key(self.user_id, t['id'], self.salt))
        return tests[:self.max_tests] if self.max_tests else tests

    def untaken_tests(self, only: Optional[str] = None) -> list:
        """Not-attempted candidate tests (only ``only`` when given), nearest the
        learner's level first (ELO distance; unrated last), then rotation
        order; capped at ``max_tests``."""
        level = self.level_order()
        tests = sorted((t for t in self.candidate_tests(False) if only is None or str(t['id']) == only),
                       key=lambda t: (*level(t['id']), _rotation_key(self.user_id, t['id'], self.salt)))
        return tests[:self.max_tests] if self.max_tests else tests

    def level_order(self):
        """``test_id -> (unrated, elo distance)``: a sort key, nearest first."""
        elo = {str(t['id']): t.get('elo') for t in self.candidate_tests(False)}

        def key(test_id):
            d = elo.get(str(test_id))
            return (d is None, float(d) if d is not None else 0.0)
        return key

    def test_meta(self, test_id) -> Optional[dict]:
        for t in self.candidate_tests(True) + self.candidate_tests(False):
            if str(t['id']) == str(test_id):
                return t
        return None

    def retired_ranges(self) -> dict:
        """``{test_id: set(idx)}`` of known range passages that are not active."""
        return _served_ranges([p for p in self._known_ranges().values() if p.get('status') != 'active'])

    def _known_ranges(self) -> dict:
        return {}


class _RpcInputs(_NextInputs):
    source = 'rpc'

    def __init__(self, user_id: str, data: dict):
        self.user_id = user_id
        self.l1 = int(data.get('l1') or DEFAULT_L1_LANGUAGE_ID)
        self.l2 = int(data['l2']) if data.get('l2') is not None else None
        self.salt = int(data.get('salt') or 0)
        self.attempted = {str(t) for t in (data.get('attempted') or [])}
        self.history, self.passages = {}, {}
        for h in data.get('history') or []:
            pid = h['p']
            self.history[pid] = {
                'last_served': str(h.get('ls') or ''), 'graded': bool(h.get('g')),
                'last_graded_at': h.get('lg'), 'band': h.get('b'), 'open_id': h.get('o'),
                'open_skipped': bool(h.get('sk')),
            }
            self.passages[pid] = {
                'id': pid, 'age_tier': h.get('a'), 'l2_language_id': h.get('l2'),
                'status': h.get('st'), 'source_ref_id': h.get('t'),
                'sentence_start': h.get('s'), 'sentence_end': h.get('e'),
            }
        self._tests = {True: [], False: []}
        # Materials are built when a test is asked for, not up front: /next
        # serves the first window that fits, usually from the first test or
        # two of many (efficiency review 2026-12-19).
        self._materials: dict = {}
        self._raw_materials: dict = {}
        self._meta_by_id: dict = {}
        for t in data.get('tests') or []:
            meta = {'id': str(t['id']), 'language_id': self.l2, 'transcript_hash': t.get('h'),
                    'difficulty': t.get('d'), 'elo': t.get('elo')}
            attempted = bool(t.get('at'))
            self._tests[attempted].append(meta)
            self._raw_materials[meta['id']] = (t.get('rows') or [], t.get('ag') or [])
            if attempted or meta['id'] not in self._meta_by_id:
                self._meta_by_id[meta['id']] = meta
        self._ranges = {
            (str(r['t']), int(r['s']), int(r['e'])): {
                'id': r['id'], 'age_tier': r.get('a'), 'l2_language_id': self.l2,
                'status': r.get('st'), 'source_ref_id': str(r['t']),
                'sentence_start': r['s'], 'sentence_end': r['e'],
            }
            for r in (data.get('ranges') or [])
        }
        self._texts = {int(x[0]): (x[1], x[2]) for x in (data.get('texts') or [])}

    def candidate_tests(self, attempted: bool) -> list:
        return self._tests[bool(attempted)]

    def materials(self, tests: list) -> dict:
        out = {}
        for t in tests:
            tid = str(t['id'])
            if tid not in self._materials:
                raw = self._raw_materials.get(tid)
                if raw is None:
                    continue
                self._materials[tid] = _materials_from_rows(tid, *raw)
            out[tid] = self._materials[tid]
        return out

    def test_meta(self, test_id) -> Optional[dict]:
        return self._meta_by_id.get(str(test_id))

    def range_passage(self, test_id: str, start: int, end: int) -> Optional[dict]:
        return self._ranges.get((str(test_id), int(start), int(end)))

    def window_texts(self, db, sentence_ids: list) -> dict:
        if all(int(i) in self._texts for i in sentence_ids):
            return {int(i): self._texts[int(i)] for i in sentence_ids}
        return super().window_texts(db, sentence_ids)

    def _known_ranges(self) -> dict:
        return self._ranges


def _materials_from_rows(test_id: str, rows: list, agreed=()) -> tuple:
    """``dt_next_inputs`` sentence rows -> the ``_window_materials`` tuple
    ``(rows, refs_ok, tightness)``. A stale row (``fresh`` false) and a gap
    in idx stay in the list as window breakers, exactly as there.
    ``agreed`` (the function's ``ag`` list, ADR-050) are the indices whose
    reference two independent reviews passed; their rows carry ``agreed``."""
    out_rows, refs_ok, tightness = [], set(), {}
    agreed = {int(i) for i in (agreed or [])}
    for sid, idx, fresh, ref_ok, tight, chars in rows:
        idx = int(idx)
        out_rows.append({'id': sid, 'test_id': test_id, 'idx': idx,
                         'char_start': 0, 'char_end': int(chars or 0)})
        if fresh and ref_ok:
            refs_ok.add(idx)
            if tight is not None:
                tightness[idx] = float(tight)
            if idx in agreed:
                out_rows[-1]['agreed'] = True
    present = {r['idx'] for r in out_rows}
    if present:
        out_rows += [{'id': None, 'test_id': test_id, 'idx': i, 'l2_text': ''}
                     for i in range(min(present), max(present) + 1) if i not in present]
    out_rows.sort(key=lambda r: r['idx'])
    return out_rows, refs_ok, tightness


class _TableInputs(_NextInputs):
    """The per-table reads (the pre-TASK-990 path), lazily: tests not
    attempted, their ratings and materials are only read when the attempted
    tests have nothing left."""
    source = 'tables'
    max_tests = MAX_WINDOW_TESTS_PER_CALL

    def __init__(self, db, user_id: str, l1: Optional[int], l2: Optional[int],
                 attempts: Optional[list] = None):
        self.db, self.user_id = db, user_id
        attempts = _attempted_tests(db, user_id) if attempts is None else attempts
        self.l2 = int(l2) if l2 is not None else _latest_attempt_language(attempts)
        self.l1 = int(l1) if l1 is not None else _resolve_l1_language_id(db, user_id)
        self.attempted = {str(r['test_id']) for r in attempts if r.get('test_id')}
        self.history = _served_history(db, user_id, self.l1)
        self.salt = len(self.history)
        self.passages = {p['id']: p for p in _passages_by_id(db, list(self.history))}
        self._tests: dict = {}
        self._materials: dict = {}
        self._ranges: dict = {}
        self._ranges_read: set = set()

    def candidate_tests(self, attempted: bool) -> list:
        key = bool(attempted)
        if key not in self._tests:
            if key:
                tests = read_chunks(lambda part: (
                    self.db.table('tests').select('id, language_id, difficulty, transcript_hash')
                    .in_('id', part).eq('is_active', True).execute()
                ).data, sorted(self.attempted), size=100)
            else:
                tests = _read_all_pages(lambda: (
                    self.db.table('tests').select('id, language_id, difficulty, transcript_hash')
                    .eq('language_id', self.l2).eq('is_active', True).order('id')
                ))
                tests = [t for t in tests if str(t['id']) not in self.attempted]
                with_refs = _tests_with_references(self.db, self.l1)
                if with_refs is not None:
                    tests = [t for t in tests if str(t['id']) in with_refs]
                _attach_elo(self.db, self.user_id, self.l2, tests)
            self._tests[key] = [
                {**t, 'id': str(t['id'])} for t in tests
                if int(t.get('language_id') or 0) == int(self.l2)
            ]
        return self._tests[key]

    def materials(self, tests: list) -> dict:
        missing = [t for t in tests if str(t['id']) not in self._materials]
        if missing:
            self._materials.update(_window_materials(self.db, missing, self.l1))
            for t in missing:
                self._materials.setdefault(str(t['id']), ([], set(), {}))
            self._read_ranges([str(t['id']) for t in missing])
        return {str(t['id']): self._materials[str(t['id'])] for t in tests}

    def _read_ranges(self, test_ids: list) -> None:
        rows = (
            self.db.table('dt_passage')
            .select('id, age_tier, l2_language_id, status, source_ref_id, sentence_start, sentence_end')
            .in_('source_ref_id', test_ids).execute()
        ).data or []
        self._ranges_read.update(test_ids)
        for p in rows:
            if p.get('sentence_start') is not None and p.get('sentence_end') is not None:
                self._ranges[(str(p['source_ref_id']), int(p['sentence_start']), int(p['sentence_end']))] = p

    def range_passage(self, test_id: str, start: int, end: int) -> Optional[dict]:
        key = (str(test_id), int(start), int(end))
        if key not in self._ranges and str(test_id) not in self._ranges_read:
            hit = _select_range_passage(self.db, str(test_id), int(start), int(end))
            if hit:
                self._ranges[key] = hit
        return self._ranges.get(key)

    def _known_ranges(self) -> dict:
        return self._ranges


def _tests_with_references(db, l1: int) -> Optional[set]:
    """Ids of tests with at least one usable sentence reference in ``l1`` (the
    per-table path's filter for tests not attempted, which are otherwise every
    active test of the language). None when the embedded read is unavailable
    (no filter then)."""
    try:
        rows = _read_all_pages(lambda: (
            db.table('test_sentence_references').select('id, test_sentences(test_id)')
            .eq('l1_language_id', l1).eq('is_active', True)
            .in_('review_verdict', list(_USABLE_VERDICTS)).order('id')
        ))
    except Exception as e:
        logger.info("DT reference test lookup unavailable (%s); not filtering", e)
        return None
    out = set()
    for r in rows:
        emb = r.get('test_sentences')
        if isinstance(emb, list):
            emb = emb[0] if emb else None
        if not isinstance(emb, dict) or not emb.get('test_id'):
            return None
        out.add(str(emb['test_id']))
    return out


def _attach_elo(db, user_id: str, l2: int, tests: list) -> None:
    """``t['elo']`` = the get_recommended_tests distance: min over test types of
    |test ELO - learner ELO (1200 when unrated)|; None when the test is unrated."""
    try:
        ids = [str(t['id']) for t in tests]
        # The learner's ratings and the tests' ratings are independent reads.
        mine_rows, test_rows = run_parallel(
            lambda: (db.table('user_skill_ratings').select('test_type_id, elo_rating')
                     .eq('user_id', user_id).eq('language_id', l2).execute()).data or [],
            lambda: read_chunks(lambda part: (
                db.table('test_skill_ratings').select('test_id, test_type_id, elo_rating')
                .in_('test_id', part).execute()).data, ids),
        )
        mine = {int(r['test_type_id']): r.get('elo_rating') for r in mine_rows}
        best: dict = {}
        for r in test_rows:
            if r.get('elo_rating') is None:
                continue
            d = abs(int(r['elo_rating']) - int(mine.get(int(r['test_type_id'])) or 1200))
            tid = str(r['test_id'])
            best[tid] = min(best.get(tid, d), d)
        for t in tests:
            t['elo'] = best.get(str(t['id']))
    except Exception as e:  # ordering only: never block serving
        logger.info("DT level ordering unavailable (%s); rotation order only", e)
        for t in tests:
            t.setdefault('elo', None)


def _next_inputs(db, user_id: str, l2_language_id: Optional[int]) -> _NextInputs:
    """The read bundle for GET /next: one ``dt_next_inputs`` call, or the
    per-table reads while that function is missing or failing (logged once per
    process, retried after ``_NEXT_INPUTS_RETRY_S``)."""
    if time.monotonic() >= _next_inputs_state['unavailable_until'] and hasattr(db, 'rpc'):
        try:
            data = db.rpc('dt_next_inputs', {
                'p_user_id': user_id, 'p_l2': l2_language_id, 'p_l1': None,
            }).execute().data
            if isinstance(data, list):  # some client versions wrap a scalar
                data = data[0] if data else None
            if isinstance(data, dict) and 'history' in data:
                return _RpcInputs(user_id, data)
            raise ValueError(f"unexpected dt_next_inputs answer: {type(data).__name__}")
        except Exception as e:
            _next_inputs_state['unavailable_until'] = time.monotonic() + _NEXT_INPUTS_RETRY_S
            if not _next_inputs_state['logged']:
                _next_inputs_state['logged'] = True
                logger.warning(
                    "dt_next_inputs unavailable (%s); GET /next uses the per-table reads. "
                    "Is migrations/dt_next_inputs.sql applied? Logged once per process.", e)
    return _TableInputs(db, user_id, None, l2_language_id)


def _read_window_texts(db, sentence_ids: list, l1_language_id: int) -> dict:
    """``{sentence_id: (l2_text, l1_text)}`` for a window's sentences: one read
    (the reference with its sentence embedded); a second read only when the
    embedding is unavailable."""
    ids = [int(i) for i in sentence_ids]
    rows = (
        db.table('test_sentence_references')
        .select('sentence_id, l1_text, test_sentences(l2_text)')
        .in_('sentence_id', ids)
        .eq('l1_language_id', l1_language_id)
        .eq('is_active', True)
        .in_('review_verdict', list(_USABLE_VERDICTS))
        .execute()
    ).data or []
    out = {}
    for r in rows:
        embedded = r.get('test_sentences')
        if isinstance(embedded, list):
            embedded = embedded[0] if embedded else None
        out[int(r['sentence_id'])] = ((embedded or {}).get('l2_text'), r.get('l1_text'))
    if any(v[0] is None for v in out.values()):
        l2 = {
            int(r['id']): r.get('l2_text') for r in (
                db.table('test_sentences').select('id, l2_text').in_('id', ids).execute()
            ).data or []
        }
        out = {k: (l2.get(k), v[1]) for k, v in out.items()}
    return out


def _serve_choice(db, user_id: str, inputs: _NextInputs, choice: dict) -> ApiResponse:
    """Open the chosen passage: find or create its dt_passage (a window), then
    reuse the learner's open submission on it (served, never started, same L1)
    or create one (TASK-991: skipping a passage no longer leaves one empty
    dt_submission row per GET /next). Common path: 1-2 writes."""
    l1 = inputs.l1
    extra = {'type': 'passage'}
    if choice.get('resumed'):
        extra['resumed'] = True
    if choice.get('untaken'):
        extra['from_untaken_test'] = True
    if choice.get('repeat_of'):
        extra['repeat_of'] = choice['repeat_of']
    if choice.get('retry'):
        extra['retry'] = True

    test = inputs.test_meta(choice['test_id'])
    start, end = int(choice['start']), int(choice['end'])
    rows = {int(r['idx']): r for r in inputs.materials([test])[str(test['id'])][0]} if test else {}
    ids = [rows[i]['id'] for i in range(start, end + 1) if i in rows and rows[i].get('id')]
    if not test or len(ids) != end - start + 1:
        logger.warning("DT /next window %s %s-%s lost its sentence rows; nothing served", choice['test_id'], start, end)
        return api_error("No dual-translation passage available yet", 404, error_code=NO_PASSAGES)

    texts = inputs.window_texts(db, ids)
    if any(int(i) not in texts or not texts[int(i)][1] for i in ids):
        return api_error("No dual-translation passage available yet", 404, error_code=NO_PASSAGES)
    l2_code = _LANG_CODE.get(int(inputs.l2), 'en')
    l1_code = _LANG_CODE.get(int(l1), 'en')

    passage = inputs.range_passage(test['id'], start, end)
    if passage is None:
        passage = _find_or_create_range_passage(
            db, {**test, 'language_id': inputs.l2}, start, end,
            l2_text=join_sentences([texts[int(i)][0] or '' for i in ids], l2_code),
            known_absent=True,  # range_passage() just looked it up
        )
    if not passage:
        return server_error("Failed to create passage")
    if passage.get('status') not in (None, 'active'):
        # TASK-991: never open a retired window (submit would refuse it).
        return api_error("No dual-translation passage available yet", 404, error_code=NO_PASSAGES)

    submission_id = _open_or_create_submission(db, user_id, inputs, passage['id'], l1)
    if submission_id is None:
        return server_error("Failed to create submission")
    age_tier = passage.get('age_tier') or difficulty_to_age_tier(test.get('difficulty'))
    return api_success({
        **extra,
        'source': 'sentence_refs',
        'passage_id': passage['id'],
        'l1_text': join_sentences([texts[int(i)][1] for i in ids], l1_code),
        'n_sentences': end - start + 1,
        'submission_id': submission_id,
        'age_tier': age_tier,
        'rubric_descriptors': _rubric_descriptors_for(db, age_tier, l2_code),
        'correction_style': Config.resolve_correction_style(user_id),
        'primed_token': primed_token.issue(user_id, passage['id'], []),
    })


def _open_or_create_submission(db, user_id: str, inputs: _NextInputs, passage_id: int,
                               l1_language_id: int) -> Optional[int]:
    entry = inputs.history.get(passage_id) or {}
    open_id = entry.get('open_id')
    if open_id:
        if entry.get('open_skipped'):
            # A skipped passage that comes round again is the current passage
            # once more: GET /next resumes it until it is translated or skipped.
            try:
                db.table('dt_submission').update({'skipped_at': None}).eq('id', int(open_id)).eq(
                    'user_id', user_id).execute()
            except Exception as e:  # never block serving on the marker
                logger.warning("DT /next could not clear skipped_at on %s: %s", open_id, e)
        return int(open_id)
    resp = db.table('dt_submission').insert({
        'user_id': user_id,
        'passage_id': passage_id,
        'l1_language_id': l1_language_id,
        'reproduction': '',
        'correction_style': Config.resolve_correction_style(user_id),
    }).execute()
    return resp.data[0]['id'] if resp.data else None


def _passages_by_id(db, passage_ids: list) -> list:
    """dt_passage rows (no text) for these ids, read in chunks."""
    return read_chunks(lambda part: (
        db.table('dt_passage')
        .select('id, age_tier, l2_language_id, status, source_ref_id, sentence_start, sentence_end')
        .in_('id', part).execute()
    ).data, passage_ids)


def _served_ranges(served_passages: list) -> dict:
    """``{test_id: set(sentence idx)}`` covered by sentence-window passages this
    learner has been served (graded or not): new windows avoid them."""
    out: dict = {}
    for p in served_passages:
        start, end = p.get('sentence_start'), p.get('sentence_end')
        if start is None or end is None or not p.get('source_ref_id'):
            continue
        out.setdefault(str(p['source_ref_id']), set()).update(range(int(start), int(end) + 1))
    return out


# Tests per test_sentences read in the sentence-window search. Transcripts are
# a few dozen sentences, so a batch stays well under PostgREST's 1000-row cap;
# a batch that comes back with exactly the cap is re-read test by test.
_WINDOW_TEST_BATCH = 10
_POSTGREST_ROW_CAP = 1000


def _window_materials(db, tests: list, l1_language_id: int) -> dict:
    """``{test_id: (rows, refs_ok, tightness)}`` for the sentence-window
    selector, read in batches (a few queries for any number of tests): each
    test's sentence rows in index order (rows stale for the stored transcript,
    and placeholders for missing indices, are kept as window breakers but never
    count as referenced, as open_range_passage would refuse them), the indices
    with an active ``pass``/``rewritten`` reference in ``l1_language_id`` and
    their tightness."""
    batches = [tests[i:i + _WINDOW_TEST_BATCH] for i in range(0, len(tests), _WINDOW_TEST_BATCH)]
    batch_rows = run_parallel(*[(lambda b=b: _window_sentence_rows(db, b)) for b in batches])
    out: dict = {}
    by_id: dict = {}
    for batch, rows in zip(batches, batch_rows):
        by_test: dict = {}
        for r in rows:
            by_test.setdefault(str(r['test_id']), []).append(r)
        for t in batch:
            test_rows = by_test.get(str(t['id']), [])
            stored_hash = t.get('transcript_hash')
            # Stale rows (and placeholders for missing indices) stay in the
            # list but never get a usable reference: select_window_for_primed
            # walks list positions, so dropping a row would let a window
            # straddle it and name a range open_range_passage then refuses
            # (409 SENTENCES_STALE / 422 SENTENCES_MISSING). Same rule as
            # services.prestudy.choose_produce_window.
            for r in test_rows:
                if not stored_hash or r.get('transcript_hash') == stored_hash:
                    by_id[r['id']] = r
            present = {int(r['idx']) for r in test_rows}
            if present:
                test_rows = test_rows + [
                    {'id': None, 'test_id': str(t['id']), 'idx': i, 'l2_text': ''}
                    for i in range(min(present), max(present) + 1) if i not in present
                ]
            test_rows.sort(key=lambda r: int(r['idx']))
            out[str(t['id'])] = (test_rows, set(), {})
    ids = list(by_id)
    ref_maps = run_parallel(*[
        (lambda part=ids[j:j + 200]: _get_usable_references(db, part, l1_language_id))
        for j in range(0, len(ids), 200)
    ])
    for refs in ref_maps:
        for sentence_id, ref in refs.items():
            row = by_id.get(sentence_id)
            if not row:
                continue
            _, refs_ok, tightness = out[str(row['test_id'])]
            refs_ok.add(int(row['idx']))
            if ref.get('tightness') is not None:
                tightness[int(row['idx'])] = float(ref['tightness'])
            if (ref.get('faithful_reviews') or 0) >= FLOOR_OVERRIDE_REVIEWS:
                row['agreed'] = True
    return out


def _window_sentence_rows(db, batch: list) -> list:
    """test_sentences rows for a batch of tests, in idx order. A batch whose
    one read hits PostgREST's row cap is read again test by test."""
    rows = (
        db.table('test_sentences')
        .select('id, test_id, idx, l2_text, token_start, token_end, transcript_hash')
        .in_('test_id', [str(t['id']) for t in batch]).order('idx').execute()
    ).data or []
    if len(rows) >= _POSTGREST_ROW_CAP:
        rows = []
        for t in batch:
            rows += (
                db.table('test_sentences')
                .select('id, test_id, idx, l2_text, token_start, token_end, transcript_hash')
                .eq('test_id', str(t['id'])).order('idx').execute()
            ).data or []
    return rows


def _tightness_floor(l2_language_id: int) -> float:
    """The Produce stage's per-language reference-tightness floor (the same
    quality bar for every sentence-window passage)."""
    from services.prestudy import PRODUCE_TIGHTNESS_FLOOR
    return PRODUCE_TIGHTNESS_FLOOR.get(int(l2_language_id), 0.6)


def _next_sentence_window(tests: list, materials: dict, l2_language_id: int,
                          served_ranges: dict) -> Optional[dict]:
    """The first fresh two-sentence window over ``tests`` (already in rotation
    order): every sentence has a usable L1 reference, the mean tightness clears
    the language floor (sentences two independent reviews agreed on are left
    out of the mean, ADR-050), the window's text is within the language's
    character cap, and no sentence belongs to a window this learner was already
    served. Window choice is ``select_window_for_primed`` with no primed words
    (the shortest eligible window, then the earliest)."""
    from services.dual_translation.passage_builder import max_window_chars, select_window_for_primed

    floor = _tightness_floor(l2_language_id)
    max_chars = max_window_chars(_LANG_CODE.get(int(l2_language_id)))
    for test in tests:
        rows, refs_ok, tightness = materials.get(str(test['id']), ([], set(), {}))
        if not rows:
            continue
        free = refs_ok - served_ranges.get(str(test['id']), set())
        agreed = frozenset(int(r['idx']) for r in rows if r.get('agreed'))
        window = select_window_for_primed(rows, [], [], free, tightness, floor, agreed=agreed,
                                          max_chars=max_chars)
        if window:
            return {'test_id': str(test['id']), 'start': int(window[0]), 'end': int(window[1])}
    return None


def _range_still_servable(passage: dict, materials: dict) -> bool:
    """A served-but-ungraded window passage can be re-opened only while its
    test is an eligible active test (present in ``materials``) and every
    sentence still has a usable reference."""
    material = materials.get(str(passage['source_ref_id']))
    if not material:
        return False
    rows, refs_ok, _ = material
    want = set(range(int(passage['sentence_start']), int(passage['sentence_end']) + 1))
    have = {int(r['idx']) for r in rows}
    return want <= have and want <= refs_ok


def _rubric_descriptors_for(db, age_tier: int, l2_code: Optional[str]) -> dict:
    """Band descriptors for the active rubric at this age tier, in this L2 —
    the "feed-up" shown before reveal. Never blocks /next: a missing active
    rubric (TASK-604 not seeded) degrades to an empty dict, not an error."""
    try:
        rubric_cfg = get_active_rubric(db)
    except RuntimeError:
        return {}

    tier_cfg = (rubric_cfg.get('band_descriptors') or {}).get(str(age_tier), {})
    descriptors = {
        dim: bands[l2_code]
        for dim, bands in tier_cfg.items()
        if l2_code and l2_code in bands
    }
    if age_tier in _NATURALNESS_HIDDEN_AGE_TIERS:
        descriptors.pop('naturalness', None)
    return descriptors


def _tokens_used_today(db, user_id: str) -> int:
    """Today's (UTC) DT token spend for the TASK-601 guardrail: grades
    (dt_grade.grader_trace tokens of today's submissions) plus guided-repair
    re-checks (dt_repair_event), so first grades see re-check spend. The logic
    lives in services.dual_translation.repair.budget; re-check tokens read as 0
    when the repair tables are missing."""
    return repair_budget.grade_tokens_today(db, user_id) + repair_budget.recheck_tokens_today(db, user_id)


def _get_submission(db, submission_id: int) -> Optional[dict]:
    resp = (
        db.table('dt_submission')
        .select('id, user_id, passage_id, l1_language_id')
        .eq('id', submission_id)
        .limit(1)
        .execute()
    )
    return resp.data[0] if resp.data else None


def _get_passage(db, passage_id: int) -> Optional[dict]:
    resp = (
        db.table('dt_passage')
        .select('id, l2_text, l2_language_id, age_tier, status, source_ref_id, sentence_start, sentence_end')
        .eq('id', passage_id)
        .limit(1)
        .execute()
    )
    return resp.data[0] if resp.data else None


def _cached_grade(db, submission_id: int) -> Optional[dict]:
    """If submission_id already has a persisted dt_grade, reconstruct the
    §2.2 contract from it instead of letting the caller re-grade (dt_grade.
    submission_id is UNIQUE — a second grade attempt would otherwise hit an
    integrity error)."""
    grade_resp = (
        db.table('dt_grade')
        .select('scores, overall_band, diff, grader_trace')
        .eq('submission_id', submission_id)
        .limit(1)
        .execute()
    )
    if not grade_resp.data:
        return None

    grade = grade_resp.data[0]
    repeat = (grade.get('grader_trace') or {}).get('repeat')
    if isinstance(repeat, dict):
        errors = [dict(e) for e in (repeat.get('errors') or [])]
        for row in errors:
            if row.get('explanation_source') == 'model' and row.get('model_note'):
                row['explanation_parts'] = {'rule': row.get('explanation') or '',
                                            'application': row['model_note']}
    else:
        errors = _read_error_rows(db, submission_id)
    out = {
        'scores': grade['scores'],
        'overall_band': grade['overall_band'],
        'diff': grade['diff'],
        'errors': errors,
        'grader_trace': ({k: v for k, v in grade['grader_trace'].items() if k != 'repeat'}
                         if isinstance(repeat, dict) else grade['grader_trace']),
        # TASK-628: surface the persisted provisional flag so a cached provisional
        # grade (a single-tier failure that still had evidence) keeps showing the
        # retry notice. Absent on v1/tier0 grader_trace -> defaults False.
        'provisional': (grade['grader_trace'] or {}).get('provisional', False),
    }
    if isinstance(repeat, dict):
        out['repeat_of'] = _public_repeat(repeat)
    return out


def _read_error_rows(db, submission_id: int) -> list:
    """The stored dt_error_instance rows of one submission, in the contract shape.

    ADR-044: a single-call grade shows the model's own explanation as the
    Application layer (`explanation_parts.application`), which is stored in
    `model_note` with `explanation_source = 'model'`, while `explanation` stays
    the Rule template. Rebuild `explanation_parts` for those rows so a reloaded
    grade shows the learner the same two layers as the fresh one. Reading the
    grading-asset columns degrades like writing them does (see
    `_asset_columns_usable`): if the select fails with them, it is retried
    without them and the grade is still served."""
    def _select(columns):
        return (
            db.table('dt_error_instance')
            .select(', '.join(columns))
            .eq('submission_id', submission_id)
            .execute()
        ).data or []

    columns = _error_columns()
    if not _names_asset_columns(columns):
        return _select(columns)
    try:
        rows = _select(columns)
    except Exception as e:
        _asset_columns_failed('read dt_error_instance', e)
        return _select(_error_columns(with_assets=False))
    for row in rows:
        if row.get('explanation_source') == 'model' and row.get('model_note'):
            row['explanation_parts'] = {
                'rule': row.get('explanation') or '', 'application': row['model_note'],
            }
    return rows


# The dt_error_instance columns a cascade error dict may carry into the insert.
# The insert is column-whitelisted (not `{**error}`) because the v2 contract's
# errors now also carry response-only fields that are NOT columns — e.g.
# `explanation_parts` (TASK-630 §6c: the concatenated `explanation` string is
# persisted, its {rule, application} breakdown is returned but not stored). Mirrors
# the select list `_cached_grade` reads back.
_ERROR_INSERT_COLUMNS = (
    'span_reproduction', 'span_reference', 'category', 'subtype', 'source',
    'severity', 'learner_form', 'corrected_form', 'explanation', 'confidence',
    'is_mistake', 'taxonomy_version', 'explanation_variant',
    'sentence_index', 'model_severity', 'model_note', 'span_source', 'correction_source',
    'confidence_label', 'explanation_source',
)

# TASK-842: columns added by migrations/dt_taxonomy_v6_columns.sql. Read and
# written only while Config.DT_TAXONOMY_COLUMNS is on — before that migration is
# applied, PostgREST rejects any insert/select naming them.
_TAXONOMY_ERROR_COLUMNS = ('taxonomy_version', 'explanation_variant')


# ADR-044: columns added by migrations/dt_grading_assets.sql (per-error grader
# fields the single-call flow emits). Read and written only while
# Config.DT_GRADING_ASSET_COLUMNS is on (the default since 2026-11-14) AND they
# have not just been found missing (`_asset_columns_usable`). Errors from the
# v1/v2 flows simply do not carry these keys (`_error_row` copies only what is
# present), so their rows keep NULLs.
_GRADING_ASSET_ERROR_COLUMNS = (
    'sentence_index', 'model_severity', 'model_note', 'span_source', 'correction_source',
    'confidence_label', 'explanation_source',
)

# Graceful degradation for DT_GRADING_ASSET_COLUMNS=True on a database where
# migrations/dt_grading_assets.sql is missing (or half-applied): PostgREST
# rejects an insert/select naming a column that does not exist, and that must
# never cost a learner their grade. When a statement that names the asset
# columns fails, it is retried once WITHOUT them; if that works the columns are
# treated as unavailable for _ASSET_COLUMN_RETRY_S (so every later submission
# skips the doomed first attempt), the problem is logged ONCE per process, and
# the grade is saved with the columns the table does have. After the pause the
# columns are probed again, so applying the migration needs no restart.
_ASSET_COLUMN_RETRY_S = 600
_asset_columns_state = {'unavailable_until': 0.0, 'logged': False}


def _asset_columns_usable() -> bool:
    return (Config.DT_GRADING_ASSET_COLUMNS
            and time.monotonic() >= _asset_columns_state['unavailable_until'])


def _asset_columns_failed(what: str, error: Exception) -> None:
    """Record that a statement naming the grading-asset columns failed."""
    _asset_columns_state['unavailable_until'] = time.monotonic() + _ASSET_COLUMN_RETRY_S
    if not _asset_columns_state['logged']:
        _asset_columns_state['logged'] = True
        logger.error(
            "DT grading-asset columns unavailable (%s failed: %s). Is "
            "migrations/dt_grading_assets.sql applied? Grades are still saved, without "
            "the per-error grader fields and without dt_grading_call rows; retrying every "
            "%d s. Logged once per process.", what, error, _ASSET_COLUMN_RETRY_S,
        )


def _names_asset_columns(columns: tuple) -> bool:
    return any(c in _GRADING_ASSET_ERROR_COLUMNS for c in columns)


# The dt_grading_call columns a grading-asset record may carry into the insert
# (services.dual_translation.single_call_grader._asset_record).
_GRADING_CALL_COLUMNS = (
    'flow', 'role', 'model_slug', 'provider', 'prompt_version', 'prompt_variant',
    'severity_rule', 'l2_code', 'status', 'error', 'finish_reason', 'tokens_in',
    'tokens_out', 'cached_tokens', 'reasoning_tokens', 'cost_usd', 'latency_ms',
    'taxonomy_version', 'rubric_version', 'response', 'errors_raw', 'errors_kept',
    'dropped', 'result', 'raw_response', 'raw_truncated',
)

# Single-call attempts are recorded by the grader itself (its asset records);
# a failure noted under any other role came from the configured v1/v2 flow.
_SINGLE_CALL_ROLES = ('primary', 'fallback')
# dt_grading_call.prompt_version for a configured-flow call: that flow's prompts
# are built per request and carry no version string of their own.
_CONFIGURED_FLOW_PROMPT_VERSION = 'configured-flow'


def _grading_call_records(contract: dict, grading_assets: Optional[list],
                          grading_calls, l2_language_id) -> list:
    """Every grading model call worth a dt_grading_call row for this submit:
    the single-call grader's own attempt records, plus one ``call_failed`` row
    per configured-flow (v1/v2) call that raised, with the provider's error
    text. Written whether or not a grade is saved, so a submit that stored no
    grade still says, in the database, which model failed and why."""
    records = list(grading_assets or [])
    trace = contract.get('grader_trace') or {}
    flow = 'v2' if trace.get('framework_version') == 2 else 'v1'
    after_single_call = isinstance(trace.get('single_call'), dict)
    l2_code = DimensionService.get_language_code(l2_language_id)
    for failure in getattr(grading_calls, 'failures', None) or []:
        if failure.get('role') in _SINGLE_CALL_ROLES:
            continue
        records.append({
            'flow': flow,
            'role': 'fallback' if after_single_call else 'primary',
            'model_slug': failure.get('slug') or 'unknown',
            'prompt_version': _CONFIGURED_FLOW_PROMPT_VERSION,
            'prompt_variant': failure.get('role') or None,
            'l2_code': l2_code,
            'status': 'call_failed',
            'error': failure.get('error'),
            'tokens_in': 0,
            'tokens_out': 0,
            'raw_truncated': False,
        })
    return records


def _error_columns(with_assets: bool = True) -> tuple:
    """The dt_error_instance columns to insert and to read back right now.
    `with_assets=False` leaves the grading-asset columns out regardless of the
    flag (the degraded retry)."""
    skip: tuple = ()
    if not Config.DT_TAXONOMY_COLUMNS:
        skip += _TAXONOMY_ERROR_COLUMNS
    if not (with_assets and _asset_columns_usable()):
        skip += _GRADING_ASSET_ERROR_COLUMNS
    return tuple(c for c in _ERROR_INSERT_COLUMNS if c not in skip)


def _error_row(error: dict, submission_id: int, columns: tuple) -> dict:
    row = {k: error[k] for k in columns if k in error}
    # dt_error_instance_explanation_variant_check ties the variant to
    # word_choice. A variant left on a re-typed error would fail the whole
    # insert (and, by design, leave the submission ungraded) — drop it instead.
    if row.get('explanation_variant') is not None and row.get('subtype') != 'word_choice':
        row['explanation_variant'] = None
    row['submission_id'] = submission_id
    return row


def _persist_grade(
    db, submission_id: int, reproduction: str, idempotency_key: Optional[str], contract: dict,
    repeat_of: Optional[dict] = None,
) -> bool:
    """Write the reproduction text back onto dt_submission (it was created
    with a '' placeholder at /next time) plus N dt_error_instance rows and one
    dt_grade row from the cascade's contract.

    ADR-061 (replaces the TASK-633 ordering rule, ADR-019's evidence-first invariant still
    holds): ONE transaction under a per-submission advisory lock
    (``atomic_save.save_graded_submission``) writes the reproduction, the error rows and the
    grade, so a grade cannot exist without its error rows and a failed write leaves nothing. It
    returns False, having written nothing (not even the reproduction), when a grade is already
    stored: a concurrent submit won and the caller serves the stored grade.

    TASK-989: for a repeat (``repeat_of``: the learner's earlier grade of the same
    passage) the error rows are NOT written to dt_error_instance — every
    aggregate built on that table (nightly error synthesis and its recurrence
    trend, error cards, guided-repair items) would otherwise count one passage's
    errors twice, and a second try after seeing the gold measures recall of the
    correction, not the learner's level. They are kept, column-whitelisted, in
    ``grader_trace.repeat`` with the earlier grade, so the cached grade still
    shows them."""
    trace = contract['grader_trace']
    if repeat_of:
        columns = _error_columns(with_assets=True)
        trace = {**(trace or {}), 'repeat': {
            **_public_repeat(repeat_of),
            'errors': [{k: v for k, v in _error_row(e, submission_id, columns).items()
                        if k != 'submission_id'} for e in (contract['errors'] or [])],
        }}

    # ADR-061: one transaction (and one per-submission lock) writes the reproduction, the error
    # rows and the grade, or nothing. A repeat stores no error rows.
    error_rows = []
    if not repeat_of and contract['errors']:
        columns = _error_columns()
        error_rows = [{k: v for k, v in _error_row(error, submission_id, columns).items()
                       if k != 'submission_id'} for error in contract['errors']]
    return atomic_save.save_graded_submission(
        db, submission_id=submission_id, reproduction=reproduction,
        idempotency_key=idempotency_key, error_rows=error_rows,
        scores=contract['scores'], overall_band=contract['overall_band'],
        diff=contract['diff'], grader_trace=trace)


def _repeat_of(db, user_id: str, submission_row: dict) -> Optional[dict]:
    """The learner's latest earlier grade of this submission's passage
    (``{of_submission_id, graded_at, band}``), or None when this is the first
    graded attempt. Two reads; a read failure counts as not a repeat (the grade
    is then aggregated like any other, which is the pre-TASK-989 behaviour)."""
    try:
        others = [
            r['id'] for r in (
                db.table('dt_submission').select('id')
                .eq('user_id', user_id).eq('passage_id', submission_row['passage_id'])
                .execute()
            ).data or []
            if r.get('id') != submission_row['id']
        ]
        if not others:
            return None
        grades = (
            db.table('dt_grade').select('submission_id, created_at, overall_band')
            .in_('submission_id', others[-500:]).execute()
        ).data or []
    except Exception as e:
        logger.warning("DT repeat check failed (treated as first attempt): %s", e)
        return None
    if not grades:
        return None
    latest = max(grades, key=lambda r: (str(r.get('created_at') or ''), r['submission_id']))
    return {'of_submission_id': latest['submission_id'], 'graded_at': latest.get('created_at'),
            'band': latest.get('overall_band')}


def _public_repeat(repeat_of: dict) -> dict:
    return {k: repeat_of.get(k) for k in ('of_submission_id', 'graded_at', 'band')}


def _persist_grading_assets(db, submission_id: int, assets: Optional[list]) -> None:
    """Write the grader's per-model-call records to dt_grading_call (ADR-044).

    Best-effort: these rows are design and audit material, never something a
    learner's grade may depend on, so a failure here is logged and swallowed.
    On a stored grade it runs AFTER ``_persist_grade``; on a submit that stores
    no grade (provider refusal, provisional or malformed grade) it runs alone,
    so the failed calls and their error text are still recorded — a submission
    retried after such a failure can therefore carry rows from several attempts.
    A no-op when there are no records (a tier-0 grade, or a v1/v2 grade whose
    calls all succeeded), while Config.DT_GRADING_ASSET_COLUMNS is off, or
    while the asset columns were just found missing (`_asset_columns_usable`) —
    the grader_trace stored on dt_grade still names the model, prompt version,
    usage and cost."""
    if not assets or not _asset_columns_usable():
        return
    try:
        rows = []
        for asset in assets:
            row = {k: asset[k] for k in _GRADING_CALL_COLUMNS if k in asset}
            row['submission_id'] = submission_id
            rows.append(row)
        db.table('dt_grading_call').insert(rows).execute()
    except Exception as e:
        logger.warning("Could not store grading assets for submission %s: %s", submission_id, e)
        if _looks_like_missing_relation(e):
            _asset_columns_failed('insert into dt_grading_call', e)


def _looks_like_missing_relation(error: Exception) -> bool:
    """True for PostgREST/Postgres "no such table / column" errors (PGRST204,
    PGRST205, 42P01, 42703) — as opposed to a transient failure."""
    text = f"{getattr(error, 'code', '')} {error}"
    return any(code in text for code in ('PGRST204', 'PGRST205', '42P01', '42703'))


def _fetch_profile_entries(db, user_id: str) -> list:
    """This user's ``dt_error_profile_entry`` rows, ranked by ``severity_rank``
    descending (frequency × severity — see services/dual_translation/synthesis.py).
    Language ids are resolved to codes here so the dashboard never has to."""
    resp = (
        db.table('dt_error_profile_entry')
        .select(
            'l1_language_id, l2_language_id, subtype, count, severity_rank, '
            'trend, remediation_status'
        )
        .eq('user_id', user_id)
        .order('severity_rank', desc=True)
        .execute()
    )
    out = []
    for row in (resp.data or []):
        l1 = DimensionService.get_language_code(row['l1_language_id'])
        plain = profile_view.explainer(row['subtype'], l1)
        out.append({
            'subtype': row['subtype'],
            'l1_language': l1,
            'l2_language': DimensionService.get_language_code(row['l2_language_id']),
            'count': row['count'],
            'severity_rank': row['severity_rank'],
            'remediation_status': row['remediation_status'],
            'trend': row.get('trend'),
            # plain-language name and meaning, in the learner's language (profile_view)
            'title': plain['title'],
            'what': plain['what'],
            'text_lang': plain['lang'],
            'word_level': row['subtype'] in profile_view.WORD_LEVEL,
        })
    return out
