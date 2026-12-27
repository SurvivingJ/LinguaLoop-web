"""
Vocabulary Knowledge Service — BKT wrapper

Thin Python wrapper around SQL BKT functions. All heavy logic
(Bayesian update, status derivation, frequency priors) lives in
PostgreSQL — this service just calls the RPCs and formats results.

SQL functions called:
- update_vocabulary_from_test       (comprehension signal)
- update_vocabulary_from_word_test  (strong word-test signal)
- get_word_quiz_candidates          (uncertain-zone words for quiz)
- get_distractors                   (MCQ wrong answers)
"""

import logging

from services import language_registry
from services.pinyin_format import format_pinyin
from services.supabase_factory import get_supabase_admin
from services.vocabulary import word_audio
from services.vocabulary.lexicon import mask_headword
from services.vocabulary.sense_quarantine import quarantined_sense_ids
from services.vocabulary.usual_spelling import shown

logger = logging.getLogger(__name__)


def _just_became_known(r: dict) -> bool:
    p_after = float(r.get('out_p_known_after') or r.get('p_known_after', 0))
    p_before = float(r.get('out_p_known_before') or r.get('p_known_before', 0))
    return p_after >= 0.90 and p_before < 0.90


def _ratings(bkt_results: list[dict]) -> dict[int, float]:
    """sense_id -> p_known right after the update that returned ``bkt_results``."""
    return {
        int(sid): float(p) for r in bkt_results
        for sid, p in [(r.get('out_sense_id') or r.get('sense_id'),
                        r.get('out_p_known_after') or r.get('p_known_after'))]
        if sid is not None and p is not None
    }


_PINYIN_LANGUAGE_IDS = frozenset(language_registry.ids_with('pinyin'))


def _display_pronunciation(pronunciation, language_id: int) -> str:
    """The vocab check shows Chinese in tone-marked pinyin only.

    Stored Chinese pronunciations are often "biàn dé (bian4 de2)"; other
    languages' readings are passed through as stored.
    """
    if language_id in _PINYIN_LANGUAGE_IDS:
        return format_pinyin(pronunciation)
    return pronunciation or ''


class VocabularyKnowledgeService:
    """Wraps BKT SQL functions for vocabulary tracking."""

    def __init__(self, db=None):
        self.db = db or get_supabase_admin()

    def update_from_comprehension(
        self, user_id: str, language_id: int, question_results: list[dict],
        side_effects: bool = True,
    ) -> list[dict]:
        """
        Update BKT after a comprehension test submission.

        Args:
            user_id: UUID string
            language_id: e.g. 1 for Chinese
            question_results: [{"question_id": uuid_str, "is_correct": bool}, ...]

            side_effects: when False only the BKT write happens and the
                caller runs apply_side_effects (or its three steps) itself.

        Returns:
            List of {sense_id, p_known_before, p_known_after, status}
        """
        try:
            response = self.db.rpc('update_vocabulary_from_test', {
                'p_user_id': user_id,
                'p_language_id': language_id,
                'p_question_results': question_results,
            }).execute()

            results = response.data or []
            logger.info(
                f"BKT comprehension update: user={user_id}, "
                f"{len(question_results)} questions → {len(results)} senses updated"
            )

            if side_effects:
                self.apply_side_effects(user_id, language_id, results)

            return results

        except Exception as e:
            logger.error(f"BKT comprehension update failed: {e}")
            return []

    def apply_side_effects(self, user_id: str, language_id: int, bkt_results: list[dict]):
        """Downstream of a BKT update: flashcards for words entering the
        learning zone, ladder rows for newly met words, then frequency
        inference. The first two use the ratings in ``bkt_results``, not the
        stored ones inference can raise, so a caller may run them beside it."""
        self.create_flashcards(user_id, language_id, bkt_results)
        self.seed_ladder(user_id, language_id, bkt_results)
        self.infer_from_frequency(user_id, language_id, bkt_results)

    def create_flashcards(self, user_id: str, language_id: int, bkt_results: list[dict]):
        self._auto_create_flashcards(user_id, language_id, bkt_results)

    def seed_ladder(self, user_id: str, language_id: int, bkt_results: list[dict]):
        self._seed_ladder_for_new_words(user_id, language_id, bkt_results)

    def infer_from_frequency(self, user_id: str, language_id: int, bkt_results: list[dict]):
        self._trigger_frequency_inference(user_id, language_id, bkt_results)

    def update_from_word_test(
        self, user_id: str, sense_id: int, is_correct: bool, language_id: int,
        exercise_type: str | None = None,
    ) -> dict | None:
        """
        Update BKT after a single word quiz answer (strong signal).

        Args:
            exercise_type: If provided, uses exercise-type-specific BKT
                parameters (e.g. recognition vs production slip/guess).

        Returns:
            {sense_id, p_known_before, p_known_after, status} or None
        """
        try:
            params = {
                'p_user_id': user_id,
                'p_sense_id': sense_id,
                'p_is_correct': is_correct,
                'p_language_id': language_id,
            }
            if exercise_type is not None:
                params['p_exercise_type'] = exercise_type
            response = self.db.rpc('update_vocabulary_from_word_test', params).execute()

            results = response.data or []
            if results:
                row = results[0]
                logger.debug(
                    f"BKT word test: sense={sense_id}, "
                    f"correct={is_correct}, "
                    f"p_known {row.get('out_p_known_before')} → {row.get('out_p_known_after')}"
                )

                # Frequency inference: boost common words when rare words are mastered
                self._trigger_frequency_inference(user_id, language_id, [row])

                return row
            return None

        except Exception as e:
            logger.error(f"BKT word test update failed: {e}")
            return None

    def update_from_word_tests_batch(
        self, user_id: str, language_id: int, results: list[dict],
        side_effects: bool = True,
    ) -> list[dict]:
        """Batched per-sense word-test BKT update.

        For flows that produce N word-level evidence points in one shot
        (dictation, future bulk drills). Single RPC round-trip replaces
        N calls to update_from_word_test, plus runs the downstream
        flashcard / frequency-inference helpers once over the full batch
        instead of N times.

        Server-side dedup (bool_or) collapses repeated occurrences of the
        same sense into one evidence point per submission — BKT assumes
        independent samples, repeated tokens in one transcript aren't.

        Args:
            user_id: UUID string
            language_id: e.g. 1 for Chinese
            results: [{"sense_id": int, "is_correct": bool}, ...].
                Duplicates allowed; server dedupes.
            side_effects: when False, only the BKT write happens; the
                downstream flashcard creation, ladder seeding and frequency
                inference are skipped. Calibration passes False so its
                evidence cannot create ladder rows outside the daily
                new-word quota and the supply gate
                ([[features/session-budget-settings.tech]], TASK-873). The
                default keeps the dictation caller unchanged.

        Returns:
            List of {sense_id, p_known_before, p_known_after, status},
            one row per unique sense after dedup.
        """
        if not results:
            return []
        try:
            response = self.db.rpc('update_vocabulary_from_word_tests_batch', {
                'p_user_id': user_id,
                'p_language_id': language_id,
                'p_results': results,
            }).execute()

            rows = response.data or []
            logger.info(
                f"BKT batch word test: user={user_id}, "
                f"{len(results)} input rows → {len(rows)} senses updated"
            )

            # Fire downstream services ONCE over the batch result, not N
            # times. Both already operate set-based internally.
            if side_effects:
                self.apply_side_effects(user_id, language_id, rows)

            return rows

        except Exception as e:
            logger.error(f"BKT batch word test failed: {e}")
            return []

    def update_from_self_report_batch(
        self, user_id: str, language_id: int, sense_ids: list[int],
    ) -> list[dict] | None:
        """The learner said "I already know this word" (prestudy, ADR-078).

        A self-report is its own evidence kind: the RPC raises ``p_known`` to
        at least 0.90 ('known') and bumps ``self_report_known``; it never lowers
        an estimate and never counts as a word-test answer. No side effects run
        here on purpose: no ladder seeding, no flashcards and no frequency
        inference (``bkt_infer_from_frequency``), because the claim has not been
        checked by any exercise.

        Returns one {out_sense_id, out_p_known_before, out_p_known_after,
        out_status} row per sense written, [] when ``sense_ids`` is empty, and
        None when the write failed (so the caller can tell "nothing to do" from
        "not saved").
        """
        ids = list(dict.fromkeys(int(s) for s in sense_ids or []))
        if not ids:
            return []
        try:
            response = self.db.rpc('update_vocabulary_from_self_report_batch', {
                'p_user_id': user_id,
                'p_language_id': language_id,
                'p_sense_ids': ids,
            }).execute()
            rows = response.data or []
            logger.info(f"Self-report known: user={user_id}, {len(ids)} senses → {len(rows)} written")
            return rows
        except Exception as e:
            logger.error(f"Self-report known update failed: {e}")
            return None

    def get_word_quiz_candidates(
        self, user_id: str, sense_ids: list[int], language_id: int, max_words: int = 5
    ) -> list[dict]:
        """
        Get uncertain-zone words for the post-test word quiz.

        Returns candidates ranked by information gain, each with
        sense_id, lemma, definition, pronunciation, p_known, score.
        """
        if not sense_ids:
            return []

        try:
            response = self.db.rpc('get_word_quiz_candidates', {
                'p_user_id': user_id,
                'p_sense_ids': sense_ids,
                'p_language_id': language_id,
                'p_max_words': max_words,
            }).execute()

            candidates = response.data or []
            logger.info(
                f"Word quiz candidates: {len(candidates)} from {len(sense_ids)} sense_ids"
            )
            return candidates

        except Exception as e:
            logger.error(f"Word quiz candidate selection failed: {e}")
            return []

    def get_distractors(
        self, sense_id: int, language_id: int, count: int = 3,
        definition_language_id: int | None = None,
    ) -> list[dict]:
        """
        Get wrong-answer options for a word quiz MCQ.

        Returns ``[{'definition': str, 'lemma': str | None}, ...]``. Uses
        ``get_quiz_distractors`` (migrations/get_quiz_distractors.sql): same
        part of speech first, and each option's own headword so the caller can
        hide it. Falls back to the older ``get_distractors`` (random part of
        speech, no headword -> ``lemma`` None) when the new RPC is missing.

        definition_language_id, when it differs from language_id, restricts
        the pool to OTHER words that have a definition in that language -- so
        options never mix languages within one quiz question.
        """
        params = {
            'p_sense_id': sense_id,
            'p_language_id': language_id,
            'p_count': count,
        }
        if definition_language_id:
            params['p_definition_language_id'] = definition_language_id
        try:
            response = self.db.rpc('get_quiz_distractors', params).execute()
            return [{'definition': row['out_definition'], 'lemma': row.get('out_lemma')}
                    for row in (response.data or [])]
        except Exception as e:
            logger.warning(f"get_quiz_distractors failed, using get_distractors: {e}")
        try:
            response = self.db.rpc('get_distractors', params).execute()
            return [{'definition': row['out_definition'], 'lemma': None}
                    for row in (response.data or [])]
        except Exception as e:
            logger.error(f"Distractor generation failed: {e}")
            return []

    def _distractors_for(
        self, requests: list[tuple[int, int | None]], language_id: int, count: int = 3,
    ) -> list[list[dict]]:
        """get_distractors for each ``(sense_id, definition_language_id)``, in
        request order.

        One get_distractors call per request, run concurrently (call this from
        the request thread, not from inside a pooled task). A single batched
        RPC was measured at 6.5-13.8 s for 5 words against about 0.4 s wall for
        this parallel path, so there is no batch path.
        """
        if not requests:
            return []
        from services.concurrency import run_parallel
        return run_parallel(*[
            (lambda sid=sid, lang=lang: self.get_distractors(
                sid, language_id, count=count, definition_language_id=lang))
            for sid, lang in requests
        ])

    def _pool_distractors(
        self, language_id: int, gloss_language_id: int,
        correct_defs: dict[int, str], meta: dict,
    ) -> dict[int, list[dict]]:
        """Wrong options for glossed quiz words from the process-wide gloss pool
        (services/vocabulary_ladder/definition_serving.py), keyed by sense id.

        Only words the pool can fill with a full set are returned; the caller
        sends the others to get_quiz_distractors. ``lemma`` is None on every
        option, so no headword is masked: gloss text is in the learner's
        language and does not contain the target-language headword.
        """
        import random
        try:
            from services.vocabulary_ladder import definition_serving
            pool = definition_serving.get_pool(self.db, int(language_id), int(gloss_language_id))
        except Exception as e:
            logger.warning(f"gloss pool unavailable for word quiz: {e}")
            return {}
        if pool is None or not pool.ok:
            return {}
        out: dict[int, list[dict]] = {}
        rng = random.Random()
        for sid, key in correct_defs.items():
            row = meta.get(sid) or {}
            if row.get('vocab_id') is None:
                continue
            picks = definition_serving.pick_distractors(
                pool, int(row['vocab_id']), key, row.get('definition_level'), rng)
            if len(picks) >= definition_serving.DISTRACTORS:
                out[sid] = [{'definition': d, 'lemma': None} for d in picks]
        return out

    def build_quiz_with_distractors(
        self, user_id: str, sense_ids: list[int], language_id: int, max_words: int = 5,
        preferred_definition_language_id: int | None = None,
    ) -> list[dict]:
        """
        Get quiz candidates with shuffled answer options (1 correct + 3 distractors).

        preferred_definition_language_id: the learner's chosen definition
        language (users.native_language_id via
        services.vocabulary.gloss_lookup). When it differs from the word's own
        language, both the correct definition and every distractor are served
        as gloss text in that language instead -- so the whole MCQ stays in
        one consistent language. Candidate SELECTION (which words/how many)
        is unaffected; only the displayed definition text changes, and only
        for words that actually have a gloss.

        Returns ready-to-render quiz data for the frontend.
        """
        import random
        from services.vocabulary.gloss_lookup import apply_definition_language_preference

        candidates = self.get_word_quiz_candidates(
            user_id, sense_ids, language_id, max_words
        )
        if not candidates:
            return []

        # Resolve the correct-definition gloss for every candidate in one
        # batched lookup rather than per-candidate.
        correct_defs: dict[int, str] = {}
        row_by_sense_id: dict = {}
        if preferred_definition_language_id and preferred_definition_language_id != language_id:
            # Start loading the gloss pool the wrong options come from, so it
            # overlaps the lookups below (a no-op when it is already cached).
            from services.vocabulary_ladder import definition_serving
            definition_serving.warm(self.db, language_id, preferred_definition_language_id)
            cand_sense_ids = [c.get('out_sense_id') or c.get('sense_id') for c in candidates]
            cand_sense_ids = [sid for sid in cand_sense_ids if sid]
            meta_resp = self.db.table('dim_word_senses') \
                .select('id, vocab_id, sense_rank, definition_level, dim_vocabulary(language_id)') \
                .in_('id', cand_sense_ids) \
                .execute()
            gloss_rows = []
            for row in (meta_resp.data or []):
                vocab = row.get('dim_vocabulary') or {}
                gr = {
                    'vocab_id': row.get('vocab_id'),
                    'sense_rank': row.get('sense_rank'),
                    'definition_level': row.get('definition_level'),
                    'definition': '',  # filled from candidate below
                    'language_id': vocab.get('language_id'),
                }
                gloss_rows.append(gr)
                row_by_sense_id[row['id']] = gr
            for c in candidates:
                sid = c.get('out_sense_id') or c.get('sense_id')
                gr = row_by_sense_id.get(sid)
                if gr:
                    gr['definition'] = c.get('out_definition') or c.get('definition', '')
            apply_definition_language_preference(self.db, gloss_rows, preferred_definition_language_id)
            for sid, gr in row_by_sense_id.items():
                if gr['definition_is_gloss']:
                    correct_defs[sid] = gr['definition']

        # Wrong options for every candidate at once (one round trip per
        # candidate, run together; or one batched RPC behind the flag).
        plans = []
        for c in candidates:
            sid = c.get('out_sense_id') or c.get('sense_id')
            native_def = c.get('out_definition') or c.get('definition', '')
            is_gloss = sid in correct_defs
            plans.append({
                'candidate': c, 'sid': sid, 'native_def': native_def,
                'correct_def': correct_defs.get(sid, native_def), 'is_gloss': is_gloss,
            })
        # Glossed words take their wrong options from the in-memory gloss pool
        # (no database call, and matched on frequency and length so the right
        # answer does not stand out); the rest, and any the pool cannot fill,
        # use get_quiz_distractors as before.
        from_pool = self._pool_distractors(
            language_id, preferred_definition_language_id, correct_defs, row_by_sense_id,
        ) if correct_defs else {}
        for p in plans:
            if p['sid'] in from_pool:
                p['distractors'] = from_pool[p['sid']]
        rest = [p for p in plans if 'distractors' not in p]
        fetched = self._distractors_for(
            [(p['sid'], preferred_definition_language_id if p['is_gloss'] else None) for p in rest],
            language_id,
        )
        for p, distractors in zip(rest, fetched):
            p['distractors'] = distractors
        # If gloss distractors came up short (few other glossed words yet),
        # fall back to a same-language native quiz for this word rather than
        # showing a half-empty question.
        short = [p for p in plans if len(p['distractors']) < 2 and p['is_gloss']]
        if short:
            refetched = self._distractors_for([(p['sid'], None) for p in short], language_id)
            for p, distractors in zip(short, refetched):
                p.update(correct_def=p['native_def'], is_gloss=False, distractors=distractors)

        quiz_items = []
        for p in plans:
            c, sid = p['candidate'], p['sid']
            correct_def, is_gloss, distractors = p['correct_def'], p['is_gloss'], p['distractors']
            if len(distractors) < 2:
                continue  # Still not enough distractors — skip this word

            # Hide each option's own headword ("宗教改革是…" -> "～是…"): many
            # same-language definitions start with or contain the word, which
            # made the right answer the option containing the asked word. Only
            # when every wrong option's headword is known, so all options are
            # treated alike (the legacy RPC returns no headwords).
            lemma = c.get('out_lemma') or c.get('lemma', '')
            if all(d.get('lemma') for d in distractors):
                def hide(text, word):
                    return mask_headword(mask_headword(text, word), shown(word, language_id))

                correct_def = hide(correct_def, lemma)
                distractor_texts = [hide(d['definition'], d['lemma']) for d in distractors]
            else:
                distractor_texts = [d['definition'] for d in distractors]

            options = [correct_def] + distractor_texts
            random.shuffle(options)

            quiz_items.append({
                'sense_id': sid,
                'lemma': shown(lemma, language_id),
                'pronunciation': _display_pronunciation(
                    c.get('out_pronunciation') or c.get('pronunciation', ''), language_id),
                'correct_definition': correct_def,
                'definition_is_gloss': is_gloss,
                'options': options,
                'p_known': float(c.get('out_p_known') or c.get('p_known', 0)),
            })

        return quiz_items

    def record_word_quiz_results(
        self, user_id: str, attempt_id: str | None, results: list[dict], language_id: int
    ) -> list[dict]:
        """
        Record word quiz results and update BKT for each answer.

        Args:
            results: [{"sense_id": int, "selected_answer": str, "is_correct": bool,
                        "response_time_ms": int}, ...]

        Returns:
            List of BKT update results per word.
        """
        if not results:
            return []

        # One insert for the whole quiz instead of one per answer. PostgREST
        # accepts a list body, so a 20-item quiz costs 1 round trip here rather
        # than 20. Kept separate from the BKT loop below so a write failure
        # still leaves the BKT updates to run — the audit row is not a
        # precondition for scoring.
        rows = []
        for r in results:
            row = {
                'user_id': user_id,
                'sense_id': r['sense_id'],
                'is_correct': r['is_correct'],
                'selected_answer': r.get('selected_answer'),
                'correct_answer': r.get('correct_answer'),
                'response_time_ms': r.get('response_time_ms'),
            }
            if attempt_id:
                row['attempt_id'] = attempt_id
            rows.append(row)

        try:
            self.db.table('word_quiz_results').insert(rows).execute()
        except Exception as e:
            logger.error(
                "Failed to insert %d quiz result row(s) for senses %s: %s",
                len(rows), [r['sense_id'] for r in results], e,
            )

        # BKT stays per-sense: the batch RPC
        # (update_vocabulary_from_word_tests_batch) takes no p_exercise_type,
        # so routing through it would silently drop the 'definition_match'
        # slip/guess parameters and additionally fire _auto_create_flashcards /
        # _seed_ladder_for_new_words, which this path deliberately does not do.
        # Collapsing these calls needs an exercise_type-aware batch RPC first.
        bkt_updates = []
        for r in results:
            bkt_result = self.update_from_word_test(
                user_id=user_id,
                sense_id=r['sense_id'],
                is_correct=r['is_correct'],
                language_id=language_id,
                exercise_type='definition_match',
            )
            if bkt_result:
                bkt_updates.append(bkt_result)

        return bkt_updates

    def apply_contextual_inference(
        self, user_id: str, language_id: int,
        test_id: str, question_results: list[dict], score_ratio: float,
        question_rows: list[dict] | None = None,
    ) -> int:
        """Apply dampened BKT update to contextual words not directly tested.

        Fetches the test's vocab_sense_ids (all transcript vocabulary) and
        the questions' sense_ids (directly tested vocabulary), computes the
        difference, and applies a dampened positive BKT update to the
        contextual senses.

        ``question_rows``: the test's questions rows (with ``sense_ids``) when
        the caller has them; otherwise they are read here.

        Returns count of senses updated.
        """
        if score_ratio < 0.50:
            return 0

        try:
            # Get all transcript sense_ids
            test_resp = (
                self.db.table('tests')
                .select('vocab_sense_ids')
                .eq('id', str(test_id))
                .single()
                .execute()
            )
            all_transcript_senses = set(test_resp.data.get('vocab_sense_ids') or [])
            if not all_transcript_senses:
                return 0

            # Get directly tested sense_ids from questions (the caller's rows
            # when it already read them)
            if question_rows is None:
                question_rows = (
                    self.db.table('questions')
                    .select('sense_ids')
                    .eq('test_id', str(test_id))
                    .execute()
                ).data
            direct_senses = set()
            for q in (question_rows or []):
                if q.get('sense_ids'):
                    direct_senses.update(q['sense_ids'])

            # Contextual senses = transcript senses NOT directly tested
            contextual_senses = list(all_transcript_senses - direct_senses)
            if not contextual_senses:
                return 0

            resp = self.db.rpc('bkt_contextual_inference', {
                'p_user_id': user_id,
                'p_language_id': language_id,
                'p_contextual_sense_ids': contextual_senses,
                'p_score_ratio': score_ratio,
            }).execute()

            updated = resp.data if isinstance(resp.data, int) else 0
            if updated:
                logger.info(
                    f"Contextual inference: test={test_id}, "
                    f"score={score_ratio:.0%}, "
                    f"{updated}/{len(contextual_senses)} contextual senses boosted"
                )
            return updated

        except Exception as e:
            logger.error(f"Contextual inference failed for test {test_id}: {e}")
            return 0

    def _auto_create_flashcards(
        self, user_id: str, language_id: int, bkt_results: list[dict]
    ):
        """
        Auto-create flashcards for words that moved into encountered/learning status.

        Only creates cards for senses that don't already have a flashcard.
        """
        from services.vocabulary.fsrs import difficulty_from_p_known

        # Filter to words in the learning zone
        eligible_statuses = {'encountered', 'learning'}
        eligible = [
            r for r in bkt_results
            if (r.get('out_status') or r.get('status', '')) in eligible_statuses
        ]

        if not eligible:
            return

        sense_ids = [r.get('out_sense_id') or r.get('sense_id') for r in eligible]

        # Check which already have flashcards
        try:
            existing = self.db.table('user_flashcards') \
                .select('sense_id') \
                .eq('user_id', user_id) \
                .in_('sense_id', sense_ids) \
                .execute()

            existing_ids = {r['sense_id'] for r in (existing.data or [])}
        except Exception as e:
            logger.error(f"Failed to check existing flashcards: {e}")
            return

        # Create new flashcards
        new_cards = []
        for r in eligible:
            sid = r.get('out_sense_id') or r.get('sense_id')
            if sid in existing_ids:
                continue

            p_known = float(r.get('out_p_known_after') or r.get('p_known', 0.1))
            difficulty = difficulty_from_p_known(p_known)

            new_cards.append({
                'user_id': user_id,
                'sense_id': sid,
                'language_id': language_id,
                'difficulty': difficulty,
                'state': 'new',
            })

        try:
            # A sense on the quarantine list (a wrong entry, or not a word) is
            # not taught. The words' recordings are copied from their exercises.
            # Nor is a word the learner's level says they know, until they miss it (ADR-094).
            from services.prestudy import rated_known
            new_ids = [c['sense_id'] for c in new_cards]
            blocked = (set(quarantined_sense_ids(self.db, new_ids))
                       | rated_known(self.db, user_id, language_id, new_ids,
                                     p_known=_ratings(bkt_results)))
            new_cards = [c for c in new_cards if c['sense_id'] not in blocked]
            if not new_cards:
                return
            new_sense_ids = [c['sense_id'] for c in new_cards]
            audio = word_audio.urls_for_senses(self.db, language_id, new_sense_ids)
            senses_resp = self.db.table('dim_word_senses') \
                .select('id, example_sentence') \
                .in_('id', new_sense_ids) \
                .execute()

            sentence_map = {
                r['id']: r.get('example_sentence', '')
                for r in (senses_resp.data or [])
            }

            for card in new_cards:
                card['example_sentence'] = sentence_map.get(card['sense_id'], '')
                card['audio_url'] = audio.get(card['sense_id'])

            self.db.table('user_flashcards').insert(new_cards).execute()
            logger.info(f"Auto-created {len(new_cards)} flashcards for user {user_id}")

        except Exception as e:
            logger.error(f"Failed to auto-create flashcards: {e}")

    def _seed_ladder_for_new_words(
        self, user_id: str, language_id: int, bkt_results: list[dict]
    ):
        """Seed a user_word_ladder row for words newly entering encountered/
        learning status, so Acquisition-mode Practice picks them up.

        Without this, test-sourced vocabulary reached BKT tracking and FSRS
        review (via _auto_create_flashcards) but never the ladder, so it
        never appeared in Acquisition drilling — see [[resolver-hydration-
        skill-gap]] / practice-engine investigation, 2026-08-25.

        Same eligibility filter as _auto_create_flashcards, plus an
        existing-row guard: init_ladder() upserts on (user_id, sense_id) and
        would stomp a word's current ring/word_state if called again on a
        word that's already progressing, so only genuinely new senses are
        initialized here.
        """
        from services.vocabulary_ladder.ladder_service import LadderService

        eligible_statuses = {'encountered', 'learning'}
        eligible = [
            r for r in bkt_results
            if (r.get('out_status') or r.get('status', '')) in eligible_statuses
        ]
        if not eligible:
            return

        sense_ids = [r.get('out_sense_id') or r.get('sense_id') for r in eligible]

        try:
            existing = self.db.table('user_word_ladder') \
                .select('sense_id') \
                .eq('user_id', user_id) \
                .in_('sense_id', sense_ids) \
                .execute()
            existing_ids = {r['sense_id'] for r in (existing.data or [])}
        except Exception as e:
            logger.error(f"Failed to check existing ladder rows: {e}")
            return

        new_sense_ids = [sid for sid in sense_ids if sid not in existing_ids]
        if not new_sense_ids:
            return

        try:
            seeded = len(LadderService(self.db).init_ladders(
                user_id, new_sense_ids, language_id, _ratings(bkt_results)))
        except Exception as e:
            logger.error(f"Failed to init ladder for senses {new_sense_ids}: {e}")
            return

        if seeded:
            logger.info(f"Seeded {seeded} new ladder word(s) for user {user_id}")

    def _trigger_frequency_inference(
        self, user_id: str, language_id: int, bkt_results: list[dict]
    ):
        """Boost common words when a rare word reaches 'known' status.

        bkt_infer_from_frequency() raises the floors of the learner's words
        that are clearly more common than the known one. The rarest word that
        just crossed p_known >= 0.90 reaches every word the others would, so
        there is one call however many words crossed.
        """
        known = {
            int(sid): float(r.get('out_p_known_after') or r.get('p_known_after', 0))
            for r in bkt_results if _just_became_known(r)
            for sid in [r.get('out_sense_id') or r.get('sense_id')] if sid is not None
        }
        if not known:
            return
        try:
            sense_id = next(iter(known)) if len(known) == 1 else self._rarest(list(known))
            if sense_id is None:
                return
            resp = self.db.rpc('bkt_infer_from_frequency', {
                'p_user_id': user_id,
                'p_language_id': language_id,
                'p_known_sense_id': sense_id,
                'p_new_p_known': known[sense_id],
            }).execute()
            if resp.data:
                logger.info(
                    f"Frequency inference: sense={sense_id} → "
                    f"boosted {resp.data} common words"
                )
        except Exception as e:
            logger.error(f"Frequency inference failed for senses {sorted(known)}: {e}")

    def _rarest(self, sense_ids: list[int]) -> int | None:
        """The sense whose word has the lowest frequency; None when no word has one."""
        rows = (self.db.table('dim_word_senses')
                .select('id, dim_vocabulary(frequency_rank)')
                .in_('id', sense_ids).execute().data or [])
        ranked = [(float(freq), int(r['id'])) for r in rows
                  for freq in [(r.get('dim_vocabulary') or {}).get('frequency_rank')]
                  if freq is not None]
        return min(ranked)[1] if ranked else None
