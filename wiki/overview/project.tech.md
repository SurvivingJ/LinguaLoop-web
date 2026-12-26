---
title: LinguaDojo — Technical Specification
type: schema-tech
status: complete
prose_page: ./project.md
last_updated: 2026-12-22
dependencies:
  - "Supabase (PostgreSQL 17 + Auth + RLS + Storage bucket `exercise-content`)"
  - "Flask 3.0 + Gunicorn (1 worker, 16 threads)"
  - "Flask-Limiter, Flask-Compress, Flask-Cors"
  - "OpenRouter (LLM inference, multi-model routing)"
  - "OpenAI (embeddings)"
  - "Azure Cognitive Services (TTS for listening tests + vocab L1)"
  - "Cloudflare R2 (audio storage)"
  - "Railway (hosting)"
  - "APScheduler 3.11 (twelve jobs, `web/scheduler.py`)"
  - "scipy / numpy (IRT 2PL fit)"
breaking_change_risk: low
open_questions:
  - "OPEN: `type: schema-tech` is the closest allowed value in CLAUDE.md section 8 for an overview tech page (there is no `overview-tech`); consider adding one to the schema."
  - "OPEN: the Python version in production is not recorded in the repository (CI uses 3.13; there is no `runtime.txt`); confirm what Railway runs."
---

# LinguaDojo — Technical Specification

Verified 2026-12-22 against `main` and, for the database, read-only against the live project. Companion pages: [[api/rpcs.tech]] (every route), [[features/web-package.tech]] (`web/`), [[features/routes-tests-package.tech]] (`routes/tests/`).

## Architecture Overview

```
┌──────────────────────────────────────────────────────────────┐
│                            Railway                           │
│  gunicorn wsgi:app  --workers 1 --worker-class gthread       │
│                     --threads 16 --preload  (Procfile)       │
│  ┌────────────────────────────────────────────────────────┐  │
│  │   Flask app (app.create_app), built once in the master │  │
│  │                                                        │  │
│  │  web/            pages, error envelope, security       │  │
│  │                  headers, rate limits, scheduler       │  │
│  │  routes/         one module per domain (routes/tests/ is│  │
│  │                  a package)                            │  │
│  │  middleware/     JWT + tier decorators                 │  │
│  │  services/       business logic, engines, pipelines    │  │
│  │  templates/ + static/   Jinja2 shells + vanilla JS     │  │
│  │                                                        │  │
│  │  APScheduler BackgroundScheduler (UTC), 12 jobs,       │  │
│  │  started once in the worker (post_fork); each job      │  │
│  │  takes a lock or is safe to run twice                  │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────┬──────────────┬───────────┬────────────────────┘
               │              │           │
     ┌─────────▼──────┐ ┌─────▼────┐ ┌────▼─────────┐
     │   Supabase     │ │OpenRouter│ │ Azure TTS    │
     │ Postgres 17 +  │ │ + OpenAI │ │              │
     │ Auth + Storage │ │ (LLMs)   │ │              │
     └────────────────┘ └──────────┘ └──────────────┘
               │
     ┌─────────▼──────┐
     │ Cloudflare R2  │   (audio files)
     └────────────────┘
```

Offline work (content generation, backfills, evaluation) runs from `scripts/` and the `services/*generation*` packages on a developer machine or through the batch-service token (ADR-014); there is no admin web app any more.

## Tech Stack

| Layer | Technology | Notes |
|-------|-----------|-------|
| **Backend** | Python / Flask 3.0.3 | Gunicorn gthread: 1 worker, 16 threads, `--preload` (`Procfile`, `gunicorn.conf.py`). The app is built and our CSS and JS are minified once in the master, before the worker forks. CI runs Python 3.13. |
| **Frontend** | Jinja2 shells + vanilla ES-module JS + CSS | Server-rendered shells, client-side rendered pages; mobile app shell ([[decisions/ADR-048-mobile-app-shell]]); four locales (`static/i18n/{en,es,ja,zh}.json`). No SPA framework, no bundler; our own files are minified at start-up (rcssmin, rjsmin). Bootstrap, Font Awesome and Bootstrap Icons are self-hosted under `static/vendor/`; Google Fonts is the only third party. |
| **Database** | PostgreSQL 17.4 via Supabase | Live 2026-12-22: 105 tables in `public`, all with RLS on; 9 views; 232 functions; about 327 MB of a 500 MB plan limit. |
| **Exercise content** | Supabase Storage bucket `exercise-content` | One immutable JSON file per sense and version; `exercises.content` no longer exists ([[decisions/ADR-049-exercise-content-in-storage]]). The text of `word_assets` moved the same way in December ([[decisions/ADR-083-word-asset-content-in-storage]]). |
| **Auth** | Supabase Auth (OTP) + JWT | `middleware/auth.py`; optional local HS256 verification (`SUPABASE_JWT_SECRET`); batch identity via `BATCH_SERVICE_TOKEN` (the service-role key no longer authenticates HTTP requests). Trusted-device and refresh cookies are HttpOnly. |
| **AI / LLM** | OpenRouter primary; OpenAI for embeddings (the moderation route was removed 2026-11-23); headless `claude -p` transport for backfills | Per-task model assignment in `prompt_templates.model`. |
| **TTS** | Azure Cognitive Services | `dim_languages.tts_voice_ids` is the voice catalogue. |
| **File storage** | Cloudflare R2 | Audio at `audio.linguadojo.com`. |
| **Hosting** | Railway | `Procfile`: `web: gunicorn wsgi:app ...`. |
| **NLP** | jieba, pypinyin, fugashi/unidic, pyopenjtalk, wordfreq | Segmentation, pinyin, furigana, pitch accent, frequency. |
| **Cron** | APScheduler `BackgroundScheduler` (in memory) | Twelve jobs, below. |
| **IRT** | scipy `minimize` (L-BFGS-B) | `services/irt/calibrator.py`. |
| **FSRS** | `services/vocabulary/fsrs.py` | The scheduler in use; the SQL `fsrs_schedule_review` is not an exact port. |

## Application Structure (package layout at HEAD, line counts by script)

Physical lines on 2026-12-22 (`static/vendor/` excluded).

| Path | Files / lines | What it is |
|---|---|---|
| `app.py`, `wsgi.py`, `config.py` | 321 / 14 / 492 | `create_app()` and the four core routes; the WSGI entry point; one `Config` class read from the environment. |
| `web/` | 9 / 950 | Wiring around the app: `pages.py`, `page_tree.py` (each page's parent, for Back), `errors.py`, `security.py` (headers, enforced CSP with a per-request nonce, 1 MiB body limit), `rate_limits.py`, `scheduler.py`, `run_scheduler.py`. See [[features/web-package]]. |
| `routes/` | 28 / 6,937 | One Flask blueprint per domain. `routes/tests/` is a package ([[features/routes-tests-package]]). |
| `middleware/` | 2 / 493 | `auth.py`: `jwt_required`, `admin_required`, `tier_required`, `get_optional_user_id`, token cache and revocation. |
| `models/`, `utils/` | 3 / 190, 4 / 329 | Request models; response helpers and answer normalisation. |
| `services/` | 277 / 78,193 | All business logic: 63 top-level modules and the packages below. |
| `services/practice/` | 5 / 2,805 | Practice session assembly, attempt recording, new-word admission. |
| `services/study_session/` | 3 / 1,245 | The day's queue. |
| `services/dual_translation/` | 34 / 11,007 | Grading, taxonomy, passages, error profile, guided repair (`repair/`). |
| `services/vocabulary/` | 27 / 6,128 | Word knowledge, FSRS, knowledge report, frequency, word splitting. |
| `services/vocabulary_ladder/` | 45 / 14,415 | Ladder, asset pipeline, exercise renderer, gates, speed round, queue drain. |
| `services/exercise_content/` | 6 / 2,129 | Exercise text in Storage: store, writer, cache (ADR-049). |
| `services/exercise_generation/`, `test_generation/`, `topic_generation/` | 26 / 4,540; 17 / 6,957; 13 / 2,724 | The content pipelines. |
| `services/corpus/`, `dictation/`, `irt/`, `word_list_import/`, `particle_drill/` | 12 / 2,779; 4 / 502; 2 / 364; 6 / 1,366; 4 / 557 | Corpus tools; dictation grading; nightly difficulty fit; word upload and its queue; particle content builder. |
| `templates/` | 36 / 3,343 | One Jinja2 shell per page ([[pages/pages-overview]]). |
| `static/` | js 117 / 48,041; css 23 / 19,812 | Vanilla JS and styles, four locales in `i18n/`, drill content in `data/`. |
| `migrations/` | 380 + 60 archived | Append-only SQL; rules in `migrations/CLAUDE.md`. |
| `scripts/` | 142 / 43,827 | Command-line tools, each documented in [[scripts/index]]. Not deployed. |
| `tests/` | 378 / 89,751 | pytest. Another 155 vitest files cover the browser code. |
| `data/`, `Corpuses/`, `Portal/`, `sandbox/`, `scratch_offline/`, `raw/` | — | Working data and side projects. Not part of the served app. |

There is no local admin app, admin-dashboard or Model Arena route module, exercises, mystery or conversations route module, task-runner service or exercise-session service any more.

## Script write convention

A script under `scripts/` that can write to the live database or Storage writes nothing unless `--apply` is given: a bare run is a dry run, `--dry-run` is accepted as an explicit alias, and `--apply --dry-run` together exits with code 2. The flags come from `scripts/_common.base_parser` (or `add_apply_flags` for one sub-command, as for `exercise_stage_runner.py render`), and `tests/test_scripts_apply_convention_guard.py` fails when a script defines `--dry-run` itself. Exempt, each with its reason in the guard's allowlist: the generation runners whose run is the write (`run_generation_batch.py`, `run_test_generation_cli.py`, `run_test_generation.py`, `run_topic_generation.py`, `run_ladder_from_existing.py`) and five scripts that write only local files. A few checks add their own test rows and remove them. The full list of exceptions is in [[scripts/index]] (2026-12-22).

## Background Scheduler

`web/scheduler.py` declares the jobs in one table (`JOBS`). `init_scheduler(app)` starts a `BackgroundScheduler(timezone='UTC')` in the worker (gunicorn's `post_fork`), never in the master. `DISABLE_SCHEDULER` turns it off, and `python -m web.run_scheduler` runs it as its own process instead. A job that crashes is logged, never raised; each takes a Postgres advisory lock or is an idempotent upsert. Job threads get a longer database timeout (120 s).

| Job id | Schedule (UTC) | Target | What it does |
|---|---|---|---|
| `dt_error_synthesis_nightly` | daily 03:50 | `services.dual_translation.nightly_synthesis:run_nightly_synthesis` | Clusters the day's `dt_error_instance` rows into `dt_error_profile_entry` for the `/profile` page (it used to queue error cards, retired 2026-12-18), before the morning's first request; advisory lock. (It failed on import until 2026-12-22, because its code was in `scripts/`, which is not deployed.) |
| `irt_calibration_nightly` | daily 04:00 | `services.irt.calibrator:calibrate_all_active_languages` | 2PL fit of `irt_difficulty` / `irt_discrimination` for every active language; lock `irt_try_lock`. |
| `exercise_time_estimate_refresh` | daily 04:05 | `services.study_plan_service:_refresh_exercise_time_estimates` | RPCs `refresh_practice_time_estimates` (p50 seconds per exercise type and test type, last 30 days, at least 30 samples) and `refresh_new_word_minutes`. |
| `measured_time_estimates_refresh` | daily 04:07 | `services.study_plan_service:_refresh_measured_time_estimates` | Refreshes measured minutes per activity from the study-time ledger (`refresh_measured_time_estimates`, ADR-075). |
| `slug_health_nightly` | daily 04:10 | `services.model_health:run_slug_health_check` | Probes the model slugs in use; logs an ERROR naming dead ones; advisory lock. |
| `generation_queue_drain_nightly` | daily 04:15 | `services.vocabulary_ladder.queue_drain:run_nightly_drain` | Enqueues fresh coverage gaps, then drains the generation queue; advisory lock. |
| `word_upload_watchlist_sweep_nightly` | daily 04:20 | `services.word_list_import.sweep_cron:run_watchlist_sweep` | Matches tests created since the last run to learners' word lists; cursor in `word_upload_sweep_state`; advisory lock. |
| `word_upload_queue_advance_hourly` | hourly at :35 | `services.word_list_import.queue:run_scheduled_advance` | Lookup-only advance of `word_upload_queue` ([[features/word-upload-queue]], ADR-082): finishes queued words whose assets all exist (writes their watchlist rows, runs the match sweep) and refreshes `missing` on the rest. No LLM, no new dictionary rows. |
| `knowledge_snapshots_nightly` | daily 04:25 | `services.knowledge_snapshots:run_nightly` | One `user_knowledge_snapshots` row per active (user, language) pair for the UTC day, then prune; idempotent upsert; always runs (ADR-053). |
| `placement_close_stale_nightly` | daily 04:30 | `services.calibration_placement:run_nightly_close` | Closes placements idle for 24 h as `abandoned`, with a frozen result and the evidence write; always runs. |
| `translation_question_check_nightly` | daily 04:40 | `services.translation_questions:run_nightly` | Checks unchecked "pick the translation" questions and repairs unfair ones, 100 a night. See [[features/translation-question-check]] |
| `llm_calls_archive_weekly` | Sundays 03:40 | `services.llm_calls_archive:run_weekly` | Moves `llm_calls` rows older than `LLM_CALLS_ARCHIVE_KEEP_DAYS` (3) whole UTC days to Storage (`llm-logs-archive`, gzip JSON Lines + manifest), verifies the upload, then deletes exactly those rows. The run claims the week's cutoff by creating `llm_calls/locks/cutoff_<cutoff>.json` (no advisory-lock RPC needed); a second run skips. |
| `study_plan_weekly_recompute` | Sundays 23:00 | `services.study_plan_service:_run_weekly_plan_recompute` | `compute_weekly_plan` for every `user_study_plans` row; advisory lock `pg_try_advisory_lock_for_study_plan`. |

The order inside the 04:xx chain is deliberate (comments in `web/scheduler.py`): slug health after IRT, queue drain after the slug probe, the sweep after regeneration, snapshots after the sweep.

## Quality gates

| Gate | Command | State at HEAD |
|---|---|---|
| Python lint | `ruff check .` (rule set `F`, pyflakes; `pyproject.toml`, excludes `archive Portal raw wiki data sandbox scratch_offline node_modules`) | **Zero findings and a blocking CI step** (`.github/workflows/ci.yml`, no `continue-on-error`). |
| Python tests | `python -m pytest -q` | CI job `pytest` (Python 3.13, placeholder Supabase keys, `DISABLE_SCHEDULER=true`). |
| Frontend | `npm run check` = `lint` (ESLint on `static/js`) + `lint:css` (stylelint) + `format:check` (prettier) | Local gate. CI job `frontend` runs `npm run lint` and `npm run test:unit` (Node 22). |
| Frontend unit tests | `npm run test:unit` (vitest, happy-dom) | CI. |
| End to end | `npm run test:e2e` (Playwright) | `.github/workflows/e2e.yml`, manual (`workflow_dispatch`), needs real secrets. |

**The pytest suite is hermetic.** `tests/conftest.py` sets `LINGUADOJO_SKIP_DOTENV`, pops the credential variables out of the environment before `Config` reads them, and an autouse fixture refuses to build a real Supabase client: a test that touches Supabase fails unless it is marked `live` (selected only with `-m live`) or supplies a fake. `tests/test_suite_hermeticity.py` guards this. `slow` is the other marker (`-m slow`).

## Feature flags and switches

Read from the environment through `config.py` unless noted. Defaults as in code.

| Setting | Default | Effect |
|---|---|---|
| `ENTITLEMENTS_ENFORCED` | off | Billing gates log `entitlement_shadow_deny` and serve. |
| `RATELIMIT_ENABLED`, `RATELIMIT_STORAGE_URI`, `RATELIMIT_API_DEFAULT` | on, `memory://`, `300 per minute` | Rate limits ([[features/web-package.tech]]). |
| `DT_CORRECTION_STYLE` | `experiment` | Which correction style a learner sees; stamped on each submission. |
| `DT_DAILY_TOKEN_BUDGET` | 20000 | Model tokens per learner and day for translation grading. |
| `DT_GRADING_CLAIM` | on | One grading run per submission, even with two requests. |
| `DT_SINGLE_CALL_MODEL`, `DT_SINGLE_CALL_FALLBACK_MODEL` | `openai/gpt-6-luna`, `deepseek/deepseek-v4.1-flash` | The translation grader and its stand-in. |
| `DISABLE_SCHEDULER` | unset | Keeps a process from scheduling anything. |
| `BATCH_SERVICE_TOKEN` | unset | Enables the `service-account` identity for batch jobs over HTTP; honoured only by `@jwt_required`. |
| `SUPABASE_JWT_SECRET` | unset | Verify access tokens locally instead of asking Supabase Auth. |
| `LINGUADOJO_SKIP_DOTENV` | unset | `config.py` does not load `.env` (tests, offline tools). |
| `USE_OPENROUTER` | false | Which service answers model calls. |

Learning features have no switches: what is in the code is what runs.

**Removed and ignored if set:** `NEW_WORD_DRILL_ENABLED`, `DT_GUIDED_REPAIR`, `DT_SINGLE_CALL_GRADER`, `DT_FRAMEWORK_V2`, `DT_TIER3_ARBITER_ENABLED`, `DT_TAXONOMY_COLUMNS`, `DT_GRADING_ASSET_COLUMNS`, `DAILY_FREE_TOKENS` and every `STRIPE_*` setting; `KNOWLEDGE_REPORT_ENABLED` and `PLACEMENT_ENABLED_LANGS` (removed 2026-11-23, commit `a0aa0b2`: the Knowledge Report is always on and the placement is always on for zh, en and ja, `PLACEMENT_LANGUAGES` in `services/calibration_placement.py`), `PRACTICE_ATTEMPT_RPC_ENABLED` (practice attempts are always recorded by the one RPC `record_exercise_attempt`), `QUIZ_DISTRACTORS_BATCH` (the post-test quiz always uses `get_quiz_distractors`, falling back to `get_distractors`), `VOCAB_LADDER_BUNDLE_MODE` (the bundle package was deleted), and the four `EXERCISE_CONTENT_SOURCE/_WRITE/_DB_FALLBACK/_SHADOW_SAMPLE` settings (ADR-049, TASK-1031). A grep of the non-test code finds `QUIZ_DISTRACTORS_BATCH` and `VOCAB_LADDER_BUNDLE_MODE` only in comments.

## Key Architectural Decisions

1. **Server-rendered shells with client-side interactivity.**
   - Rationale: simple deployment, no frontend build, fast enough. The pages are client-side rendered: a route only serves its template.
   - Alternatives rejected: an SPA framework; extra complexity without a clear benefit for this content-heavy product.

2. **Supabase as database + auth + object storage.**
   - Rationale: managed Postgres with auth, RLS and Storage; exercise content moved into Storage to keep the database small ([[decisions/ADR-049-exercise-content-in-storage]]).
   - Alternatives rejected: self-hosted Postgres with custom auth.

3. **OpenRouter for LLM routing.** Per-task model assignment lives on `prompt_templates.model`; OpenAI is used for embeddings. Alternatives rejected: direct OpenAI only.

4. **DimensionService caching.** Languages, test types and similar rarely change; cached at start-up through the service-role client (also inlined into every page as `window.LINGUA_METADATA`).

5. **SQL-first writes and selection.** Atomic, race-safe, one source of truth: `process_*_submission`, `record_exercise_attempt`, `get_practice_session`, `ladder_*`, `build_daily_session`. Python stays a thin wrapper (FSRS scheduling and the new-word-drill restart are the deliberate exceptions to the attempt RPC).

6. **`prompt_templates` is the single source of truth for LLM model selection** (2026-05-05): generators resolve models through `prompt_service.get_template_config`.

7. **APScheduler in memory + self-serialising jobs.** No persistent jobstore; each job takes its own advisory lock or is an idempotent upsert, so running the same job twice is harmless.

8. **Rate limits and request limits at the edge of the app** (`web/rate_limits.py`, `web/security.py`), attached by endpoint name so route modules stay unaware of them.

## Environment Variables

Loaded from `.env` via `config.py` (skipped when `LINGUADOJO_SKIP_DOTENV` is set):

- **Supabase** — `SUPABASE_URL`, `SUPABASE_KEY` (anon), `SUPABASE_SERVICE_ROLE_KEY` (all three required, `Config.validate()`), `SUPABASE_JWT_SECRET`, `SUPABASE_POSTGREST_TIMEOUT` (10 s), `SUPABASE_JOB_TIMEOUT` (120 s)
- **LLM** — `OPENROUTER_API_KEY`, `USE_OPENROUTER`, `OPENAI_API_KEY`, plus per-pipeline tuning (`TEST_GEN_*`, `TOPIC_*`, `DT_*`, `SENSE_*`)
- **TTS** — `SPEECH_KEY`, `SPEECH_REGION`
- **Storage** — `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`, `R2_ACCOUNT_ID`, `R2_PUBLIC_URL`; `EXERCISE_CONTENT_BUCKET` and its cache/timeout tuning
- **App** — `SECRET_KEY`, `FLASK_DEBUG`, `PORT`, `CORS_ORIGINS`, `MAX_CONTENT_LENGTH` (1 MiB), `BATCH_SERVICE_TOKEN`, `DEVICE_IP_HASH_SALT`
- **Scheduler / limits** — `DISABLE_SCHEDULER`, `RATELIMIT_*`

## Removed: the admin dashboard and Model Arena

Earlier versions of this page described a local-only admin app (an `admin_app` entry point, an admin-local route module, ten pipeline tabs streaming progress over SSE through a task-runner service) and a Model Arena (its own route module, `/admin/arena/*`). None of this exists any more: the files, the blueprints and the dashboard's script and template are gone. Content pipelines are run from `scripts/` and the skills in the repository (batch authoring, fat-seed, sense generation), and the vocabulary admin endpoints that remain are the seven `@admin_required` routes under `/api/admin/vocab` plus the page `/admin/vocab-preview` ([[api/rpcs.tech]]). The history of the removed tools is kept in [[archive/features/model-arena.tech]] and the log.

## Related Pages

- [[overview/project]] — What LinguaDojo is and the user-facing story
- [[api/rpcs.tech]] — Full endpoint reference
- [[features/web-package.tech]] — App wiring
- [[features/routes-tests-package.tech]] — The tests route package
- [[database/schema]] — Data model overview
- [[database/schema.tech]] — Full DDL: tables, columns, FKs, indexes, triggers, policies
- [[database/rpcs.tech]] — All Postgres RPCs with signatures and SQL
- [[archive/features/vocab-dojo.tech]] — Vocab ladder, gates, stress test
- [[features/practice-engine.tech]] — The practice engine
- [[features/knowledge-report.tech]], [[features/vocab-placement.tech]] — Knowledge report and placement
