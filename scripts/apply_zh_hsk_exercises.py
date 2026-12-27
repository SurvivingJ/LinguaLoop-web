#!/usr/bin/env python3
"""Apply the Chinese HSK exercise pack (data/exercise_seeding/zh/hsk_exercises_2026-12-23/).

Each set is the exercise content of one meaning: ten sentences and two versions of the questions,
in the seven ``word_assets`` shapes the ladder renderer reads. Nothing here calls a model, and
nothing is shown to learners: judging, render and audio come later (see the pack's README).

    status             what is live and what is still to do (reads only)
    write  [--apply]   store the sets whose meaning is live and has no exercise content yet
    judging --out DIR  list the stored sets (and those of already_loaded.csv) that have no questions yet as run folders for
                       scripts/exercise_stage_runner.py (local files; the database is only read)

All steps can be run again after a stop. A meaning that already has exercise content or rendered
exercises is skipped, so nothing is ever overwritten.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import tarfile
import uuid
from collections import Counter

try:
    from _common import ROOT, admin_db, base_parser, bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import ROOT, admin_db, base_parser, bootstrap

bootstrap()

logger = logging.getLogger(__name__)

ZH = 1
PACKS = {  # --pack: (folder, label stored with every row, the pack's levels)
    'hsk': ('hsk_exercises_2026-12-23', 'claude-code:hsk-exercise-pack v1', ('1', '2', '3', '4', '5', '6', '7-9')),
    'work': ('work_words_2026-12-25', 'claude-code:work-exercise-pack v1', ('data', 'economics', 'finance')),
    'news': ('news_words_2026-12-25', 'claude-code:news-exercise-pack v1', ('economics', 'finance', 'data')),
}
ARCHIVES = ('payload_all', 'payload_restored')  # the second replaces parts of the first
ASSET_TYPES = ('prompt1_core',) + tuple(
    f'{kind}_{v}' for v in 'AB' for kind in ('prompt2_exercises', 'prompt3_transforms', 'llm_types'))
CHUNK = 100


def use_pack(name: str) -> None:
    """Point the script at one of PACKS."""
    global PACK, MODEL
    folder, MODEL, _ = PACKS[name]
    PACK = os.path.join(ROOT, 'data/exercise_seeding/zh', folder)


use_pack('hsk')


def chunks(items: list, size: int = CHUNK):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def read_csv(name: str) -> list[dict]:
    path = os.path.join(PACK, name)
    if not os.path.exists(path):  # only the hsk pack has csv files
        return []
    with open(path, encoding='utf-8', newline='') as fh:
        return list(csv.DictReader(fh))


def read_index() -> list[dict]:
    """Every set of the pack, most basic level first: word, level, sense_id or definition."""
    rows = [{**r, 'sense_id': int(r['sense_id']), 'stored': True} for r in read_csv('stored_sets.csv')]
    rows += [{**{k: v for k, v in r.items() if k != 'assets'}, 'stored': False} for r in read_new()]
    return sorted(rows, key=lambda r: r['level'])


def read_jsonl(name: str):
    path = os.path.join(PACK, name)
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)


def read_new():
    return read_jsonl('new_sets.jsonl')


def load_stored(wanted: set[int]) -> dict[int, dict]:
    """The reviewed November 2026 sets out of the archives, with this pack's corrections on top."""
    sets: dict[int, dict] = {}
    if not wanted:
        return sets
    for name in ARCHIVES:
        path = os.path.join(ROOT, 'data/exercise_seeding/zh/archive', f'{name}_writes.tar.gz')
        with tarfile.open(path) as tar:
            for line in tar.extractfile(f'{name}/writes.jsonl'):
                if b'"word_assets"' not in line:
                    continue
                payload = json.loads(line)['payload']
                for row in payload if isinstance(payload, list) else [payload]:
                    if row['sense_id'] in wanted:
                        sets.setdefault(row['sense_id'], {})[row['asset_type']] = row['content']
    for fix in read_jsonl('corrections.jsonl'):
        if fix['sense_id'] in wanted:
            sets[fix['sense_id']][fix['asset_type']] = fix['content']
    return sets


def resolve(db, index: list[dict]) -> tuple[list[tuple[dict, dict]], list[dict]]:
    """([(set, live sense row)], [sets whose meaning is not live])."""
    vocab: dict[str, int] = {}
    for part in chunks(sorted({e['word'] for e in index})):
        for r in (db.table('dim_vocabulary').select('id,lemma').eq('language_id', ZH)
                  .in_('lemma', part).execute().data or []):
            vocab[r['lemma']] = r['id']
    senses: dict[int, list[dict]] = {}
    for part in chunks(sorted(vocab.values())):
        for r in (db.table('dim_word_senses').select('id,vocab_id,definition,sense_rank')
                  .in_('vocab_id', part).eq('definition_language_id', ZH)
                  .eq('definition_level', 'standard').execute().data or []):
            senses.setdefault(r['vocab_id'], []).append(r)
    found, missing = [], []
    for e in index:
        rows = senses.get(vocab.get(e['word']), [])
        hit = next((r for r in rows if (r['id'] == e['sense_id'] if e.get('sense_id')
                                        else r['definition'] == e['definition'])), None)
        if hit:
            found.append((e, hit))
        else:
            missing.append(e)
    return found, missing


def taken(db, sense_ids: list[int]) -> set[int]:
    """Meanings that already have exercise content or rendered exercises."""
    out: set[int] = set()
    for part in chunks(sense_ids):
        out |= {r['sense_id'] for r in (db.table('word_assets').select('sense_id')
                .eq('asset_type', 'prompt1_core').in_('sense_id', part).execute().data or [])}
        for sid in set(part) - out:
            if (db.table('exercises').select('id').eq('word_sense_id', sid).limit(1)
                    .execute().data):
                out.add(sid)
    return out


def problems(assets: dict) -> list[str]:
    """The app's own checks on a whole set."""
    from services.vocabulary_ladder.config import compute_active_levels
    from services.vocabulary_ladder.validators import VocabAssetValidator
    if set(assets) != set(ASSET_TYPES):
        return [f'asset types: {sorted(assets)}']
    check, core = VocabAssetValidator(), assets['prompt1_core']
    errors = list(check.validate_prompt1(core, ZH)[1])
    levels = compute_active_levels(core['semantic_class'], ZH)
    for v in 'AB':
        p2, p3 = assets[f'prompt2_exercises_{v}'], assets[f'prompt3_transforms_{v}']
        # level_1, level_4 and level_8 may be declined by the author (no close sound, no form, no partner)
        errors += check.validate_prompt2(p2, [n for n in levels if n != 1 or 'level_1' in p2])[1]
        errors += check.validate_prompt3(p3, [n for n in levels if n == 7 or f'level_{n}' in p3])[1]
    return errors


def fill_metadata(db, sense: dict, core: dict) -> None:
    """Class, IPA and word forms from the core, only where the live row has none."""
    from services.vocabulary_ladder.config import normalize_semantic_class
    db.table('dim_vocabulary').update(
        {'semantic_class': normalize_semantic_class(core['semantic_class'])}
    ).eq('id', sense['vocab_id']).is_('semantic_class', 'null').execute()
    for column, key in (('ipa_pronunciation', 'ipa'), ('morphological_forms', 'morphological_forms')):
        if core.get(key):
            (db.table('dim_word_senses').update({column: core[key]})
             .eq('id', sense['id']).is_(column, 'null').execute())


def plan(db, args) -> list[tuple[dict, dict]]:
    index = [e for e in read_index() if not args.level or e['level'] in args.level]
    found, missing = resolve(db, index)
    done = taken(db, [s['id'] for _, s in found])
    todo = [(e, s) for e, s in found if s['id'] not in done]
    for name, rows in (('in the pack', index), ('meaning not live', missing),
                       ('have exercise content already', [e for e, s in found if s['id'] in done]),
                       ('to write', [e for e, _ in todo])):
        by = Counter(r['level'] for r in rows)
        logger.info('%-30s %5d   %s', name, len(rows),
                    ', '.join(f'{k}: {by[k]}' for k in sorted(by)))
    if missing:
        logger.info('  not live, for example: %s', ' '.join(e['word'] for e in missing[:12]))
    return todo


def cmd_write(db, args) -> int:
    todo = plan(db, args)[:args.limit]
    sets = load_stored({s['id'] for e, s in todo if e['stored']})
    fresh = {(r['word'], r.get('sense_id'), r.get('definition')): r['assets'] for r in read_new()}
    ready, bad = [], 0
    for e, s in todo:
        assets = (sets.get(s['id']) if e['stored']
                  else fresh.get((e['word'], e.get('sense_id'), e.get('definition')))) or {}
        errors = problems(assets)
        if errors:
            bad += 1
            logger.error('%s (%s): %s', e['word'], s['id'], '; '.join(errors[:3]))
        else:
            ready.append((e, s, assets))
    if bad:
        logger.error('%d set(s) failed the checks. Nothing written.', bad)
        return 1
    if not args.apply:
        logger.info('DRY RUN: %d sets would be written (%d word_assets rows). Nothing changed.',
                    len(ready), len(ready) * len(ASSET_TYPES))
        return 0

    from services.vocabulary_ladder.asset_pipeline import VocabAssetPipeline
    pipeline, batch_id = VocabAssetPipeline(db), str(uuid.uuid4())
    written = 0
    for part in chunks(ready):
        for e, s, assets in part:
            pipeline._store_assets(s['id'], ZH, batch_id, [  # the core last: it marks the set as whole
                {'asset_type': kind, 'content': assets[kind], 'model_used': MODEL}
                for kind in reversed(ASSET_TYPES)])
            fill_metadata(db, s, assets['prompt1_core'])
        ids = [s['id'] for _, s, _ in part]
        rows = (db.table('word_assets').select('sense_id').eq('model_used', MODEL)
                .in_('sense_id', ids).execute().data or [])
        if len(rows) != len(ids) * len(ASSET_TYPES):
            logger.error('Expected %d rows for this part, found %d. Stopped; see the errors above.',
                         len(ids) * len(ASSET_TYPES), len(rows))
            return 1
        written += len(ids)
        logger.info('  %d / %d sets written and read back', written, len(ready))
    logger.info('Wrote %d sets (%d rows).', written, written * len(ASSET_TYPES))
    return 0


def read_already_loaded() -> list[dict]:
    """Meanings whose content was in the database before this pack, still without questions."""
    return [{**r, 'sense_id': int(r['sense_id'])} for r in read_csv('already_loaded.csv')]


def cmd_judging(db, args) -> int:
    found, _ = resolve(db, [e for e in read_index() if not args.level or e['level'] in args.level])
    ids = [s['id'] for _, s in found]
    stored: set[int] = {e['sense_id'] for e in read_already_loaded()
                        if not args.level or e['level'] in args.level}
    ids += sorted(stored)
    rendered: set[int] = set()
    for part in chunks(ids):
        stored |= {r['sense_id'] for r in (db.table('word_assets').select('sense_id')
                   .eq('asset_type', 'prompt1_core').eq('model_used', MODEL)
                   .in_('sense_id', part).execute().data or [])}
    for sid in stored:
        if db.table('exercises').select('id').eq('word_sense_id', sid).limit(1).execute().data:
            rendered.add(sid)
    todo = [i for i in ids if i in stored - rendered][:args.limit]
    for n, part in enumerate(chunks(todo, args.batch_size), 1):
        run = os.path.join(args.out, f'run_{n:03d}')
        os.makedirs(os.path.join(run, '07_upload'), exist_ok=True)
        with open(os.path.join(run, 'prompts.json'), 'w', encoding='utf-8') as fh:
            json.dump({'language': 'zh', 'language_id': ZH}, fh)
        with open(os.path.join(run, '07_upload', 'batch_001.exercises.json'), 'w',
                  encoding='utf-8') as fh:
            json.dump([{'sense_id': i} for i in part], fh)
        logger.info('  %s: %d senses', run, len(part))
    logger.info('%d stored sets have no questions yet. Nothing changed in the database.', len(todo))
    return 0


def cmd_status(db, args) -> int:
    plan(db, args)
    return 0


def main() -> int:
    parser = base_parser(description=__doc__)
    parser.add_argument('step', choices=['status', 'write', 'judging'])
    parser.add_argument('--pack', choices=sorted(PACKS), default='hsk',
                        help='hsk: words of the HSK list; work: data analyst, economics and finance words; '
                             'news: words of the economics news tests of 2026-12-25')
    parser.add_argument('--level', action='append', choices=sorted({lv for p in PACKS.values() for lv in p[2]}),
                        help='only this HSK level, or topic of the work or news pack (can be given more than once)')
    parser.add_argument('--limit', type=int, default=None, help='at most this many sets')
    parser.add_argument('--out', default='/tmp/hsk_judging', help='judging: folder for the run folders')
    parser.add_argument('--batch-size', type=int, default=100, help='judging: senses per run folder')
    args = parser.parse_args()
    use_pack(args.pack)
    if set(args.level or ()) - set(PACKS[args.pack][2]):
        parser.error(f'levels of --pack {args.pack}: {", ".join(PACKS[args.pack][2])}')
    return {'status': cmd_status, 'write': cmd_write,
            'judging': cmd_judging}[args.step](admin_db(), args)


if __name__ == '__main__':
    raise SystemExit(main())
