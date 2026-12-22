#!/usr/bin/env python3
"""Write the definition gloss pools to data/lexicon/gloss_pool_<study>_<gloss>.json.gz.

Read-only on the database. With a file present, the web server's first load of
that pool after a restart reads the file instead of paging dim_word_senses and
dim_vocabulary (``services/vocabulary_ladder/definition_serving._load_pool``);
the loader adds the glosses written since the file was built, and the pool then
refreshes from the database every POOL_TTL_S as before. Rebuild and commit the
files after editing or deleting glosses in bulk (until then a restart shows the
old text for up to POOL_TTL_S), or when many have been added.

    PYTHONPATH=. python scripts/build_gloss_pool_files.py              # the PRELOAD_GLOSS_POOLS pairs
    PYTHONPATH=. python scripts/build_gloss_pool_files.py --pairs 1:2,3:2
    PYTHONPATH=. python scripts/build_gloss_pool_files.py --check      # count only, write nothing

Exits 0 even when the database is unreachable (``--strict`` makes that 1).
"""

import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.vocabulary_ladder import definition_serving as ds  # noqa: E402
from web.preload import DEFAULT_GLOSS_POOLS, parse_gloss_pairs  # noqa: E402

logger = logging.getLogger('build_gloss_pool_files')


def main(argv=None, db=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--pairs', default=os.environ.get('PRELOAD_GLOSS_POOLS', DEFAULT_GLOSS_POOLS))
    ap.add_argument('--check', action='store_true', help='read and count; write nothing')
    ap.add_argument('--strict', action='store_true', help='exit 1 when a pool cannot be read')
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')

    if db is None:
        try:
            from dotenv import load_dotenv
            load_dotenv()
            from supabase import create_client
            db = create_client(os.environ['SUPABASE_URL'], os.environ['SUPABASE_SERVICE_ROLE_KEY'])
        except Exception as exc:
            logger.warning('no database client: %s', exc)
            return 1 if args.strict else 0

    failed = False
    for study, gloss in parse_gloss_pairs(args.pairs):
        try:
            through_id = ds.newest_sense_id(db)
            rows = ds._fetch_rows(db, study, gloss)
        except Exception as exc:
            logger.warning('pool %s:%s unreadable: %s', study, gloss, exc)
            failed = True
            continue
        if not rows:
            logger.warning('pool %s:%s is empty; no file written', study, gloss)
            continue
        if args.check:
            logger.info('pool %s:%s: %d rows (check only)', study, gloss, len(rows))
            continue
        path = ds.pool_file_path(study, gloss)
        n = ds.write_pool_file(path, study, gloss, rows, through_id)
        logger.info('pool %s:%s: %d rows -> %s (%d KB)', study, gloss, n, path, os.path.getsize(path) // 1024)
    return 1 if (failed and args.strict) else 0


if __name__ == '__main__':
    sys.exit(main())
