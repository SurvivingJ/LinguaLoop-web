#!/usr/bin/env python3
"""
Backfill ``dim_word_senses.embedding`` (TASK-521).

Usage::

    python -m scripts.backfill_sense_embeddings --all-languages --dry-run
    python -m scripts.backfill_sense_embeddings --language 2 --apply
    python -m scripts.backfill_sense_embeddings --all-languages --batch 256 --apply

Dry run unless --apply is given.

What gets embedded, and why it matters
--------------------------------------
The embedded text is ``"{lemma}: {definition}"``, not the definition alone.
Definitions in this corpus are frequently short and generic ("a kind of tool",
"一种化学物质"), and several unrelated senses collapse onto nearly the same
vector when embedded bare. Prefixing the lemma keeps distinct senses distinct,
which is exactly the property the mid-band neighbour query depends on.

Only the native standard row of a sense is embedded (definition_level
'standard', definition language = word language). Its simple row and every
cross-language gloss row borrow that vector through the ``sense_embedding()``
SQL function, and a CHECK constraint rejects a vector on any other row
(migrations/sense_vectors_native_standard_512.sql, ADR-038).

Idempotent: senses that already carry an embedding are skipped, so an
interrupted run resumes and a re-run after adding senses pays only for the new
ones. ``--force`` re-embeds everything, which is right only after a model
change.

Cost is reported. text-embedding-3-small is cheap — about $0.02 per million
tokens, so a full 22k-sense backfill is a few cents — but the number is printed
rather than assumed.
"""

from __future__ import annotations

import logging
import sys

try:
    from _common import admin_db, base_parser, bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap

bootstrap(log_level=None)


logger = logging.getLogger('backfill_embeddings')

_PAGE = 1000
_USD_PER_MILLION_TOKENS = 0.02          # text-embedding-3-small

# Shared with the embed-on-create hook; re-exported here for existing callers.
from services.vocabulary.sense_embeddings import (  # noqa: E402,F401
    SENSE_EMBEDDING_DIMS, build_text, is_embedded_row, sense_vector, store_vectors,
)


def fetch_pending(db, language_id: int, force: bool) -> list[dict]:
    """Native standard senses needing an embedding, paired with their lemma."""
    out: list[dict] = []
    offset = 0
    while True:
        query = (
            db.table('dim_word_senses')
            .select('id, definition, dim_vocabulary!inner(lemma)')
            .eq('word_language_id', language_id)
            .eq('definition_language_id', language_id)
            .eq('definition_level', 'standard')
            .order('id')
            .range(offset, offset + _PAGE - 1)
        )
        if not force:
            query = query.is_('embedding', 'null')
        rows = query.execute().data or []
        for row in rows:
            vocab = row.get('dim_vocabulary') or {}
            text = build_text(vocab.get('lemma'), row.get('definition'))
            if text:
                out.append({'id': row['id'], 'text': text})
        if len(rows) < _PAGE:
            break
        offset += _PAGE
    return out


def embed_and_store(db, embedder, rows: list[dict], batch_size: int) -> dict:
    """Embed in batches and write the vectors back in chunks."""
    stats = {'embedded': 0, 'failed': 0, 'api_calls': 0, 'tokens_est': 0}
    write_state: dict = {}
    for start in range(0, len(rows), batch_size):
        window = rows[start:start + batch_size]
        try:
            vectors = embedder.embed_batch([r['text'] for r in window])
        except Exception as exc:
            logger.error('embedding call failed for %d rows: %s', len(window), exc)
            stats['failed'] += len(window)
            continue

        stats['api_calls'] += 1
        # Rough token estimate for the cost line: this wrapper does not surface
        # API usage, and a 4-chars-per-token heuristic is close enough to catch
        # an order-of-magnitude surprise.
        stats['tokens_est'] += sum(len(r['text']) for r in window) // 4

        pairs = []
        for row, vector in zip(window, vectors):
            if not vector:
                stats['failed'] += 1
                continue
            pairs.append((row['id'], sense_vector(vector)))
        stored, failed = store_vectors(db, pairs, write_state)
        stats['embedded'] += stored
        stats['failed'] += failed

        logger.info('  %d/%d embedded', stats['embedded'], len(rows))
    return stats


def main() -> None:
    parser = base_parser(description='Backfill sense embeddings (dry run unless --apply)')
    parser.add_argument('--language', type=int, choices=[1, 2, 3])
    parser.add_argument('--all-languages', action='store_true')
    parser.add_argument('--batch', type=int, default=256,
                        help='texts per embedding API call (default 256)')
    parser.add_argument('--limit', type=int, default=None,
                        help='stop after this many senses')
    parser.add_argument('--force', action='store_true',
                        help='re-embed senses that already have a vector')
    args = parser.parse_args()

    if not args.language and not args.all_languages:
        parser.error('pass --language or --all-languages')

    logging.basicConfig(level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s',
                        stream=sys.stdout)
    for noisy in ('httpx', 'httpcore', 'openai', 'urllib3'):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    db = admin_db()

    languages = [1, 2, 3] if args.all_languages else [args.language]
    total = {'embedded': 0, 'failed': 0, 'api_calls': 0, 'tokens_est': 0}

    for language_id in languages:
        rows = fetch_pending(db, language_id, args.force)
        if args.limit:
            rows = rows[:args.limit]
        logger.info('language %s: %d senses to embed', language_id, len(rows))
        if not rows:
            continue
        if args.dry_run:
            for row in rows[:5]:
                logger.info('  [dry-run] sense %s -> %r', row['id'], row['text'][:80])
            continue

        from services.topic_generation.agents.embedder import EmbeddingService
        stats = embed_and_store(db, EmbeddingService(), rows, args.batch)
        logger.info('language %s: %s', language_id, stats)
        for key in total:
            total[key] += stats[key]

    if not args.dry_run:
        logger.info('total: %s (~$%.4f)', total,
                    total['tokens_est'] / 1_000_000 * _USD_PER_MILLION_TOKENS)


if __name__ == '__main__':
    main()
