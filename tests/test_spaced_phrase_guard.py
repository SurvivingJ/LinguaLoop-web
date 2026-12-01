"""Unspaced languages must never get a phrase headword containing whitespace.

The Japanese phrase-detection run of 2026-06-15/16 stored 90 lemmas such as
'為る ます た' and '作る れる ます': the model echoed the space-joined lemma list
as the phrase text. Japanese and Chinese do not use spaces; English does.
"""
from services.vocabulary.pipeline import drop_spaced_phrases

SPACED = {"phrase": "為る ます た", "components": ["為る", "ます", "た"]}
CLEAN = {"phrase": "取り組む", "components": ["取る", "組む"]}


def test_japanese_spaced_phrase_is_dropped():
    assert drop_spaced_phrases([SPACED, CLEAN], "ja") == [CLEAN]


def test_ideographic_space_is_also_dropped():
    spaced = {"phrase": "自転　車", "components": ["自転", "車"]}
    assert drop_spaced_phrases([spaced], "ja") == []


def test_english_phrases_keep_their_spaces():
    phrase = {"phrase": "throw up", "components": ["throw", "up"]}
    assert drop_spaced_phrases([phrase], "en") == [phrase]
