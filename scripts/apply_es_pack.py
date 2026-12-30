#!/usr/bin/env python3
"""Load the Spanish A1 and A2 words: data/language_packs/es/senses/a1_a2.json and exercises/sets.jsonl.xz.

The pack was written before Spanish had a row in ``dim_languages``, so it names words, not ids.
This script finds or creates the live ids. It adds only: it never changes or deletes a meaning or
an exercise. Nothing here calls a model, and nothing is shown to learners.

    check                  run the app's own checks on every set (no database, no keys)
    status                 what is live and what is still to do (reads only)
    meanings   [--apply]   create missing dim_vocabulary rows and the four definition rows of each
                           missing meaning (Spanish and English; simple and standard)
    exercises  [--apply]   store the exercise content of each live meaning that has none yet
    judging --out DIR      list the stored sets that have no questions yet as run folders for
                           scripts/exercise_stage_runner.py (local files; the database is only read)

``dim_languages`` needs its Spanish row first (data/language_packs/es/wiring/). Run ``meanings``
before ``exercises``. All steps can be run again after a stop; what is already there is skipped.
"""
from __future__ import annotations

import json
import logging
import lzma
import os
import uuid
from collections import Counter

try:
    from _common import ROOT, admin_db, base_parser, bootstrap
    from apply_zh_hsk_exercises import ASSET_TYPES, chunks, fill_metadata, taken
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import ROOT, admin_db, base_parser, bootstrap
    from scripts.apply_zh_hsk_exercises import ASSET_TYPES, chunks, fill_metadata, taken

bootstrap()

logger = logging.getLogger(__name__)

PACK = os.path.join(ROOT, 'data/language_packs/es')
SENSE_REF = 'claude-code:es-pack v1'
MODEL = 'claude-code:es-exercise-pack v1'
PLANNED_ID = 5  # services/language_registry.py; `check` runs before the row is live


def read_meanings() -> list[dict]:
    with open(os.path.join(PACK, 'senses/a1_a2.json'), encoding='utf-8') as fh:
        return json.load(fh)


def read_sets() -> list[dict]:
    with lzma.open(os.path.join(PACK, 'exercises/sets.jsonl.xz'), 'rt', encoding='utf-8') as fh:
        return [json.loads(line) for line in fh]


def language_ids(db) -> tuple[int, int]:
    rows = (db.table('dim_languages').select('id,language_code')
            .in_('language_code', ['es', 'en']).execute().data or [])
    ids = {r['language_code']: r['id'] for r in rows}
    if 'es' not in ids:
        raise SystemExit('dim_languages has no Spanish row yet: see data/language_packs/es/wiring/')
    return ids['es'], ids['en']


class Live:
    """The live Spanish vocabulary and standard definitions of the pack's words."""

    def __init__(self, db, lemmas, es: int):
        self.vocab: dict[str, int] = {}
        self.senses: dict[int, list[dict]] = {}
        for part in chunks(sorted(set(lemmas))):
            for r in (db.table('dim_vocabulary').select('id,lemma').eq('language_id', es)
                      .in_('lemma', part).execute().data or []):
                self.vocab[r['lemma']] = r['id']
        for part in chunks(sorted(self.vocab.values())):
            for r in (db.table('dim_word_senses').select('id,vocab_id,sense_rank,definition,source_ref')
                      .in_('vocab_id', part).eq('definition_language_id', es)
                      .eq('definition_level', 'standard').execute().data or []):
                self.senses.setdefault(r['vocab_id'], []).append(r)

    def of(self, lemma: str) -> list[dict]:
        return self.senses.get(self.vocab.get(lemma), [])

    def matching(self, lemma: str, definition: str) -> dict | None:
        return next((s for s in self.of(lemma) if s['definition'] == definition), None)


def plan_meanings(live: Live, pack: list[dict]):
    """(row, 'live' | 'new' | 'left alone', sense_rank). A word that got a meaning from somewhere
    else since is left alone; the second part of speech of a word gets the next rank."""
    last: dict[str, int] = {}
    for m in pack:
        senses = live.of(m['lemma'])
        if live.matching(m['lemma'], m['tl_standard']):
            yield m, 'live', 0
        elif any(s.get('source_ref') != SENSE_REF for s in senses):
            yield m, 'left alone', 0
        else:
            rank = last[m['lemma']] = max([last.get(m['lemma'], 0)] + [s['sense_rank'] for s in senses]) + 1
            yield m, 'new', rank


def phrase_type(m: dict) -> str:
    if ' ' not in m['lemma']:
        return 'single_word'
    return 'compound' if m['pos'] == 'noun' else 'idiom'


def vocab_row(m: dict, es: int) -> dict:
    return {'lemma': m['lemma'], 'language_id': es, 'part_of_speech': m['pos'],
            'phrase_type': phrase_type(m), 'frequency_rank': m['zipf']}


def sense_rows(m: dict, vocab_id: int, rank: int, es: int, en: int) -> list[dict]:
    texts = ((es, m['tl_simple'], m['tl_standard']),
             (en, m['glosses']['en']['simple'], m['glosses']['en']['standard']))
    return [{'vocab_id': vocab_id, 'definition_language_id': lang, 'definition_level': level,
             'definition': text, 'sense_rank': rank, 'pronunciation': m['pronunciation'],
             'example_sentence': m['example'] if lang == es else None,
             'source': 'llm' if lang == es else 'llm_gloss', 'source_ref': SENSE_REF,
             'gen_confidence': m['confidence'] if lang == es else None, 'is_validated': True}
            for lang, simple, standard in texts
            for level, text in (('simple', simple), ('standard', standard))]


def wanted(rows: list[dict], args) -> list[dict]:
    return [r for r in rows if not args.level or r['level'] in args.level]


def cmd_meanings(db, args) -> int:
    es, en = language_ids(db)
    pack = wanted(read_meanings(), args)
    live = Live(db, [m['lemma'] for m in pack], es)
    count, todo = Counter(), []
    for m, what, rank in plan_meanings(live, pack):
        count[what] += 1
        if what == 'new':
            todo.append((m, rank))
        elif what == 'left alone':
            logger.warning('%s already has another meaning, left alone', m['lemma'])
    logger.info('%d meanings in the pack: %s', len(pack), dict(count))
    todo = todo[:args.limit]
    if not args.apply:
        logger.info('DRY RUN: %d meanings would be written (%d rows). Nothing changed.', len(todo), 4 * len(todo))
        return 0
    new = {m['lemma']: vocab_row(m, es) for m, rank in reversed(todo) if m['lemma'] not in live.vocab}
    for part in chunks(list(new.values())):
        for r in db.table('dim_vocabulary').insert(part).execute().data:
            live.vocab[r['lemma']] = r['id']
    for n, part in enumerate(chunks(todo), 1):
        db.table('dim_word_senses').insert(
            [row for m, rank in part for row in sense_rows(m, live.vocab[m['lemma']], rank, es, en)]).execute()
        logger.info('  %d / %d written', min(n * 100, len(todo)), len(todo))
    logger.info('Wrote %d words and %d meanings.', len(new), len(todo))
    return 0


def problems(assets: dict) -> list[str]:
    """The app's own checks on a whole set."""
    from services.vocabulary_ladder.validators import VocabAssetValidator
    if set(assets) != set(ASSET_TYPES):
        return [f'asset types: {sorted(assets)}']
    check = VocabAssetValidator()
    errors = list(check.validate_prompt1(assets['prompt1_core'], PLANNED_ID)[1])
    for v in 'AB':
        p2, p3 = assets[f'prompt2_exercises_{v}'], assets[f'prompt3_transforms_{v}']
        # level_1 and level_4 may be left out: no word that sounds close, no other form
        errors += check.validate_prompt2(p2, [n for n in (1, 3, 6) if n != 1 or 'level_1' in p2])[1]
        errors += check.validate_prompt3(p3, [n for n in (4, 7) if n != 4 or 'level_4' in p3])[1]
    return errors


def bad_sets(sets: list[dict]) -> int:
    bad = 0
    for e in sets:
        errors = problems(e['assets'])
        if errors:
            bad += 1
            logger.error('%s (%s): %s', e['word'], e['pos'], '; '.join(errors[:3]))
    return bad


def cmd_check(args) -> int:
    sets = wanted(read_sets(), args)
    known = {(m['lemma'], m['tl_standard']) for m in read_meanings()}
    lost = [e['word'] for e in sets if (e['word'], e['definition']) not in known]
    bad = bad_sets(sets)
    logger.info('%d sets checked, %d with errors, %d without a meaning in the pack. No database used.',
                len(sets), bad, len(lost))
    return 1 if bad or lost else 0


def plan_exercises(db, args) -> tuple[int, list[tuple[dict, dict]]]:
    es, _ = language_ids(db)
    sets = wanted(read_sets(), args)
    live = Live(db, [e['word'] for e in sets], es)
    found = [(e, s) for e in sets if (s := live.matching(e['word'], e['definition']))]
    done = taken(db, [s['id'] for _, s in found])
    todo = [(e, s) for e, s in found if s['id'] not in done]
    logger.info('exercise sets: %d in the pack, %d meanings live, %d stored already, %d to write',
                len(sets), len(found), len(found) - len(todo), len(todo))
    return es, todo


def cmd_exercises(db, args) -> int:
    es, todo = plan_exercises(db, args)
    todo = todo[:args.limit]
    if bad := bad_sets([e for e, _ in todo]):
        logger.error('%d set(s) failed the checks. Nothing written.', bad)
        return 1
    if not args.apply:
        logger.info('DRY RUN: %d sets would be written (%d word_assets rows). Nothing changed.',
                    len(todo), len(todo) * len(ASSET_TYPES))
        return 0

    from services.vocabulary_ladder.asset_pipeline import VocabAssetPipeline
    pipeline, batch_id = VocabAssetPipeline(db), str(uuid.uuid4())
    written = 0
    for part in chunks(todo):
        for e, s in part:
            pipeline._store_assets(s['id'], es, batch_id, [  # the core last: it marks the set as whole
                {'asset_type': kind, 'content': e['assets'][kind], 'model_used': MODEL}
                for kind in reversed(ASSET_TYPES)])
            fill_metadata(db, s, e['assets']['prompt1_core'])
        ids = [s['id'] for _, s in part]
        rows = (db.table('word_assets').select('sense_id').eq('model_used', MODEL)
                .in_('sense_id', ids).execute().data or [])
        if len(rows) != len(ids) * len(ASSET_TYPES):
            logger.error('Expected %d rows for this part, found %d. Stopped; see the errors above.',
                         len(ids) * len(ASSET_TYPES), len(rows))
            return 1
        written += len(ids)
        logger.info('  %d / %d sets written and read back', written, len(todo))
    return 0


def cmd_judging(db, args) -> int:
    es, _ = language_ids(db)
    sets = wanted(read_sets(), args)
    live = Live(db, [e['word'] for e in sets], es)
    ids = [s['id'] for e in sets if (s := live.matching(e['word'], e['definition']))]
    todo = []
    for part in chunks(ids):
        stored = {r['sense_id'] for r in (db.table('word_assets').select('sense_id')
                  .eq('asset_type', 'prompt1_core').eq('model_used', MODEL)
                  .in_('sense_id', part).execute().data or [])}
        todo += [i for i in part if i in stored
                 and not db.table('exercises').select('id').eq('word_sense_id', i).limit(1).execute().data]
    for n, part in enumerate(chunks(todo[:args.limit], args.batch_size), 1):
        run = os.path.join(args.out, f'run_{n:03d}')
        os.makedirs(os.path.join(run, '07_upload'), exist_ok=True)
        with open(os.path.join(run, 'prompts.json'), 'w', encoding='utf-8') as fh:
            json.dump({'language': 'es', 'language_id': es}, fh)
        with open(os.path.join(run, '07_upload', 'batch_001.exercises.json'), 'w', encoding='utf-8') as fh:
            json.dump([{'sense_id': i} for i in part], fh)
        logger.info('  %s: %d senses', run, len(part))
    logger.info('%d stored sets have no questions yet. Nothing changed in the database.', len(todo))
    return 0


def cmd_status(db, args) -> int:
    es, _ = language_ids(db)
    pack = wanted(read_meanings(), args)
    live = Live(db, [m['lemma'] for m in pack], es)
    logger.info('meanings: %s', dict(Counter(what for _, what, _ in plan_meanings(live, pack))))
    plan_exercises(db, args)
    return 0


def main() -> int:
    parser = base_parser(description=__doc__)
    parser.add_argument('step', choices=['check', 'status', 'meanings', 'exercises', 'judging'])
    parser.add_argument('--level', action='append', choices=['A1', 'A2'],
                        help='only this level (can be given more than once)')
    parser.add_argument('--limit', type=int, default=None, help='at most this many meanings or sets')
    parser.add_argument('--out', default='/tmp/es_judging', help='judging: folder for the run folders')
    parser.add_argument('--batch-size', type=int, default=100, help='judging: senses per run folder')
    args = parser.parse_args()
    if args.step == 'check':
        return cmd_check(args)
    return {'status': cmd_status, 'meanings': cmd_meanings, 'exercises': cmd_exercises,
            'judging': cmd_judging}[args.step](admin_db(), args)


if __name__ == '__main__':
    raise SystemExit(main())
