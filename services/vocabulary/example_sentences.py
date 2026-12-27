"""Whether an example sentence really uses the word it stands beside.

Some stored examples were written for the meaning, not the word (更 with
请你再说一遍). A card shows an example only when the learner can find the word in it.
"""

from __future__ import annotations

import re
from typing import Optional

from services import language_registry
from services.vocabulary.usual_spelling import shown

_KANA = re.compile(r'[\u3040-\u30ff]+')
_KANJI_STEM = re.compile(r'(.*[\u3400-\u9fff々])[\u3041-\u3096]+')


def contains_word(sentence: Optional[str], lemma: Optional[str], language_id,
                  reading: Optional[str] = None) -> bool:
    """True when ``sentence`` has ``lemma``: as written, inflected (読んで for 読む,
    'running' for run), or for Japanese in its other spelling (てがみ for 手紙)."""
    if not sentence or not lemma:
        return False
    if language_registry.code_of(language_id) != 'ja':
        if not lemma.isascii():
            return lemma in sentence
        # A regular ending changes at most the last two letters (carry -> carried).
        stems = [w if len(w) < 4 else w[:max(3, len(w) - 2)] for w in lemma.split()]
        return all(re.search(rf'\b{re.escape(w)}', sentence, re.IGNORECASE) for w in stems)

    spelling = shown(lemma, language_id)
    if lemma in sentence or (len(spelling) > 1 and spelling in sentence):
        return True
    stem = _KANJI_STEM.fullmatch(lemma)
    if stem and stem.group(1) in sentence:
        return True
    # A sentence for beginners is all kana, which the tokenizer often cuts wrongly.
    if reading and len(reading) > 2 and reading in sentence:
        return True
    from services.vocabulary.processors.japanese import JapaneseProcessor
    for surface, token_lemma, _content, token_reading in JapaneseProcessor().tokenize_full(sentence):
        if token_lemma in (lemma, spelling):
            return True
        if reading and token_reading == reading and _KANA.fullmatch(surface):
            return True
    return False
