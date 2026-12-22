#!/usr/bin/env python3
"""Backfill `test_sentences` for every active test (TASK-902, ADR-037).

    python scripts/build_test_sentences.py --dry-run            # counts only
    python scripts/build_test_sentences.py --apply              # service role
    python scripts/build_test_sentences.py --apply --test-id X  # one test
    python scripts/build_test_sentences.py --resegment --dry-run  # after a splitter change
    python scripts/build_test_sentences.py --fixture data.json --out spans.json   # offline

Segmentation is services.dual_translation.sentence_refs.segment_with_spans (the
same terminators as sentence_refs.segment_sentences, applied to the raw
transcript so spans index into tests.transcript). Token spans come from
tests.vocab_token_map. A test whose transcript_hash matches its existing
sentence rows is skipped; a changed hash replaces the rows and retires the
test's references (is_active = false).
"""

import os
import sys
import argparse
import logging
import json
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from services.dual_translation import sentence_refs as sr  # noqa: E402

try:
    from _common import base_parser, bulk_update  # noqa: E402
except ImportError:  # imported as scripts.<name>
    from scripts._common import base_parser, bulk_update  # noqa: E402

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
log = logging.getLogger('build_test_sentences')


def rows_for_test(test: dict) -> tuple[list[dict], list[str]]:
    code = sr.LANG_CODE.get(int(test['language_id']), 'en')
    transcript = test.get('transcript') or ''
    spans = sr.segment_with_spans(transcript, code)
    warnings = sr.attach_token_spans(spans, test.get('vocab_token_map'))
    # invariant: spans reproduce the transcript's non-space content in order
    joined = ''.join(sp.text for sp in spans)
    if joined.replace(' ', '') != transcript.replace(' ', '').replace('\n', '').replace('\t', ''):
        warnings.append('spans do not reproduce the transcript')
    canon = sr.segment_sentences(transcript, code)
    if [sp.text for sp in spans] != canon:
        warnings.append('span texts differ from passage_builder.segment_sentences (internal whitespace)')
    h = sr.transcript_hash(transcript)
    rows = [{
        'test_id': test['id'], 'idx': sp.idx,
        'char_start': sp.char_start, 'char_end': sp.char_end,
        'token_start': sp.token_start, 'token_end': sp.token_end,
        'l2_text': sp.text, 'transcript_hash': h,
    } for sp in spans]
    return rows, warnings


def summarise(all_rows: dict[str, list[dict]], tests: list[dict]) -> None:
    by_lang = Counter()
    sents = Counter()
    short = Counter()
    for t in tests:
        rows = all_rows.get(t['id'], [])
        by_lang[t['language_id']] += 1
        sents[t['language_id']] += len(rows)
        if len(rows) < 2:
            short[t['language_id']] += 1
    for lang in sorted(by_lang):
        n = by_lang[lang]
        log.info('language %s: %d tests, %d sentences, %.1f per test, %d tests under 2 sentences',
                 lang, n, sents[lang], sents[lang] / max(1, n), short[lang])


def run_fixture(path: str, out: str | None) -> int:
    data = sr.load_json(path)
    tests = data['tests'] if isinstance(data, dict) else data
    result = {}
    for t in tests:
        rows, warnings = rows_for_test(t)
        for w in warnings:
            log.warning('%s: %s', t['id'][:8], w)
        result[t['id']] = rows
    summarise(result, tests)
    if out:
        sr.dump_json(out, result)
        log.info('wrote %s', out)
    return 0


def run_db(apply: bool, test_id: str | None) -> int:
    from dotenv import load_dotenv
    load_dotenv()
    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    if not SupabaseFactory.is_initialized():
        SupabaseFactory.initialize()
    db = get_supabase_admin()
    q = db.table('tests').select('id, language_id, transcript, vocab_token_map, transcript_hash').eq('is_active', True)
    if test_id:
        q = q.eq('id', test_id)
    tests = q.execute().data or []
    existing = {}
    start = 0
    while True:  # paged: the API returns at most 1000 rows per request
        q2 = db.table('test_sentences').select('test_id, transcript_hash').order('id')
        if test_id:
            q2 = q2.eq('test_id', test_id)
        page = q2.range(start, start + 999).execute().data or []
        for r in page:
            existing[r['test_id']] = r['transcript_hash']
        if len(page) < 1000:
            break
        start += 1000
    all_rows, changed, skipped = {}, 0, 0
    for t in tests:
        rows, warnings = rows_for_test(t)
        for w in warnings:
            log.warning('%s: %s', t['id'][:8], w)
        all_rows[t['id']] = rows
        h = rows[0]['transcript_hash'] if rows else sr.transcript_hash(t.get('transcript') or '')
        if existing.get(t['id']) == h:
            skipped += 1
            continue
        changed += 1
        if not apply:
            continue
        if t['id'] in existing:
            ids = [r['id'] for r in (db.table('test_sentences').select('id').eq('test_id', t['id']).execute().data or [])]
            if ids:
                db.table('test_sentence_references').update({'is_active': False}).in_('sentence_id', ids).execute()
                log.info('%s: transcript changed, retired references on %d sentences', t['id'][:8], len(ids))
            db.table('test_sentences').delete().eq('test_id', t['id']).execute()
        if rows:
            db.table('test_sentences').insert(rows).execute()
        if (t.get('transcript_hash') or '') != h:
            db.table('tests').update({'transcript_hash': h}, returning='minimal').eq('id', t['id']).execute()
    summarise(all_rows, tests)
    log.info('%s: %d tests to (re)build, %d unchanged', 'applied' if apply else 'dry run', changed, skipped)
    return 0


def run_repair_maps(apply: bool) -> int:
    """Re-insert whitespace dropped from word maps, then refresh token spans of
    the existing sentence rows in place. Rows are updated, never recreated, so
    their references (FK ON DELETE CASCADE) are kept."""
    import datetime
    from dotenv import load_dotenv
    load_dotenv()
    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    if not SupabaseFactory.is_initialized():
        SupabaseFactory.initialize()
    db = get_supabase_admin()
    tests = db.table('tests').select('id, language_id, transcript, vocab_token_map').eq('is_active', True).execute().data or []
    backup_dir = os.path.join(ROOT, 'data', 'token_map_repair', datetime.date.today().isoformat())
    repaired = refused = spans_set = 0
    for t in tests:
        tm = t.get('vocab_token_map')
        if not tm or ''.join(s for s, _ in tm) == (t.get('transcript') or ''):
            continue
        fixed = sr.repair_token_map(t['transcript'], tm)
        if fixed is None:
            refused += 1
            log.warning('%s: map differs by more than whitespace; needs a real rebuild', t['id'][:8])
            continue
        code = sr.LANG_CODE.get(int(t['language_id']), 'en')
        spans = sr.segment_with_spans(t['transcript'], code)
        warnings = sr.attach_token_spans(spans, fixed)
        rows = db.table('test_sentences').select('id, idx, char_start, char_end').eq('test_id', t['id']).order('idx').execute().data or []
        by_idx = {sp.idx: sp for sp in spans}
        ok_rows = [r for r in rows if r['idx'] in by_idx and by_idx[r['idx']].char_start == r['char_start'] and by_idx[r['idx']].char_end == r['char_end']]
        log.info('%s: +%d whitespace tokens, %d/%d sentences now spanned, %d rows to update%s',
                 t['id'][:8], len(fixed) - len(tm), sum(1 for sp in spans if sp.token_start is not None), len(spans),
                 len(ok_rows), ('; warnings: ' + '; '.join(warnings)) if warnings else '')
        repaired += 1
        if not apply:
            continue
        os.makedirs(backup_dir, exist_ok=True)
        sr.dump_json(os.path.join(backup_dir, f'{t["id"]}.json'), {'test_id': t['id'], 'vocab_token_map': tm})
        db.table('tests').update({'vocab_token_map': fixed}, returning='minimal').eq('id', t['id']).execute()
        bulk_update(db, 'test_sentences', [{'id': r['id'], 'token_start': by_idx[r['idx']].token_start,
                               'token_end': by_idx[r['idx']].token_end} for r in ok_rows], strict=True)
        spans_set += sum(1 for r in ok_rows if by_idx[r['idx']].token_start is not None)
    log.info('%s: %d maps repaired, %d refused, %d sentence spans set', 'applied' if apply else 'dry run', repaired, refused, spans_set)
    return 0


def plan_resegment(old_rows: list[dict], new_rows: list[dict]) -> dict:
    """Match stored sentence rows to a new segmentation of the same transcript.

    A stored row whose (char_start, char_end) is unchanged is kept: same id,
    so its references survive; only idx and token spans may move. Every other
    stored row is dropped (its references go with it, FK ON DELETE CASCADE)
    and the new sentences that matched nothing are inserted.
    """
    old_by_span = {(r['char_start'], r['char_end']): r for r in old_rows}
    keep, insert, used = [], [], set()
    for n in new_rows:
        o = old_by_span.get((n['char_start'], n['char_end']))
        if o is not None:
            keep.append((o['id'], n))
            used.add(o['id'])
        else:
            insert.append(n)
    drop = [r['id'] for r in old_rows if r['id'] not in used]
    return {'keep': keep, 'drop': drop, 'insert': insert}


def run_resegment(apply: bool, test_id: str | None) -> int:
    """Re-split tests whose stored sentences no longer match the splitter
    (e.g. after a terminator rule changes), or whose word links (token spans)
    are stale because the word map changed, without touching the transcript.
    Unchanged sentences keep their rows and references; references on the
    sentences that changed are written to a backup before they are removed."""
    import datetime
    import gzip
    from dotenv import load_dotenv
    load_dotenv()
    from services.supabase_factory import SupabaseFactory, get_supabase_admin
    if not SupabaseFactory.is_initialized():
        SupabaseFactory.initialize()
    db = get_supabase_admin()
    q = db.table('tests').select('id, slug, language_id, transcript, vocab_token_map').eq('is_active', True)
    if test_id:
        q = q.eq('id', test_id)
    tests = []
    start = 0
    while True:
        chunk = q.order('id').range(start, start + 499).execute().data or []
        tests += chunk
        if len(chunk) < 500:
            break
        start += 500
    plans = []
    for t in tests:
        new_rows, warnings = rows_for_test(t)
        old = (db.table('test_sentences').select('id, idx, char_start, char_end, token_start, token_end')
               .eq('test_id', t['id']).order('idx').execute().data or [])
        key = ('char_start', 'char_end', 'token_start', 'token_end')
        if [tuple(r[k] for k in key) for r in old] == [tuple(n[k] for k in key) for n in new_rows]:
            continue  # same sentences and same word links
        p = plan_resegment(old, new_rows)
        refs = (db.table('test_sentence_references').select('*').in_('sentence_id', p['drop']).execute().data or []) \
            if p['drop'] else []
        log.info('%s: %d -> %d sentences; keep %d, replace %d with %d; %d references (%d active) on replaced sentences%s',
                 t.get('slug') or t['id'][:8], len(old), len(new_rows), len(p['keep']), len(p['drop']),
                 len(p['insert']), len(refs), sum(1 for r in refs if r.get('is_active')),
                 ('; warnings: ' + '; '.join(warnings)) if warnings else '')
        dropped_rows = [r for r in old if r['id'] in set(p['drop'])]
        plans.append((t, p, refs, dropped_rows))
    if not apply:
        log.info('dry run: %d tests to re-split', len(plans))
        return 0
    if not plans:
        log.info('nothing to re-split')
        return 0
    out_dir = os.path.join(ROOT, 'data', 'sentence_resegment')
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f'{datetime.date.today().isoformat()}_backup.json.gz')
    n = 2
    while os.path.exists(path):  # never overwrite an earlier run's backup
        path = os.path.join(out_dir, f'{datetime.date.today().isoformat()}_backup_{n}.json.gz')
        n += 1
    with gzip.open(path, 'wt', encoding='utf-8') as fh:
        json.dump([{'test_id': t['id'], 'dropped_sentences': rows, 'references': refs}
                   for t, _, refs, rows in plans], fh, ensure_ascii=False, default=str)
    log.info('backup written: %s', path)
    for t, p, _, _ in plans:
        if p['drop']:
            db.table('test_sentences').delete().in_('id', p['drop']).execute()
        # (test_id, idx) is unique: park kept rows out of the way first.
        bulk_update(db, 'test_sentences', [{'id': row_id, 'idx': 10000 + n['idx']} for row_id, n in p['keep']], strict=True)
        if p['insert']:
            db.table('test_sentences').insert(p['insert']).execute()
        bulk_update(db, 'test_sentences', [{'id': row_id, 'idx': n['idx'], 'token_start': n['token_start'],
                               'token_end': n['token_end']} for row_id, n in p['keep']], strict=True)
    log.info('applied: %d tests re-split', len(plans))
    return 0


def main() -> int:
    ap = base_parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--test-id')
    ap.add_argument('--repair-token-maps', action='store_true', help='re-insert whitespace dropped from word maps and refresh spans in place')
    ap.add_argument('--resegment', action='store_true', help='re-split tests whose stored sentences differ from the splitter, keeping unchanged rows')
    ap.add_argument('--fixture', help='offline: JSON with tests[] (id, language_id, transcript, vocab_token_map)')
    ap.add_argument('--out', help='with --fixture: write the span rows here')
    a = ap.parse_args()
    if a.fixture:
        return run_fixture(a.fixture, a.out)
    if a.repair_token_maps:
        if not (a.dry_run_flag or a.apply):
            ap.error('choose --dry-run or --apply')
        return run_repair_maps(a.apply)
    if a.resegment:
        if not (a.dry_run_flag or a.apply):
            ap.error('choose --dry-run or --apply')
        return run_resegment(a.apply, a.test_id)
    if not (a.dry_run_flag or a.apply):
        ap.error('choose --dry-run or --apply (or --fixture)')
    return run_db(a.apply, a.test_id)


if __name__ == '__main__':
    sys.exit(main())
