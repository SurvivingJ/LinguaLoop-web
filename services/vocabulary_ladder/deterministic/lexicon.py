"""
Per-language lexicon index — the corpus lookup deterministic builders share.

Several generators need to ask the same kinds of question about the *rest* of
the vocabulary, not just the sense in hand:

  * ``definition_match`` — "give me three definitions from senses at this
    word's tier" (a C2 definition among A1 options is answerable without
    knowing the word).
  * ``pinyin_to_hanzi`` / ``reading_to_kanji`` — "give me three real words that
    share this reading" (TASK-529's homophone index), then "three that share a
    character component", then frequency-band filler.

Doing that with one query per sense would be ~9,000 round trips in a full
three-language batch. Instead each language's lexicon is loaded once into
memory — a few thousand rows — and every builder queries the local structure.

Distinct from ``VocabularyKnowledgeService.get_distractors``, which is a
per-sense RPC with no tier guard: that call is still correct for the serve
path, where one round trip is cheap and the corpus may have moved.

Cache lifetime
--------------
Process-lifetime, keyed by language. The batch runner is a short-lived process
and the corpus does not change under it; a long-running web process that
renders the odd sense on demand gets a slightly stale frequency picture, which
costs nothing because these are *distractors*. :func:`reset_cache` exists for
tests and for the queue drain, which may run after a backfill has added senses.

Degradation
-----------
Every accessor returns ``[]`` rather than raising when the database is absent
or a table is empty. ``dim_character_components`` in particular is populated by
a separate licensed import (TASK-529) and may legitimately not exist yet — the
reverse-reading generator must still work off homophones alone.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import random
import re
import threading
import unicodedata
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

_PAGE = 1000            # supabase-py caps a select at 1000 rows by default


@dataclass(slots=True)
class LexEntry:
    """One sense, flattened to what a distractor picker needs."""

    sense_id: int
    lemma: str
    definition: str
    pronunciation: str
    reading_key: str                 # normalised pronunciation, for homophones
    tier: str | None
    frequency: float | None
    semantic_class: str | None
    sense_rank: int | None


@dataclass
class Lexicon:
    """An in-memory slice of one language's vocabulary."""

    language_id: int
    entries: list[LexEntry] = field(default_factory=list)
    by_reading: dict[str, list[LexEntry]] = field(default_factory=dict)
    by_lemma: dict[str, LexEntry] = field(default_factory=dict)
    lemma_readings: dict[str, set[str]] = field(default_factory=dict)
    components: dict[str, set[str]] = field(default_factory=dict)
    # sense_id -> entry, built on first frequency_of (a scan of every entry per
    # lookup before; 0.7 ms on the 28,700 zh senses)
    _by_sense: dict[int, LexEntry] | None = field(default=None, repr=False, compare=False)

    def is_polyphonic(self, lemma: str) -> bool:
        """Whether the corpus records more than one reading for this lemma.

        Drives the contextual-reading requirement (TASK-516): for 行 or 重 the
        question "what is the reading?" has no single answer, so the item must
        show the P1 sentence that fixes which one is meant.
        """
        return len(self.lemma_readings.get(lemma, ())) > 1

    # -- definition distractors -------------------------------------------

    def frequency_of(self, sense_id: int | None, lemma: str | None) -> float | None:
        """Zipf-style frequency of a sense's word, or None when unknown.

        Looked up by sense id first (exact), then by lemma (the first sense of
        that lemma). The shared yardstick for "how hard is this word": every
        entry carries it, unlike the sentence ``complexity_tier`` that the
        pipeline hands builders, which is a property of one example sentence.
        """
        if self._by_sense is None:
            index: dict[int, LexEntry] = {}
            for e in self.entries:
                if e.frequency is not None:
                    index.setdefault(e.sense_id, e)
            self._by_sense = index
        hit = self._by_sense.get(sense_id) if sense_id is not None else None
        if hit is not None:
            return hit.frequency
        entry = self.by_lemma.get(lemma or '')
        return entry.frequency if entry is not None else None

    # (frequency half-width or None, (min, max) definition-length ratio or None),
    # tightest first. A distractor from an earlier stage is always preferred.
    _DEFINITION_STAGES: tuple = (
        (1.0, (0.6, 1.6)),
        (2.0, (0.6, 1.6)),
        (2.0, (0.4, 2.5)),
        (None, (0.4, 2.5)),
        (None, None),
    )

    def definitions_near(
        self,
        frequency: float | None,
        key_definition: str,
        exclude_sense_ids: set[int],
        count: int = 3,
        rng: random.Random | None = None,
    ) -> list[str]:
        """Distinct definitions from senses that look like the key's.

        A wrong option has to compete with the right one on *difficulty* and
        on *shape*, or the item is answerable without knowing the word: a
        C2-register definition beside three plain ones, or the one option
        that is three times longer than its neighbours. Two cheap, comparable
        signals stand in for "same difficulty":

          * word frequency within a band of the target's (common words with
            common words), and
          * definition length within a ratio of the key's.

        Candidates are taken stage by stage, tightest first
        (:attr:`_DEFINITION_STAGES`), so a slightly looser pick only appears
        when the tight pool cannot fill ``count`` — a slightly easy item beats
        no item. A target with unknown frequency skips the frequency band and
        is matched on length alone. (The pipeline's ``tier`` is a sentence
        complexity label, T1/T3/T6, which the entries' ``definition_level``
        can never equal — that mismatch is why the old tier guard did nothing.)
        """
        rng = rng or random
        key_len = len((key_definition or '').strip())
        seen: set[str] = {(key_definition or '').strip()}
        picked: list[str] = []

        pool = [e for e in self.entries
                if e.definition and e.sense_id not in exclude_sense_ids]
        rng.shuffle(pool)

        for width, ratio in self._DEFINITION_STAGES:
            for entry in pool:
                if len(picked) >= count:
                    return picked
                text = entry.definition.strip()
                if not text or text in seen:
                    continue
                if width is not None and frequency is not None:
                    if entry.frequency is None or abs(entry.frequency - frequency) > width:
                        continue
                if ratio is not None and key_len:
                    if not (ratio[0] * key_len <= len(text) <= ratio[1] * key_len):
                        continue
                seen.add(text)
                picked.append(text)
        return picked[:count]

    # -- reading distractors (TASK-529) -----------------------------------

    def homophones(self, reading: str, exclude: set[str], count: int = 3) -> list[str]:
        """Real lemmas sharing this reading — the strongest reverse-direction foil.

        Ordered most-frequent-first: a homophone the learner has actually met
        is a live temptation, one they have never seen is noise.
        """
        pool = self.by_reading.get(normalise_reading(reading), [])
        out: list[str] = []
        seen = set(exclude)
        for entry in sorted(pool, key=_frequency_desc):
            if entry.lemma in seen:
                continue
            seen.add(entry.lemma)
            out.append(entry.lemma)
            if len(out) >= count:
                break
        return out

    def component_neighbours(
        self, lemma: str, exclude: set[str], count: int = 3,
    ) -> list[str]:
        """Lemmas sharing a character component with ``lemma``.

        The 张/章/掌 case: not homophones of each other in every tone, but
        visually confusable because they share structure. Requires
        ``dim_character_components`` to be populated; returns [] otherwise.
        """
        if not self.components:
            return []
        wanted: set[str] = set()
        for char in lemma:
            wanted |= self.components.get(char, set())
        if not wanted:
            return []

        scored: list[tuple[int, LexEntry]] = []
        seen = set(exclude)
        for entry in self.entries:
            if entry.lemma in seen or len(entry.lemma) != len(lemma):
                continue
            shared = 0
            for char in entry.lemma:
                shared += len(self.components.get(char, set()) & wanted)
            if shared:
                scored.append((shared, entry))
        scored.sort(key=lambda pair: (-pair[0], _frequency_desc(pair[1])))

        out: list[str] = []
        for _, entry in scored:
            if entry.lemma in seen:
                continue
            seen.add(entry.lemma)
            out.append(entry.lemma)
            if len(out) >= count:
                break
        return out

    def frequency_band_fillers(
        self,
        lemma: str,
        exclude: set[str],
        count: int = 3,
        band: float = 0.7,
        rng: random.Random | None = None,
    ) -> list[str]:
        """Same-length lemmas of similar frequency — the last-resort padding.

        Matching frequency matters more than it looks: padding a common word's
        options with obscure ones lets the learner answer by recognition alone.

        The band *widens* rather than giving up. A word at the very top or
        bottom of the frequency range has no neighbours within ±0.7, and
        returning nothing there would drop the exercise entirely — trading a
        real item for a marginal gain in distractor quality. Order is always
        nearest-frequency-first, so the widening only ever appends worse
        matches after the good ones are exhausted.
        """
        rng = rng or random
        anchor = self.by_lemma.get(lemma)
        target = anchor.frequency if anchor else None
        seen = set(exclude)
        seen.add(lemma)

        candidates = [
            e for e in self.entries
            if e.lemma not in seen and len(e.lemma) == len(lemma)
        ]
        rng.shuffle(candidates)
        if target is not None:
            candidates.sort(
                key=lambda e: (
                    abs(e.frequency - target) if e.frequency is not None else 99,
                    0 if (e.frequency is not None
                          and abs(e.frequency - target) <= band) else 1,
                )
            )

        out: list[str] = []
        for entry in candidates:
            if entry.lemma in seen:
                continue
            seen.add(entry.lemma)
            out.append(entry.lemma)
            if len(out) >= count:
                break
        return out


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

_PARENTHESISED = re.compile(r'\(([^)]*)\)')


def normalise_reading(pronunciation: str | None) -> str:
    """Reduce a stored pronunciation to a comparable homophone key.

    Chinese rows carry both notations (``"zhāng (zhang1)"``); the numbered form
    in parentheses is the stable one, so it wins when present. Tone *is* part
    of the key — 张 and 章 are homophones, 张 and 掌 are not, and conflating
    them would produce distractors a native speaker would never confuse.

    Japanese readings are already kana; they are just stripped and NFC-folded.
    """
    text = (pronunciation or '').strip()
    if not text:
        return ''
    numbered = _PARENTHESISED.search(text)
    if numbered:
        text = numbered.group(1)
    text = unicodedata.normalize('NFC', text)
    return ''.join(text.lower().split())


def _frequency_desc(entry: LexEntry) -> float:
    """Sort key: most frequent first.

    ``dim_vocabulary.frequency_rank`` holds a **Zipf score** (observed range
    0.25–6.56), so higher is more common. The column name is a historical
    misnomer and reading it as a rank inverts every ordering that touches it.
    """
    return -(entry.frequency if entry.frequency is not None else -1.0)


# ---------------------------------------------------------------------------
# Loading + cache
# ---------------------------------------------------------------------------

_cache: dict[int, Lexicon] = {}
_lock = threading.Lock()


def reset_cache() -> None:
    """Drop every cached language. For tests and post-backfill drains."""
    global _components
    with _lock:
        _cache.clear()
    with _components_lock:
        _components = None


def get_lexicon(db, language_id: int) -> Lexicon:
    """Load (or return the cached) lexicon for a language.

    Never raises: a load failure yields an empty lexicon and every accessor
    degrades to ``[]``, so a database blip costs distractor *quality*, not the
    whole batch.
    """
    with _lock:
        cached = _cache.get(language_id)
    if cached is not None:
        return cached

    lex = Lexicon(language_id=language_id)
    if db is not None:
        try:
            lex.entries = _load_entries(db, language_id)
            lex.components = _load_components(db)
        except Exception as exc:
            logger.error('lexicon load failed for language %s: %s', language_id, exc)
            lex.entries = []

    for entry in lex.entries:
        if entry.reading_key:
            lex.by_reading.setdefault(entry.reading_key, []).append(entry)
            lex.lemma_readings.setdefault(entry.lemma, set()).add(entry.reading_key)
        lex.by_lemma.setdefault(entry.lemma, entry)

    with _lock:
        _cache[language_id] = lex
    logger.info(
        'lexicon language=%s: %d senses, %d reading keys, %d component chars',
        language_id, len(lex.entries), len(lex.by_reading), len(lex.components),
    )
    return lex


def _load_entries(db, language_id: int) -> list[LexEntry]:
    """Page through the language's senses joined to their vocabulary rows."""
    entries: list[LexEntry] = []
    offset = 0
    while True:
        resp = (
            db.table('dim_word_senses')
            .select(
                'id, definition, pronunciation, sense_rank, definition_level,'
                'dim_vocabulary!inner(lemma, language_id, frequency_rank, semantic_class)'
            )
            .eq('dim_vocabulary.language_id', language_id)
            # Native rows only: a word's own-language sense has
            # definition_language_id == its language_id. Cross-language
            # 'llm_gloss' rows share the same vocab_id, and letting them in
            # put English definitions in a Japanese word's distractor pool
            # (mixed-language options).
            .eq('definition_language_id', language_id)
            .order('id')
            .range(offset, offset + _PAGE - 1)
            .execute()
        )
        rows = resp.data or []
        for row in rows:
            vocab = row.get('dim_vocabulary') or {}
            lemma = (vocab.get('lemma') or '').strip()
            if not lemma:
                continue
            pronunciation = row.get('pronunciation') or ''
            entries.append(LexEntry(
                sense_id=row['id'],
                lemma=lemma,
                definition=(row.get('definition') or '').strip(),
                pronunciation=pronunciation,
                reading_key=normalise_reading(pronunciation),
                tier=row.get('definition_level'),
                frequency=vocab.get('frequency_rank'),
                semantic_class=vocab.get('semantic_class'),
                sense_rank=row.get('sense_rank'),
            ))
        if len(rows) < _PAGE:
            break
        offset += _PAGE
    return entries


# Character -> component set. dim_character_components is the same for every
# language, so it is read once per process (with gunicorn --preload, once per
# master) and shared by every language's Lexicon.
COMPONENTS_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
    'data', 'lexicon', 'character_components.json.gz',
)
_components: dict[str, set[str]] | None = None
_components_lock = threading.Lock()


def _load_components(db) -> dict[str, set[str]]:
    """Character → component set (process-wide, loaded once).

    Source, in order: the file ``scripts/build_character_components_file.py``
    writes at deploy time (``COMPONENTS_FILE``, or ``CHARACTER_COMPONENTS_FILE``
    if set), else ``dim_character_components`` read in primary-key order with
    keyset paging, so each page is an index range scan rather than the full
    scan and sort that LIMIT/OFFSET ordered by ``character`` cost.

    An absent or empty table is a normal state before the TASK-529 import has
    been run, so a failure is logged at debug and gives ``{}`` (not cached, so
    a later load can still succeed).
    """
    global _components
    with _components_lock:
        if _components is not None:
            return _components
        mapping = _read_components_file(os.environ.get('CHARACTER_COMPONENTS_FILE') or COMPONENTS_FILE)
        if mapping is None:
            mapping = _read_components_table(db)
        if mapping:
            _components = mapping
        return mapping


def _read_components_file(path: str) -> dict[str, set[str]] | None:
    """``{char: [components]}`` gzipped JSON → mapping; None when absent or unreadable."""
    if not path or not os.path.exists(path):
        return None
    try:
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            raw = json.load(f)
        mapping = {c: set(parts or ()) for c, parts in raw.items() if c}
    except Exception as exc:
        logger.warning('character components file %s unreadable, using the table: %s', path, exc)
        return None
    logger.info('character components: %d from %s', len(mapping), path)
    return mapping


def iter_component_rows(db):
    """Every ``(character, components)`` row, in ``character`` order (keyset paging)."""
    last = None
    while True:
        query = db.table('dim_character_components').select('character, components')
        if last is not None:
            query = query.gt('character', last)
        rows = query.order('character').limit(_PAGE).execute().data or []
        for row in rows:
            yield row
        if len(rows) < _PAGE:
            return
        last = rows[-1]['character']


def _read_components_table(db) -> dict[str, set[str]]:
    mapping: dict[str, set[str]] = {}
    if db is None:
        return mapping
    try:
        for row in iter_component_rows(db):
            char = row.get('character')
            if char:
                mapping[char] = set(row.get('components') or ())
    except Exception as exc:
        logger.debug('dim_character_components unavailable: %s', exc)
        return {}
    return mapping
