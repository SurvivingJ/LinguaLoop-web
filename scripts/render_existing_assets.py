#!/usr/bin/env python
"""Render exercises for senses that already have valid word_assets.

Companion to upload_exercises.py --no-render: that script stores the
hand-authored assets fast (no judges). This script does the slow part
(LadderExerciseRenderer.render_all, which fires the L1/L3/L6/L7 judges)
as a separate, resumable pass so authoring isn't blocked on judge latency.
Senses that already have exercise rows are skipped, so it is safe to re-run.

Usage:
    python scripts/render_existing_assets.py --language ja --sense-ids 36089,35093,...          # dry run
    python scripts/render_existing_assets.py --language ja --sense-ids 36089,35093,... --apply

The dry run lists the senses it would render and calls no judge.
"""
import logging
import sys

try:
    from _common import admin_db, base_parser, bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap

bootstrap()


from services import language_registry  # noqa: E402

logger = logging.getLogger(__name__)

_LANG_ID = language_registry.code_to_id()


def main(argv=None) -> int:
    parser = base_parser(description='Render exercises for senses that already have valid word_assets.',
                         apply_help='render and insert the exercise rows (calls the judges)')
    parser.add_argument('--language', required=True, choices=language_registry.codes())
    parser.add_argument('--sense-ids', required=True, help='comma-separated sense ids')
    args = parser.parse_args(argv)

    db = admin_db()
    language_id = _LANG_ID[args.language]
    sense_ids = [int(s) for s in args.sense_ids.split(',') if s.strip()]

    todo = []
    for sid in sense_ids:
        existing = db.table('exercises').select('id').eq('word_sense_id', sid).limit(1).execute()
        if existing.data:
            logger.info("sense %s already has exercises: skipping", sid)
        else:
            todo.append(sid)
    if args.dry_run:
        logger.info("Dry run: would render %d of %d sense(s): %s", len(todo), len(sense_ids), todo)
        return 0

    from services.vocabulary_ladder.exercise_renderer import LadderExerciseRenderer
    renderer = LadderExerciseRenderer(db)
    total = 0
    for i, sid in enumerate(todo, 1):
        logger.info("[%d/%d] rendering sense %s", i, len(todo), sid)
        ids = renderer.render_all(sid, language_id)
        total += len(ids)
        if not ids:
            logger.warning("    rendered 0 exercises for sense %s: check the core asset", sid)
        else:
            logger.info("    rendered %d exercises", len(ids))

    logger.info("Done. Rendered %d exercises total.", total)
    return 0


if __name__ == '__main__':
    sys.exit(main())
