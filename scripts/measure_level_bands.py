#!/usr/bin/env python
"""Which placement frequency band does each exam level sit in? (TASK-1362, ADR-087). Read-only.

For every HSK (2025) and JLPT level: words in the list, words that are in the placement pool, their
count per band (band 7 = the commonest words) and the band of the median word. The medians are the
``START_BAND`` constants of services/placement_design.py; the run compares the two.

    python -m scripts.measure_level_bands

Exit code 1 when a harder level has a commoner band than an easier one, or when the constant differs.
"""
from __future__ import annotations

import sys

from services import placement_design as pd
from services.supabase_factory import SupabaseFactory, get_supabase_admin
from services.vocabulary import word_lists

DEFINITION_LANGUAGE_ID = 2            # the English-gloss pool is the largest one for zh and ja
PAGE = 1000


def _pages(query):
    """Every row of ``query()``, read in ``sense_id`` order."""
    last = 0
    while True:
        rows = query().gt('sense_id', last).order('sense_id').limit(PAGE).execute().data or []
        yield from rows
        if len(rows) < PAGE:
            return
        last = int(rows[-1]['sense_id'])


def pool_bands(db, language_id: int) -> dict[int, int]:
    """{vocab_id: zipf band} of the words a placement can ask (as knowledge_frame_bands counts them)."""
    blocked = {int(r['sense_id']) for r in _pages(
        lambda: db.table('calibration_anchor_blocklist').select('sense_id'))}
    rows = _pages(lambda: (
        db.table('calibration_anchor_pool').select('sense_id, vocab_id, zipf_band')
        .eq('word_language_id', language_id)
        .eq('definition_language_id', DEFINITION_LANGUAGE_ID).eq('has_embedding', True)))
    return {int(r['vocab_id']): int(r['zipf_band']) for r in rows
            if r['zipf_band'] is not None and int(r['sense_id']) not in blocked}


def median_band(counts: list[int]) -> int | None:
    """The band of the median word; ``counts`` is per band, band 1 first (the lower one on a tie)."""
    total = sum(counts)
    seen = 0
    for band, n in enumerate(counts, start=1):
        seen += n
        if n and seen * 2 >= total:
            return band
    return None


def measure(word_list, bands: dict[int, int]) -> list[tuple[str, int, int, list[int], int | None]]:
    """Per level, in list order: (code, words in the list, words in the pool, count per band, median)."""
    rows = []
    for idx, code in enumerate(word_list.level_codes, start=1):
        listed = sum(1 for e in word_list.entries if e[0] == idx)
        in_pool = {v for v in word_list.level_vocab_ids(idx) if v in bands}
        counts = [0] * pd.N_BANDS
        for v in in_pool:
            counts[bands[v] - 1] += 1
        rows.append((code, listed, len(in_pool), counts, median_band(counts)))
    return rows


def main() -> int:
    SupabaseFactory.initialize()
    db = get_supabase_admin()
    store = word_lists.default_store()
    frames = db.rpc('knowledge_frame_bands', {}).execute().data or {}
    ok = True
    for language_id, codes in word_lists.LIST_CODES_BY_LANGUAGE.items():
        bands = pool_bands(db, language_id)
        frame = sum(frames.get(f'{language_id}:{DEFINITION_LANGUAGE_ID}') or [])
        for list_code in codes:
            word_list = store.latest(list_code)
            if word_list is None:
                print(f'{list_code}: no file uploaded')
                ok = False
                continue
            print(f'\n{word_list.name} ({list_code} v{word_list.version}); pool words: {len(bands)} '
                  f'(the placement counts {frame})')
            print(f'{"level":<8}{"listed":>8}{"in pool":>9}   bands 1..7{"":<32}median  constant')
            medians = []
            for code, listed, n, counts, med in measure(word_list, bands):
                constant = pd.start_band_for(language_id, pd.level_code(language_id, code))
                flag = '' if constant == med else '  <- differs'
                ok = ok and constant == med
                medians.append(med)
                print(f'{code:<8}{listed:>8}{n:>9}   {str(counts):<42}{str(med):>6}{str(constant):>10}{flag}')
            if None in medians or any(b > a for a, b in zip(medians, medians[1:])):
                print('NOT IN ORDER: a harder level has a commoner median band, or a level has no words.')
                ok = False
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
