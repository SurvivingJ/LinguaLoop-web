"""The exam level a learner says they are at, and what the app takes from it (ADR-094).

The stated level stands in for a measured vocabulary ability until a word check has measured one: it gives
the frequency prior its ability, and the test ratings their first value. ``user_study_plans.stated_level``
holds it. ``migrations/stated_level_ability.sql`` holds the same figures for the SQL functions
(``stated_level_zipf``); tests/test_stated_level.py compares the two.
"""

from __future__ import annotations

import logging
from typing import Dict, Optional

from services import placement_design as pd

logger = logging.getLogger(__name__)

NEW, UNSURE = 'new', pd.UNSURE

# The ability (the Zipf frequency whose words are 85% known) of a learner at each level. HSK (2025) and
# JLPT: measured 2026-12-27 on the words of each list by scripts/measure_level_ability.py. N1 is held at
# 3.25, the rarest anchor of ``calibration_zipf_to_elo``: the lists say nothing about the rare words
# outside them. CEFR: assumed, the app has no CEFR word list. 'new' is rarer than any word is common.
ABILITY_ZIPF: Dict[int, Dict[str, float]] = {
    pd.LANG_ZH: {'new': 7.5, 'hsk1': 7.15, 'hsk2': 6.95, 'hsk3': 6.55, 'hsk4': 6.05, 'hsk5': 5.4,
                 'hsk6': 4.7, 'hsk7': 4.0},
    pd.LANG_JA: {'new': 7.5, 'n5': 6.25, 'n4': 5.6, 'n3': 4.55, 'n2': 3.4, 'n1': 3.25},
    pd.LANG_EN: {'new': 7.5, 'a1': 6.5, 'a2': 6.0, 'b1': 5.4, 'b2': 4.7, 'c1': 4.0, 'c2': 3.4},
}


def is_level(language_id: int, level: object) -> bool:
    """A level the learner may state for the language, 'new' and 'unsure' included."""
    return level == UNSURE or level in ABILITY_ZIPF.get(int(language_id), {})


def ability_zipf(language_id: int, level: Optional[str]) -> Optional[float]:
    """The ability a stated level stands for; None when none is stated, or 'unsure'."""
    return ABILITY_ZIPF.get(int(language_id), {}).get(level or '')


def seed_ratings(db, user_id: str, language_id: int) -> None:
    """Start the ratings of the skills never tested at the stated level (instead of 1200). Best effort:
    the SQL function leaves every rating with a test behind it, or a measured ability, alone."""
    try:
        db.rpc('seed_skill_ratings_from_stated_level', {
            'p_user_id': user_id, 'p_language_id': int(language_id)}).execute()
    except Exception as exc:
        logger.warning('ratings not seeded from the stated level user=%s lang=%s: %s',
                       user_id, language_id, str(exc)[:160])
