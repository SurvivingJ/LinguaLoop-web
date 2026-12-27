"""scripts/write_test_explanations.py: the checks and the write-review loop, without a model."""
import json

import pytest

from scripts import write_test_explanations as w

GOOD = 'The passage says “台所のテーブル” (the kitchen table), so it was not the living room.'


def _test():
    return {'language_id': 3, 'transcript': '女の子は熱いスープを台所のテーブルに置きました。', 'questions': [
        {'n': 1, 'id': 'a', 'text': 'どこに置きましたか。', 'choices': ['台所のテーブル', '居間'], 'answer': '台所のテーブル'},
        {'n': 2, 'id': 'b', 'text': '何を置きましたか。', 'choices': ['スープ', 'お茶'], 'answer': 'スープ'}]}


@pytest.mark.parametrize('text, problem', [
    (GOOD, None),
    ('Too short.', 'characters'),
    (GOOD + ' Option B is wrong.', 'position'),
    (GOOD + ' The second option is wrong.', 'position'),
    ('The passage says “台所の棚” (the kitchen shelf), so that is right.', 'not in the passage'),
    ('台所のテーブルに置いたと書いてあるので、居間ではありません。これが理由です。', 'English'),
])
def test_find_problems(text, problem):
    t = _test()
    found = w.find_problems(text, t, t['questions'][0])
    assert (not found) if problem is None else (problem in found[0])


def test_a_rejected_text_is_written_again_and_an_unsupported_answer_is_left_out():
    t, asked = _test(), []
    replies = iter([
        {'items': [{'n': 1, 'explanation': GOOD, 'supported': True}, {'n': 2, 'explanation': GOOD, 'supported': False}]},
        {'items': [{'n': 1, 'problem': 'wrong translation', 'supported': True}]},
        {'items': [{'n': 1, 'explanation': GOOD, 'supported': True}]},
        {'items': [{'n': 1, 'problem': None, 'supported': True}]},
    ])

    def ask(model, system, prompt):
        asked.append(prompt)
        return json.dumps(next(replies))
    w.explain(t, ask=ask)
    assert (t['done'], t['unsupported'], t['failed']) == ({1: GOOD}, [2], {})
    assert 'wrong translation' in asked[2]


def test_every_question_must_be_answered():
    with pytest.raises(ValueError):
        w.parse_items('{"items": [{"n": 1}]}', {1, 2})


def test_a_single_question_keeps_its_own_number():
    assert w.parse_items('{"items": [{"n": 1, "problem": null}]}', {4}) == {4: {'n': 1, 'problem': None}}
