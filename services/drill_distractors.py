"""Wrong options for the new-word drill's multiple-choice questions.

Each word gets its own short list, hardest to rule out first:

1. words close in meaning (the calibration check's precomputed neighbours,
   ``calibration_distractor_cache``: cosine band and word frequency are applied there);
2. words that share a character with it (连接 / 直接);
3. words of a similar level.

All of the same part of speech where there are enough, and never a word that could
also be right: another sense of the same word, a shared gloss, one word inside the
other, one definition naming the other word, or the same Japanese reading.
"""

from __future__ import annotations

import heapq
import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

from services.vocabulary.lexicon import pos_class
from services.vocabulary.usual_spelling import shown
from services.vocabulary_ladder.definition_serving import gloss_terms

logger = logging.getLogger(__name__)

OPTIONS_PER_WORD = 5            # the player draws 3 of them for each question
MAX_LOOKALIKES = 2
# Above this cosine two words are too often interchangeable (縄 / 紐: 0.76).
MAX_SIMILARITY = 0.72
_NEAREST = 60
_KANJI = re.compile(r'[\u3400-\u9fff]')
# Words of five letters or more that say nothing about the meaning of a gloss.
_FILLER = {t[:5] for t in ('about', 'after', 'another', 'anything', 'becoming', 'being', 'between',
                           'describing', 'doing', 'especially', 'everyone', 'getting', 'giving',
                           'having', 'making', 'other', 'people', 'person', 'place', 'showing',
                           'someone', 'something', 'their', 'there', 'thing', 'through', 'using',
                           'where', 'which', 'while', 'without', 'would')}
_NOT_TEXT = re.compile(r'[\W_]+')


@dataclass(frozen=True)
class Candidate:
    lemma: str
    gloss: str
    pos: str                     # coarse class (services.vocabulary.lexicon.pos_class)
    freq: Optional[float] = None
    own_def: str = ''            # definition in the study language, when loaded
    reading: str = ''
    similarity: Optional[float] = None


def candidate(sense: dict, language_id: int, gloss_lang: Optional[int],
              similarity: Optional[float] = None) -> Candidate:
    """From one ``prestudy._load_senses`` entry, with its gloss in ``gloss_lang``
    (None: its definition in the study language)."""
    glosses = sense.get('glosses') or {}
    own = (glosses.get(str(language_id)) or {}).get('def') or ''
    gloss = (glosses.get(str(gloss_lang)) or {}).get('def') if gloss_lang else own
    return Candidate(sense.get('lemma') or '', gloss or '', pos_class(sense.get('pos')),
                     sense.get('freq'), own, sense.get('reading') or '', similarity)


def load_related(db, sense_ids: List[int], gloss_lang: Optional[int]) -> Dict[int, List[tuple]]:
    """Each word's closest words in meaning as ``(_load_senses entry, cosine)``, nearest
    level first; {} on a failed read. Three reads whatever the number of words."""
    from services import prestudy
    try:
        rows = db.table('calibration_distractor_cache') \
            .select('anchor_sense_id, sense_ids, similarities').eq('mode', 'definition') \
            .in_('anchor_sense_id', sense_ids).execute().data or []
        senses = prestudy._load_senses(
            db, sorted({int(i) for r in rows for i in r['sense_ids']}), gloss_lang)
    except Exception as e:
        logger.warning('drill distractors: related words not read: %s', e)
        return {}
    return {int(r['anchor_sense_id']): [(senses[str(i)], sim)
                                        for i, sim in zip(r['sense_ids'], r['similarities'] or [])
                                        if str(i) in senses]
            for r in rows}


def _plain(text: str) -> str:
    return _NOT_TEXT.sub('', unicodedata.normalize('NFKC', text or '').lower())


def _heads(gloss: str) -> set:
    return {_plain(t) for t in gloss_terms(gloss)} - {''} or {_plain(gloss)}


def _explained_by(gloss: str, other: str) -> bool:
    """One gloss's equivalents used in the other's text: 'help' in 'support — helping
    someone else do something'."""
    return any(re.search(rf'\b{re.escape(t)}', other.lower()) for t in gloss_terms(gloss)
               if len(t) >= 3)


def _content(gloss: str) -> set:
    return {w[:5] for w in re.findall(r'[a-z]{5,}', gloss.lower())} - _FILLER


def _is_infinitive(gloss: str) -> bool:
    return gloss.lower().startswith('to ')


def also_right(word: Candidate, other: Candidate) -> bool:
    """Whether ``other`` could also be a right answer for ``word`` (when unsure: yes)."""
    if not other.lemma or not other.gloss:
        return True
    if word.lemma in other.lemma or other.lemma in word.lemma:
        return True
    if other.similarity is not None and other.similarity > MAX_SIMILARITY:
        return True
    if word.reading and _plain(word.reading) == _plain(other.reading):
        return True
    # How close the two are was never measured (the neighbour cache leaves out near
    # synonyms: 例如 / 比如), so one telling word in common is enough to doubt.
    if other.similarity is None and _content(word.gloss) & _content(other.gloss):
        return True
    a, b = _heads(word.gloss), _heads(other.gloss)
    if any(x == y or (min(len(x), len(y)) >= 4 and (x in y or y in x))
           for x in a for y in b):
        return True
    if _explained_by(word.gloss, other.gloss) or _explained_by(other.gloss, word.gloss):
        return True
    return ((len(other.lemma) >= 2 and other.lemma in word.own_def)
            or (len(word.lemma) >= 2 and word.lemma in other.own_def))


def _distance(word: Candidate, other: Candidate) -> float:
    """How far apart in level; a gloss of very different length also gives itself away."""
    level = abs(word.freq - other.freq) if word.freq is not None and other.freq is not None else 2.0
    return level + abs(len(word.gloss) - len(other.gloss)) / 60.0


def choose(word: Candidate, related: Iterable[Candidate], same_class: Iterable[Candidate],
           block: Iterable[Candidate]) -> List[dict]:
    """``[{lemma, def}]``, best first. ``same_class``: dictionary words of the word's part
    of speech; ``block``: the drill's other words, used only when the rest runs short."""
    out: List[dict] = []
    seen = {word.lemma, _plain(word.gloss)}

    def add(options: Iterable[Candidate], limit: int) -> None:
        for c in options:
            if len(out) >= limit:
                return
            if c.lemma in seen or _plain(c.gloss) in seen or also_right(word, c):
                continue
            seen.update((c.lemma, _plain(c.gloss)))
            out.append({'lemma': c.lemma, 'def': c.gloss})

    infinitive = _is_infinitive(word.gloss)

    def same_kind(c: Candidate) -> bool:
        # "to try" among three nouns gives itself away
        return c.pos == word.pos and _is_infinitive(c.gloss) == infinitive

    related = list(related)
    add((c for c in related if same_kind(c)), OPTIONS_PER_WORD)
    if len(out) < OPTIONS_PER_WORD:
        level = [c for c in same_class if same_kind(c)]
        kanji = set(_KANJI.findall(word.lemma))
        alike = sorted((c for c in level if kanji & set(c.lemma)), key=lambda c: _distance(word, c))
        add(alike, min(OPTIONS_PER_WORD, len(out) + MAX_LOOKALIKES))
        if len(out) < OPTIONS_PER_WORD:
            add(heapq.nsmallest(_NEAREST, level, key=lambda c: _distance(word, c)), OPTIONS_PER_WORD)
    add(related, OPTIONS_PER_WORD)
    add(block, OPTIONS_PER_WORD)
    return out


def _by_class(db, language_id: int, gloss_lang: Optional[int],
              classes: set) -> Dict[str, List[Candidate]]:
    """The dictionary's main meanings of these parts of speech, from the gloss pool
    already held in memory."""
    if not gloss_lang:
        return {}
    from services.vocabulary_ladder import definition_serving
    pool = definition_serving.get_pool(db, int(language_id), int(gloss_lang))
    if pool is None or not pool.ok:
        return {}
    out: Dict[str, List[Candidate]] = {}
    for (_, pos), lex in pool.by_level_pos.items():
        cls = pos_class(pos)
        if cls in classes:
            out.setdefault(cls, []).extend(
                Candidate(shown(e.lemma, language_id), e.definition, cls, e.frequency) for e in lex.entries)
    return out


def for_block(db, language_id: int, gloss_lang: Optional[int], senses: Dict[int, dict],
              related: Dict[int, List[tuple]]) -> Dict[int, List[dict]]:
    """The wrong options of every word of a drill block. ``senses``: {sense_id:
    ``_load_senses`` entry}; ``related``: from ``load_related``. A word with no gloss in
    the learner's language is asked in the study language, and so are its options."""
    shown_in = {sid: gloss_lang if candidate(s, language_id, gloss_lang).gloss else None
                for sid, s in senses.items()}
    words = {sid: candidate(s, language_id, shown_in[sid]) for sid, s in senses.items()}
    dictionary = _by_class(db, language_id, gloss_lang,
                           {w.pos for sid, w in words.items() if shown_in[sid]})
    return {sid: choose(w,
                        [candidate(s, language_id, shown_in[sid], sim) for s, sim in related.get(sid, [])],
                        dictionary.get(w.pos, []) if shown_in[sid] else [],
                        [candidate(s, language_id, shown_in[sid]) for i, s in senses.items() if i != sid])
            for sid, w in words.items()}
