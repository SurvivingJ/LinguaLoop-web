"""The spelling a learner is shown for a Japanese word.

``dim_vocabulary.lemma`` is a word's identity: UniDic's kanji headword, also when
the text had kana (processors/japanese.py explains why). For する, ある or とても
that headword is 為る, 有る, 迚も, which nobody writes. Every place that shows a
lemma passes it through ``shown``; look-ups, links and stored rows keep the lemma,
and an answer in either spelling is right.

The list is data/lexicon/ja_usual_spelling.tsv, built from JMdict and word
frequencies by scripts/build_ja_usual_spelling.py. It is read once per process.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

PATH = Path(__file__).resolve().parents[2] / 'data' / 'lexicon' / 'ja_usual_spelling.tsv'
JA = 3
_KANA_ONLY = re.compile(r'^[ぁ-ゟァ-ヿー・]+$')
# Items that ask how the kanji is read, or which kanji a reading has: nothing to
# learn when the word is not written in kanji.
_SPELLING_ITEMS = frozenset({'kanji_to_reading', 'reading_to_kanji'})
# Content fields that name the word being asked about (its sentences stay as written).
_WORD_FIELDS = ('word', 'lemma')


@lru_cache(maxsize=1)
def table() -> dict[str, str]:
    """headword -> usual spelling, only for headwords usually written another way."""
    with open(PATH, encoding='utf-8') as fh:
        return dict(line.rstrip('\n').split('\t') for line in fh if line.strip() and line[0] != '#')


def shown(lemma: Optional[str], language_id) -> Optional[str]:
    """``lemma`` as a learner should see it."""
    if not lemma or int(language_id or 0) != JA:
        return lemma
    return table().get(lemma, lemma)


def vocab_fields(lemma: str, language_id) -> dict:
    """What a new ``dim_vocabulary`` row says about the spelling: ``usually_kana`` for a
    Japanese word people write in kana (テレビ, or 迚も = とても), so its reading is not asked."""
    kana = language_id == JA and _KANA_ONLY.match(shown(lemma, language_id))
    return {'usually_kana': True} if kana else {}


def show_in_exercises(items: list[dict], language_id, *, keep_all: bool = False) -> None:
    """Hydrated exercises, in place: the asked word in its usual spelling, and no
    kanji/reading item for a word that is not written in that kanji. ``keep_all``
    is for a battery with a fixed number of items."""
    if int(language_id or 0) != JA:
        return
    words = table()
    kept = []
    for item in items:
        content = item.get('content')
        if isinstance(content, dict):
            if item.get('exercise_type') in _SPELLING_ITEMS and content.get('word') in words:
                if keep_all:
                    kept.append(item)
                continue
            changes = {f: words[content[f]] for f in _WORD_FIELDS if content.get(f) in words}
            if changes:
                # A copy: the content object is shared with the process-wide cache.
                item['content'] = {**content, **changes}
        kept.append(item)
    items[:] = kept
