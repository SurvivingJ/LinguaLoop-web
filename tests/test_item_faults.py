"""Faulty exercises and reviewer wording (services/vocabulary_ladder/item_faults.py)."""

import pytest

from services import exercise_explanations as xp
from services.vocabulary_ladder import item_faults as f


@pytest.mark.parametrize('note, shown', [
    ('Borderline: 据有 is for land. Having experience is 拥有.', '据有 is for land. Having experience is 拥有.'),
    ('Wrong (borderline): a room has no intentions.', 'A room has no intentions.'),
    ('手稿 is a manuscript. A sketch is a 草图, so this is borderline and the wrong word.',
     '手稿 is a manuscript. A sketch is a 草图.'),
    ("Calling a teacher 'fresh' is odd here (borderline, use 有趣).",
     "Calling a teacher 'fresh' is odd here (use 有趣)."),
    ('承受 takes burdens, not power (borderline).', '承受 takes burdens, not power.'),
    ('誘致 is meant. Borderline, but 誘致 is the right word.', '誘致 is meant. 誘致 is the right word.'),
    ('It is borderline.', ''),
    ('A judge must stay neutral.', 'A judge must stay neutral.'),
    (None, ''),
])
def test_learner_note(note, shown):
    assert f.learner_note(note) == shown


@pytest.mark.parametrize('note, admits', [
    ('Borderline: this is a normal sentence, so 学校 is used correctly here.', True),
    ('像学校一样 is acceptable, so this sentence is not clearly wrong.', True),
    ('It is marked wrong here only because the item targets speed.', True),
    ('Having experience is 拥有, so this is wrong.', False),
    ('This is not acceptable: 据有 needs land.', False),
    ('独自の is natural.', False),
    ('This is natural for 生徒 (students). 学級 is a group, so it does not fit.', False),
    ('This sentence is natural with 他, a different word.', False),
    ('亦可 means it is also acceptable. It is not a word for a description.', False),
    ('This is natural Chinese, so it works too.', True),
])
def test_admits_correct(note, admits):
    assert f.admits_correct(note) is admits


@pytest.mark.parametrize('base, key, options, other', [
    ('ある', 'あり', ['売り', '知り', '要り'], ['売り', '知り', '要り']),
    ('限る', '限ら', ['決めら', '限り'], ['決めら']),
    ('於く', 'おけ', ['かけ', 'おい'], ['かけ']),
    ('増える', '増え', ['増えた', '増やす'], []),
    ('並べる', '並べ', ['並べ方', '並べろ'], []),
    ('スムーズだ', 'スムーズ', ['スムーズ化', 'スムーズな'], []),
    ('ある', 'あっ', ['ない', '有り', 'あろう'], []),
    ('する', 'し', ['され', 'しない'], []),
    ('無い', 'ない', ['無くて', 'なかった'], []),
])
def test_other_word_options(base, key, options, other):
    assert f.other_word_options(base, key, options) == other


def test_prestudy_items_carry_tidied_notes(monkeypatch):
    from services import prestudy
    row = {'id': 'e1', 'word_sense_id': 5, 'exercise_type': 'semantic_discrimination', 'ladder_level': 6,
           'content': {'target_word': 'x', 'explanation': 'Borderline: a reason.', 'sentences': [
               {'text': 'b', 'is_correct': False, 'explanation': 'Borderline: a reason.'}]}}
    monkeypatch.setattr(prestudy, 'fetch_all', lambda _q: [row])
    monkeypatch.setattr(prestudy.store, 'hydrate', lambda rows, language_id=None: rows)
    item = prestudy._load_exercises(None, [5], language_id=1)['5'][0]
    assert item['c']['explanation'] == item['c']['sentences'][0]['explanation'] == 'A reason.'


def test_notes_are_tidied_before_they_reach_the_learner():
    content = {'target_word': '据有', 'explanation': 'Borderline: x is y.', 'sentences': [
        {'text': 'a', 'is_correct': True, 'explanation': 'Fits.'},
        {'text': 'b', 'is_correct': False, 'explanation': 'Borderline: 据有 is for land.'}]}
    item = {'exercise_id': 'e1', 'exercise_type': xp.PICK, 'content': content}
    xp.prepare_items(None, [item], language_id=1, nl_language_id=2, warm_limit=0)
    assert 'orderline' not in str(content)
    assert content['option_explanations'][1]['explanation'] == '据有 is for land.'
