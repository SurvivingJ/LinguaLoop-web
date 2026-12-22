---
title: "Scripts: Evaluation and prompts"
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts: Evaluation and prompts

Measuring generation quality, judges, tiers, prompts and test selection. These answer "is the change better?" before it goes live.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `run_exercise_gen_eval.py`

Runs the real exercise pipeline on chosen words and saves everything locally. Tables and asset files are captured in memory, so only the `llm_calls` cost log reaches the live system. Try models and prompts with `--model-override` and `--prompt-override-file`.

- **Writes:** Local files; `llm_calls`
- **Cost:** LLM; set `--max-cost-usd`
- **Options:** `[--senses SENSES] [--reference REFERENCE] [--senses-from SENSES_FROM] [--model-override task_name[:lang]=model_slug] [--prompt-override-file PROMPT_OVERRIDE_FILE] [--lang {en,ja,zh}] [--use {top_up_candidates,senses}] [--limit LIMIT] [--out OUT] [--label LABEL] [--max-cost-usd MAX_COST_USD] [--concurrency CONCURRENCY] [--force]`

```bash
python scripts/run_exercise_gen_eval.py --senses 12345 --lang ja --label trial --max-cost-usd 1
```

## `build_exercise_gen_reference_set.py`

Builds the frozen set that exercise changes are compared with. Do not rebuild it casually: that breaks comparison with earlier results.

- **Writes:** Local file (written unless `--dry-run`)
- **Cost:** None
- **Options:** `[--out OUT] [--dry-run]`

```bash
python scripts/build_exercise_gen_reference_set.py --dry-run
```

## `score_exercise_gen_run.py`

Decides whether a run is no worse than the reference, and writes blind comparison packs. Exit code 1 means the run failed the test, not that the script broke.

- **Writes:** Local files
- **Cost:** None
- **Options:** `--candidate CANDIDATE --reference REFERENCE --lang {zh,en,ja} [--llm-calls-export LLM_CALLS_EXPORT] [--pairwise-results PAIRWISE_RESULTS] [--skip-pairwise-packs] [--pack-size PACK_SIZE] [--seed SEED] [--llm-only] [--exclude-types EXCLUDE_TYPES] [--major-defect-margin-pp MAJOR_DEFECT_MARGIN_PP] [--pairwise-loss-margin-pp PAIRWISE_LOSS_MARGIN_PP] [--coverage-min-pct COVERAGE_MIN_PCT] [--invalid-asset-margin-pp INVALID_ASSET_MARGIN_PP] [--out-dir OUT_DIR]`

```bash
python scripts/score_exercise_gen_run.py --candidate DIR --reference REF --lang ja
```

## `merge_pairwise_verdicts.py`

Unblinds and totals the reviewers' verdicts from those packs.

- **Writes:** Local file
- **Cost:** None
- **Options:** `--candidate CANDIDATE --verdicts VERDICTS [VERDICTS ...] [--out OUT]`

```bash
python scripts/merge_pairwise_verdicts.py --candidate DIR --verdicts V1.json
```

## `generate_question_sample.py`

Generates questions from chosen prompt versions, as input for the judge measurements.

- **Writes:** Local file
- **Cost:** LLM
- **Options:** `[--arm ARM] [--templates TEMPLATES] [--passages PASSAGES] [--langs LANGS] [--workers WORKERS] [--exclude-passages EXCLUDE_PASSAGES] --out OUT`

```bash
python scripts/generate_question_sample.py --arm before --langs ja --out s.json
```

## `measure_judge_flag_rate.py`

How often the wrong-answer judge flags or rejects a fixed sample, by prompt and model; `--gold` scores it against human labels.

- **Writes:** Local file; `llm_calls`
- **Cost:** LLM
- **Options:** `[--sample SAMPLE] [--arms ARMS] [--judge-model JUDGE_MODEL] [--langs LANGS] [--subject-lines SUBJECT_LINES] [--workers WORKERS] [--out OUT] [--report-only REPORT_ONLY] [--gold GOLD] [--gold-live-arms]`

```bash
python scripts/measure_judge_flag_rate.py --sample s.json
```

## `distractor_gold.py`

Shared statistics for the wrong-answer gold set. Not run by itself.


## `build_distractor_gold_frame.py`

Picks and pre-rates wrong answers, and writes the sheets for human labelling.

- **Writes:** `data/eval/` (written unless `--dry-run`)
- **Cost:** LLM
- **Options:** `--sample SAMPLE [--arms ARMS] [--langs LANGS] [--adjudicate ADJUDICATE] [--overlap OVERLAP] [--seed SEED] [--workers WORKERS] [--tag TAG] [--out-dir OUT_DIR] [--dry-run] [--allow-any-sample]`

```bash
python scripts/build_distractor_gold_frame.py --sample s.json --dry-run
```

## `merge_distractor_gold.py`

Merges the filled-in sheets into the gold file.

- **Writes:** Local file
- **Cost:** None
- **Options:** `--frame FRAME --labels LABELS --out OUT`

```bash
python scripts/merge_distractor_gold.py --frame F.json --labels zh:A:zh.csv --out gold.json
```

## `measure_entailment_ab.py`

Compares judge models on whether an answer follows from the passage.

- **Writes:** Local file; `llm_calls`
- **Cost:** LLM
- **Options:** `[--sample SAMPLE] [--arms ARMS] [--langs LANGS] [--negatives NEGATIVES] [--seed SEED] [--no-json-token] [--workers WORKERS] [--out OUT] [--report-only REPORT_ONLY] [--template-version TEMPLATE_VERSION]`

```bash
python scripts/measure_entailment_ab.py --langs ja
```

## `build_entailment_prod_sample.py`

Samples recent live questions in the form that comparison reads.

- **Writes:** Local file
- **Cost:** None
- **Options:** `[--per-lang PER_LANG] [--out OUT]`

```bash
python scripts/build_entailment_prod_sample.py --per-lang 20
```

## `shadow_entailment_window.py`

Runs real question generation over live passages and records every answer-check call, for comparing judge backends.

- **Writes:** Local file; `llm_calls`
- **Cost:** LLM
- **Options:** `--backend {shadow,jev,llm} [--passages-per-lang PASSAGES_PER_LANG] [--types TYPES] [--langs LANGS] [--seed SEED] [--skip SKIP] [--workers WORKERS] --out OUT`

```bash
python scripts/shadow_entailment_window.py --backend shadow --passages-per-lang 2 --out o.json
```

## `smoke_entailment_production_path.py`

One quick check that the live answer-check prompt and code work together.

- **Writes:** `llm_calls`
- **Cost:** LLM (a few calls)
- **Options:** `[--langs LANGS]`

```bash
python scripts/smoke_entailment_production_path.py --langs ja
```

## `smoke_test_generation_routing.py`

Runs test generation once per language with the live prompts and models, saving no test. Run after changing a model or prompt; the test suite fakes every model call.

- **Writes:** `llm_calls`
- **Cost:** LLM
- **Options:** `[--langs LANGS] [--types TYPES] [--verbose]`

```bash
python scripts/smoke_test_generation_routing.py --langs ja
```

## `smoke_llm_calls_logging.py`

Makes one tiny call and prints the logged row, to confirm cost logging works.

- **Writes:** `llm_calls`
- **Cost:** LLM (under one cent)
- **Options:** `[--model MODEL]`

```bash
python scripts/smoke_llm_calls_logging.py
```

## `build_tier_gold_sample.py`

Tier calibration step 1: a blind set of passages for two readers.

- **Writes:** `data/eval/`
- **Cost:** None
- **Options:** `--lang {en,ja,zh} [--n N] [--seed SEED]`

```bash
python scripts/build_tier_gold_sample.py --lang zh --n 60
```

## `fit_tier_thresholds.py`

Step 2: fits the score-to-tier cut points from the readers' answers. Then change `SCORE_THRESHOLDS` and run `rederive_tiers`.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `--lang LANG`

```bash
python scripts/fit_tier_thresholds.py --lang zh
```

## `calibrate_tier_jev.py`

Scores the same passages under different instructions, to see whether a new wording is better.

- **Writes:** `data/eval/`; `llm_calls`
- **Cost:** jev calls
- **Options:** `--lang LANG --variants VARIANTS`

```bash
python scripts/calibrate_tier_jev.py --lang ja --variants base,grammar
```

## `audit_prompt_conventions.py`

Checks live prompts for the wrong language, broken JSON contracts and CEFR labels.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--lang {en,ja,zh}] [--task TASK] [--check {language,json,cefr}] [--verbose] [--json]`

```bash
python scripts/audit_prompt_conventions.py --lang ja
```

## `audit_prompt_latin.py`

A closer look at English left in Chinese and Japanese prompts, ignoring what the code needs.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--lang {zh,ja}] [--task TASK] [--verbose] [--json PATH] [--all-versions]`

```bash
python scripts/audit_prompt_latin.py --lang zh
```

## `audit_prompt_cache_prefix.py`

Shows how much of each prompt a provider could cache, and what reordering would gain.

- **Writes:** Nothing (optional CSV)
- **Cost:** None
- **Options:** `[--min-gain MIN_GAIN] [--csv CSV]`

```bash
python scripts/audit_prompt_cache_prefix.py --min-gain 500
```

## `generation_timing_report.py`

Where time went in recent generation, by language and stage.

- **Writes:** Nothing (optional CSV)
- **Cost:** None
- **Options:** `[--since-hours SINCE_HOURS] [--language LANGUAGE] [--pipeline PIPELINE] [--csv CSV]`

```bash
python scripts/generation_timing_report.py --since-hours 48
```

## `measure_selection_quality.py`

Measures how well recommended tests fit learners, and replays history. For one arm it changes `selection_tuning.combine_mode` live and puts it back; it refuses if vocabulary weighting is on.

- **Writes:** Briefly `selection_tuning`
- **Cost:** None
- **Options:** `[--since SINCE] [--until UNTIL] [--replay-language REPLAY_LANGUAGE] [--no-served] [--json JSON] [--shadow-out SHADOW_OUT] [--arms ARMS]`

```bash
python -m scripts.measure_selection_quality --arms w0,sum
```

## `simulate_preteach_variants.py`

Simulates teaching a test's blocking words beforehand. Kept because open pre-teaching tasks call for a re-run.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `--language LANGUAGE [--user USER] [--budget BUDGET] [--ladder-only] [--ignore-supply] [--json-out JSON_OUT]`

```bash
python scripts/simulate_preteach_variants.py --language 3
```

## `eval_new_word_drill.py`

Compares words that went through the new-word drill with earlier words.

- **Writes:** `wiki/evaluations/`
- **Cost:** None
- **Options:** `[--exclude-user EXCLUDE_USER] [--tag TAG] [--out OUT]`

```bash
python scripts/eval_new_word_drill.py --tag 2026-12
```

## `audit_time_estimates.py`

Compares the planner's minutes with how long things really take.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--json]`

```bash
python scripts/audit_time_estimates.py
```

## `validate_effectiveness_view.py`

Checks the exercise-effectiveness view with made-up attempts whose answer is worked out by hand.

- **Writes:** WRITES fixture attempts and removes them (unless `--keep`)
- **Cost:** None
- **Options:** `[--keep]`

```bash
python scripts/validate_effectiveness_view.py
```
