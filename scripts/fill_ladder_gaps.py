#!/usr/bin/env python
"""Give words the ladder exercises they still need.

A word climbs the ladder only when it has at least one active exercise for each
skill family in its levels. This script looks at the given words (or at every
word on a learner's ladder) and writes only what is missing:

- stored assets but no ladder exercise: renders the stored assets;
- some families missing: writes new material for those levels only, on up to
  ``--attempts`` different sentences of the word, until the judges accept one;
- no stored assets: reported. Those need the authoring pipeline first.

Last, it brings ``user_word_ladder.active_levels`` up to date: writing a word's
material can change its class, and with it the skills it is asked for.

Judges fail closed: when one cannot answer, nothing is written for that word.
Existing exercises are never changed or removed.

Usage:
    python scripts/fill_ladder_gaps.py                             # list the gaps
    python scripts/fill_ladder_gaps.py --sense-ids 1,2 --apply
    LLM_FORCE_PROVIDER=claude_cli python scripts/fill_ladder_gaps.py --apply
"""
import copy
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

try:
    from _common import admin_db, base_parser, bootstrap, paginate
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap, paginate

bootstrap()
# The live app gives a file read 2 seconds; a batch job can wait.
os.environ.setdefault('EXERCISE_CONTENT_HTTP_TIMEOUT_S', '30')

from services.exercise_content import store  # noqa: E402
from services.exercise_generation.judges.base import batch_mode  # noqa: E402
from services.vocabulary_ladder.asset_generators.prompt2_exercises import (  # noqa: E402
    ExerciseAssetGenerator)
from services.vocabulary_ladder.asset_generators.prompt3_transforms import (  # noqa: E402
    TransformAssetGenerator)
from services.vocabulary_ladder.asset_pipeline import VocabAssetPipeline  # noqa: E402
from services.vocabulary_ladder.config import (  # noqa: E402
    LADDER_LEVELS, PROMPT2_LEVELS, compute_active_levels)
from services.vocabulary_ladder.exercise_renderer import LadderExerciseRenderer  # noqa: E402
from services.vocabulary_ladder.ladder_service import active_levels_for_senses  # noqa: E402
from services.vocabulary_ladder.validators import VocabAssetValidator  # noqa: E402

logger = logging.getLogger(__name__)

CHUNK = 50          # words per read: 50 x ~15 exercises stays under PostgREST's 1000 rows
WANTED_PER_LEVEL = 2  # variants A and B, as a full render gives


def missing_families(levels, have_levels) -> set[str]:
    """Families of ``levels`` that no exercise level in ``have_levels`` belongs to."""
    family = lambda lv: LADDER_LEVELS[lv]['family']  # noqa: E731
    return {family(lv) for lv in levels} - {family(lv) for lv in have_levels}


def find_gaps(db, sense_ids: list[int] | None) -> list[dict]:
    """[{sense_id, language_id, levels, have, missing}] for each word with a gap."""
    if not sense_ids:
        sense_ids = sorted({r['sense_id'] for r in paginate(
            lambda: db.table('user_word_ladder').select('sense_id, user_id').order('sense_id').order('user_id'))})
    gaps = []
    for i in range(0, len(sense_ids), CHUNK):
        part = sense_ids[i:i + CHUNK]
        have: dict[int, set[int]] = {}
        for r in (db.table('exercises').select('word_sense_id, ladder_level').in_('word_sense_id', part)
                  .eq('is_active', True).not_.is_('ladder_level', 'null').execute().data or []):
            have.setdefault(r['word_sense_id'], set()).add(r['ladder_level'])
        for r in (db.table('dim_word_senses').select('id, dim_vocabulary(lemma, language_id, semantic_class)')
                  .in_('id', part).execute().data or []):
            vocab = r['dim_vocabulary']
            levels = compute_active_levels(vocab['semantic_class'], vocab['language_id'])
            missing = missing_families(levels, have.get(r['id'], ()))
            if missing:
                gaps.append({'sense_id': r['id'], 'lemma': vocab['lemma'], 'language_id': vocab['language_id'],
                             'levels': levels, 'have': sorted(have.get(r['id'], ())), 'missing': missing})
    return gaps


def refresh_rows(db, sense_ids: list[int] | None, apply: bool) -> list[tuple]:
    """Ladder rows whose levels are out of date: [(sense_id, old, new)]. Written with ``apply``."""
    def query():
        q = db.table('user_word_ladder').select(
            'user_id, sense_id, active_levels, dim_word_senses(dim_vocabulary(language_id))')
        return (q.in_('sense_id', sense_ids) if sense_ids else q).order('sense_id').order('user_id')

    by_language: dict[int, list[dict]] = {}
    for r in paginate(query):
        by_language.setdefault(r['dim_word_senses']['dim_vocabulary']['language_id'], []).append(r)
    changes = []
    for language_id, rows in by_language.items():
        ids = sorted({r['sense_id'] for r in rows})
        for i in range(0, len(ids), CHUNK):
            levels = active_levels_for_senses(db, ids[i:i + CHUNK], language_id)
            for r in rows:
                new = levels.get(r['sense_id'])
                if not new or new == r['active_levels']:    # [] = proper noun: leave the row alone
                    continue
                changes.append((r['sense_id'], r['active_levels'], new))
                if apply:
                    (db.table('user_word_ladder').update({'active_levels': new})
                     .eq('user_id', r['user_id']).eq('sense_id', r['sense_id']).execute())
    return changes


def _new_material(db, gap, core, stored, levels, attempt):
    """Stored assets of one variant with newly written ``levels`` in place of the old."""
    n = len(core['sentences'])
    sid, lang = gap['sense_id'], gap['language_id']
    # A different sentence each time; the judges may have refused the usual one.
    sentences = {lv: (attempt * 3 + lv) % n for lv in levels}
    p2, p3 = dict(stored['p2']), dict(stored['p3'])
    # An asset is valid only when complete, so a word without one gets every level of it.
    p2_levels = [lv for lv in (levels if p2 else gap['levels']) if lv in PROMPT2_LEVELS]
    if p2_levels and set(levels) & PROMPT2_LEVELS:
        used = [o['text'] for o in p2.get('level_3', {}).get('options', []) if not o.get('is_correct')]
        p2.update(ExerciseAssetGenerator(db, lang).generate(sid, core, p2_levels, sentences, used) or {})
    if 7 in levels:
        wrong = sentences[7]
        good = [i for i in range(n) if i != wrong][:3]
        p3.update(TransformAssetGenerator(db, lang).generate(sid, core, [7], sentences, good) or {})
    return p2, p3


def fill(db, gap, attempts: int, apply: bool) -> str:
    """Write what one word lacks. Returns one line for the report."""
    sid, lang = gap['sense_id'], gap['language_id']
    renderer = LadderExerciseRenderer(db)
    assets = renderer._load_assets(sid)
    core = assets.get('prompt1_core')
    if not core:
        return 'no stored assets: author them first'
    family = lambda lv: LADDER_LEVELS[lv]['family']  # noqa: E731
    changed: dict[str, dict] = {}

    # First what is stored: everything for a word without ladder exercises,
    # nothing for the others (the judges have already refused it once).
    rows = [] if gap['have'] else [r for r in renderer.build_rows(sid, lang) if r['ladder_level']]
    missing = missing_families(gap['levels'], set(gap['have']) | {r['ladder_level'] for r in rows})

    for attempt in range(1, attempts + 1):
        unfilled = missing - {family(r['ladder_level']) for r in rows}
        if not missing or (attempt > 2 and not unfilled):
            break       # one exercise per family is enough; two attempts aim for two
        levels = [lv for lv in gap['levels'] if family(lv) in missing
                  and sum(r['ladder_level'] == lv for r in rows) < WANTED_PER_LEVEL]
        if not levels:
            break
        variant = 'AB'[(attempt - 1) % 2]
        stored = {'p2': assets.get(f'prompt2_exercises_{variant}', {}),
                  'p3': assets.get(f'prompt3_transforms_{variant}', {})}
        p2, p3 = _new_material(db, gap, core, stored, levels, attempt)
        trial = copy.deepcopy({'prompt1_core': core, f'prompt2_exercises_{variant}': p2,
                               f'prompt3_transforms_{variant}': p3})
        renderer._load_assets = lambda _sid, t=trial: t
        new = [r for r in renderer.build_rows(sid, lang, levels=set(levels)) if r['ladder_level'] in levels]
        if new:
            rows += new
            validator, done = VocabAssetValidator(), {r['ladder_level'] for r in new}
            if done & PROMPT2_LEVELS and validator.validate_prompt2(p2, gap['levels'])[0]:
                changed[f'prompt2_exercises_{variant}'] = p2
            if 7 in done and validator.validate_prompt3(p3, [7])[0]:
                changed[f'prompt3_transforms_{variant}'] = p3

    left = missing_families(gap['levels'], set(gap['have']) | {r['ladder_level'] for r in rows})
    if any(not r.get('word_asset_id') for r in rows):
        return 'exercises without a word asset: nothing written'
    if apply and rows:
        store.write_sense(db, sid, lang, insert_rows=rows)
        pipeline = VocabAssetPipeline(db)
        pipeline._store_assets(sid, lang, str(uuid4()), [
            {'asset_type': asset_type, 'content': content, 'model_used': 'fill_ladder_gaps'}
            for asset_type, content in changed.items()])
    kinds = ', '.join(f'L{r["ladder_level"]} {r["exercise_type"]}' for r in rows)
    return (f'{"wrote" if apply else "would write"} {len(rows)}: {kinds or "none"}'
            + (f'; STILL MISSING {sorted(left)}' if left else ''))


def main(argv=None) -> int:
    parser = base_parser(description=__doc__.split('\n')[0],
                         apply_help='write the material and the exercises (calls the models)')
    parser.add_argument('--sense-ids', help='comma-separated sense ids (default: every word on a ladder)')
    parser.add_argument('--attempts', type=int, default=6, help='sentences to try per word (default 6)')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args(argv)
    db = admin_db()
    ids = [int(s) for s in args.sense_ids.split(',') if s.strip()] if args.sense_ids else None
    gaps = find_gaps(db, ids)
    for g in gaps:
        logger.info('%s %s: has levels %s, lacks %s', g['sense_id'], g['lemma'], g['have'], sorted(g['missing']))
    logger.info('%d word(s) with a gap', len(gaps))
    if args.dry_run:
        for change in refresh_rows(db, ids, False):
            logger.info('row of %s: levels %s would become %s', *change)
        return 0

    def work(gap):
        with batch_mode():      # per thread: a judge that cannot answer raises
            return fill(db, gap, args.attempts, True)

    failed = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for gap, future in [(g, pool.submit(work, g)) for g in gaps]:
            try:
                line = future.result()
            except Exception as exc:  # noqa: BLE001 -- one word must not end the run
                line = f'FAILED, nothing written: {exc}'
            failed += 'wrote' not in line or 'STILL' in line
            logger.info('%s %s: %s', gap['sense_id'], gap['lemma'], line)
    for change in refresh_rows(db, ids, True):
        logger.info('row of %s: levels %s are now %s', *change)
    logger.info('done: %d of %d words filled', len(gaps) - failed, len(gaps))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
