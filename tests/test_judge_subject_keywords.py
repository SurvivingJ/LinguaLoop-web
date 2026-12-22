"""The distractor judge's subject/domain slot (prompt {5}).

Production deliberately leaves the slot empty, so it renders the fallback
"(infer the subject from the passage above)": supplying the topic concept +
keywords was measured (2026-08-16) to TIGHTEN the judge's off-topic band and
raise ja rejects, so the gated plumbing that fed it was removed. These tests
pin that the slot still renders the fallback end to end (a blank domain line
would make band 2 unanswerable), that the judge API still fills the slot when
a caller passes keywords explicitly (measurement scripts do), and that the
type slot carries the type_code string.

See wiki/evaluations/distractor-judge-language-divergence-2026-08-16.
"""

from unittest.mock import MagicMock, patch


import services.exercise_generation.judges.distractor_plausibility as dp_mod
import services.test_generation.agents.question_generator as qg_mod
from services.exercise_generation.judges.base import JudgeOutcome
from services.exercise_generation.judges.distractor_plausibility import (
    judge_distractor_plausibility,
)
from services.test_generation.agents.question_generator import QuestionGenerator
from services.test_generation.schemas import (
    DistractorPlausibilityVerdict,
    MCQuestion,
)

# Mirrors the live v5 row's slot layout: the judge fills six positional args
# and {4}/{5} are the two this file is about.
FAKE_TEMPLATE = (
    'passage={0}\nquestion={1}\nanswer={2}\ndistractors={3}\n'
    'TYPE={4}\nSUBJECT={5}\n'
)


def _cfg():
    return {'template': FAKE_TEMPLATE, 'model': 'vendor/model', 'version': 5}


def _capture_judge_prompt(**judge_kwargs):
    """Run the judge against a stub LLM and return the prompt it rendered."""
    seen = {}

    def fake_call_llm(prompt, **kw):
        seen['prompt'] = prompt
        return DistractorPlausibilityVerdict(
            per_distractor=[5, 5, 5], reasons=['a', 'b', 'c'])

    with patch.object(dp_mod, '_load_cfg', return_value=_cfg()), \
         patch.object(dp_mod, 'call_llm', side_effect=fake_call_llm), \
         patch.object(dp_mod, 'log_judge_verdict', lambda **kw: None):
        judge_distractor_plausibility(
            db=MagicMock(), passage='p', question_text='q?', answer='a',
            distractors=['d1', 'd2', 'd3'], language_id=1, **judge_kwargs,
        )
    return seen['prompt']


def test_empty_subject_restores_the_infer_from_passage_fallback():
    """No topic data must mean "infer it", never an assertion of a blank
    domain — a blank domain line would make band 2 unanswerable."""
    prompt = _capture_judge_prompt(type_code='literal_detail', keywords='')
    assert 'SUBJECT=(infer the subject from the passage above)' in prompt


# ---------------------------------------------------------------------------
# The judge fills both slots when given them
# ---------------------------------------------------------------------------

def test_keywords_render_into_the_subject_slot():
    prompt = _capture_judge_prompt(
        type_code='vocabulary_context', keywords='Aviation: runway, altitude')
    assert 'SUBJECT=Aviation: runway, altitude' in prompt


def test_type_code_renders_as_the_string_not_an_id():
    """The type-conditional rubric in v5 matches on the literal type_code, so
    a bare integer (what the old measurement harness passed) would match no
    bullet at all."""
    prompt = _capture_judge_prompt(
        type_code='vocabulary_context', keywords='kw')
    assert 'TYPE=vocabulary_context' in prompt


# ---------------------------------------------------------------------------
# End to end — the regression guard
# ---------------------------------------------------------------------------

def test_subject_slot_renders_the_fallback_end_to_end():
    """Drive the real `generate_questions` entry point the orchestrator calls
    and assert the judge prompt's subject slot is the infer-from-passage
    fallback — never a blank domain, never the topic line whose measured
    effect was tighter rejects."""
    seen = {}

    def fake_judge_llm(prompt, **kw):
        seen['prompt'] = prompt
        return DistractorPlausibilityVerdict(
            per_distractor=[5, 5, 5], reasons=['a', 'b', 'c'])

    question = MCQuestion(
        question_text='What does the passage say?',
        choices=['right', 'wrong1', 'wrong2', 'wrong3'],
        answer='right',
        correct_answer_index=0,
    )

    with patch.object(qg_mod, 'call_llm', return_value=question), \
         patch.object(dp_mod, '_load_cfg', return_value=_cfg()), \
         patch.object(dp_mod, 'call_llm', side_effect=fake_judge_llm), \
         patch.object(dp_mod, 'log_judge_verdict', lambda **kw: None), \
         patch('services.exercise_generation.judges.answer_entailment.'
               'judge_answer_entailment',
               return_value=JudgeOutcome(
                   verdict='accept', confidence=1.0, reason='ok')), \
         patch.object(qg_mod.QuestionValidator, 'validate_question',
                      return_value=(True, None)):
        QuestionGenerator().generate_questions(
            prose='Some passage about composting.',
            language_name='Chinese',
            question_type_codes=['vocabulary_context'],
            prompt_templates={'vocabulary_context': 'tpl'},
            language_id=1,
            db=MagicMock(),
        )

    prompt = seen['prompt']
    assert 'SUBJECT=(infer the subject from the passage above)' in prompt, prompt
    assert 'TYPE=vocabulary_context' in prompt
