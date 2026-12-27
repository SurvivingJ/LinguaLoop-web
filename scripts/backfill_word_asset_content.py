#!/usr/bin/env python3
"""Move word_assets.content to Storage, one file per sense (ADR-083, TASK-1217).

Needs migrations/word_assets_content_storage.sql applied (2026-12-13), and the app deployed
with the Storage readers (every reader hydrates a row whose content is NULL) before --apply
is run.

    PYTHONPATH=. python scripts/backfill_word_asset_content.py                    # dry run (default)
    PYTHONPATH=. python scripts/backfill_word_asset_content.py --apply --max-senses 2000
    PYTHONPATH=. python scripts/backfill_word_asset_content.py --apply --max-senses 2000 --after-sense 39648
    PYTHONPATH=. python scripts/backfill_word_asset_content.py --verify           # read-only check
    PYTHONPATH=. python scripts/backfill_word_asset_content.py --restore [--apply]   # undo
    PYTHONPATH=. python scripts/backfill_word_asset_content.py --orphans [--apply]   # unreferenced files

--orphans leaves files younger than an hour: one written while the rows are being read looks
unreferenced, and so does one uploaded ahead of its SQL (scratch_offline/upload_asset_files.py).
Run it when no upload is under way or waiting for its SQL.

Per sense (--apply): read the inline rows, write {asset_type: content} to
{lang}/{sense_id}.{sha256[:16]}.json, read the file back and compare, then call
word_assets_move_content, which sets content_path and clears content in ONE update per
row and skips any row whose content changed since it was read.

Late chunks: listing the next inline rows walks past every row already moved, which once
ran into the 8 s statement timeout (2026-12-22, nothing moved). --after-sense N starts
the listing after sense N; use one less than the lowest sense that still has inline rows:
`SELECT min(sense_id) - 1 FROM word_assets WHERE content IS NOT NULL;`. A sense at or
below N is not looked at, so a number that is too high leaves rows inline.

Database space: every moved row leaves a dead row version until VACUUM. Run in chunks
(--max-senses 2000 is ~14k rows) and run `VACUUM public.word_assets;` in the SQL editor
between chunks so the space is reused; after the last chunk and a clean --verify,
`VACUUM FULL public.word_assets;` returns the space to the 500 MB cap (brief exclusive lock).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import language_registry  # noqa: E402
from services import word_asset_content as wac  # noqa: E402

logger = logging.getLogger('backfill_word_asset_content')

PAGE = 1000
COLUMNS = 'id, sense_id, language_id, asset_type, content, content_path'
ORPHAN_MIN_AGE = timedelta(hours=1)


_has_path_column: bool | None = None


def _columns(db) -> str:
    """COLUMNS, without content_path before the migration (a dry run still works)."""
    global _has_path_column
    if _has_path_column is None:
        try:
            db.table(wac.TABLE).select('content_path').limit(1).execute()
            _has_path_column = True
        except Exception:
            _has_path_column = False
            logger.warning('content_path column absent: migration not applied (dry run only)')
    return COLUMNS if _has_path_column else COLUMNS.replace(', content_path', '')


def iter_senses(db, *, inline: bool | None = None, max_senses: int | None = None,
                after_sense: int | None = None):
    """Yield ``(sense_id, rows)`` in sense order. ``inline`` True: only rows with content;
    False: only rows with content NULL; None: every row. ``after_sense``: only senses
    above this id."""
    last = after_sense
    done = 0
    while True:
        q = db.table(wac.TABLE).select(_columns(db))
        if inline is True:
            q = q.not_.is_('content', 'null')
        elif inline is False:
            q = q.is_('content', 'null')
        if last is not None:
            q = q.gt('sense_id', last)
        rows = q.order('sense_id').order('id').limit(PAGE).execute().data or []
        if not rows:
            return
        full = len(rows) == PAGE
        groups: dict[int, list] = {}
        for r in rows:
            groups.setdefault(int(r['sense_id']), []).append(r)
        senses = sorted(groups)
        if full and len(senses) > 1:
            senses = senses[:-1]  # the last sense may continue on the next page
        elif full:
            raise RuntimeError(f'sense {senses[0]} has {PAGE}+ rows')
        for sid in senses:
            yield sid, groups[sid]
            done += 1
            if max_senses and done >= max_senses:
                return
        last = senses[-1]


def bundle_of(rows) -> dict:
    return {r['asset_type']: r['content'] for r in rows if r.get('content') is not None}


def move_sense(db, sense_id: int, rows: list, apply: bool) -> tuple[str, int, int]:
    """(path, bytes, rows moved). Dry run: path and size only."""
    bundle = bundle_of(rows)
    language_id = int(rows[0]['language_id'])
    data = wac.encode(bundle)
    path = wac.path_for(language_id, sense_id, data)
    if not apply:
        return path, len(data), 0
    wac.put_bundle(language_id, sense_id, bundle)
    # Read back before anything is cleared: the file must hold exactly what was read.
    stored = wac.backend().get(path)
    if stored is None or json.loads(stored) != json.loads(data):
        raise wac.WordAssetContentError(f'read-back mismatch for {path}')
    moved = db.rpc('word_assets_move_content', {
        'p_sense_id': sense_id, 'p_path': path, 'p_expected': bundle,
    }).execute().data
    return path, len(data), int(moved or 0)


def run_move(db, args) -> int:
    totals = Counter()
    samples = []
    for sid, rows in iter_senses(db, inline=True, max_senses=args.max_senses,
                                 after_sense=args.after_sense):
        try:
            path, size, moved = move_sense(db, sid, rows, args.apply)
        except Exception as exc:
            totals['failed_senses'] += 1
            logger.error('sense %s: %s', sid, exc)
            continue
        totals['senses'] += 1
        totals['rows'] += len(rows)
        totals['bytes'] += size
        totals['moved_rows'] += moved
        totals['skipped_rows'] += (len(rows) - moved) if args.apply else 0
        if len(samples) < 5:
            samples.append((sid, len(rows), path, size))
    verb = 'moved' if args.apply else 'would move'
    print(f"{verb}: {totals['senses']} senses, {totals['rows']} rows, "
          f"{totals['bytes'] / 1e6:.1f} MB of JSON in {totals['senses']} files")
    if args.apply:
        print(f"rows moved {totals['moved_rows']}, left inline (changed since read) "
              f"{totals['skipped_rows']}, failed senses {totals['failed_senses']}")
    else:
        print(f"storage.objects rows added: {totals['senses']} (~{totals['senses'] * 600 / 1e6:.1f} MB)")
    for sid, n, path, size in samples:
        print(f'  sense {sid}: {n} rows -> {path} ({size} B)')
    if args.apply:
        print('Next: VACUUM public.word_assets; then --verify.')
    return 1 if totals['failed_senses'] else 0


def run_verify(db, args) -> int:
    """Every row with content_path: its file exists, matches its hash, and holds the row's
    asset type (equal to the inline copy where one is still present)."""
    problems = Counter()
    checked = 0
    for sid, rows in iter_senses(db, max_senses=args.max_senses):
        for r in rows:
            if not r.get('content_path'):
                if r.get('content') is None:
                    problems['no content and no path'] += 1
                continue
            checked += 1
            try:
                bundle = wac.read_bundle(r['content_path'])
            except Exception as exc:
                problems['unreadable file'] += 1
                logger.error('sense %s %s: %s', sid, r['asset_type'], exc)
                continue
            if r['asset_type'] not in bundle:
                problems['type missing from file'] += 1
            elif r.get('content') is not None and r['content'] != bundle[r['asset_type']]:
                problems['inline differs from file'] += 1
    print(f'checked {checked} rows with a file')
    for k, v in problems.items():
        print(f'  PROBLEM {k}: {v}')
    print('OK' if not problems else 'FAILED')
    return 1 if problems else 0


def run_restore(db, args) -> int:
    n_rows = n_senses = 0
    for sid, rows in iter_senses(db, inline=False, max_senses=args.max_senses):
        paths = {r['content_path'] for r in rows if r.get('content_path')}
        bundle: dict = {}
        for p in sorted(paths):
            for k, v in wac.read_bundle(p).items():
                bundle.setdefault(k, v)
        n_senses += 1
        if args.apply:
            n_rows += int(db.rpc('word_assets_restore_content',
                                 {'p_sense_id': sid, 'p_bundle': bundle}).execute().data or 0)
        else:
            n_rows += len(rows)
    print(f"{'restored' if args.apply else 'would restore'}: {n_rows} rows over {n_senses} senses")
    return 0


def run_orphans(db, args) -> int:
    cutoff = datetime.now(timezone.utc) - ORPHAN_MIN_AGE  # fixed before the rows are read
    referenced = set()
    for _, rows in iter_senses(db):
        referenced |= {r['content_path'] for r in rows if r.get('content_path')}
    orphans, recent = [], 0
    for lang in sorted(language_registry.codes(include_planned=True)):
        for o in wac.backend().list(f'{lang}/'):
            if o.path in referenced:
                continue
            if o.created_at is None or o.created_at >= cutoff:
                recent += 1
            else:
                orphans.append(o.path)
    print(f'{len(referenced)} referenced files; {len(orphans)} unreferenced; '
          f'{recent} more left because they are new')
    for p in orphans[:10]:
        print('  ', p)
    if args.apply and orphans:
        wac.backend().delete(orphans)
        print(f'deleted {len(orphans)}')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--apply', action='store_true', help='write (default: dry run)')
    ap.add_argument('--verify', action='store_true', help='read-only consistency check')
    ap.add_argument('--restore', action='store_true', help='put content back inline')
    ap.add_argument('--orphans', action='store_true', help='files no row points at')
    ap.add_argument('--max-senses', type=int, default=None)
    ap.add_argument('--after-sense', type=int, default=None,
                    help='move / dry run only: start after this sense_id')
    args = ap.parse_args(argv)
    if args.after_sense is not None and (args.verify or args.restore or args.orphans):
        ap.error('--after-sense applies to the move and its dry run only')
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')

    from dotenv import load_dotenv
    load_dotenv()
    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    SupabaseFactory.initialize(require_service_role=True)
    db = get_supabase_admin()

    if args.verify:
        return run_verify(db, args)
    if args.restore:
        return run_restore(db, args)
    if args.orphans:
        return run_orphans(db, args)
    return run_move(db, args)


if __name__ == '__main__':
    sys.exit(main())
