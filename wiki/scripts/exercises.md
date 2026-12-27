---
title: "Scripts: Exercises"
type: overview
status: complete
last_updated: 2026-12-23
---

# Scripts: Exercises

Word assets and vocabulary-ladder exercises: building them with hosted models or in a Claude Code session, audio, explanations, measure words and counters, and the lookup files the exercises need. See also the skills batch-exercise-generation, batch-exercise-authoring and fat-seed-authoring.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `run_generation_batch.py`

The main hosted-model build: makes assets and renders exercises for the top N words of a language, in resumable chunks with a dollar `--ceiling`. With a ceiling, the whole run stops if it cannot read what it has spent; start it again to carry on, since finished words are skipped.

- **Writes:** WRITES BY DEFAULT: `word_assets`, exercises
- **Cost:** LLM, limited by `--ceiling`
- **Options:** `[--language {1,2,3}] [--all-languages] [--top TOP] [--chunk CHUNK] [--max-chunks MAX_CHUNKS] [--ceiling CEILING] [--workers WORKERS] [--dry-run] [--json]`

```bash
python -m scripts.run_generation_batch --language 1 --chunk 100 --dry-run
```

## `run_ladder_from_existing.py`

The same build for words already used by existing tests, most used first. Asks before starting unless `--yes`.

- **Writes:** WRITES once confirmed: `word_assets`, exercises
- **Cost:** LLM, about $0.024 and 5.5 min a word
- **Options:** `[--language {en,ja,zh}] [--max-senses MAX_SENSES] [--workers WORKERS] [--dry-run] [--resume RUN_ID] [--yes]`

```bash
python scripts/run_ladder_from_existing.py --language ja --max-senses 20 --dry-run
```

## `export_exercise_worklist.py`

Exports words without exercises together with the live prompts, for writing in a Claude Code session. `--stage core` first, then `--stage exercises`; `--format csv` starts a staged or fat-seed run.

- **Writes:** Local files
- **Cost:** None
- **Options:** `--language {zh,en,ja} [--stage {core,exercises}] [--format {json,csv}] [--include-typed] [--batch-size BATCH_SIZE] [--limit LIMIT] [--include-unreferenced] [--overwrite] [--regenerate-core] [--sense-ids SENSE_IDS] [--out-dir OUT_DIR]`

```bash
python scripts/export_exercise_worklist.py --language ja --stage core --limit 20
```

## `upload_exercises.py`

Checks and stores written assets through the production path, then renders. `--no-render` stores only.

- **Writes:** `word_assets`, exercises
- **Cost:** LLM judges while rendering
- **Options:** `[--apply] [--dry-run] --stage {core,exercises} --batch-file BATCH_FILE --answers-file ANSWERS_FILE [--skip-invalid] [--no-render] [--source-model SOURCE_MODEL]`

```bash
python scripts/upload_exercises.py --stage core --batch-file B.json --answers-file A.json --apply
```

## `render_existing_assets.py`

Renders exercises for words whose assets are stored but not rendered. Skips words that already have exercises.

- **Writes:** Exercises
- **Cost:** LLM judges
- **Options:** `[--apply] [--dry-run] --language {zh,en,ja} --sense-ids SENSE_IDS`

```bash
python scripts/render_existing_assets.py --language ja --sense-ids 1,2 --apply
```

## `fill_ladder_gaps.py`

Finds words that lack an exercise for a skill the ladder asks for, and makes only what is missing: from the stored assets, or, if a judge refused those, from new material on another sentence of the word. Existing exercises are not touched. Words with no stored assets are only reported. It also brings the levels in learners' ladder rows up to date, since writing a word's material can change its class.

- **Writes:** Exercises, `word_assets` and `user_word_ladder.active_levels`
- **Cost:** Generator and judges. `LLM_FORCE_PROVIDER=claude_cli` runs both through `claude -p`
- **Options:** `[--apply] [--dry-run] --sense-ids SENSE_IDS --attempts N --workers N`; without `--sense-ids`, every word on a learner's ladder

```bash
python scripts/fill_ladder_gaps.py
LLM_FORCE_PROVIDER=claude_cli python scripts/fill_ladder_gaps.py --apply
```

## `exercise_stage_runner.py`

Drives a staged authoring run: `prepare`, `collect`, `bridge`, `assemble`, `status`, `render`.

- **Writes:** Run folder; `render --apply` writes exercises
- **Cost:** Judges only in `render`
- **Options:** `{prepare,collect,bridge,assemble,status,render} ...`

```bash
python scripts/exercise_stage_runner.py status RUN
```

## `fat_seed_runner.py`

Drives a fat-seed run (one JSON document per word): `brief`, `plan`, `check`, `review-pack`, `assemble`, `status`.

- **Writes:** Run folder only; load with `upload_exercises`
- **Cost:** None
- **Options:** `{brief,plan,check,review-pack,assemble,status} ...`

```bash
python scripts/fat_seed_runner.py status RUN
```

## `backfill_exercise_audio.py`

Makes the missing audio for listening items, up to a nightly `--cap`. Safe to repeat: file names are fixed per word. Failures go to `generation_queue`.

- **Writes:** Exercises; audio to R2
- **Cost:** Azure speech
- **Options:** `[--apply] [--dry-run] --language {zh,en,ja,all} [--cap CAP] [--types [{phonetic_recognition,listening_flashcard} ...]] [--report-only]`

```bash
python scripts/backfill_exercise_audio.py --language ja --report-only
```

## `backfill_hant_mirrors.py`

Adds Traditional script to Chinese words and exercises (6,480 words had none on 2026-12-22), and corrects copies that no longer match. `--shard I/N` splits the exercises so parts can run side by side. Run `sweep_exercise_content.py` a day after a large run. How the conversion works: [[tasklist/fixes-2026-12-22.tasks]], TASK-1376.

- **Writes:** `dim_vocabulary`, exercise content
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--target {lemmas,exercises,all}] [--limit LIMIT] [--shard I/N] [--force]`

```bash
python scripts/backfill_hant_mirrors.py --target lemmas --apply
```

## `check_translation_questions.py`

Checks "pick the translation" questions and rewrites the unfair ones; never switches one off. The nightly job does 100 a night; use this for a backlog. `--report` keeps the text before and after. See [[features/translation-question-check]].

- **Writes:** exercise content, `exercises.tags`
- **Cost:** LLM, about three calls a question; none in dollars with `--provider claude_cli`
- **Options:** `[--apply] [--dry-run] [--limit LIMIT] [--language {zh,en,ja}] [--workers WORKERS] [--provider {openrouter,claude_cli}] [--retry-unrepaired] [--report REPORT]`

```bash
python scripts/check_translation_questions.py --limit 10 --provider claude_cli --report translation_check.jsonl
```

## `find_faulty_exercises.py`

Lists live exercises that their own text shows to be faulty: a "wrong" sentence whose note says it is fine, and Japanese word-form questions whose options are other words. Read the list before `--apply`: it matches wording.

- **Writes:** `exercises.is_active` (off), only with `--apply`
- **Cost:** None
- **Options:** `--language LANGUAGE [--keep ID ...] [--out FILE] [--apply] [--dry-run]`

```bash
python scripts/find_faulty_exercises.py --language ja
```

## `validate_collocates.py`

Checks each word's main collocate against frequency data and tags it; `--repair` asks the model once more for unattested ones.

- **Writes:** `word_assets`
- **Cost:** LLM with `--repair`
- **Options:** `[--apply] [--dry-run] --language {zh,en,ja,all} [--repair] [--limit LIMIT] [--only-untagged]`

```bash
python scripts/validate_collocates.py --language en
```

## `write_explanations_headless.py`

Writes, checks and uploads explanations with headless Claude (no hosted model API). Sonnet writes; Opus answers each exercise blind; Opus reviews the text, and reviews it again after each fix until nothing major is left. A word is uploaded only when all its exercises pass. Stages: `prepare`, `run` (resumable), `report`, `upload`. `hold.json` and `accept.json` in the run directory record a person's decisions.

- **Writes:** Local files; explanation files in Storage with `upload --apply`
- **Cost:** Claude subscription
- **Options:** `{prepare,run,report,upload} --run-dir RUN_DIR [--language {en,ja,zh}] [--on-ladder] [--sense-ids SENSE_IDS] [--workers WORKERS] [--limit LIMIT] [--apply]`

```bash
python scripts/write_explanations_headless.py prepare --run-dir data/exercise_explanations/run1 --language zh --on-ladder
```

## `prewrite_exercise_explanations.py`

Writes "why is this wrong" explanations ahead of time through the normal model route. Resumes by skipping files that exist; `--max-cost-usd` limits spend.

- **Writes:** Explanation files in Storage
- **Cost:** LLM
- **Options:** `[--apply] [--dry-run] [--language LANGUAGE] [--nl NL] [--types TYPES] [--model MODEL] [--fallback] [--no-fallback] [--concurrency CONCURRENCY] [--limit-senses LIMIT_SENSES] [--sense-ids SENSE_IDS] [--max-cost-usd MAX_COST_USD] [--max-consecutive-failures MAX_CONSECUTIVE_FAILURES] [--resume] [--report REPORT] [--verbose]`

```bash
python scripts/prewrite_exercise_explanations.py --language ja --limit-senses 5
```

## `prewrite_explanations_anthropic_batch.py`

The same job through the Anthropic Message Batches API at half price, billed to the `CLAUDE_API` key. Has `--family sentences` and `options`, and `--max-usd`.

- **Writes:** Explanation files in Storage
- **Cost:** Anthropic API
- **Options:** `[--language LANGUAGE] [--nl NL] [--family {options,sentences}] [--model {claude-haiku-5-5,claude-opus-5-5,claude-sonnet-5-5}] [--effort {low,medium,high}] [--limit-senses LIMIT_SENSES] [--sense-ids SENSE_IDS] [--max-usd MAX_USD] [--run-dir RUN_DIR] [--apply]`

```bash
python scripts/prewrite_explanations_anthropic_batch.py --language ja --limit-senses 5
```

## `sweep_exercise_content.py`

Deletes exercise files that no row points at. Run after bulk edits. Files under 24 hours old are kept.

- **Writes:** Deletes from Storage
- **Cost:** None
- **Options:** `--language {zh,en,ja,all} [--apply] [--grace-hours H] [--allow-empty-live-set] [--report PATH]`

```bash
python scripts/sweep_exercise_content.py --language all
```

## `backfill_word_asset_content.py`

Word-asset files in Storage. The move is finished (no inline content left), so today's uses are `--verify` and `--orphans` (files no row points at); `--restore` undoes the move. `--orphans` leaves files younger than an hour; run it when no upload is under way or waiting for its SQL.

- **Writes:** Storage; `word_assets`
- **Cost:** None
- **Options:** `[--apply] [--verify] [--restore] [--orphans] [--max-senses MAX_SENSES] [--after-sense AFTER_SENSE]`

```bash
python scripts/backfill_word_asset_content.py --orphans
```

## `build_classifier_dictionary.py`

Rebuilds the Chinese measure-word tables from the curated list plus approved additions. It deletes the curated rows, then inserts them, and not in one transaction: re-run if it is interrupted.

- **Writes:** `dim_classifiers` and pair tables
- **Cost:** None
- **Options:** `[--apply] [--dry-run]`

```bash
python scripts/build_classifier_dictionary.py
```

## `generate_classifier_curation.py`

Asks a model for nouns that take a given measure word and writes a file for a person to review.

- **Writes:** `data/classifier_curation/`
- **Cost:** LLM
- **Options:** `(--classifiers CLASSIFIERS | --underserved N | --smoke) [--classify] [--count COUNT] [--limit LIMIT]`

```bash
python scripts/generate_classifier_curation.py --underserved 10
```

## `merge_classifier_curation.py`

Merges the reviewed files into `approved_curation.json`, which the builder reads.

- **Writes:** Local file (written unless `--dry-run`)
- **Cost:** None
- **Options:** `[--dry-run]`

```bash
python scripts/merge_classifier_curation.py --dry-run
```

## `import_cedict_classifiers.py`

Adds measure words from the CC-CEDICT dictionary. Run after the builder.

- **Writes:** `dim_classifiers`, `dim_classifier_noun_pairs`
- **Cost:** None (downloads CC-CEDICT)
- **Options:** `[--apply] [--dry-run] [--limit LIMIT]`

```bash
python scripts/import_cedict_classifiers.py
```

## `cleanup_classifier_data.py`

Turns Traditional entries into Simplified and merges the duplicates. Run after another CC-CEDICT import.

- **Writes:** `dim_classifiers`, `dim_classifier_noun_pairs`
- **Cost:** None
- **Options:** `[--apply] [--dry-run]`

```bash
python scripts/cleanup_classifier_data.py
```

## `build_counter_dictionary.py`

Rebuilds the Japanese counter tables from the curated list plus approved additions.

- **Writes:** `dim_counters` and related tables
- **Cost:** None
- **Options:** `[--apply] [--dry-run]`

```bash
python scripts/build_counter_dictionary.py
```

## `generate_counter_curation.py`

Asks a model for nouns that take a given counter, for review. `--ceiling` limits spend, and also stops the run if the spend cannot be read; `--report` only counts.

- **Writes:** `data/counter_curation/`
- **Cost:** LLM
- **Options:** `[--counters COUNTERS | --underserved N | --smoke] [--classify] [--count COUNT] [--limit LIMIT] [--ceiling CEILING] [--report]`

```bash
python scripts/generate_counter_curation.py --report
```

## `merge_counter_curation.py`

Merges the reviewed files into `approved_curation.json`.

- **Writes:** Local file (written unless `--dry-run`)
- **Cost:** None
- **Options:** `[--dry-run]`

```bash
python scripts/merge_counter_curation.py --dry-run
```

## `import_character_components.py`

Loads which parts make up each character, used for look-alike wrong answers.

- **Writes:** `dim_character_components`
- **Cost:** None (downloads open data)
- **Options:** `[--apply] [--dry-run] [--max-depth MAX_DEPTH] [--max-component-share MAX_COMPONENT_SHARE]`

```bash
python scripts/import_character_components.py
```

## `build_character_components_file.py`

Copies that table to a file the app loads quickly. Run after the import and commit the file.

- **Writes:** `data/lexicon/character_components.json.gz`
- **Cost:** None
- **Options:** `[--out OUT] [--check] [--strict]`

```bash
python scripts/build_character_components_file.py --check
```

## `build_gloss_pool_files.py`

Copies the definition pools to files so the first page load after a restart is quick. Rebuild and commit after editing or deleting glosses in bulk, or adding many.

- **Writes:** `data/lexicon/gloss_pool_*.json.gz`
- **Cost:** None
- **Options:** `[--pairs PAIRS] [--check] [--strict]`

```bash
python scripts/build_gloss_pool_files.py --check
```

## `build_en_collocations.py`

Builds the English collocation list from a plain-text corpus. Needs the English spaCy model.

- **Writes:** `data/collocations/en_collocations.tsv`
- **Cost:** None
- **Options:** `[--corpus-dir CORPUS_DIR] [--download] [--download-dir DOWNLOAD_DIR] [--out OUT] [--min-frequency MIN_FREQUENCY] [--limit LIMIT] [--processes PROCESSES]`

```bash
python scripts/build_en_collocations.py --download
```

## `build_ja_mora_trie.py`

Builds the Japanese sound-alike lookup from JMdict. The built file is not in the repo.

- **Writes:** Local file
- **Cost:** None (downloads JMdict)
- **Options:** `[--limit LIMIT] [--force-download] [--out OUT]`

```bash
python scripts/build_ja_mora_trie.py
```

## `validate_ja_mora_trie.py`

Checks a built lookup against known good and bad neighbours. Exits 1 if it has not been built.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--trie TRIE]`

```bash
python scripts/validate_ja_mora_trie.py
```
