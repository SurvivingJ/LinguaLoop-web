#!/usr/bin/env python3
"""
Backfill empty dim_word_senses.pronunciation values (deterministic, no LLM cost).

New rows get theirs when they are written (services/pronunciation.py, which
also defines the zh and ja formats). This fills rows that are still empty, gloss
rows included. A word that helper cannot read (Latin letters in zh, DNA or SaaS
in ja) stays empty and is counted as unreadable.

Idempotent: skips senses whose pronunciation is already populated unless --force.
Failures are logged and counted; they never abort the run.

Usage:
    python scripts/backfill_pronunciations.py --language zh [--apply] [--limit N] [--force]
    python scripts/backfill_pronunciations.py --language ja [--apply] [--limit N] [--force]

Dry run unless --apply is given (--dry-run is accepted as an explicit alias).
"""

import logging

# Add parent directory to path for imports
try:
    from _common import admin_db, base_parser, bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap

bootstrap()

from services import language_registry  # noqa: E402
from services.pronunciation import is_copyable, pronunciation_for  # noqa: E402


logger = logging.getLogger(__name__)

# Quiet per-request HTTP / segmentation chatter (thousands of rows otherwise).
for _noisy in ('httpx', 'httpcore', 'hpack', 'jieba'):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

LANGUAGE_CODE_TO_ID = language_registry.code_to_id(legacy=True)

PAGE_SIZE = 1000
WRITE_CHUNK = 200

def fetch_senses(db, language_id: int, force: bool, limit: int) -> list[dict]:
    """The language's senses that need a value.

    A row whose sense already has a value on another of its rows (another
    level or definition language) carries it as ``copy_from``.
    """
    rows: list[dict] = []
    start = 0
    while True:
        q = (
            db.table('dim_word_senses')
            .select('id, vocab_id, sense_rank, pronunciation, '
                    'dim_vocabulary!inner(lemma, reading, language_id)')
            .eq('dim_vocabulary.language_id', language_id)
            .order('id')
            .range(start, start + PAGE_SIZE - 1)
        )
        resp = q.execute()
        batch = resp.data or []
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
        start += PAGE_SIZE

    if not force:
        known = {(r.get('vocab_id'), r.get('sense_rank')): r['pronunciation']
                 for r in rows if is_copyable(r.get('pronunciation'), language_id)}
        rows = [r for r in rows if not (r.get('pronunciation') or '').strip()]
        for r in rows:
            r['copy_from'] = known.get((r.get('vocab_id'), r.get('sense_rank')))
    if limit:
        rows = rows[:limit]
    return rows


def main():
    parser = base_parser(description='Backfill dim_word_senses.pronunciation (deterministic).')
    parser.add_argument('--language', required=True, choices=sorted(LANGUAGE_CODE_TO_ID))
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--force', action='store_true', help='Overwrite already-populated rows.')
    args = parser.parse_args()

    language_id = LANGUAGE_CODE_TO_ID[args.language]
    db = admin_db()
    if db is None:
        raise RuntimeError("Service role client unavailable (set SUPABASE_SERVICE_ROLE_KEY).")

    senses = fetch_senses(db, language_id, args.force, args.limit)
    logger.info("Fetched %d sense(s) to process (language_id=%d, force=%s)",
                len(senses), language_id, args.force)

    # A word's rows share one value, so write them together.
    by_value: dict[str, list[int]] = {}
    computed: dict[tuple, str | None] = {}
    stats = {'updated': 0, 'unreadable': 0, 'failed': 0}
    for row in senses:
        vocab = row.get('dim_vocabulary') or {}
        word = (vocab.get('lemma') or '', vocab.get('reading'))
        if word not in computed:
            computed[word] = pronunciation_for(word[0], language_id, word[1])
        value = row.get('copy_from') or computed[word]
        if value:
            by_value.setdefault(value, []).append(row['id'])
        else:
            stats['unreadable'] += 1

    for pron, ids in by_value.items():
        for start in range(0, len(ids), WRITE_CHUNK):
            chunk = ids[start:start + WRITE_CHUNK]
            if args.dry_run:
                logger.debug("[dry-run] %s -> %s", chunk, pron)
                stats['updated'] += len(chunk)
                continue
            try:
                db.table('dim_word_senses').update({'pronunciation': pron}, returning='minimal').in_('id', chunk).execute()
                stats['updated'] += len(chunk)
            except Exception as e:
                logger.warning("DB update failed for senses %s: %s", chunk, e)
                stats['failed'] += len(chunk)

    logger.info("Done. updated=%d unreadable=%d failed=%d",
                stats['updated'], stats['unreadable'], stats['failed'])


if __name__ == '__main__':
    main()
