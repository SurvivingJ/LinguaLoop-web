"""The definition shown with a cloze_typed blank (typed_definition)."""

from types import SimpleNamespace

import pytest

from services import prestudy
from services.vocabulary_ladder import definition_serving, typed_definition


@pytest.fixture(autouse=True)
def _no_cached_glosses():
    """A gloss pool left by another test would answer instead of the fake database."""
    definition_serving.reset_cache()
    yield
    definition_serving.reset_cache()


class _Query:
    def __init__(self, rows):
        self.rows = rows

    def __getattr__(self, name):
        return lambda *a, **k: self

    def execute(self):
        return SimpleNamespace(data=self.rows)


class _Db:
    """Returns the sense rows first, then the gloss rows."""

    def __init__(self, senses, glosses=()):
        self.results = [list(senses), list(glosses)]
        self.reads = 0

    def table(self, name):
        rows = self.results[self.reads]
        self.reads += 1
        return _Query(rows)


def _sense(definition, *, sense_id=11, language_id=1):
    return {'id': sense_id, 'vocab_id': 5, 'sense_rank': 1,
            'definition_level': 'standard', 'definition': definition,
            'dim_vocabulary': {'language_id': language_id}}


def _item(**content):
    content.setdefault('sentence_with_blank', '我喜欢___。')
    return {'exercise_type': 'cloze_typed', 'sense_id': 11, 'content': content}


def test_attaches_the_definition_without_touching_the_stored_content():
    stored = {'word': '猫', 'answer': {'accepted': ['猫']}}
    items = [{'exercise_type': 'cloze_typed', 'sense_id': 11, 'content': stored}]
    typed_definition.attach(_Db([_sense('一种小动物')]), items, nl_language_id=None)
    assert items[0]['content']['word_definition'] == '一种小动物'
    assert 'word_definition' not in stored


def test_prefers_the_learners_definition_language():
    gloss = {'vocab_id': 5, 'sense_rank': 1, 'definition_level': 'standard',
             'definition': 'a small pet that purrs'}
    items = [_item(word='猫')]
    typed_definition.attach(_Db([_sense('一种小动物')], [gloss]), items, nl_language_id=2)
    assert items[0]['content']['word_definition'] == 'a small pet that purrs'


def test_hides_the_answer_inside_the_definition():
    items = [_item(word='run', target_word='ran', answer={'accepted': ['ran', 'run']})]
    typed_definition.attach(
        _Db([_sense('To run: you Ran, running fast.', language_id=2)]), items,
        nl_language_id=None)
    assert items[0]['content']['word_definition'] == 'To ～: you ～, running fast.'


def test_no_typed_blank_reads_nothing():
    db = _Db([])
    items = [{'exercise_type': 'cloze_completion', 'sense_id': 11, 'content': {}}]
    # with no learner language there is nothing to replace it with
    typed_definition.attach(db, items, nl_language_id=None)
    assert db.reads == 0 and items[0]['content'] == {}


def test_a_failed_read_still_serves_the_item():
    items = [_item(word='猫')]
    typed_definition.attach(object(), items, nl_language_id=2)
    assert 'word_definition' not in items[0]['content']


def test_prestudy_sends_the_definition_to_the_page():
    row = {'id': 1, 'exercise_type': 'cloze_typed', 'content': {
        'sentence_with_blank': '___', 'answer': {'accepted': ['猫']},
        'word_definition': '一种小动物'}}
    assert prestudy.trim_exercise(row)['c']['word_definition'] == '一种小动物'


# -- replacing the stored definition on other types (TASK-1250) ----------------

def _cloze(**content):
    content.setdefault('correct_answer', '猫')
    return {'exercise_type': 'cloze_completion', 'sense_id': 11, 'content': content}


_GLOSS = {'vocab_id': 5, 'sense_rank': 1, 'definition_level': 'standard',
          'definition': 'a small pet that purrs'}


@pytest.mark.parametrize('stored', [
    {'word_definition': '一种小动物'},
    {'schema_version': 2, 'nl': {'en': {'definition': '一种小动物', 'explanation': 'why'}}},
])
def test_replaces_a_definition_in_the_studied_language(stored):
    items = [_cloze(**stored)]
    typed_definition.attach(_Db([_sense('一种小动物')], [_GLOSS]), items, nl_language_id=2)
    content = items[0]['content']
    assert content['word_definition'] == 'a small pet that purrs'
    # nothing left in the nl block to overwrite it on the page
    assert all('definition' not in b for b in content.get('nl', {}).values())


def test_keeps_the_stored_definition_when_there_is_no_gloss():
    items = [_cloze(word_definition='一种小动物')]
    typed_definition.attach(_Db([_sense('一种小动物')], []), items, nl_language_id=2)
    assert items[0]['content']['word_definition'] == '一种小动物'


def test_adds_no_definition_to_an_item_that_had_none():
    items = [_cloze()]
    typed_definition.attach(_Db([_sense('一种小动物')], [_GLOSS]), items, nl_language_id=2)
    assert 'word_definition' not in items[0]['content']
