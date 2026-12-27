---
title: "Scripts: Vocabulary calibration and placement"
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts: Vocabulary calibration and placement

The pool of words used to estimate vocabulary size, its cached wrong answers, and the checks to run after changing the SQL behind it.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `build_calibration_distractor_cache.py`

Refills the cached wrong answers, one language pair at a time (much faster than mixing them). Run after definitions, embeddings or senses change, with `--refresh-pool` first. `--coverage` only reports. When the rule that picks the wrong answers changed, `--rebuild-before TIME` also replaces the answers cached before that time, in place; give the same time again to continue after an interruption (needs `migrations/calibration_distractors_not_also_correct.sql`).

- **Writes:** `calibration_distractor_cache`, `calibration_anchor_pool`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--coverage] [--refresh-pool] [--word-language WORD_LANGUAGE] [--definition-language DEFINITION_LANGUAGE] [--mode {definition,pronunciation}] [--batch BATCH] [--rebuild-before TIME]`

```bash
python scripts/build_calibration_distractor_cache.py --coverage
```

## `placement_readiness_gate.py`

Says PASS or FAIL for launching placement in a language pair (at least 90% of words ready overall, 80% in every band).

- **Writes:** Nothing
- **Cost:** None
- **Options:** `--word-language WORD_LANGUAGE [--definition-language DEFINITION_LANGUAGE] [--json] [--psql DSN]`

```bash
python scripts/placement_readiness_gate.py --word-language 3
```

## `measure_level_bands.py`

Shows which word-frequency band each HSK and JLPT level sits in, and compares it with `START_BAND` in `services/placement_design.py`, which decides where a new learner's placement opens (ADR-087). Run after the placement pool or the exam word lists change. Exits with code 1 when they differ.

- **Writes:** Nothing
- **Cost:** None
- **Options:** None

```bash
python -m scripts.measure_level_bands
```

## `measure_level_ability.py`

Works out which vocabulary ability each HSK and JLPT level stands for, and compares it with `ABILITY_ZIPF` in `services/stated_level.py` (ADR-094). Run after the exam word lists or the placement pool change; a changed figure must also go into `stated_level_zipf` in the database. Takes about 20 seconds. Exits with code 1 when they differ.

- **Writes:** Nothing
- **Cost:** None
- **Options:** None

```bash
python -m scripts.measure_level_ability
```

## `dump_calibration_distractors.py`

Prints real items for a person to read, and counts mechanical faults.

- **Writes:** Local file
- **Cost:** None
- **Options:** `[--per-pair PER_PAIR] [--count COUNT] [--seed SEED] [--out OUT]`

```bash
python -m scripts.dump_calibration_distractors --per-pair 20 --out sample.txt
```

## `calibration_also_correct_report.py`

Finds wrong answers that strong learners pick as often as the right one, so probably also correct. Needs enough answers to say anything.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--min-shown MIN_SHOWN] [--top TOP]`

```bash
python scripts/calibration_also_correct_report.py --min-shown 5
```

## `verify_calibration_state.py`

Checks the frequency-to-rating map; `--self-test` also runs a simulated learner through a session.

- **Writes:** `--self-test` writes a session and removes it
- **Cost:** None
- **Options:** `[--self-test]`

```bash
python -m scripts.verify_calibration_state --self-test
```

## `calibration_estimator_bias.py`

Runs simulated learners of known ability to measure how far off the estimate is.

- **Writes:** WRITES its own sessions and removes them
- **Cost:** None
- **Options:** `[--items ITEMS] [--word-language WORD_LANGUAGE] [--definition-language DEFINITION_LANGUAGE] [--thresholds THRESHOLDS [THRESHOLDS ...]] [--learner {step,logistic}] [--slope SLOPE]`

```bash
python scripts/calibration_estimator_bias.py --learner logistic
```

## `verify_placement_rpcs.py`

Checks the placement SQL functions with scripted placements for a test account. Run after changing them.

- **Writes:** WRITES sessions for `--user` and removes them (unless `--keep`)
- **Cost:** None
- **Options:** `--user USER [--pairs PAIRS] [--draws DRAWS] [--seed SEED] [--ready-counts] [--keep] [--dsn DSN]`

```bash
python scripts/verify_placement_rpcs.py --user TEST_UUID
```

## `verify_zh_tone_variants.py`

Checks the SQL tone-variant function against the Python version.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--psql CONNINFO] [--all-readings] [--workers WORKERS]`

```bash
python scripts/verify_zh_tone_variants.py
```
