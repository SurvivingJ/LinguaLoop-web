#!/usr/bin/env python3
"""Apply a Japanese JLPT pack: data/exercise_seeding/ja/jlpt_gaps_2026-12-23/, or another with --pack.

The pack was written while its words were not in the database, so it names words, not ids.
This script finds or creates the live ids. It adds only: it never changes or deletes a row.

    status                 what is live and what is still to do (reads only)
    meanings  [--apply]    create missing dim_vocabulary rows and the six definition rows of
                           each missing meaning (ja, en, zh; simple and standard)
    exercises --out DIR    write upload batches with live sense ids for
                           scripts/upload_exercises.py; the database is only read

Run ``meanings`` first: exercises can only be tied to meanings that are live. Both steps can be
run again after a stop; what is already in the database is skipped.
"""
from __future__ import annotations

import json
import logging
import os
import tarfile
from collections import Counter

try:
    from _common import ROOT, admin_db, base_parser, bootstrap
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import ROOT, admin_db, base_parser, bootstrap

bootstrap()

logger = logging.getLogger(__name__)

JA, EN, ZH = 3, 2, 1
PACKS = os.path.join(ROOT, 'data/exercise_seeding/ja')
PACK = os.path.join(PACKS, 'jlpt_gaps_2026-12-23')
SOURCE_REF = 'claude-code:jlpt-pack v1'
CHUNK = 100


def use_pack(name: str) -> None:
    """Work on another pack folder. Its pack.json names the source_ref its rows get."""
    global PACK, SOURCE_REF
    PACK = os.path.join(PACKS, name)
    about = os.path.join(PACK, 'pack.json')
    if os.path.exists(about):
        with open(about, encoding='utf-8') as fh:
            SOURCE_REF = json.load(fh)['source_ref']


def read_jsonl(name: str) -> list[dict]:
    path = os.path.join(PACK, name)
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:
        return [json.loads(line) for line in fh if line.strip()]


def chunks(items: list, size: int = CHUNK):
    for i in range(0, len(items), size):
        yield items[i:i + size]


class Live:
    """The live vocabulary and Japanese standard definitions of the words a step needs."""

    def __init__(self, db, lemmas):
        self.vocab: dict[str, int] = {}
        self.senses: dict[int, list[dict]] = {}
        for part in chunks(sorted(set(lemmas))):
            for r in (db.table('dim_vocabulary').select('id,lemma').eq('language_id', JA)
                      .in_('lemma', part).execute().data or []):
                self.vocab[r['lemma']] = r['id']
        for part in chunks(sorted(self.vocab.values())):
            rows = (db.table('dim_word_senses').select('id,vocab_id,sense_rank,definition')
                    .in_('vocab_id', part).eq('definition_language_id', JA)
                    .eq('definition_level', 'standard').execute().data or [])
            for r in rows:
                self.senses.setdefault(r['vocab_id'], []).append(r)

    def of(self, lemma: str) -> list[dict]:
        return sorted(self.senses.get(self.vocab.get(lemma), []), key=lambda s: s['sense_rank'])

    def matching(self, lemma: str, definition: str) -> dict | None:
        return next((s for s in self.of(lemma) if s['definition'] == definition), None)


def plan_meaning(live: Live, m: dict) -> tuple[str, int]:
    """('live' | 'new word' | 'first meaning' | 'extra meaning' | 'left alone', sense_rank)"""
    senses = live.of(m['lemma'])
    if live.matching(m['lemma'], m['ja']['standard']):
        return 'live', 0
    if m['lemma'] not in live.vocab:
        return 'new word', 1
    if not senses:
        return 'first meaning', 1
    if m.get('extra'):
        return 'extra meaning', max(s['sense_rank'] for s in senses) + 1
    return 'left alone', 0  # someone gave the word a meaning after the pack was written


def plan_pack(live: Live, pack: list[dict]):
    """plan_meaning for every row; two new meanings of one word get ranks one after the other."""
    last_rank: dict[str, int] = {}
    for m in pack:
        what, rank = plan_meaning(live, m)
        if what not in ('live', 'left alone'):
            rank = last_rank[m['lemma']] = max(rank, last_rank.get(m['lemma'], 0) + 1)
        yield m, what, rank


def sense_rows(m: dict, vocab_id: int, rank: int) -> list[dict]:
    rows = []
    for lang, key in ((JA, 'ja'), (EN, 'en'), (ZH, 'zh')):
        for level in ('simple', 'standard'):
            rows.append({
                'vocab_id': vocab_id, 'definition_language_id': lang, 'definition_level': level,
                'definition': m[key][level], 'sense_rank': rank, 'pronunciation': m['reading'],
                'example_sentence': m['example'] if lang == JA else None,
                'source': 'llm' if lang == JA else 'llm_gloss', 'source_ref': SOURCE_REF,
                'gen_confidence': m['confidence'] if lang == JA else None,
                'is_validated': m['confidence'] >= 0.7})
    return rows


def cmd_meanings(db, args) -> int:
    pack = read_jsonl('meanings.jsonl')
    live = Live(db, [m['lemma'] for m in pack])
    todo, count = [], Counter()
    for m, what, rank in plan_pack(live, pack):
        count[what] += 1
        if what == 'left alone':
            logger.warning('%s already has another meaning, left alone: %s', m['lemma'],
                           live.of(m['lemma'])[0]['definition'][:60])
        elif what != 'live':
            todo.append((m, what, rank))
    logger.info('%d meanings in the pack: %s', len(pack), dict(count))
    if not args.apply:
        for m, what, rank in todo[:15]:
            logger.info('  %s: %s (%s), %s', what, m['lemma'], m['reading'], m['en']['simple'])
        logger.info('DRY RUN: %d meanings would be written (%d rows). Nothing changed.',
                    len(todo), 6 * len(todo))
        return 0

    from services.vocabulary.word_resolver import get_or_create_vocab_id
    cache: dict = {}
    for n, (m, what, rank) in enumerate(todo, 1):
        vocab_id = live.vocab.get(m['lemma']) or get_or_create_vocab_id(
            db, {'lemma': m['lemma'], 'pos': m['pos'], 'reading': m['reading'],
                 'phrase_type': 'single_word'}, JA, 'ja', cache=cache)
        db.table('dim_word_senses').insert(sense_rows(m, vocab_id, rank)).execute()
        if n % 100 == 0:
            logger.info('  %d / %d written', n, len(todo))
    logger.info('Wrote %d meanings (%d rows)', len(todo), 6 * len(todo))
    return 0


def load_archives(wanted: dict[str, dict[int, dict]]) -> dict[tuple[str, int], dict]:
    """The stored upload items and answers of the wanted ids: {(archive, id): {...}}."""
    found: dict[tuple[str, int], dict] = {}
    for name, ids in wanted.items():
        path = os.path.join(ROOT, 'data/exercise_seeding/ja/archive', name)
        with tarfile.open(path) as tar:
            for member in tar:
                if '/07_upload/' not in member.name or not member.isfile():
                    continue
                kind = next((k for k in ('core.batch', 'core', 'exercises.batch', 'exercises')
                             if member.name.endswith(f'.{k}.json')), None)
                if not kind:
                    continue
                data = json.load(tar.extractfile(member))
                for item in (data['items'] if kind.endswith('batch') else data):
                    if item['sense_id'] in ids:
                        found.setdefault((name, item['sense_id']), {})[kind] = item
    return found


def resolve_sense(live: Live, e: dict) -> dict | None:
    if e.get('definition'):
        return live.matching(e['lemma'], e['definition'])
    senses = live.of(e['lemma'])
    if e.get('sense_id'):
        return next((s for s in senses if s['id'] == e['sense_id']), None)
    return senses[0] if senses else None


def slim(item: dict) -> dict:
    """The uploader does not read the authoring prompts, which are most of a batch file."""
    out = json.loads(json.dumps(item))
    for variant in (out.get('variants') or {}).values():
        for part in variant.values():
            if isinstance(part, dict):
                part.pop('prompt', None)
                for spec in part.values():
                    if isinstance(spec, dict):
                        spec.pop('prompt', None)
    return out


def cmd_exercises(db, args) -> int:
    index = read_jsonl('exercises.jsonl')
    fresh = {('new', d['key']): d for d in read_jsonl('new_exercises.jsonl')}
    live = Live(db, [e['lemma'] for e in index])
    count, ready = Counter(), []
    for e in index:
        s = resolve_sense(live, e)
        if s is None:
            count['meaning not live yet'] += 1
            logger.info('  no live meaning: %s', e['lemma'])
            continue
        ready.append((e, s['id']))
    have: set[int] = set()
    for part in chunks([sid for _, sid in ready]):
        have |= {r['sense_id'] for r in (db.table('word_assets').select('sense_id')
                                         .in_('sense_id', part).limit(1000).execute().data or [])}
    count['has exercise content already'] = sum(sid in have for _, sid in ready)
    ready = [(e, sid) for e, sid in ready if sid not in have]
    count['to upload'] = len(ready)
    logger.info('%d sets of exercises in the pack: %s', len(index), dict(count))

    wanted: dict[str, dict[int, dict]] = {}
    for e, _ in ready:
        if e.get('archive'):
            wanted.setdefault(e['archive'], {})[e['id']] = e
    stored = load_archives(wanted)
    stored.update(fresh)
    with open(os.path.join(ROOT, 'data/exercise_seeding/ja/n5n4_basics_2026-12-23/07_upload',
                           'batch_001.core.batch.json'), encoding='utf-8') as fh:
        core_head = {k: v for k, v in json.load(fh).items() if k != 'items'}
    os.makedirs(args.out, exist_ok=True)
    files = 0
    for n, part in enumerate(chunks(ready, args.batch_size), 1):
        out: dict[str, list] = {k: [] for k in ('core.batch', 'core', 'exercises.batch', 'exercises')}
        for e, sid in part:
            doc = stored.get((e['archive'], e['id']) if e.get('archive') else ('new', e['new']))
            if not doc or any(k not in doc for k in out):
                raise SystemExit(f"{e['lemma']}: stored exercises not found or incomplete")
            for k in out:
                out[k].append({**slim(doc[k]), 'sense_id': sid})
        base = os.path.join(args.out, f'batch_{n:03d}')
        head = {'language': 'ja', 'language_id': JA, 'batch': n, 'count': len(part)}
        bodies = {'core.batch': {**core_head, **head, 'stage': 'core', 'items': out['core.batch']},
                  'exercises.batch': {**head, 'stage': 'exercises', 'items': out['exercises.batch']},
                  'core': out['core'], 'exercises': out['exercises']}
        for k, body in bodies.items():
            with open(f'{base}.{k}.json', 'w', encoding='utf-8') as fh:
                json.dump(body, fh, ensure_ascii=False)
        files += 1
    logger.info('Wrote %d batches of up to %d senses to %s. Nothing changed in the database.',
                files, args.batch_size, args.out)
    return 0


def cmd_status(db, args) -> int:
    pack = read_jsonl('meanings.jsonl')
    live = Live(db, [m['lemma'] for m in pack])
    logger.info('meanings: %s', dict(Counter(plan_meaning(live, m)[0] for m in pack)))
    index = read_jsonl('exercises.jsonl')
    live = Live(db, [e['lemma'] for e in index])
    ids = [s['id'] for s in (resolve_sense(live, e) for e in index) if s]
    have: set[int] = set()
    for part in chunks(ids):
        have |= {r['sense_id'] for r in (db.table('word_assets').select('sense_id')
                                         .eq('asset_type', 'prompt1_core').in_('sense_id', part)
                                         .execute().data or [])}
    logger.info('exercises: %d sets, %d meanings live, %d uploaded', len(index), len(ids), len(have))
    return 0


def main() -> int:
    parser = base_parser(description=__doc__)
    parser.add_argument('step', choices=['status', 'meanings', 'exercises'])
    parser.add_argument('--pack', default=os.path.basename(PACK),
                        help='folder name of the pack under data/exercise_seeding/ja')
    parser.add_argument('--out', help='exercises: folder for the upload batches '
                                      '(07_upload in the pack folder if not given)')
    parser.add_argument('--batch-size', type=int, default=100)
    args = parser.parse_args()
    use_pack(args.pack)
    args.out = args.out or os.path.join(PACK, '07_upload')
    return {'status': cmd_status, 'meanings': cmd_meanings,
            'exercises': cmd_exercises}[args.step](admin_db(), args)


if __name__ == '__main__':
    raise SystemExit(main())
