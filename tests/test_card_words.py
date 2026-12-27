"""What a card shows of its word: the usual Japanese spelling, an example that has
the word, and the recording."""

from unittest.mock import MagicMock

import pytest

from services import intro_drill
from services.vocabulary import usual_spelling, word_audio
from services.vocabulary.example_sentences import contains_word
from services.vocabulary.knowledge_service import VocabularyKnowledgeService
from services.vocabulary.usual_spelling import shown

ZH, EN, JA = 1, 2, 3


@pytest.mark.parametrize('lemma, usual', [
    ('為る', 'する'), ('有る', 'ある'), ('迚も', 'とても'), ('見付ける', '見つける'),
    # Normally written in kanji, or kana for another word of the same reading.
    ('要る', '要る'), ('学校', '学校'), ('早い', '早い'), ('略', '略'),
])
def test_shown(lemma, usual):
    assert shown(lemma, JA) == usual


def test_only_japanese_is_respelled():
    assert shown('為る', ZH) == '為る'
    assert shown(None, JA) is None


def test_exercises_ask_about_the_usual_spelling():
    content = {'word': '迚も', 'sentence': 'とても暑い'}
    items = [{'exercise_type': 'definition_match', 'content': content},
             {'exercise_type': 'kanji_to_reading', 'content': {'word': '迚も'}},
             {'exercise_type': 'kanji_to_reading', 'content': {'word': '学校'}}]
    usual_spelling.show_in_exercises(items, JA)
    assert [i['content']['word'] for i in items] == ['とても', '学校']
    assert content['word'] == '迚も', 'the cached content is not changed'


def test_a_word_written_in_kana_is_not_asked_for_its_reading():
    reading = {'kana': 'する'}
    assert intro_drill.asks_reading('学校', 'ja', reading)
    assert not intro_drill.asks_reading(shown('為る', JA), 'ja', reading)


@pytest.mark.parametrize('sentence, lemma, lang, reading, expected', [
    ('请你再说一遍。', '更', ZH, 'gèng', False),
    ('今天更冷。', '更', ZH, 'gèng', True),
    ('毎晩、絵本を読んであげています。', '読む', JA, 'よむ', True),
    ('わたしは べんきょうを する。', '為る', JA, 'する', True),
    ('友達が私の家に来ます。', '来る', JA, 'くる', True),
    ('きのう、ともだちにてがみをかきました。', '手紙', JA, 'てがみ', True),
    ('この国の歴史は長い。', '国家', JA, 'こっか', False),
    ('He carried it home.', 'carry', EN, None, True),
    ('She is looking for her cat.', 'look for', EN, None, True),
    ('It is a network.', 'work', EN, None, False),
    ('', 'work', EN, None, False),
])
def test_contains_word(sentence, lemma, lang, reading, expected):
    assert contains_word(sentence, lemma, lang, reading) is expected


def test_word_audio_comes_from_the_listening_exercise(monkeypatch):
    rows = [{'id': 'a', 'word_sense_id': 5}, {'id': 'b', 'word_sense_id': 6}]
    db = MagicMock()
    query = db.table.return_value.select.return_value.eq.return_value.eq.return_value.eq.return_value
    query.in_.return_value.execute.return_value.data = rows

    def hydrate(items, **_kw):
        items[0]['content'] = {'audio_url': 'https://audio/l1_5_3.mp3'}
        items[1]['content'] = {'audio_url': None}

    monkeypatch.setattr(word_audio.store, 'hydrate', hydrate)
    assert word_audio.urls_for_senses(db, JA, [6, 5]) == {5: 'https://audio/l1_5_3.mp3'}
    assert word_audio.urls_for_senses(db, JA, []) == {}


def test_new_cards_carry_audio_and_skip_quarantined_senses(monkeypatch):
    from services.vocabulary import knowledge_service as ks
    monkeypatch.setattr(ks, 'quarantined_sense_ids', lambda db, ids: {2})
    monkeypatch.setattr(ks.word_audio, 'urls_for_senses', lambda db, lang, ids: {1: 'u'})
    tables = {'user_flashcards': MagicMock(), 'dim_word_senses': MagicMock()}
    tables['user_flashcards'].select.return_value.eq.return_value.in_.return_value.execute.return_value.data = []
    tables['dim_word_senses'].select.return_value.in_.return_value.execute.return_value.data = [
        {'id': 1, 'example_sentence': 'x'}]
    svc = VocabularyKnowledgeService.__new__(VocabularyKnowledgeService)
    svc.db = MagicMock()
    svc.db.table.side_effect = tables.__getitem__
    svc._auto_create_flashcards('u', JA, [
        {'out_sense_id': s, 'out_status': 'learning', 'out_p_known_after': 0.2} for s in (1, 2)])
    (cards,), _ = tables['user_flashcards'].insert.call_args
    assert [(c['sense_id'], c['audio_url']) for c in cards] == [(1, 'u')]


def test_the_drill_admits_no_quarantined_sense(monkeypatch):
    from services.practice import new_word_admission as nwa
    monkeypatch.setattr(nwa, 'quarantined_sense_ids', lambda db, ids: {1})
    monkeypatch.setattr('services.prestudy.rated_known', lambda *a: set())
    svc = nwa.NewWordAdmissionMixin.__new__(nwa.NewWordAdmissionMixin)
    svc.db = None
    evidence = [{1, 2, 3}, {}, {}, [], ({'written': {}}, {})]
    svc._evidence_candidates = lambda *a, **k: [{'sense_id': s} for s in (1, 2, 3)]
    assert svc._nominate_new_words('u', ZH, 2, set(), evidence) == [2, 3]
    # The calibration queue is filtered too.
    svc._evidence_candidates = lambda *a, **k: []
    svc._calibration_wrong_candidates = lambda *a, **k: [1, 3]
    svc._placement_candidates = lambda *a, **k: ([], [])
    assert svc._nominate_new_words('u', ZH, 2, set(), evidence) == [3]


def test_word_check_shows_the_usual_spelling_except_when_it_asks_the_reading():
    from services import calibration_placement as cp
    assert cp._in_usual_spelling({'kind': 'meaning', 'lemma': '迚も'}, JA)['lemma'] == 'とても'
    assert cp._in_usual_spelling({'kind': 'reading', 'lemma': '迚も'}, JA)['lemma'] == '迚も'
    assert cp._in_usual_spelling({'lemma': '迚も', 'reading': 'とても'}, JA)['lemma'] == 'とても'
    assert cp._in_usual_spelling(None, JA) is None
    assert cp.reading_exempt(JA, '迚も') and not cp.reading_exempt(JA, '学校')


def test_the_reading_exempt_migration_lists_our_usually_kana_words():
    import re
    from pathlib import Path
    sql = (Path(__file__).parents[1] / 'migrations/vocab_usually_kana.sql').read_text('utf-8')
    listed = re.findall(r"'([^']+)'", sql.split('ARRAY[')[1].split(']')[0])
    kana = re.compile('[ぁ-ゟァ-ヿー・]+')
    assert len(listed) > 200
    assert all(kana.fullmatch(shown(w, JA)) and not kana.fullmatch(w) for w in listed)


@pytest.mark.parametrize('lemma, lang, flag', [
    ('迚も', JA, True), ('学校', JA, False), ('とても', JA, True), ('テレビ', JA, True), ('迚も', ZH, False)])
def test_new_words_are_marked_as_usually_kana(lemma, lang, flag):
    assert usual_spelling.vocab_fields(lemma, lang) == ({'usually_kana': True} if flag else {})


def test_a_battery_keeps_its_size():
    items = [{'exercise_type': 'kanji_to_reading', 'content': {'word': '迚も'}}]
    usual_spelling.show_in_exercises(items, JA, keep_all=True)
    assert [i['content']['word'] for i in items] == ['迚も']


@pytest.mark.parametrize('accepted, typed, right', [
    ('とても', '迚も', True), ('迚も', 'とても', True), ('とても', 'でも', False)])
def test_typed_blank_accepts_both_spellings(accepted, typed, right):
    from services.vocabulary_ladder.deterministic import cloze_typed
    assert cloze_typed.grade({'answer': {'accepted': [accepted]}}, typed, JA)['is_correct'] is right


@pytest.mark.parametrize('text, produced', [
    ('とても寒い。', True), ('迚も寒い。', True), ('少し寒い。', False)])
def test_translation_targets_show_and_accept_the_usual_spelling(text, produced):
    from services.dual_translation.grader_cascade import classify_target_words
    (row,) = classify_target_words([7], token_map=[], gold='', reproduction=text, errors=[],
                                   l2_code='ja', lemmas={7: '迚も'})
    assert (row['lemma'], row['is_correct']) == ('とても', produced)
