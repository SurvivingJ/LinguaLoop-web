---
title: "Welcome flow — Task Breakdown"
feature: welcome-flow
prose_page: ../features/welcome-flow.md
tech_page: ../features/welcome-flow.tech.md
total_tasks: 14
done: 8
---

# Welcome flow — Task Breakdown

Order: 1361 and 1362 first (independent), then 1363 and 1364, then 1365, 1366 and 1367.

---

## TASK-1361: Migration: stated level and start band

**Status:** [x] Done 2026-12-22 (applied live, owner approved)
**Feature:** welcome-flow
**Type:** infra
**Complexity:** S
**Depends On:** none

**Description:**
Add `user_study_plans.stated_level text NULL` and `calibration_sessions.start_band smallint NULL CHECK (start_band BETWEEN 1 AND 7)`. The first remembers the learner's answer, so a placement taken later can use it. The second lets the opening order be rebuilt on every answer and on resume.

**Acceptance Criteria:**
- [x] `migrations/welcome_flow.sql` is idempotent and carries pre-checks, post-checks and an undo block
- [x] Existing rows keep NULL in both columns
- [x] Written and tested in the repo; **applied live only after the owner approves, and before the code is deployed**

**Technical Notes:**
Follow the layout of `migrations/calibration_placement.sql`. Grant nothing to `anon` or `authenticated` ([[decisions/ADR-034-no-client-db-writes]]).

**Files to Create / Modify:**
- `migrations/welcome_flow.sql` — new
- `wiki/database/schema.tech.md` — the two columns

**Verification:**
Run the pre-checks, the migration twice and the post-checks on a local Postgres.

---

## TASK-1362: Measure the frequency band of each exam level

**Status:** [x] Done 2026-12-22
**Feature:** welcome-flow
**Type:** feature
**Complexity:** S
**Depends On:** none

**Description:**
For each HSK (2025) and JLPT level, find which of the seven placement frequency bands holds the median of that level's words that are in the placement pool. Store the result as a constant.

**Acceptance Criteria:**
- [x] A read-only script prints, per level: words in the list, words in the pool, count per band, median band
- [x] `START_BAND` holds a band for every level of the three scales, with the measurement date for HSK and JLPT and a comment that CEFR is assumed (A1 7, A2 6, B1 5, B2 4, C1 3, C2 2)
- [x] A test checks that no harder level has a commoner band than an easier one, and that every value is 1 to 7

**Technical Notes:**
Band 7 is the commonest. Read the lists through `services/vocabulary/word_lists.py`; bands come from `calibration_zipf_band`. Exam lists exist only for zh and ja. If the measured bands are not in order, stop and report it instead of adjusting them by hand.

**Files to Create / Modify:**
- `scripts/measure_level_bands.py` — new
- `services/placement_design.py` — `START_BAND`, `start_band_for(language_id, stated_level)` (None for `new`, `unsure`, NULL)
- `tests/test_placement_design.py` — tests

**Verification:**
Run the script against the live data (read-only) and compare its output with the constant.

---

## TASK-1363: Open the placement at the stated level

**Status:** [?] Done (repo) 2026-12-22, awaiting the deploy
**Feature:** welcome-flow
**Type:** feature
**Complexity:** M
**Depends On:** TASK-1361, TASK-1362

**Description:**
Give `warmup_order` a `start_band` and have the placement read the learner's `stated_level` when a session starts. Two words per band stay; only the order changes ([[decisions/ADR-087-stated-level-orders-placement-opening]]).

**Acceptance Criteria:**
- [x] `warmup_order(rng, None)` returns exactly today's order
- [x] For every `start_band`, the order has 14 entries, two per band; each pass is sorted by distance, commoner first on ties
- [x] `start()` stores `start_band`; a resumed session uses the stored value even if the plan's level has since changed
- [x] Simulation with the new order: 95% coverage and mean range width no worse than today's beyond simulation noise, for a right level and for one two levels off; figures filed in the tech page

**Technical Notes:**
`_warmup_order` in `services/calibration_placement.py` is called from `start`, `_resume_item` and `answer` (twice); pass the session's `start_band` to all of them. A learner with no plan row gets NULL. Learners may stop only after the 14 opening words, so ending early is not affected.

**Files to Create / Modify:**
- `services/placement_design.py` — `warmup_order`
- `services/calibration_placement.py` — `_warmup_order`, `_insert_session`, `start`
- `tests/placement_sim_model.py`, `tests/test_placement_design.py`, `tests/test_placement_routes.py`

**Verification:**
`pytest tests/test_placement_design.py tests/test_placement_routes.py`, then the simulation for zh, ja and en.

---

## TASK-1364: Welcome API: options and save

**Status:** [?] Done (repo) 2026-12-22, awaiting the deploy
**Feature:** welcome-flow
**Type:** feature
**Complexity:** M
**Depends On:** TASK-1361

**Description:**
Add `GET /api/welcome/options` and `POST /api/welcome` as specified in [[features/welcome-flow.tech]]. The save creates the study plan, records the stated level and native language, and marks the welcome as seen in one request.

**Acceptance Criteria:**
- [x] Template choice at 10, 30, 44, 45 and 120 minutes gives the 30, 30, 30, 45 and 60 templates
- [x] New words a day is `max(10, minutes // 6)` from the chosen minutes
- [x] Repeating the request gives the same stored state
- [x] A failure at any point leaves `has_seen_welcome` false
- [x] 400 for an unknown language, level or module, minutes outside 10 to 120, or every module excluded
- [x] `next` is `session` for `new` or when the placement is not ready for the language, otherwise `placement`

**Technical Notes:**
Reuse `apply_template`, `update_plan` and `available_modules` in `services/study_plan_settings.py`. If the learner already has a plan for the language, the save overwrites its time and skills, as they have just chosen them. Rate-limit it like the study-plan writes (`web/rate_limits.py`).

**Files to Create / Modify:**
- `routes/welcome.py`, `services/welcome.py`, `models/welcome.py` — new
- `app.py` — register the blueprint
- `tests/test_welcome_routes.py` — new
- `wiki/api/rpcs.tech.md` — the two endpoints

**Verification:**
`pytest tests/test_welcome_routes.py`.

---

## TASK-1365: Welcome page: the guided steps

**Status:** [?] Done (repo) 2026-12-22, awaiting the deploy
**Feature:** welcome-flow
**Type:** feature
**Complexity:** L
**Depends On:** TASK-1364

**Description:**
Rebuild `/welcome` as the stepper in `wiki/demos/welcome-a-guided.html`: languages, level, daily time, skills as a four-across grid of stamps, ready. Then hand over to the existing placement or session page. Remove what it replaces in the same change.

**Acceptance Criteria:**
- [x] Matches the prototype at 360, 390 and 1280 px, in light and dark, without sideways scrolling
- [x] Each stamp is a switch with a visible name and minutes; off shows a dashed outline and the word "Off"; the last one on cannot be turned off
- [x] Minutes on the stamps add up to the chosen daily time
- [x] Works by keyboard; focus moves to the heading on each step
- [x] A failed save keeps the learner and their answers on the last step with a retry
- [x] Skip and "brand new" both end at the daily session with the plan saved
- [x] Gone: the old welcome content, the "studied before" gate, `ld_onboarding`, and their styles, strings and tests

**Technical Notes:**
No switch between old and new. `static/js/pages/base.js` also uses the name `langGate`; check whether that is related before touching it. No inline script ([[decisions/ADR-084-csp-enforced-and-access-token-storage]]). Use the app's `ld-*` components and theme tokens. The older-HSK conversion is included (WQ4 default).

**Files to Create / Modify:**
- `templates/onboarding.html`, `static/js/pages/onboarding.js`, `static/css/pages/onboarding.css` — rewritten
- `templates/language_selection.html`, `static/js/pages/language-selection.js` — remove the gate
- `static/js/pages/placement.js` — finish at the session when `from=welcome`
- `tests/unit/welcome.test.js` — new; `tests/unit/language-selection-gate.test.js` — delete
- `static/i18n/*.json` — English strings

**Verification:**
Vitest and eslint, then the five paths (brand new, stated level, not sure, skip, failed save) in Chromium for zh, ja and en.

---

## TASK-1366: Translate and review the welcome text

**Status:** [~] In Progress — drafts written in all four languages; a native speaker has not read them
**Feature:** welcome-flow
**Type:** docs
**Complexity:** S
**Depends On:** TASK-1365

**Description:**
Translate the `welcome.*` strings into Spanish, Japanese and Chinese, and have native speakers check them with the level descriptions.

**Acceptance Criteria:**
- [x] No missing `welcome.*` key in `en`, `es`, `ja` or `zh`
- [ ] Level descriptions checked against the published HSK, JLPT and CEFR descriptions
- [ ] A native speaker has read the Japanese and Chinese text

**Technical Notes:**
The native check needs a person; until then mark the task blocked on it, not done.

**Files to Create / Modify:**
- `static/i18n/es.json`, `ja.json`, `zh.json`

**Verification:**
Load `/welcome` in each interface language at 360 px and check nothing is cut off.

---

## TASK-1367: Launch and check the welcome flow

**Status:** [ ] Not Started
**Feature:** welcome-flow
**Type:** infra
**Complexity:** S
**Depends On:** TASK-1363, TASK-1365

**Description:**
With the owner's approval, apply the migration, deploy, and take a new account through the flow on the live site.

**Acceptance Criteria:**
- [x] Migration post-checks pass before the deploy
- [ ] A new account reaches the placement, whose first word comes from the stated level's band, and then a session without the turned-off skills
- [ ] An existing learner logs in and is not sent to the welcome
- [ ] The test account is removed afterwards, with the owner's approval

**Technical Notes:**
Order: migration, then deploy. The code reads the new columns and has no fallback without them.

**Files to Create / Modify:**
- `wiki/features/welcome-flow.md`, `welcome-flow.tech.md` — status

**Verification:**
The acceptance criteria are the check.

---

## TASK-1391: The stated level reaches the lessons

**Status:** [x] Done 2026-12-27: migration applied live; the code needs a deploy
**Feature:** welcome-flow
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** none

**Description:**
Items 3 to 8 and 10 of [[reviews/learner-walkthrough-hsk7-n2-2026-12-27]], decided in
[[decisions/ADR-094-stated-level-stands-in-for-ability]]. Pre-study, new words, flashcards, test selection and starting ratings use the
stated level until a placement measures the vocabulary. The level is shown and changed on Me. A stalled placement answer or
recommendation read is tried a second time.

**Acceptance Criteria:**
- [x] Coming from the welcome starts a new check; an open one at another level is replaced.
- [x] A stalled answer is given up after 4 s and tried once more; the page says it is still saving.
- [x] New flashcards of known words are neither shown nor counted; untested common words are not "new" in pre-study.
- [x] Me shows the level; a change is saved and rebuilds today's session.
- [x] The migration is applied; `tests/sql/check_function_acls.sql` is clean; test selection reports source `stated_level`.
- [x] After applying: archive the migration files it fully supersedes (`migrations/CLAUDE.md`).

**Files to Create / Modify:**
- `services/stated_level.py`, `services/vocabulary/known_cards.py`, `services/optional_rpc.py` (`call_twice`)
- `migrations/stated_level_ability.sql` and its rollback

**Verification:**
`python -m pytest tests/test_stated_level.py tests/test_known_cards.py tests/test_optional_rpc_call_twice.py -q`. On Me, change "Your level"
and see the flashcard count on the session page follow it.

---

## TASK-1392: Owner's picks from the HSK 7 / N2 walkthrough

**Status:** [x] Done 2026-12-27
**Feature:** test-prestudy, knowledge-report, seal-calendar, tests
**Type:** bug
**Complexity:** M (3-8h)
**Depends On:** TASK-1391

**Description:**
Owner, 2026-12-27: "Fix 12, 9, me opening on first lang in list, signing in should go to language selection, the month complete sheet popping up late in the month
(should only show up once for the user). Need vocab pop up. Results need explanations". Signing in already goes to language selection and the vocabulary pop-up
after a test stays: no change for either.

**Acceptance Criteria:**
- [x] A prestudied retry moves both ratings by half the retry factor (`tests/sql/test_prestudied_retry_half_weight.sql`).
- [x] `migrations/prestudied_retry_half_weight.sql` is applied live (2026-12-27).
- [x] The default goal of "My vocabulary" is the stated level; after a placement the page does not ask for one again.
- [x] Me opens on the language being studied.
- [x] The month-end scroll opens by itself once per learner and month, in the first week only.
- [x] Every question of an active test has a checked explanation, in the database or in `data/test_explanations/2026-12-27.json`, except the six below.
- [x] That file is uploaded (3,087 written, 2026-12-27): `python scripts/write_test_explanations.py upload --file data/test_explanations/2026-12-27.json --apply`.
- [x] The six questions whose answer the passage did not clearly support are rewritten live with an explanation (five got a new option or answer, `0043b7ed` a new question); two blind readers each picked the answer and could defend no other option. Before and after: `data/test_explanations/2026-12-27-question-fixes.json`. Questions: `7bb7573f-3a2c-48a7-ae62-bf362871da3f`, `5e95a60e-4030-4c0e-8ad1-999814026950`, `0043b7ed-feca-4112-b411-06c35cd270bc`, `8bd0236a-00e4-460f-a7d8-5aefb774e428`, `0fdcdcfa-8090-4e81-96ed-3878400c738c`, `703507d6-fb24-47cb-af3b-616a8f12da23`.

---

## TASK-1393: Small fixes from the HSK 7 / N2 walkthrough

**Status:** [x] Done 2026-12-27 (code on the branch, needs a deploy; the two meanings are live)
**Feature:** study-session, dual-translation, dt-guided-self-repair, profile
**Type:** bug
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
Owner, 2026-12-27: fix items 5, 6, 8, 9 and 10 of the remaining list from [[reviews/learner-walkthrough-hsk7-n2-2026-12-27]].

**Acceptance Criteria:**
- [x] Today's title counts pre-study by its own name and leaves optional tests out, so it agrees with the plan under it (`summaryLine` in `controller.js`).
- [x] Me names the Counters skill in all four interface languages (`test_list.counter_drill`).
- [x] "What you'll be graded on" is in the learner's own language, English when the rubric lacks it (`_rubric_descriptors_for`). The grader's prompt is unchanged.
- [x] "Fix your sentences" shows once: the loading screen no longer repeats it.
- [x] The hints for a missing or an extra word say so plainly in English, Chinese and Japanese (`repair-hints/2026-12-27.1`).
- [x] 可以 and 抓住 have English meanings (four `llm_gloss` rows).

**Verification:**
`npx vitest run tests/unit/session-controller-resume.test.js tests/unit/session-dt-repair-player.test.js tests/unit/profile-level.test.js`; `pytest tests/test_dt_repair_hints.py tests/test_dual_translation_routes.py`.

---

## TASK-1394: Word counts, slow submit and large practice reply

**Status:** [x] Done 2026-12-27 (migration live; the code is on the branch and needs a deploy)
**Feature:** study-session, practice-engine, tests
**Type:** bug
**Complexity:** M (3-8h)
**Depends On:** none

**Description:**
Owner, 2026-12-27: "Count words for 12. Fix 17 slow submit. Fix the large practice download." Causes: [[reviews/learner-walkthrough-hsk7-n2-2026-12-27]].

**Acceptance Criteria:**
- [x] Today, the overdue messages and "Keep going" count words (`due_words`, `overdue_words`); minutes still use expected exercises.
- [x] Practice counts a word once, so its total equals Today's (checked live: 23, 45 and 57 words on both).
- [x] After a submit, flashcards and ladder rows never hold up the answer. They use the ratings the test just wrote, so frequency inference beside them cannot change them.
- [x] Several words becoming known need one inference call, for the rarest of them.
- [x] The new-word drill fetches only exercises the word's session can show, and no exercise carries the Traditional copy.

**Technical Notes:**
`migrations/review_due_words.sql` (rollback beside it), `services/attempts.py::track_vocabulary`, `knowledge_service.infer_from_frequency`, `prestudy.rated_known(p_known=)`, `init_ladders(p_known_by_sense)`, `intro_drill._block_exercise_rows`, `script_serving.drop_mirror`.

**Verification:**
`tests/sql/test_review_due_words.sql` on a scratch database; `pytest tests/test_tests_routes_refactor.py tests/test_study_session_tail.py tests/test_exercise_content_session_readers.py`.

---

## TASK-1395: English meanings for nine Chinese flashcard words

**Status:** [x] Done (2026-12-27)
**Feature:** vocabulary
**Type:** bug
**Complexity:** XS (<1h)
**Depends On:** none (the write to the live database needs the owner's yes)

**Description:**
Nine Chinese words are on learners' flashcards but have no English meaning, so an English speaker sees the Chinese definition. 可以 and 抓住 had the same fault and were fixed in TASK-1393. Write a simple and a standard English gloss for each, the same way.

**Acceptance Criteria:**
- [x] Sense rank 1 of each word has a `simple` and a `standard` row in English: 不是 (25146), 办公室 (25688), 原 (25426), 差评 (32282), 成立 (25306), 确实 (25491), 评 (28349), 镜子 (29883), 骑手 (32272). The numbers are `dim_vocabulary.id`.
- [x] No other row changes.

**Technical Notes:**
Follow the `cross-language-glosses` skill. Glosses are short equivalents ("office"), not sentences. No embedding is needed: a gloss row uses its native row's vector. On 2026-12-27, 10,282 of 15,571 Chinese words and 1,541 of 8,638 Japanese words had no English gloss; most are on nobody's cards and are not part of this task.

**Files to Create / Modify:**
- none in the repository (18 rows in `dim_word_senses`)

**Verification:**
`python scripts/export_gloss_worklist.py --source-language zh --target-languages en --vocab-ids 25146,25688,25426,32282,25306,25491,28349,29883,32272 --out-dir DIR`, then `scripts/upload_glosses.py --batch-file … --glosses-file … --dry-run`, then `--apply`. A second export finds nothing left to write.

**Result (2026-12-27):** 18 rows written to the live database (a simple and a standard gloss for each of the nine words, written in the session). A second export found nothing left to write.

---

## TASK-1396: Rebuild the start-up gloss files

**Status:** [x] Done (2026-12-27)
**Feature:** practice-engine
**Type:** infra
**Complexity:** XS (<1h)
**Depends On:** TASK-1395 (so that its words are included)

**Description:**
The server reads word meanings at start from `data/lexicon/gloss_pool_1_2.json.gz` and `gloss_pool_3_2.json.gz`, built 2026-12-22. By 2026-12-27 they lacked 2,752 Chinese and 740 Japanese meanings, which every restart fetches again. About 120 Japanese meanings were edited since; a restart shows their old text for up to six hours.

**Acceptance Criteria:**
- [x] Both files are rebuilt and committed.
- [x] After a restart the loader fetches only meanings written after the new build.

**Technical Notes:**
The script only reads the database. Rebuild again after any large gloss upload or edit; [[scripts/exercises]] describes the script.

**Files to Create / Modify:**
- `data/lexicon/gloss_pool_1_2.json.gz`, `data/lexicon/gloss_pool_3_2.json.gz` — rebuilt

**Verification:**
`PYTHONPATH=. python scripts/build_gloss_pool_files.py --check` for the counts, then without `--check`; `pytest tests -k gloss_pool`.

**Result (2026-12-27):** Rebuilt with `--strict`: 10,602 rows (zh→en) and 14,410 rows (ja→en), both up to sense id 139548. The loader fetches only rows newer than that id (`definition_serving._newer_rows`); a live restart was not watched. Takes effect at the next deploy.

---

## TASK-1397: Warn before the learner types when grading is down

**Status:** [?] Waiting: the owner left it for now (2026-12-27)
**Feature:** dual-translation
**Type:** feature
**Complexity:** M (3-8h)
**Depends On:** none

**Description:**
When the grading key is refused or out of credit, a learner finds out only after writing and submitting a translation (503 `GRADING_UNAVAILABLE`; the text is kept). The owner is not told; there is only a line in the server log.

**Acceptance Criteria (proposed, to confirm when it is picked up):**
- [ ] A notice shows before the text box when the latest grading calls were refused; it goes away after the next success.
- [ ] While grading is down, translation is not part of the day's required work.
- [ ] The owner is alerted when the key fails, and before it expires or runs out.

**Technical Notes:**
`dt_grading_call` already stores `status`, `error` and `created_at` for each call. The nightly model check in `web/scheduler.py` is the place for a key check. How to alert the owner (email or other) is not decided.

**Verification:**
With an invalid key in a local server, open a translation: the notice shows before typing.
