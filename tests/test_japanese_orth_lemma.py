"""JapaneseProcessor._orth_lemma must never emit UniDic's loanword lexeme id.

UniDic spells a loanword's lemma as katakana + '-' + source word
(ノブ-knob, ライト-light（光）). 344 such strings reached dim_vocabulary as
headwords. The ライト case survived the orthBase fix because its homograph
gloss （光） contains kanji, which tripped the kana-only -> kanji-lemma
preference.
"""
from types import SimpleNamespace

import pytest

from services.vocabulary.processors.japanese import JapaneseProcessor


def _word(surface, orth, lemma, c_type=None):
    return SimpleNamespace(surface=surface,
                           feature=SimpleNamespace(orthBase=orth, lemma=lemma,
                                                   cType=c_type))


@pytest.mark.parametrize('surface, orth, lemma, expected', [
    ('ノブ', 'ノブ', 'ノブ-knob', 'ノブ'),
    # gloss carries kanji — the case that still leaked
    ('ライト', 'ライト', 'ライト-light（光）', 'ライト'),
    ('ロック', 'ロック', 'ロック-rock（音楽）', 'ロック'),
    ('フェア', 'フェア', 'フェア-fair(見本市)', 'フェア'),
    # no orthBase: fall back to the surface, not the loanword lemma
    ('ノブ', '*', 'ノブ-knob', 'ノブ'),
    ('ノブ', None, 'ノブ-knob', 'ノブ'),
])
def test_loanword_lemma_never_returned(surface, orth, lemma, expected):
    assert JapaneseProcessor._orth_lemma(_word(surface, orth, lemma)) == expected


@pytest.mark.parametrize('surface, orth, lemma, expected', [
    # kana-only surface: the annotation's kanji used to win the kanji-lemma rule
    ('ひく', 'ひく', '引く-他動詞', '引く'),
    ('そう', 'そう', 'そう-様態', 'そう'),
    ('オウシュウ', 'オウシュウ', 'オウシュウ-外国', 'オウシュウ'),
    # kanji orthBase is unaffected
    ('引い', '引く', '引く-他動詞', '引く'),
    # no orthBase: fall back to the stripped headword
    ('ひく', '*', '引く-他動詞', '引く'),
])
def test_japanese_annotation_is_stripped(surface, orth, lemma, expected):
    assert JapaneseProcessor._orth_lemma(_word(surface, orth, lemma)) == expected


def test_classical_lemma_annotation_is_stripped():
    word = _word('長き', '長し', '長い-形容詞', c_type='文語形容詞-ク')
    assert JapaneseProcessor._orth_lemma(word) == '長い'


def test_kana_surface_still_prefers_kanji_lemma():
    assert JapaneseProcessor._orth_lemma(_word('しろ', 'しろ', '城')) == '城'


def test_kanji_orth_still_preferred_over_lexeme():
    assert JapaneseProcessor._orth_lemma(_word('速い', '速い', '早い')) == '速い'


@pytest.mark.parametrize('surface, orth, lemma', [
    ('長き', '長し', '長い'),
    ('幼き', '幼し', '幼い'),
    ('若き', '若し', '若い'),
])
def test_classical_inflection_uses_the_modern_headword(surface, orth, lemma):
    """TASK-779: orthBase gives the 文語 dictionary form (長し), which no modern
    entry matches; only for 文語 does lemma beat an available kanji orthBase."""
    word = _word(surface, orth, lemma, c_type='文語形容詞-ク')
    assert JapaneseProcessor._orth_lemma(word) == lemma


def test_modern_conjugation_is_unaffected_by_the_classical_rule():
    # Same shape, ordinary cType: the 速い/早い conflation must still be avoided.
    assert JapaneseProcessor._orth_lemma(
        _word('速い', '速い', '早い', c_type='形容詞')) == '速い'
    # Potential verbs carry no 文語 marker, so they keep orthBase (拭える).
    assert JapaneseProcessor._orth_lemma(
        _word('拭える', '拭える', '拭う', c_type='下一段-ア行')) == '拭える'


def test_real_tagger_emits_no_latin_lemmas():
    pytest.importorskip('fugashi')
    tokens = JapaneseProcessor().tokenize_full(
        'ドアのノブを回してライトをつけ、ロックを聴いてファッションを楽しむ')
    lemmas = [lemma for _s, lemma, _c, _r in tokens]
    assert not [lemma for lemma in lemmas if any('a' <= ch.lower() <= 'z' for ch in lemma)]
    assert {'ノブ', 'ライト', 'ロック', 'ファッション'} <= set(lemmas)


def _tagger_word(surface, pos1, orth, lemma):
    return SimpleNamespace(
        surface=surface,
        feature=SimpleNamespace(pos1=pos1, orthBase=orth, lemma=lemma, cType=None,
                                kanaBase=None, kana=None))


@pytest.mark.parametrize('surface, pos, orth, lemma, is_content', [
    ('2026', '名詞', '2026', '2026', False),     # bare number
    ('８', '名詞', '８', '８', False),            # full-width digit
    ('T', '名詞', 'T', 'T', False),               # single Latin letter
    ('B', '名詞', 'B', 'B', False),
    ('10年', '名詞', '10年', '10年', True),         # digits plus a counter are kept
    ('AI', '名詞', 'AI', 'AI', True),             # acronyms are real words
    ('本', '名詞', '本', '本', True),
])
def test_numbers_and_single_letters_are_not_content_words(
        monkeypatch, surface, pos, orth, lemma, is_content):
    """Bare numbers and single letters reached dim_vocabulary as headwords."""
    processor = JapaneseProcessor()
    word = _tagger_word(surface, pos, orth, lemma)
    monkeypatch.setattr(processor, '_get_tagger', lambda: (lambda text: [word]))
    assert processor.tokenize_full(surface)[0][2] is is_content
    assert processor.extract_lemma_tokens(surface)[0].is_content is is_content
