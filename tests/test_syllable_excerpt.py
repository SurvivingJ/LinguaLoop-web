"""The tone and pitch-accent excerpts are sized to the minutes the plan gives those tests."""

import re
from pathlib import Path

from config import Config

SRC = (Path(__file__).resolve().parents[1] / 'static' / 'js' / 'session' / 'excerpt.js').read_text(encoding='utf-8')


def test_excerpt_minutes_match_the_plan():
    minutes = float(re.search(r'EXCERPT_MINUTES = ([\d.]+)', SRC).group(1))
    assert minutes == Config.TEST_TYPE_MINUTES['pinyin'] == Config.TEST_TYPE_MINUTES['pitch_accent']
