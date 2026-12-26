#!/usr/bin/env python3
"""Find live exercises that their own text shows to be faulty.

* pick-the-sentence items (``semantic_discrimination``) where the note on a "wrong"
  sentence says that the sentence is fine, so a right answer is marked wrong;
* Japanese word-form items (``morphology_slot``) whose options are forms of other words.

The rules are ``services/vocabulary_ladder/item_faults.py``, which also stop new ones
at rendering. Prints what it finds; ``--apply`` switches those rows off
(``exercises.is_active = false``), nothing is deleted. The notes are matched by
wording, so read the list first and leave ids out with ``--keep``.

Usage:
    python scripts/find_faulty_exercises.py --language ja
    python scripts/find_faulty_exercises.py --language zh --out /tmp/zh.json
"""

import json
import logging
from concurrent.futures import ThreadPoolExecutor

try:
    from _common import admin_db, base_parser, bootstrap, paginate
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap, paginate

bootstrap(log_level=logging.ERROR)

from services import language_registry
from services.exercise_content import store
from services.vocabulary_ladder import item_faults

TYPES = ('semantic_discrimination', 'morphology_slot')


def fault_of(exercise_type: str, content: dict, language_code: str) -> str | None:
    """Why the item is faulty, or None."""
    if exercise_type == 'semantic_discrimination':
        sentence = item_faults.self_contradicting(content)
        if sentence is None:
            return None
        note = next(s.get('explanation') for s in content['sentences'] if s.get('text') == sentence)
        return f'note calls the "wrong" sentence right: {sentence} | {note}'
    if exercise_type == 'morphology_slot' and language_code == 'ja':
        other = item_faults.other_word_options(
            content.get('base_form'), content.get('correct_answer'), content.get('options'))
        if other:
            return f"options are other words than {content.get('base_form')}: {', '.join(other)}"
    return None


def find(db, language_id: int, workers: int = 16) -> list[dict]:
    rows = [r for t in TYPES for r in paginate(
        lambda t=t: db.table('exercises').select('id, word_sense_id, exercise_type, content_version')
        .eq('language_id', language_id).eq('is_active', True).eq('exercise_type', t).order('id'))]
    files: dict[tuple, list] = {}
    for r in rows:
        files.setdefault((r['word_sense_id'], r['content_version']), []).append(r)
    code = language_registry.code_of(language_id)
    def check(key):
        contents = store.fetch_sense(language_id, *key)
        if contents is None:
            return key, None
        found = [(r, fault_of(r['exercise_type'], contents.get(r['id']) or {}, code)) for r in files[key]]
        return key, [{'id': r['id'], 'sense_id': r['word_sense_id'], 'exercise_type': r['exercise_type'],
                      'fault': fault} for r, fault in found if fault]

    faults, unread = [], list(files)
    # Storage times out under load: what one pass misses, a gentler one reads.
    for n in (workers, 6, 3):
        with ThreadPoolExecutor(n) as pool:
            results = list(pool.map(check, unread))
        faults += [f for _, group in results for f in group or []]
        unread = [key for key, group in results if group is None]
        if not unread:
            break
    print(f'{code}: {len(rows)} items of {len(files)} words checked, {len(faults)} faulty'
          + (f'; {len(unread)} content files could not be read' if unread else ''))
    return faults


def main() -> None:
    parser = base_parser(__doc__.splitlines()[0], apply_help='switch the faulty exercises off')
    parser.add_argument('--language', required=True, choices=language_registry.codes())
    parser.add_argument('--keep', nargs='*', default=[], help='exercise ids to leave as they are')
    parser.add_argument('--out', help='also write the list to this JSON file')
    args = parser.parse_args()
    db = admin_db()
    faults = [f for f in find(db, language_registry.id_of(args.language)) if f['id'] not in args.keep]
    for f in faults:
        print(f"{f['id']}  sense {f['sense_id']}  {f['fault']}")
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump(faults, fh, ensure_ascii=False, indent=1)
    if not args.apply:
        print('Dry run: nothing changed.')
        return
    ids = [f['id'] for f in faults]
    for i in range(0, len(ids), 100):
        db.table('exercises').update({'is_active': False}).in_('id', ids[i:i + 100]).execute()
    print(f'{len(ids)} exercises switched off.')


if __name__ == '__main__':
    main()
