# Spanish pack, A1 to B2

Planned out to B2 on 27 December 2026. Follows the DELE (Instituto Cervantes); the same content serves the SIELE. Nothing here is in the database; the app serves none of it. No native speaker has read it.

| Folder | What it holds |
|---|---|
| `wordlists/` | `A1.tsv` to `B2.tsv`: the word lists to read or edit (7,765 words). `parked_C1.tsv`: 338 words judged too hard for B2 |
| `lexicon/` | the same words in the form the pack tool reads; `level_evidence` says how each level was settled |
| `topics/` | 275 test topics; no passage is written yet |
| `grammar/` | `plan.json` (54 topics), `guides/`, `reviewed/` (2,160 checked exercises). `batches/`, `blind/` and `verdicts/` show how they were checked |
| `conjugation/` | `verbs.jsonl` (every simple form of 1,370 verbs), `sentences.jsonl` (400 exercises), `plan.json` (which verbs and tenses come at which level) |
| `dictionaries/` | the verb table only, 1,361 verbs from `verbs.jsonl` |
| `senses/` | 1,500 meanings from the first round |

`wordlists/` is written from `lexicon/`; change a level in both or regenerate.

## Checks

```
python scripts/language_pack.py validate-lexicon es
python scripts/language_pack.py validate-dict es verb_conjugation
python scripts/language_pack.py validate-batch es data/language_packs/es/grammar/reviewed/<slug>-01.jsonl --min-items 38
python scripts/spanish_conjugator.py --check
python -m pytest --noconftest tests/test_language_pack_script.py tests/test_spanish_conjugator.py
```

`build es --check` lists all 54 topics as not built. That is on purpose: nothing goes into `static/data/grammar/` until the owner says to build.

## Conjugation files

- `verbs.jsonl` lists persons in the order yo, tú, él, nosotros, vosotros, ellos; usted and ustedes take the él and ellos forms, and `-` means the form does not exist. `imperative` is tú, usted, nosotros, vosotros, ustedes. A negative order is *no* plus the present subjunctive. Reflexive verbs are stored without their pronoun.
- `subjunctive_imperfect` is the -ra form; the exercises accept the -se twin (`accept`). Voseo is not covered.
- `sentences.jsonl`: `tense_shown: false` marks the mixed sets, where the learner works out the tense. The blank covers a reflexive pronoun (*me levanto*) and a pronoun joined to an order (*dime*).
- `form_drills` in `plan.json` name verbs and a tense; their answers come from `verbs.jsonl`. The app has no page for either kind yet.

## For whoever builds it

- Spelling follows the 2010 Ortografía: *guion*, *crio*, *solo* without an accent.
- The topic perfect-or-preterite teaches the usage of Spain (*hoy he comido*) and says so; much of Latin America says *hoy comí*.
- Three sentences appear in more than one topic; `build` keeps the first.

## Sources and licences

No Spanish word list by level is free to use. The Instituto Cervantes reserves all rights in the *Plan curricular*, Davies' *Frequency Dictionary of Spanish* is a commercial book, and ELELex (CEFRLex) is CC BY-NC-SA, so not for commercial use. None was copied or used to set a level.

- The word lists, topics, exercises and verb forms were written for this pack.
- `zipf` values come from [wordfreq](https://github.com/rspeer/wordfreq) 3.1 by Robyn Speer; its data is CC BY-SA 4.0. If the app shows or ships these numbers, credit wordfreq.
- A Wiktionary extract ([doozan/spanish_data](https://github.com/doozan/spanish_data), CC BY-SA) was used only to check genders, and conjugate-esp and [verbecc](https://github.com/bretttolbert/verbecc) only to check verb forms. None of their data is stored here.
