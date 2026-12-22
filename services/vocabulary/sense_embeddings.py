"""Sense-embedding helpers shared by the embed-on-create hook
(services/vocabulary/sense_generator.py) and the backfill script
(scripts/backfill_sense_embeddings.py).

They live here, not in scripts/, because the web app needs them at runtime and
the deploy leaves scripts/ out (.slugignore / .dockerignore).
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def build_text(lemma: str | None, definition: str | None) -> str:
    """The string that gets embedded.

    Defined once so the batch backfill and the embed-on-create hook can never
    disagree — a corpus half-embedded one way and half the other would produce
    silently wrong neighbours with nothing to indicate it.
    """
    lemma = (lemma or '').strip()
    definition = (definition or '').strip()
    if lemma and definition:
        return f'{lemma}: {definition}'
    return lemma or definition


#: dim_word_senses.embedding is halfvec(512) since 2026-10-28
#: (migrations/sense_vectors_native_standard_512.sql). text-embedding-3-small
#: is Matryoshka-trained: truncating to the first N dims and re-normalising is
#: exactly what the API's ``dimensions=N`` returns, so this keeps new vectors
#: identical in kind to the migrated ones. Topic/passage embeddings are NOT
#: sense embeddings and stay 1536-d — do not change EmbeddingService globally.
SENSE_EMBEDDING_DIMS = 512


def is_embedded_row(row: dict) -> bool:
    """True for the one row of a sense that stores its vector.

    The native standard row: definition_level 'standard' and the definition
    written in the word's own language. The database enforces the same rule
    (CHECK dim_word_senses_embedding_native_standard_chk).
    """
    return (row.get('definition_level') == 'standard'
            and row.get('definition_language_id') is not None
            and row.get('definition_language_id') == row.get('word_language_id'))


def sense_vector(vector: list[float] | None) -> list[float] | None:
    """Truncate a 1536-d embedding to SENSE_EMBEDDING_DIMS and L2-normalise it.

    Every writer of dim_word_senses.embedding must pass its vector through this;
    the column rejects any other length.
    """
    if not vector:
        return vector
    head = list(vector[:SENSE_EMBEDDING_DIMS])
    if len(head) != SENSE_EMBEDDING_DIMS:
        raise ValueError(f'expected >= {SENSE_EMBEDDING_DIMS} dims, got {len(vector)}')
    norm = sum(x * x for x in head) ** 0.5
    return [x / norm for x in head] if norm else head


# Vectors written per set_sense_embeddings call (migrations/set_sense_embeddings_rpc.sql).
# 512 floats a row keeps one call around 600 KB of JSON.
_WRITE_CHUNK = 100


def store_vectors(db, pairs: list[tuple[int, list[float]]], state: dict) -> tuple[int, int]:
    """Write (sense id, vector) pairs; returns (stored, failed).

    One set_sense_embeddings RPC call per chunk instead of one UPDATE per
    sense (each round trip is ~200 ms from the app region). When the RPC is
    missing or errors, the chunk falls back to the old per-row update and the
    rest of the run stays on that path.
    """
    stored = failed = 0
    for start in range(0, len(pairs), _WRITE_CHUNK):
        chunk = pairs[start:start + _WRITE_CHUNK]
        if state.get('rpc', True):
            try:
                db.rpc('set_sense_embeddings', {
                    'p_rows': [{'id': sid, 'embedding': vec} for sid, vec in chunk],
                }).execute()
                stored += len(chunk)
                continue
            except Exception as exc:
                logger.warning('set_sense_embeddings unavailable (%s); writing row by row', exc)
                state['rpc'] = False
        for sid, vec in chunk:
            try:
                db.table('dim_word_senses').update({'embedding': vec}, returning='minimal').eq('id', sid).execute()
                stored += 1
            except Exception as exc:
                logger.error('failed to store embedding for sense %s: %s', sid, exc)
                failed += 1
    return stored, failed
