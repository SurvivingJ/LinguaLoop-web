"""The definition shown with a ``cloze_typed`` blank, filled in at serve time.

A sentence with a blank and no options often fits several words, so the learner
is shown the meaning of the one to type. The stored item does not carry it: it
is read from the exercise's sense, in the learner's definition language where a
gloss exists and in the word's own language otherwise (``gloss_lookup``), with
the answer masked out of it.

Fill in the blank, word form and synonym items already carry a definition,
and for a ja or zh word it is in the studied language. Theirs is replaced when
the learner's language has a gloss of the meaning, and left alone otherwise
(TASK-1250).

``prepare`` reads and ``apply`` writes, so a caller that loads content
concurrently can run the read beside it (as with ``definition_serving``).
"""

from __future__ import annotations

import logging
from typing import Optional

from services.vocabulary.gloss_lookup import apply_definition_language_preference
from services.vocabulary.lexicon import mask_headword

logger = logging.getLogger(__name__)

TYPE = 'cloze_typed'
#: Types whose stored definition is replaced by a gloss, when there is one.
REPLACE_TYPES = frozenset({'cloze_completion', 'morphology_slot', 'synonym_antonym_match'})
_CHUNK = 200


class Definitions(dict):
    """``{sense_id: definition}``; ``glossed`` holds the senses whose text is in
    the learner's language rather than the word's own."""

    def __init__(self, definitions=(), glossed=()):
        super().__init__(definitions)
        self.glossed = frozenset(glossed)


def prepare(db, items: list[dict], *, nl_language_id: Optional[int],
            sense_key: str = 'sense_id', replace: bool = True) -> dict[int, str]:
    """``{sense_id: definition}`` for the typed blanks in ``items`` and, with a
    learner's language and ``replace``, for the ``REPLACE_TYPES`` items.

    Reads ids and types only, so it does not need the items' content yet.
    A failed read is logged and gives ``{}``: the session is still served.
    """
    types = {TYPE} | (REPLACE_TYPES if replace and nl_language_id else set())
    sense_ids = sorted({
        i[sense_key] for i in items
        if i.get('exercise_type') in types and i.get(sense_key) is not None
    })
    if not sense_ids:
        return {}
    try:
        rows: list[dict] = []
        for start in range(0, len(sense_ids), _CHUNK):
            rows += (
                db.table('dim_word_senses')
                .select('id, vocab_id, sense_rank, definition_level, definition, '
                        'dim_vocabulary!inner(language_id)')
                .in_('id', sense_ids[start:start + _CHUNK])
                .execute()
            ).data or []
        for row in rows:
            row['language_id'] = (row.get('dim_vocabulary') or {}).get('language_id')
        apply_definition_language_preference(db, rows, nl_language_id)
        return Definitions(
            {r['id']: r['definition'] for r in rows if r.get('definition')},
            (r['id'] for r in rows if r.get('definition_is_gloss')))
    except Exception as exc:
        logger.warning('typed-blank definition lookup failed: %s', exc)
        return {}


def apply(definitions: dict[int, str], items: list[dict], *,
          sense_key: str = 'sense_id') -> None:
    """Set ``content.word_definition`` on each typed blank in ``items``, and on
    each ``REPLACE_TYPES`` item whose definition has a gloss."""
    glossed = getattr(definitions, 'glossed', frozenset())
    for item in items:
        content = item.get('content')
        kind = item.get('exercise_type')
        sense_id = item.get(sense_key)
        if not isinstance(content, dict):
            continue
        if kind == TYPE:
            definition = definitions.get(sense_id)
        elif kind in REPLACE_TYPES and sense_id in glossed and _has_definition(content):
            definition = definitions.get(sense_id)
        else:
            continue
        if not definition:
            continue
        # A new dict: hydrated content is shared with the process cache.
        new = {**content, 'word_definition': _masked(definition, content)}
        if kind != TYPE and isinstance(content.get('nl'), dict):
            # The page copies nl.<code>.definition over word_definition.
            new['nl'] = {code: {k: v for k, v in block.items() if k != 'definition'}
                         if isinstance(block, dict) else block
                         for code, block in content['nl'].items()}
        item['content'] = new


def _has_definition(content: dict) -> bool:
    nl = content.get('nl')
    return bool(content.get('word_definition')) or (
        isinstance(nl, dict)
        and any(isinstance(b, dict) and b.get('definition') for b in nl.values()))


def attach(db, items: list[dict], *, nl_language_id: Optional[int],
           sense_key: str = 'sense_id', replace: bool = True) -> None:
    """``prepare`` then ``apply``, for items whose content is already loaded."""
    apply(prepare(db, items, nl_language_id=nl_language_id, sense_key=sense_key,
                  replace=replace),
          items, sense_key=sense_key)


def _masked(definition: str, content: dict) -> str:
    """``definition`` with every accepted answer and the lemma hidden."""
    key = content.get('correct_answer')
    words = {content.get('word'), content.get('target_word'),
             key if isinstance(key, str) else None,
             *((content.get('answer') or {}).get('accepted') or [])}
    # Longest first, so a short form does not break up a longer one.
    for word in sorted((w for w in words if w), key=len, reverse=True):
        definition = mask_headword(definition, word)
    return definition
