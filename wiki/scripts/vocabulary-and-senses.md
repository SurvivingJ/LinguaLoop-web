---
title: "Scripts: Vocabulary and senses"
type: overview
status: complete
last_updated: 2026-12-23
---

# Scripts: Vocabulary and senses

The dictionary: words, two-level definitions, glosses in other languages, embeddings, readings, and the links between a test and its words. The in-session workflows are driven by the skills batch-sense-generation, cross-language-glosses, test-sense-linking and word-upload-queue.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `load_vocab_list.py`

Creates dictionary rows for a word list (a JLPT level, say) through the shared word writer. Run it before writing senses for words we do not have.

- **Writes:** `dim_vocabulary`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] --input INPUT --language {en,ja,zh} [--out OUT]`

```bash
python scripts/load_vocab_list.py --input words.json --language ja --apply
```

## `apply_es_pack.py`

Loads the Spanish A1 and A2 words (`data/language_packs/es/`, whose README has the full order). `check` runs the app's validators on all 1,965 exercise sets and needs no keys; `status` counts; `meanings` creates the words and their Spanish and English meanings; `exercises` stores the exercise content of live meanings that have none; `judging` lists stored sets as run folders for `exercise_stage_runner.py`. It stops until `dim_languages` has a Spanish row, never overwrites and can be run again after a stop.

- **Writes:** `dim_vocabulary` and `dim_word_senses` (`meanings --apply`); `word_assets` and empty class, IPA and word-form fields (`exercises --apply`); local files (`judging`)
- **Cost:** None
- **Options:** `{check,status,meanings,exercises,judging} [--apply] [--dry-run] [--level {A1,A2}] [--limit LIMIT] [--out OUT] [--batch-size BATCH_SIZE]`

```bash
python scripts/apply_es_pack.py check
```

## `apply_ja_jlpt_pack.py`

Applies the Japanese JLPT gap pack (`data/exercise_seeding/ja/jlpt_gaps_2026-12-23/`), whose README has the full order. `status` counts, `meanings` creates the missing words and definitions, `exercises` writes upload batches with live sense ids for `upload_exercises.py`. It only adds rows and can be run again after a stop.

- **Writes:** `dim_vocabulary`, `dim_word_senses` (`meanings --apply`); local files (`exercises`)
- **Cost:** None
- **Options:** `{status,meanings,exercises} [--apply] [--dry-run] [--out OUT] [--batch-size BATCH_SIZE]`

```bash
python scripts/apply_ja_jlpt_pack.py meanings
```

## `apply_zh_hsk_exercises.py`

Applies the Chinese HSK exercise pack (`data/exercise_seeding/zh/hsk_exercises_2026-12-23/`), whose README has the full order. `status` counts, `write` stores the sets of live meanings that have no exercise content, `judging` lists the stored sets as run folders for `exercise_stage_runner.py`. It never overwrites and can be run again after a stop. `--pack work` does the same for the words for work (data analyst, economics, finance) in `data/exercise_seeding/zh/work_words_2026-12-25/`; their meanings are in `data/sense_seeding/zh_work/`. `--pack news` does the same for the words of the economics, finance and data tests (`data/exercise_seeding/zh/news_words_2026-12-25/`, meanings in `data/sense_seeding/zh_news/`). The default is `--pack hsk`.

- **Writes:** `word_assets`; empty `semantic_class`, IPA and word-form fields of `dim_vocabulary` and `dim_word_senses` (`write --apply`); local files (`judging`)
- **Cost:** None
- **Options:** `{status,write,judging} [--apply] [--dry-run] [--level {1,2,3,4,5,6,7-9}] [--limit LIMIT] [--out OUT] [--batch-size BATCH_SIZE]`

```bash
python scripts/apply_zh_hsk_exercises.py write --level 1
```

## `export_sense_seed_worklist.py`

Step 1 of batch-sense-generation: writes batches of words with no simple definition, for Claude Code to define.

- **Writes:** Local files
- **Cost:** None
- **Options:** `--language {zh,en,ja} [--batch-size BATCH_SIZE] [--limit LIMIT] [--vocab-ids VOCAB_IDS] [--out-dir OUT_DIR]`

```bash
python scripts/export_sense_seed_worklist.py --language ja --limit 200
```

## `upload_senses.py`

Step 3 of batch-sense-generation: checks and stores the written definitions. Hand-written senses are never overwritten.

- **Writes:** `dim_word_senses`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] --batch-file BATCH_FILE --senses-file SENSES_FILE [--skip-invalid] [--source-model SOURCE_MODEL]`

```bash
python scripts/upload_senses.py --batch-file B.json --senses-file S.json --apply
```

## `backfill_senses.py`

The hosted-model alternative to the two steps above: writes both definition levels for every word lacking them. Resumable.

- **Writes:** `dim_word_senses`
- **Cost:** LLM, one call per word; or the Claude subscription
- **Options:** `[--apply] [--dry-run] --language LANGUAGE [--model MODEL] [--limit LIMIT] [--concurrency CONCURRENCY] [--delay DELAY] [--batch-size BATCH_SIZE] [--provider {openrouter,claude-cli,ollama}]`

```bash
python scripts/backfill_senses.py --language ja --limit 100
```

## `export_gloss_worklist.py`

Step 1 of cross-language-glosses: senses with no definition yet in the learner's language.

- **Writes:** Local files
- **Cost:** None
- **Options:** `--source-language {zh,en,ja} --target-languages TARGET_LANGUAGES [--overwrite] [--batch-size BATCH_SIZE] [--limit LIMIT] [--vocab-ids VOCAB_IDS] [--out-dir OUT_DIR]`

```bash
python scripts/export_gloss_worklist.py --source-language ja --target-languages en
```

## `upload_glosses.py`

Step 3 of cross-language-glosses: stores the glosses as extra rows; the source sense is untouched. Re-embed afterwards.

- **Writes:** `dim_word_senses`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] --batch-file BATCH_FILE --glosses-file GLOSSES_FILE [--skip-invalid] [--source-model SOURCE_MODEL]`

```bash
python scripts/upload_glosses.py --batch-file B.json --glosses-file G.json --apply
```

## `backfill_sense_embeddings.py`

Embeds "word: definition" for senses without an embedding. Run after any sense or gloss upload: distractor picking ignores senses that have none.

- **Writes:** `dim_word_senses.embedding`
- **Cost:** Embeddings (cheap)
- **Options:** `[--apply] [--dry-run] [--language {1,2,3}] [--all-languages] [--batch BATCH] [--limit LIMIT] [--force]`

```bash
python -m scripts.backfill_sense_embeddings --all-languages --apply
```

## `backfill_pronunciations.py`

Fills empty pronunciations (pinyin, kana) using the helper that new rows already use. Unreadable words (Latin letters) stay empty.

- **Writes:** `dim_word_senses.pronunciation`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] --language {cn,en,ja,jp,zh} [--limit LIMIT] [--force]`

```bash
python scripts/backfill_pronunciations.py --language ja --apply
```

## `backfill_vocab_reading.py`

Fills `reading` for Japanese words that have none (179 on 2026-12-22). The homophone lookup needs it.

- **Writes:** `dim_vocabulary.reading`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--limit LIMIT] [--batch-size BATCH_SIZE]`

```bash
python scripts/backfill_vocab_reading.py --apply
```

## `backfill_zipf_scores.py`

Fills word frequency (148 words had none on 2026-12-22).

- **Writes:** `dim_vocabulary.frequency_rank`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] (--language {zh,en,ja} | --all) [--limit LIMIT] [--batch-size BATCH_SIZE]`

```bash
python scripts/backfill_zipf_scores.py --all --apply
```

## `backfill_semantic_class.py`

Sorts words into the six classes that decide which ladder levels a word gets (11,833 words had none on 2026-12-22).

- **Writes:** `dim_vocabulary.semantic_class`
- **Cost:** LLM, about 50 words a call
- **Options:** `[--apply] [--dry-run] --language {all,cn,en,ja,jp,zh} [--limit LIMIT] [--batch-size BATCH_SIZE] [--force] [--conf-threshold CONF_THRESHOLD] [--emit-sample EMIT_SAMPLE] [--sample-out SAMPLE_OUT]`

```bash
python scripts/backfill_semantic_class.py --language zh --limit 500
```

## `build_word_lists.py`

Builds the HSK / JLPT level lists behind "My vocabulary". Run again when the dictionary has grown. Its write flag is `--upload`, not `--apply`.

- **Writes:** Word-list files in Storage
- **Cost:** None
- **Options:** `--list {hsk30_2025,jlpt_waller} --source SOURCE [--upload]`

```bash
python scripts/build_word_lists.py --list jlpt_waller --source wiki/demos/knowledge-report-goal-path.html
```

## `validate_sense_languages.py`

Finds definitions or examples written in the wrong language; `--fix --apply` rewrites them.

- **Writes:** `dim_word_senses`
- **Cost:** LLM with `--fix`
- **Options:** `[--apply] [--dry-run] --language {zh,en,ja} [--limit LIMIT] [--fix]`

```bash
python scripts/validate_sense_languages.py --language zh
```

## `screen_sense_definition_mismatch.py`

Finds senses whose definition does not define the word (`hand` defined as "closely connected") and keeps them out of vocabulary placement.

- **Writes:** `calibration_anchor_blocklist`; report file
- **Cost:** LLM
- **Options:** `[--apply] [--dry-run] --language {1,2,3} [--limit LIMIT] [--batch BATCH] [--out OUT] [--tokenizer-artifacts]`

```bash
python scripts/screen_sense_definition_mismatch.py --language 2 --limit 200
```

## `audit_ja_variant_duplicates.py`

Lists Japanese words stored twice under different spellings (売り上げ / 売上).

- **Writes:** Report file only
- **Cost:** None
- **Options:** `[--out OUT]`

```bash
python scripts/audit_ja_variant_duplicates.py --out out.json
```

## `audit_kana_fragments.py`

Lists kana-only Japanese rows that look like pieces of a longer word. Never changes a row.

- **Writes:** Nothing
- **Cost:** LLM judge
- **Options:** `[--limit LIMIT]`

```bash
python scripts/audit_kana_fragments.py --limit 50
```

## `export_tests_missing_senses.py`

Step 1 of test-sense-linking: a CSV of tests whose words are not linked.

- **Writes:** Local CSV
- **Cost:** None
- **Options:** `[--language {zh,en,ja}] [--output OUTPUT] [--include-inactive] [--limit LIMIT]`

```bash
python scripts/export_tests_missing_senses.py --language ja
```

## `sense_candidates.py`

Step 2: for the terms taken from one passage, shows which words and senses already exist.

- **Writes:** Local file
- **Cost:** None
- **Options:** `--test-id TEST_ID [--terms-file TERMS_FILE] [--terms-stdin] [--output OUTPUT]`

```bash
python scripts/sense_candidates.py --test-id ID --terms-file T.json
```

## `upload_test_senses.py`

Step 4: creates missing words and senses and links the test. `--from-token-map` rebuilds the link from an existing word map.

- **Writes:** `dim_vocabulary`, `dim_word_senses`, `tests`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--decisions-file DECISIONS_FILE] [--from-token-map] [--test-id TEST_ID] [--language {zh,en,ja}] [--force] [--skip-invalid] [--source-model SOURCE_MODEL]`

```bash
python scripts/upload_test_senses.py --decisions-file D.json --apply
```

## `sense_linking_common.py`

Shared code for the linking steps and the word-map scripts. Not run by itself.


## `backfill_vocab.py`

Extracts, defines and links the words of tests that have none, in one hosted-model pass. Use the skill when a person or Claude Code should choose the senses.

- **Writes:** `dim_vocabulary`, `dim_word_senses`, `tests`
- **Cost:** LLM
- **Options:** `[--apply] [--dry-run] --language {zh,en,ja} [--limit LIMIT] [--delay DELAY] [--select-senses] [--provider {openrouter,claude-cli,ollama}]`

```bash
python scripts/backfill_vocab.py --language zh --limit 10
```

## `backfill_token_maps.py`

Builds the word map (what makes words clickable) for linked tests that lack one. `--create-missing` also adds unknown words.

- **Writes:** `tests.vocab_token_map`; dictionary rows with `--create-missing`
- **Cost:** LLM only with `--create-missing`
- **Options:** `[--apply] [--dry-run] --language {zh,en,ja} [--limit LIMIT] [--force] [--create-missing]`

```bash
python scripts/backfill_token_maps.py --language ja --apply
```

## `rebuild_token_maps.py`

Repairs word maps that point at deleted senses. Refuses a rebuild that would change the text or lose links (`--allow-loss` overrides).

- **Writes:** `tests.vocab_token_map`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--language {zh,en,ja}] [--test-id TEST_ID] [--all] [--allow-loss]`

```bash
python scripts/rebuild_token_maps.py --language ja
```

## `relink_deferred_vocab.py`

Attaches words that generation postponed (`TEST_GEN_INLINE_ENRICHMENT_CAP`) once they have senses. Run after a sense backfill.

- **Writes:** `tests`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--language LANGUAGE] [--limit LIMIT]`

```bash
python scripts/relink_deferred_vocab.py --language zh --apply
```

## `word_upload_queue.py`

The operator's side of learners' uploaded words: `status`, `list`, `advance`, `export`, `requeue`, `fail`. `export` writes the worklists for the next missing stage and a `plan.md` saying what to run.

- **Writes:** `word_upload_queue`, watchlist rows; local worklists
- **Cost:** None
- **Options:** `{status,list,advance,export,requeue,fail} ...`

```bash
python scripts/word_upload_queue.py status
```

## `build_ja_usual_spelling.py`

Builds the list of Japanese headwords shown in another spelling (為る as する), from JMdict and word frequencies ([[decisions/ADR-092-japanese-usual-spelling-on-screen]]). Needs the `jamdict.db` file of the PyPI package `jamdict-data`, which the app does not install. Prints what changes among our own words: read it before committing.

- **Writes:** `data/lexicon/ja_usual_spelling.tsv`
- **Cost:** None
- **Options:** `--jamdict-db PATH [--apply] [--dry-run]`

```bash
python scripts/build_ja_usual_spelling.py --jamdict-db /path/to/jamdict.db
```

## `fill_flashcard_audio.py`

Copies the address of a word's recording to flashcards that have none. Records nothing. Run it once for the cards made before 2026-12-26, and after `backfill_exercise_audio.py` records more words.

- **Writes:** `user_flashcards.audio_url`, only where it is empty
- **Cost:** None
- **Options:** `[--apply] [--dry-run]`

```bash
python scripts/fill_flashcard_audio.py
```
