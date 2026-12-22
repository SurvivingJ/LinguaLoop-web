"""The stored pronunciation of a Chinese or Japanese word (dim_word_senses.pronunciation).

Deterministic, no LLM. Every writer of new sense rows calls this, so a word
cannot be created without one; scripts/backfill_pronunciations.py uses it for
rows that are still empty.

* zh: "<tone-marked pinyin> (<dictionary tone digits>)", e.g. "nǐ hǎo (ni3 hao3)".
  Sandhi is context-dependent, so it is never stored.
* ja: hiragana. The word's own dim_vocabulary.reading (read in context at
  extraction) when it is kana, else UniDic's reading of the lemma.

Returns None rather than guess: a zh lemma with Latin letters or digits, or a
ja lemma UniDic cannot turn into kana (DNA, SaaS), gets no pronunciation.
"""

from __future__ import annotations

import logging
import re
import threading
from functools import lru_cache
from typing import Optional

from services.pinyin_format import _mark_syllable

logger = logging.getLogger(__name__)

ZH, JA = 1, 3
LANGUAGE_IDS = (ZH, JA)

_HAN_ONLY = re.compile(r'^[\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff〇，、·\s]+$')
_KANA_ONLY = re.compile(r'^[ぁ-ゖゝゞァ-ヺー・ヽヾ\s]+$')
_TAGGER_LOCK = threading.Lock()


def _kata_to_hira(text: str) -> str:
    # Katakana ァ(0x30A1)–ヶ(0x30F6) sits 0x60 above hiragana.
    return ''.join(chr(ord(c) - 0x60) if 0x30A1 <= ord(c) <= 0x30F6 else c for c in text)


def _zh(lemma: str) -> Optional[str]:
    if not _HAN_ONLY.match(lemma):
        return None
    from services.pinyin_service import process_passage

    syllables = [(t['pinyin_text'], t['base_tone']) for t in process_passage(lemma)
                 if not t['is_punctuation'] and t['pinyin_text']]
    if not syllables:
        return None
    marked = ' '.join(_mark_syllable(s, tone) for s, tone in syllables)
    numbered = ' '.join(f'{s}{tone}' for s, tone in syllables)
    return f'{marked} ({numbered})'


@lru_cache(maxsize=1)
def _tagger():
    import fugashi
    return fugashi.Tagger()


def _ja(lemma: str, reading: Optional[str]) -> Optional[str]:
    reading = (reading or '').strip()
    if reading and _KANA_ONLY.match(reading):
        return _kata_to_hira(reading)
    parts = []
    with _TAGGER_LOCK:
        for word in _tagger()(lemma):
            kana = getattr(word.feature, 'kana', None) or getattr(word.feature, 'pron', None)
            parts.append(kana or word.surface)
    result = _kata_to_hira(''.join(parts).strip())
    return result if _KANA_ONLY.match(result) else None


def pronunciation_for(lemma: str, language_id: int,
                      reading: Optional[str] = None) -> Optional[str]:
    """The value to store for this word, or None. Never raises."""
    lemma = (lemma or '').strip()
    if not lemma or language_id not in LANGUAGE_IDS:
        return None
    try:
        return _zh(lemma) if language_id == ZH else _ja(lemma, reading)
    except Exception as exc:
        logger.warning('pronunciation failed for %r (language %s): %s', lemma, language_id, exc)
        return None


def is_copyable(value: Optional[str], language_id: int) -> bool:
    """Whether a stored value is good enough to copy to the word's other rows.

    Some older ja rows hold kanji (かっこう -> 格好).
    """
    value = (value or '').strip()
    return bool(value) and (language_id != JA or bool(_KANA_ONLY.match(value)))


def pronunciation_for_vocab(db, vocab_id: int, lemma: str, language_id: int) -> Optional[str]:
    """pronunciation_for, looking up the stored Japanese reading first."""
    reading = None
    if language_id == JA:
        try:
            rows = (db.table('dim_vocabulary').select('reading')
                    .eq('id', vocab_id).limit(1).execute().data)
            reading = rows[0].get('reading') if rows else None
        except Exception as exc:
            logger.warning('reading lookup failed for vocab %s: %s', vocab_id, exc)
    return pronunciation_for(lemma, language_id, reading)
