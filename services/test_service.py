# services/test_service.py
"""
Test Service - Centralized business logic for test operations.
Extracted from routes/tests.py to maintain separation of concerns.
"""

import copy
import json
import logging
import threading
import time
import traceback
import weakref
from datetime import date
from uuid import UUID

from services.day_boundary import (
    local_day_start_utc, plan_row, plan_timezone, plan_today_iso,
)
from typing import Optional, Dict, List, Any, Tuple

from config import Config
from services import request_cache
from services.concurrency import run_parallel
from services.supabase_factory import get_supabase, get_supabase_admin


def daily_load_row_key(user_id, language_id, load_date) -> tuple:
    """Request-cache key for today's daily_test_loads row (one per user/lang/day).

    Writers of that row inside a GET must call
    ``request_cache.invalidate('daily_load_row', str(user_id))``.
    """
    return ('daily_load_row', str(user_id), str(language_id), str(load_date))

# Re-export from dimension_service for backwards compatibility
from services.dimension_service import (
    DimensionService,
    LANGUAGE_ID_TO_NAME,
)

logger = logging.getLogger(__name__)


class StudyPlanRequired(Exception):
    """The learner has no study plan for this language, so there is no daily
    load to build. web/errors.py answers it with 409 STUDY_PLAN_REQUIRED."""


class DailyLoadUnavailable(Exception):
    """The learner has a plan, but today's load could not be built from it."""


class NoMatchingAttemptError(Exception):
    """daily-load/complete called for a test the user has not attempted today."""


# ============================================================================
# TEST LOOKUP AND STATIC CONTENT
# ============================================================================

def _is_uuid(value) -> bool:
    try:
        UUID(str(value))
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def find_active_test(db, identifier, columns: str) -> Optional[Dict]:
    """Active test by slug, then by id when ``identifier`` is a uuid."""
    res = db.table('tests').select(columns).eq('slug', identifier).eq('is_active', True).execute()
    if not res.data and _is_uuid(identifier):
        res = db.table('tests').select(columns).eq('id', identifier).eq('is_active', True).execute()
    return res.data[0] if res.data else None


def find_active_test_by_slug(db, slug, columns: str = 'id, language_id') -> Optional[Dict]:
    """The single active test with this slug (submit paths), or None.

    Not ``.single()``: that raises when no row matches, so an unknown slug
    answered 500 instead of the caller's 404 (TASK-1220).
    """
    rows = db.table('tests').select(columns).eq('slug', slug).eq('is_active', True) \
        .limit(1).execute().data
    return rows[0] if rows else None


class TTLCache:
    """Small thread-safe cache: entries expire after ``ttl`` seconds and the
    oldest entry is dropped beyond ``maxsize``. Values are deep-copied in and
    out, so callers may mutate what they get."""

    def __init__(self, maxsize: int, ttl: float):
        self.maxsize, self.ttl = maxsize, ttl
        self._lock = threading.Lock()
        self._data: Dict[Any, Tuple[float, Any]] = {}

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if hit[0] < time.monotonic():
                self._data.pop(key, None)
                return None
            value = hit[1]
        return copy.deepcopy(value)

    def put(self, key, value) -> None:
        value = copy.deepcopy(value)
        with self._lock:
            self._data.pop(key, None)
            while len(self._data) >= self.maxsize:
                self._data.pop(next(iter(self._data)))
            self._data[key] = (time.monotonic() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


#: Static content of a test as the test-open path reads it. Never holds
#: anything that depends on the caller. One cache per database client.
TEST_CONTENT_TTL_SECONDS = 120
TEST_CONTENT_MAX_ENTRIES = 128
_content_caches: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
_content_caches_lock = threading.Lock()

TEST_OPEN_COLUMNS = (
    'id, slug, title, language_id, topic_id, difficulty, style, tier, transcript, '
    'audio_url, audio_generated, is_custom, is_featured, total_attempts, '
    'vocab_token_map, pinyin_payload, pitch_payload, furigana_payload, '
    'dim_languages(language_code, language_name)'
)
# TASK-882 / S14: the answer key (`answer`) and `answer_explanation` are
# deliberately NOT selected -- grading is server-side and both come back only
# in the submit response.
TEST_OPEN_QUESTION_COLUMNS = (
    'id, question_id, question_text, question_type_id, choices, '
    'points, audio_url'
)
TEST_OPEN_SENSE_COLUMNS = (
    'id, vocab_id, definition, pronunciation, sense_rank, definition_level, '
    'dim_vocabulary(lemma, part_of_speech, language_id)'
)


def _content_cache(db) -> Optional[TTLCache]:
    try:
        with _content_caches_lock:
            cache = _content_caches.get(db)
            if cache is None:
                cache = TTLCache(TEST_CONTENT_MAX_ENTRIES, TEST_CONTENT_TTL_SECONDS)
                _content_caches[db] = cache
            return cache
    except TypeError:  # a client that cannot be weakly referenced: no caching
        return None


def _load_test_questions(db, test_id) -> List[Dict]:
    # Ordered by question_id ("<slug>-qN", written in creation order) rather
    # than left unordered: the furigana payload is POSITIONAL — the page reads
    # furiganaPayload.questions[index] against this array's order — so an
    # unspecified row order lets readings drift onto the wrong question.
    return db.table('questions').select(TEST_OPEN_QUESTION_COLUMNS) \
        .eq('test_id', test_id).order('question_id').execute().data


def _load_test_sense_rows(db, token_map) -> List[Dict]:
    sense_ids = list(set(s for _, s in (token_map or []) if s))
    if not sense_ids:
        return []
    return db.table('dim_word_senses').select(TEST_OPEN_SENSE_COLUMNS) \
        .in_('id', sense_ids).execute().data or []


def get_test_content(db, identifier, also: Tuple = ()) -> Optional[Tuple]:
    """Static content for opening a test: ``(content, extras)`` or None.

    ``content`` is ``{'test': row, 'questions': rows, 'senses': rows}`` (the
    dim_word_senses rows behind the token map), cached in-process for
    TEST_CONTENT_TTL_SECONDS. ``also`` are callables taking the test row that
    return per-request data (ratings, per-user reads); they are never cached
    and run concurrently with whatever content still has to be read. Their
    results come back as ``extras``, in order. They run outside the request
    context.
    """
    cache = _content_cache(db)
    key = ('open', str(identifier))
    content = cache.get(key) if cache else None
    if content is not None:
        test = content['test']
        return content, run_parallel(*[(lambda f=f: f(test)) for f in also])

    test = find_active_test(db, identifier, TEST_OPEN_COLUMNS)
    if not test:
        return None
    results = run_parallel(
        lambda: _load_test_questions(db, test['id']),
        lambda: _load_test_sense_rows(db, test.get('vocab_token_map')),
        *[(lambda f=f: f(test)) for f in also],
    )
    content = {'test': test, 'questions': results[0], 'senses': results[1]}
    if cache:
        cache.put(key, content)
    return content, results[2:]


def list_tests_with_ratings(db, language_id=None, difficulty=None, limit=50) -> List[Dict]:
    """Active tests with their per-skill ELO ratings (catalogue list)."""
    query = db.table('tests').select(
        'id, slug, title, language_id, topic_id, difficulty, style, tier, '
        'audio_url, audio_generated, is_custom, is_featured, total_attempts'
    ).eq('is_active', True)

    if language_id:
        query = query.eq('language_id', language_id)
    if difficulty:
        query = query.eq('difficulty', int(difficulty))

    tests_result = query.limit(limit).execute()

    test_ids = [test['id'] for test in tests_result.data]

    ratings_by_test = {}
    if test_ids:
        ratings_result = db.table('test_skill_ratings').select(
            'test_id, test_type_id, elo_rating, total_attempts, dim_test_types(type_code)'
        ).in_('test_id', test_ids).execute()

        for rating in ratings_result.data:
            test_id = rating['test_id']
            type_code = rating.get('dim_test_types', {}).get('type_code', 'unknown')
            if test_id not in ratings_by_test:
                ratings_by_test[test_id] = {}
            ratings_by_test[test_id][type_code] = {
                'elo_rating': rating['elo_rating'],
                'total_attempts': rating['total_attempts']
            }

    tests_with_ratings = []
    for test in tests_result.data:
        test_ratings = ratings_by_test.get(test['id'], {})
        test_with_ratings = {
            **test,
            'listening_rating': test_ratings.get('listening', {}).get('elo_rating', Config.DEFAULT_ELO_RATING),
            'reading_rating': test_ratings.get('reading', {}).get('elo_rating', Config.DEFAULT_ELO_RATING),
            'dictation_rating': test_ratings.get('dictation', {}).get('elo_rating', Config.DEFAULT_ELO_RATING),
            'skill_ratings': test_ratings
        }
        tests_with_ratings.append(test_with_ratings)
    return tests_with_ratings


def get_test_skill_ratings(db, test_id) -> Dict[str, Dict]:
    """{type_code: {elo_rating, total_attempts}} for one test."""
    rows = db.table('test_skill_ratings').select(
        'test_type_id, elo_rating, total_attempts, dim_test_types(type_code)'
    ).eq('test_id', test_id).execute().data
    return {
        rating.get('dim_test_types', {}).get('type_code', 'unknown'): {
            'elo_rating': rating['elo_rating'],
            'total_attempts': rating['total_attempts'],
        }
        for rating in rows
    }


# ============================================================================
# TEST SERVICE
# ============================================================================

class TestService:
    """
    Centralized service for test operations.
    Handles CRUD, generation support, and attempt recording.
    """

    def __init__(self, supabase_client=None, supabase_admin=None):
        """
        Initialize TestService.

        Args:
            supabase_client: Anon client (RLS-protected)
            supabase_admin: Service role client (bypasses RLS)
        """
        self._client = supabase_client
        self._admin = supabase_admin

    @property
    def client(self):
        """Get the anon Supabase client."""
        if self._client is None:
            self._client = get_supabase()
        return self._client

    @property
    def admin(self):
        """Get the admin Supabase client."""
        if self._admin is None:
            self._admin = get_supabase_admin()
        return self._admin

    # -------------------------------------------------------------------------
    # TEST RETRIEVAL
    # -------------------------------------------------------------------------

    def get_test_by_slug(self, slug: str) -> Optional[Dict]:
        """
        Get a single test by slug with its questions.

        Returns formatted test data ready for the frontend. The answer key is
        never included (TASK-882 / S14); it is returned only by the submit
        endpoint. Reads use the service-role client so the `questions` /
        `tests` RLS policies can be tightened.
        """
        if not self.admin or not slug:
            return None

        try:
            # Fetch test
            # Active tests only: this is served without login. Explicit
            # columns: `tests` also carries the passage embedding and the
            # token/pinyin/pitch payloads, none of which this shape uses.
            t_res = self.admin.table('tests').select(
                'id, slug, title, language_id, difficulty, transcript, created_at'
            ).eq('slug', slug).eq('is_active', True).limit(1).execute()
            if not t_res.data:
                return None

            t = t_res.data[0]

            # Fetch questions. Ordered by question_id ("<slug>-qN", written in
            # creation order) to match the positional furigana payload — see the
            # equivalent fetch in routes/tests.py.
            q_res = self.admin.table('questions')\
                .select('id, question_text, choices')\
                .eq('test_id', t['id'])\
                .order('question_id')\
                .execute()

            q_rows = q_res.data or []

            # Parse questions
            questions = []
            for q in q_rows:
                questions.append({
                    'id': q['id'],
                    'question': q['question_text'],
                    'choices': self._parse_choices(q.get('choices')),
                })

            # Format response
            difficulty_value = t.get('difficulty', 1)
            try:
                difficulty_value = int(difficulty_value)
            except (ValueError, TypeError):
                difficulty_value = 1

            language_id = t.get('language_id')
            language_name = LANGUAGE_ID_TO_NAME.get(language_id, 'unknown')

            return {
                'id': t['id'],
                'slug': t['slug'],
                'language_id': language_id,
                'language': language_name,
                'topic': t.get('topic') or '',
                'title': t.get('title') or t.get('topic') or f"{language_name.capitalize()} Test (Level {difficulty_value})",
                'difficulty': difficulty_value,
                'transcript': t.get('transcript') or '',
                'questions': questions,
                'created_at': t.get('created_at'),
            }

        except Exception as e:
            logger.error(f"Error fetching test by slug: {e}")
            logger.error(traceback.format_exc())
            return None

    def _parse_choices(self, raw) -> List[str]:
        """Parse choices from various formats."""
        if isinstance(raw, list):
            return raw
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, list) else [raw]
            except json.JSONDecodeError:
                return [raw]
        return []

    # -------------------------------------------------------------------------
    # TEST ATTEMPTS
    # -------------------------------------------------------------------------

    def record_attempt(self, user_id: str, test_id: int, responses: List[Dict],
                       test_mode: str, time_taken: int = None) -> Dict:
        """
        Record a user's test attempt and individual responses.

        Args:
            user_id: The user taking the test
            test_id: The test being taken
            responses: List of {question_id, selected_answer, is_correct}
            test_mode: The test mode (reading, listening, dictation)
            time_taken: Time taken in seconds

        Returns:
            Dict with attempt_id, score, total_questions, percentage
        """
        if not self.admin:
            raise Exception("Supabase client not initialized")

        try:
            total_questions = len(responses)
            correct_count = sum(1 for r in responses if r['is_correct'])

            # Default ELO values (will be calculated by RPC)
            user_elo_before = 1200
            user_elo_after = 1200

            attempt_record = {
                'user_id': user_id,
                'test_id': test_id,
                'score': correct_count,
                'total_questions': total_questions,
                'test_mode': test_mode,
                'time_taken_seconds': time_taken,
                'user_elo_before': user_elo_before,
                'user_elo_after': user_elo_after
            }

            attempt_result = self.admin.table('test_attempts').insert(attempt_record).execute()
            attempt_id = attempt_result.data[0]['id']

            # Insert individual responses
            responses_to_insert = []
            for response in responses:
                responses_to_insert.append({
                    'attempt_id': attempt_id,
                    'question_id': response['question_id'],
                    'selected_answer': response['selected_answer'],
                    'is_correct': response['is_correct'],
                    'response_time_ms': response.get('response_time_ms')
                })

            if responses_to_insert:
                self.admin.table('attempt_responses').insert(responses_to_insert).execute()

            return {
                'attempt_id': attempt_id,
                'score': correct_count,
                'total_questions': total_questions,
                'percentage': (correct_count / total_questions) * 100 if total_questions > 0 else 0
            }

        except Exception as e:
            logger.error(f"Error recording test attempt: {e}")
            raise

    # -------------------------------------------------------------------------
    # DAILY TEST LOAD
    # -------------------------------------------------------------------------

    def get_or_create_daily_load(self, user_id: str, language_id: int, also: Tuple = ()) -> Dict:
        """
        Today's daily test load, built from the learner's study plan on first use.

        An existing daily_test_loads row for today is served as it is. Otherwise
        build_daily_session (Tier C resolver — see [[features/study-plans.tech]])
        writes the row, which is read back and enriched.

        Returns dict with load_date, tests (enriched), and progress. ``also``
        are callables run beside the read of the tests' details, once the row
        exists; their results are discarded (they fill the request cache).

        Raises StudyPlanRequired when the learner has no user_study_plans row
        for the language, and DailyLoadUnavailable when the plan's day cannot
        be built.
        """
        if plan_row(self.admin, user_id, language_id) is None:
            raise StudyPlanRequired(f'no study plan for language {language_id}')

        # ADR-022 / TASK-716: "today" is the learner's LOCAL date, resolved
        # through user_study_plans.timezone by the one shared helper that
        # routes/study_session.py also calls. Unset / invalid zones fail safe
        # to UTC inside the helper, so this never raises.
        today = plan_today_iso(self.admin, user_id, language_id)

        # Check if today's load already exists. This short-circuit is also the
        # timezone-change policy (ADR-022): if a learner edits their timezone
        # so the local date moves BACKWARDS onto a date that already has a row,
        # we serve that row verbatim and never re-invoke the resolver — so
        # TASK-705's same-day-safe path is not exercised and no progress can be
        # disturbed. A forward move simply starts a new date.
        existing = self._today_load_row(user_id, language_id, today)
        if existing is None:
            self._build_daily_load(user_id, language_id, date.fromisoformat(today))
            existing = self._today_load_row(user_id, language_id, today)
            if existing is None:
                raise DailyLoadUnavailable('build_daily_session saved no daily load')

        # GET /api/study-session reads this same row again for its targets
        # and completed blocks; hand it over (latency 2026-11, ADR-043 B).
        request_cache.put(daily_load_row_key(user_id, language_id, today), existing)
        return run_parallel(lambda: self._enrich_daily_load(existing), *also)[0]

    def _today_load_row(self, user_id: str, language_id: int, today: str) -> Optional[Dict]:
        rows = self.admin.table('daily_test_loads')\
            .select('*')\
            .eq('user_id', user_id)\
            .eq('language_id', language_id)\
            .eq('load_date', today)\
            .execute().data
        return rows[0] if rows else None

    def _build_daily_load(self, user_id: str, language_id: int, local_today: date) -> None:
        """Run build_daily_session for ``local_today``; it upserts
        daily_test_loads and daily_test_load_items."""
        from services.study_plan_service import StudyPlanService, _monday_of
        svc = StudyPlanService(db=self.admin)
        # Pass the SAME local date the row lookup used (ADR-022). Letting the
        # wrapper default to date.today() would reintroduce a second,
        # server-local derivation of "today".
        result = svc.build_daily_session(user_id, language_id, local_today)

        # E_NOWEEK: no weekly_plan_states row exists for the target week (a
        # freshly-created plan, or the Sunday pacer has not seeded it yet).
        # Compute the week once, then retry the resolver. This only fires on
        # the absent-week code, never on a normal request.
        if result.get('code') == 'E_NOWEEK':
            try:
                week_start = date.fromisoformat(result.get('week_start') or '')
            except (TypeError, ValueError):
                week_start = _monday_of(local_today)
            logger.info(
                'build_daily_session E_NOWEEK for user=%s lang=%s; '
                'computing weekly plan for week=%s and retrying',
                user_id, language_id, week_start,
            )
            svc.compute_weekly_plan(user_id, language_id, week_start)
            result = svc.build_daily_session(user_id, language_id, local_today)

        if 'error' in result:
            raise DailyLoadUnavailable(f'build_daily_session declined: {result}')
        self._log_hydration_shortfalls(user_id, language_id, result)

    @staticmethod
    def _log_hydration_shortfalls(user_id: str, language_id: int, resolver_result: Dict) -> None:
        """Emit a WARNING per skill where build_daily_session budgeted more test
        slots than it could hydrate (TASK-702).

        The resolver reports per-skill ``requested_counts`` (budgeted),
        ``hydrated_counts`` (never-attempted / primary fill only) and
        ``replay_counts`` (exhausted-pool fallback fill) in its return jsonb.
        ``hydrated < requested`` means the never-attempted pool ran dry — the F3
        failure class that silently dropped pinyin / pitch_accent /
        classifier_drill slots in production. We WARN on that regardless of
        whether replay covered the gap: replay is a band-aid, and a slot that
        can only be filled by replaying old tests still signals a content
        shortfall worth acting on. The message records how the gap resolved
        (replay-covered vs slots dropped). Best-effort: never raise into the
        daily-load path.
        """
        try:
            requested = resolver_result.get('requested_counts') or {}
            hydrated = resolver_result.get('hydrated_counts') or {}
            replay = resolver_result.get('replay_counts') or {}
            for skill, req in requested.items():
                got = hydrated.get(skill, 0)
                if got >= req:
                    continue
                covered = replay.get(skill, 0)
                dropped = req - got - covered
                if dropped > 0:
                    resolution = (
                        'replay covered %s, %s slot(s) DROPPED' % (covered, dropped)
                    )
                else:
                    resolution = 'replay covered the %s-slot gap' % (req - got)
                logger.warning(
                    'build_daily_session hydration shortfall for user=%s '
                    'lang=%s skill=%s: requested=%s hydrated=%s '
                    '(never-attempted pool exhausted; %s)',
                    user_id, language_id, skill, req, got, resolution,
                )
        except Exception as e:  # pragma: no cover - pure observability
            logger.debug('shortfall logging skipped: %s', e)

    @staticmethod
    def _normalize_load_item(item):
        """Coerce one test_ids element to the canonical dict shape.

        Elements are dicts {test_id, test_type, slot_type, ...} from
        build_daily_session (phase13_build_daily_session_test_objs.sql).
        Defensively tolerate its pre-fix output (bare UUID strings) so an old
        cached row never 500s enrichment; bare strings lose the per-slot mode, so we
        default test_type='listening' / slot_type='new'.
        """
        if isinstance(item, str):
            return {'test_id': item, 'test_type': 'listening', 'slot_type': 'new'}
        return item

    def _enrich_daily_load(self, cached_record: Dict) -> Dict:
        """
        Take a raw daily_test_loads row and enrich with full test details.
        """
        test_ids_list = [
            self._normalize_load_item(i)
            for i in (cached_record.get('test_ids', []) or [])
        ]
        completed = cached_record.get('completed_test_ids', []) or []

        if not test_ids_list:
            return {
                'load_date': cached_record.get('load_date'),
                'tests': [],
                'progress': {'completed': 0, 'total': 0}
            }

        # Fetch full test details and their ELO ratings in ONE round trip
        # (embedded resource; latency 2026-11, ADR-043 B).
        ids = [item['test_id'] for item in test_ids_list]
        tests_map: Dict[str, Dict] = {}
        ratings_map: Dict[str, Dict] = {}
        tests_result = self.admin.table('tests').select(
            'id, slug, title, language_id, difficulty, style, tier, '
            'audio_url, audio_generated, is_custom, total_attempts, '
            'test_skill_ratings(test_type_id, elo_rating, dim_test_types(type_code))'
        ).in_('id', ids).execute()
        for t in (tests_result.data or []):
            ratings = t.pop('test_skill_ratings', None) or []
            tests_map[t['id']] = t
            for rating in ratings:
                type_code = (rating.get('dim_test_types') or {}).get('type_code', 'unknown')
                ratings_map.setdefault(t['id'], {})[type_code] = rating['elo_rating']

        enriched_tests = []
        for item in test_ids_list:
            test_id = item['test_id']
            test_detail = tests_map.get(test_id)
            if not test_detail:
                continue  # Skip if test was deactivated

            test_type = item.get('test_type', 'listening')
            test_ratings = ratings_map.get(test_id, {})
            elo_rating = test_ratings.get(test_type, Config.DEFAULT_ELO_RATING)

            enriched_tests.append({
                **test_detail,
                'slot_type': item['slot_type'],
                'test_type': test_type,
                'elo_rating': elo_rating,
                'original_percentage': item.get('original_percentage'),
                'is_completed': test_id in completed
            })

        return {
            'load_date': cached_record.get('load_date'),
            'tests': enriched_tests,
            'progress': {
                'completed': len(completed),
                'total': len(test_ids_list)
            }
        }

    def mark_daily_test_complete(self, user_id: str, language_id: int, test_id: str) -> Dict:
        """Mark a specific test as completed in today's daily load."""
        # Same local-date derivation as get_or_create_daily_load (ADR-022) —
        # if these two diverged, a learner could complete a slot against a row
        # that the GET never showed them.
        today = plan_today_iso(self.admin, user_id, language_id)

        # TASK-882 / S15: a slot is completed only if the caller really has a
        # test_attempts row for this test since the start of their local day.
        # Without this any user could mark any test complete via the API.
        day_start = local_day_start_utc(plan_timezone(self.admin, user_id, language_id))
        attempt = self.admin.table('test_attempts')\
            .select('id')\
            .eq('user_id', user_id)\
            .eq('test_id', test_id)\
            .gte('created_at', day_start.isoformat())\
            .limit(1)\
            .execute()
        if not attempt.data:
            raise NoMatchingAttemptError("No attempt recorded today for this test")

        record = self.admin.table('daily_test_loads')\
            .select('id, completed_test_ids, test_ids')\
            .eq('user_id', user_id)\
            .eq('language_id', language_id)\
            .eq('load_date', today)\
            .single()\
            .execute()

        if not record.data:
            raise Exception("No daily load found for today")

        completed = record.data.get('completed_test_ids', []) or []
        if test_id not in completed:
            completed.append(test_id)

        self.admin.table('daily_test_loads')\
            .update({'completed_test_ids': completed})\
            .eq('id', record.data['id'])\
            .execute()

        total = len(record.data.get('test_ids', []))
        return {
            'completed': len(completed),
            'total': total,
            'all_complete': len(completed) >= total
        }

    def mark_daily_slot_complete_on_submit(self, user_id: str, language_id: int,
                                           test_id: str) -> bool:
        """Mark today's daily-load slot complete as soon as a test is submitted.

        Called by the submit routes right after the submission RPC recorded the
        attempt, so no attempt check is needed here. Before this, a slot was
        only marked complete when the learner pressed "Next" on the results
        card; closing the page there left the slot open, the session served the
        same test again and a re-submit was scored again.

        Only tests that are in today's load are marked; a test taken from
        Browse Tests that is not in the load changes nothing. Idempotent: the
        client's later POST to /daily-load/complete finds it already done.

        Returns True when the slot is (now) complete, False when there is no
        load today or the test is not in it.
        """
        today = plan_today_iso(self.admin, user_id, language_id)
        rows = self.admin.table('daily_test_loads')\
            .select('id, test_ids, completed_test_ids')\
            .eq('user_id', user_id)\
            .eq('language_id', language_id)\
            .eq('load_date', today)\
            .limit(1)\
            .execute().data or []
        if not rows:
            return False
        row = rows[0]
        # test_ids holds slot objects ({test_id, slot_type, test_type}) from
        # the Study Plan resolver, plain ids in old rows.
        scheduled = {str(t.get('test_id') if isinstance(t, dict) else t)
                     for t in (row.get('test_ids') or [])}
        if str(test_id) not in scheduled:
            return False
        completed = list(row.get('completed_test_ids') or [])
        if str(test_id) in {str(t) for t in completed}:
            return True
        completed.append(test_id)
        self.admin.table('daily_test_loads')\
            .update({'completed_test_ids': completed})\
            .eq('id', row['id'])\
            .execute()
        request_cache.invalidate('daily_load_row', str(user_id))
        return True

    def get_user_elo_summary(self, user_id: str) -> Dict[str, Any]:
        """Aggregate ELO ratings across all languages and skills for a user.

        Returns a dict keyed by language code, each containing skill ratings.
        """
        skill_stats = self._skill_attempt_stats(user_id)
        if not skill_stats:
            return {}

        # Build language lookup (Config -> DimensionService override)
        lang_map: Dict[int, Dict] = {}
        for lid, data in Config.LANGUAGES.items():
            lang_map[lid] = {
                'code': data.get('code', f'lang_{lid}'),
                'name': data.get('display', f'Language {lid}'),
            }
        for lang in DimensionService.get_all_languages():
            lang_id = lang.get('id')
            if lang_id is not None:
                lang_map[int(lang_id)] = {
                    'code': lang.get('language_code', f'lang_{lang_id}'),
                    'name': lang.get('language_name', f'Language {lang_id}'),
                    'native_name': lang.get('native_name') or lang.get('language_name', f'Language {lang_id}'),
                }

        # Build test-type lookup with static fallbacks
        type_map: Dict[int, Dict] = {
            1: {'code': 'listening', 'name': 'Listening'},
            2: {'code': 'reading', 'name': 'Reading'},
            3: {'code': 'dictation', 'name': 'Dictation'},
        }
        for tt in DimensionService.get_all_test_types():
            tt_id = tt.get('id')
            if tt_id is not None:
                type_map[int(tt_id)] = {
                    'code': tt.get('type_code', f'type_{tt_id}'),
                    'name': tt.get('type_name', f'Type {tt_id}'),
                }

        # Build structured response
        ratings: Dict[str, Any] = {}
        for (language_id, test_type_id), stats in skill_stats.items():
            lang_id_int = int(language_id) if language_id is not None else None
            type_id_int = int(test_type_id) if test_type_id is not None else None

            lang_info = lang_map.get(lang_id_int, {
                'code': str(language_id), 'name': f'Language {language_id}',
            })
            type_info = type_map.get(type_id_int, {
                'code': str(test_type_id), 'name': f'Type {test_type_id}',
            })

            language_code = lang_info['code']
            if language_code not in ratings:
                ratings[language_code] = {
                    'language_name': lang_info['name'],
                    'native_name': lang_info.get('native_name', lang_info['name']),
                    'language_id': language_id,
                    'skills': {},
                }

            ratings[language_code]['skills'][type_info['code']] = {
                'elo_rating': stats['elo_rating'],
                'tests_taken': stats['tests_taken'],
                'last_test_date': stats['last_test_date'],
                'volatility': Config.DEFAULT_VOLATILITY,
                'skill_name': type_info['name'],
                'test_type_id': test_type_id,
            }

        return ratings

    def _skill_attempt_stats(self, user_id: str) -> Dict[tuple, Dict]:
        """{(language_id, test_type_id): {elo_rating, last_test_date,
        tests_taken}} from test_attempts, most recently attempted skill first.

        Reads one row and an exact count per skill the user has a rating row
        for, instead of the whole attempt history. A total-count check proves
        no attempt was missed (a skill without a rating row, a NULL key);
        if it does not add up, or any read fails, the full history is read
        as before.
        """
        try:
            pairs = self.admin.table('user_skill_ratings') \
                .select('language_id, test_type_id') \
                .eq('user_id', user_id) \
                .execute().data or []
            keys = list(dict.fromkeys((p['language_id'], p['test_type_id']) for p in pairs))
            if keys and len(keys) <= self._MAX_SKILL_READS:
                def latest(key):
                    return self.admin.table('test_attempts') \
                        .select('user_elo_after, created_at', count='exact') \
                        .eq('user_id', user_id) \
                        .eq('language_id', key[0]) \
                        .eq('test_type_id', key[1]) \
                        .order('created_at', desc=True) \
                        .limit(1) \
                        .execute()

                total, *per_skill = run_parallel(
                    lambda: self.admin.table('test_attempts')
                    .select('id', count='exact', head=True)
                    .eq('user_id', user_id).execute(),
                    *[(lambda k=k: latest(k)) for k in keys],
                )
                found = []
                counted = 0
                for key, res in zip(keys, per_skill):
                    if not res.data:
                        continue
                    if not isinstance(res.count, int):
                        raise ValueError('no exact count returned')
                    counted += res.count
                    found.append((key, {
                        'elo_rating': res.data[0]['user_elo_after'],
                        'last_test_date': res.data[0]['created_at'],
                        'tests_taken': res.count,
                    }))
                if isinstance(total.count, int) and counted == total.count:
                    found.sort(key=lambda kv: kv[1]['last_test_date'] or '', reverse=True)
                    return dict(found)
        except Exception as e:
            logger.info("per-skill attempt stats unavailable, reading full history: %s", e)

        attempts_result = self.admin.table('test_attempts') \
            .select('language_id, test_type_id, user_elo_after, created_at') \
            .eq('user_id', user_id) \
            .order('created_at', desc=True) \
            .execute()

        # Keep only the most recent attempt per (language, test_type)
        skill_stats: Dict[tuple, Dict] = {}
        for attempt in attempts_result.data or []:
            key = (attempt['language_id'], attempt['test_type_id'])
            if key not in skill_stats:
                skill_stats[key] = {
                    'elo_rating': attempt['user_elo_after'],
                    'last_test_date': attempt['created_at'],
                    'tests_taken': 1,
                }
            else:
                skill_stats[key]['tests_taken'] += 1
        return skill_stats

    _MAX_SKILL_READS = 14

    # -------------------------------------------------------------------------
    # DICTATION WITHHOLDING
    # -------------------------------------------------------------------------

    def has_pending_dictation_slot(self, user_id: str, language_id: int, test_id: str) -> bool:
        """True when today's daily load schedules this test as dictation and
        the slot is not completed yet. A failed read counts as not pending."""
        try:
            today = plan_today_iso(self.admin, user_id, language_id)
            rows = self.admin.table('daily_test_loads')\
                .select('test_ids, completed_test_ids')\
                .eq('user_id', user_id)\
                .eq('language_id', language_id)\
                .eq('load_date', today)\
                .limit(1)\
                .execute().data or []
        except Exception as e:
            logger.warning("dictation slot check failed for test %s: %s", test_id, e)
            return False
        if not rows:
            return False
        completed = {str(t) for t in (rows[0].get('completed_test_ids') or [])}
        if str(test_id) in completed:
            return False
        return any(
            isinstance(t, dict) and str(t.get('test_id')) == str(test_id)
            and t.get('test_type') == 'dictation'
            for t in (rows[0].get('test_ids') or [])
        )


# ============================================================================
# SINGLETON INSTANCE
# ============================================================================

_test_service_instance: TestService = None


def get_test_service() -> TestService:
    """Get the singleton TestService instance."""
    global _test_service_instance
    if _test_service_instance is None:
        _test_service_instance = TestService()
    return _test_service_instance
