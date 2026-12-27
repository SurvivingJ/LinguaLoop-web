# German pack, A1 to B2

Planned on 27 December 2026. Follows the Goethe-Zertifikat. Nothing here is in the database; the app serves none of it. No native speaker has read it.

| Folder | What it holds |
|---|---|
| `wordlists/` | `A1.tsv` to `B2.tsv`: the word lists to read or edit (6,513 words). `parked_C1.tsv`: 235 words judged too hard for B2 |
| `lexicon/` | the same words in the form the pack tool reads, nouns with gender and plural; `level_evidence` says how each level was settled |
| `topics/` | 275 test topics; no passage is written yet |
| `grammar/` | `plan.json` (57 topics), `guides/`, `reviewed/` (2,283 checked exercises). `batches/`, `blind/` and `verdicts/` show how they were checked |
| `conjugation/` | `verbs.jsonl` (every form of 1,276 verbs), `sentences.jsonl` (316 exercises), `plan.json` (which verbs and tenses come at which level) |
| `dictionaries/` | gender and plural of 3,447 nouns, and the verb table |
| `profile.json` | what is special about German and what each part of the app must do with it |

`wordlists/` is written from `lexicon/`; change a level in both or regenerate.

## Checks

```
python scripts/language_pack.py validate-lexicon de
python scripts/language_pack.py validate-dict de noun_gender
python scripts/language_pack.py validate-batch de data/language_packs/de/grammar/reviewed/<slug>-01.jsonl --min-items 38
python scripts/german_conjugator.py --check
python -m pytest --noconftest tests/test_language_pack_script.py tests/test_german_conjugator.py
```

`build de --check` lists all 57 topics as not built. That is on purpose, until the owner says to build.

## German in these files

- **Capitals and ß are part of the answer.** `text.exact_options` in the profile makes the pack tool treat `Sie` and `sie`, `Buch` and `buch`, `ß` and `ss` as different options. Do not compare answers in lower case.
- **Separable verbs** are written `an+rufen` for `german_conjugator.py`, because `übersetzen` and `umfahren` exist with and without a separable prefix. The word list has `anrufen` with `separable_prefix: an`. A sentence item has two blanks and an answer in two parts: `stehe | auf`.
- **Word order:** `alts` lists the other correct orders of an order item. The first tile starts in lower case unless it is a noun, a name or formal Sie.
- `verbs.jsonl` lists persons in the order ich, du, er, wir, ihr, sie; `-` means the form does not exist. Auxiliary `both` means haben or sein depending on use (ich bin gefahren, ich habe das Auto gefahren).
- `sentences.jsonl`: `tense_shown: false` marks the mixed sets, where the learner works out the tense. `accept` holds other correct answers. `form_drills` in `plan.json` name verbs and a tense; their answers come from `verbs.jsonl`.
- Six sentences appear in two topics each; `build` keeps the first.

## Sources and licences

No German word list by level that we found may be used in a paid app. The Goethe B1 list is copyright of the Goethe-Institut and ÖSD, the telc B2 book is protected, and DAFlex and GerVLPro state no licence. None was copied or used to set a level.

- The word lists, topics, exercises and verb forms were written for this pack.
- `zipf` values come from [wordfreq](https://github.com/rspeer/wordfreq) 3.1 by Robyn Speer; its data is CC BY-SA 4.0. If the app shows or ships these numbers, credit wordfreq.
- [german-nouns](https://pypi.org/project/german-nouns/) and the npm packages [german-words-dict](https://www.npmjs.com/package/german-words-dict) and [german-verbs-dict](https://www.npmjs.com/package/german-verbs-dict) (all CC BY-SA 4.0) were used only to check genders, plurals and verb forms. None of their data is stored here.
