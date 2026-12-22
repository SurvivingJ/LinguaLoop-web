"""Build the HSK / JLPT word-list files and, with --upload, put them in Storage (ADR-054).

    python scripts/build_word_lists.py --list jlpt_waller --source <path>            # dry run
    python scripts/build_word_lists.py --list jlpt_waller --source <path> --upload

``<path>`` is the goal-path mockup (``wiki/demos/knowledge-report-goal-path.html``), which carries
both lists; its sha256 is pinned below. Run it again after the dictionary grows. Every headword is
resolved to a ``vocab_id`` with the rules
of wiki/features/knowledge-report.tech.md §8. Reads ``dim_vocabulary``; writes nothing to the
database. Output: ``data/word_lists/<list_code>/v<N>.json`` (git-ignored).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from _common import admin_db, bootstrap, paginate
except ImportError:                                  # imported as scripts.build_word_lists
    from scripts._common import admin_db, bootstrap, paginate

ROOT = Path(__file__).resolve().parents[1]
MOCKUP_SHA256 = '868f266fae3137524cbe24f5d4ceb48c01fd4e88eebc1965fea281f640bb063d'
MAX_BYTES = 5 * 1024 * 1024
#: Methods that match something other than the headword's own spelling: the kana form of a kanji
#: word (5) and a Chinese word with its final 儿 removed (6).
LOOSE_MATCHES = (5, 6)

SOURCES = {
    'hsk30_2025': {
        'language_id': 1, 'mockup_key': 'zh', 'name': 'HSK 3.0', 'edition': '2025 syllabus',
        'is_official': True, 'level_codes': ['1', '2', '3', '4', '5', '6', '7-9'],
        'source_url': 'https://github.com/krmanik/HSK-3.0', 'licence': 'CC BY-SA 4.0',
        'attribution': 'HSK 3.0 words: krmanik/HSK-3.0 (CC BY-SA 4.0), matched to LinguaDojo words.',
        'allow_export': False,
    },
    'jlpt_waller': {
        'language_id': 3, 'mockup_key': 'ja', 'name': 'JLPT', 'edition': 'community lists (unofficial)',
        'is_official': False, 'level_codes': ['N5', 'N4', 'N3', 'N2', 'N1'],
        'source_url': 'https://github.com/jamsinclair/open-anki-jlpt-decks', 'licence': 'CC BY',
        'attribution': 'JLPT words: Jonathan Waller via jamsinclair/open-anki-jlpt-decks (CC BY). '
                       'There is no official JLPT list.',
        'allow_export': True,
    },
}

_KANJI = re.compile(r'[々㐀-鿿豈-﫿]')
_HOMOGRAPH = re.compile(r'[0-9０-９]+$')
_OPTIONAL = re.compile(r'[（(]([^（()）]*)[)）]')


def hiragana(text: str) -> str:
    return ''.join(chr(ord(c) - 0x60) if 'ァ' <= c <= 'ヶ' else c for c in text or '')


def ja_alternates(form: str, reading: str | None) -> list[tuple[str, str]]:
    """``いい; よい`` → both spellings, each with its reading; the ``～`` of an affix is dropped."""
    forms = [_HOMOGRAPH.sub('', f.replace('～', '').replace('~', '').strip()) for f in re.split('[;；]', form)]
    readings = [r.replace('～', '').replace('~', '').strip() for r in re.split('[;；]', reading or '')]
    return [(f, hiragana(readings[min(i, len(readings) - 1)])) for i, f in enumerate(forms) if f]


def zh_variants(form: str) -> list[str]:
    """``没（有）`` → 没有, 没; ``爸爸|爸`` → both; homograph digits and ``…`` dropped."""
    out: list[str] = []
    for part in form.split('|'):
        part = _HOMOGRAPH.sub('', part.replace('…', '').strip())
        forms = [_OPTIONAL.sub(r'\1', part), _OPTIONAL.sub('', part)] if _OPTIONAL.search(part) else [part]
        out.extend(f for f in forms if f and f not in out)
    return out


class Dictionary:
    """Lookups over the list language's ``dim_vocabulary`` rows; the most common word wins a tie."""

    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.by_lemma: dict[str, int] = {}
        self.by_reading: dict[str, list[tuple[int, str]]] = {}
        self.zipf = {r['id']: float(r['frequency_rank'] or 0) for r in rows}
        for r in sorted(rows, key=lambda r: (-self.zipf[r['id']], r['id'])):
            self.by_lemma.setdefault(r['lemma'], r['id'])
            if r.get('reading'):
                self.by_reading.setdefault(hiragana(r['reading']), []).append((r['id'], r['lemma']))

    def match_zh(self, form: str) -> tuple[int | None, int | None]:
        variants = zh_variants(form)
        for v in variants:
            if v in self.by_lemma:
                return self.by_lemma[v], 1
        for v in variants:
            if len(v) > 1 and v.endswith('儿') and v[:-1] in self.by_lemma:
                return self.by_lemma[v[:-1]], 6
        return None, None

    def match_ja(self, form: str, reading: str | None) -> tuple[int | None, int | None]:
        for spelling, kana in ja_alternates(form, reading):
            vocab_id, kind = self._match_spelling(spelling, kana)
            if vocab_id is not None:
                return vocab_id, kind
        return None, None

    def _match_spelling(self, form: str, kana: str) -> tuple[int | None, int | None]:
        kanji = set(_KANJI.findall(form))
        if form in self.by_lemma:
            return self.by_lemma[form], 1 if kanji else 2
        if not kanji:
            same = self.by_reading.get(hiragana(form))
            return (same[0][0], 3) if same else (None, None)
        for vocab_id, lemma in self.by_reading.get(kana, []):
            if kanji & set(_KANJI.findall(lemma)):
                return vocab_id, 4
        if kana in self.by_lemma:
            return self.by_lemma[kana], 5
        return None, None


def read_source(path: Path, list_code: str) -> tuple[list[tuple[int, str, str | None]], str]:
    """``([(level_idx from 1, headword, reading)], source_sha256)``."""
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != MOCKUP_SHA256:
        raise SystemExit(f'{path}: sha256 {digest} is not the pinned source')
    line = next(x for x in data.decode('utf-8').splitlines() if x.startswith('window.KR_DATA='))
    lists = json.loads(line[len('window.KR_DATA='):].rstrip().rstrip(';'))['lists']
    entries = lists[SOURCES[list_code]['mockup_key']][0]['entries']
    return [(e[0] + 1, e[1], e[3] if len(e) > 3 else None) for e in entries], digest


def build(list_code: str, source_entries, source_sha256: str, rows: list[dict], built_at: str) -> dict:
    """The schema-1 document: one item per headword and per dictionary word, at its lowest level;
    within a level the most common words first (the page offers them in this order).

    A loose match to a word that another item spells out is a different word that only sounds or
    looks alike (僧 is not そう), so that item counts as not in the dictionary."""
    spec = SOURCES[list_code]
    dictionary = Dictionary(rows)
    seen: set = set()
    matched = []
    for level, form, reading in sorted(source_entries, key=lambda e: e[0]):
        if form in seen:                          # one item per headword, at its lowest level
            continue
        seen.add(form)
        if spec['language_id'] == 1:
            vocab_id, kind = dictionary.match_zh(form)
        else:
            vocab_id, kind = dictionary.match_ja(form, reading)
        matched.append([level, form, reading, vocab_id, kind])

    spelled = {e[3] for e in matched if e[3] is not None and e[4] not in LOOSE_MATCHES}
    listed: set = set()
    entries = []
    for level, form, reading, vocab_id, kind in matched:
        if kind in LOOSE_MATCHES and vocab_id in spelled:
            vocab_id, kind = None, None
        if vocab_id is not None:
            if vocab_id in listed:
                continue
            listed.add(vocab_id)
        entries.append([level, form, reading, vocab_id, kind])
    entries.sort(key=lambda e: (e[0], -dictionary.zipf.get(e[3], -1.0)))
    meta = {k: v for k, v in spec.items() if k != 'mockup_key'}
    return {'schema': 1, 'list_code': list_code, **meta, 'source_sha256': source_sha256,
            'built_at': built_at,
            'built_from': {'dictionary_max_vocab_id': max((r['id'] for r in rows), default=0),
                           'dictionary_lemma_count': len(rows)},
            'entries': entries}


def match_report(doc: dict) -> dict:
    report = {}
    for i, code in enumerate(doc['level_codes'], start=1):
        level = [e for e in doc['entries'] if e[0] == i]
        matched = sum(1 for e in level if e[3] is not None)
        report[code] = {'items': len(level), 'matched': matched, 'not_in_dictionary': len(level) - matched}
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--list', required=True, choices=sorted(SOURCES), dest='list_code')
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--upload', action='store_true', help='put the file in Storage (default: dry run)')
    args = parser.parse_args(argv)
    bootstrap(log_level=None)

    from services.vocabulary import word_lists
    language_id = SOURCES[args.list_code]['language_id']
    source_entries, source_sha256 = read_source(args.source, args.list_code)
    db = admin_db()
    rows = list(paginate(lambda: db.table('dim_vocabulary')
                         .select('id, lemma, reading, frequency_rank')
                         .eq('language_id', language_id).order('id')))
    doc = build(args.list_code, source_entries, source_sha256, rows,
                datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    word_lists.validate_word_list(doc, args.list_code)
    data = json.dumps(doc, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(data) > MAX_BYTES:
        raise SystemExit(f'{len(data)} bytes is over the bucket limit')

    backend = word_lists.storage_backend()
    backend.http_timeout_s = 30.0
    latest = word_lists.latest_version(backend, args.list_code)
    out = ROOT / 'data' / 'word_lists' / args.list_code
    out.mkdir(parents=True, exist_ok=True)
    (out / f'v{latest + 1}.json').write_bytes(data)
    report = match_report(doc)
    (out / 'match_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    for code, row in report.items():
        print(f"{code:>4}: {row['matched']:>5} of {row['items']:>5} in the dictionary")
    print(f'{len(data)} bytes -> {out / f"v{latest + 1}.json"}')

    if latest:
        old = json.loads(backend.get(word_lists.path_of(args.list_code, latest)))
        if {**old, 'built_at': doc['built_at']} == doc:
            print(f'unchanged since v{latest}; nothing to upload')
            return 0
    if not args.upload:
        print('dry run: nothing uploaded (add --upload)')
        return 0
    backend.put(word_lists.path_of(args.list_code, latest + 1), data)
    print(f'uploaded {word_lists.path_of(args.list_code, latest + 1)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
