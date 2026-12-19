"""The right answer may not stand out as the longest choice (code review 2026-12-11)."""

from services.test_generation.agents.question_generator import CHOICE_LENGTH_DIRECTIVE
from services.test_generation.agents.question_validator import (
    QuestionValidator,
    answer_length_error,
    choice_length,
)


def _q(answer, wrong):
    return {'question': 'What does the passage say?', 'choices': [answer, *wrong], 'answer': answer}


def test_choice_length_ignores_spaces_and_punctuation():
    assert choice_length('三本目。') == 3
    assert choice_length(' a big, red dog. ') == 10   # a + big + red + dog


def test_clearly_longest_answer_is_rejected():
    ok, error = QuestionValidator().validate_question(
        _q('He moved to the coast to look after his ageing parents',
           ['He moved for work', 'He wanted a change', 'He disliked the city']),
        'prose')
    assert not ok and 'longest' in error


def test_answer_within_twenty_percent_passes():
    assert answer_length_error('in the spring', ['in the spring', 'in the autumn',
                                                 'at midwinter', 'every other year']) is None


def test_one_character_gap_in_short_cjk_choices_passes():
    assert answer_length_error('三本目', ['三本目', '二本', '四本', '五本']) is None


def test_long_cjk_answer_is_rejected():
    assert answer_length_error('因为他想照顾年迈的父母',
                               ['因为工作', '想换环境', '不喜欢城市']) is not None


def test_shorter_answer_passes():
    assert answer_length_error('yes', ['yes', 'not at all', 'only sometimes', 'never once']) is None


def test_prompt_directive_names_the_rule():
    assert 'longest' in CHOICE_LENGTH_DIRECTIVE
