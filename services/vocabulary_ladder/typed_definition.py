"""The definition shown with a ``cloze_typed`` blank, filled in at serve time.

A sentence with a blank and no options often fits several words, so the learner
is shown the meaning of the one to type. The stored item does not carry it: it
is read from the exercise's sense, in the learner's definition language where a
gloss exists and in the word's own language otherwise (``gloss_lookup``), with
the answer masked out of it.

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
_CHUNK = 200


def prepare(db, items: list[dict], *, nl_language_id: Optional[int],
            sense_key: str = 'sense_id') -> dict[int, str]:
    """``{sense_id: definition}`` for the typed blanks in ``items``.

    Reads ids and types only, so it does not need the items' content yet.
    A failed read is logged and gives ``{}``: the session is still served.
    """
    sense_ids = sorted({
        i[sense_key] for i in items
        if i.get('exercise_type') == TYPE and i.get(sense_key) is not None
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
        return {r['id']: r['definition'] for r in rows if r.get('definition')}
    except Exception as exc:
        logger.warning('typed-blank definition lookup failed: %s', exc)
        return {}


def apply(definitions: dict[int, str], items: list[dict], *,
          sense_key: str = 'sense_id') -> None:
    """Set ``content.word_definition`` on each typed blank in ``items``."""
    for item in items:
        content = item.get('content')
        if item.get('exercise_type') != TYPE or not isinstance(content, dict):
            continue
        definition = definitions.get(item.get(sense_key))
        if not definition:
            continue
        # A new dict: hydrated content is shared with the process cache.
        item['content'] = {**content, 'word_definition': _masked(definition, content)}


def attach(db, items: list[dict], *, nl_language_id: Optional[int],
           sense_key: str = 'sense_id') -> None:
    """``prepare`` then ``apply``, for items whose content is already loaded."""
    apply(prepare(db, items, nl_language_id=nl_language_id, sense_key=sense_key),
          items, sense_key=sense_key)


def _masked(definition: str, content: dict) -> str:
    """``definition`` with every accepted answer and the lemma hidden."""
    words = {content.get('word'), content.get('target_word'),
             *((content.get('answer') or {}).get('accepted') or [])}
    # Longest first, so a short form does not break up a longer one.
    for word in sorted((w for w in words if w), key=len, reverse=True):
        definition = mask_headword(definition, word)
    return definition
