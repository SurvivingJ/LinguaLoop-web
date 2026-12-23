"""The translation question check: what counts as fair, and that no outage counts as a pass.

The rating runs in the direction of keep (5 = good wrong option, 1 = also
correct). Read the other way round, the check would keep exactly the options it
exists to remove, so the direction is asserted here.
"""

import re
from pathlib import Path

import pytest

from services.exercise_generation.judges import translation_uniqueness as judge
from services.exercise_generation.judges.base import JudgeUnavailable

ZH = 1
SENTENCE, ANSWER = '我每天早上都喝咖啡。', 'I drink coffee every morning.'
MIGRATION = Path(__file__).parent.parent / 'migrations' / 'translation_question_check_prompts.sql'


@pytest.fixture()
def ask(monkeypatch):
    """Call the check with a fixed model reply; returns (verdict, prompt)."""
    judge._cfg_cache.clear()
    monkeypatch.setattr(judge, 'log_judge_verdict', lambda **kw: None)
    monkeypatch.setattr(judge, 'get_template_config', lambda db, task, lang: {
        'template': '{tl_sentence}|{correct_translation}|{nl_language}|{candidates_numbered}',
        'model': 'm', 'provider': 'openrouter', 'version': 3})
    prompts = []

    def _ask(reply, wrong=('a', 'b')):
        def call(prompt, **kwargs):
            prompts.append(prompt)
            if isinstance(reply, Exception):
                raise reply
            return reply
        monkeypatch.setattr(judge, 'call_llm', call)
        return judge.check_translation_question(None, SENTENCE, ANSWER, list(wrong), ZH, 'en')
    _ask.prompts = prompts
    yield _ask
    judge._cfg_cache.clear()


def reply(*options, answer_ok=True):
    return {'answer_ok': answer_ok, **{
        str(i): {'rating': rating, 'tense_only': False, 'natural': natural, 'reason': 'r'}
        for i, (rating, natural) in enumerate(options, 1)}}


@pytest.mark.parametrize('rating,fault', [
    (5, None), (4, 'also_correct'), (3, 'also_correct'), (2, 'also_correct'), (1, 'also_correct')])
def test_a_high_rating_keeps_the_option_and_a_low_one_faults_it(ask, rating, fault):
    assert ask(reply((rating, True)), wrong=['a']).options[0].fault == fault


def test_an_option_that_gives_itself_away_is_a_fault(ask):
    verdict = ask(reply((5, False), (5, True)))
    assert verdict.faults == ['giveaway']
    assert verdict.good_options == ['b']


def test_an_option_that_only_changes_the_tense_is_a_fault_whatever_its_rating(ask):
    answer = reply((5, True), (5, True))
    answer['1']['tense_only'] = True
    assert ask(answer).faults == ['tense_only']


def test_a_wrong_answer_is_a_fault_even_when_the_options_are_good(ask):
    assert ask(reply((5, True), (5, True), answer_ok=False)).faults == ['wrong_answer']


def test_the_prompt_names_the_sentence_answer_language_and_every_option(ask):
    ask(reply((5, True), (5, True)))
    assert ask.prompts == [f'{SENTENCE}|{ANSWER}|English|1. a\n2. b']


@pytest.mark.parametrize('bad', [
    reply((5, True)),                                                    # option 2 missing
    {'answer_ok': True, '1': {'rating': 5}, '2': {'rating': 5}},          # the older reply shape
    {k: v for k, v in reply((5, True), (5, True)).items() if k != 'answer_ok'},
    {'answer_ok': True, '1': {'rating': 5, 'natural': True}, '2': {'rating': 5, 'natural': True}},
    reply(('high', True), (5, True)),
    reply((9, True), (5, True)),
])
def test_an_incomplete_reply_is_never_a_pass(ask, bad):
    with pytest.raises(judge.UnreadableVerdict):
        ask(bad)


@pytest.mark.parametrize('bad', [RuntimeError('key expired'), ['not', 'a', 'dict']])
def test_an_outage_is_never_a_pass(ask, bad):
    with pytest.raises(JudgeUnavailable):
        ask(bad)


def _templates():
    found = re.findall(r"VALUES \('(\w+)', (\d), \d, true.*?\$PROMPT\$(.*?)\$PROMPT\$",
                       MIGRATION.read_text(encoding='utf-8'), re.S)
    return {(task, int(lang)): text for task, lang, text in found}


def test_the_migration_has_both_prompts_for_each_language():
    assert set(_templates()) == {(task, lang) for lang in (1, 2, 3) for task in (
        'translation_uniqueness_judge', 'tl_nl_translation_generation')}


@pytest.mark.parametrize('key', sorted(_templates()))
def test_each_prompt_fills_in(key):
    values = {'tl_sentence': '<S>', 'correct_translation': '<A>', 'nl_language': '<L>'}
    if key[0] == 'translation_uniqueness_judge':
        values['candidates_numbered'] = '<C>'
    text = _templates()[key].format(**values)
    assert all(v in text for v in values.values())
    assert '{"answer' in text and '{{' not in text
