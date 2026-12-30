# French pack, A1 to B2

Planning stage, 27 December 2026. Follows the DELF (tout public). Nothing here is in the database or served by the app. No native speaker has read it.

| Folder | What it holds |
|---|---|
| `wordlists/` | `A1.tsv` to `B2.tsv`: the word lists to read or edit (6,525 words). `parked_C1.tsv`: 144 words judged too hard for B2 |
| `lexicon/` | the same words in the form the pack tool reads; `level_evidence` says how each level was settled |
| `topics/` | 275 test topics; no passage is written yet |
| `grammar/` | `plan.json` (46 topics), `guides/`, `reviewed/` (1,863 checked exercises). `batches/`, `blind/` and `verdicts/` show how they were checked |
| `conjugation/` | `verbs.jsonl` (every form of 1,197 verbs), `sentences.jsonl` (414 exercises), `plan.json` (which verbs and tenses come at which level) |
| `dictionaries/` | the pack's verb table, made from `verbs.jsonl` |
| `senses/` | 1,500 meanings from the first round |

`wordlists/` is written from `lexicon/`; change a level in both or regenerate.

## Checks

```
python scripts/language_pack.py validate-lexicon fr
python scripts/language_pack.py validate-dict fr verb_conjugation
python scripts/language_pack.py validate-batch fr <slug>-01.jsonl --min-items 38
python scripts/french_conjugator.py --check
python -m pytest --noconftest tests/test_language_pack_script.py tests/test_french_conjugator.py
```

## Conjugation files

- `verbs.jsonl` lists persons in the order je, tu, il, nous, vous, ils; `-` means the form does not exist. `imperative` is tu, nous, vous. `past_historic_3` is il, ils. Reflexive verbs are stored without their pronoun.
- `sentences.jsonl`: `tense_shown: false` marks the mixed sets, where the learner works out the tense. `accept` holds other correct answers, such as a feminine participle after je.
- `form_drills` in `plan.json` name verbs and a tense; their answers come from `verbs.jsonl`. The app has no page for either kind yet.

## Sources and licences

There is no official French word list that is free to use. The official reference (Beacco and others, Didier) is under copyright and FLELex (UCLouvain) is CC BY-NC-SA 4.0, so neither was copied or used to set a level.

- The word lists, topics, exercises and verb forms were written for this pack.
- `zipf` values come from [wordfreq](https://github.com/rspeer/wordfreq) 3.1 by Robyn Speer; its data is CC BY-SA 4.0. If the app shows or ships these numbers, credit wordfreq.
- [Lexique 3.83](http://www.lexique.org) (CC BY-SA 4.0) and [verbecc](https://github.com/bretttolbert/verbecc) were used only to check genders and verb forms. None of their data is stored here.
