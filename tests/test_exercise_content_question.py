"""services/exercise_content/question.py: an explanation outlives a write that leaves the
question alone, and not one that changes it (TASK-1383)."""

import pytest

from services.exercise_content import question as q
from services.exercise_content import store
from services.exercise_content.store import DeleteWhere
from tests.exercise_content_fakes import FakeContentDB
from tests.test_exercise_content_writer import SENSE, _file, _row, _seed_sense, mem  # noqa: F401

BLANK = {'sentence_with_blank': '学校___行く。', 'options': ['に', 'を'], 'correct_answer': 'に',
         'explanation': 'note'}


@pytest.mark.parametrize('extra', [
    {'hant': {'options': ['x']}}, {'audio_url': 'a.mp3'}, {'explanation': 'another note'},
    {'nl': {'en': {'definition': 'd'}}}])
def test_an_edit_beside_the_question_is_not_stamped(extra):
    new = {**BLANK, **extra}
    assert q.stamp(new, BLANK, 7) is new


@pytest.mark.parametrize('change', [
    {'sentence_with_blank': '駅___行く。'}, {'options': ['に', 'で']}, {'correct_answer': 'を'},
    {'word': '海'}, {'relation': 'antonym'}, {'form_label': 'past'}])
def test_an_edit_of_the_question_is_stamped(change):
    new = {**BLANK, **change}
    out = q.stamp(new, BLANK, 7)
    assert out == {**new, 'question_version': 7} and 'question_version' not in new


def test_the_stamp_is_kept_by_later_edits_even_when_the_caller_dropped_it():
    old = {**BLANK, 'question_version': 7}
    assert q.stamp({**BLANK, 'audio_url': 'a'}, old, 9)['question_version'] == 7


def test_unknown_old_content_counts_as_changed_and_other_types_are_left_alone():
    assert q.stamp(BLANK, None, 7)['question_version'] == 7
    card = {'front': 'x'}
    assert q.stamp(card, None, 7) is card


def test_sentences_compare_text_and_verdict_only():
    a = {'sentences': [{'text': 'a', 'is_correct': True}, {'text': 'b', 'is_correct': False}]}
    noted = {'sentences': [{**s, 'explanation': 'n'} for s in a['sentences']]}
    flipped = {'sentences': [{**s, 'is_correct': not s['is_correct']} for s in a['sentences']]}
    assert q.question_of(a) == q.question_of(noted) != q.question_of(flipped)


@pytest.mark.parametrize('since,now,written,ok', [
    (0, 5, 0, True), (0, 5, 5, True), (3, 5, 2, False), (3, 5, 3, True), (0, 5, 6, False)])
def test_explained_by(since, now, written, ok):
    content = {**BLANK, 'question_version': since} if since else BLANK
    assert q.explained_by(content, now, written) is ok


def test_write_sense_stamps_only_the_row_whose_question_changed(mem):  # noqa: F811
    db = FakeContentDB()
    a, b, c = (dict(_row(level=n), content=dict(BLANK)) for n in (1, 2, 3))
    _seed_sense(db, mem, [a, b, c])
    store.write_sense(db, SENSE, 1, update_contents={
        a['id']: {**BLANK, 'audio_url': 'a.mp3'}, b['id']: {**BLANK, 'options': ['に', 'で']}})
    got = _file(mem, 1)
    assert [q.version_of(got[r['id']]) for r in (a, b, c)] == [0, 1, 0]
    store.write_sense(db, SENSE, 1, update_contents={b['id']: {**got[b['id']], 'audio_url': 'b'}})
    assert q.version_of(_file(mem, 2)[b['id']]) == 1


def test_a_row_replaced_under_its_own_id_is_stamped(mem):  # noqa: F811
    db = FakeContentDB()
    a = dict(_row(level=4), content=dict(BLANK))
    _seed_sense(db, mem, [a])
    store.write_sense(db, SENSE, 1, delete_where=DeleteWhere(ladder_levels=(4,)),
                      insert_rows=[{**a, 'content': {**BLANK, 'sentence_with_blank': '駅___行く。'}}])
    assert q.version_of(_file(mem, 1)[a['id']]) == 1


@pytest.mark.parametrize('since,shown', [(None, True), (3, False)])
def test_a_word_choice_explanation_follows_the_question(since, shown):
    from services import exercise_explanations as xe
    units = [{'text': 'に', 'is_correct': True}, {'text': 'を', 'is_correct': False}]
    cached = {'content_version': 0, 'payload': {
        'prompt_version': xe.OPTION_PROMPT_VERSION, 'sentences': units}}
    content = {**BLANK, 'question_version': since} if since else BLANK
    sents = xe.sentences_of(content, 'particle_selection')
    assert (xe._usable(cached, 5, content, sents, 'particle_selection') is not None) is shown
