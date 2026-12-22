"""Every script in scripts/ has exactly one entry in wiki/scripts/, and no entry is stale."""

import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / 'wiki' / 'scripts'
SCRIPTS = {p.name for p in (ROOT / 'scripts').glob('*.py')}


def _entries() -> Counter:
    names = Counter()
    for page in DOCS.glob('*.md'):
        names.update(re.findall(r'^## `([\w.]+\.py)`$', page.read_text(encoding='utf-8'), re.M))
    return names


def test_every_script_has_one_entry():
    entries = _entries()
    assert SCRIPTS - set(entries) == set(), 'add an entry to a page in wiki/scripts/'
    assert [n for n, count in entries.items() if count > 1] == []


def test_no_entry_for_a_missing_script():
    assert set(_entries()) - SCRIPTS == set(), 'remove the entry: the script is gone'


def test_index_lists_exactly_the_scripts():
    text = (DOCS / 'index.md').read_text(encoding='utf-8').split('## Every script, A to Z')[1]
    assert set(re.findall(r'^\| `([\w.]+\.py)` \|', text, re.M)) == SCRIPTS


def test_commands_name_a_real_script():
    for page in DOCS.glob('*.md'):
        for block in re.findall(r'```bash\n(.*?)```', page.read_text(encoding='utf-8'), re.S):
            for name in re.findall(r'scripts[/.](\w+?)(?:\.py)?(?=\s)', block):
                assert f'{name}.py' in SCRIPTS, f'{page.name}: {name}'
