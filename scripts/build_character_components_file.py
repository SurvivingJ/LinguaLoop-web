#!/usr/bin/env python3
"""Write dim_character_components to data/lexicon/character_components.json.gz.

Read-only on the database. Run it in the deploy build (or by hand after
``import_character_components.py --apply``); the app then loads the 27k-row
character→components map from the file instead of paging the table
(``services/vocabulary_ladder/deterministic/lexicon._load_components``). With
no file the app reads the table itself, so a failed build step only costs that.

    PYTHONPATH=. python scripts/build_character_components_file.py             # write the file
    PYTHONPATH=. python scripts/build_character_components_file.py --out PATH
    PYTHONPATH=. python scripts/build_character_components_file.py --check     # count only, write nothing

Exits 0 even when the database is unreachable (``--strict`` makes that 1), so a
build never fails over an optional cache file.
"""

import argparse
import gzip
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.vocabulary_ladder.deterministic.lexicon import COMPONENTS_FILE, iter_component_rows  # noqa: E402

logger = logging.getLogger('build_character_components_file')


def build(db) -> dict[str, list[str]]:
    return {r['character']: sorted(r.get('components') or ())
            for r in iter_component_rows(db) if r.get('character')}


def write(mapping: dict, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with gzip.open(tmp, 'wt', encoding='utf-8') as f:
        json.dump(mapping, f, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=COMPONENTS_FILE)
    ap.add_argument('--check', action='store_true', help='read and count; write nothing')
    ap.add_argument('--strict', action='store_true', help='exit 1 when the table cannot be read')
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')

    try:
        from dotenv import load_dotenv
        load_dotenv()
        from supabase import create_client
        db = create_client(os.environ['SUPABASE_URL'], os.environ['SUPABASE_SERVICE_ROLE_KEY'])
        mapping = build(db)
    except Exception as exc:
        logger.warning('could not read dim_character_components: %s', exc)
        return 1 if args.strict else 0

    if not mapping:
        logger.warning('dim_character_components is empty; no file written')
        return 1 if args.strict else 0
    if args.check:
        logger.info('%d characters (check only, nothing written)', len(mapping))
        return 0
    write(mapping, args.out)
    logger.info('%d characters → %s (%d KB)', len(mapping), args.out, os.path.getsize(args.out) // 1024)
    return 0


if __name__ == '__main__':
    sys.exit(main())
