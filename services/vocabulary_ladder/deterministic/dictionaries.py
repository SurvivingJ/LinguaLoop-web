"""
Measure-word dictionaries — Chinese classifiers and Japanese counters.

Both languages force the same choice on a learner: to say "three ___" you must
know which measure word the noun takes. Chinese calls them classifiers (量词),
Japanese counters (助数詞), and pedagogically they behave identically — a small
closed set, organised into semantic groups, with a generic fallback that makes
every item trivially answerable if you let it in.

That last point is the design constraint. 个 in Chinese and つ/個 in Japanese are
the "when in doubt" measure words; a learner who answers 个 every time is right
often enough that an item offering it teaches nothing. Both are excluded here
by form, mirroring the exclusion baked into ``get_classifier_drill_session``.

Distractors come from the answer's own semantic group (round-flat-things,
long-thin-things, machines, …) so the item asks *which* group the noun belongs
to rather than whether the learner can spot a nonsense option. Groups labelled
``general`` are the exception: their members are not semantically coherent, so
group-based foils would be arbitrary and the picker falls through to
low-difficulty-tier padding instead.

Distractors must also be *wrong*. Anything paired with the noun in any row —
any sense, or lemma-level — is excluded, and a few measure words that fit
almost any noun (种, 群, 些, …; see ``NEVER_DISTRACTOR``) are never offered.

Pairs are indexed strictly: lemma-level rows (``noun_sense_id`` null) under
``by_lemma``, sense rows under ``by_sense``, and every row under
``forms_by_lemma`` for distractor exclusion. A sense's accepted answers are its
own rows first, then the lemma-level rows. Within each list the order is
``is_primary`` desc, ``frequency_score`` desc (nulls last), row id asc, so the
answer key (``answers[0]``) is stable from run to run.

One index per (language, kind) is loaded once per process — a batch renders
thousands of senses and must not issue a dictionary query per noun.
"""

from __future__ import annotations

import logging
import random
import threading
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

_PAGE = 1000

# Table names differ, shape does not.
_SCHEMAS: dict[str, dict[str, str]] = {
    'classifier': {
        'words': 'dim_classifiers',
        'pairs': 'dim_classifier_noun_pairs',
        'groups': 'dim_classifier_distractor_groups',
        'form': 'hanzi',
        'reading': 'pinyin_display',
        'word_fk': 'classifier_id',
        'extra': '',
    },
    'counter': {
        'words': 'dim_counters',
        'pairs': 'dim_counter_noun_pairs',
        'groups': 'dim_counter_distractor_groups',
        'form': 'counter',
        'reading': 'reading',
        'word_fk': 'counter_id',
        # Counters fuse with the numeral (一本 いっぽん); the irregular forms
        # live here as jsonb keyed by numeral string: {"1": "いっぽん", ...}.
        'extra': ', numeral_readings',
    },
}

# Generic measure words, excluded as both answers and distractors.
GENERIC_FORMS: dict[str, frozenset[str]] = {
    'classifier': frozenset({'个', '個'}),
    'counter': frozenset({'つ', '個', 'こ'}),
}

# Measure words that fit almost any noun ("a kind of", "a group of", "a pile
# of", "a dozen"). Offered as a foil they are usually *also* correct, so they
# never appear as distractors — from the semantic group or the tier padding.
# They may still be accepted answers when the dictionary pairs them.
NEVER_DISTRACTOR: dict[str, frozenset[str]] = {
    'classifier': frozenset({'种', '群', '些', '点', '堆', '批', '打'}),
    # 点 counts goods/items of almost any kind (服を三点, 商品を五点).
    'counter': frozenset({'点'}),
}

# Distractor-group labels whose members measure *contents* (a cup of, a bottle
# of, a box of). For a noun like 咖啡 every container is grammatical, so an
# item keyed on one of them has several right answers; the builders skip it.
CONTAINER_GROUPS: dict[str, frozenset[str]] = {
    'classifier': frozenset({'containers'}),
    'counter': frozenset({'vessels'}),
}

# Collective and part measures ("a flock of", "a bunch of", "a clove of",
# "a row of"). A noun whose only non-generic answers are these has no
# individual measure word to ask about, so the builders skip it.
COLLECTIVE_FORMS: dict[str, frozenset[str]] = {
    'classifier': frozenset({'群', '堆', '批', '串', '瓣', '打', '列', '袋', '盘'}),
    'counter': frozenset(),
}

# Vague measures ("a kind of", "some", "a bit of") fit nearly any noun, so a
# noun whose only answer is one of these has nothing to test either.
VAGUE_FORMS: dict[str, frozenset[str]] = {
    'classifier': frozenset({'种', '些', '点'}),
    'counter': frozenset(),
}

# 一 + counter when the dictionary lists no irregular reading for "1".
_ICHI = 'いち'


@dataclass(frozen=True)
class MeasureWord:
    id: int
    form: str
    reading: str
    semantic_label: str
    group_id: int | None
    group_label: str
    difficulty_tier: int | None
    # Counters only: numeral string -> fused reading ({"1": "いっぽん"}).
    # Sparse — only irregular numerals are listed. Excluded from eq/hash.
    numeral_readings: dict[str, str] = field(
        default_factory=dict, compare=False, hash=False)

    def numeral_reading(self, numeral: str = '1') -> str:
        """Reading of numeral + this counter (一本 → いっぽん).

        Falls back to いち + reading for "1" when no irregular form is listed;
        other numerals with no entry return ''.
        """
        reading = (self.numeral_readings or {}).get(numeral)
        if reading:
            return reading
        if numeral == '1' and self.reading:
            return _ICHI + self.reading
        return ''


def _pair_sort_key(row: dict) -> tuple:
    """is_primary desc, frequency_score desc (nulls last), id asc."""
    freq = row.get('frequency_score')
    try:
        freq = float(freq) if freq is not None else None
    except (TypeError, ValueError):
        freq = None
    row_id = row.get('id')
    return (
        not row.get('is_primary'),
        freq is None,
        -(freq or 0.0),
        row_id if isinstance(row_id, int) else float('inf'),
    )


@dataclass
class MeasureIndex:
    """One language's measure-word dictionary, queryable by noun."""

    kind: str
    language_id: int
    words: dict[int, MeasureWord] = field(default_factory=dict)
    by_group: dict[int, list[int]] = field(default_factory=dict)
    by_lemma: dict[str, list[int]] = field(default_factory=dict)
    by_sense: dict[int, list[int]] = field(default_factory=dict)
    # Every word paired with the lemma in any row (any sense or lemma-level).
    # Used only to keep correct measure words out of the distractors.
    forms_by_lemma: dict[str, list[int]] = field(default_factory=dict)

    @property
    def is_loaded(self) -> bool:
        return bool(self.words and (self.by_lemma or self.by_sense))

    def paired_ids(self, lemma: str) -> set[int]:
        """Ids of every measure word the lemma is paired with, in any row."""
        return set(self.forms_by_lemma.get(lemma, ())) | set(
            self.by_lemma.get(lemma, ()))

    def is_container_key(self, word: MeasureWord) -> bool:
        return word.group_label in CONTAINER_GROUPS.get(self.kind, frozenset())

    def only_collective(self, answers: list[MeasureWord]) -> bool:
        """True when every (non-generic) answer is a collective, part or
        vague measure, leaving no individual measure word to ask about."""
        collective = (COLLECTIVE_FORMS.get(self.kind, frozenset())
                      | VAGUE_FORMS.get(self.kind, frozenset()))
        return bool(answers) and all(w.form in collective for w in answers)

    def answers_for(self, lemma: str, sense_id: int | None = None) -> list[MeasureWord]:
        """Every acceptable measure word for this noun, primary first.

        Multi-acceptable is the norm, not an edge case (书 takes 本 and 册), so
        callers must treat the whole list as correct rather than only ``[0]``.
        This sense's own rows come first (面 "noodles" → 碗 is not a pair for
        面 "face"), followed by the lemma-level rows, which hold for every
        sense. Another sense's rows never apply. Deduplicated by form, generic
        forms removed.
        """
        ids: list[int] = []
        if sense_id is not None:
            ids.extend(self.by_sense.get(sense_id, ()))
        ids.extend(self.by_lemma.get(lemma, ()))
        generic = GENERIC_FORMS.get(self.kind, frozenset())
        out: list[MeasureWord] = []
        seen: set[str] = set()
        for i in ids:
            word = self.words.get(i)
            if word is None or word.form in generic or word.form in seen:
                continue
            seen.add(word.form)
            out.append(word)
        return out

    def distractors_for(
        self,
        answers: list[MeasureWord],
        count: int = 3,
        rng: random.Random | None = None,
        *,
        lemma: str | None = None,
    ) -> list[MeasureWord]:
        """Three foils from the answer's semantic group, padded if thin.

        Always returns ``count`` when the dictionary holds enough words at all —
        an item with two options is worse than no item, so the caller checks
        the length and skips rather than shipping a degraded MCQ.

        A foil must be wrong: with ``lemma`` given, every measure word paired
        with that lemma in any row (any sense, or lemma-level) is excluded, by
        id and by form. Generic and ``NEVER_DISTRACTOR`` forms are excluded
        from both the group pool and the padding.
        """
        rng = rng or random
        if not answers:
            return []
        banned_forms = (
            GENERIC_FORMS.get(self.kind, frozenset())
            | NEVER_DISTRACTOR.get(self.kind, frozenset())
            | {w.form for w in answers}
        )
        taken = {w.id for w in answers}
        if lemma is not None:
            paired = self.paired_ids(lemma)
            taken |= paired
            banned_forms |= {
                self.words[i].form for i in paired if i in self.words}

        def usable(w: MeasureWord) -> bool:
            return w.id not in taken and w.form not in banned_forms

        primary = answers[0]
        pool: list[MeasureWord] = []
        if primary.group_label != 'general' and primary.group_id is not None:
            pool = [
                self.words[i] for i in self.by_group.get(primary.group_id, ())
                if i in self.words and usable(self.words[i])
            ]
            pool.sort(key=lambda w: (w.difficulty_tier or 99, rng.random()))

        picked = pool[:count]
        if len(picked) < count:
            taken |= {w.id for w in picked}
            banned_forms |= {w.form for w in picked}
            filler = [
                w for w in self.words.values()
                if usable(w) and (w.difficulty_tier or 99) <= 2
            ]
            rng.shuffle(filler)
            picked += filler[: count - len(picked)]
        return picked[:count]


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

_cache: dict[tuple[str, int], MeasureIndex] = {}
_lock = threading.Lock()


def reset_cache() -> None:
    with _lock:
        _cache.clear()


def get_index(db, kind: str, language_id: int) -> MeasureIndex:
    """Load (or return the cached) dictionary for a (kind, language).

    A missing table is a normal state — ``dim_counters`` does not exist until
    the TASK-530 migration is applied — so failure yields an empty index and
    the builder skips with a reason rather than raising.
    """
    key = (kind, language_id)
    with _lock:
        cached = _cache.get(key)
    if cached is not None:
        return cached

    index = MeasureIndex(kind=kind, language_id=language_id)
    schema = _SCHEMAS.get(kind)
    if db is not None and schema is not None:
        try:
            _load(db, schema, index)
        except Exception as exc:
            logger.info(
                '%s dictionary unavailable for language %s: %s',
                kind, language_id, exc,
            )

    with _lock:
        _cache[key] = index
    if index.is_loaded:
        logger.info(
            '%s dictionary language=%s: %d words, %d nouns',
            kind, language_id, len(index.words), len(index.forms_by_lemma),
        )
    return index


def _load(db, schema: dict[str, str], index: MeasureIndex) -> None:
    groups: dict[int, str] = {}
    resp = db.table(schema['groups']).select('id, label').execute()
    for row in resp.data or []:
        groups[row['id']] = row.get('label') or ''

    resp = (
        db.table(schema['words'])
        .select(
            f"id, {schema['form']}, {schema['reading']}, semantic_label, "
            f"distractor_group_id, difficulty_tier{schema.get('extra', '')}"
        )
        .eq('language_id', index.language_id)
        .execute()
    )
    for row in resp.data or []:
        group_id = row.get('distractor_group_id')
        word = MeasureWord(
            id=row['id'],
            form=row.get(schema['form']) or '',
            reading=row.get(schema['reading']) or '',
            semantic_label=row.get('semantic_label') or '',
            group_id=group_id,
            group_label=groups.get(group_id, ''),
            difficulty_tier=row.get('difficulty_tier'),
            numeral_readings=_numeral_readings(row.get('numeral_readings')),
        )
        if not word.form:
            continue
        index.words[word.id] = word
        if group_id is not None:
            index.by_group.setdefault(group_id, []).append(word.id)

    rows: list[dict] = []
    offset = 0
    while True:
        resp = (
            db.table(schema['pairs'])
            .select(
                f"id, lemma_text, noun_sense_id, {schema['word_fk']}, "
                f'is_primary, frequency_score'
            )
            .eq('language_id', index.language_id)
            # Stable answer key and stable paging: is_primary desc,
            # frequency_score desc nulls last, id asc. (The nulls-last spec is
            # passed in the column string — postgrest-py's ``nullsfirst=False``
            # emits nothing, and Postgres puts nulls first under DESC.)
            .order('is_primary', desc=True)
            .order('frequency_score.desc.nullslast')
            .order('id')
            .range(offset, offset + _PAGE - 1)
            .execute()
        )
        page = resp.data or []
        rows.extend(page)
        if len(page) < _PAGE:
            break
        offset += _PAGE

    _index_pairs(index, rows, schema['word_fk'])


def _numeral_readings(raw) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, str) and v}


def _index_pairs(index: MeasureIndex, rows: list[dict], word_fk: str) -> None:
    """File pair rows into the index, best pair first within every list.

    Lemma-level rows (``noun_sense_id`` null) go under ``by_lemma`` only;
    sense rows under ``by_sense`` only — a pair written for one sense must not
    become the key for every other sense of the lemma. Every row also lands in
    ``forms_by_lemma`` so distractor picking can exclude it.
    """
    for row in sorted(rows, key=_pair_sort_key):
        word_id = row.get(word_fk)
        if word_id is None or word_id not in index.words:
            continue
        lemma = (row.get('lemma_text') or '').strip()
        sense_id = row.get('noun_sense_id')
        if sense_id is not None:
            bucket = index.by_sense.setdefault(sense_id, [])
        elif lemma:
            bucket = index.by_lemma.setdefault(lemma, [])
        else:
            bucket = None
        if bucket is not None and word_id not in bucket:
            bucket.append(word_id)
        if lemma:
            every = index.forms_by_lemma.setdefault(lemma, [])
            if word_id not in every:
                every.append(word_id)
