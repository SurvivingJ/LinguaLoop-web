---
title: Offline test bundles — Technical Specification
type: feature-tech
status: complete
prose_page: offline-test-bundles.md
last_updated: 2026-12-25
dependencies:
  - "services/test_generation/orchestrator.py (_generate_test, _export_record, _persist_test, persist_exported_test)"
  - "scripts/export_offline_tests.py"
  - "scripts/upload_offline_tests.py"
  - "services/llm_service.py (forced_provider, db_call_logging_enabled)"
  - "tables: tests, questions, test_skill_ratings, generation_review_queue, production_queue (read), topics (read)"
breaking_change_risk: low
---

# Offline test bundles — Technical Specification

## Architecture Overview

```
export_offline_tests --shard k  (×N processes, each a BatchModeThreadPoolExecutor of --workers)
   └─ TestGenerationOrchestrator._generate_test(dry_run=True,
         prose_extra_instruction=<angle>, export_sink=list.append)
         translate → prose → tier → dedup (read) → title → questions+judges → validator
         → _export_record(...)  (furigana + pitch computed here)
   └─ <out>/shards/shard_k.jsonl   (append; resumable by slot_key)
export_offline_tests --assemble
   └─ <out>/tests.jsonl.xz  +  <out>/manifest.json        ← committed
upload_offline_tests --bundle <out> [--apply]
   └─ skip checks → optional embedding + near-dup → persist_exported_test(record)
         └─ _persist_test: audio → insert_test → questions → review queue
            → skill ratings → script payloads → _generate_vocabulary
```

A live run calls `_persist_test` with the same record built by `_export_record`, so the
live save path and the upload path are the same code.

## Environment for a Claude-only, database-silent run

| Variable | Value | Effect |
|---|---|---|
| `--provider claude-cli` | flag | process default provider; concurrency capped by `scripts/provider_arg.py` |
| `LLM_FORCE_PROVIDER` | `claude_cli` | overrides providers pinned by callers (judges pin `openrouter`); entailment judge uses its LLM backend; `call_jev` raises `JevError`; `tier_classifier.classify_passage` asks Claude; `ProseWriter.client` (phrase detection) is the forced client |
| `LLM_CALLS_DB_LOGGING` | `0` | no `llm_calls` rows (calls or judge verdicts) and no `generation_stage_timings` rows; `logs/llm_usage/*.csv` still written |
| `OPENROUTER_API_KEY` | dummy value | belt and braces: a path that still reaches OpenRouter fails with 401 instead of spending |
| `OPENAI_API_KEY` | unset or dummy | only the near-duplicate embedding uses it; without a working key dedup degrades to exact-hash only (`dedup.py`). Since 2026-11-27 `TestGenConfig.validate` no longer requires it, nor `OPENROUTER_API_KEY` under `LLM_FORCE_PROVIDER=claude_cli` |

Database reads still happen (topics, prompt templates, tier configs, question distributions,
exact-hash dedup against `tests`). Verified on the 4-slot pilot: row counts of `llm_calls`,
`tests`, `questions`, `generation_stage_timings`, `dim_word_senses`, `generation_review_queue`
unchanged.

## Slot plan (`build_slots`)
- Topics: every `production_queue` topic of the language, any status, ordered by number of
  live tests in that language (ascending), then by queue row age (`queue_topic_ids`).
- Topic *i* takes the tiers rotated by *i*; slots are ranked `(round, topic)` so every topic
  gets one tier before any gets a second. For ja on 2026-11-27: 165 topics × tiers 1–4,
  500 slots = 125 per tier, every topic used 3 times (5 topics 4 times).
- Angle: `ANGLES[(topic_index + tier) % 8]`, appended to the prose prompt through
  `generate_prose(extra_instruction=...)`. The dedup retry keeps the angle and adds the nudge.
- Shard *k* of *N* takes slots with `index % N == k`.
- `--prose-note TEXT` is appended to every prose prompt (after the angle), e.g. a target exam level.
- A later bundle over the same topics: `--exclude-bundle DIR` (repeatable) skips slot keys and
  passage hashes of earlier bundles; `--angle-offset K` shifts the angle rotation; `--variant N`
  makes keys `<topic>:T<tier>:vN` for (topic, tier) pairs already used. With 165 ja topics and
  tiers 1–6 there are only 990 (topic, tier) pairs, so a third ja bundle needs variants or new topics.
- Slug: the generated slug plus `-<first 8 hex of test_id>`. Without it, two slots of one topic
  at the same difficulty in the same second produce the same slug (seen in the pilot).

## Content-language overlay (a language the app does not have yet)
`--content-language it --content-language-name Italian --native-name Italiano --tts-voices it-IT-ElsaNeural,it-IT-DiegoNeural --template-dir <bundle>/prompts --language en`
runs on English's `LanguageConfig` (id 2, question mix, the language-neutral judge templates
`test_answer_entailment` / `test_distractor_plausibility`, English queue topics) with the content
language's code, name and voices (`dataclasses.replace`). `--template-dir` loads `<task_name>.txt`
files into `TestGenDatabaseClient.template_overrides`, which `get_prompt_template` returns ahead
of `prompt_templates` rows. For Italian: `prose_generation` (tiers mapped to CEFR A1–C2 with
Italian grammar per tier) and the six `question_*` templates (English text plus an Italian-output
header; Italian idiom few-shots for `vocabulary_context`). `title_generation` and topic
translation are already language-parametrised. The Claude tier rating uses the English tier
descriptions for a language with none and says which language the passage is in;
`difficulty_scorer` maps `it` to wordfreq Italian.

Records carry `language_code='it'`, `language_id: null`, `base_language_code: 'en'`;
`persist_exported_test` takes the id from `dim_languages` and raises until the language exists.
**Before uploading an Italian bundle:** add the `dim_languages` row (with `tts_voice_ids`), the
Italian `prompt_templates` rows (seed them from `prompts/`), an `it` entry in the language maps
(`tier_classifier.LANG_IDS`, `categorical_maps` tier names, `LANG_CODE` maps, the vocabulary
processor for `services/vocabulary`), and the front-end language list. Vocabulary linking at
upload needs an Italian vocabulary processor; without one it is the step that fails.

## Record format (`EXPORT_RECORD_VERSION = 1`)
One JSON object per line, keys sorted, UTF-8, xz preset 9:

`record_version, test_id, slug, language_id, language_code, language_name, topic_id,
topic_concept_english, category_name, target_tier_id, tier_id, legacy_difficulty,
transcript, title, initial_elo, seeded_elo, age_tier_score, age_tier_confidence,
age_tier_probabilities, age_tier_model, age_tier_calibration, passage_hash,
generation_model, test_type, voice, tts_speed, prose_extra_instruction, questions[],
pinyin_payload, pitch_payload, furigana_payload, created_at, slot_key, slot_angle`

`questions[]` holds the validator-accepted, judge-passed questions in mix order: `question,
choices, answer, correct_answer_index, type_code, distractor_types, _judge_flags` (choices
already shuffled). `persist_exported_test` refuses any other `record_version`.

`manifest.json`: `format, record_version, language, built_at, tests, questions, topics,
assigned_tiers, seeded_elo{min,median,max}, generation_models, failed_slots, file, sha256,
uncompressed_bytes, compressed_bytes, not_included`.

## API / RPC Surface

### `TestGenerationOrchestrator.persist_exported_test(record: dict, *, passage_embedding=None) -> None`
- **Purpose:** save one bundle record through the live save path.
- **Errors:** `ValueError` for an unknown `record_version` or language; anything the save
  path raises (audio, insert) propagates.
- **Side effects:** R2 upload (listening), rows in `tests`, `questions`,
  `generation_review_queue` (judge-flagged questions), `test_skill_ratings`; vocabulary
  extraction and sense creation (LLM calls).

### `scripts/upload_offline_tests.py --bundle DIR [--apply] [--limit N] [--tiers 2,3] [--min-elo E] [--max-elo E] [--provider ...]`
- Dry run by default. Skips: id already in `tests`; topic missing; same `passage_hash` on the
  same topic. With a working `OPENAI_API_KEY` it embeds the passage, stores it and applies
  the live near-dup threshold. Exit 1 if any record failed.

## Key Architectural Decisions
1. **Decision:** bundle text only; audio and vocabulary at upload. See [[decisions/ADR-071-claude-only-offline-test-generation]].
2. **Decision:** one shared `_persist_test` for live and upload.
   - **Rationale:** a second save path would drift (payloads, review queue, ratings).
   - **Alternatives rejected:** an upload script with its own inserts.
3. **Decision:** vary passages with an angle per slot, not a seed.
   - **Rationale:** `claude -p` ignores temperature and seed; the same prompt returns the same passage.

## Security Considerations
The bundle holds generated content only: no user data, no keys. The upload uses the service
role, like every generation script.

## Testing Strategy
`tests/test_offline_test_bundle.py`: slot plan (broad before deep, tier balance, shard
partition), assembly (dedup by slot and passage hash, manifest, xz round trip), upload
selection, record → `_persist_test` field mapping, record-version guard,
`LLM_CALLS_DB_LOGGING=false` skipping the DB but not the CSV. `tests/test_force_provider_claude_cli.py`
covers `LLM_FORCE_PROVIDER`.

## Bundles

| Bundle | Built | Tests | Notes |
|---|---|---|---|
| `data/offline_tests/ja-2026-11-27/` | 2026-11-27 | 506 (2,419 questions, 165 topics) | ja listening; target tiers 1–4 (125 + 6 extra slots); assigned T1 44 / T2 163 / T3 63 / T4 161 / T5 65 / T6 10; seeded ELO 1054–1664, median 1339 (by target tier 1246 / 1291 / 1372 / 1442); 294 within 1190–1390; answer positions 592 / 619 / 606 / 602; 0.9 MB xz (19.7 MB raw); every call headless Claude, no DB rows written; not uploaded |
| `data/offline_tests/zh-2026-11-27/` | 2026-11-27 | 500 (2,488 questions, 324 topics) | zh listening; target tiers 1–6; assigned T1 22 / T2 132 / T3 63 / T4 127 / T5 95 / T6 61; seeded ELO 1051–1804, median 1430 (by target tier 1248 / 1287 / 1383 / 1472 / 1544 / 1641); mean passage 70–436 chars by tier; 0.87 MB xz; headless Claude only, no DB rows; not uploaded |
| `data/offline_tests/ja-2026-11-27b/` | 2026-11-27 | 503 (2,397 questions, 165 topics) | ja listening; target tiers 1–6 over the (topic, tier) pairs the first ja bundle did not use (`--exclude-bundle`, `--angle-offset 3`), plus 19 `:v2` variant slots (`--variant 2 --angle-offset 5`); so it leans hard: assigned T5 207 / T6 113; seeded ELO 1122–1755, median 1460; no passage, hash, slot or id shared with the first bundle; 1.5 MB xz; not uploaded |
| `data/offline_tests/zh-2026-11-28-hsk79/` | 2026-11-28 | 250 (1,247 questions, 224 topics) | zh listening aimed at HSK 7–9: target tiers 5–6 (125 each) with `--prose-note` asking for formal written Chinese, vocabulary beyond HSK 6, 成语 and complex clauses; assigned T5 75 / T6 175; seeded ELO 1514–1797, median 1657; passages 265–592 chars (median 390); no passage, hash or slot shared with `zh-2026-11-27`; 0.74 MB xz; not uploaded |
| `data/offline_tests/zh-2026-11-28-hsk79b/` | 2026-11-28 | 250 (1,245 questions, 250 topics) | second zh HSK 7–9 set: tiers 5–6, same `--prose-note`, `:v2` variant slots (`--variant 2 --angle-offset 4`), excluding both earlier zh bundles; assigned T5 71 / T6 179; seeded ELO 1512–1827, median 1660; no passage, hash or id shared with earlier zh bundles; 0.73 MB xz; not uploaded |
| `data/offline_tests/ja-2026-11-28-n2n1/` | 2026-11-28 | 251 (1,193 questions, 165 topics) | ja aimed at JLPT N2–N1: tiers 4–6, `--prose-note` asking for newspaper/essay register, kanji beyond N3 and N2/N1 grammar (～にもかかわらず, ～に伴い, ～をめぐって …), `:v3` variant slots (`--variant 3 --angle-offset 6`) excluding both earlier ja bundles; assigned T4 14 / T5 132 / T6 105; seeded ELO 1358–1727, median 1525; 214/251 passages use at least one of ten listed N2/N1 patterns; 0.91 MB xz; not uploaded |
| `data/offline_tests/it-2026-11-28/` | 2026-11-28 | 250 (1,225 questions, 166 topics) | **Italian, a language the app does not have yet** (see “Content-language overlay”): tiers 1–6; assigned T1 27 / T2 64 / T3 25 / T4 44 / T5 52 / T6 38; seeded ELO 1028–1681, median 1357 (by target tier 1120 → 1573); passages 56–339 words median by tier; `language_id` null; voices it-IT-ElsaNeural / it-IT-DiegoNeural; prompts in `prompts/`; 0.26 MB xz; **not uploadable until Italian is added to the app** |
| `data/offline_tests/zh-2026-12-25-news/` | 2026-12-25 | 100 (500 questions, 100 topics) | zh listening, authored directly as news reports (59) and editorials (41) on economics 36 / finance 34 / data 30, not made with `export_offline_tests.py`; T4 20 / T5 45 / T6 35; mean passage 419 / 491 / 735 characters; new topics, so its `topics.sql` must run before even the dry run; seeded ELO null until `retier_tests_with_jev.py`; upload steps in its README; not uploaded |
