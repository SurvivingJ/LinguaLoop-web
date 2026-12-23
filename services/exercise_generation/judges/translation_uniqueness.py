"""Translation question check: is this "pick the translation" item fair?

A multiple-choice translation question works only when the keyed answer is a
right translation, every other option is a wrong one, and no option gives
itself away. One model call answers all of this, per question:

* ``answer_ok``: the keyed answer is an accurate translation of the sentence.
* ``rating`` per wrong option, 1-5, in the direction of *keep*:

      5 = clearly NOT an acceptable translation  -> a good wrong option
      1 = a fully acceptable rendering           -> also correct, must go

  Writing it the intuitive way round would keep exactly the options this check
  exists to remove, and the question would still look well formed, so the
  direction is asserted in tests/test_translation_uniqueness_judge.py.
* ``tense_only`` per wrong option: true when it says the same thing at another
  time. The rating alone let many of these through, so it is asked separately.
* ``natural`` per wrong option: false when the option is ungrammatical,
  contradicts itself or is in the wrong language, so that a learner can rule it
  out without reading the sentence.

There is no fail-open path. ``JudgeUnavailable`` means the model could not be
reached; ``UnreadableVerdict`` means it answered but not for every option.
Neither ever counts as a pass. ``services/translation_questions.py`` is the
caller: it runs this over every live question and repairs the ones that fail.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from services import language_registry
from services.llm_service import call_llm
from services.prompt_service import get_template_config  # noqa: F401 (resolved by the runner)

from .base import (
    JudgeSpec, JudgeUnavailable, ask_judge, llm_call_kwargs, log_verdict, numbered,
    log_judge_verdict,  # noqa: F401 (resolved by the runner)
)

logger = logging.getLogger(__name__)

_cfg_cache: dict[int, dict] = {}                 # language_id -> cfg dict

# A wrong option must be rated at least this. A learner should lose the mark only
# for something clearly wrong; most options rated 4 were close rewordings when
# read by hand (2026-12-23).
MIN_RATING = 5


class UnreadableVerdict(ValueError):
    """The model answered, but not with a verdict for the answer and every option."""


@dataclass(frozen=True)
class OptionVerdict:
    text: str
    rating: float
    tense_only: bool
    natural: bool
    reason: str = ''

    @property
    def fault(self) -> str | None:
        if self.rating < MIN_RATING:
            return 'also_correct'
        if self.tense_only:
            return 'tense_only'
        return None if self.natural else 'giveaway'


@dataclass(frozen=True)
class QuestionVerdict:
    answer_ok: bool
    options: tuple[OptionVerdict, ...]
    model: str
    version: int

    @property
    def good_options(self) -> list[str]:
        return [o.text for o in self.options if o.fault is None]

    @property
    def faults(self) -> list[str]:
        found = {o.fault for o in self.options if o.fault}
        if not self.answer_ok:
            found.add('wrong_answer')
        return sorted(found)


def _ask(spec, prompt, cfg, language_id):
    return call_llm(prompt, **llm_call_kwargs(spec, cfg, language_id))


_SPEC = JudgeSpec(
    name='translation_uniqueness', module=__name__,
    task_name='judge_translation_uniqueness',    # label in llm_calls
    pt_name='translation_uniqueness_judge',      # task_name in prompt_templates
    ask=_ask,
)


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ('true', 'false'):
        return value.strip().lower() == 'true'
    raise UnreadableVerdict(f'expected true or false, got {value!r}')


def _read_option(result: dict, number: int, text: str) -> OptionVerdict:
    entry = result.get(str(number))
    if not isinstance(entry, dict):
        raise UnreadableVerdict(f'no verdict for option {number}')
    try:
        rating = float(entry.get('rating'))
    except (TypeError, ValueError):
        raise UnreadableVerdict(f'no rating for option {number}') from None
    if not 1 <= rating <= 5:
        raise UnreadableVerdict(f'rating {rating} for option {number} is not 1-5')
    return OptionVerdict(text, rating, _as_bool(entry.get('tense_only')), _as_bool(entry.get('natural')),
                         str(entry.get('reason') or '')[:200])


def check_translation_question(
    db,
    tl_sentence: str,
    correct_translation: str,
    wrong_options: list[str],
    language_id: int,
    nl_language_code: str,
) -> QuestionVerdict:
    """Judge one question. ``nl_language_code`` is the language of the options."""
    if not wrong_options:
        raise ValueError('a question needs at least one wrong option to check')
    reply = ask_judge(
        _SPEC, db, language_id,
        lambda template: template.format(
            tl_sentence=tl_sentence,
            correct_translation=correct_translation,
            nl_language=language_registry.get(nl_language_code).display,
            candidates_numbered=numbered(wrong_options),
        ),
    )
    if not reply.ok:
        raise JudgeUnavailable(f'translation question check could not run: {reply.error}')
    verdict = QuestionVerdict(
        answer_ok=_as_bool(reply.result.get('answer_ok')),
        options=tuple(_read_option(reply.result, i, text)
                      for i, text in enumerate(wrong_options, 1)),
        model=reply.model, version=reply.version,
    )
    log_verdict(_SPEC, reply.model, 'reject' if verdict.faults else 'accept',
                min(o.rating for o in verdict.options))
    return verdict


__all__ = [
    'MIN_RATING', 'JudgeUnavailable', 'OptionVerdict', 'QuestionVerdict', 'UnreadableVerdict',
    'check_translation_question',
]
