"""
Question Generator Agent

Generates comprehension questions for tests using LLM.
Supports 6 semantic question types.
"""

import hashlib
import json
import logging
import random
import threading
from concurrent.futures import as_completed
from typing import List, Dict, Optional, Sequence, Tuple

from pydantic import ValidationError

from services.llm_service import call_llm
from services.exercise_generation.judges.base import BatchModeThreadPoolExecutor

from ..config import get_test_gen_config
from ..schemas import MCQuestion
from .. import stem_rotation
from .question_validator import QuestionValidator

# Verdict ordering used to find worst distractor outcome.
_VERDICT_ORDER = {'reject': 0, 'flag': 1, 'accept': 2}

# Distractor-plausibility hard-reject (v3 Likert judge). The judge now emits a
# 5-point rating per distractor; schemas.likert_to_verdict maps 5/4→accept,
# 3→flag, 2/1→reject. A question is hard-rejected only when its worst distractor
# rates 'reject' — i.e. rating ≤ 2 (2 = off-topic/different subject, 1 =
# also-correct or absurd). Rating 3 ("weak / near-paraphrase") is now a flag,
# kept and surfaced for review — this replaces the old raw-float
# _DP_HARD_REJECT_BELOW = 0.35 floor and its 0.35–0.6 tolerance band. The v2
# float collapsed "absent from the passage" into "off-topic" and rejected ~55%
# of good same-domain distractors (measured offline against judge_labels.json).
# Answer-entailment rejects (a correctness gate) are unaffected.

logger = logging.getLogger(__name__)


def _format_subject(
    topic_concept: Optional[str],
    keywords: Optional[Sequence[str]],
) -> str:
    """Render the distractor judge's subject/domain slot from the topic data.

    The judge's band 2 ("off-topic") is a domain-MEMBERSHIP test, so the judge
    has to know what the domain is. Until v5 nothing was ever passed and the
    slot rendered "(infer the subject from the passage above)", leaving each
    model to invent the boundary — a narrow inference rejects, a broad one
    accepts, which is most of the measured zh/en judge divergence
    (see wiki/evaluations/distractor-judge-language-divergence-2026-08-16 §4).

    Source is the same topic concept + keyword list the prose writer was given,
    already translated into the target language, so the slot never reintroduces
    English into a zh/ja prompt. Returns '' when there is nothing to say, which
    restores the infer-from-passage fallback rather than asserting a bogus
    domain.
    """
    parts = [k.strip() for k in (keywords or []) if k and k.strip()]
    concept = (topic_concept or '').strip()
    if concept and parts:
        return f"{concept}: {', '.join(parts)}"
    return concept or ', '.join(parts)


# The validator rejects a question whose right answer is clearly the longest
# choice (question_validator.answer_length_error); saying so up front keeps
# those rejections, and the regeneration they cost, rare.
CHOICE_LENGTH_DIRECTIVE = (
    "CHOICE LENGTH: write all four choices at about the same length and in the "
    "same grammatical form. The correct answer must not be the longest choice."
)


class QuestionGenerator:
    """Generates comprehension questions using LLM."""

    # Question type descriptions for prompting (used only by the legacy
    # inline fallback below; the active path loads templates from the
    # prompt_templates table via the orchestrator).
    QUESTION_TYPE_PROMPTS = {
        'literal_detail': {
            'name': 'Literal Detail',
            'instruction': 'Ask about a specific fact or detail explicitly stated in the text. The answer should be directly findable in the passage.',
            'cognitive_level': 1
        },
        'vocabulary_context': {
            'name': 'Vocabulary in Context',
            'instruction': 'Ask about the meaning of a word or phrase as used in the passage. Focus on how context shapes meaning.',
            'cognitive_level': 1
        },
        'main_idea': {
            'name': 'Main Idea',
            'instruction': 'Ask about the central theme, main point, or overall purpose of the passage or a paragraph.',
            'cognitive_level': 2
        },
        'supporting_detail': {
            'name': 'Supporting Detail',
            'instruction': 'Ask about information that supports or explains the main ideas in the passage.',
            'cognitive_level': 2
        },
        'inference': {
            'name': 'Inference',
            'instruction': 'Ask about something not directly stated but that can be concluded from the information given.',
            'cognitive_level': 3
        },
        'author_purpose': {
            'name': 'Author Purpose/Tone',
            'instruction': 'Ask about why the author wrote the passage, their attitude, or the intended effect on readers.',
            'cognitive_level': 3
        }
    }

    def __init__(self, api_key: str = None, model: str = None):
        """Initialize the Question Generator.

        api_key is retained for backwards-compatible callers; the unified
        llm_service uses OPENROUTER_API_KEY from the environment.
        """
        cfg = get_test_gen_config()
        self.api_key = api_key or cfg.openrouter_api_key
        self.model = model or cfg.default_question_model
        self.api_call_count = 0
        # Owned validator so each question type is generated → judged →
        # validated as a unit inside generate_questions, and regenerated with
        # feedback on any rejection. The orchestrator's post-hoc
        # validate_all_questions then acts as a cheap idempotent safety net.
        self._validator = QuestionValidator()
        # Thread-local backing for `last_rejections` (see the property below).
        # TASK-737: the orchestrator owns ONE QuestionGenerator for the whole
        # batch run, and generate_questions() can now be called concurrently
        # for different tests (batch_test_workers > 1) on that same shared
        # instance — a plain `self.last_rejections` would let one test's
        # funnel-diagnostic overwrite another's mid-flight.
        self._thread_local = threading.local()
        logger.info(f"QuestionGenerator initialized with model: {self.model}")

    def _tl(self) -> threading.local:
        """Lazily-created thread-local store, tolerant of test doubles built
        via ``object.__new__(QuestionGenerator)`` (see
        tests/test_test_gen_fail_closed.py's ``_generator()``), which never
        run ``__init__`` and so never set ``self._thread_local``."""
        tl = self.__dict__.get('_thread_local')
        if tl is None:
            tl = threading.local()
            self.__dict__['_thread_local'] = tl
        return tl

    @property
    def last_rejections(self) -> List[Dict]:
        return getattr(self._tl(), 'last_rejections', [])

    @last_rejections.setter
    def last_rejections(self, value: List[Dict]) -> None:
        self._tl().last_rejections = value

    def generate_questions(
        self,
        prose: str,
        language_name: str,
        question_type_codes: List[str],
        difficulty: int = 5,
        prompt_templates: Optional[Dict[str, str]] = None,
        model_override: Optional[str] = None,
        seed: Optional[int] = None,
        language_id: Optional[int] = None,
        template_version: Optional[int] = None,
        db=None,
        topic_concept: Optional[str] = None,
        keywords: Optional[Sequence[str]] = None,
        language_code: Optional[str] = None,
        rotation_key: Optional[str] = None,
        recent_stems_by_type: Optional[Dict[str, Sequence[str]]] = None,
    ) -> List[Dict]:
        """Generate multiple questions for prose content.

        Returns a list of dicts with keys: question, choices, answer,
        correct_answer_index, type_code, distractor_types (optional).

        ``topic_concept`` and ``keywords`` are the (already translated) topic
        data the prose writer was given. They are joined by ``_format_subject``
        and handed to the distractor-plausibility judge as its subject/domain
        slot, so its off-topic band tests membership of a KNOWN domain instead
        of one the judge has to guess. Both optional — omitted, the judge falls
        back to inferring the subject from the passage.

        ``language_code`` (ISO code, e.g. 'zh') is an llm_calls observability
        tag, threaded straight to ``_generate_single_question``. Distinct from
        ``language_id`` above, which gates the judges and is only ever passed
        at difficulty > 2 — ``language_code`` is unconditional so low-difficulty
        question generation is still tagged.

        ``rotation_key`` (T1.1) is any stable identifier for the test being
        written — the orchestrator passes ``f'{topic_id}:{tier_id}'``, since
        the test row does not exist yet at this point. It selects one stem from
        each topic-independent type's phrasing pool, deterministically, so the
        same test regenerates to the same stem. Omitted, no stem is imposed.

        ``recent_stems_by_type`` (T1.2) maps question_type -> recently used
        stems for this language, passed to the prompt as a do-not-reuse list.
        A pool of six still repeats every sixth test; the recency list is what
        stops a learner meeting the same phrasing twice in a row.
        """
        logger.info(f"Generating {len(question_type_codes)} questions for {language_name} (diff={difficulty})")

        max_attempts = max(1, get_test_gen_config().question_regen_attempts)
        subject_keywords = _format_subject(topic_concept, keywords)

        questions: List[Dict] = []
        # Texts of the questions we have KEPT so far — the "what we already have"
        # signal fed to the next type so it avoids overlap.
        kept_texts: List[str] = []
        # Per-question rejection reasons for THIS run (judge hard-rejects AND
        # validator failures across all regen attempts), surfaced to the
        # orchestrator for funnel diagnostics. Reset on every call.
        self.last_rejections = []

        # TASK-737: question types are otherwise independent — they only
        # share the soft "avoid repeating a kept question" signal
        # (kept_texts) — so they fan out in waves instead of one type at a
        # time, each wave seeing everything every earlier wave kept.
        # WAVE_SIZE is capped at 2 rather than splitting into 2 waves of
        # ceil(n/2): a live diagnostic batch (5 question types, first
        # implementation used waves of 3+2) showed a real, structural increase
        # in "too similar" validator rejections — 3 types generated blind to
        # each other collide more than 2 do, and every within-wave collision
        # is now caught only by the (non-LLM) similarity check post hoc
        # instead of being avoided up front via kept_texts. Capping at 2
        # trades a little throughput for keeping that collision surface no
        # worse than the minimum any parallelism implies.
        # BatchModeThreadPoolExecutor, not a bare ThreadPoolExecutor:
        # _generate_validated_question's judge gate can raise
        # JudgeUnavailable, which must reach the caller from whatever thread
        # runs it (see judges/base.py).
        # T1.1/T1.2 — one directive per type, computed once. Both halves are
        # no-ops when their input is absent, so a caller that passes neither
        # gets exactly the previous prompt.
        stem_directives = {
            type_code: stem_rotation.build_directive(
                language_code,
                type_code,
                rotation_key or '',
                (recent_stems_by_type or {}).get(type_code),
            ) if rotation_key else ''
            for type_code in set(question_type_codes)
        }

        WAVE_SIZE = 2
        waves = self._build_waves(question_type_codes, WAVE_SIZE)
        # (original index, entry): questions are returned in the mix's order,
        # whatever wave each one was generated in.
        indexed_questions: List[Tuple[int, Dict]] = []

        for wave in waves:
            if not wave:
                continue
            kept_snapshot = list(kept_texts)  # frozen for this wave's parallel calls
            with BatchModeThreadPoolExecutor(max_workers=len(wave)) as pool:
                futures = {
                    pool.submit(
                        self._generate_validated_question,
                        prose=prose,
                        language_name=language_name,
                        question_type_code=type_code,
                        difficulty=difficulty,
                        kept_questions=kept_snapshot,
                        prompt_template=(
                            prompt_templates.get(type_code) if prompt_templates else None
                        ),
                        model_override=model_override,
                        seed=seed,
                        template_version=template_version,
                        language_id=language_id,
                        db=db,
                        max_attempts=max_attempts,
                        subject_keywords=subject_keywords,
                        language_code=language_code,
                        stem_directive=stem_directives.get(type_code, ''),
                    ): idx
                    for idx, type_code in wave
                }
                wave_results: Dict[int, Tuple] = {}
                for future in as_completed(futures):
                    idx = futures[future]
                    # JudgeUnavailable propagates through result() to the
                    # caller — a wave must abort the batch the same way the
                    # old serial loop did, not swallow it into a missing type.
                    wave_results[idx] = future.result()

            # Apply in the wave's original order, not completion order, so
            # kept_texts (and thus wave 2's context) is deterministic given
            # the same inputs.
            for idx, type_code in wave:
                q_entry, attempt_rejections = wave_results[idx]

                # Record every rejected attempt for the funnel diagnostic
                # (these are the original/per-attempt rejects, kept even when
                # a later attempt of the same type ultimately succeeds).
                if attempt_rejections:
                    self.last_rejections = self.last_rejections + attempt_rejections

                if q_entry is None:
                    continue

                indexed_questions.append((idx, q_entry))
                kept_texts.append(q_entry['question'])

        questions = [entry for _, entry in sorted(indexed_questions, key=lambda p: p[0])]
        logger.info(f"Generated {len(questions)}/{len(question_type_codes)} questions")
        return questions

    def _generate_validated_question(
        self,
        prose: str,
        language_name: str,
        question_type_code: str,
        difficulty: int,
        kept_questions: List[str],
        prompt_template: Optional[str] = None,
        model_override: Optional[str] = None,
        seed: Optional[int] = None,
        template_version: Optional[int] = None,
        language_id: Optional[int] = None,
        db=None,
        max_attempts: int = 2,
        subject_keywords: str = '',
        language_code: Optional[str] = None,
        stem_directive: str = '',
    ) -> Tuple[Optional[Dict], List[Dict]]:
        """Generate one question of a type, retrying with feedback on rejection.

        Closes the generate → judge → validate funnel for a SINGLE question type
        so a recoverable defect no longer aborts the whole test. Loops up to
        ``max_attempts``:

        1. ``_generate_single_question`` — passes ``kept_questions`` (overlap
           context) and an accumulating ``avoid_context`` of prior rejected
           attempts for this type (see ``_append_avoid``).
        2. Judge gate (only when ``db`` + ``language_id`` are supplied): on hard
           reject, fold the reason into ``avoid_context`` and retry.
        3. Validator gate (always): on fail, fold the error into
           ``avoid_context`` and retry.
        4. On pass, return the question.

        Returns ``(q_entry | None, attempt_rejections)`` where
        ``attempt_rejections`` is the list of per-attempt rejection diagnostic
        records ``{type_code, stage, confidence, reason}`` for this type, which
        the caller folds into ``last_rejections``.
        """
        avoid_context = ""
        attempt_rejections: List[Dict] = []

        for attempt in range(1, max_attempts + 1):
            try:
                question = self._generate_single_question(
                    prose=prose,
                    language_name=language_name,
                    question_type_code=question_type_code,
                    difficulty=difficulty,
                    previous_questions=kept_questions,
                    prompt_template=prompt_template,
                    model_override=model_override,
                    seed=seed,
                    template_version=template_version,
                    avoid_context=avoid_context,
                    language_code=language_code,
                    stem_directive=stem_directive,
                )
            except Exception as e:
                # call_llm already retries transient API errors via tenacity, so
                # anything here is exhausted-transient or a hard schema failure.
                # No usable text to fold into feedback — just retry within budget.
                logger.error(
                    "Attempt %d/%d: failed to generate %s: %s: %s",
                    attempt, max_attempts, question_type_code,
                    type(e).__name__, e,
                )
                continue

            q_entry = {
                'question': question.question_text,
                'choices': question.choices,
                'answer': question.answer,
                'correct_answer_index': question.correct_answer_index,
                'type_code': question_type_code,
            }
            if question.distractor_types:
                q_entry['distractor_types'] = question.distractor_types

            # --- Judge gate (only when caller passes db + language_id) ---
            # Failure mode: safe_accept() when serving, so a dead judge never
            # blocks a learner. Inside batch_mode() the same outage raises
            # JudgeUnavailable instead — deliberately OUTSIDE the try above, so
            # the retry loop cannot turn a judge outage into two wasted
            # regeneration attempts and a quietly missing question.
            if db is not None and language_id is not None:
                judged_entry, rejection = self._apply_judges(
                    q_entry=q_entry,
                    prose=prose,
                    db=db,
                    language_id=language_id,
                    type_code=question_type_code,
                    subject_keywords=subject_keywords,
                )
                if judged_entry is None:
                    if rejection:
                        attempt_rejections.append(rejection)
                        avoid_context = self._append_avoid(
                            avoid_context, question.question_text,
                            rejection.get('reason') or 'judge rejected',
                        )
                    logger.info(
                        "Attempt %d/%d: %s judge-rejected, "
                        "regenerating with feedback",
                        attempt, max_attempts, question_type_code,
                    )
                    continue
                q_entry = judged_entry

            # --- Validator gate (structure, content, overlap vs kept) ---
            is_valid, error = self._validator.validate_question(
                q_entry, prose, kept_questions
            )
            if not is_valid:
                attempt_rejections.append({
                    'type_code': question_type_code,
                    'stage': 'validator',
                    'confidence': None,
                    'reason': error,
                })
                avoid_context = self._append_avoid(
                    avoid_context, question.question_text,
                    error or 'failed validation',
                )
                logger.info(
                    "Attempt %d/%d: %s validator-rejected (%s), "
                    "regenerating with feedback",
                    attempt, max_attempts, question_type_code, error,
                )
                continue

            # Passed both gates. Shuffle last: judge flags name distractors by
            # text, so they are unaffected by the order of the choices.
            return self._shuffle_choices(q_entry), attempt_rejections

        # Budget exhausted without a surviving question for this type.
        logger.warning(
            "Exhausted %d attempt(s) for %s — no surviving question",
            max_attempts, question_type_code,
        )
        return None, attempt_rejections

    @staticmethod
    def _build_waves(
        question_type_codes: List[str], wave_size: int,
    ) -> List[List[Tuple[int, str]]]:
        """Split the mix into waves of at most ``wave_size`` (index, type) pairs,
        never putting the same type twice in one wave.

        Calls in one wave cannot see each other's output, so two calls for the
        same type get the same prompt. A provider without sampling control
        (the claude-cli transport ignores temperature) then returns the same
        question twice and the validator rejects one as 100% similar. Putting
        repeats of a type in later waves lets them see the earlier question in
        ``kept_texts``. Order within the mix is kept as far as this allows.
        """
        pending = list(enumerate(question_type_codes))
        waves: List[List[Tuple[int, str]]] = []
        while pending:
            wave: List[Tuple[int, str]] = []
            rest: List[Tuple[int, str]] = []
            seen: set = set()
            for idx, code in pending:
                if len(wave) < wave_size and code not in seen:
                    wave.append((idx, code))
                    seen.add(code)
                else:
                    rest.append((idx, code))
            waves.append(wave)
            pending = rest
        return waves

    @staticmethod
    def _shuffle_choices(q_entry: Dict) -> Dict:
        """Return a copy of ``q_entry`` with its choices in a shuffled order.

        Writers tend to put the answer in one position (claude-cli put it first
        every time), and nothing downstream reorders the choices, so the
        position would give the answer away. The order is seeded from the
        question's own text, so the same question always gets the same order.
        ``distractor_types`` is permuted with the choices and
        ``correct_answer_index`` is recomputed from ``answer``.
        """
        choices = list(q_entry.get('choices') or [])
        answer = q_entry.get('answer')
        if len(choices) < 2 or answer not in choices:
            return q_entry
        digest = hashlib.sha256(
            json.dumps([q_entry.get('question'), choices], ensure_ascii=False).encode('utf-8')
        ).digest()
        order = list(range(len(choices)))
        random.Random(digest).shuffle(order)
        shuffled = dict(q_entry)
        shuffled['choices'] = [choices[i] for i in order]
        types = q_entry.get('distractor_types')
        if isinstance(types, list) and len(types) == len(choices):
            shuffled['distractor_types'] = [types[i] for i in order]
        shuffled['correct_answer_index'] = shuffled['choices'].index(answer)
        return shuffled

    @staticmethod
    def _append_avoid(avoid_context: str, question_text: str, reason: str) -> str:
        """Append one rejected-attempt line to the accumulating avoid context."""
        line = f'- "{question_text}" -> rejected: {reason}'
        return f"{avoid_context}\n{line}" if avoid_context else line

    def _generate_single_question(
        self,
        prose: str,
        language_name: str,
        question_type_code: str,
        difficulty: int,
        previous_questions: List[str],
        prompt_template: Optional[str] = None,
        model_override: Optional[str] = None,
        seed: Optional[int] = None,
        template_version: Optional[int] = None,
        avoid_context: str = "",
        language_code: Optional[str] = None,
        stem_directive: str = "",
    ) -> MCQuestion:
        """Generate a single question of specified type.

        Returns the validated MCQuestion. Raises ValidationError if both
        the initial LLM call and the schema-aware repair retry produce
        malformed output (e.g. answer not in choices, fewer than 4 choices).

        ``avoid_context`` (optional) is a pre-formatted block of this type's
        previously rejected attempts + reasons; when non-empty it is appended to
        the prompt so the regen avoids repeating the same mistake. Appending in
        code (rather than a template placeholder) keeps this migration-free for
        both the DB-template and legacy inline paths.
        """
        model = model_override or self.model

        if prompt_template:
            prompt = prompt_template.format(
                prose=prose,
                difficulty=difficulty,
                previous_questions='; '.join(previous_questions) if previous_questions else 'None',
                language=language_name,
            )
        else:
            prompt = self._build_question_prompt(
                prose,
                language_name,
                question_type_code,
                previous_questions,
            )

        # Appended in code, like avoid_context below, so it reaches both the
        # DB-template and the legacy inline prompt without a migration.
        if stem_directive:
            prompt = f"{prompt}\n\n{stem_directive}"
        prompt = f"{prompt}\n\n{CHOICE_LENGTH_DIRECTIVE}"

        if avoid_context:
            prompt = (
                f"{prompt}\n\n"
                "PREVIOUS REJECTED ATTEMPTS FOR THIS QUESTION TYPE — "
                "do NOT repeat these mistakes:\n"
                f"{avoid_context}\n"
                "Write a different question of the same type that avoids the "
                "issue(s) above."
            )

        logger.debug(f"Prompt for {question_type_code}: {len(prompt)} chars")

        try:
            question = call_llm(
                prompt,
                model=model,
                temperature=get_test_gen_config().question_temperature,
                response_format='json_object',
                schema=MCQuestion,
                seed=seed,
                timeout=30,
                pipeline='test_gen',
                task_name=f'question_{question_type_code}',
                template_version=template_version,
                language_code=language_code,
            )
        except ValidationError as e:
            logger.error(
                f"Question schema validation failed (after repair) for "
                f"{question_type_code}: {e.errors()[0]['msg'] if e.errors() else e}"
            )
            raise
        except Exception as e:
            logger.error(f"Question generation failed for {question_type_code}: {e}")
            raise

        self.api_call_count += 1
        logger.info(f"Generated {question_type_code} question (answer_index={question.correct_answer_index})")
        return question

    def _build_question_prompt(
        self,
        prose: str,
        language: str,
        question_type_code: str,
        previous_questions: List[str]
    ) -> str:
        """Build legacy inline prompt for question generation.

        Used only when no DB template is supplied for the question type;
        the active code path passes templates from prompt_templates via the
        orchestrator.
        """
        type_info = self.QUESTION_TYPE_PROMPTS.get(
            question_type_code,
            {'name': 'General', 'instruction': 'Ask a comprehension question.', 'cognitive_level': 1}
        )

        previous_text = '; '.join(previous_questions) if previous_questions else 'None'

        return f"""Generate a multiple-choice comprehension question in {language}.

PASSAGE:
{prose}

QUESTION TYPE: {type_info['name']}
INSTRUCTION: {type_info['instruction']}

PREVIOUSLY ASKED QUESTIONS: {previous_text}

Requirements:
1. Write the question and ALL choices ONLY in {language}. Do not use English.
2. Create exactly 4 answer choices, all distinct.
3. Exactly one choice is correct.
4. Each incorrect choice (distractor) is tagged with a type:
   - "semantic": plausible word/phrase that is wrong in meaning
   - "grammatical": correct word used in wrong grammatical form
   - "contextual": correct word/phrase used in wrong context or register
5. Avoid questions similar to previously asked ones.
6. Match the cognitive level ({type_info['cognitive_level']}/3) in complexity.

Return ONLY valid JSON in this exact shape:
{{
    "question_text": "Your question text in {language}",
    "choices": ["Choice 1", "Choice 2", "Choice 3", "Choice 4"],
    "answer": "The correct choice (must exactly match one element of choices)",
    "explanation": "Brief explanation of why the correct answer is correct",
    "distractor_types": ["semantic", null, "contextual", "grammatical"]
}}

The `answer` field must reproduce one of the four `choices` strings verbatim.
The `distractor_types` array uses null for the correct choice's slot.
"""

    def _apply_judges(
        self,
        q_entry: Dict,
        prose: str,
        db,
        language_id: int,
        type_code: str,
        subject_keywords: str = '',
    ) -> Tuple[Optional[Dict], Optional[Dict]]:
        """Run answer-entailment and distractor-plausibility judges on a question.

        Returns ``(q_entry, None)`` on accept/flag — the (possibly annotated)
        q_entry dict — or ``(None, rejection)`` when a judge hard-rejects the
        question, where ``rejection`` is a diagnostic record
        ``{type_code, stage, confidence, reason}`` collected by the caller into
        ``last_rejections``. Attaches ``_judge_flags`` to the dict when one or
        more judges flag (but do not reject) the question.

        Failure contract, which depends on where the call came from:

        * **Serving** (the default) — judges return ``safe_accept()`` on any
          internal error, so this method does not raise and does not block. A
          learner waiting on a session must never be blocked by a dead judge.
        * **Inside a generation batch** (``batch_mode()``, entered by
          ``TestGenerationOrchestrator.run``/``run_batch``) — a judge *outage*
          raises ``JudgeUnavailable`` **through** this method by design, so the
          batch aborts rather than writing unjudged questions. Callers must not
          swallow it; see the orchestrator's ``except JudgeUnavailable: raise``
          clauses.

        An outage is a template that will not load, an LLM call that fails, or
        a response unusable as a whole. A single missing or unparseable
        per-distractor rating is *not* an outage: those go through
        ``accept_item``, which never raises even in batch mode, because
        aborting a large batch over one bad rating is the worse failure.
        """
        # Lazy imports avoid a circular dependency:
        #   question_generator → answer_entailment → test_generation.schemas
        #   → test_generation.__init__ → orchestrator → question_generator
        from services.exercise_generation.judges.answer_entailment import (
            judge_answer_entailment,
        )
        from services.exercise_generation.judges.distractor_plausibility import (
            judge_distractor_plausibility,
        )

        question_text = q_entry['question']
        answer        = q_entry['answer']
        distractors   = [c for c in q_entry['choices'] if c != answer]

        # --- Answer entailment ---
        ae = judge_answer_entailment(
            db=db,
            passage=prose,
            question_text=question_text,
            answer=answer,
            language_id=language_id,
        )
        if ae.verdict == 'reject':
            # ``confidence`` is the 1-5 Likert rating on the llm backend and
            # None on jev, whose score is ``probability`` (P(yes), 0-1).
            logger.info(
                "Judge rejected %s answer (%s=%s): %s",
                type_code,
                'p_yes' if ae.probability is not None else 'rating',
                ae.probability if ae.probability is not None else ae.confidence,
                ae.reason,
            )
            return None, {
                'type_code': type_code,
                'stage': 'answer_entailment',
                'confidence': ae.confidence,
                'probability': ae.probability,
                'backend': ae.backend,
                'reason': ae.reason,
            }

        # --- Distractor plausibility ---
        dp_outcomes = judge_distractor_plausibility(
            db=db,
            passage=prose,
            question_text=question_text,
            answer=answer,
            distractors=distractors,
            language_id=language_id,
            type_code=type_code,
            keywords=subject_keywords,
        )
        worst_dp = min(
            dp_outcomes,
            key=lambda o: _VERDICT_ORDER.get(o.verdict, 2),
            default=None,
        )
        # v7 two-axis (TASK-719): 'reject' == the worst distractor is off the
        # passage's subject (fit ≤ 2) or is itself arguably correct
        # (confusability 5). Band 3 on either axis is the judge saying it is not
        # confident, which maps to 'flag' (kept + surfaced for review), so a
        # 'reject' verdict is a genuine hard reject. `confidence` carries the
        # binding axis's 1-5 rating and `flag_axes` names that axis — record it,
        # because "rejected at 2" means nothing without knowing which axis.
        if worst_dp and worst_dp.verdict == 'reject':
            logger.info(
                "Judge rejected %s distractors (%s=%s): %s",
                type_code, '+'.join(worst_dp.flag_axes) or 'rating',
                worst_dp.confidence, worst_dp.reason,
            )
            return None, {
                'type_code': type_code,
                'stage': 'distractor_plausibility',
                'confidence': worst_dp.confidence,
                'axes': worst_dp.axes,
                'flag_axes': list(worst_dp.flag_axes),
                'reason': worst_dp.reason,
            }

        # --- Collect flags ---
        judge_flags: Dict = {}
        if ae.verdict == 'flag':
            judge_flags['answer_entailment'] = {
                'confidence': ae.confidence,
                'probability': ae.probability,
                'backend': ae.backend,
                'reason': ae.reason,
            }
        flagged_dp = [
            (d, o) for d, o in zip(distractors, dp_outcomes)
            if o.verdict == 'flag'
        ]
        if flagged_dp:
            # `flag_axes` is TASK-720's payload: the review band now means "the
            # judge is not confident", and a reviewer needs to know which
            # question it was unsure about — the subject fit or the confusion
            # with the correct answer. Both axis ratings ride along in `axes`.
            judge_flags['distractor_plausibility'] = [
                {
                    'distractor': d,
                    'confidence': o.confidence,
                    'axes': o.axes,
                    'flag_axes': list(o.flag_axes),
                    'reason': o.reason,
                }
                for d, o in flagged_dp
            ]
        if judge_flags:
            q_entry['_judge_flags'] = judge_flags

        return q_entry, None

    def reset_call_count(self) -> None:
        """Reset the API call counter."""
        self.api_call_count = 0
