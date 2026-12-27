# Archived migrations

Files here have been **superseded**: every database object they define
(function signature / column) is now defined by a newer migration that was
verified against the live Supabase DB (project `kpfqrjtfxmujzolwsvdq`). They are
kept for history only — **do not re-run them** and do not treat them as the
current definition of anything.

Determining staleness (2026-06-06 audit): for each function defined in more than
one migration, the live `pg_get_functiondef(...)` body was probed for a
distinguishing marker to identify the single canonical file; every *other*
single-purpose file defining only that function was archived. Multi-object
migrations (e.g. `phase*.sql`, `bkt_vocabulary_tracking.sql`,
`elo_functions.sql`) were **kept** even when one of their objects was superseded,
because they remain the sole repo record of other still-live objects.

| Archived file | Defined object | Now lives in (canonical) | Live marker checked |
|---|---|---|---|
| `process_test_submission_v2.sql` | `process_test_submission(...)` | `sec_submission_rpcs_auth_gate.sql` (was task704) | `elo_reduction_factor` in INSERT + `slot_type='retry'` scan present (TASK-704) |
| `process_test_submission_reduced_repeats.sql` | `process_test_submission(...)` | `sec_submission_rpcs_auth_gate.sql` (was task704) | `elo_reduction_factor` in INSERT + `slot_type='retry'` scan present (TASK-704) |
| `phase14_test_kfactor_decay.sql` | `process_test_submission(...)` | `sec_submission_rpcs_auth_gate.sql` (was task704) | `elo_reduction_factor` in INSERT + `slot_type='retry'` scan present (TASK-704; see CR-04 caveat below) |
| `task704_process_test_submission_retry_elo.sql` | `process_test_submission(...)`, `test_attempts.elo_reduction_factor` | `sec_submission_rpcs_auth_gate.sql` | `auth.uid() IS DISTINCT FROM p_user_id` gate + `search_path=public, pg_temp` in proconfig (2026-09-11) |
| `fix_get_recommended_tests_signature.sql` | `get_recommended_tests(uuid,smallint)` | `task702_get_recommended_tests_rank_cap.sql` | `rank_in_type <= 10` present |
| `add_pinyin_to_get_recommended_tests.sql` | `get_recommended_tests(uuid,smallint)` | `task702_get_recommended_tests_rank_cap.sql` | `rank_in_type <= 10` present |
| `update_get_recommended_tests_for_dictation.sql` | `get_recommended_tests(uuid,smallint)` | `task702_get_recommended_tests_rank_cap.sql` | `rank_in_type <= 10` present |
| `add_pitch_accent_to_get_recommended_tests.sql` | `get_recommended_tests(uuid,smallint)` | `task702_get_recommended_tests_rank_cap.sql` | `rank_in_type <= 10` present (TASK-702) |
| `get_distractors_drop_auth_check.sql` | `get_distractors(integer,smallint,integer)` | `get_distractors_filter_gloss_language.sql` | standard-level filter + `auth.uid` present |
| `task740_phase5b_topic_recency_exclusion.sql` | `get_recommended_tests(uuid,smallint,smallint)` | `dictation_cap_cjk_word_count.sql` | `public.transcript_word_count(t.transcript)` in the dictation cap predicate; md5(prosrc) `1e11065394da7807f3b97e919165a42f` (2026-11-11) |
| `restore_get_distractors_auth_check.sql` | `get_distractors(integer,smallint,integer)` | `get_distractors_filter_gloss_language.sql` | standard-level filter + `auth.uid` present |
| `get_distractors_filter_standard_level.sql` | `get_distractors(integer,smallint,integer)` | `get_distractors_definition_language_param.sql` | `dws.definition_language_id = p_language_id` predicate present (gloss-row exclusion, 2026-08-23) |
| `get_distractors_filter_gloss_language.sql` | `get_distractors(integer,smallint,integer,smallint)` | `get_distractors_definition_language_param.sql` | `p_definition_language_id` 4th param + `v_def_lang` present (2026-08-24) |
| `phase13_build_daily_session_test_objs.sql` | `build_daily_session(uuid,smallint,date)` | `task702_build_daily_session.sql` | `requested_counts` / `slot_type='replay'` present |
| `phase13_build_daily_session_classifier_drill.sql` | `build_daily_session(uuid,smallint,date)` | `task702_build_daily_session.sql` | `requested_counts` / `slot_type='replay'` present (TASK-702) |
| `phase12_deprecation_wrappers.sql` | `get_exercise_session(...)`, `get_ladder_session(...)` | *(dropped — no canonical)* | both `DROP`ped by `phase17_drop_deprecation_wrappers.sql` (TASK-220) |
| `phase13_record_session_progress.sql` | `record_session_progress(uuid,smallint,uuid,text,text,int,int)` | `phase18_practice_time_seconds.sql` | 8-arg signature with `p_delta_seconds`; accrues `practice_completed_*_sec` and derives `*_min` (TASK-701) |

## Note: CR-04 drift parked in `phase14_test_kfactor_decay.sql`

The 2026-06-06 audit row above keyed canonicality on `v_test_k_factor`, but that
marker does **not** distinguish two divergent bodies. The live
`process_test_submission` (probed 2026-06-06 via `pg_get_functiondef`) uses a
`CREATE TEMP TABLE` for response staging, `RAISE EXCEPTION` on unauthorized, and
returns raw `SQLERRM`/`SQLSTATE` in its error envelope. `phase14_test_kfactor_decay.sql`
instead carries the **CR-04 hardening** — `jsonb_to_recordset` staging, a typed
`error_code` envelope, and masked `SQLERRM` — which **was never applied to live**.

Canonical for `process_test_submission` moved from `partF`/`partG` to
`task704_process_test_submission_retry_elo.sql` on 2026-07-19 (TASK-704). That
file is the *live* (non-CR-04) partG body verbatim, plus the re-landed ADR-006
reduced-volatility retry-slot ELO path in the repeat-attempt branch. `partG`
stays canonical for the `question_attempt_results` `response_time_ms` column
drop (multi-object, not archived); it is simply no longer the newest definer of
the function. The CR-04 version is still preserved **only** in the archived
`phase14_*.sql`: if the team wants to land CR-04 on live (the route at
`routes/tests.py` and `tests/test_submission_rpc_error_envelope.py` already
expect the typed envelope), re-derive it on top of the TASK-704 body.

## 2026-08-07 — TASK-714 / TASK-715 / TASK-716

| Archived file | Object | New canonical file | Marker verified on live |
|---|---|---|---|
| `task702_build_daily_session.sql` | `build_daily_session(uuid,smallint,date)` | `task714_build_daily_session_surfaces.sql` | `surface_counts` key in the return jsonb; `pg_temp.surface_budget` in the body |
| `task702_get_recommended_tests_rank_cap.sql` | `get_recommended_tests(uuid,smallint)` | `task715_get_recommended_tests_tier_cap.sql` | `public.dictation_max_words(t.difficulty)` replaces `v_dictation_max_words CONSTANT` |

Both were single-object files fully superseded by the newer definitions, which
were applied live and confirmed by round-tripping the resolver (a seeded plan
returned `surface_counts` for both new kinds) and by
`public.dictation_max_words(1..9)` returning the per-tier ladder 80→400.

## 2026-08-24 — TASK-732

| Archived file | Object | New canonical file | Marker verified on live |
|---|---|---|---|
| `task714_build_daily_session_surfaces.sql` | `build_daily_session(uuid,smallint,date)` | `task732_build_daily_session_split_budget.sql` | `v_test_budget`/`v_practice_budget` present; body has two `FOR v_cand IN ... WHERE kind IN (...)` loops instead of one combined loop |

Single-object file fully superseded by the newer definition, applied live and
confirmed by round-tripping the resolver for a real account: practice
(`practice_acquisition_min`) went from 0 on every prior `daily_test_loads` row
(back to 2026-05-22) to a nonzero value on the first post-migration call, for
both of that account's language plans, with `test_budget_minutes` /
`practice_budget_minutes` visible in the returned jsonb confirming the split.

**Not archived, deliberately** (rule #4 — each is still the sole repo record of
another live object):

- `phase13_build_daily_session.sql` — its `test_time_estimate` body is now
  superseded by `task715_test_time_estimate_tiered.sql`, but it remains the only
  file defining `public.week_start_for(date)`.
- `phase18_practice_time_seconds.sql` — its `record_session_progress` body is
  now superseded by `task716_local_day_boundary.sql`, but it remains the only
  file defining the `weekly_plan_states.practice_completed_maint_sec` /
  `practice_completed_acq_sec` columns. The seconds-ledger behaviour it
  introduced is carried forward verbatim in the new body.

## task715_get_recommended_tests_tier_cap.sql — superseded 2026-08-30

`public.get_recommended_tests(uuid, smallint)` is now canonically defined by
`migrations/task740_phase5b_topic_recency_exclusion.sql` (TASK-740 Phase 5b,
ADR-023), which adds a third, DEFAULT-valued `p_topic_recency_days`
parameter and a topic-recency exclusion clause. Verified against the live
`pg_get_functiondef` for the new signature and the `NOT EXISTS ... t2.topic_id
= t.topic_id` marker before archiving.

## 2026-09-05 — word-list-import Step 6 (word_upload slot)

| Archived file | Object | New canonical file | Marker verified on live |
|---|---|---|---|
| `task732_build_daily_session_split_budget.sql` | `build_daily_session(uuid,smallint,date)` | `word_upload_slot_scheduling.sql` | `slot_type = 'word_upload'` INSERT into `pg_temp.chosen_tests`; DECLARE block joining `public.user_word_watchlist` present, immediately after the TASK-704 retry block |

Single-object file fully superseded by the newer definition. **Not verified
against a live `pg_get_functiondef` probe** — this migration was authored and
reviewed file-only per explicit task constraints (no database connection was
made in this session); the marker above is the one to check before treating
`word_upload_slot_scheduling.sql` as applied. `task740_phase5b_topic_recency_exclusion.sql`
remains the separate, untouched canonical definition of `get_recommended_tests`
— this change does not read or write through it; the word_upload candidate is
resolved directly from `user_word_watchlist.last_matched_test_id` joined to
`test_skill_ratings`, mirroring get_recommended_tests' own ELO-diff/premium-
gating logic rather than calling it.

## Note: elo_reduction_factor column — no longer orphaned

`process_test_submission_reduced_repeats.sql` first added
`ALTER TABLE public.test_attempts ADD COLUMN elo_reduction_factor`. From
2026-06-06 to 2026-07-19 that column was an **orphan** (present but unwritten,
after phase14 dropped the reduced-volatility path). TASK-704
(`task704_process_test_submission_retry_elo.sql`) **re-lands the ADR-006 path**,
so the column is written again — the applied factor on an eligible daily-load
retry-slot repeat, NULL otherwise. It is no longer orphaned; do not drop it.

## 2026-10-29 — sense vectors moved to native standard rows, 512-d (ADR-038)

| Archived file | Object | New canonical file | Marker verified on live |
|---|---|---|---|
| `shrink_sense_embeddings_halfvec768.sql` | `semantic_distractors(integer,smallint,smallint,integer,real,real,real,text,integer,boolean)`, `dim_word_senses.embedding` type + comment | `sense_vectors_native_standard_512.sql` | function body contains `sense_embedding(s.id)`; column is `halfvec(512)` (2026-10-29) |
| `dim_word_senses_embedding.sql` | `sense_similarity_to_lemmas(integer,smallint,text[])`, `nearest_senses(...)`, `idx_dim_word_senses_embedding`, `dim_word_senses.embedding` | `sense_vectors_native_standard_512.sql` | function body contains `sense_embedding(p_sense_id)`; `nearest_senses` and `idx_dim_word_senses_embedding` absent from live (dropped by `calibration_sense_word_language_and_partial_hnsw.sql` / the halfvec768 move); column is `halfvec(512)` (2026-10-29) |

Both files were fully superseded: every object they define is either redefined by
`sense_vectors_native_standard_512.sql` or no longer exists live. The
`CREATE EXTENSION IF NOT EXISTS vector` in `dim_word_senses_embedding.sql` is also
recorded in `create_all_tables.sql`. Their entries were removed from
`HISTORICAL_DEFINER_FILES` in `tests/test_migration_security_lint.py`, which
requires every allowlisted file to exist.

## 2026-11-14 — codebase-review clean-up (file-only, no live probe)

| Archived file | Object | New canonical file | Evidence (repo only) |
|---|---|---|---|
| `listening_lab_rpcs.sql` | `start_listening_lab_session(uuid,uuid)`, `submit_listening_lab_tier(uuid,uuid,smallint,jsonb,uuid)`, `get_listening_lab_recommendations(uuid,integer)`, `process_test_submission(uuid,uuid,smallint,smallint,jsonb,boolean,uuid)` | *(three lab RPCs dropped — no canonical)*; `process_test_submission` lives in `process_test_submission_set_based_grading.sql` (9-arg, on top of `prestudy_elo_factor.sql`) | the three lab RPCs are `DROP`ped by `archive_unused_modules_2026_09_21.sql`; the 7-arg `process_test_submission` overload is `DROP`ped by `drop_legacy_process_test_submission_overloads.sql`, and the file's own header already marked that body superseded |
| `process_mystery_submission.sql` | `process_mystery_submission(uuid,uuid,smallint,smallint,jsonb,uuid)`, `get_recommended_mysteries(uuid,integer)` | *(dropped — no canonical)* | both `DROP`ped by `archive_unused_modules_2026_09_21.sql` (section "Mysteries"); no `rpc('process_mystery_submission')` / `rpc('get_recommended_mysteries')` call left in routes/ or services/ |
| `phase11_irt_selection.sql` | `get_exercise_session(uuid,smallint,integer,numeric)` | *(dropped — no canonical)* | `DROP`ped by `phase17_drop_deprecation_wrappers.sql` (TASK-220); the practice engine serves through `get_practice_session` |
| `task820_apply_jev_retier.sql` | `apply_jev_retier(jsonb)` | `task821_tier_calibration.sql` | task821 redefines the same signature ("apply_jev_retier now also writes age_tier_calibration") and repeats the REVOKE/GRANT |

None of the four was probed against live: the rows above rest on later files in
this repo dropping or redefining every object. Before treating them as applied,
check `to_regprocedure(...)` is NULL for the dropped signatures and that
`apply_jev_retier` writes `age_tier_calibration`. `listening_lab_rpcs.sql` and
`process_mystery_submission.sql` were removed from `HISTORICAL_DEFINER_FILES`
in `tests/test_migration_security_lint.py`.

**Not archived, deliberately** (rule #4 — each still holds the only repo record
of another object, even though its `process_test_submission` /
`build_daily_session` / `get_recommended_tests` / `get_distractors` body is
stale). Do not re-run these files: several recreate a stale function body,
and the older ones carry the NULL-permissive `p_user_id != auth.uid()` gate.

| Kept file | Stale object in it | Why it stays |
|---|---|---|
| `elo_functions.sql` | `process_test_submission` (legacy text signature) | only record of `calculate_elo_rating`, `calculate_volatility_multiplier` |
| `phase3_rpc_fixes.sql` | `process_test_submission` (7-arg), `get_distractors` (3-arg) | only record of `can_use_free_test`, `get_token_balance`, `update_skill_attempts_count`, `update_test_attempts_count` |
| `wire_volatility_and_exclude_attempted.sql` | `process_test_submission` (7-arg) | newest record of `get_recommended_test(uuid,integer)` (called by `routes/tests.py`) |
| `partF_question_attempt_results.sql` | `process_test_submission` (8-arg) | only record of table `question_attempt_results` and its indexes |
| `partG_qar_drop_response_time.sql` | `process_test_submission` (8-arg) | only record of the `question_attempt_results.response_time_ms` drop |
| `sec_submission_rpcs_auth_gate.sql` | `process_test_submission` (8-arg) | only record of `test_attempts.elo_reduction_factor` and of the REVOKE/GRANT on the other submission RPCs |
| `prestudy_elo_factor.sql` | `process_test_submission` (9-arg body, replaced by `process_test_submission_set_based_grading.sql`) | only record of `test_attempts.prestudied` |
| `get_quiz_distractors.sql` | `get_quiz_distractors` body (replaced by `get_quiz_distractors_sample_ids_first.sql`) | only record of `pos_class(text)` |
| `phase13_build_daily_session.sql`, `word_upload_slot_scheduling.sql`, `session_module_exclusions_build_daily_session.sql` | `build_daily_session(uuid,smallint,date)` (canonical: `build_daily_session_dt_agreed.sql`) | `week_start_for(date)`; `user_word_watchlist.last_matched_surfaced_at` + its index; `set_new_words_shortfall(...)` |
| `task748_get_recommended_tests_vocab_aware.sql`, `task780_selection_combine_mode.sql` | `get_recommended_tests` / `recommended_tests_ranked` (canonical: `dictation_cap_cjk_word_count.sql`) | `selection_vocab_ability(...)`; the `selection_tuning.value_text` column changes |
| `bkt_vocabulary_tracking.sql` | `get_distractors` (3-arg, dropped by `get_distractors_drop_ambiguous_overload.sql`) | tables `user_vocabulary_knowledge`, `user_flashcards` and the `bkt_*` functions |
| `daily_session_one_topic_per_day.sql` | `build_daily_session(uuid,smallint,date)` → canonical `build_daily_session_dt_windows.sql` (2026-11-17; since superseded by `build_daily_session_dt_agreed.sql`) | Fully superseded: its only object. Marker checked on live: `md5(prosrc)` = `2e1c3732cfe5c311d1588623e6ed9154`, body contains `usable AS (` and no `dt_passage_reference`. |
| `build_daily_session_dt_windows.sql` | `build_daily_session(uuid,smallint,date)` → canonical `build_daily_session_dt_agreed.sql` (2026-11-17, ADR-050) | Fully superseded: its only object. Marker checked on live: `md5(prosrc)` = `43a6350874936f833042b7cef0dfe742` (the new body), body contains `AS agreed`. |

## 2026-11-19 — TASK-1031 (ADR-049 post-cut-over clean-up)

`exercises.content` was dropped live on 2026-11-19 (TASK-1030). The live
`get_practice_session` / `get_review_ahead_items` (6 arguments; `p_include_content` accepted
and ignored) and `exercise_content_commit` (no content column) were checked byte-identical to
`exercise_content_drop_column.sql` step 3: live `md5(prosrc)` `e2f6089f9a57a18fe57be5729aad0658`,
`4043b817a4f4ca8c70e45a1453bde729` and `e2199ec8e7eef96c3599c69b5f46b986`, the md5 of the
bodies in that file. `get_exercise_session` (both overloads), `get_ladder_session`,
`apply_semdisc_notes(jsonb)`, `backup_semdisc_content_20261115`, `semdisc_rewrite_work` and
`uq_exercises_context_free_variant` were checked absent live the same day.

| Archived file | Object | New canonical file | Live marker checked |
|---|---|---|---|
| `get_practice_session_language_scope.sql` | `get_practice_session(uuid,smallint,text,smallint,numeric)` | `exercise_content_drop_column.sql` (step 3e; signature `…, numeric, boolean`) | live prosrc md5 = drop_column.sql body (`e2f6089f…`), checked 2026-11-19; the 5-argument overload this file defines is absent live (cut-over step 3a refused to run while it existed) |
| `practice_review_ahead.sql` | `get_review_ahead_items(uuid,smallint,integer,integer,integer[])` | `exercise_content_drop_column.sql` (step 3e; signature `…, integer[], boolean`) | live prosrc md5 = drop_column.sql body (`4043b817…`), checked 2026-11-19; the 5-argument overload is absent live (step 3a) |
| `exercise_content_session_rpcs.sql` | 6-argument `get_practice_session` / `get_review_ahead_items` (pre-drop bodies, return `content` when asked); DROPs of the 5-argument overloads, `get_exercise_session` ×2, `get_ladder_session` | `exercise_content_drop_column.sql` (step 3e) for the two RPCs; the dropped functions have none | live prosrc md5 = drop_column.sql body (`e2f6089f…`, `4043b817…`), checked 2026-11-19; dropped functions: object dropped live, checked absent 2026-11-19 |
| `exercise_content_session_rpcs_rollback.sql` | the 5-argument `get_practice_session` / `get_review_ahead_items` (recreated) | *(rollback of the file above; invalid after the column drop — its guard refuses without `exercises.content`)* | object dropped live: both 5-argument overloads absent, checked 2026-11-19 |
| `exercise_content_storage_rollback.sql` | DROPs of `exercise_content_begin/commit/live_versions`, `exercise_content_version_seq`, `exercises.content_version`, `exercises.dedupe_key` | *(rollback of `exercise_content_storage.sql`, which stays canonical for those objects; the commit body is `exercise_content_drop_column.sql`)* | invalid after dual writes and the drop: the files are the only copy of the content, and dropping `content_version` would cut every row from its file; live commit prosrc md5 = drop_column.sql body (`e2199ec8…`), checked 2026-11-19 |
| `exercise_content_cutover_step3_20261118.sql` | cut-over step 3 as one file: DELETE of the sense-less rows, DROPs of `apply_semdisc_notes(jsonb)`, `backup_semdisc_content_20261115`, `semdisc_rewrite_work`, `uq_exercises_context_free_variant`, `exercises.content`; `exercise_content_commit`, `get_practice_session`, `get_review_ahead_items` | `exercise_content_drop_column.sql` (step 3; the same function bodies byte for byte) | one-off, applied 2026-11-18/19 in three parts (TASK-1030); live prosrc md5 = drop_column.sql body (all three), checked 2026-11-19; dropped objects: object dropped live 2026-11-19 |
| `phase17_drop_deprecation_wrappers.sql` | DROPs of `get_exercise_session(uuid,smallint,integer,numeric)`, `get_ladder_session(uuid,smallint,integer)` | *(dropped — no canonical)* | object dropped live: both absent, checked 2026-11-19 (the drops were repeated by `exercise_content_session_rpcs.sql`) |

**Not archived, deliberately** (rule #4 — each is still the only repo record of a live
object, although one of its objects is now stale or dropped):

| Kept file | Stale or dropped object in it | Why it stays |
|---|---|---|
| `phase12_get_practice_session.sql` | `get_practice_session` (5-argument body; canonical: `exercise_content_drop_column.sql`) | only record of `ladder_compute_priority(...)`, which the live `get_practice_session` calls |
| `phase9_get_exercise_session.sql` | `get_exercise_session(uuid,smallint,integer)` (dropped live) | only record of `exercise_type_phase_weight`, `tier_window_for_p_known`, `tier_to_phase` |
| `phase8_momentum_bands.sql` | `get_ladder_session(uuid,smallint,integer)` (dropped live) | only record of `ladder_get_family`, `ladder_get_ring`, `ladder_ring_families`, `ladder_compute_p_known`, `fsrs_schedule_review`, the `user_word_ladder` columns `family_confidence`, `gates_passed`, `current_ring` and more |
| `task743_context_free_exercise_caps.sql` | `uq_exercises_context_free_variant` (dropped live 2026-11-19; replaced by `uq_exercises_context_free_variant_v2` in `exercise_content_drop_column.sql`) | only record of `dim_exercise_types.context_class` |
| `exercise_content_storage.sql` | `exercise_content_commit` (pre-drop body; canonical: `exercise_content_drop_column.sql`) | only record of `exercises.content_version`, `exercises.dedupe_key`, `exercise_content_version_seq`, `exercise_content_begin`, `exercise_content_live_versions` and the bucket row |
| `exercise_content_drop_column.sql` | — | canonical for `exercise_content_commit`, the two session RPCs and `uq_exercises_context_free_variant_v2` |
| `exercise_content_drop_column_rollback.sql` | the pre-drop RPC bodies (a rollback) | the only rollback of the cut-over; its header now says a rollback also needs a refill of `exercises.content` from Storage, and the code before TASK-1031 |
| `calibration_pronunciation_mode.sql` | `calibration_normalise_pronunciation(text,smallint)`, `calibration_syllable_count(text,smallint)` (canonical once applied: `calibration_zh_normaliser_fix.sql`, TASK-1074; live marker: `search_path=public, pg_temp` in proconfig and `̄((?:[aeiou]` in the body — not applied as of 2026-11-19, live md5 of the defs `fa58fb2f…` / `ae9ee1ce…` = the old bodies) | only record of `calibration_display_pronunciation`, `pronunciation_distractors`, `idx_dim_word_senses_pronunciation_lookup` and `calibration_sessions.mode` |

## 2026-11-23 — spent one-shot and stale rollback files (database review F-23 / F-24)

Moved so they cannot be run by mistake from the canonical directory. Neither defines an
object that is live: one is a data wipe, the other a rollback whose forward file is live.

| Archived file | Object | New canonical file | Live marker checked |
|---|---|---|---|
| `phase13_wipe_user_state_for_launch.sql` | one-shot `TRUNCATE ... RESTART IDENTITY CASCADE` of the 12 user-progress tables (no object defined) | *(none — data operation)* | one-off, applied 2026-05-21 (wiki/log.md); re-running would erase every learner's ratings, knowledge, ladder, attempts and study plans. Checked 2026-11-23 that the file creates no object |
| `latency_2026_11_db_rollback.sql` | rollback of `latency_2026_11_db.sql`: old `resolve_plan_timezone(text)`, `DROP TABLE tz_names`, recreate 4 duplicate indexes, drop the FK indexes | `latency_2026_11_db.sql` (stays canonical) | forward file is live: `tz_names` has 1,194 rows and the live `resolve_plan_timezone` body reads `tz_names` (2026-11-23). Still the only rollback of that file; to use it, run it from here |

**Not archived, deliberately:**

| Kept file | Why it stays |
|---|---|
| `archive_unused_modules_2026_09_21.sql` | spent one-shot (applied 2026-09-22; its `TRUNCATE public.llm_calls` and DROPs cannot recur because its first guard raises on 0 conversation exercises), but rule #4: it is the only repo record of the live `exercises.chk_source_fk` definition (`word_sense_id` / `corpus_collocation_id` only) and of the column drops on `exercises` |
| `exercise_content_drop_column_rollback.sql` | `tests/test_exercise_content_migration_cutover.py` requires it in `migrations/`; a STALE warning was added at the top of the file instead |
| `task998_classifier_drill_levels_rollback.sql` | `tests/test_classifier_drill_levels.py` reads it from `migrations/`; a STALE warning was added at the top of the file instead |

## 2026-11-23 — schema/prompt files of modules dropped live (database review F-22)

Every object these files create was dropped by `archive_unused_modules_2026_09_21.sql`
(applied 2026-09-22) and is absent live. Re-running them would `DROP ... CASCADE` (where
they do) and recreate the tables, policies with `USING (true)`, client grants and prompt
rows of retired modules.

| Archived file | Object | New canonical file | Live marker checked |
|---|---|---|---|
| `listening_lab_schema.sql` | tables `listening_lab_passages`, `listening_lab_sessions` (+ indexes, policies, grants); `dim_test_types` row `listening_lab`; `questions.pool_source`, `chk_questions_pool_source`, `idx_questions_test_pool` | *(dropped — no canonical)* | object dropped live: both tables, the `listening_lab` test type, the `questions.pool_source` column, the constraint and the index are absent (2026-11-23) |
| `mystery_mode_tables.sql` | tables `mysteries`, `mystery_scenes`, `mystery_questions`, `mystery_progress`, `mystery_attempts`, `mystery_skill_ratings` (+ indexes, policies, grants); `dim_test_types` row `mystery` | *(dropped — no canonical)* | object dropped live: all six tables and the `mystery` test type absent (2026-11-23) |
| `mystery_prompt_templates.sql` | `prompt_templates` rows `mystery_*` | *(dropped — no canonical)* | 0 `prompt_templates` rows with `task_name ILIKE 'mystery%'` (2026-11-23) |
| `scenario_generation_prompts.sql` | `prompt_templates` rows `scenario_batch_generation` (conversations module) | *(dropped — no canonical)* | 0 rows with `task_name ILIKE 'scenario%'` (2026-11-23) |
| `update_scenario_prompts_numeric_keys.sql` | `prompt_templates` rows `scenario_batch_generation` (update) | *(dropped — no canonical)* | as above |

**Not archived, deliberately:** `conversation_generation_tables.sql` (tables `personas`,
`persona_pairs`, `scenarios`, `conversations`, `conversation_domains`,
`conversation_generation_queue`, `exercises.conversation_id`, `dim_languages.conversation_model`,
all absent live 2026-11-23). It is listed in `HISTORICAL_RLS_FILES` of
`tests/test_migration_security_lint.py`, whose staleness test requires every listed file in
`migrations/`; moving it needs that entry removed in the same change (outside this
migrations-only package). It also holds the only `ALTER TYPE exercise_source_type ADD VALUE
'conversation'`; the enum label is still live (labels cannot be dropped).

## 2026-11-23 — get_quiz_distractors_batch (drop pending)

| Archived file | Object | New canonical file | Live marker checked |
|---|---|---|---|
| `get_quiz_distractors_batch.sql` | `get_quiz_distractors_batch(integer[],smallint,integer,smallint[])` | *(to be dropped by `drop_get_quiz_distractors_batch.sql`; the recreate is `drop_get_quiz_distractors_batch_rollback.sql`)* | **still live when archived**: body md5 (no comments/whitespace) `6278cbcaa21d1e3dcc319ce1b247c8e9` = this file, 2026-11-23. Archived ahead of the drop at the developer's request; until the drop is applied the live definition is recorded in the rollback file |

## 2026-11-23 — word_quiz_retake_fallback.sql (never applied, unsafe as written)

| Archived file | Object | New canonical file | Live marker checked |
|---|---|---|---|
| `word_quiz_retake_fallback.sql` | `get_word_quiz_candidates(uuid,integer[],smallint,integer)` (tiered retake fallback) | `word_quiz_retake_fallback_hardened.sql` (same query logic, body md5 `d2d821195ae59177987bc518cf1d5c6c`, plus STABLE / SECURITY DEFINER / pinned search_path / service_role-only grant) — **pending a developer decision, not applied** | never applied: live body md5 `7670f2d5b030e5944aa3b182d8a98d90` = `phase6_security_hardening.sql`, no `Tier 2` in prosrc (2026-11-23). Archived because applying it as written would strip SECURITY DEFINER and the pinned search_path |

## 2026-12-01 — build_daily_session_dt_agreed.sql (superseded by the surface-pool cap)

| Archived file | Object | New canonical file | Live marker checked |
|---|---|---|---|
| `build_daily_session_dt_agreed.sql` | `build_daily_session(uuid,smallint,date)` (the only object it defined) | `surface_pool_cap_build_daily_session.sql` (applied 2026-12-01) | `surface_pool` present in `prosrc`; `md5(replace(prosrc, E'\r\n', E'\n'))` = `a6996f445144e14c04e9392c80a818c3`, the new file's body. Kept, not archived: `fsrs_review_day_aest.sql` (seven other functions), `phase13_build_daily_session.sql` (`week_start_for`, `test_time_estimate`), `session_module_exclusions_build_daily_session.sql` (`set_new_words_shortfall`), `word_upload_slot_scheduling.sql` (watchlist index and column), and the rollback files. |

## 2026-12-01 — measured time estimates and 10-card flashcard blocks

| Archived file | Object | New canonical file | Live marker checked |
|---|---|---|---|
| `surface_pool_cap_build_daily_session.sql` | `build_daily_session(uuid,smallint,date)` (the only object it defined) | `flashcard_block_size_10_build_daily_session.sql` (applied 2026-12-01) | `c_cards_per_block constant int := 10;` present in `prosrc`; `md5(replace(prosrc, E'\r\n', E'\n'))` = `add7bdbee714be91f5d699e92ee00ce3`, the new file's body. Its rollback file stays in `migrations/` beside the new one's. |
| `phase13_refresh_practice_time_estimates.sql` | `refresh_practice_time_estimates()` (the only object it defined) | `measured_time_estimates.sql` (applied 2026-12-01) | `is_time_estimate_excluded` present in `prosrc`; `md5(replace(prosrc, E'\r\n', E'\n'))` = `26a92cc474d7550d0f67e41911c522ad`, the new file's body (the file archived here is the previous body, LF md5 `13b587c8b54c6352bb52872ca65d39ba`). Also removed from `HISTORICAL_DEFINER_FILES` in `tests/test_migration_security_lint.py`, which fails on a stale entry. |

## 2026-12-21 — pre-v6 DT taxonomy/rubric seed files (flag-removal Phase 2, file-only)

Each file seeds exactly one version row (`dt_taxonomy_version` /
`dt_rubric_version`) and defines no function, table, or column, so rule #4
(multi-object files) does not apply. The v6 rows are the canonical seeds and
stay in `migrations/` (`dt_taxonomy_v6_seed.sql` +
`dt_taxonomy_v6_activate.sql`, applied live 2026-11-14 per that file's header;
`dt_rubric_v6_seed.sql`, applied live 2026-08-10 per `wiki/log.md`). Re-running
any file below would re-activate a superseded version (the v2–v5 taxonomy and
v2/v4/v5 rubric seeds deactivate every other row), which is why they move out
of the canonical directory. **Not probed against live in this session** — the
marker to check is `SELECT version FROM public.dt_taxonomy_version WHERE
is_active;` and the same for `dt_rubric_version`, both expecting `6`.

Tests that parse these seeds as historical fixtures (cross-version equality,
v5-vs-v6 subtype/meta comparisons, gold-seed scoring pins) and
`scripts/build_dt_taxonomy_v6.py` (which copies v5 `subtype_meta` for
historical aliases) were repointed at `migrations/archive/…` in the same
change; no test was deleted. The `dt_rubric_v*_seed.sql` glob in
`tests/test_dual_translation_gold_seed_helper.py` now sees only the canonical
v6 seed, which carries the pinned scoring keys, so that pin still bites.

| Archived file | Object | New canonical file | Marker checked |
|---|---|---|---|
| `dt_taxonomy_v1_seed.sql` | `dt_taxonomy_version` version 1 row | `dt_taxonomy_v6_seed.sql` + `dt_taxonomy_v6_activate.sql` | v6 activation applied live 2026-11-14 (activate file header); live active-version probe not run this session, expect 6 |
| `dt_taxonomy_en_seed.sql` | `dt_taxonomy_version` version 2 row | `dt_taxonomy_v6_seed.sql` + `dt_taxonomy_v6_activate.sql` | as above |
| `dt_taxonomy_ja_seed.sql` | `dt_taxonomy_version` version 3 row | `dt_taxonomy_v6_seed.sql` + `dt_taxonomy_v6_activate.sql` | as above |
| `dt_taxonomy_zh_seed.sql` | `dt_taxonomy_version` version 4 row | `dt_taxonomy_v6_seed.sql` + `dt_taxonomy_v6_activate.sql` | as above |
| `dt_taxonomy_v5_seed.sql` | `dt_taxonomy_version` version 5 row | `dt_taxonomy_v6_seed.sql` + `dt_taxonomy_v6_activate.sql` | as above; v5 row stays in the table inactive (activate file header) |
| `dt_rubric_v1_seed.sql` | `dt_rubric_version` version 1 row | `dt_rubric_v6_seed.sql` | v6 applied live 2026-08-10 (`wiki/log.md`); live active-version probe not run this session, expect 6 |
| `dt_rubric_v2_seed.sql` | `dt_rubric_version` version 2 row | `dt_rubric_v6_seed.sql` | as above |
| `dt_rubric_v4_seed.sql` | `dt_rubric_version` version 4 row | `dt_rubric_v6_seed.sql` | as above |
| `dt_rubric_v5_seed.sql` | `dt_rubric_version` version 5 row | `dt_rubric_v6_seed.sql` | as above |

**Not archived, deliberately:** `dt_taxonomy_v6_seed.sql`,
`dt_taxonomy_v6_activate.sql`, `dt_taxonomy_v6_columns.sql`,
`dt_taxonomy_v6_rollback.sql` and `dt_rubric_v6_seed.sql` (the canonical v6
record and its rollback), and `dt_rewrite_history_v6.sql` (not a seed file;
outside this change).

## 2026-12-22 — database audit, S4

| Archived file | Object | New canonical file | Marker checked |
|---|---|---|---|
| `get_quiz_distractors_sample_ids_first.sql` | `get_quiz_distractors(integer,smallint,integer,smallint)` | `get_quiz_distractors_shuffle_headwords.sql` | live body hash equals the new file's (`words AS MATERIALIZED` present); re-run this file to roll back |

## 2026-12-23 — apply sheets (TASK-1370)

`PENDING-2026-11-23.md`, `PENDING-2026-11-27.md` and `PENDING-2026-11-28.md` are the runbooks of three migration packages. Every migration they list is live. The `.sql` files they name are still in `migrations/` unless a row above says otherwise.

## 2026-12-27 — stated level (ADR-094)

`stated_level_ability.sql` applied live; the live bodies of its six functions hash equal to the file's.

| Archived file | Defined object | Now lives in (canonical) | Live marker checked |
|---|---|---|---|
| `prestudy_plan_inputs_definition_mode.sql` (+`_rollback`) | `prestudy_plan_inputs(uuid,smallint,uuid[])` | `stated_level_ability.sql` | live body hash equals the new file's (`'stated_level'` key present) |
| `task747_apply_calibration_to_skill_ratings.sql` | `apply_calibration_to_skill_ratings(uuid,smallint)` | `stated_level_ability.sql` | live body hash equals the new file's (`'stated_level_seed'` in G6) |
| `task748_get_recommended_tests_vocab_aware.sql` | `selection_vocab_ability(uuid,smallint,timestamptz)`, `recommended_tests_ranked(uuid,smallint,smallint,numeric,timestamptz)`; `get_recommended_tests(uuid,smallint,smallint)` | `stated_level_ability.sql`; `dictation_cap_cjk_word_count.sql` | live body hashes equal the canonical files' |

## 2026-12-27 — prestudied retry at half weight (TASK-1392)

| Archived file | Defined object | Now lives in (canonical) | Live marker checked |
|---|---|---|---|
| `process_test_submission_set_based_grading.sql` | `process_test_submission(uuid,uuid,smallint,smallint,jsonb,boolean,uuid,boolean,boolean)` | `prestudied_retry_half_weight.sql` | live body hash equals the new file's (`Prestudied retry (TASK-1392)` in the retry branch) |

## 2026-12-27 — due words counted as words (TASK-1394)

| Archived file | Defined object | Now lives in (canonical) | Live marker checked |
|---|---|---|---|
| `new_word_drill_governor.sql` | `review_governor_state(uuid,smallint,date)` | `review_due_words.sql` | live body hash equals the new file's (`due_words` in the result) |

`fsrs_review_day_aest.sql` and `practice_review_overdue_ladder.sql` also hold an older body of `review_governor_state` / `practice_due_breakdown`; they stay because they define other live objects.
