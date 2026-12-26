"""The form a morphology_slot item asks for, named in the learner's language."""

from __future__ import annotations

from services.prestudy import trim_exercise
from services.vocabulary_ladder import form_names

ZH, EN, JA = 1, 2, 3


def _item(label, exercise_type='morphology_slot'):
    return {'exercise_type': exercise_type, 'content': {'form_label': label, 'base_form': '合う'}}


def test_names_the_form_in_the_learners_language():
    assert form_names.instruction('辞書形', EN) == 'Change to: dictionary form'
    assert form_names.instruction('辞書形', ZH) == '变形为：辞书形（原形）'
    assert form_names.instruction('singular noun', JA) == '変える形：単数形'
    assert form_names.instruction('過去形', None) == 'Change to: past form'


def test_a_bracketed_note_is_dropped_unless_it_changes_the_form():
    assert form_names.form_name('語幹（な の前）', 'en') == 'stem (the word without its ending)'
    assert form_names.form_name('丁寧形（過去）', 'en') == 'polite past form'
    assert form_names.form_name('可能形（否定）', 'en') == 'negative potential form'


def test_the_stored_label_is_never_shown_when_it_cannot_be_named():
    for label in ('活用', '派生', '知らない形', '', None):
        assert form_names.instruction(label, EN) is None


def test_attach_only_touches_morphology_slot_items():
    items = [_item('て形'), _item('て形', 'cloze_completion'), _item('活用'), {'content': None}]
    form_names.attach(items, nl_language_id=EN)
    assert items[0]['content']['form_instruction'] == 'Change to: te-form'
    assert all('form_instruction' not in i['content'] for i in items[1:3])


def test_prestudy_keeps_the_instruction_and_not_the_stored_label():
    item = _item('て形')
    form_names.attach([item], nl_language_id=EN)
    kept = trim_exercise(item)['c']
    assert kept['form_instruction'] == 'Change to: te-form'
    assert 'form_label' not in kept and 'base_form' not in kept
