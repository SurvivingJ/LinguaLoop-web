---
title: "Scripts: Tests and topics"
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts: Tests and topics

Making topics and comprehension tests, building tests offline, and repairing what is attached to a test: sentences, embeddings, tiers, answer choices.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `run_test_generation_cli.py`

The everyday way to generate tests: takes pending topics from the queue for one language and spreads them over tiers 1-6 (or one `--tier`). Produces passage, questions, audio, reading aids and vocabulary links.

- **Writes:** WRITES BY DEFAULT: tests, questions, `production_queue`; audio to R2
- **Cost:** LLM + Azure speech
- **Options:** `--language {zh,en,ja} [--count COUNT] [--type {listening,reading}] [--tier 1-6] [--dry-run] [--start-index START_INDEX] [--delay DELAY] [--provider {openrouter,claude-cli,ollama}]`

```bash
python -m scripts.run_test_generation_cli --language zh --count 10 --dry-run
```

## `run_test_generation.py`

The same orchestrator with no choices to make: works through the queue using environment settings (`TEST_GEN_*`). Written as a cron entry point; nothing in this repo schedules it today. Use the CLI above by hand.

- **Writes:** WRITES BY DEFAULT: as above
- **Cost:** LLM + Azure speech
- **Options:** `[--dry-run]`

```bash
python -m scripts.run_test_generation --dry-run
```

## `write_test_explanations.py`

Writes the explanation shown under each question on the result screen (`questions.answer_explanation`, English), for questions that have none. Sonnet writes, code checks the length and that every quote is in the passage, and a second Sonnet call reviews against the passage. Questions whose stored answer the passage does not support are listed (`unsupported` in the run files) and not uploaded. Test generation does not write explanations: run this after a batch of new tests.

- **Writes:** `upload --apply` fills empty `questions.answer_explanation` only
- **Cost:** none (`claude -p`)
- **Options:** `{prepare,run,report,export,upload} --run-dir RUN_DIR [--file FILE] [--language {zh,en,ja,...}] [--workers 6] [--limit N] [--apply]`

```bash
python scripts/write_test_explanations.py prepare --run-dir RUN
python scripts/write_test_explanations.py run --run-dir RUN --workers 12
python scripts/write_test_explanations.py upload --run-dir RUN --apply
```

## `run_topic_generation.py`

Invents new topics (`TOPIC_DAILY_QUOTA`, default 5), checks they are not near-duplicates and queues them for tests. Cron entry point; nothing in this repo schedules it today.

- **Writes:** WRITES BY DEFAULT: `topics`, `production_queue`
- **Cost:** LLM + embeddings
- **Options:** `[--dry-run]`

```bash
python -m scripts.run_topic_generation --dry-run
```

## `run_topic_import.py`

Imports hand-written topics from a JSON file, with the same cultural and duplicate checks (each can be skipped). `--validate-only` checks just the file format.

- **Writes:** `topics`, `production_queue`
- **Cost:** LLM + embeddings unless skipped
- **Options:** `[--apply] [--dry-run] --file FILE [--category CATEGORY] [--lens LENS] [--skip-gatekeeper] [--skip-novelty] [--validate-only] [--verbose]`

```bash
python -m scripts.run_topic_import --file topics.json --apply
```

## `run_content_build.py`

Tests, word assets and ladder exercises in one resumable run. Ranks the new tests' words by how many tests use them and builds only the top `--max-senses`, after one canary word proves the path works.

- **Writes:** WRITES once confirmed (or with `--yes`): tests, `word_assets`, exercises; run state on disk
- **Cost:** LLM + Azure speech; hours for a large run
- **Options:** `[--language {en,ja,zh}] [--tests TESTS] [--test-type {listening,reading}] [--tier TIER] [--max-senses MAX_SENSES] [--sense-workers SENSE_WORKERS] [--canary-senses CANARY_SENSES] [--phases PHASES] [--resume RUN_ID] [--yes] [--provider {openrouter,claude-cli,ollama}]`

```bash
python scripts/run_content_build.py --language ja --tests 10 --max-senses 40
```

## `export_offline_tests.py`

Generates tests without touching the database: each finished test becomes a record in a compressed bundle. Can be split with `--shards` / `--shard`. Audio and word links wait for the upload.

- **Writes:** Local bundle only
- **Cost:** LLM (or the Claude subscription)
- **Options:** `--language {zh,en,ja} --out OUT [--count COUNT] [--tiers TIERS] [--type {listening,reading}] [--shards SHARDS] [--shard SHARD] [--workers WORKERS] [--exclude-bundle EXCLUDE_BUNDLE] [--content-language CONTENT_LANGUAGE] [--content-language-name CONTENT_LANGUAGE_NAME] [--native-name NATIVE_NAME] [--tts-voices TTS_VOICES] [--template-dir TEMPLATE_DIR] [--prose-note PROSE_NOTE] [--variant VARIANT] [--angle-offset ANGLE_OFFSET] [--assemble] [--provider {openrouter,claude-cli,ollama}]`

```bash
python -m scripts.export_offline_tests --language ja --out data/offline_tests/ja-x --count 20
```

## `upload_offline_tests.py`

Loads such a bundle through the live save path. Skips tests already present, topics that no longer exist and repeated passages. Check free database space before a large load.

- **Writes:** Tests, questions, vocabulary links; audio to R2
- **Cost:** Azure speech, LLM for new senses
- **Options:** `--bundle BUNDLE [--apply] [--limit LIMIT] [--tiers TIERS] [--min-elo MIN_ELO] [--max-elo MAX_ELO] [--near-elo NEAR_ELO] [--one-per-topic] [--provider {openrouter,claude-cli,ollama}]`

```bash
python -m scripts.upload_offline_tests --bundle data/offline_tests/ja-x --apply --limit 50
```

## `backfill_topic_tiers.py`

Gives a tier to topics that have none (`--stamp-tiers`) and queues existing topics at thin tiers (`--queue-tiers 3,5`). `--report` only counts. On 2026-12-22, 53 topics had no tier.

- **Writes:** `topics`, `production_queue`
- **Cost:** jev calls for stamping
- **Options:** `[--apply] [--dry-run] [--report] [--stamp-tiers] [--queue-tiers QUEUE_TIERS] [--limit LIMIT]`

```bash
python scripts/backfill_topic_tiers.py --stamp-tiers --apply
```

## `backfill_passage_embeddings.py`

Fills `tests.passage_embedding`, which the near-duplicate check depends on. Run after an upload made without an embedding key. On 2026-12-22, 246 active tests had none.

- **Writes:** `tests`
- **Cost:** Embeddings (cheap)
- **Options:** `[--language {1,2,3}] [--batch BATCH] [--apply]`

```bash
python scripts/backfill_passage_embeddings.py --apply
```

## `build_test_sentences.py`

Splits every active test into rows of `test_sentences`; unchanged tests are skipped. `--resegment` after a sentence-splitter change, `--repair-token-maps` to put back whitespace lost from word maps without losing the sentence references.

- **Writes:** `test_sentences`, `tests`; retires references of changed tests
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--test-id TEST_ID] [--repair-token-maps] [--resegment] [--fixture FIXTURE] [--out OUT]`

```bash
python scripts/build_test_sentences.py --apply
```

## `backfill_question_sense_ids.py`

Links each question to the words that appear in its text, choices or answer.

- **Writes:** `questions.sense_ids`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] --language {zh,en,ja} [--limit LIMIT] [--force]`

```bash
python scripts/backfill_question_sense_ids.py --language zh --apply
```

## `regenerate_long_answer_distractors.py`

Rewrites wrong choices when the right answer is obviously the longest (over 20% and 2 characters longer). Saves the originals to a JSONL file; `--restore` puts them back.

- **Writes:** `questions.choices`
- **Cost:** LLM, including the judge
- **Options:** `[--language LANGUAGE] [--samples SAMPLES] [--preview PREVIEW] [--apply] [--limit LIMIT] [--attempts ATTEMPTS] [--model MODEL] [--no-judge] [--out OUT] [--restore JSONL]`

```bash
python scripts/regenerate_long_answer_distractors.py --samples 10
```

## `retier_tests_with_jev.py`

Re-scores the reading tier of every active test. The first run only classifies and saves results; `--apply` writes the saved results.

- **Writes:** `tests` tier columns, through `apply_jev_retier`
- **Cost:** jev calls
- **Options:** `[--limit LIMIT] [--workers WORKERS] [--apply]`

```bash
python scripts/retier_tests_with_jev.py
```

## `rederive_tiers.py`

Recomputes tiers from the stored jev scores after a change to `SCORE_THRESHOLDS`. Makes no model calls.

- **Writes:** `tests` tier columns, through `apply_jev_retier`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] --lang {en,ja,zh}`

```bash
python scripts/rederive_tiers.py --lang ja
```

## `audit_test_questions.py`

Lists tests with repeated questions, or questions harder than their passage.

- **Writes:** Nothing (optional CSV)
- **Cost:** None
- **Options:** `[--language-id LANGUAGE_ID] [--csv CSV]`

```bash
python scripts/audit_test_questions.py --csv out.csv
```

## `audit_transcript_preambles.py`

Finds passages that begin with text meant for the prompt author ("Note: the prompt designates Level T2...") and strips it, along with the Dual Translation passages cut from them.

- **Writes:** `tests`, `dt_passage`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--language {zh,en,ja}]`

```bash
python scripts/audit_transcript_preambles.py --language ja
```
