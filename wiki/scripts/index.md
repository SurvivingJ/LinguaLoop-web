---
title: Scripts
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts

Every command-line script we keep, what it is for and how to run it. All 142 files in `scripts/` were audited on 2026-12-22. `tests/test_scripts_documented.py` fails when a script has no entry here, or an entry has no script.

| Page | Files | Covers |
|---|---|---|
| [[scripts/tests-and-topics]] | 16 | Making topics and comprehension tests, building tests offline, and repairing what is attached to a test: sentences, embeddings, tiers, answer choices. |
| [[scripts/vocabulary-and-senses]] | 27 | The dictionary: words, two-level definitions, glosses in other languages, embeddings, readings, and the links between a test and its words. |
| [[scripts/exercises]] | 29 | Word assets and vocabulary-ladder exercises: building them with hosted models or in a Claude Code session, audio, explanations, measure words and counters, and the lookup files the exercises need. |
| [[scripts/reading-aids-and-zh-text]] | 8 | Pinyin, furigana and pitch for tests, and the tools for fixing Chinese word splitting in stored tests. |
| [[scripts/calibration-and-placement]] | 9 | The pool of words used to estimate vocabulary size, its cached wrong answers, and the checks to run after changing the SQL behind it. |
| [[scripts/dual-translation]] | 9 | Grading, error profiles, grading data, and the native-language reference sentences. |
| [[scripts/drills-and-languages]] | 14 | Grammar, particle and idiom content kept as files in the repo, and what is needed to add a study language. |
| [[scripts/evaluation]] | 27 | Measuring generation quality, judges, tiers, prompts and test selection. |
| [[scripts/operations]] | 7 | Housekeeping, the test account, and generated site files. |

## Before you run anything

**Run from the repo root**, as `python scripts/<name>.py` or `python -m scripts.<name>`. If the first form cannot find our own modules, put `PYTHONPATH=.` in front.

**Scripts use the live system.** There is no separate test database. Settings come from `.env`: at least `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`, plus the key of any paid service the entry names.

**A bare run is a dry run; `--apply` writes.** These are the exceptions:

| Script | What happens without `--apply` |
|---|---|
| `run_test_generation.py`, `run_test_generation_cli.py`, `run_topic_generation.py`, `run_generation_batch.py` | Write straight away. Use `--dry-run` to preview. |
| `run_content_build.py`, `run_ladder_from_existing.py` | Ask first, then write. `--yes` skips the question. |
| `verify_placement_rpcs.py`, `calibration_estimator_bias.py`, `validate_effectiveness_view.py`, `verify_calibration_state.py --self-test` | Add their own test rows and remove them at the end. |
| `measure_selection_quality.py` | For one arm, changes a live setting and puts it back. |
| `build_word_lists.py` | Its write flag is `--upload`. |
| Scripts that only write local files | Most write the file straight away; each entry says so where it matters. |

**A dry run can still cost money.** Where an entry's cost line names a paid service, a preview may call it too. Start with a small `--limit`.

**Language codes** are `zh`, `en` and `ja`. Scripts that take a number use 1 = Chinese, 2 = English, 3 = Japanese.

**Scripts are not deployed.** `.slugignore` and `.dockerignore` leave `scripts/` out, so the running app must never import from it. `tests/test_deploy_ignore.py` checks the scheduled jobs.

## Writing a new script

1. Start from `scripts/_common.py`: `bootstrap()`, `admin_db()` and `base_parser()`, which gives you `--apply` and `--dry-run`.
2. Change many rows with `bulk_update()`, not one request per row.
3. Read any table that can pass 1,000 rows with `paginate(query.order('id'))`. The database returns at most 1,000 rows and gives no error when it cuts the rest.
4. Add an entry to the right page here.
5. Delete a one-off script once it has been applied. Git keeps it.

## Scripts outside `scripts/`

| Where | What it is | Status |
|---|---|---|
| `scripts/sql/export_ja_senses_no_exercises.sql` | Query listing Japanese senses without exercises, to paste into the SQL editor. | Kept |
| `Corpuses/ingest_corpus.py` | Loads a text file into the corpus tables for collocation and style analysis: `python Corpuses/ingest_corpus.py FILE zh`. Dry run unless `--apply`. | Kept, repaired 2026-12-22 |
| `Corpuses/verify_collocations.py` | Marks which stored collocations are really attested. Dry run unless `--apply`. | Kept, repaired 2026-12-22 |
| `scratch_offline/` | The no-tools fat-seed pipeline, an offline stand-in for the database, upload packaging and JLPT helpers. Used by the skill fat-seed-authoring. The drivers in `jlpt_n3_tools/` are reference copies with paths from an old session: change the paths before use. | Kept |
| `sandbox/exercise-lab/` | A separate prototype with its own README. No database, no paid calls. | Kept |
| `data/eval/**`, `wiki/evaluations/**` | Code from finished experiments, kept beside its results as a record. Not maintained. | Record |
| `data/sense_seeding/ja_5k/count.py` | Counts progress for one seeding run. | Record |
| `Portal/FeastOptimiser/` | An unrelated side project. | Not audited beyond checking it compiles |

## Retired on 2026-12-22

To get one back: `git show 05d74231:scripts/<name>.py`.

| Script | Why |
|---|---|
| `repair_test_f1fb217e.py` | One-off repair of one test, applied 2026-11-28. Running it again would overwrite a passage that has changed since. |
| `dt_rewrite_history_v6.py` | Moved Dual Translation history to the version 6 error types. Done; the database functions it called are gone. Its test was removed with it. |
| `dt_backfill_error_spans.py` | One-off repair of 16 stored error positions, applied live. |
| `backfill_gloss_definitions.py` | Already switched off: it only raised an error. Use the cross-language-glosses workflow. |
| `verify_mining_split.py` | Proved that a code split of 2026-09-19 changed nothing. |
| `check_session_merges_parity.py` | Proved that a migration gave the same output. The migration is applied. |
| `build_distractor_judge_ablation.py` | Finished experiment; results are in `wiki/evaluations/`. |
| `score_sentence_ref_pilot.py` | Scored the finished sentence-reference pilot. |
| `calibrate_entailment_jev.py` | Finished experiment; see [[evaluations/jev-entailment-calibration-2026-09-26]]. |
| `entailment_adjudication.py` | Finished experiment; see [[evaluations/jev-entailment-shadow-and-adjudication-2026-09-27]]. |

## Every script, A to Z

| Script | Page |
|---|---|
| `_common.py` | [[scripts/operations]] |
| `apply_es_pack.py` | [[scripts/vocabulary-and-senses]] |
| `apply_ja_jlpt_pack.py` | [[scripts/vocabulary-and-senses]] |
| `apply_zh_hsk_exercises.py` | [[scripts/vocabulary-and-senses]] |
| `archive_llm_calls.py` | [[scripts/operations]] |
| `audit_ja_variant_duplicates.py` | [[scripts/vocabulary-and-senses]] |
| `audit_kana_fragments.py` | [[scripts/vocabulary-and-senses]] |
| `audit_prompt_cache_prefix.py` | [[scripts/evaluation]] |
| `audit_prompt_conventions.py` | [[scripts/evaluation]] |
| `audit_prompt_latin.py` | [[scripts/evaluation]] |
| `audit_test_questions.py` | [[scripts/tests-and-topics]] |
| `audit_time_estimates.py` | [[scripts/evaluation]] |
| `audit_transcript_preambles.py` | [[scripts/tests-and-topics]] |
| `backfill_exercise_audio.py` | [[scripts/exercises]] |
| `backfill_hant_mirrors.py` | [[scripts/exercises]] |
| `backfill_passage_embeddings.py` | [[scripts/tests-and-topics]] |
| `backfill_pronunciations.py` | [[scripts/vocabulary-and-senses]] |
| `backfill_question_sense_ids.py` | [[scripts/tests-and-topics]] |
| `backfill_semantic_class.py` | [[scripts/vocabulary-and-senses]] |
| `backfill_sense_embeddings.py` | [[scripts/vocabulary-and-senses]] |
| `backfill_senses.py` | [[scripts/vocabulary-and-senses]] |
| `backfill_token_maps.py` | [[scripts/vocabulary-and-senses]] |
| `backfill_topic_tiers.py` | [[scripts/tests-and-topics]] |
| `backfill_vocab.py` | [[scripts/vocabulary-and-senses]] |
| `backfill_vocab_reading.py` | [[scripts/vocabulary-and-senses]] |
| `backfill_word_asset_content.py` | [[scripts/exercises]] |
| `backfill_zipf_scores.py` | [[scripts/vocabulary-and-senses]] |
| `batch_generate_furigana.py` | [[scripts/reading-aids-and-zh-text]] |
| `batch_generate_pinyin.py` | [[scripts/reading-aids-and-zh-text]] |
| `batch_generate_pitch_accent.py` | [[scripts/reading-aids-and-zh-text]] |
| `build_app_icons.py` | [[scripts/operations]] |
| `build_calibration_distractor_cache.py` | [[scripts/calibration-and-placement]] |
| `build_character_components_file.py` | [[scripts/exercises]] |
| `build_classifier_dictionary.py` | [[scripts/exercises]] |
| `build_counter_dictionary.py` | [[scripts/exercises]] |
| `build_distractor_gold_frame.py` | [[scripts/evaluation]] |
| `build_dt_gold_v6.py` | [[scripts/dual-translation]] |
| `build_dt_taxonomy_v6.py` | [[scripts/dual-translation]] |
| `build_en_collocations.py` | [[scripts/exercises]] |
| `build_entailment_prod_sample.py` | [[scripts/evaluation]] |
| `build_exercise_gen_reference_set.py` | [[scripts/evaluation]] |
| `build_gloss_pool_files.py` | [[scripts/exercises]] |
| `build_ja_mora_trie.py` | [[scripts/exercises]] |
| `build_ja_usual_spelling.py` | [[scripts/vocabulary-and-senses]] |
| `build_language_registry_js.py` | [[scripts/drills-and-languages]] |
| `build_test_sentences.py` | [[scripts/tests-and-topics]] |
| `build_theme_tokens.py` | [[scripts/operations]] |
| `build_tier_gold_sample.py` | [[scripts/evaluation]] |
| `build_word_lists.py` | [[scripts/vocabulary-and-senses]] |
| `build_zh_pos_overrides.py` | [[scripts/reading-aids-and-zh-text]] |
| `calibrate_tier_jev.py` | [[scripts/evaluation]] |
| `calibration_also_correct_report.py` | [[scripts/calibration-and-placement]] |
| `calibration_estimator_bias.py` | [[scripts/calibration-and-placement]] |
| `check_contrast.py` | [[scripts/operations]] |
| `check_language.py` | [[scripts/drills-and-languages]] |
| `check_translation_questions.py` | [[scripts/exercises]] |
| `cleanup_classifier_data.py` | [[scripts/exercises]] |
| `distractor_gold.py` | [[scripts/evaluation]] |
| `dt_gold_seed_helper.py` | [[scripts/dual-translation]] |
| `dt_nightly_synthesis.py` | [[scripts/dual-translation]] |
| `dump_calibration_distractors.py` | [[scripts/calibration-and-placement]] |
| `eval_new_word_drill.py` | [[scripts/evaluation]] |
| `exercise_stage_runner.py` | [[scripts/exercises]] |
| `export_exercise_worklist.py` | [[scripts/exercises]] |
| `export_gloss_worklist.py` | [[scripts/vocabulary-and-senses]] |
| `export_offline_tests.py` | [[scripts/tests-and-topics]] |
| `export_sense_seed_worklist.py` | [[scripts/vocabulary-and-senses]] |
| `export_tests_missing_senses.py` | [[scripts/vocabulary-and-senses]] |
| `fat_seed_runner.py` | [[scripts/exercises]] |
| `fill_flashcard_audio.py` | [[scripts/vocabulary-and-senses]] |
| `fill_ladder_gaps.py` | [[scripts/exercises]] |
| `find_faulty_exercises.py` | [[scripts/exercises]] |
| `fit_tier_thresholds.py` | [[scripts/evaluation]] |
| `fix_cjk_transcript_spaces.py` | [[scripts/reading-aids-and-zh-text]] |
| `french_conjugator.py` | [[scripts/drills-and-languages]] |
| `generate_classifier_curation.py` | [[scripts/exercises]] |
| `generate_counter_curation.py` | [[scripts/exercises]] |
| `generate_question_sample.py` | [[scripts/evaluation]] |
| `generation_timing_report.py` | [[scripts/evaluation]] |
| `german_conjugator.py` | [[scripts/drills-and-languages]] |
| `grammar_drill_catalog.py` | [[scripts/drills-and-languages]] |
| `grammar_drill_validate.py` | [[scripts/drills-and-languages]] |
| `grammar_drills.py` | [[scripts/drills-and-languages]] |
| `grammar_drills_swarm.py` | [[scripts/drills-and-languages]] |
| `idiom_trainer.py` | [[scripts/drills-and-languages]] |
| `idiom_trainer_swarm.py` | [[scripts/drills-and-languages]] |
| `import_cedict_classifiers.py` | [[scripts/exercises]] |
| `import_character_components.py` | [[scripts/exercises]] |
| `italian_conjugator.py` | [[scripts/drills-and-languages]] |
| `korean_conjugator.py` | [[scripts/drills-and-languages]] |
| `language_pack.py` | [[scripts/drills-and-languages]] |
| `load_vocab_list.py` | [[scripts/vocabulary-and-senses]] |
| `measure_entailment_ab.py` | [[scripts/evaluation]] |
| `measure_judge_flag_rate.py` | [[scripts/evaluation]] |
| `measure_level_ability.py` | [[scripts/calibration-and-placement]] |
| `measure_level_bands.py` | [[scripts/calibration-and-placement]] |
| `measure_selection_quality.py` | [[scripts/evaluation]] |
| `merge_classifier_curation.py` | [[scripts/exercises]] |
| `merge_counter_curation.py` | [[scripts/exercises]] |
| `merge_distractor_gold.py` | [[scripts/evaluation]] |
| `merge_pairwise_verdicts.py` | [[scripts/evaluation]] |
| `mint_test_token.py` | [[scripts/operations]] |
| `particle_drill_build.py` | [[scripts/drills-and-languages]] |
| `particle_drill_catalog.py` | [[scripts/drills-and-languages]] |
| `particle_drill_kanji.py` | [[scripts/drills-and-languages]] |
| `particle_drill_swarm.py` | [[scripts/drills-and-languages]] |
| `particle_drill_validate.py` | [[scripts/drills-and-languages]] |
| `placement_readiness_gate.py` | [[scripts/calibration-and-placement]] |
| `prewrite_exercise_explanations.py` | [[scripts/exercises]] |
| `prewrite_explanations_anthropic_batch.py` | [[scripts/exercises]] |
| `provider_arg.py` | [[scripts/operations]] |
| `rebuild_token_maps.py` | [[scripts/vocabulary-and-senses]] |
| `rederive_tiers.py` | [[scripts/tests-and-topics]] |
| `regenerate_long_answer_distractors.py` | [[scripts/tests-and-topics]] |
| `regroup_pinyin_fake_words.py` | [[scripts/reading-aids-and-zh-text]] |
| `relink_deferred_vocab.py` | [[scripts/vocabulary-and-senses]] |
| `render_existing_assets.py` | [[scripts/exercises]] |
| `rescore_dt_grades.py` | [[scripts/dual-translation]] |
| `reset_test_user.py` | [[scripts/operations]] |
| `retier_tests_with_jev.py` | [[scripts/tests-and-topics]] |
| `retire_zh_fake_words.py` | [[scripts/reading-aids-and-zh-text]] |
| `run_content_build.py` | [[scripts/tests-and-topics]] |
| `run_dt_grading_eval.py` | [[scripts/dual-translation]] |
| `run_exercise_gen_eval.py` | [[scripts/evaluation]] |
| `run_generation_batch.py` | [[scripts/exercises]] |
| `run_ladder_from_existing.py` | [[scripts/exercises]] |
| `run_test_generation.py` | [[scripts/tests-and-topics]] |
| `run_test_generation_cli.py` | [[scripts/tests-and-topics]] |
| `run_topic_generation.py` | [[scripts/tests-and-topics]] |
| `run_topic_import.py` | [[scripts/tests-and-topics]] |
| `score_exercise_gen_run.py` | [[scripts/evaluation]] |
| `screen_sense_definition_mismatch.py` | [[scripts/vocabulary-and-senses]] |
| `sense_candidates.py` | [[scripts/vocabulary-and-senses]] |
| `sense_linking_common.py` | [[scripts/vocabulary-and-senses]] |
| `sentence_ref_recheck.py` | [[scripts/dual-translation]] |
| `sentence_ref_runner.py` | [[scripts/dual-translation]] |
| `shadow_entailment_window.py` | [[scripts/evaluation]] |
| `simulate_preteach_variants.py` | [[scripts/evaluation]] |
| `smoke_entailment_production_path.py` | [[scripts/evaluation]] |
| `smoke_llm_calls_logging.py` | [[scripts/evaluation]] |
| `smoke_test_generation_routing.py` | [[scripts/evaluation]] |
| `spanish_conjugator.py` | [[scripts/drills-and-languages]] |
| `split_unlinked_zh_tokens.py` | [[scripts/reading-aids-and-zh-text]] |
| `sweep_exercise_content.py` | [[scripts/exercises]] |
| `upload_exercises.py` | [[scripts/exercises]] |
| `upload_glosses.py` | [[scripts/vocabulary-and-senses]] |
| `upload_offline_tests.py` | [[scripts/tests-and-topics]] |
| `upload_senses.py` | [[scripts/vocabulary-and-senses]] |
| `upload_sentence_references.py` | [[scripts/dual-translation]] |
| `upload_test_senses.py` | [[scripts/vocabulary-and-senses]] |
| `validate_collocates.py` | [[scripts/exercises]] |
| `validate_effectiveness_view.py` | [[scripts/evaluation]] |
| `validate_ja_mora_trie.py` | [[scripts/exercises]] |
| `validate_sense_languages.py` | [[scripts/vocabulary-and-senses]] |
| `verify_calibration_state.py` | [[scripts/calibration-and-placement]] |
| `verify_placement_rpcs.py` | [[scripts/calibration-and-placement]] |
| `verify_zh_tone_variants.py` | [[scripts/calibration-and-placement]] |
| `word_upload_queue.py` | [[scripts/vocabulary-and-senses]] |
| `write_explanations_headless.py` | [[scripts/exercises]] |
| `write_test_explanations.py` | [[scripts/tests-and-topics]] |

## Related Pages
- [[overview/project.tech]]
- [[database/schema.tech]]
- [[tasklist/review-2026-11-22.tasks]]
