#!/usr/bin/env python
"""Which vocabulary ability does each exam level stand for? (ADR-094). Read-only.

The ability is the Zipf frequency at which 85% of words are known, on the curve the app's frequency prior
uses (slope 1.5). For every HSK (2025) and JLPT level: the words of the exam list that a placement can ask,
how likely a learner at that level knows each one (``KNOWN_SHARE``, an assumption: nearly all of the levels
below, most of their own, a part of the next), and the ability whose curve fits those shares best. The run
compares the figures with ``services/stated_level.py`` ABILITY_ZIPF.

    python -m scripts.measure_level_ability

Exit code 1 when a constant is more than 0.05 away from the measured figure.
"""
from __future__ import annotations

import math
import sys

from scripts.measure_level_bands import pool_bands
from services import placement_design as pd
from services import stated_level
from services.supabase_factory import SupabaseFactory, get_supabase_admin
from services.vocabulary import word_lists

SLOPE = 1.5
LOGIT_85 = math.log(0.85 / 0.15)
# Share of a level's words known, by its distance from the learner's level. The top level is open-ended
# (HSK 7-9, N1), so a learner at it knows less of it.
KNOWN_SHARE = {-1: 0.96, 0: 0.90, 1: 0.35}
FAR_BELOW, FAR_ABOVE = 1.0, 0.10
TOP_LEVEL_SHARE = {pd.LANG_ZH: 0.70, pd.LANG_JA: 0.80}
RAREST_ANCHOR = 3.25                      # of calibration_zipf_to_elo: no level is put beyond it
TOLERANCE = 0.05


def known_share(distance: int, own_level_share: float) -> float:
    if distance == 0:
        return own_level_share
    return KNOWN_SHARE.get(distance, FAR_BELOW if distance < 0 else FAR_ABOVE)


def fit(words: list[tuple[float, float]]) -> float:
    """The ability (steps of 0.05) that fits ``(zipf, known share)`` best."""
    def score(ability: float) -> float:
        total = 0.0
        for zipf, share in words:
            p = 1 / (1 + math.exp(-(SLOPE * (zipf - ability) + LOGIT_85)))
            total += share * math.log(p) + (1 - share) * math.log(1 - p)
        return total
    return max((round(2 + 0.05 * i, 2) for i in range(121)), key=score)


def word_levels(db, language_id: int) -> tuple[list[str], list[tuple[float, int]]]:
    """The list's level codes and ``(zipf, level index)`` of its words in the placement pool."""
    word_list = word_lists.default_store().latest(word_lists.LIST_CODES_BY_LANGUAGE[language_id][0])
    level_of: dict[int, int] = {}
    for idx in range(1, len(word_list.level_codes) + 1):
        for vocab_id in word_list.level_vocab_ids(idx):
            level_of.setdefault(vocab_id, idx)
    ids = sorted(set(pool_bands(db, language_id)) & set(level_of))
    words = []
    for i in range(0, len(ids), 200):
        for r in (db.table('dim_vocabulary').select('id, frequency_rank').in_('id', ids[i:i + 200])
                  .execute().data or []):
            if r['frequency_rank']:
                words.append((float(r['frequency_rank']), level_of[r['id']]))
    return list(word_list.level_codes), words


def main() -> int:
    SupabaseFactory.initialize()
    db = get_supabase_admin()
    ok = True
    for language_id in word_lists.LIST_CODES_BY_LANGUAGE:
        codes, words = word_levels(db, language_id)
        for idx, list_level in enumerate(codes, start=1):
            own = TOP_LEVEL_SHARE[language_id] if idx == len(codes) else KNOWN_SHARE[0]
            measured = fit([(z, known_share(level - idx, own)) for z, level in words])
            code = pd.level_code(language_id, list_level)
            constant = stated_level.ability_zipf(language_id, code)
            differs = abs(max(measured, RAREST_ANCHOR) - constant) > TOLERANCE + 1e-9
            ok = ok and not differs
            print(f'{code:<6} measured {measured:.2f}  constant {constant:.2f}'
                  f'{"  <- differs" if differs else ""}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
