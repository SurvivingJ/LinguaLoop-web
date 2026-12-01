---
title: Study Plans — Technical Specification
type: feature-tech
status: complete
prose_page: ./study-plans.md
last_updated: 2026-12-01
dependencies:
  - "migrations/phase13_dim_study_plan_templates.sql — templates seed"
  - "migrations/phase13_dim_study_goals.sql — empty in V1"
  - "migrations/phase13_test_attempts_duration.sql — started_at + duration_ms"
  - "migrations/phase13_daily_test_loads_targets.sql — daily_session_targets jsonb"
  - "migrations/phase13_user_study_plans.sql"
  - "migrations/phase13_weekly_plan_states.sql"
  - "migrations/phase13_apply_study_plan_template.sql, phase13_compute_weekly_plan_helpers.sql, phase13_build_daily_session.sql (+ later build_daily_session_*.sql revisions), phase18_practice_time_seconds.sql (record_session_progress)"
  - "services/study_plan_service.py"
  - "services/study_plan_settings.py and routes/study_plan.py — /api/study-plan endpoints"
  - "services/study_session/ and routes/study_session.py — the daily queue (see [[features/study-session-package.tech]])"
  - "services/test_service.py — get_or_create_daily_load routing"
  - "web/scheduler.py — cron registration (init_scheduler)"
  - "user_skill_ratings, user_word_ladder, user_vocabulary_knowledge, user_flashcards (read)"
  - "daily_test_loads, daily_test_load_items, test_attempts, exercise_attempts (read/write)"
breaking_change_risk: medium
open_questions:
  - "The ADR-013 rollout steps and the config block below are the 2026-05 design; STUDY_PLAN_ENABLED now defaults to true in config.py (env STUDY_PLAN_ENABLED=false rolls back). The Tier-C constants STUDY_PLAN_TIER_C_* are not defined in config.py at commit 0d345e98; where the alphas live now was not traced in this pass."
---

# Study Plans — Technical Specification

## Plannable-surface boundary

Canonical reference for **which surfaces the planner owns**. Decided in
[[decisions/ADR-021-plannable-surface-boundary]] (2026-08-07); resolves finding F11 of
[[algorithms/daily-session-implementation-analysis.tech]].

| Surface | In planner? | Rationale |
|---|---|---|
| `listening` | ✅ live | Core test skill; ELO-rated. |
| `reading` | ✅ live | Core test skill; ELO-rated. |
| `dictation` | ✅ live | ELO-rated; feeds per-word BKT. Transcript cap scales with tier (TASK-715). |
| `pinyin` | ✅ live | ZH-only; ELO-rated. |
| `pitch_accent` | ✅ live | JA-only; ELO-rated. |
| `classifier_drill` | ✅ live | ZH-only; sentinel-test ELO pattern. |
| Practice (acq + maint) | ✅ live | The Practice budget; chunked ≤10 min by the runner. |
| `flashcards` | ✅ live (TASK-714, 2026-08-07) | FSRS reviews are due-driven and inherently daily — the largest source of under-counted study time. Queue `kind='flashcards'`; one slot = one block of 15 due cards @ 7.0 min. |
| `dual_translation` | ✅ live (TASK-714, 2026-08-07) | Graded production work competing directly with test time; excluding it makes the Tests budget dishonest. Queue `kind='dual_translation'`; one slot = one passage @ 12.0 min. |

> **Removed features (2026-11-23).** ADR-021 also listed `listening_lab` and `mystery` as
> deliberately outside the planner. Both features were removed from the codebase on 2026-11-23
> (TASK-1227): neither is a `dim_test_types.type_code` row (live check 2026-11-23: the table holds
> classifier_drill, counter_drill, dictation, grammar, listening, pinyin, pitch_accent, reading,
> speaking, vocabulary, writing), and the `UNPLANNED_TEST_TYPES` constant and its four guard tests
> in `tests/test_plannable_surfaces.py` were deleted with them.

> ⚠️ **Adding a surface requires seeding its time estimate.** `test_time_estimate(p_skill text)`
> COALESCEs `dim_test_types.expected_minutes_p50` (NULL for all 12 type codes as of 2026-08-07)
> onto hardcoded per-skill constants ending in a catch-all **`ELSE 5.0`**. A new surface omitted
> from that CASE is budgeted at 5 min/item silently, with no error. Seed it in **both**
> `Config.TEST_TYPE_MINUTES` (Tier B sizes the week from it) and the SQL CASE (Tier C sizes the
> day from it) — `tests/test_plannable_surfaces.py` asserts the two agree, because a divergence
> means the week never fits its own days.

### How a non-test surface is planned (TASK-714)

`flashcards` / `dual_translation` are **not** `dim_test_types` rows and never resolve to an
ELO-rated `tests` row, so they ride a plannable *kind* rather than a new type code:

1. **Budget.** They are ordinary `weekly_plan_states.target_counts` keys — Tier B does not care
   what a key means. In `build_daily_session` the candidate rows are tagged
   `kind='surface'` instead of `kind='test'`; the greedy value-per-minute loop treats both
   identically, so surfaces **compete for the same minutes** as tests rather than adding to them.
   *(2026-12-01, [[tasklist/planner-surface-fixes.tasks]])* Two guards, because a surface that is never
   reached otherwise inflates and then wastes budget: (a) the weekly **carry-over skips surfaces**
   (`_carry_over_tests`: `next = base + 0.5 x last` doubled an unserved flashcards target, 7 -> 21 blocks a week,
   TASK-1298, live in code) and a **test's carry-over is capped at the allocator's ceiling** (`count_ceiling` =
   1.5 x template; reading 4 -> 16 over eight idle weeks became at most 9, TASK-1304, live in code); (b) the daily
   pass **caps each surface at its pool** (due flashcards / 10, servable passages) *before* budgeting, so blocks
   that do not exist are never reserved and the freed minutes go to tests (TASK-1299,
   `migrations/archive/surface_pool_cap_build_daily_session.sql` (now archived), **applied 2026-12-01** after a real-data run: on the
   owner's week with measured minutes the old logic reserved 17 flashcard blocks against a pool of 1 and lost 11.2
   of 11.9 minutes; the new logic planned 1 block, all 5 translations and 1 test with nothing lost). The pool is
   stored as `daily_session_targets.surface_pool`. The seeds that rank surfaces (7 and 12 minutes) were 10–14 times
   too high; [[decisions/ADR-075-measured-time-estimates]] (accepted and **applied 2026-12-01**) replaces them with
   the measured p75 itself (no blend with the seed; minimum 8 samples, else the seed; the test account is never a
   sample), stored in `surface_time_estimates`, read by the SQL and Python `test_time_estimate` after the test-type P50
   and before the seed, refreshed nightly at 04:07 UTC. Live values on first run: flashcards **0.33 min per block** (52
   reviews), translation **1.54 min per passage** (8 samples). Flashcards are **10-card blocks** (SQL
   `c_cards_per_block`, `_FLASHCARD_CARDS_PER_BLOCK`; seed 4.7 min), divided **evenly over every gap** of the session
   by `_interleave_flashcards` (T tests give T + 1 gaps: start, after each test, end; block k goes to gap
   floor(k x (T + 1) / m)), and never between a pre-study block and its test. The SQL is live (TASK-1303); the Python
   has to be deployed.
2. **Hydrate.** Surfaces skip `get_recommended_tests` and clamp to their own pool — due
   `user_flashcards` (÷10, rounded up) and `dt_passage` rows `/api/dual-translation/next` can
   actually serve. They never enter `chosen_tests`, so `test_ids`, `daily_test_load_items`, the
   ELO path and the retry/replay machinery are untouched.
3. **Report.** Hydrated counts land in `daily_session_targets.surface_counts`, and both
   requested/hydrated join the TASK-702 shortfall maps, so `_log_hydration_shortfalls` covers
   them with no change.
4. **Serve.** `services/study_session/queue.py` (called from `routes/study_session.py`) expands `surface_counts` into queue items
   (`flashcards_1`, `dual_translation_1`, …) (`services/study_session/queue.py::build_surface_items`); `static/js/session/player_registry.js` dispatches on `item.kind`.
5. **Complete.** `POST /api/study-session/complete-block` calls `record_session_progress` with
   `p_kind='surface'` and a deterministic uuid5 over (user, language, date, block) — surfaces
   have no `test_attempts` row, and the uuid5 makes a retried POST dedupe inside the RPC.

> ⚠️ **The weekly total is clamped to `daily_minutes * 7`.** Counting these surfaces adds real
> minutes to `total_weekly_minutes`, and `today_budget` derives from it — so without the clamp,
> counting previously-invisible study time would have *lengthened* the learner's day instead of
> making the existing day honest.

## Architecture Overview

```
                  ┌────────────────────────────────────┐
                  │  user_study_plans (per language)   │
                  │  template_id, daily_minutes,       │
                  │  weekday_shape, overrides, tz      │
                  └─────────────────┬──────────────────┘
                                    │
              ┌─────────────────────┴───────────────────┐
              │                                          │
   ┌──────────▼──────────┐                    ┌─────────▼──────────┐
   │ Tier B (weekly)     │                    │ Tier C (daily)      │
   │ compute_weekly_plan │                    │ build_daily_session │
   │ Cron: Sun 23:00 UTC │                    │ Lazy: first req/day │
   │                     │                    │                     │
   │ Reads:              │                    │ Reads:              │
   │  user_skill_ratings │                    │  weekly_plan_states │
   │  user_word_ladder   │                    │  daily_test_loads   │
   │  user_vocabulary_*  │                    │   (last 3 days)     │
   │  user_flashcards    │                    │                     │
   │  test_attempts(28d) │                    │ Writes:             │
   │                     │                    │  daily_test_loads   │
   │ Writes:             │                    │   .test_ids         │
   │  weekly_plan_states │                    │   .daily_session_   │
   │                     │                    │     targets jsonb   │
   └─────────────────────┘                    └─────────────────────┘
                                                       │
                                ┌──────────────────────┴───┐
                                │                          │
                       ┌────────▼────────┐       ┌────────▼─────────┐
                       │ Tests surface   │       │ Practice Engine  │
                       │ get_or_create_  │       │ get_practice_    │
                       │ daily_load      │       │ session reads    │
                       │ (reads test_ids)│       │ daily_session_   │
                       │                 │       │ targets minutes  │
                       └─────────────────┘       └──────────────────┘
                                                       │
                                                       │ each submit:
                                                       │
                                            ┌──────────▼───────────┐
                                            │ record_session_      │
                                            │ progress             │
                                            │ updates weekly_plan_ │
                                            │ states counters      │
                                            └──────────────────────┘
```

## Schema

### New columns on existing tables

```sql
-- migrations/phase13_test_attempts_duration.sql (was 005)
ALTER TABLE test_attempts
  ADD COLUMN started_at  timestamptz,
  ADD COLUMN duration_ms integer
    CHECK (duration_ms IS NULL OR (duration_ms > 0 AND duration_ms < 3600000));

-- migrations/phase13_daily_test_loads_targets.sql (was 006)
ALTER TABLE daily_test_loads
  ADD COLUMN daily_session_targets jsonb;
-- jsonb shape:
-- { "practice_maintenance_min": int, "practice_acquisition_min": int,
--   "resolver_solved_at": timestamptz, "objective_value": numeric }

-- migrations/phase12_user_exercise_sessions_columns.sql (was 007)
ALTER TABLE user_exercise_sessions
  ADD COLUMN mode           text CHECK (mode IN ('acquisition','maintenance','auto')),
  ADD COLUMN target_minutes smallint;

-- migrations/phase13_dim_test_types_p50.sql (was 008)
ALTER TABLE dim_test_types
  ADD COLUMN expected_minutes_p50 numeric(4,1);
```

### New tables

```sql
-- migrations/phase13_dim_study_plan_templates.sql (was 003)
CREATE TABLE dim_study_plan_templates (
  template_id                smallint PRIMARY KEY,
  language_id                smallint NOT NULL REFERENCES dim_languages(id),
  daily_minutes              smallint NOT NULL,
  weekly_test_counts         jsonb    NOT NULL,
  practice_total_minutes     smallint NOT NULL,
  base_maintenance_share     numeric(3,2) NOT NULL DEFAULT 0.30,
  practice_minutes_flex_pct  numeric(3,2) NOT NULL DEFAULT 0.25,
  is_default                 boolean  NOT NULL DEFAULT false,
  UNIQUE (language_id, daily_minutes)
);

-- Seed: Chinese
INSERT INTO dim_study_plan_templates VALUES
  (101, 1, 30, '{"reading":6,"listening":5,"dictation":2,"pinyin":1,"measure_word":1}',  90, 0.30, 0.25, true ),
  (102, 1, 45, '{"reading":8,"listening":7,"dictation":3,"pinyin":2,"measure_word":1}', 135, 0.30, 0.25, false),
  (103, 1, 60, '{"reading":10,"listening":9,"dictation":4,"pinyin":2,"measure_word":2}',180, 0.30, 0.25, false);
-- Japanese
INSERT INTO dim_study_plan_templates VALUES
  (201, 3, 30, '{"reading":6,"listening":6,"dictation":2,"pitch_accent":1}',  95, 0.30, 0.25, true ),
  (202, 3, 45, '{"reading":8,"listening":8,"dictation":3,"pitch_accent":2}', 140, 0.30, 0.25, false),
  (203, 3, 60, '{"reading":11,"listening":10,"dictation":4,"pitch_accent":3}',185, 0.30, 0.25, false);
-- English
INSERT INTO dim_study_plan_templates VALUES
  (301, 2, 30, '{"reading":7,"listening":6,"dictation":2}', 100, 0.30, 0.25, true ),
  (302, 2, 45, '{"reading":10,"listening":8,"dictation":3}',150, 0.30, 0.25, false),
  (303, 2, 60, '{"reading":13,"listening":11,"dictation":4}',200, 0.30, 0.25, false);

-- migrations/phase13_dim_study_goals.sql (was 004) (V2 placeholder; empty in V1)
CREATE TABLE dim_study_goals (
  goal_id      smallint PRIMARY KEY,
  goal_type    text NOT NULL,
  target_value text,
  target_date  date,
  language_id  smallint REFERENCES dim_languages(id)
);

-- 009_create_user_study_plans.sql
CREATE TABLE user_study_plans (
  user_id                  uuid     NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  language_id              smallint NOT NULL REFERENCES dim_languages(id),
  template_id              smallint NOT NULL REFERENCES dim_study_plan_templates(template_id),
  daily_minutes            smallint NOT NULL CHECK (daily_minutes BETWEEN 10 AND 180),
  weekday_shape            jsonb    NOT NULL DEFAULT '[1,1,1,1,1,1,1]'::jsonb,
  skill_weight_overrides   jsonb    NOT NULL DEFAULT '{}'::jsonb,
  goal_id                  smallint REFERENCES dim_study_goals(goal_id),
  timezone                 text     NOT NULL DEFAULT 'UTC',
  created_at               timestamptz NOT NULL DEFAULT NOW(),
  updated_at               timestamptz NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, language_id)
);

-- 010_create_weekly_plan_states.sql
CREATE TABLE weekly_plan_states (
  user_id                       uuid     NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  language_id                   smallint NOT NULL REFERENCES dim_languages(id),
  week_start_date               date     NOT NULL,                 -- Monday
  target_counts                 jsonb    NOT NULL,
  completed_counts              jsonb    NOT NULL DEFAULT '{}'::jsonb,
  practice_target_minutes       smallint NOT NULL,
  practice_completed_maint_sec  int      NOT NULL DEFAULT 0,   -- seconds ledger (source of truth); TASK-701
  practice_completed_acq_sec    int      NOT NULL DEFAULT 0,
  practice_completed_maint_min  smallint NOT NULL DEFAULT 0,    -- ROUND(sec/60), derived read for the resolver
  practice_completed_acq_min    smallint NOT NULL DEFAULT 0,
  maintenance_share             numeric(3,2) NOT NULL,
  acquisition_share             numeric(3,2) NOT NULL,
  total_weekly_minutes          smallint NOT NULL,
  session_progress_log          jsonb    NOT NULL DEFAULT '{}'::jsonb,
  computed_at                   timestamptz NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, language_id, week_start_date)
);

CREATE INDEX idx_weekly_plan_states_week ON weekly_plan_states (week_start_date);
```

### Migration sequence

| # (design order) | File at commit 0d345e98 | Purpose |
|---|---|---|
| 001 | `migrations/phase12_dim_exercise_types.sql` | Create + backfill from `exercises.exercise_type DISTINCT` |
| 002 | `migrations/phase12_dim_practice_modes.sql` | Create + seed 3 rows |
| 003 | `migrations/phase13_dim_study_plan_templates.sql` | Create + seed 9 rows (3 langs × 3 buckets) |
| 004 | `migrations/phase13_dim_study_goals.sql` | Create (empty) |
| 005 | `migrations/phase13_test_attempts_duration.sql` | Add `started_at`, `duration_ms` |
| 006 | `migrations/phase13_daily_test_loads_targets.sql` | Add `daily_session_targets jsonb` |
| 007 | `migrations/phase12_user_exercise_sessions_columns.sql` | Add `mode`, `target_minutes` |
| 008 | `migrations/phase13_dim_test_types_p50.sql` | Add `expected_minutes_p50` |
| 009 | `migrations/phase13_user_study_plans.sql` | Create |
| 010 | `migrations/phase13_weekly_plan_states.sql` | Create + index |

**Pre-launch wipe (revised 2026-05-22 — supersedes backfill per plan R4.2 and [[decisions/ADR-013-global-feature-flag-rollout]])**

Run **once** against the target DB right before flipping `Config.STUDY_PLAN_ENABLED = True`. Drops all per-user state so the new flow starts on a clean slate. Reference data (`dim_*`, `tests`, `questions`, `exercises`, `word_assets`, packs, auth) is untouched.

```sql
-- migrations/archive/phase13_wipe_user_state_for_launch.sql
BEGIN;
TRUNCATE TABLE
    public.user_skill_ratings,
    public.user_vocabulary_knowledge,
    public.user_word_ladder,
    public.user_flashcards,
    public.user_exercise_sessions,
    public.user_exercise_history,
    public.daily_test_load_items,
    public.daily_test_loads,
    public.test_attempts,
    public.exercise_attempts,
    public.user_study_plans,
    public.weekly_plan_states
RESTART IDENTITY CASCADE;
COMMIT;
```

After the wipe:
- New signups create `user_study_plans` rows via onboarding → `apply_study_plan_template` RPC.
- Any leftover users without plan rows fall through to legacy `_compute_daily_load` (handled in `services/test_service.py::get_or_create_daily_load`).
- No `INSERT … ON CONFLICT DO NOTHING` backfill is needed; the original backfill SQL is reproduced below as reference-only (the author's local plan file is not in the repository) for possible future scenarios where we want to seed plans for inherited users.

<details><summary>Reference-only backfill SQL (do NOT run during pre-launch rollout)</summary>

```sql
INSERT INTO user_study_plans (user_id, language_id, template_id, daily_minutes,
                              weekday_shape, skill_weight_overrides, goal_id, timezone)
SELECT u.id, l.id, t.template_id, 30, '[1,1,1,1,1,1,1]'::jsonb, '{}'::jsonb, NULL, 'UTC'
FROM (SELECT DISTINCT user_id AS id
        FROM test_attempts WHERE created_at > NOW() - INTERVAL '30 days') u
CROSS JOIN (SELECT id FROM dim_languages WHERE is_active) l
JOIN dim_study_plan_templates t
  ON t.language_id = l.id AND t.is_default = true
ON CONFLICT (user_id, language_id) DO NOTHING;
```
</details>

## RPC: `apply_study_plan_template`

```sql
CREATE OR REPLACE FUNCTION public.apply_study_plan_template(
  p_user_id uuid, p_language_id smallint, p_template_id smallint
) RETURNS user_study_plans
LANGUAGE sql AS $$
  INSERT INTO user_study_plans (user_id, language_id, template_id, daily_minutes)
  SELECT p_user_id, p_language_id, p_template_id, t.daily_minutes
  FROM dim_study_plan_templates t WHERE t.template_id = p_template_id
  ON CONFLICT (user_id, language_id) DO UPDATE
    SET template_id = EXCLUDED.template_id,
        daily_minutes = EXCLUDED.daily_minutes,
        updated_at = NOW()
  RETURNING *;
$$;
```

## RPC: `compute_weekly_plan` (Tier B)

> **2026-10-12 (planned):** `user_study_plans.excluded_modules` is applied to the template before allocation via `apply_module_exclusions` — see [[features/session-modules.tech]] / [[decisions/ADR-032-session-module-exclusion]].
>
> **2026-10-13 (planned, revised (b)):** `rebalance_practice` sizes the practice pool (flex plus clamp, as before) and the review share by due pressure; in-budget new-word minutes are `min(quota minutes, practice pool − review)` (`acq_target_minutes`). `maintenance_share`/`acquisition_share` are persisted as derived values (the relaxed CHECK allows 1.0/0.0). New-word volume is the learner-set `user_study_plans.new_words_per_day` quota (`new_words_target`, `new_words_completed`, tail statistics); `budget_scope='tests_only'` or a `practice` exclusion moves all review and new words to an optional tail. There is no extra pool and no scale-up of tests — see [[features/session-budget-settings.tech]] / [[decisions/ADR-033-budget-scope-and-new-word-budget]].

Implementation in PL/pgSQL or Python (`services/study_plan_service.py`); pseudocode-equivalent in [[algorithms/study-plan-adaptation.tech]]. Idempotent (R3.8):

```sql
CREATE OR REPLACE FUNCTION public.compute_weekly_plan(
  p_user_id uuid, p_language_id smallint, p_week_start date
) RETURNS jsonb
```

Returns the upserted `weekly_plan_states` row as jsonb.

PK `(user_id, language_id, week_start_date)` guarantees one row per week. Re-running mid-week with changed inputs (e.g. new ELO from a Tuesday test) UPSERTs new `target_counts`, but `completed_counts`, `practice_completed_*_min`, and `session_progress_log` are preserved by the conditional UPDATE.

## RPC: `build_daily_session` (Tier C)

> **2026-10-12 (planned):** filters `excluded_modules` out of the budget split, candidates, retry and word_upload — see [[features/session-modules.tech]].
>
> **2026-10-13 (planned, revised (b)):** keeps one pool: the in-budget TASK-732 split, whose practice share (only under `tests_and_review` with `practice` not excluded) is filled directly with due reviews first, then whole new words from the governed `new_words_per_day` quota, and unused minutes return to tests. The remainder of the quota and the reviews that did not fit are an optional tail derived by the session route — see [[features/session-budget-settings.tech]].

```sql
CREATE OR REPLACE FUNCTION public.build_daily_session(
  p_user_id uuid, p_language_id smallint, p_date date
) RETURNS jsonb
```

Returns the daily_test_loads row + daily_session_targets as jsonb.

Behavior:
1. Look up `weekly_plan_states` for the Monday of `p_date`'s week. If none and `Config.STUDY_PLAN_ENABLED`, call `compute_weekly_plan` then continue. If `Config.STUDY_PLAN_ENABLED = false`, return `{"error":"plan_disabled"}` (callers fall back to legacy `_compute_daily_load`).
2. Compute `today_budget = total_weekly_minutes · weekday_weight[today] / 7`.
3. Run greedy allocator (algorithm in [[algorithms/study-plan-adaptation.tech]]).
4. Hydrate test slots per skill:
   - **Primary:** `get_recommended_tests(user, language)` — never-attempted ELO
     matches, `slot_type='new'`. Its per-type cap was raised **3 → 10**
     (`migrations/archive/task702_get_recommended_tests_rank_cap.sql`) so heavy-weekday budgets
     (e.g. `reading:6`) don't outrun the pool.
   - **Exhausted-pool fallback (TASK-702):** if the never-attempted pool
     underfills a budgeted skill, top up the remaining slots from
     `get_replay_tests(...)` — nearest-ELO **previously-attempted** tests not
     seen in the last **7 days** (`c_replay_min_age_days`), excluding anything
     already chosen — stamped `slot_type='replay'`. `get_replay_tests` is shared
     selection code with TASK-704 retry slots. ADR-006 reduced-volatility ELO is
     designed to apply to these repeats at submission time; note the live
     `process_test_submission` does **not** currently implement that damping (the
     phase14 path dropped it — see `migrations/archive/README.md` CR-04 note), so
     replay repeats currently move ELO the same as any other repeat until damping
     is re-landed.
   - **`classifier_drill`** has no ELO pool; it hydrates the per-language
     `__classifier_drill_<lang>` sentinel and never uses replay.
5. **Shortfall surfacing (TASK-702):** record per-skill `requested_counts`
   (budgeted), `hydrated_counts` (**primary / never-attempted fill only**), and
   `replay_counts` (fallback fill) into both the return jsonb and
   `daily_session_targets` (no schema change). `hydrated` is primary-only *on
   purpose* — a slot covered only by replay is still a real shortfall (the
   never-attempted pool ran dry), so `TestService._log_hydration_shortfalls`
   logs a WARNING whenever `hydrated < requested`, noting whether replay covered
   the gap or slots were dropped. `used_minutes` now reflects **hydrated + replay
   + practice** minutes (slots actually placed), not budgeted; the raw budget
   total is preserved as `budgeted_minutes`.
6. UPSERT `daily_test_loads` row with computed `test_ids` and `daily_session_targets` jsonb.
7. UPSERT `daily_test_load_items` for each test_id.
8. Return upserted row + targets.

Migration lineage of `build_daily_session` (archived files in `migrations/archive/`: `phase13_build_daily_session_classifier_drill.sql`, `task702_build_daily_session.sql`, `task714_build_daily_session_surfaces.sql`, `task732_build_daily_session_split_budget.sql`, `build_daily_session_dt_agreed.sql` and `surface_pool_cap_build_daily_session.sql` (both archived 2026-12-01); current files in `migrations/`: `flashcard_block_size_10_build_daily_session.sql` (**canonical, applied 2026-12-01** as a guarded in-place edit of the pool-cap body; body md5 `add7bdbe…` with LF line endings, verified against the live function; 10-card blocks), `fsrs_review_day_aest.sql` (the previous body; still the owner of seven other functions), `phase13_build_daily_session.sql`, `session_module_exclusions_build_daily_session.sql`, `word_upload_slot_scheduling.sql`). The live body is authoritative (md5 `43a63508…` checked 2026-11-23; `5043bd19…` with CRLF endings checked 2026-12-01 before the change). It takes `p_date` and reads the learner's local date.

If `weekly_plan_states` row exists but Tier B failed somehow, fall back to template defaults (no carry-over) and log a warning. Logged for monitoring.

## RPC: `record_session_progress`

**Time accounting (TASK-701, `phase18_practice_time_seconds.sql`):** practice time
accrues at **seconds** granularity. `weekly_plan_states` gained
`practice_completed_maint_sec` / `practice_completed_acq_sec` (`int`, source of
truth); the `_min` columns are re-derived as `ROUND(sec/60)` on every apply and
remain the readable projection the resolver consumes. This replaced the old
per-attempt `round(ms/60000)` which credited 0 for any block of sub-minute
attempts. The 7-arg signature was dropped and `p_delta_seconds int` appended
(both live callers use named-arg invocation, so defaults keep the test path
working).

```sql
CREATE OR REPLACE FUNCTION public.record_session_progress(
  p_user_id        uuid,
  p_language_id    smallint,
  p_attempt_id     uuid,               -- test_attempts.id or exercise_attempts.id
  p_kind           text,               -- 'test' | 'practice_maint' | 'practice_acq'
  p_skill          text,               -- nullable; required for 'test'
  p_delta_count    int DEFAULT 0,       -- typically 1 for tests, 0 for practice
  p_delta_minutes  int DEFAULT 0,       -- test path: minutes consumed
  p_delta_seconds  int DEFAULT 0        -- practice path: seconds consumed (server-computed)
) RETURNS boolean                        -- false if attempt_id already recorded
LANGUAGE plpgsql AS $$
-- ... idempotency by attempt_id as before ...
--   practice_completed_maint_sec += (kind='practice_maint' ? GREATEST(0,p_delta_seconds) : 0)
--   practice_completed_acq_sec   += (kind='practice_acq'   ? GREATEST(0,p_delta_seconds) : 0)
--   practice_completed_maint_min  = ROUND((maint_sec + delta)/60.0)
--   practice_completed_acq_min    = ROUND((acq_sec   + delta)/60.0)
$$;
```

The effective per-attempt seconds are computed in
`services/practice_session_service.py::_effective_practice_seconds`: measured
render→submit elapsed, clamped so an absurd value (>5 min) or a missing/zero
value falls back to the item's `expected_seconds` (p50) estimate rather than
crediting nothing.

Called from:
- `apply_attempt_timing_and_progress` (test path, `p_delta_minutes`; never touches the practice `_sec`/`_min` columns).
- `record_exercise_attempt` (the practice attempt RPC; `p_delta_seconds`).

## Modified RPCs / services

| Surface | Change |
|---|---|
| `process_test_submission` (and dictation/pinyin/pitch variants) | **Unchanged.** Body-of-RPC modification was deferred during implementation in favor of a side-car hook RPC — see next row. The submission RPCs are entangled with ELO + idempotency + retry-slot factor + furigana and a 4× duplication would have been brittle. Timing capture has no influence on ELO calculation, so isolating it in a hook is clean. |
| `apply_attempt_timing_and_progress(p_attempt_id, p_started_at, p_finished_at) RETURNS jsonb` **(new)** | Post-submission hook called by the `routes/tests/` package (`submit.py`) after each submission RPC returns its `attempt_id`. Atomically: (a) UPDATEs `test_attempts(started_at, duration_ms)` after computing `duration_ms = (finished − started)·1000` and silently capping to (0, 3_600_000); (b) calls `record_session_progress(..., 'test', <skill from dim_test_types.type_code>, 1, duration_minutes)`. NULL-timestamp-tolerant (skips the UPDATE while still recording progress). Best-effort: failures are warned, not raised. See `migrations/phase13_apply_attempt_timing_and_progress.sql`. |
| `services/test_service.py::get_or_create_daily_load` | If `Config.STUDY_PLAN_ENABLED` AND `user_study_plans` row exists for (user, language), call `build_daily_session(user, language, today)`; else legacy `_compute_daily_load`. External signature unchanged. |
| `services/practice/attempt_recording.py::record_attempt_with_updates` (via `PracticeSessionService`) | Accept `session_mode` + `expected_seconds` from caller; compute effective seconds via `_effective_practice_seconds` (clamp + p50 fallback) and pass them with `p_plan_kind` to the `record_exercise_attempt` RPC, which calls `record_session_progress(..., 'practice_acq'/'practice_maint', p_delta_seconds=<sec>)` inside its transaction (TASK-701; see [[features/practice-engine.tech]]). |
| `routes/tests/submit.py` — all 4 submit handlers (`submit_test_attempt`, `submit_pinyin_attempt`, `submit_pitch_accent_attempt`, `submit_dictation_attempt`) | Read `started_at` / `finished_at` from request body and call `_apply_timing_and_progress(client, attempt_id, body)` helper right after the submission RPC succeeds. Helper wraps the new hook RPC and logs (but does not raise) on failure. |

## Cron jobs

Registered in `web/scheduler.py` (`init_scheduler`, called from `app.py`; jobs `study_plan_weekly_recompute` Sunday 23:00 UTC and `exercise_time_estimate_refresh` 04:05 UTC; `_run_weekly_plan_recompute` and `_refresh_exercise_time_estimates` live in `services/study_plan_service.py`). Original design sketch:

```python
# Sunday 23:00 UTC — weekly recompute
scheduler.add_job(
    _run_weekly_plan_recompute,
    trigger=CronTrigger(day_of_week='sun', hour=23, minute=0),
    id='study_plan_weekly_recompute', coalesce=True, max_instances=1,
)

# 04:05 UTC — refresh time estimates
scheduler.add_job(
    _refresh_exercise_time_estimates,
    trigger=CronTrigger(hour=4, minute=5),
    id='exercise_time_estimate_refresh', coalesce=True, max_instances=1,
)
```

`_run_weekly_plan_recompute` iterates `user_study_plans` rows, calls `compute_weekly_plan(user, language, this_week_monday)` for each. Wraps in advisory lock (same pattern as `_run_irt_calibration`).

## HTTP endpoints

Served by `routes/study_plan.py` (mounted at `/api/study-plan`; settings logic in `services/study_plan_settings.py`; the former settings route module no longer exists). The daily queue is `routes/study_session.py` at `/api/study-session` (see [[features/study-session-package.tech]]).

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/study-plan?language_id=:l` | — | `user_study_plans` row + current `weekly_plan_states` row |
| PUT | `/api/study-plan` | `{ language_id, daily_minutes?, weekday_shape?, skill_weight_overrides?, template_id? }` | Updated row |
| POST | `/api/study-plan/recompute` | `{ language_id }` | Result of `compute_weekly_plan(user, lang, this_week_monday)` |
| GET | `/api/study-plan/templates?language_id=:l` | — | Array of `dim_study_plan_templates` for the language |

All require authenticated session; `user_id` from `flask.g.user_id`.

## Config additions

```python
class Config:
    # Existing constants...
    STUDY_PLAN_ENABLED                 = True   # now the default (env STUDY_PLAN_ENABLED=false rolls back); was False until rollout step 5
    STUDY_PLAN_DEFAULT_DAILY_MINUTES   = 30
    STUDY_PLAN_TIER_C_ALPHA_M          = 0.02
    STUDY_PLAN_TIER_C_ALPHA_A          = 0.02
    STUDY_PLAN_TIER_C_GAMMA            = 0.15

    # Test-type minute seed (used until dim_test_types.expected_minutes_p50
    # accrues ≥ 30 samples per type)
    TEST_TYPE_MINUTES = {
        'reading':       6,
        'listening':     5,
        'dictation':     6,
        'pinyin':        4,
        'classifier_drill': 4,   # was 'measure_word' at design time
        'pitch_accent':  4,
        'flashcards':    7,      # TASK-714
        'dual_translation': 12,  # TASK-714
    }
```

## Rollout sequence

Per [[decisions/ADR-013-global-feature-flag-rollout]] (revised 2026-05-22 — pre-launch wipe path):

1. **Ship migrations.** Apply all `phase12_*.sql` and `phase13_*.sql` migrations (schema + RPCs + helpers + `phase13_wipe_user_state_for_launch.sql`). `Config.STUDY_PLAN_ENABLED = False` still. Schema-only effect; no behaviour change.
2. **Ship Practice merger.** Deploy `get_practice_session` + deprecation wrappers (since removed). Smoke-check against a handful of seeded dev users in both modes. Full parity testing (R4.7) is optional pre-launch since the wipe at step 4 drops all reference attempt history anyway.
3. **Ship Settings UI + onboarding.** Deploy the `routes/practice.py` + `routes/study_plan.py` blueprints and the Settings tab so onboarding can call `apply_study_plan_template`. Still flag-off — the route exists but `get_or_create_daily_load` continues routing to legacy.
4. **Wipe.** Run `phase13_wipe_user_state_for_launch.sql` once. TRUNCATE … RESTART IDENTITY CASCADE on all 12 user-state tables; reference data untouched.
5. **Flip.** Set `Config.STUDY_PLAN_ENABLED = True` and deploy. From this moment:
   - First-time signups → onboarding → `apply_study_plan_template` → `user_study_plans` row → next daily-load runs through `build_daily_session`.
   - Any leftover users without plans keep getting legacy `_compute_daily_load` until they visit Settings.
   - Sunday 23:00 UTC cron computes the first weekly state for every `user_study_plans` row.
6. **Monitor.** Track DAU, session-completion-rate, sessions-per-DAU, tests-per-session, practice-minutes-per-session.
7. **Rollback** by toggling `Config.STUDY_PLAN_ENABLED = False` if any metric looks pathological. Rollback is instant; legacy `_compute_daily_load` resumes for every user (`weekly_plan_states` rows just go unread).
8. **Deprecation cycle.** After 30 days stable, remove the `get_exercise_session` / `get_ladder_session` deprecation wrappers; replace `/api/exercises/session` and `/api/vocab-dojo/session` handlers with 302s to `/api/practice/session` (done; the routes were later deleted outright, 2026-11-14).

## Worked Example

> Historical illustration (2026-05): the skill named `measure_word` below is `classifier_drill` in the live `dim_test_types` / `TEST_TYPE_MINUTES`; the template seeds in the migrations quoted above still use the design-time key. Numbers are illustrative, not live.

User U, Chinese, 45 min/day uniform weekday, week 4.

**Inputs (snapshot):**

| Skill | ELO | First-attempt acc 28d | n attempts 28d |
|---|---|---|---|
| reading | 1350 | 0.71 | 24 |
| listening | 1100 | 0.58 | 22 |
| dictation | 1280 | 0.68 | 12 |
| pinyin | 1450 | 0.82 | 8 |
| measure_word | 1380 | 0.74 | 8 |

Mean ELO 1312. Subscribed senses 180, stagnant 58, FSRS reviews 28d=92, lapses 28d=17. Active ladder 80, FSRS due today 22, BKT-decayed 12. Known words 105. Stuck 14. New 7d 6.

**Weakness per skill:**

```
ladder_stagnation = 58/180 = 0.322
fsrs_lapse_rate   = 17/92  = 0.185
elo_gap(listening) = 1.000 (saturates)
elo_gap(dictation) = 0.160
elo_gap(reading)   = 0      (above mean)
weakness(listening) = 0.40·1.0 + 0.25·0.17 + 0.20·0.322 + 0.15·0.185 = 0.535
weakness(reading)   = 0    + 0.25·0.04 + 0.0644 + 0.02775 = 0.102
weakness(dictation) = 0.40·0.16 + 0.25·0.07 + 0.0644 + 0.02775 = 0.174
weakness(pinyin)    = 0 + 0 + 0.0921 = 0.092
weakness(measure_word) = 0 + 0.0025 + 0.0921 = 0.095
```

All skills well below ELO 1800 → `diminishing = 0` → `value = weakness`.

**Bandit (seeded Beta sampling):**

```
acc_sample(reading)≈0.72, listening≈0.55, dictation≈0.66, pinyin≈0.78, measure_word≈0.73

bandit_score = value · (1 - acc_sample):
  reading: 0.0286, listening: 0.2408, dictation: 0.0592, pinyin: 0.0202, measure_word: 0.0257
  total: 0.3745
```

**Allocation (template total = 8+7+3+2+1 = 21):**

```
raw: reading 1.60, listening 13.50, dictation 3.32, pinyin 1.13, measure_word 1.44
floors:  reading 4, listening 4, dictation 2, pinyin 1, measure_word 1
ceilings: reading 12, listening 11, dictation 5, pinyin 3, measure_word 2

after clamp: reading 4, listening 11, dictation 3, pinyin 1, measure_word 1 = 20
overflow +1 → next highest unsaturated (listening saturated): dictation → 4

Final: reading=4, listening=11, dictation=4, pinyin=1, measure_word=1  (total 21) ✓
```

**Practice rebalancing (daily_minutes = 45):**

```
target_review_rate = 22, target_active_pool = 45, target_new_rate = 7

maintenance_pressure = clamp01(60/154) + 0.5·clamp01(12/105) = 0.390 + 0.057 = 0.447
acquisition_pressure = clamp01(14/45)  + 0.3·clamp01(6/7)   = 0.311 + 0.257 = 0.568

raw_ratio = 0.568 / (0.447 + 0.568) = 0.560
acq_share = clamp(0.50, 0.560, 0.85) = 0.560
maint_share = 0.440

weakness_global = 0.200
flex_factor = 1 + 0.25·(0.400 - 1) = 0.85
practice_minutes = round(135·0.85) = 115 min
  practice_maint = 115·0.440 ≈ 51
  practice_acq   = 115·0.560 ≈ 64
```

**Total weekly minutes:**

```
test min = 4·6 + 11·5 + 4·6 + 1·4 + 1·4 = 24+55+24+4+4 = 111
total_weekly_minutes = 111 + 115 = 226
```

**Monday daily resolve:**

```
today_budget = 226 · 1/7 ≈ 32.3
upper_cap    = 48.4
lower_cap    = 22.6

per-minute values:
  reading 0.017, listening 0.107, dictation 0.029, pinyin 0.023, measure_word 0.024
  maint chunk 0.0088/min, acq chunk 0.0112/min

Greedy fill (high → low) within upper_cap with spacing penalty for last-3-day repeats:
  listening (5 min) × 3 = 15 min   (spacing already paid for first; no per-slot penalty)
  dictation (6 min) × 1 = 6 min    (spacing 0.05)
  measure_word (4 min) × 1 = 4 min
  pinyin (4 min) × 1 = 4 min
  acq chunk (10 min) × 1 = 10 min
  reading (6 min) × 1 = 6 min      (spacing 0)
                              ────
                       total: 45 min  (within 48.4 cap)

Local swap pass: no profitable swaps.

Resolved: tests [listening, listening, listening, dictation, measure_word, pinyin, reading]
          acq_min 10, maint_min 0
```

Hydrated via `get_recommended_tests` taking top-1 ELO match per skill slot.

**Monday Practice call:**

`GET /api/practice/session?mode=auto&minutes=10`

`daily_session_targets = { practice_maintenance_min: 0, practice_acquisition_min: 10 }` → resolves to `'acquisition'`.

Top word by ladder priority: sense_id=4521 (Tier-2, ring=2, gated, priority=0.78). Ring 2 families = [meaning_recall, form_production, collocation], K=3.

```
For meaning_recall:  unified score 0.40·0.78 + 0.30·0.71 + 0.25·0.95 + 0.05·0.50 = 0.788
For form_production: pick top item (similar math)
For collocation:     pick top item
```

3 items × ~45s = 135s elapsed. Gate A pending → assemble 3-item battery (180s). Elapsed = 315s.

Next word: sense_id=2117, ring=1, K=1. Pick 1 item. Elapsed = 360s.
Next: sense_id=3801, ring=3, K=1. Pick 1 item. Elapsed = 405s.
Next: sense_id=5009, ring=2, K=3. Pick 3 items. Elapsed = 540s ≈ target. Stop.

Returned: 11 items across 4 words. User completes 8; each submit fires `record_session_progress(..., 'practice_acq', p_delta_seconds=<elapsed>)`, accruing into `practice_completed_acq_sec`. After ~7 min of attempts `practice_completed_acq_min` (= ROUND(sec/60)) becomes 7.

## Key Architectural Decisions

1. **Tier B writes once a week; Tier C runs lazily on first daily request.** Avoids unnecessary recomputes when a user is idle.
2. **`build_daily_session` UPSERTs `daily_test_loads`** rather than introducing a new "plan today" table. Existing daily-load infrastructure is reused; only one new column (`daily_session_targets jsonb`).
3. **Deterministic Beta seeding** makes Tier B idempotent. Same inputs always produce the same `target_counts`.
4. **Greedy + local-swap allocator in Tier C** rather than ILP. Variables are ≤ 8 (test skills + 2 Practice modes); the optimization is trivial enough that greedy converges to optimal in practice. ILP is a fallback for future expansion.
5. **`record_session_progress` keyed by `attempt_id`** for idempotency. Reuses existing primary keys; no separate dedup table.

## Security Considerations

- All RPCs `SECURITY INVOKER`; `user_id` is server-supplied. RLS protects `user_study_plans`, `weekly_plan_states` (one row per user, write-protected to own user).
- `compute_weekly_plan` and `build_daily_session` can be called by either the user or admin; admin override path is `SECURITY DEFINER` wrapper with `is_admin(...)` check.
- Cron runs with service-role auth; iterates rows directly.

## Testing Strategy

- **Unit:** weakness signal terms with seeded inputs (cold-start, saturated ELO gap, all-zero counters).
- **Unit:** `bandit_score()` determinism — same seed produces same sample across runs.
- **Unit:** Allocator water-fill — overflow redistribution under various floor/ceiling configurations.
- **Unit:** `rebalance_practice` boundary clamping (acq_share = 0.85 cap, 0.50 floor).
- **Integration:** End-to-end worked example reproduction (Section "Worked Example") — assert numerical match within 0.001.
- **Integration:** `record_session_progress` idempotency — call twice with same `attempt_id`; second returns `false`, counters unchanged.
- **Integration:** Cron job — fire `_run_weekly_plan_recompute` in test mode against seeded users; verify all rows updated.
- **Migration:** Wipe script on staging — verify all 12 user-state tables `COUNT(*) = 0` post-run; verify reference tables (`dim_languages`, `dim_study_plan_templates`, `tests`, `exercises`, `auth.users`, `public.users`) unaffected.

## Daily-session code path (2026-11-23)

`GET /api/study-session` -> `services/study_session/session.py::build_study_session` -> `test_service.get_or_create_daily_load` (-> `build_daily_session`) -> `PracticeSessionService.admit_daily_new_words` -> `services/study_session/queue.py::build_session_queue`. Full detail: [[features/study-session-package.tech]].

## Related Pages

- [[features/study-plans]] — Plain-English counterpart.
- [[features/session-modules.tech]] — Module include/exclude (Tier B rescale + Tier C filter).
- [[features/session-budget-settings.tech]] — Budget scope, daily new-word quota, optional tail, review governor; [[decisions/ADR-033-budget-scope-and-new-word-budget]].
- [[algorithms/study-plan-adaptation.tech]] — Adapter math in depth.
- [[features/practice-engine.tech]] — The Practice surface this orchestrator allocates to.
- [[features/comprehension-tests.tech]] — Test side; `_compute_daily_load` becomes the fallback.
- [[database/schema.tech]] — Full schema (with this spec's tables).
- [[database/rpcs.tech]] — Full RPC catalog (with this spec's RPCs).
- [[decisions/ADR-008-study-plan-orchestration-layer]], [[decisions/ADR-009-two-budget-tests-vs-practice]],
  [[decisions/ADR-010-value-weighted-thompson-skill-mix]], [[decisions/ADR-011-per-language-independent-budgets]],
  [[decisions/ADR-013-global-feature-flag-rollout]].
