# Spanish pack, A1 to B2

Planned out to B2 on 27 December 2026; the words, exercises and tests for A1 and A2 were written on 28 to 30 December. Follows the DELE (Instituto Cervantes); the same content serves the SIELE. Nothing here is in the database; the app serves none of it. No native speaker has read it.

| Folder | What it holds |
|---|---|
| `wordlists/` | `A1.tsv` to `B2.tsv`: the word lists to read or edit (7,765 words). `parked_C1.tsv`: 338 words judged too hard for B2 |
| `lexicon/` | the same words in the form the pack tool reads; `level_evidence` says how each level was settled |
| `topics/` | 275 test topics. The 110 for A1 and A2 have their tests in `data/offline_tests/es-2026-12-30-a1-a2/` |
| `grammar/` | `plan.json` (54 topics), `guides/`, `reviewed/` (2,160 checked exercises). `batches/`, `blind/` and `verdicts/` show how they were checked |
| `conjugation/` | `verbs.jsonl` (every simple form of 1,370 verbs), `sentences.jsonl` (400 exercises), `plan.json` (which verbs and tenses come at which level) |
| `dictionaries/` | the verb table, 1,361 verbs from `verbs.jsonl`, and `noun_gender`, 1,021 A1 and A2 nouns with gender, article and plural |
| `senses/` | `a1_a2.json`: a meaning for all 2,071 A1 and A2 words. `final.json` and the `write_*` files: 1,500 meanings from the first round, all levels; `a1_a2.json` replaces them for A1 and A2 |
| `exercises/` | word exercises for A1 and A2: `sets.jsonl.xz`, what the app loads, and `source/`, the same content to read |
| `wiring/` | what the app needs before Spanish works, and the SQL for the language row (not applied) |

`wordlists/` is written from `lexicon/`; change a level in both or regenerate.

## A1 and A2: what is there

| | A1 | A2 | Total |
|---|---|---|---|
| Words with a meaning (Spanish and English, short and full) | 807 | 1,264 | 2,071 |
| of these new or rewritten here | 304 | 812 | 1,116 |
| Words with exercises | 728 | 1,237 | 1,965 |
| Tests | 50 | 60 | 110 |

Each exercise set has ten example sentences and two versions of the questions: hear the word (928 words with at least three that sound alike),
fill the gap, choose the form, find the good use, find the wrong sentence, synonym or opposite (686 questions) and choose the preposition
(179). The 106 words without a set are articles, pronouns, one-word prepositions, conjunctions and exclamations such as *ay*: they get a
meaning, and their use is taught in the grammar topics.

## A1 and A2: loading them

Nothing is written without `--apply`, every step can be run again, and nothing is ever overwritten. Run from the repository root with the app's
packages and its usual Supabase settings.

1. **Language row.** Review and apply `wiring/pending_language.sql` (inactive; learners see nothing).
2. `python scripts/apply_es_pack.py check`: 1,965 sets, 0 errors. Needs no keys.
3. **Meanings.** `python scripts/apply_es_pack.py meanings`, then with `--apply`: 2,010 words, 2,071 meanings, 8,284 rows.
4. **Exercise content.** `python scripts/apply_es_pack.py exercises`, then `--level A1 --apply --limit 100`, look at the database size, and
   the rest: 13,755 rows. It reads every hundred sets back and stops at the first gap.
5. **Tests.** Follow `data/offline_tests/es-2026-12-30-a1-a2/README.md`: topics first, then the tests with their audio. This needs the
   Spanish word processor (step 3 of `wiring/tasks.md`).
6. **Before learners see exercises**, once the code in `wiring/tasks.md` is in: `python -m scripts.backfill_sense_embeddings --language 5 --apply` (add 5 to its list of languages);
   `python scripts/apply_es_pack.py judging --out /tmp/es_judging`, then `prepare`, `collect` and `render` with
   `scripts/exercise_stage_runner.py` as in `data/exercise_seeding/zh/hsk_exercises_2026-12-23/README.md`; then
   `scripts/backfill_exercise_audio.py` for the listening questions. Audio and embeddings cost a little money: ask the owner first.

### Size

The database held 383 MB on 30 December; the owner stops at 480. By that day's average row sizes, meanings add about 6 MB, exercise
content 7 to 13 MB, tests 4 to 5 MB, and the questions made from the exercises 8 to 17 MB: **about 25 to 40 MB, more than the plan's
20 MB**. That still fits, but not together with the waiting Chinese exercises (about 80 MB). Measure after the first hundred sets.

### Check and undo

```sql
select pg_size_pretty(pg_database_size(current_database())) as size,
  (select count(*) from dim_word_senses where source_ref = 'claude-code:es-pack v1') as meaning_rows,        -- 8284
  (select count(*) from word_assets where model_used = 'claude-code:es-exercise-pack v1') as content_rows;   -- 13755

-- undo, only while no exercise and no test uses the words
delete from word_assets where model_used = 'claude-code:es-exercise-pack v1';
delete from dim_word_senses where source_ref = 'claude-code:es-pack v1';
delete from dim_vocabulary v where v.language_id = 5
  and not exists (select 1 from dim_word_senses s where s.vocab_id = v.id);
```

### How it was checked

- One AI wrote, another checked. The checker first answered all 16,129 questions without the key: 321 answers differed. It then read every
  line with the key and made 1,484 changes (in the end 924 of the 1,965 sets differ from the first draft), mostly "wrong" sentences that a speaker could say (867) and second
  answers that fit (297). The 1,131 questions this changed were solved once more by another reader: 38 differed, 50 lines were changed.
- A script checked every set: sentences use words up to A2 (at most one harder word, in at most three of the ten), wrong options fit in gender,
  number and person, no question has two identical options. The app's own validators pass on all sets, and its own renderer built the
  listening, gap, form, good-use and wrong-sentence questions from every set that has them, with stand-ins for the database and the judges.
- Pronunciations are made by rule (Latin American *s* for *c* and *z*). They replace those of the first round, some of which were wrong
  (*carrera*, *cierre*, *original*).

### Known limits

- **No native speaker has read any of it.** The 50 lines changed in the last round were not solved again by anyone.
- One meaning per word and part of speech, as the word list gives it: *partido* is the political party, not the match, *tortilla* the omelette.
- The Spanish is meant to hold on both sides of the Atlantic, but some words of the list are regional (*coger*, *ordenador*, *piso*, *zumo*,
  *vosotros* forms); their meanings say so. *Coger* is rude in much of Latin America.
- Many wrong options are safe rather than tempting, and some questions (*Italian*, *Mexican*) need everyday knowledge.
- Definition questions pick their wrong options from the app's own words. Synonyms can meet there: *pronto* / *enseguida*, *famoso* /
  *conocido*, *a lo mejor* / *tal vez*, *maestro* / *profesor*.

## Checks

```
python scripts/language_pack.py validate-lexicon es
python scripts/language_pack.py validate-dict es verb_conjugation
python scripts/language_pack.py validate-dict es noun_gender
python scripts/language_pack.py validate-senses es data/language_packs/es/senses/a1_a2.json
python scripts/apply_es_pack.py check
python scripts/language_pack.py validate-batch es data/language_packs/es/grammar/reviewed/<slug>-01.jsonl --min-items 38
python scripts/spanish_conjugator.py --check
python -m pytest --noconftest tests/test_language_pack_script.py tests/test_spanish_conjugator.py tests/test_apply_es_pack.py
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
