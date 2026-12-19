"""static/css/styles.css carries the colour tokens that scripts/build_theme_tokens.py writes (ADR-081).

The script also refuses to write when any text pair in a theme falls under 4.5:1, so this check
covers contrast too.
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_theme_tokens_are_up_to_date():
    result = subprocess.run(
        [sys.executable, os.path.join(ROOT, 'scripts', 'build_theme_tokens.py'), '--check'],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr
