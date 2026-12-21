# config.py
"""
Unified application configuration - Single source of truth.
All configuration should be accessed via this module.
"""

import hashlib
import logging
import os
from datetime import timedelta
from dotenv import load_dotenv

from services import language_registry

# The test suite sets LINGUADOJO_SKIP_DOTENV (tests/conftest.py) so a developer's
# .env cannot put live credentials into an offline test run.
if not os.environ.get('LINGUADOJO_SKIP_DOTENV'):
    load_dotenv()

_config_logger = logging.getLogger('config')


def _env_int(name: str, default: int) -> int:
    """Integer env var; unset or blank -> default; unparseable -> default + ERROR."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        _config_logger.error('%s=%r is not an integer; using %r', name, raw, default)
        return default


def _env_float(name: str, default: float) -> float:
    """Float env var; unset or blank -> default; unparseable -> default + ERROR."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        _config_logger.error('%s=%r is not a number; using %r', name, raw, default)
        return default


_TRUE_WORDS = ('1', 'true', 'yes', 'on')
_FALSE_WORDS = ('0', 'false', 'no', 'off')


def _env_bool(name: str, default: bool) -> bool:
    """Boolean env var (1/true/yes/on, 0/false/no/off, any case); unset or blank ->
    default; anything else -> default + ERROR."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    word = raw.strip().lower()
    if word in _TRUE_WORDS:
        return True
    if word in _FALSE_WORDS:
        return False
    _config_logger.error('%s=%r is not a boolean; using %r', name, raw, default)
    return default


class Config:
    """Application configuration class"""

    # ==========================================================================
    # CORE SETTINGS
    # ==========================================================================
    # No default — Config.validate() refuses to start with these unset.
    SECRET_KEY = os.environ.get('SECRET_KEY')
    DEBUG = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'

    # ==========================================================================
    # TRUSTED DEVICE / "REMEMBER THIS DEVICE"
    # ==========================================================================
    # Long-lived rolling session credential issued when the user checks the
    # "Remember this device" box on login. Stored as a hashed token in the
    # trusted_devices table and as an HttpOnly cookie on the device.
    REMEMBER_DEVICE_DURATION = timedelta(days=180)
    DEVICE_COOKIE_NAME = "lingualoop_device"
    DEVICE_COOKIE_PATH = "/api/auth"

    # ==========================================================================
    # REFRESH TOKEN COOKIE
    # ==========================================================================
    # The Supabase refresh token is stored in an HttpOnly/Secure/SameSite=Lax
    # cookie (invisible to JS) instead of localStorage, so an XSS payload can't
    # read it and mint long-lived sessions. Only the short-lived access token
    # (jwt_token) stays in JS-readable storage. Scoped to /api/auth so it's only
    # sent to the auth endpoints that rotate it.
    REFRESH_COOKIE_NAME = "lingualoop_refresh"
    REFRESH_COOKIE_PATH = "/api/auth"
    REFRESH_COOKIE_DURATION = timedelta(days=30)
    # Salt for sha256(ip + salt) audit hashing — *not* a security boundary,
    # just keeps raw IPs out of the DB. Falls back to SECRET_KEY if unset.
    DEVICE_IP_HASH_SALT = os.environ.get('DEVICE_IP_HASH_SALT', '')

    # ==========================================================================
    # REQUEST LIMITS
    # ==========================================================================
    # Largest request body Flask will read; bigger requests get a 413.
    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_CONTENT_LENGTH', str(1024 * 1024)))

    # Rate limiting (web/rate_limits.py). memory:// counts per worker process;
    # use a redis:// URI for limits shared across workers.
    RATELIMIT_ENABLED = os.environ.get('RATELIMIT_ENABLED', 'true').lower() == 'true'
    RATELIMIT_STORAGE_URI = os.environ.get('RATELIMIT_STORAGE_URI', 'memory://')
    RATELIMIT_API_DEFAULT = os.environ.get('RATELIMIT_API_DEFAULT', '300 per minute')

    # ==========================================================================
    # CORS - Uses environment variable with fallback
    # ==========================================================================
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.environ.get(
            'CORS_ORIGINS',
            'http://localhost:49640,http://localhost:3000,http://localhost:5000'
        ).split(',')
        if origin.strip()
    ]

    # ==========================================================================
    # AI SERVICE CONFIGURATION
    # ==========================================================================
    USE_OPENROUTER = os.getenv('USE_OPENROUTER', 'false').lower() == 'true'
    OPENROUTER_API_KEY = os.getenv('OPENROUTER_API_KEY', '')
    OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY')

    # Language-specific model configuration for OpenRouter.
    #
    # gemini slug: google/gemini-3.5-flash-lite since 2026-08-16. The system runs
    # exactly ONE gemini slug everywhere -- see
    # migrations/consolidate_gemini_on_3_5_flash_lite.sql. Runtime routing comes
    # from prompt_templates; this map is a legacy fallback, so it is swept to keep
    # the policy true in code as well.
    AI_MODELS = {
        'english': {
            'transcript': 'google/gemini-3.5-flash-lite',
            'questions': 'google/gemini-3.5-flash-lite'
        },
        'chinese': {
            'transcript': 'deepseek/deepseek-chat',
            'questions': 'deepseek/deepseek-chat'
        },
        'japanese': {
            'transcript': 'qwen/qwen-2.5-72b-instruct',
            'questions': 'qwen/qwen-2.5-72b-instruct'
        }
    }
    DEFAULT_AI_MODEL = 'gpt-4o-mini'

    # ==========================================================================
    # DATABASE (SUPABASE)
    # ==========================================================================
    SUPABASE_URL = os.environ.get('SUPABASE_URL')
    SUPABASE_KEY = os.environ.get('SUPABASE_KEY')
    SUPABASE_SERVICE_ROLE_KEY = os.getenv('SUPABASE_SERVICE_ROLE_KEY')
    # Seconds a database (PostgREST) call may take inside a web request, and
    # inside a scheduled job, before it fails instead of holding a worker.
    SUPABASE_POSTGREST_TIMEOUT = float(os.environ.get('SUPABASE_POSTGREST_TIMEOUT', '10'))
    SUPABASE_JOB_TIMEOUT = float(os.environ.get('SUPABASE_JOB_TIMEOUT', '120'))
    # Weekly llm_calls archive (services/llm_calls_archive.py): whole UTC days of
    # rows kept in the table; older rows move to Storage.
    LLM_CALLS_ARCHIVE_KEEP_DAYS = int(os.environ.get('LLM_CALLS_ARCHIVE_KEEP_DAYS', '3'))

    # ==========================================================================
    # EXERCISE CONTENT STORAGE (ADR-049)
    # ==========================================================================
    # Exercise `content` lives only in one immutable JSON file per sense and
    # version in the private Storage bucket below (exercises.content was dropped
    # on 2026-11-19). Reads hydrate from the files and writes go file first,
    # then the rows through exercise_content_commit; there are no modes
    # (TASK-1031). Every process that reads or writes exercise content needs
    # SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY. These tuning settings are read
    # only through services.exercise_content.store internals, at call time.
    EXERCISE_CONTENT_BUCKET = (os.environ.get('EXERCISE_CONTENT_BUCKET') or '').strip() or 'exercise-content'
    # word_assets.content in Storage (ADR-083): always on, no mode.
    WORD_ASSET_CONTENT_BUCKET = (os.environ.get('WORD_ASSET_CONTENT_BUCKET') or '').strip() or 'word-asset-content'
    # Process-wide LRU of raw file bytes, per process (2 gunicorn workers -> 2x).
    EXERCISE_CONTENT_CACHE_MB = _env_int('EXERCISE_CONTENT_CACHE_MB', 32)
    # Size of the store's own fetch pool (never services.concurrency's pool).
    EXERCISE_CONTENT_FETCH_CONCURRENCY = _env_int('EXERCISE_CONTENT_FETCH_CONCURRENCY', 16)
    # Distinct senses one hydrate call may fetch; the rest count as missing.
    EXERCISE_CONTENT_MAX_SENSES_PER_CALL = _env_int('EXERCISE_CONTENT_MAX_SENSES_PER_CALL', 160)
    # Wall-clock budget of one hydrate call, and of one Storage GET.
    EXERCISE_CONTENT_DEADLINE_S = _env_float('EXERCISE_CONTENT_DEADLINE_S', 3.0)
    EXERCISE_CONTENT_HTTP_TIMEOUT_S = _env_float('EXERCISE_CONTENT_HTTP_TIMEOUT_S', 2.0)

    # ==========================================================================
    # LANGUAGE CONFIGURATION - Single source of truth
    # ==========================================================================
    # The languages themselves are declared in services/language_registry.py;
    # these names are kept for the callers that read them from Config.
    LANGUAGES = language_registry.legacy_config()
    VALID_LANGUAGE_IDS = set(LANGUAGES.keys())
    LANGUAGE_ID_TO_NAME = {k: v['name'] for k, v in LANGUAGES.items()}
    LANGUAGE_CODE_TO_ID = {v['code']: k for k, v in LANGUAGES.items()}

    # Native language assumed for generated content when a caller doesn't
    # specify one (TASK-519). Deliberately ONE declared knob rather than an
    # 'en' literal defaulted into generator signatures — that is how the v1
    # corpus silently became English-only. Generation code must read this or
    # take the value from its caller; see tests/test_nl_keyed_content.py.
    DEFAULT_NATIVE_LANGUAGE = os.getenv('DEFAULT_NATIVE_LANGUAGE', 'en')

    # ==========================================================================
    # FEATURE FLAGS
    # ==========================================================================
    # Dual Translation — correction-style A/B (TASK-617). The Truscott–Ferris
    # debate (direct+metalinguistic vs indirect/flag-only written correction)
    # is unresolved, so correction style is A/B-tested, not hardcoded. Three
    # operator-adjustable modes via the DT_CORRECTION_STYLE env var:
    #   'direct_metalinguistic' — force everyone to the eager arm (QA / rollback)
    #   'flag_only'             — force everyone to the reveal-on-demand arm (QA)
    #   'experiment'            — deterministic 50/50 per-user bucketing (default)
    # A forced arm is a no-code-change QA/rollback lever (force-on/off). In
    # 'experiment' mode the arm is a stable hash of user_id, so a given user
    # always sees the same arm. Consumed by routes/dual_translation.py::get_next,
    # which stamps the resolved arm onto dt_submission.correction_style and
    # returns it in the /next payload for static/js/dual_translation.js.
    DT_CORRECTION_ARMS = ('direct_metalinguistic', 'flag_only')
    DT_CORRECTION_STYLE = os.getenv('DT_CORRECTION_STYLE', 'experiment')

    # Dual Translation — per-user/day token budget guardrail (TASK-601). Sum
    # of dt_grade.grader_trace token counts (in+out) for a user's submissions
    # since UTC midnight is compared against this each submit; at/over budget
    # degrades rather than hard-failing: the single-call grader is capped to
    # its primary model only (no fallback/Explainer call) and the v1/v2 flows
    # to max_tier='tier1' (Tier 2 dimensions fail open to MAX_BAND). Operator-adjustable
    # so a cost incident can be throttled without a code deploy.
    DT_DAILY_TOKEN_BUDGET = int(os.environ.get('DT_DAILY_TOKEN_BUDGET', '20000'))

    # Dual Translation — Evidence-First Grading v2 framework (TASK-628, ADR-019).
    # Global config flag (ADR-013 rollout pattern), default OFF. When False the
    # grading cascade runs the shipped v1 flow (Tier-1 accuracy/range + Tier-2
    # rest, model-emitted band scores). When True it runs the v2 flow: a Detector
    # call (errors + highlights, no scores) followed by a Verifier call (verdicts +
    # added errors + naturalness/range judgments with mandatory evidence spans),
    # a Python merge, then DERIVED severity-weighted scoring (services.dual_
    # translation.scoring, TASK-627). Default ON since 2026-07-19 (TASK-632: the
    # eval harness passed on the v2 stack — span F1 and clean-FP improved vs the
    # Phase-1 baseline on EN/ZH, JA span F1 up with a one-item clean-FP caveat; see
    # wiki/evaluations/dt-grading-v2-2026-07-19.md). Roll back by exporting
    # DT_FRAMEWORK_V2=false — the v1 tier1/tier2 body is retained for exactly that.
    # Requires the rubric v5+ config (scoring keys) to be active.
    DT_FRAMEWORK_V2 = os.environ.get('DT_FRAMEWORK_V2', 'True').lower() == 'true'

    # Dual Translation — v2 Tier-3 arbiter escalation (TASK-628, tech spec §2).
    # Config-gated, default OFF (the existing reserved tier-3 slot). Only consulted
    # under DT_FRAMEWORK_V2: when the Verifier rejects >= 50% of the Detector's
    # proposed errors OR its own confidence < 0.5, a Tier-3 arbiter re-adjudicates
    # the contested errors. Off by default so the two-call flow is the shipping
    # behaviour; an operator turns this on only if the FP/rejection data warrants
    # the third call's cost.
    DT_TIER3_ARBITER_ENABLED = os.environ.get('DT_TIER3_ARBITER_ENABLED', 'False').lower() == 'true'

    # Dual Translation — taxonomy v6 row stamping (TASK-842, ADR-031). Default
    # ON since 2026-11-14: migrations/dt_taxonomy_v6_columns.sql (the column part)
    # was applied to production that day. Gates every read/write of the columns it
    # adds (dt_error_instance.taxonomy_version / .explanation_variant): when on,
    # _grade_v2 stamps taxonomy_version on every final error, the error insert
    # whitelists both columns and _cached_grade reads them back; TASK-851 adds
    # the remediation writers — scripts/dt_nightly_synthesis.py stamps
    # dt_error_profile_entry.taxonomy_version and warns once per run on subtypes
    # outside the active pair lists. Export DT_TAXONOMY_COLUMNS=false ONLY for a
    # database that does not have those columns (a fresh restore from before the
    # migration): PostgREST rejects an insert/select naming a missing column,
    # which would fail every graded submission.
    DT_TAXONOMY_COLUMNS = os.environ.get('DT_TAXONOMY_COLUMNS', 'True').lower() == 'true'

    # Dual Translation — single-call generative grader (ADR-044). Global config
    # flag (ADR-013 rollout pattern), default ON since 2026-11-14 (owner approval
    # after the prompt-v2 re-validation); export DT_SINGLE_CALL_GRADER=false to go
    # back to the configured flow. When on, a submission that Tier 0 does not
    # resolve is graded by ONE structured-output call
    # (services.dual_translation.single_call_grader, prompt v2) that returns an
    # error list plus naturalness/range judgments; accuracy / fidelity /
    # understandability are derived in Python by services.dual_translation.scoring,
    # exactly as in the v2 flow. If the primary model errors or returns unusable
    # JSON the fallback model is tried once; if that fails too the submission is
    # graded by the configured flow below (DT_FRAMEWORK_V2 -> v2, else v1) — never
    # silently full-marked.
    # Requires taxonomy v6 and the rubric v5+ scoring keys to be the loaded
    # config; under any other taxonomy the single call is skipped and the
    # configured flow grades (grader_trace.single_call.reason says why).
    DT_SINGLE_CALL_GRADER = os.environ.get('DT_SINGLE_CALL_GRADER', 'True').lower() == 'true'
    # The ADR-044 validated pair (primary + fallback). The free models that were the
    # temporary defaults from 2026-11-16 (particle-ai/particle-1:free,
    # nvidia/nemotron-3.5-super-vl:free) failed the gold set on 2026-11-23 — see
    # wiki/evaluations/dt-free-grader-goldset-2026-11-23.md. Do not change these
    # defaults without a gold-set run.
    DT_SINGLE_CALL_MODEL = os.environ.get('DT_SINGLE_CALL_MODEL', 'openai/gpt-6-luna')
    # Tried once when the primary call fails. Blank disables the model fallback.
    DT_SINGLE_CALL_FALLBACK_MODEL = os.environ.get(
        'DT_SINGLE_CALL_FALLBACK_MODEL', 'deepseek/deepseek-v4.1-flash')
    # Per-option answer explanations in the learner's language (ADR-064,
    # services/exercise_explanations.py): why each spot-the-error sentence is
    # right or wrong. Generated once per (exercise, language), then cached in
    # exercise_explanations. The pair was chosen on 2026-11-26 on live ja items:
    # deepseek-v4.1-flash answered in ~4 s, gemini-3.5-flash in ~10 s, both
    # accurate (qwen3.7-plus was as accurate but took 41 s).
    EXERCISE_EXPLANATIONS_ENABLED = (
        os.environ.get('EXERCISE_EXPLANATIONS_ENABLED', 'True').lower() == 'true')
    EXERCISE_EXPLANATION_MODEL = os.environ.get(
        'EXERCISE_EXPLANATION_MODEL', 'deepseek/deepseek-v4.1-flash')
    # Tried once when the primary model fails or answers unusably. Blank disables it.
    EXERCISE_EXPLANATION_FALLBACK_MODEL = os.environ.get(
        'EXERCISE_EXPLANATION_FALLBACK_MODEL', 'google/gemini-3.5-flash')
    # Items per session request whose explanations are generated ahead, in the
    # background, so they are ready by the time the learner answers.
    EXERCISE_EXPLANATION_WARM_PER_REQUEST = _env_int('EXERCISE_EXPLANATION_WARM_PER_REQUEST', 8)
    # Per-process cache of knowledge_report_summary per (user, language), seconds; 0 = off.
    KNOWLEDGE_SUMMARY_CACHE_SECONDS = _env_int('KNOWLEDGE_SUMMARY_CACHE_SECONDS', 180)
    # Track E's "free translations are expected" prompt paragraph. Default OFF:
    # with prompt v1 it removed false flags on rephrased sentences but lowered
    # recall on near-verbatim answers (gpt-6-luna .88 -> .80). Not re-measured
    # with prompt v2. Turning it on changes the recorded prompt variant.
    DT_SINGLE_CALL_FREE_TRANSLATION = (
        os.environ.get('DT_SINGLE_CALL_FREE_TRANSLATION', 'False').lower() == 'true')
    # Also run the v2 Explainer (one more cheap L1 call per error-bearing
    # submission) on single-call grades. Default OFF: the flow stays one call and
    # the learner is shown the Rule template plus the grading model's own L1
    # explanation (when it passes the Explainer's guards).
    DT_SINGLE_CALL_EXPLAINER = os.environ.get('DT_SINGLE_CALL_EXPLAINER', 'False').lower() == 'true'
    # Keep the errors the grading model itself marks confidence = low ("it could
    # well be acceptable") in the grade. Default OFF: on the v6 gold set every
    # such entry was a false alarm on a correct sentence, and the results UI has
    # no "unsure" state yet, so they are withheld (counted and listed in
    # grader_trace.single_call.withheld_low_confidence). Turn on once the UI can
    # show an unsure error differently; they are then scored like any error.
    DT_SINGLE_CALL_SHOW_LOW_CONFIDENCE = (
        os.environ.get('DT_SINGLE_CALL_SHOW_LOW_CONFIDENCE', 'False').lower() == 'true')
    # Log each single-call grading request to llm_calls (services.llm_service).
    # On by default; the offline eval harness turns it off.
    DT_SINGLE_CALL_LOG_LLM_CALLS = (
        os.environ.get('DT_SINGLE_CALL_LOG_LLM_CALLS', 'True').lower() == 'true')

    # Dual Translation — grading-asset persistence (ADR-044). Default ON since
    # 2026-11-14. Gates every read/write of what migrations/dt_grading_assets.sql
    # adds: the dt_error_instance columns sentence_index / model_severity /
    # model_note / span_source / correction_source / confidence_label /
    # explanation_source, and the dt_grading_call table (one row per grading model
    # call). Apply that migration before deploying this default. Unlike
    # DT_TAXONOMY_COLUMNS it is safe if the migration is missing: a statement that
    # fails with these columns is retried without them, the problem is logged once
    # and the grade is still saved (routes/dual_translation.py,
    # _asset_columns_usable) — but those fields are then not stored. Export
    # DT_GRADING_ASSET_COLUMNS=false to skip them outright.
    DT_GRADING_ASSET_COLUMNS = os.environ.get('DT_GRADING_ASSET_COLUMNS', 'True').lower() == 'true'

    # Dual Translation — cross-worker grading claim. Default ON. Gates every
    # read/write of dt_submission.grading_claimed_at / grading_claim_token
    # (migrations/dt_grading_claim.sql): before grading, a submit atomically
    # claims the submission, so a duplicate submit on another worker waits
    # for the stored grade instead of paying the grader twice. Safe if the
    # migration is missing, like DT_GRADING_ASSET_COLUMNS: the claim update
    # fails, the problem is logged once, and submits fall back to the
    # in-process lock alone (routes/dual_translation.py, _try_claim) until
    # the columns are probed again. Apply the migration to get the
    # cross-worker protection; export DT_GRADING_CLAIM=false to skip it.
    DT_GRADING_CLAIM = os.environ.get('DT_GRADING_CLAIM', 'True').lower() == 'true'

    # Billing enforcement (billing TASK-980/997, ADR-055). Off: gated features
    # log `entitlement_shadow_deny` and serve. Flipped by billing's rollout only,
    # and not for the knowledge report's word-by-word view before its Pro launch
    # gate (TASK-1059). The report's stub seam ignores it (it can never deny).
    ENTITLEMENTS_ENFORCED = _env_bool('ENTITLEMENTS_ENFORCED', False)

    # Word-list upload (ADR-082). Off (default): submitted words go to the
    # word_upload_queue table and the operator builds their assets offline
    # (scripts/word_upload_queue.py). On: the old path, which resolves each word
    # and runs the ladder LLM pipeline in a web-process worker thread.
    WORD_LIST_INLINE_GENERATION = _env_bool('WORD_LIST_INLINE_GENERATION', False)

    # ==========================================================================
    # ELO & GAME CONSTANTS
    # ==========================================================================
    DEFAULT_ELO_RATING = 1400
    DEFAULT_VOLATILITY = 100
    MAX_DAILY_TESTS = 3
    POOR_PERFORMANCE_THRESHOLD = 70  # percentage
    DAILY_TEST_COOLDOWN_SECONDS = 86400

    # ==========================================================================
    # VOCABULARY LADDER PIPELINE
    # ==========================================================================
    # Model selection lives in Supabase (prompt_templates.model + .provider),
    # paired per (task_name, language_id). Use services.prompt_service.
    # get_template_config() to fetch. No code-level default — missing rows
    # fail loudly so misconfiguration surfaces immediately.
    VOCAB_SENTENCES_PER_WORD = 10

    # ==========================================================================
    # EXERCISE SCHEDULING
    # ==========================================================================
    DEFAULT_EXERCISE_SESSION_SIZE = 20
    MIN_EXERCISE_SESSION_SIZE = 5
    MAX_EXERCISE_SESSION_SIZE = 50

    # ==========================================================================
    # STUDY PLANS — Phase 13 orchestrator
    # ==========================================================================
    # Global kill switch. When False, get_or_create_daily_load falls through
    # to legacy _compute_daily_load and the orchestrator never fires. Rollback
    # is "set to False and redeploy". See ADR-013.
    # Flipped to True (default) on 2026-05-22 after pre-launch wipe per R4.2.
    # Set STUDY_PLAN_ENABLED=false in the env to roll back without a deploy.
    STUDY_PLAN_ENABLED = os.getenv('STUDY_PLAN_ENABLED', 'True').lower() == 'true'

    # New-word drill (ADR-040): new ladder words go through four criterion-based
    # intro sessions before ring 2. Set NEW_WORD_DRILL_ENABLED=false to admit
    # new words straight to ring 1 as before (existing intro rows keep running).
    NEW_WORD_DRILL_ENABLED = os.getenv('NEW_WORD_DRILL_ENABLED', 'True').lower() == 'true'

    # Default daily-minutes assigned at onboarding / backfill.
    STUDY_PLAN_DEFAULT_DAILY_MINUTES = 30

    # ------------------------------------------------------------------
    # Session budget settings (wiki/features/session-budget-settings.tech.md,
    # ADR-033). All tunable; none has production data behind it yet.
    # ------------------------------------------------------------------

    # Fallback minutes to introduce ONE new word when
    # dim_languages.new_word_minutes_est is NULL. MIRRORED in SQL
    # public.new_word_minutes (3.0) -- change one, change both (test-pinned).
    NEW_WORD_MINUTES_DEFAULT = 3.0

    # Review-load governor. MIRRORED in SQL review_governor_state /
    # review_item_seconds (migrations/review_governor.sql); test-pinned.
    # T (minutes) = REVIEW_BACKLOG_THRESHOLD_DAYS
    #               * max(REVIEW_ALLOWANCE_FLOOR_MIN, review_target_minutes / 7)
    REVIEW_BACKLOG_THRESHOLD_DAYS = 1.0
    REVIEW_ALLOWANCE_FLOOR_MIN = 3.0
    REVIEW_ITEM_SECONDS_DEFAULT = 20.0

    # Review forecast: reviews one new word needs in its first 30 days
    # (Python only; OPEN/tunable). X min/day = n * N * item_seconds / 60.
    REVIEWS_PER_NEW_WORD_30D = 7

    # Ladder intake (services/practice_session_service.py). Tunable, no data.
    RECENT_TEST_WINDOW_DAYS = 28
    RECENT_TEST_ROW_LIMIT = 1000
    RECENT_TEST_CHUNK = 100
    CALIBRATION_EVIDENCE_MAX_AGE_DAYS = 90
    CALIBRATION_ROW_LIMIT = 500

    # Max minutes of optional-tail chunks offered per "Keep going?" round.
    TAIL_OFFER_MAX_MIN = 20

    # Seed minutes per test type, used by services.test_time_estimate when
    # dim_test_types.expected_minutes_p50 has not yet accrued ≥30 samples.
    # Mirrors the per-type seed in the SQL helper of the same name in
    # phase13_build_daily_session.sql so the two never drift.
    # Minutes per budgeted slot, per plannable skill. MUST stay in sync with
    # the SQL `public.test_time_estimate` CASE — Tier B sizes the week from
    # this dict, Tier C sizes the day from the SQL function, and a divergence
    # means the week never fits its own days.
    #
    # flashcards / dual_translation are NOT dim_test_types rows (ADR-021); they
    # are seeded here explicitly because the SQL fallback is a silent ELSE 5.0.
    # One 'flashcards' slot == one review block of 10 cards (see
    # services/study_session/queue.py::_FLASHCARD_CARDS_PER_BLOCK), seeded at the old
    # ~28 s-a-card guess (10 x 28 s = 4.7 min); a measured card takes about 2 s, so this is
    # only the prior that measured minutes are blended into (ADR-075,
    # surface_time_estimates). One 'dual_translation' slot == one passage.
    TEST_TYPE_MINUTES = {
        'reading':       6,
        'listening':     5,
        'dictation':     6,
        'pinyin':        4,
        'classifier_drill': 4,
        'pitch_accent':  4,
        'flashcards':    4.7,
        'dual_translation': 12,
    }

    # Test types that only exist for one language (type_code -> allowed
    # dim_languages.id). A test_skill_ratings row for any other language makes
    # the recommender offer that type to the wrong learners. Types not listed
    # here apply to every language.
    LANGUAGE_RESTRICTED_TEST_TYPES = {
        'pinyin':           {1},   # zh
        'classifier_drill': {1},   # zh measure words
        'pitch_accent':     {3},   # ja
        'counter_drill':    {3},   # ja counters
    }

    @classmethod
    def test_type_applies_to_language(cls, type_code: str, language_id) -> bool:
        allowed = cls.LANGUAGE_RESTRICTED_TEST_TYPES.get(type_code)
        return allowed is None or language_id in allowed

    # ==========================================================================
    # STORAGE (CLOUDFLARE R2)
    # ==========================================================================
    R2_ACCESS_KEY_ID = os.environ.get('R2_ACCESS_KEY_ID')
    R2_SECRET_ACCESS_KEY = os.environ.get('R2_SECRET_ACCESS_KEY')
    R2_ACCOUNT_ID = os.environ.get('R2_ACCOUNT_ID')
    R2_BUCKET_NAME = os.environ.get('R2_BUCKET_NAME', 'linguadojoaudio')
    R2_PUBLIC_URL = os.environ.get('R2_PUBLIC_URL', 'https://audio.linguadojo.com')

    # ==========================================================================
    # HELPER METHODS
    # ==========================================================================
    @staticmethod
    def get_audio_url(slug: str) -> str:
        """Construct the full public audio URL for a test.

        Args:
            slug: The test slug used as the audio filename (without extension).

        Returns:
            Full URL to the .mp3 file on the R2 CDN.
        """
        return f"{Config.R2_PUBLIC_URL}/{slug}.mp3"

    @staticmethod
    def get_model_for_language(language: str, task: str = 'transcript') -> str:
        """Select the AI model to use for a given language and task.

        When OpenRouter is disabled, returns the default OpenAI model.
        Otherwise looks up the language-specific model from AI_MODELS.

        Args:
            language: Language name (e.g. 'chinese', 'english', 'japanese').
            task: The generation task — 'transcript' or 'questions'.

        Returns:
            Model identifier string suitable for the chat completions API.
        """
        if not Config.USE_OPENROUTER:
            return Config.DEFAULT_AI_MODEL
        lang_config = Config.AI_MODELS.get(language.lower(), Config.AI_MODELS['english'])
        return lang_config.get(task, Config.DEFAULT_AI_MODEL)

    @staticmethod
    def resolve_correction_style(user_id: str) -> str:
        """Resolve the dual-translation correction-style A/B arm for a user.

        In a forced mode (``DT_CORRECTION_STYLE`` set to one of
        ``DT_CORRECTION_ARMS``) every user gets that arm — the QA/rollback lever
        that needs no code change. In ``'experiment'`` mode (or any unrecognized
        value, which fails safe to experiment) the arm is a deterministic 50/50
        split on a SHA-256 of the ``user_id``, so a given user is stably bucketed
        across sessions and the split is reproducible offline for analysis.

        Args:
            user_id: The authenticated user's id (uuid string).

        Returns:
            One of ``DT_CORRECTION_ARMS`` ('direct_metalinguistic' | 'flag_only').
        """
        mode = Config.DT_CORRECTION_STYLE
        if mode in Config.DT_CORRECTION_ARMS:
            return mode
        digest = hashlib.sha256(str(user_id).encode('utf-8')).digest()
        return Config.DT_CORRECTION_ARMS[digest[0] & 1]

    @staticmethod
    def get_language_id(code: str) -> int:
        """Map a two-letter language code to its numeric ID.

        Args:
            code: ISO 639-1 two-letter code (e.g. 'zh', 'en', 'ja'). Case-insensitive.

        Returns:
            Integer language ID, defaulting to 1 (Chinese) if code is not found.
        """
        return Config.LANGUAGE_CODE_TO_ID.get(code.lower(), 1)

    @classmethod
    def validate(cls) -> None:
        """Refuse to start the app if any required secret is missing.

        Called once from create_app() before Supabase clients are initialized,
        so a missing env var fails with a clear message instead of silently
        falling back to an insecure default.
        """
        required = {
            'SECRET_KEY': cls.SECRET_KEY,
            'SUPABASE_URL': cls.SUPABASE_URL,
            'SUPABASE_KEY': cls.SUPABASE_KEY,
            'SUPABASE_SERVICE_ROLE_KEY': cls.SUPABASE_SERVICE_ROLE_KEY,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise RuntimeError(
                "Missing required environment variables: "
                + ", ".join(missing)
                + ". Set them in .env or the deployment environment."
            )
