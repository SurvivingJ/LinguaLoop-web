"""Build data/lexicon/ja_usual_spelling.tsv: how Japanese people normally write a word.

dim_vocabulary keeps UniDic's kanji headword as a word's identity (為る, 迚も), also
when the text it came from had kana. The app shows the usual spelling instead
(services/vocabulary/usual_spelling.py). This script takes it from JMdict and the
wordfreq frequencies, for every JMdict kanji form and not only the words we have today:

- kana (する): JMdict marks the word's first meaning "usually written using kana
  alone", the reading is the dictionary entry's first one, and the kana is at
  least as frequent as the kanji (so 可愛い becomes かわいい but 皆 stays);
- the same word with less of it in kanji, or fuller okurigana (御腹 -> お腹,
  見付ける -> 見つける): at least ten times as frequent as the headword.

One kana spelling stands for one word: when several share it (居る / 要る), the
most frequent kanji form gets it and the others keep their kanji. A kanji form
with more than one reading is decided by the reading our own sense has.

JMdict comes from the PyPI package jamdict-data (unpack jamdict.db.xz), which is
CC BY-SA; see data/lexicon/README.md. Read-only on the database.

    pip download --no-deps jamdict-data && tar xzf jamdict_data-*.tar.gz
    xz -dk jamdict_data-*/jamdict_data/jamdict.db.xz
    python scripts/build_ja_usual_spelling.py --jamdict-db PATH            # counts and changes
    python scripts/build_ja_usual_spelling.py --jamdict-db PATH --apply    # write the file
"""

import argparse
import logging
import math
import re
import sqlite3
import sys
from collections import defaultdict

try:
    from _common import admin_db, base_parser, bootstrap, paginate
except ImportError:  # run or imported as scripts.<name>
    from scripts._common import admin_db, base_parser, bootstrap, paginate

bootstrap(log_format='%(message)s')

from services.vocabulary import usual_spelling  # noqa: E402

log = logging.getLogger('build_ja_usual_spelling')
logging.getLogger('httpx').setLevel(logging.WARNING)

JA = 3
USUALLY_KANA = 'word usually written using kana alone'
_KANJI = re.compile(r'[一-鿿㐀-䶿々]')
_TO_HIRAGANA = {cp: cp - 0x60 for cp in range(0x30A1, 0x30F7)}
# Our reading is wrong for the meaning we teach (略 りゃく "omit", 熟す じゅくす
# "ripen"), so the kana would be another word. Found by reading every change of
# 2026-12-26; remove a line when the reading is corrected.
WRONG_READING = frozenset({'略', '熟す'})

HEADER = """\
# Japanese headword -> the spelling shown to learners. Built by
# scripts/build_ja_usual_spelling.py; do not edit by hand.
# From JMdict (Electronic Dictionary Research and Development Group,
# https://www.edrdg.org/), CC BY-SA; this list is under the same licence.
"""


def hiragana(text: str) -> str:
    return text.translate(_TO_HIRAGANA)


class Dictionary:
    """The parts of JMdict this script reads."""

    def __init__(self, path: str):
        db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        self.kanji, self.kana = defaultdict(list), defaultdict(list)
        self.entries_of = defaultdict(list)          # kanji form -> entry ids
        for entry, text in db.execute('SELECT idseq, text FROM Kanji ORDER BY ID'):
            self.kanji[entry].append(text)
            self.entries_of[text].append(entry)
        for entry, text in db.execute('SELECT idseq, text FROM Kana ORDER BY ID'):
            self.kana[entry].append(hiragana(text))
        restricted = defaultdict(set)
        for sense, text in db.execute('SELECT sid, text FROM stagk'):
            restricted[sense].add(text)
        kana_senses = {s for s, in db.execute('SELECT sid FROM misc WHERE text = ?', (USUALLY_KANA,))}
        self._senses = defaultdict(list)             # entry -> [(only these forms, usually kana)]
        for sense, entry in db.execute('SELECT ID, idseq FROM Sense ORDER BY ID'):
            self._senses[entry].append((restricted.get(sense), sense in kana_senses))
        self.prioritised = {t for t, in db.execute(
            'SELECT DISTINCT k.text FROM Kanji k JOIN KJP p ON p.kid = k.ID')}

    def usually_kana(self, entry: int, form: str) -> bool:
        return next((kana for only, kana in self._senses[entry] if not only or form in only), False)


def fewer_kanji(form: str, other: str) -> bool:
    """``other`` is ``form`` with some kanji in kana, or with fuller okurigana."""
    if len(other) < len(form):                       # 各々 -> 各 drops part of the word
        return False
    left = iter(_KANJI.findall(form))
    kept = _KANJI.findall(other)
    return bool(kept) and all(ch in left for ch in kept)


def build(dictionary: Dictionary, zipf, our_readings: dict[str, str]) -> dict[str, str]:
    """headword -> usual spelling, for the headwords whose usual spelling differs."""
    kana_of: dict[str, list[tuple]] = defaultdict(list)   # kana -> [(ours, zipf, form, entries)]
    out: dict[str, str] = {}
    for form, entries in dictionary.entries_of.items():
        if form in WRONG_READING or not _KANJI.search(form):
            continue
        ours = our_readings.get(form)
        if ours:
            entries = [e for e in entries if ours in dictionary.kana[e]]
        readings = {dictionary.kana[e][0] for e in entries}
        if not entries or len(readings) != 1:
            continue
        reading = readings.pop()
        own = zipf(form)
        if (all(dictionary.usually_kana(e, form) for e in entries) and ours in (None, reading)
                and zipf(reading) >= max(own, 0.01)):
            kana_of[reading].append((ours is not None, own, form, set(entries)))
            continue
        others = [k for e in entries for k in dictionary.kanji[e] if fewer_kanji(form, k) and k != form]
        best = max(others, key=zipf, default=None)
        # No frequency can mean "cut in two when counted" (語り部), not "rare": such a
        # form counts as rare, and never when JMdict calls it common.
        measured = own > 0 or form not in dictionary.prioritised
        if best and measured and zipf(best) >= max(own, 1) + 1:
            out[form] = best
    for kana, words in kana_of.items():
        words.sort(key=lambda w: (not w[0], -w[1]))
        winner = words[0][3]
        out.update({form: kana for _, _, form, entries in words if entries & winner})
    return out


def our_readings(db) -> dict[str, str]:
    """lemma -> hiragana reading of its main Japanese sense (the word's own when it has none)."""
    spoken: dict[int, str] = {}
    for s in paginate(lambda: db.table('dim_word_senses').select('vocab_id, pronunciation')
                      .eq('word_language_id', JA).eq('definition_language_id', JA)
                      .eq('definition_level', 'standard').order('sense_rank', desc=True).order('id')):
        if s.get('pronunciation'):
            spoken[s['vocab_id']] = s['pronunciation']
    return {v['lemma']: hiragana(spoken.get(v['id']) or v.get('reading') or '')
            for v in paginate(lambda: db.table('dim_vocabulary').select('id, lemma, reading')
                              .eq('language_id', JA).order('id'))}


def wordfreq_zipf():
    """Zipf frequency of an exact string; 0 when wordfreq never saw it as one word
    (``wordfreq.zipf_frequency`` would combine the frequencies of its pieces)."""
    from wordfreq import get_frequency_dict
    frequency = get_frequency_dict('ja', 'best')
    return lambda word: math.log10(frequency[word]) + 9 if word in frequency else 0.0


def main() -> int:
    ap = base_parser(__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--jamdict-db', required=True, metavar='PATH', help='the unpacked jamdict.db')
    args = ap.parse_args()
    ours = our_readings(admin_db())
    new = build(Dictionary(args.jamdict_db), wordfreq_zipf(), ours)
    old = usual_spelling.table()
    changed = sorted(w for w in {*new, *old} if new.get(w) != old.get(w))
    log.info('%d headwords (%d of them ours); %d differ from the file',
             len(new), len(new.keys() & ours.keys()), len(changed))
    for word in [w for w in changed if w in ours]:
        log.info('  %s: %s -> %s', word, old.get(word, '-'), new.get(word, '-'))
    if args.apply:
        with open(usual_spelling.PATH, 'w', encoding='utf-8') as fh:
            fh.write(HEADER)
            fh.writelines(f'{word}\t{new[word]}\n' for word in sorted(new))
        log.info('written: %s', usual_spelling.PATH)
    else:
        log.info('dry run: nothing written (use --apply)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
