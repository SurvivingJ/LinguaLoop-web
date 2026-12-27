# Italian pack, A1 to B2

Pilot of 28 November 2026, planned out to B2 on 27 December 2026. Follows the CILS (Università per Stranieri di Siena). Nothing here is in the database; the app serves none of it. No native speaker has read it.

| Folder | What it holds |
|---|---|
| `wordlists/` | `A1.tsv` to `B2.tsv`: the word lists to read or edit (7,179 words). `parked_C1.tsv`: 328 words judged too hard for B2 |
| `lexicon/` | the same words in the form the pack tool reads; `level_evidence` says how each level was settled |
| `topics/` | 275 test topics; no passage is written yet |
| `grammar/` | `plan.json` (51 topics), `guides/`, `reviewed/` (2,068 checked exercises, 151 of them from the pilot). `batches/`, `blind/` and `verdicts/` show how they were checked |
| `conjugation/` | `verbs.jsonl` (every form of 1,265 verbs), `sentences.jsonl` (393 exercises), `plan.json` (which verbs and tenses come at which level) |
| `dictionaries/` | the pilot's five tables; the verb table is extended to 1,248 verbs from `verbs.jsonl` |
| `senses/` | 1,550 meanings from the first round |

`wordlists/` is written from `lexicon/`; change a level in both or regenerate.

## Checks

```
python scripts/language_pack.py validate-lexicon it
python scripts/language_pack.py validate-dict it verb_conjugation
python scripts/language_pack.py validate-batch it data/language_packs/it/grammar/reviewed/<slug>-01.jsonl --min-items 38
python scripts/italian_conjugator.py --check
python -m pytest --noconftest tests/test_language_pack_script.py tests/test_italian_conjugator.py
```

`build it --check` lists 48 topics as not built. That is on purpose: `static/data/grammar/it/` keeps the three pilot topics until the owner says to build.

## Conjugation files

- `verbs.jsonl` lists persons in the order io, tu, lui, noi, voi, loro; `-` means the form does not exist. `imperative` is tu, Lei, noi, voi, Loro. `past_historic_io_lui_loro` is the passato remoto of those three persons. Reflexive verbs are stored without their pronoun.
- `sentences.jsonl`: `tense_shown: false` marks the mixed sets, where the learner works out the tense. `accept` holds other correct answers, such as a feminine participle after io.
- `form_drills` in `plan.json` name verbs and a tense; their answers come from `verbs.jsonl`. The app has no page for either kind yet.

## For whoever builds it

- A blank after an elided word keeps the space in the finished sentence (`L' aereo`), because the pack tool joins the pieces with a space. About 20 items. Close it when showing the sentence.
- Two sentences appear in two topics each; `build` keeps the first.

## Sources and licences

No Italian word list by level is free to use. The *Profilo della lingua italiana* (Spinelli and Parizzi) is a commercial book, the *Nuovo vocabolario di base* (De Mauro) has all rights reserved and the Kelly list is CC BY-NC-SA. None was copied or used to set a level.

- The word lists, topics, exercises and verb forms were written for this pack.
- `zipf` values come from [wordfreq](https://github.com/rspeer/wordfreq) 3.1 by Robyn Speer; its data is CC BY-SA 4.0. If the app shows or ships these numbers, credit wordfreq.
- Morph-it! (CC BY-SA 2.0 / LGPL) and [verbecc](https://github.com/bretttolbert/verbecc) were used only to check genders and verb forms. None of their data is stored here.
