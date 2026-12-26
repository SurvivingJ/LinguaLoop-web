# services/vocabulary_ladder/ladder_service.py
"""
Ladder Service — Vocabulary ladder progression engine.

Thin Python wrapper around Supabase RPCs that handle all progression
logic atomically in PostgreSQL:
  - ladder_record_attempt: family BKT, momentum bands, ring advancement
  - ladder_pass_gate: threshold gate pass/fail
  - ladder_graduate: stress test → mastery → FSRS initialization

Session building is handled by the merged Practice Engine
(the get_practice_session RPC, via services.practice_session_service).

This class provides:
  - record_attempt(): one-liner RPC call
  - init_ladder(): initialize user_word_ladder for a new word
  - assemble_gate(): build a gate battery from exercises
  - assemble_stress_test(): build a stress test battery
  - pass_gate() / graduate(): thin RPC wrappers
"""

import logging
from datetime import datetime, timezone

from services.concurrency import run_parallel
from services.exercise_content import store
from services.supabase_factory import get_supabase_admin
from services.vocabulary_ladder.config import (
    LADDER_LEVELS, GATES, STRESS_TEST,
    bkt_to_starting_level, compute_active_levels,
    get_levels_for_family,
)

logger = logging.getLogger(__name__)


def active_levels_for_senses(db, sense_ids: list[int], language_id: int) -> dict[int, list[int]]:
    """{sense_id: active ladder levels of its word}, for every id asked for.

    Every writer of ``user_word_ladder`` sets ``active_levels`` from here; the
    column's default is all nine levels, which is wrong for zh and ja. A word
    that cannot be read counts as unclassified. Proper nouns get ``[]``.

    A skill family the word has no exercise for is left out: it could never be
    practised, so the word would stop at that ring for ever (TASK-1372). A word
    without any ladder exercise keeps its full levels until some are made.
    """
    classes, have = run_parallel(
        lambda: _semantic_classes(db, sense_ids),
        lambda: _families_with_exercises(db, sense_ids),
    )
    return {
        sid: [lv for lv in compute_active_levels(classes.get(sid), language_id)
              if not have.get(sid) or LADDER_LEVELS[lv]['family'] in have[sid]]
        for sid in sense_ids}


def _semantic_classes(db, sense_ids: list[int]) -> dict:
    """{sense_id: its word's semantic class}. A failed read gives {}."""
    try:
        resp = (
            db.table('dim_word_senses')
            .select('id, dim_vocabulary(semantic_class)')
            .in_('id', sense_ids)
            .execute()
        )
        return {row['id']: (row.get('dim_vocabulary') or {}).get('semantic_class')
                for row in (resp.data or [])}
    except Exception as e:
        logger.warning("semantic class read failed for %d senses: %s", len(sense_ids), e)
        return {}


def _families_with_exercises(db, sense_ids: list[int]) -> dict[int, set[str]]:
    """{sense_id: families with an active ladder exercise}. A failed read gives {}."""
    have: dict[int, set[str]] = {}
    try:
        for i in range(0, len(sense_ids), 50):      # 50 x ~15 rows: under the 1000-row cap
            resp = (
                db.table('exercises')
                .select('word_sense_id, ladder_level')
                .in_('word_sense_id', sense_ids[i:i + 50])
                .eq('is_active', True)
                .in_('ladder_level', list(LADDER_LEVELS))
                .execute()
            )
            for row in (resp.data or []):
                have.setdefault(row['word_sense_id'], set()).add(LADDER_LEVELS[row['ladder_level']]['family'])
    except Exception as e:
        logger.warning("exercise level read failed for %d senses: %s", len(sense_ids), e)
        return {}
    return have


class LadderService:
    """Manages vocabulary ladder progression for users."""

    def __init__(self, db=None):
        self.db = db or get_supabase_admin()

    # ------------------------------------------------------------------
    # Attempt recording (atomic RPC)
    # ------------------------------------------------------------------

    def record_attempt(
        self,
        user_id: str,
        sense_id: int,
        exercise_id: str,
        is_correct: bool,
        is_first_attempt: bool,
        time_taken_ms: int | None = None,
        language_id: int | None = None,
        exercise_type: str | None = None,
        ladder_level: int | None = None,
        exercise_context: str = 'standard',
    ) -> dict:
        """Record an exercise attempt via the ladder_record_attempt RPC.

        All progression logic (family BKT, momentum band scheduling,
        ring advancement, lapse handling) is handled atomically in SQL.

        Returns dict with keys: is_correct, family, family_confidence,
        p_known_overall, current_ring, word_state, review_due_at,
        requeue, gate_pending, stress_test_ready, bkt_p_known, is_lapse.
        """
        try:
            resp = self.db.rpc('ladder_record_attempt', {
                'p_user_id': user_id,
                'p_sense_id': sense_id,
                'p_exercise_id': exercise_id,
                'p_is_correct': is_correct,
                'p_is_first_attempt': is_first_attempt,
                'p_time_taken_ms': time_taken_ms,
                'p_language_id': language_id,
                'p_exercise_type': exercise_type,
                'p_ladder_level': ladder_level,
                'p_exercise_context': exercise_context,
            }).execute()
            return resp.data if resp.data else {}
        except Exception as e:
            logger.error("ladder_record_attempt failed: user=%s sense=%s: %s",
                         user_id, sense_id, e)
            return {
                'is_correct': is_correct,
                'requeue': not is_correct and is_first_attempt,
                'error': str(e),
            }

    # ------------------------------------------------------------------
    # Gate orchestration
    # ------------------------------------------------------------------

    def assemble_gate(
        self, user_id: str, sense_id: int, language_id: int, gate_name: str
    ) -> list[dict]:
        """Assemble a gate battery (3 exercises) for a threshold gate.

        Draws exercises from the ring being unlocked, then from earlier rings
        (hardest first) until the battery is full: most zh and ja words have no
        ring 4 exercise, and an empty battery can never be passed.
        Returns a list of exercise dicts ready for the frontend.
        """
        gate_config = GATES.get(gate_name)
        if not gate_config:
            logger.error("Unknown gate: %s", gate_name)
            return []

        target_ring = gate_config['unlocks_ring']
        battery_size = gate_config['battery_size']

        # Get active levels for this word
        ladder_row = self._get_ladder_row(user_id, sense_id)
        active_levels = ladder_row['active_levels'] if ladder_row else list(range(1, 10))

        active = [lv for lv in active_levels if LADDER_LEVELS[lv]['ring'] <= target_ring]
        levels = sorted(active, key=lambda lv: (-LADDER_LEVELS[lv]['ring'], lv))

        return self._fetch_exercises_for_levels(
            sense_id, language_id, levels * battery_size, battery_size
        )

    def pass_gate(self, user_id: str, sense_id: int, gate_name: str) -> dict:
        """Mark a threshold gate as passed via the ladder_pass_gate RPC."""
        try:
            resp = self.db.rpc('ladder_pass_gate', {
                'p_user_id': user_id,
                'p_sense_id': sense_id,
                'p_gate_name': gate_name,
            }).execute()
            return resp.data if resp.data else {}
        except Exception as e:
            logger.error("ladder_pass_gate failed: %s", e)
            return {'error': str(e)}

    # ------------------------------------------------------------------
    # Stress test orchestration
    # ------------------------------------------------------------------

    def assemble_stress_test(
        self, user_id: str, sense_id: int, language_id: int
    ) -> list[dict]:
        """Assemble a stress test battery (8 exercises).

        Composition from STRESS_TEST config:
          2 form_production, 1 meaning_recall, 1 form_recognition,
          1 collocation, 1 semantic_discrimination.

        Families the word does not have are left out; the remaining places go
        to its other levels, hardest first. No exercise appears twice.
        """
        composition = STRESS_TEST['composition']
        ladder_row = self._get_ladder_row(user_id, sense_id)
        active_levels = ladder_row['active_levels'] if ladder_row else list(range(1, 10))

        levels = []
        for family, count in composition.items():
            family_levels = get_levels_for_family(family, active_levels)
            levels += (family_levels * count)[:count]
        size = STRESS_TEST['battery_size']
        levels += sorted(active_levels, reverse=True) * size

        return self._fetch_exercises_for_levels(sense_id, language_id, levels, size)

    def graduate(
        self, user_id: str, sense_id: int,
        stress_test_score: float, language_id: int
    ) -> dict:
        """Graduate a word to mastered via the ladder_graduate RPC.

        Initializes FSRS for long-term maintenance scheduling.
        """
        try:
            resp = self.db.rpc('ladder_graduate', {
                'p_user_id': user_id,
                'p_sense_id': sense_id,
                'p_stress_test_score': stress_test_score,
                'p_language_id': language_id,
            }).execute()
            return resp.data if resp.data else {}
        except Exception as e:
            logger.error("ladder_graduate failed: %s", e)
            return {'error': str(e)}

    # ------------------------------------------------------------------
    # Ladder initialization
    # ------------------------------------------------------------------

    def init_ladder(
        self, user_id: str, sense_id: int, language_id: int
    ) -> dict:
        """Initialize a user_word_ladder row based on BKT p_known."""
        p_known = 0.10
        try:
            bkt_resp = (
                self.db.table('user_vocabulary_knowledge')
                .select('p_known')
                .eq('user_id', user_id)
                .eq('sense_id', sense_id)
                .execute()
            )
            if bkt_resp.data:
                p_known = float(bkt_resp.data[0]['p_known'])
        except Exception:
            pass

        active_levels = active_levels_for_senses(self.db, [sense_id], language_id)[sense_id]
        if not active_levels:
            return {}  # proper nouns are not learned on the ladder
        row = self._new_ladder_row(
            user_id, sense_id, p_known, active_levels, self._intro_fields(user_id, language_id))

        try:
            self.db.table('user_word_ladder').upsert(
                row, on_conflict='user_id,sense_id'
            ).execute()
            from services.request_cache import invalidate
            invalidate('new_word_state', str(user_id))
        except Exception as e:
            logger.error("Failed to init ladder for user=%s sense=%s: %s",
                         user_id, sense_id, e)

        return row

    def init_ladders(
        self, user_id: str, sense_ids: list[int], language_id: int
    ) -> list[dict]:
        """init_ladder for several senses: two set-based reads and one upsert.

        Writes the same rows as one init_ladder call per sense. If the bulk
        upsert fails, each row is written on its own so one bad row cannot
        drop the others. Returns the rows that were written.
        """
        sense_ids = list(dict.fromkeys(sense_ids))
        if not sense_ids:
            return []

        p_known_by_sense: dict = {}
        try:
            resp = (
                self.db.table('user_vocabulary_knowledge')
                .select('sense_id, p_known')
                .eq('user_id', user_id)
                .in_('sense_id', sense_ids)
                .execute()
            )
            p_known_by_sense = {r['sense_id']: float(r['p_known']) for r in (resp.data or [])}
        except Exception:
            pass

        levels_by_sense = active_levels_for_senses(self.db, sense_ids, language_id)
        intro_fields = self._intro_fields(user_id, language_id)
        rows = [
            self._new_ladder_row(
                user_id, sid, p_known_by_sense.get(sid, 0.10), levels_by_sense[sid], intro_fields)
            for sid in sense_ids
            if levels_by_sense[sid]  # proper nouns are not learned on the ladder
        ]
        if not rows:
            return []

        written = rows
        try:
            self.db.table('user_word_ladder').upsert(
                rows, on_conflict='user_id,sense_id'
            ).execute()
        except Exception as e:
            logger.warning("Bulk ladder init failed for user=%s (%d senses), "
                           "writing rows one by one: %s", user_id, len(rows), e)
            written = []
            for row in rows:
                try:
                    self.db.table('user_word_ladder').upsert(
                        row, on_conflict='user_id,sense_id'
                    ).execute()
                    written.append(row)
                except Exception as e2:
                    logger.error("Failed to init ladder for user=%s sense=%s: %s",
                                 user_id, row['sense_id'], e2)
        if written:
            from services.request_cache import invalidate
            invalidate('new_word_state', str(user_id))
        return written

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_ladder_row(self, user_id: str, sense_id: int) -> dict | None:
        """Get the user_word_ladder row."""
        try:
            resp = (
                self.db.table('user_word_ladder')
                .select('*')
                .eq('user_id', user_id)
                .eq('sense_id', sense_id)
                .execute()
            )
            if resp.data:
                return resp.data[0]
        except Exception:
            pass
        return None

    def _intro_fields(self, user_id: str, language_id: int) -> dict:
        """New-word drill (ADR-040): new words start in intro session 1."""
        from services import intro_drill
        from services.day_boundary import plan_today_iso
        return intro_drill.new_intro_fields(plan_today_iso(self.db, user_id, language_id))

    @staticmethod
    def _new_ladder_row(user_id, sense_id, p_known, active_levels, intro_fields) -> dict:
        row = {
            'user_id': user_id,
            'sense_id': sense_id,
            'current_level': bkt_to_starting_level(p_known, active_levels),
            'active_levels': active_levels,
            'word_state': 'new',
            'current_ring': 1,
            'updated_at': datetime.now(timezone.utc).isoformat(),
        }
        row.update(intro_fields)
        return row

    def _fetch_exercises_for_levels(
        self, sense_id: int, language_id: int,
        levels: list[int], limit: int
    ) -> list[dict]:
        """One exercise per entry of ``levels``, preferring variant diversity.

        A level may be listed more than once; an exercise is never picked twice
        (battery_token.score refuses a repeated id).
        """
        if not levels:
            return []
        try:
            resp = (
                self.db.table('exercises')
                .select(store.select_columns(
                    'id, exercise_type, {content}, complexity_tier, '
                    'ladder_level, tags, word_sense_id'))
                .eq('language_id', language_id)
                .eq('word_sense_id', sense_id)
                .eq('is_active', True)
                .in_('ladder_level', list(set(levels)))
                .execute()
            )
            rows = list(resp.data or [])
            # ADR-049: fill content from the exercise-content store before
            # picking. A row whose content cannot be found
            # is dropped, so the battery picks among the rows it can serve.
            store.hydrate(rows, language_id=language_id)

            # Group by level, pick exercises respecting variant diversity
            by_level: dict[int, list[dict]] = {}
            for row in rows:
                lv = row['ladder_level']
                by_level.setdefault(lv, []).append(row)

            result = []
            variant_used = set()
            picked_ids = set()
            for lv in levels:
                candidates = [r for r in by_level.get(lv, []) if r['id'] not in picked_ids]
                if not candidates:
                    continue
                # Prefer the variant not yet used
                picked = None
                for c in candidates:
                    v = (c.get('tags') or {}).get('variant', 'A')
                    if v not in variant_used:
                        picked = c
                        variant_used.add(v)
                        break
                if not picked:
                    picked = candidates[0]
                picked_ids.add(picked['id'])

                level_info = LADDER_LEVELS.get(lv, {})
                result.append({
                    'exercise_id': picked['id'],
                    'exercise_type': picked['exercise_type'],
                    'source_type': 'vocabulary',
                    'content': picked['content'],
                    'complexity_tier': picked.get('complexity_tier'),
                    'ladder_level': lv,
                    'ladder_name': level_info.get('name', ''),
                    'family': level_info.get('family', ''),
                    'sense_id': sense_id,
                })

                if len(result) >= limit:
                    break

            return result
        except Exception as e:
            logger.error("Exercise fetch failed for sense %s: %s", sense_id, e)
            return []
