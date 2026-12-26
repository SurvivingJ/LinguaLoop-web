"""Which part of a sentence is marked as the mistake, and why (tech 17). Pure."""

import pytest

from services.dual_translation.repair import marks


@pytest.mark.parametrize("l2,learner,corrected,mine,right", [
    ("zh", "牙医说", "牙医叔叔说", "", "叔叔"),                       # neighbours quoted with a missing word
    ("zh", "我的牙要清洁", "我的牙齿需要清洁", "牙要", "牙齿需要"),   # whole words, not single characters
    ("ja", "管理するの家畜", "管理する家畜", "の", ""),
    ("ja", "技術", "技法", "技術", "技法"),                           # a run of kanji is not cut
    ("en", "without it", "with it", "without", "with"),
    ("en", "in the old library", "in an old library", "the", "an"),
    ("en", "same", "same", "same", "same"),
    ("en", "extra words", "", "extra words", ""),
])
def test_narrow_leaves_only_what_differs(l2, learner, corrected, mine, right):
    (a, b), (c, d) = marks.narrow(learner, corrected, l2)
    assert (learner[a:b], corrected[c:d]) == (mine, right)


def test_a_repeated_word_is_not_counted_twice():
    assert marks.narrow("the the", "the", "en") == ((3, 7), (3, 3))


def test_covers_all_ignores_punctuation():
    assert marks.covers_all([(0, 3), (3, 9)], "牙医说我的牙要清洁。")
    assert not marks.covers_all([(3, 9)], "牙医说我的牙要清洁。")
    assert not marks.covers_all([], "")


REF, LRN = "牙医叔叔说我的牙齿需要清洁。", "牙医说我的牙要清洁。"


def _reason(note, l1="en", source="model"):
    row = {"subtype": "word_choice", "learner_form": "牙要", "corrected_form": "牙齿需要",
           "explanation_source": source, "model_note": note}
    return marks.reason(row, learner_sentence=LRN, reference=REF, fragment="牙要", l1_code=l1, l2_code="zh")


def test_a_reason_never_names_the_correct_words():
    kept = "“牙要” sounds like a future plan."
    assert _reason(kept) == {"kind": "Word choice", "text": kept, "lang": "en"}
    for note in ("Use “牙齿需要”.", "“需要” means need.", "The reference says 叔叔."):
        assert _reason(note)["text"].startswith("Does “牙要” mean")


def test_a_template_explanation_is_replaced_by_the_clue():
    assert "牙要" in _reason("x", source="template")["text"]
    assert _reason(None, l1="zh")["lang"] == "zh"
