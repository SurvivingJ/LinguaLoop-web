# Korean pack, A1 to B2

Planned on 27 December 2026. Follows TOPIK: levels 1 to 4 are A1 to B2 in the exam office's own table. Nothing here is in the database; the app serves none of it. No native speaker has read it.

| Folder | What it holds |
|---|---|
| `wordlists/` | `A1.tsv` to `B2.tsv`: the word lists to read or edit (5,690 words). `parked_C1.tsv`: 688 words left for later |
| `lexicon/` | the same words in the form the pack tool reads; `level_evidence` says how each level was settled |
| `hangul/` | `lessons.json` (21 lessons on letters, sound changes, typing, numbers and spacing) and `items.jsonl` (173 exercises) |
| `topics/` | 275 test topics; no passage is written yet |
| `grammar/` | `plan.json` (55 topics), `guides/`, `reviewed/` (2,204 checked exercises). `batches/`, `blind/` and `verdicts/` show how they were checked |
| `conjugation/` | `verbs.jsonl` (up to 29 forms of 1,479 verbs and adjectives), `sentences.jsonl` (408 exercises), `plan.json` (which forms come at which level) |
| `dictionaries/` | 60 counters with the number system each takes |

`wordlists/` is written from `lexicon/`; change a level in both or regenerate.

## Checks

```
python scripts/language_pack.py validate-profile ko
python scripts/language_pack.py validate-lexicon ko
python scripts/language_pack.py validate-dict ko counters
python scripts/language_pack.py validate-batch ko data/language_packs/ko/grammar/reviewed/<slug>-01.jsonl --min-items 38
python scripts/korean_conjugator.py --check
python -m pytest --noconftest tests/test_language_pack_script.py tests/test_korean_conjugator.py
```

`build ko --check` lists every topic as not built. That is on purpose until the owner says to build.

## Reading the files

- **Words:** `hanja` gives the Chinese characters a word is built from; `-` stands for a part that is native Korean. Where a row has several meanings, each has its own characters in the English column. `nikl_2003` is the band (A, B, C) in the public list below. `zipf` 0 means "not in the frequency list", which is true of nearly every verb because that list holds stems, not dictionary forms.
- **Conjugation:** `form` names one of the keys in `plan.json` under `forms`. `accept` holds other correct spellings (보아요 for 봐요). Wrong options are misbuilt forms on purpose. 걷다, 묻다 and 이르다 are two words each and have a row for each pattern.
- **Hangul course:** pronunciation is written in Hangul in square brackets, as Korean dictionaries do.
- **Grammar:** a tile is a whole written group; a particle is never a tile of its own. `alts` lists the other correct orders.

## Sources and licences

- **Word base:** 한국어 학습용 어휘 목록 (National Institute of Korean Language, 2003, 5,965 entries), [KOGL Type 1](https://www.korean.go.kr/front_eng/down/down_02V.do?etc_seq=70): free to use, change and sell with credit. Credit line: "국립국어원, 한국어 학습용 어휘 목록 (2003), 공공누리 제1유형". 4,185 of the 5,690 words are in it. English, characters, themes and levels were written here.
- **Not used:** the word and grammar lists of the 2017 national curriculum (KOGL Type 4: no commercial use, no changes). Only its published level sizes were taken as a yardstick.
- `zipf` values come from [wordfreq](https://github.com/rspeer/wordfreq) 3.1 by Robyn Speer; its data is CC BY-SA 4.0. If the app shows or ships these numbers, credit wordfreq.
- The exercises, topics, lessons and verb forms were written for this pack. The Kiwi and mecab-ko analysers were used only to check them.
