---
title: "Scripts: Dual Translation"
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts: Dual Translation

Grading, error profiles, grading data, and the native-language reference sentences.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `dt_nightly_synthesis.py`

Runs by hand the error-profile job that the app runs nightly at 03:50 UTC (the job itself is `services/dual_translation/nightly_synthesis.py`). Use it after a missed night.

- **Writes:** `dt_error_profile_entry`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--window-days WINDOW_DAYS] [--threshold THRESHOLD] [--user USER_ID]`

```bash
python scripts/dt_nightly_synthesis.py --apply
```

## `rescore_dt_grades.py`

Recomputes stored grades after a change to the scoring rubric, without grading again.

- **Writes:** `dt_grade`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] --rubric-version RUBRIC_VERSION [--include-tier0] [--all] [--limit LIMIT]`

```bash
python scripts/rescore_dt_grades.py --rubric-version 5
```

## `run_dt_grading_eval.py`

Measures the grader against the gold set and writes a report. Makes real calls only with `--live`; `--max-cost-usd` limits spend.

- **Writes:** Local report
- **Cost:** LLM with `--live`
- **Options:** `--l2 {zh,en,ja} [--l1 L1] --out OUT [--live] [--limit LIMIT] [--resume RESUME] [--dump-jsonl DUMP_JSONL] [--max-cost-usd MAX_COST_USD] [--rubric-file RUBRIC_FILE] [--taxonomy-file TAXONOMY_FILE] [--fixture-set {v5,v6,v6_silver}] [--items-file ITEMS_FILE] [--level LEVEL]`

```bash
python scripts/run_dt_grading_eval.py --l2 zh --out report.md --live --limit 5
```

## `build_dt_gold_v6.py`

Rebuilds the version 6 gold set from version 5 plus relabelling. `--check` only compares.

- **Writes:** Test fixtures
- **Cost:** None
- **Options:** `[--check]`

```bash
python scripts/build_dt_gold_v6.py --check
```

## `build_dt_taxonomy_v6.py`

Rebuilds the error-type seed migration from its JSON source, so nobody edits the SQL by hand.

- **Writes:** `migrations/dt_taxonomy_v6_seed.sql`
- **Cost:** None
- **Options:** `[--check]`

```bash
python scripts/build_dt_taxonomy_v6.py --check
```

## `dt_gold_seed_helper.py`

Shared code for making gold items with correct character positions. Not run by itself.


## `sentence_ref_runner.py`

Drives a reference-writing run: `export`, `brief`, `check`, `review-pack`, `tightness`, `assemble`, `status`. See the skill sentence-reference-authoring.

- **Writes:** Run folder only
- **Cost:** None
- **Options:** `{export,brief,review-pack,check,tightness,assemble,status} ...`

```bash
python scripts/sentence_ref_runner.py export --language ja --l1 en --limit 30 --out-dir RUN
```

## `upload_sentence_references.py`

Uploads an assembled run, after checking that no passage has changed. You must give `--dry-run` or `--apply`.

- **Writes:** `test_sentence_references`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--no-activate] run`

```bash
python scripts/upload_sentence_references.py RUN --dry-run
```

## `sentence_ref_recheck.py`

Second review for references that scored low: `export`, then `score`, then the uploader.

- **Writes:** Run folder only
- **Cost:** None
- **Options:** `{export,score} ...`

```bash
python scripts/sentence_ref_recheck.py export --out-dir RUN
```
