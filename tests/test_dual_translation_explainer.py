"""The Application-layer guard the single-call grader applies to its model's
own explanation before showing it (TASK-630 §6c, ``explainer._validated_application``).

The separate Explainer model call these checks were first written for was
removed with the v2 grader (2026-12-21); the guard itself is unchanged.
"""

import pytest

from services.dual_translation import explainer

LF, CF = 'lives', 'has lived'


def test_valid_application_is_kept_trimmed():
    text = '  "lives" should be "has lived": the state began in the past and continues.  '
    assert explainer._validated_application(text, LF, CF) == text.strip()


@pytest.mark.parametrize('text', [
    None,
    '',
    '   ',
    'The word "lives" ' + ('x' * 300),                                  # over the length cap
    'This tense choice matters for the meaning of the whole sentence.',  # names neither form
    'Because of "lives" your accuracy is 3/4 here.',                     # score-like digits
    'The word "lives" is wrong.\nUse "has lived" instead.',              # two paragraphs
])
def test_rejected_application_is_none(text):
    assert explainer._validated_application(text, LF, CF) is None


def test_corrected_form_mention_alone_is_enough():
    text = 'You need "has lived" to express the continuing state.'
    assert explainer._validated_application(text, LF, CF) == text


def test_length_cap_is_the_documented_one():
    at_cap = '"lives" ' + 'x' * (explainer.MAX_APPLICATION_CHARS - len('"lives" '))
    assert explainer._validated_application(at_cap, LF, CF) == at_cap
    assert explainer._validated_application(at_cap + 'x', LF, CF) is None
