#!/usr/bin/env python3
"""Give flashcards the recording their word already has.

A card takes the address of the word's recording when it is created
(services/vocabulary/word_audio.py). This fills ``user_flashcards.audio_url``
for cards made before that, or before scripts/backfill_exercise_audio.py
recorded the word. It records nothing itself. Only empty addresses are filled,
so it can run again at any time.

Usage:
    python scripts/fill_flashcard_audio.py            # dry run: counts
    python scripts/fill_flashcard_audio.py --apply
"""

import logging
import sys
from collections import defaultdict

try:
    from _common import admin_db, base_parser, bootstrap, paginate
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap, paginate

bootstrap()

from services.vocabulary import word_audio  # noqa: E402

logger = logging.getLogger('fill_flashcard_audio')

SENSES_PER_READ = 100
READ_DEADLINE_S = 300.0      # an offline run, not a request


def run(db, *, apply: bool) -> dict[int, tuple[int, int]]:
    """language id -> (cards without audio, cards whose word has a recording)."""
    cards = defaultdict(list)
    for row in paginate(lambda: db.table('user_flashcards').select('id, sense_id, language_id')
                        .is_('audio_url', 'null').order('id')):
        cards[row['language_id']].append(row)
    totals = {}
    for language_id, rows in sorted(cards.items()):
        senses = sorted({r['sense_id'] for r in rows})
        urls = {}
        for start in range(0, len(senses), SENSES_PER_READ):
            urls.update(word_audio.urls_for_senses(db, language_id, senses[start:start + SENSES_PER_READ],
                                                   deadline_s=READ_DEADLINE_S))
        totals[language_id] = len(rows), sum(r['sense_id'] in urls for r in rows)
        if apply:
            for sense_id, url in urls.items():
                db.table('user_flashcards').update({'audio_url': url}) \
                    .eq('sense_id', sense_id).eq('language_id', language_id) \
                    .is_('audio_url', 'null').execute()
    return totals


def main() -> int:
    args = base_parser(__doc__.splitlines()[0]).parse_args()
    for language_id, (empty, voiced) in run(admin_db(), apply=args.apply).items():
        logger.info('language %s: %d cards without audio, %d %s', language_id, empty, voiced,
                    'filled' if args.apply else 'would be filled')
    return 0


if __name__ == '__main__':
    sys.exit(main())
