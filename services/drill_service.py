"""Recall drills: Chinese measure words and Japanese counters.

Both drills are a session RPC that deals items plus a submission that records
accuracy against a per-language sentinel test (ELO and a test_attempts row).
Submission goes through process_classifier_drill_submission for both: the RPC
is parameterised by test_id / test_type_id and has nothing classifier-specific.

Only the classifier drill tracks per-item mastery (there is no per-counter
mastery table); counter progress is carried by the sentinel test's ELO alone.

The classifier drill reads get_classifier_drill_session_v2 (TASK-998), which
stamps each item with the level to draw it at (1 Choose, 2 Type, 3 Reverse,
4 Fill in) from the learner's per-classifier mastery, the answer classifier,
the Reverse options and the cloze sentence. Where v2 is not installed the
service falls back to the original get_classifier_drill_session (no levels)
and still names the answer classifier, so answers keep reaching
update_classifier_mastery.
"""

import logging
import re
import time
from typing import Callable, Optional
from uuid import uuid4

from services.concurrency import run_parallel
from services.pinyin_format import format_pinyin
from services.supabase_factory import get_supabase_admin

logger = logging.getLogger(__name__)

ZH_LANGUAGE_ID = 1
JA_LANGUAGE_ID = 3

# The most answers one submission may record mastery for (the session route
# caps a batch at 40 items).
MAX_ITEM_RESULTS = 40

# How long to skip a session RPC the database reported missing before trying it again.
_MISSING_RPC_RETRY_SECONDS = 300

# A placeholder some imported classifiers carry instead of a meaning label.
_PLACEHOLDER_LABELS = {'(imported)', 'imported', ''}


def _clean_label(label: Optional[str]) -> Optional[str]:
    """The classifier's meaning label, or None for an import placeholder."""
    if label is None or label.strip().lower() in _PLACEHOLDER_LABELS:
        return None
    return label


# Characters that count a following measure word: numerals and demonstratives.
_COUNTING_CHARS = '一二三四五六七八九十两几这那每某半整多数0123456789０１２３４５６７８９'
_GLOSS_BLANK = '＿'


def _mask_gloss(gloss: Optional[str], answers: list) -> Optional[str]:
    """The noun's gloss with every accepted classifier that follows a numeral
    or demonstrative blanked ("地图是一张纸" -> "地图是一＿纸"): the Chinese
    definitions often count the noun with its own measure word, which gives
    the answer away on the Choose and Type levels."""
    if not gloss:
        return gloss
    for hanzi in sorted((h for h in answers if h), key=len, reverse=True):
        gloss = re.sub('([' + _COUNTING_CHARS + '])' + re.escape(hanzi),
                       lambda m: m.group(1) + _GLOSS_BLANK * len(hanzi), gloss)
    return gloss


def _attach_correct_pinyin(db, items: list[dict]) -> None:
    """Add ``correct_classifier_pinyin`` (parallel to correct_classifier_ids).

    The session RPC returns pinyin for the wrong options only, so the correct
    option was the one with no pinyin under it -- a giveaway. Best effort: on
    failure the field is empty and the player shows no pinyin on any option.
    """
    ids = sorted({cid for it in items for cid in (it.get('correct_classifier_ids') or [])})
    by_id: dict = {}
    if ids:
        try:
            rows = db.table('dim_classifiers').select('id, pinyin_display') \
                .in_('id', ids).execute().data or []
            by_id = {r['id']: format_pinyin(r.get('pinyin_display')) for r in rows}
        except Exception as e:
            logger.warning("classifier pinyin lookup failed: %s", e)
    for it in items:
        it['correct_classifier_pinyin'] = [by_id.get(cid, '') for cid in (it.get('correct_classifier_ids') or [])]


def _level(value) -> Optional[int]:
    """A drill level 1-4, or None when the RPC did not stamp one."""
    try:
        level = int(value)
    except (TypeError, ValueError):
        return None
    return min(4, max(1, level))


def _classifier_item(r: dict) -> dict:
    # Pronunciations are stored tone-marked, numbered ("bi3") or both
    # ("biàn dé (bian4 de2)"); the learner sees tone marks only.
    correct_ids = r.get('out_correct_classifier_ids') or []
    primary = r.get('out_classifier_id_primary')
    if primary is None and correct_ids:
        # v1 RPC: the first acceptable classifier is the one the Choose and
        # Type answers are judged on, so mastery is recorded against it.
        primary = correct_ids[0]
    level = _level(r.get('out_level'))
    cloze_blanked = r.get('out_cloze_blanked') or None
    reverse = [n for n in (r.get('out_reverse_noun_options') or []) if n]
    # Never stamp a level the item cannot be drawn at.
    if level == 4 and not cloze_blanked:
        level = 3
    if level == 3 and len(reverse) < 3:
        level = 2
    return {
        'pair_id':                 r.get('out_pair_id'),
        'noun_lemma':              r.get('out_noun_lemma'),
        'noun_sense_id':           r.get('out_noun_sense_id'),
        'noun_gloss':              _mask_gloss(r.get('out_noun_gloss'),
                                               r.get('out_correct_classifier_hanzi') or []),
        'noun_pronunciation':      format_pinyin(r.get('out_noun_pronunciation')),
        'correct_classifier_ids':  correct_ids,
        'correct_classifier_hanzi': r.get('out_correct_classifier_hanzi') or [],
        'distractor_ids':          r.get('out_distractor_ids') or [],
        'distractor_hanzi':        r.get('out_distractor_hanzi') or [],
        'distractor_pinyin':       [format_pinyin(p) for p in (r.get('out_distractor_pinyin') or [])],
        'semantic_label':          _clean_label(r.get('out_semantic_label')),
        'distractor_group_label':  r.get('out_distractor_group_label'),
        'difficulty_tier':         r.get('out_difficulty_tier'),
        'level':                   level,
        'mastery_level':           _level(r.get('out_mastery_level')),
        'classifier_id_primary':   primary,
        'reverse_noun_options':    reverse,
        'cloze_sentence':          r.get('out_cloze_sentence'),
        'cloze_blanked':           cloze_blanked,
    }


def _counter_item(r: dict) -> dict:
    # numeral_readings carries the euphonic changes (三本 is さんぼん, not
    # さんほん), which the Type mode shows the learner.
    return {
        'pair_id':                  r.get('out_pair_id'),
        'noun_lemma':               r.get('out_noun_lemma'),
        'noun_sense_id':            r.get('out_noun_sense_id'),
        'noun_gloss':               r.get('out_noun_gloss'),
        'noun_pronunciation':       r.get('out_noun_pronunciation'),
        'correct_counter_ids':      r.get('out_correct_counter_ids') or [],
        'correct_counter_text':     r.get('out_correct_counter_text') or [],
        'correct_counter_reading':  r.get('out_correct_counter_reading') or [],
        'distractor_ids':           r.get('out_distractor_ids') or [],
        'distractor_text':          r.get('out_distractor_text') or [],
        'distractor_reading':       r.get('out_distractor_reading') or [],
        'numeral_readings':         r.get('out_numeral_readings') or {},
        'semantic_label':           r.get('out_semantic_label'),
        'distractor_group_label':   r.get('out_distractor_group_label'),
        'difficulty_tier':          r.get('out_difficulty_tier'),
    }


def _is_missing_function(exc: Exception) -> bool:
    """Whether PostgREST / Postgres reported the called function as missing."""
    code = getattr(exc, 'code', None)
    text = str(exc)
    return (code in ('PGRST202', '42883')
            or 'PGRST202' in text or '42883' in text
            or 'Could not find the function' in text)


class DrillService:
    """One drill: its language, sentinel test, session RPC and item shape."""

    def __init__(self, *, name: str, language_id: int, sentinel_slug: str,
                 session_rpc: str, to_item: Callable[[dict], dict],
                 finish_items: Optional[Callable] = None,
                 mastery_rpc: Optional[str] = None,
                 fallback_session_rpc: Optional[str] = None,
                 mastery_batch_rpc: Optional[str] = None):
        self.name = name
        self.language_id = language_id
        self.sentinel_slug = sentinel_slug
        self.session_rpc = session_rpc
        self.to_item = to_item
        self.finish_items = finish_items
        self.mastery_rpc = mastery_rpc
        # One call for a whole round (migrations/classifier_mastery_batch.sql);
        # until that migration is applied the per-answer calls are used.
        self.mastery_batch_rpc = mastery_batch_rpc
        self._mastery_batch_missing = False
        self.fallback_session_rpc = fallback_session_rpc
        self._sentinel_test_id: Optional[str] = None
        self._session_rpc_missing_until = 0.0

    def _fetch_sentinel_test_id(self, language_id: int) -> Optional[str]:
        """Look up (and cache) the sentinel test UUID."""
        if language_id != self.language_id:
            return None
        if self._sentinel_test_id is None:
            resp = (
                get_supabase_admin().table('tests')
                .select('id')
                .eq('slug', self.sentinel_slug)
                .single()
                .execute()
            )
            if not resp.data:
                logger.error("%s sentinel test not found for language_id=%s slug=%s",
                             self.name, language_id, self.sentinel_slug)
                return None
            self._sentinel_test_id = resp.data['id']
        return self._sentinel_test_id

    def get_session(self, user_id: str, language_id: int, count: int = 20) -> list[dict]:
        """A batch of drill items, ready for JSON. Empty list on error."""
        db = get_supabase_admin()
        params = {
            'p_user_id': user_id,
            'p_language_id': language_id,
            'p_count': count,
        }
        rpc = self.session_rpc
        if self.fallback_session_rpc and time.monotonic() < self._session_rpc_missing_until:
            rpc = self.fallback_session_rpc
        try:
            rows = db.rpc(rpc, params).execute().data or []
        except Exception as e:
            if not (self.fallback_session_rpc and rpc == self.session_rpc and _is_missing_function(e)):
                logger.error("%s RPC failed: %s", rpc, e)
                return []
            logger.warning("%s is not installed; using %s", rpc, self.fallback_session_rpc)
            self._session_rpc_missing_until = time.monotonic() + _MISSING_RPC_RETRY_SECONDS
            try:
                rows = db.rpc(self.fallback_session_rpc, params).execute().data or []
            except Exception as e2:
                logger.error("%s RPC failed: %s", self.fallback_session_rpc, e2)
                return []

        items = [self.to_item(r) for r in rows]
        if self.finish_items:
            self.finish_items(db, items)
        return items

    def submit_session(
        self,
        user_id: str,
        language_id: int,
        test_type_id: int,
        correct_items: int,
        total_items: int,
        idempotency_key: Optional[str] = None,
        item_results: Optional[list[dict]] = None,
    ) -> Optional[dict]:
        """Persist a completed session and update ELO; None on hard failure.

        On a drill with a mastery RPC, each ``{classifier_id, is_correct}`` in
        ``item_results`` also updates the learner's per-item level and the
        result carries a ``mastery_updates`` list. Those updates are best
        effort: a failure does not fail the submission.
        """
        test_id = self._fetch_sentinel_test_id(language_id)
        if not test_id:
            logger.error("No sentinel test for language_id=%s", language_id)
            return None

        db = get_supabase_admin()
        try:
            result = db.rpc('process_classifier_drill_submission', {
                'p_user_id':         user_id,
                'p_test_id':         test_id,
                'p_language_id':     language_id,
                'p_test_type_id':    test_type_id,
                'p_correct_items':   int(correct_items),
                'p_total_items':     int(total_items),
                'p_was_free_test':   True,
                'p_idempotency_key': idempotency_key or str(uuid4()),
            }).execute().data or {}
        except Exception as e:
            # PostgREST surfaces a RAISE-with-JSON payload as an exception even
            # when the function succeeded.
            error_data = e.json() if hasattr(e, 'json') else (e.args[0] if e.args else {})
            if not (isinstance(error_data, dict) and error_data.get('success')):
                logger.error("%s submission failed: %s", self.name, error_data or e)
                return None
            result = error_data

        if self.mastery_rpc and isinstance(result, dict):
            # A replayed submission (same idempotency key) was counted the
            # first time: applying its answers again would double the
            # learner's attempts and could promote a level on its own.
            result['mastery_updates'] = [] if result.get('cached') else self._update_mastery(
                db, user_id, item_results or [], limit=int(total_items))
        return result

    def _update_mastery(self, db, user_id: str, item_results: list[dict],
                        limit: int = MAX_ITEM_RESULTS) -> list[dict]:
        """One update_classifier_mastery call per well-formed answer.

        At most ``limit`` answers count (the batch's item count, capped at
        MAX_ITEM_RESULTS); entries that are not ``{classifier_id: int,
        is_correct: bool}`` are skipped. A classifier's answers are applied
        one after another in answer order (each moves its EWMA and level);
        different classifiers' chains run concurrently, so a 20-item round
        costs about one chain of round trips instead of twenty. The updates
        come back in answer order; a failed call is logged and left out.
        """
        valid = [
            it for it in item_results
            if isinstance(it, dict)
            and isinstance(it.get('classifier_id'), int)
            and not isinstance(it.get('classifier_id'), bool)
            and 0 < it['classifier_id'] < 32768
        ][:max(0, min(limit, MAX_ITEM_RESULTS))]

        if not valid:
            return []
        batched = self._update_mastery_batch(db, user_id, valid)
        if batched is not None:
            return batched

        chains: dict[int, list[tuple[int, bool]]] = {}
        for pos, item in enumerate(valid):
            chains.setdefault(item['classifier_id'], []).append(
                (pos, item.get('is_correct') is True))

        def run_chain(cid: int, answers: list[tuple[int, bool]]):
            def call() -> list[tuple[int, dict]]:
                out = []
                for pos, is_correct in answers:
                    try:
                        resp = db.rpc(self.mastery_rpc, {
                            'p_user_id':       user_id,
                            'p_classifier_id': cid,
                            'p_is_correct':    is_correct,
                        }).execute()
                        if resp.data:
                            out.append((pos, resp.data))
                    except Exception as exc:
                        logger.warning("%s failed for cid=%s: %s", self.mastery_rpc, cid, exc)
                return out
            return call

        done = run_parallel(*(run_chain(cid, answers) for cid, answers in chains.items()))
        return [data for _, data in sorted((pair for chain in done for pair in chain),
                                           key=lambda pair: pair[0])]

    def _update_mastery_batch(self, db, user_id: str, valid: list[dict]) -> Optional[list[dict]]:
        """The whole round in one call, in answer order; None to use the
        per-answer calls (the batch function is not deployed).

        A round of 20 answers was 20 calls (efficiency review 2026-12-19).
        """
        if not self.mastery_batch_rpc or self._mastery_batch_missing:
            return None
        items = [{'classifier_id': it['classifier_id'], 'is_correct': it.get('is_correct') is True}
                 for it in valid]
        try:
            resp = db.rpc(self.mastery_batch_rpc, {
                'p_user_id': user_id, 'p_items': items,
            }).execute()
        except Exception as exc:
            text = str(exc)
            if 'PGRST202' in text or 'Could not find the function' in text:
                self._mastery_batch_missing = True
                logger.info('%s is not deployed; using %s per answer',
                            self.mastery_batch_rpc, self.mastery_rpc)
                return None
            # The batch may have been applied before the error reached us, so
            # it is not retried per answer (that could count answers twice);
            # like a failed per-answer call, the round's updates are left out.
            logger.warning('%s failed: %s', self.mastery_batch_rpc, exc)
            return []
        data = resp.data if isinstance(resp.data, list) else []
        return [d for d in data if d]


CLASSIFIER_DRILL = DrillService(
    name='classifier_drill',
    language_id=ZH_LANGUAGE_ID,
    sentinel_slug='__classifier_drill_zh',
    session_rpc='get_classifier_drill_session_v2',
    fallback_session_rpc='get_classifier_drill_session',
    to_item=_classifier_item,
    finish_items=_attach_correct_pinyin,
    mastery_rpc='update_classifier_mastery',
    mastery_batch_rpc='update_classifier_mastery_batch',
)

COUNTER_DRILL = DrillService(
    name='counter_drill',
    language_id=JA_LANGUAGE_ID,
    sentinel_slug='__counter_drill_ja',
    session_rpc='get_counter_drill_session',
    to_item=_counter_item,
)
