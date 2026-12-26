---
title: "DT: lock-in drill after Show answer — Task Breakdown"
feature: dt-guided-self-repair
prose_page: ../features/dt-guided-self-repair.md
tech_page: ../features/dt-guided-self-repair.tech.md
total_tasks: 12
done: 11
last_updated: 2026-12-04
---

# DT: lock-in drill after Show answer — Task Breakdown

Decision: [[decisions/ADR-079-dt-show-answer-lock-in-drill]] (proposed). Specification: [[features/dt-guided-self-repair.tech]] §18 (§18.1a for the
low-grade rule). Everything below implements that section; where this file and §18 disagree, §18 wins and this file is the defect.

**Scope in one paragraph.** After the answer is shown in the repair sheet (the learner tapped "Show answer", or the checks ran out, or
the answer was shown without being asked for and the sentence is low-graded: penalty ≥ 5), the learner copies it five times, fills three
rounds of random gaps, then re-translates it in full. Not after a self-repair, "Mine is fine", "No issue found", `grader_failed`,
`budget`, or an `unsure` step. No cap. No change to the outcome, the queue, the schedule or any score.

**Rules for every task**
- Do **not** apply the migration to any database, and do not run any SQL against a live project (TASK-1328 is the owner's go-ahead).
- Do not change `outcome`, `queue_status`, `due_on`, `failed_sittings` or scores anywhere in the drill path.
- The `drill` object appears **only** in the response of `reveal` and of the check that closes with an automatic reveal; never in any
  pre-reveal response (session payload, open, hint, redacted submit, practice/due).
- Existing tests keep passing; the contract fixtures change only by the added `drill` field (and new fixtures).
- Python from the venv at `/tmp/claude-0/s/885782180174/scratchpad/venv/bin/python`; `npm` dependencies are installed in the repo.

**Work packages (file ownership for parallel work)**

| Package | Tasks | Owns (no other package edits these) |
|---|---|---|
| WP-DB | 1317 | `migrations/dt_repair_drill_event*.sql`, `tests/test_dt_repair_migration.py` |
| WP-BE | 1318, 1319, 1320 | `services/dual_translation/repair/{drill,settings,service}.py`, `routes/dt_repair.py`, `tests/test_dt_repair_drill*.py`, additions to `tests/test_dt_repair_service.py` and `tests/test_dt_repair_routes.py` |
| WP-FE | 1321, 1322, 1323, 1324 | `static/js/dt-repair-sheet.js`, `static/css/dt-repair.css`, `static/i18n/{en,zh,ja,es}.json`, `tests/unit/dt-repair-sheet.test.js`, `tests/e2e/dt-repair/*` |
| WP-INT | 1325, 1326 | contract fixtures and tests, schema / api docs, index, log, master (after the others) |

---

## TASK-1317: Migration widening the `dt_repair_event.kind` CHECK (written, not applied)

**Status:** [x] Done (2026-12-04, repo; applied live 2026-12-05, see TASK-1328)
**Feature:** dt-guided-self-repair
**Type:** infra
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
Add `drill_finished` to the CHECK constraint on `dt_repair_event.kind` so one row per drill can be logged. The change is additive: the
existing eight kinds stay. Write the forward file and a rollback file in the repository's migration style; do not apply either.

**Acceptance Criteria:**
- [ ] `migrations/dt_repair_drill_event.sql` drops and recreates the `kind` CHECK with the nine values `step_opened`, `hint_shown`, `revision_checked`, `answer_shown`, `disputed`, `kept`, `skipped`, `episode_closed`, `drill_finished`, guarded so a second run is harmless (look at `migrations/dt_guided_self_repair.sql` and the prestudy known-word migration for the house style; use the constraint's real name, found in the existing migration).
- [ ] `migrations/dt_repair_drill_event_rollback.sql` restores the eight-value constraint and first deletes `drill_finished` rows, with a comment saying so.
- [ ] `tests/test_dt_repair_migration.py` has new cases in the existing style: both files exist, contain the nine / eight kinds, are guarded, and are free of any statement other than the constraint change and the row delete.
- [ ] Nothing was applied anywhere.

**Technical Notes:** [[features/dt-guided-self-repair.tech]] §18.7; DDL of the table at §9.1 and [[database/schema.tech]] (`dt_repair_event`, section "guided self-repair").

**Files to Create / Modify:**
- `migrations/dt_repair_drill_event.sql`, `migrations/dt_repair_drill_event_rollback.sql` — new
- `tests/test_dt_repair_migration.py` — new cases

**Verification:** `python -m pytest tests/test_dt_repair_migration.py -q` passes.

---

## TASK-1318: Drill planner — units, random gap rounds, sentence penalty

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** M (3-8h)
**Depends On:** none

**Description:**
Create the pure module `services/dual_translation/repair/drill.py` with `plan_rounds(answer_sentence, answer_marks, l2_code, item_id, sitting)`
(§18.3) and `sentence_penalty(errors, weights, min_confidence)` plus `is_low_graded(...)` (§18.1a). No database, no model, no I/O.

**Acceptance Criteria:**
- [ ] Units: en / es = runs of letters, digits, apostrophes, hyphens; zh = jieba segmentation (the segmenter `services/dictation/tokenizer.py` uses), falling back to one unit per character when jieba is missing; ja = one unit per non-punctuation character. Punctuation and whitespace are never units and never in a gap.
- [ ] Rounds = `min(3, max(1, n − 1))`; shares from the first entries of `0.3,0.5,0.7`; blank count `clamp(floor(share × n + 0.5), 1, max(1, n − 1))`.
- [ ] Each round blanks at least one unit overlapping an `answer_marks` span (when marks exist); consecutive units merge into one gap; gaps are sorted `[start, end]` code-point spans into `answer_sentence`.
- [ ] Deterministic: the same `(item_id, sitting, round, attempt)` always gives the same gaps (use `random.Random(f"{item_id}:{sitting}:{round}:{attempt}")`, not the global generator); `retry_gaps` (attempt 1) is resampled up to 5 times to differ from `gaps`, accepted equal for sentences too short to differ.
- [ ] `sentence_penalty` sums `weights[severity]` (minor / major / critical) over errors with `confidence ≥ min_confidence`; `is_low_graded` is `penalty ≥ threshold`. One minor = not low; one major = low; five minors = low; a major with confidence below 0.45 adds nothing.
- [ ] Unit tests in `tests/test_dt_repair_drill.py` for every point above, plus n = 1, 2, 3, 4, 12 sentences, a 60-character Japanese sentence, a Chinese sentence with and without jieba, empty `answer_marks`, and an emoji / combining-character sentence (offsets are code points, not UTF-16).

**Technical Notes:** [[features/dt-guided-self-repair.tech]] §18.3 and §18.1a; severity weights are the rubric's `severity_weights` (minor 1, major 5, critical 25; [[business-rules/translation-error-taxonomy]]), passed in by the caller, never hard-coded in `drill.py`.

**Files to Create / Modify:**
- `services/dual_translation/repair/drill.py` — new
- `tests/test_dt_repair_drill.py` — new

**Verification:** `python -m pytest tests/test_dt_repair_drill.py -q`.

---

## TASK-1319: Settings and the `drill` payload on the answer responses

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** TASK-1318

**Description:**
Add the drill settings and make `service.reveal` and the closing `service.check` (automatic reveal) return the `drill` object of §18.1 when the
item qualifies, else `"drill": null`. Compute the sentence penalty from the sentence's error rows (the same rows `_mistake_marks` reads) and the
rubric's severity weights.

**Acceptance Criteria:**
- [ ] `settings.py` has `DT_REPAIR_DRILL` (true), `DT_REPAIR_DRILL_COPIES` (5), `DT_REPAIR_DRILL_GAP_SHARES` (`0.3,0.5,0.7`), `DT_REPAIR_DRILL_GAP_MISSES` (2), `DT_REPAIR_DRILL_FULL_CHECKS` (2), `DT_REPAIR_DRILL_LOW_PENALTY` (5), read like the existing settings (invalid values fall back to the default).
- [ ] `drill` is non-null iff the flag is on and the item closed with the answer shown and: `answer_reason` is `asked` or `auto_cap` (trigger `asked` / `auto_cap`, any severity), or `answer_reason` is `direct` and the sentence is low-graded (trigger `low_grade`). Never for `grader_failed`, `budget`, heading `no_issue` / `disputed`, `unsure` steps, or outcomes `self_repaired` / `repaired_alternative` (including after the "what kind" or clue hint).
- [ ] The payload has `trigger`, `copies`, `copy_text`, `copy_marks`, `rounds` (each `share`, `gaps`, `retry_gaps`), `full` (`retranslate` when a sentence-level own-language prompt exists, else `recall`), `prompt_l1`, `full_checks`, `gap_misses`, exactly as in §18.1.
- [ ] On every entry point: the repair pass, the daily-session block and the page's review (the `surface` argument), with no cap.
- [ ] `drill` is absent (not even null) from `open`, `hint`, the session payload, the redacted submit and `practice/due`; a test walks all of them for a seeded item and asserts the key `drill` and the answer sentence are absent before the reveal.
- [ ] `outcome`, `queue_status`, `due_on`, `failed_sittings` after a reveal are byte-identical with the drill on and off.
- [ ] The eligibility matrix of §18.9 is covered by service tests (new class `TestDrillPayload`).

**Technical Notes:** The reveal response currently carries `{item_id, closed, outcome, answer, back_later}` (§4.7); add `drill` beside `answer`. The pass `direct` steps are revealed on display with `reason: direct`; daily `direct` steps are tapped (`asked`) and are therefore always eligible. Severity weights: find where the rubric `severity_weights` is read for grading and reuse that accessor.

**Files to Create / Modify:**
- `services/dual_translation/repair/settings.py`, `services/dual_translation/repair/service.py` — settings, payload
- `tests/test_dt_repair_service.py` — `TestDrillPayload`

**Verification:** `python -m pytest tests/test_dt_repair_service.py tests/test_dt_repair_drill.py tests/test_dt_repair_planner.py -q`.

---

## TASK-1320: `drill/check` and `drill/finish` endpoints

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** TASK-1317, TASK-1319

**Description:**
Add `POST /repair/items/<id>/drill/check` (phase 3 re-check with its own counter) and `POST /repair/items/<id>/drill/finish` (one `drill_finished`
event) to the service and the blueprint, exactly as in §18.4–§18.5.

**Acceptance Criteria:**
- [ ] `drill/check`: 409 `NO_DRILL` unless the item is closed `answer_shown` / `shown_directly` and qualifies for a drill; validation as the existing check (non-empty, ≤ `DT_REPAIR_TEXT_MAX_CHARS`, ≤ 2 × original + 40). Original sentence → `unchanged`, no model call; Tier 0 equal to the reference → `fixed` with no model call; else `recheck_sentence` subject to the daily allowance and `DT_REPAIR_DRILL_FULL_CHECKS` (2) model checks. Response shape and `drill_over` rules exactly as §18.4 (second `still_flagged`, `budget_exhausted`, or second consecutive `error` end the drill and return `answer`).
- [ ] A drill check writes no row; a second call while one is in flight returns 409 `CHECK_IN_PROGRESS`.
- [ ] `drill/finish` writes exactly one `dt_repair_event` row (`kind = 'drill_finished'`, `hint_level = 4`, `result` only when it is one of the table's four values, `text` ≤ 400, `result_detail` per §18.5 including `trigger`), idempotent on `(item_id, client_check_id)`; it changes nothing else on the item or session.
- [ ] Both routes: `@supabase_jwt_required`, flag check, ownership check, `api_success` / `api_error`, the store's unknown-event-kind path degrades (a database without the migration answers `drill/finish` success with nothing written and logs once, never a 500 to the learner).
- [ ] Tests in `tests/test_dt_repair_service.py` and `tests/test_dt_repair_routes.py`: every branch above, the in-memory store gains the `drill_finished` kind, and the model is never called in the unchanged / Tier 0 cases (assert the recheck stub is not hit).

**Technical Notes:** §18.4, §18.5; follow the shape of `check` (§4.6) and `reveal` (§4.7) for validation, budget (`budget.recheck_allowed`) and error mapping; `store.py` holds the event insert and its in-memory twin.

**Files to Create / Modify:**
- `services/dual_translation/repair/service.py`, `services/dual_translation/repair/store.py` (only if the event insert needs the new kind) — service functions
- `routes/dt_repair.py` — two routes
- `tests/test_dt_repair_service.py`, `tests/test_dt_repair_routes.py` — cases

**Verification:** `python -m pytest tests/test_dt_repair_service.py tests/test_dt_repair_routes.py -q`.

---

## TASK-1321: Sheet — "Practise it" button and the copy ×5 phase; strings

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** TASK-1319 (contract only; code against the §18.1 shape)

**Description:**
When an answer response carries a non-null `drill`, the answer view's primary button reads "Practise it" instead of Next, and opens view
`drill_copy` (§18.2): the answer sentence with the changed phrase in bold + underline, "Copy {i} of 5", five dots, an empty box.

**Acceptance Criteria:**
- [ ] A copy counts only on an exact Tier 0 match (client twin of `normalize_text`; reuse the sheet's existing client normalisation from the check flow), evaluated on `input` only when `!event.isComposing` and again on `compositionend`; a match clears the box and advances the counter by itself, no Enter.
- [ ] Enter on a non-matching non-empty box marks the first differing character (dotted underline + sr-only "Check the marked character"), shakes once unless reduced motion, does not count, keeps the text.
- [ ] Paste, drop, `insertFromPaste`, `insertFromDrop`, `insertFromYank` do nothing; the box has `autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false"`.
- [ ] After `copies` counted copies the sheet moves to the gaps phase (stubbed until TASK-1322); `drill: null` leaves today's screen and today's Next untouched on both surfaces.
- [ ] Strings `dt_repair.drill_start`, `drill_copy_title`, `drill_copy_count`, `drill_copy_mark` in en, zh, ja, es (locale parity test passes); zh / ja / es texts are drafts and the file says nothing misleading about review.
- [ ] vitest cases in `tests/unit/dt-repair-sheet.test.js` for each point above including a composition sequence.

**Technical Notes:** The view machine is §8.5 and `fitAnswer` already steps long sentences down; reuse both. Marks are never colour alone.

**Files to Create / Modify:**
- `static/js/dt-repair-sheet.js`, `static/i18n/{en,zh,ja,es}.json`, `tests/unit/dt-repair-sheet.test.js`

**Verification:** `npx vitest run tests/unit/dt-repair-sheet.test.js`; the locale parity test; `npm run lint`.

---

## TASK-1322: Sheet — fill-the-gaps phase

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** TASK-1321

**Description:**
View `drill_gaps` (§18.3 client part): the learner's own-language sentence on top, the answer sentence with each gap replaced by a sized text input,
heading "Fill the gaps · round {r} of {R}", three rounds from `drill.rounds`.

**Acceptance Criteria:**
- [ ] Each gap is an input with `aria-label` "Gap {j} of {m}"; judged on blur / Enter and automatically on an exact Tier 0 match (not mid-composition); a match locks the gap and focuses the next.
- [ ] A non-matching non-empty gap is a miss (dotted underline + sr text); after `gap_misses` (2) misses the gap is filled in, marked "shown" (bold + text label), and the round is recorded as not clean.
- [ ] A round with every gap typed correctly passes; a not-clean round repeats once with `retry_gaps`; after that the learner moves on whatever the result; after the last round the sheet goes to the full phase.
- [ ] The same `drill` payload always renders the same gaps (a reload mid-drill restarts the drill from copy 1 with identical gaps); no random choice on the client.
- [ ] The answer is not visible as a whole during this phase (only the gap sentence); pasted text is blocked as in TASK-1321.
- [ ] Strings `drill_gaps_title`, `drill_gap_label`, `drill_gap_shown` in four locales; vitest cases for the miss / shown / repeat-once / move-on paths.

**Files to Create / Modify:**
- `static/js/dt-repair-sheet.js`, `static/i18n/{en,zh,ja,es}.json`, `tests/unit/dt-repair-sheet.test.js`

**Verification:** `npx vitest run tests/unit/dt-repair-sheet.test.js`.

---

## TASK-1323: Sheet — full phase, finish, close behaviour

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** TASK-1322, TASK-1320 (contract only)

**Description:**
View `drill_full` (§18.4): `retranslate` shows the own-language sentence and an empty box checked through `drill/check`; `recall` hides the
sentence and compares exactly on the client. Then `drill/finish`, then the sheet's normal Next / Finish behaviour.

**Acceptance Criteria:**
- [ ] `retranslate`: Check posts `{surface, text, since_prev_ms, active_ms}`; results `fixed` / `no_issue_found` end the drill; `still_flagged` with a check left says "Still not quite. Try again." and keeps the box; `drill_over: true` with an `answer` shows the answer once more then ends; `unchanged` says it is the same; `error` keeps the text and a second consecutive error ends the drill (`full_unchecked`), never a dead end.
- [ ] `recall`: two failed exact tries show the answer once more and end the drill (`full_failed`).
- [ ] On every ending the sheet posts `drill/finish` once with `ended`, `copies_done`, `copy_misses`, `rounds`, `full`, `active_ms`, a fresh `client_check_id`; a failed finish is ignored (never blocks).
- [ ] × / Escape during any drill phase closes the sheet through the existing close path and posts `drill/finish` with `ended: "abandoned"` via `fetch` with `keepalive`; the pass still posts `finish{closed_early:true}`, daily posts nothing else (the item was closed at the reveal).
- [ ] After the drill ends the sheet goes where Next would have gone (next step, summary, or daily close); the learner's outcome counts in the summary are unchanged by the drill.
- [ ] Strings `drill_full_title`, `drill_again`, `drill_done` in four locales; vitest cases for each ending and for close-mid-drill.

**Files to Create / Modify:**
- `static/js/dt-repair-sheet.js`, `static/i18n/{en,zh,ja,es}.json`, `tests/unit/dt-repair-sheet.test.js`

**Verification:** `npx vitest run tests/unit/dt-repair-sheet.test.js`.

---

## TASK-1324: Drill styling and no-scroll checks

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** M (3-8h)
**Depends On:** TASK-1323

**Description:**
Style the three drill views and extend the no-scroll harness. The sheet must never scroll on any view.

**Acceptance Criteria:**
- [ ] `static/css/dt-repair.css` styles `drill_copy`, `drill_gaps`, `drill_full`: counter and dots, bold + underline changed phrase, gap inputs sized to their text, a dotted-underline miss state and a bold "shown" state; works in light and dark; no colour-only meaning; reduced motion removes the shake.
- [ ] `tests/e2e/dt-repair/noscroll.cjs` covers the three views at 390×844, 375×667, 1280×800 and two keyboard-open viewports, en / zh / ja UI, including a 60-character Japanese answer sentence and a 40-word English sentence; zero scroll overflow on the sheet.
- [ ] `npm run lint:css` and `npm run lint` pass.
- [ ] If a headless browser is available here the harness is run and its result stated; if not, say so (no claim of a pass that was not run).

**Files to Create / Modify:**
- `static/css/dt-repair.css`, `tests/e2e/dt-repair/noscroll.cjs`

**Verification:** `node tests/e2e/dt-repair/noscroll.cjs` (see the file's header for its invocation) and the lint commands.

---

## TASK-1325: Contract fixtures and leak tests

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** test
**Complexity:** M (3-8h)
**Depends On:** TASK-1320, TASK-1323

**Description:**
Regenerate the contract fixtures (`DT_REPAIR_WRITE_FIXTURES=1`) so `reveal` and `check_auto_reveal` carry `drill`, add fixtures for `drill_check_*` and `drill_finish`, and replay them through the sheet in `tests/unit/dt-repair-contract.test.js`.

**Acceptance Criteria:**
- [ ] The fixture diff is only the added `drill` field and the new fixtures.
- [ ] The contract test asserts: no pre-reveal fixture contains `drill`; the reference sentence is absent from the DOM, storage and sheet state before the reveal; the drill screens render from the real responses.
- [ ] `tests/test_dt_repair_contract.py` passes with the new fixtures.

**Files to Create / Modify:**
- the fixtures directory used by `tests/test_dt_repair_contract.py`, `tests/unit/dt-repair-contract.test.js`

**Verification:** `python -m pytest tests/test_dt_repair_contract.py -q`; `npx vitest run tests/unit/dt-repair-contract.test.js`.

---

## TASK-1326: Documentation sync

**Status:** [x] Done (2026-12-04, repo; not deployed)
**Feature:** dt-guided-self-repair
**Type:** docs
**Complexity:** S (1-3h)
**Depends On:** TASK-1320

**Description:**
Bring the wiki in line with what was built: [[database/schema.tech]] (`dt_repair_event.kind` list), [[api/rpcs.tech]] (two routes), the status line of ADR-079 and of the tech page §18 (built in the repo / not deployed / migration not applied), [[tasklist/master]], index and log.

**Acceptance Criteria:**
- [ ] Every claim says what was verified and what was not; nothing says "live" or "applied".
- [ ] Task statuses in this file, in master and in the log agree.

**Files to Create / Modify:**
- `wiki/database/schema.tech.md`, `wiki/api/rpcs.tech.md`, `wiki/decisions/ADR-079-dt-show-answer-lock-in-drill.md`, `wiki/features/dt-guided-self-repair.tech.md`, `wiki/tasklist/archive/master-pre-2026-12-22.md`, `wiki/index.md`, `wiki/log.md`

**Verification:** read the pages; grep for "applied" / "live" in the changed lines.

---

## TASK-1327: Try the drill on a real phone with a Japanese and a Chinese IME

**Status:** [?] Blocked (needs a person with a device)
**Feature:** dt-guided-self-repair
**Type:** test
**Complexity:** S (1-3h)
**Depends On:** TASK-1324

**Description:**
Nothing here has been tried on a real phone, Safari, or an IME keyboard. Open a drill on an iPhone and an Android phone with the Japanese and Chinese keyboards: composition must never count or submit a copy early, auto-advance must feel right, gap inputs must be reachable with the keyboard open, no phone autocorrect may alter a copy.

**Acceptance Criteria:**
- [ ] Each of the four combinations has been tried and the result written in the log (what passed, what did not).

**Verification:** by hand.

---

## TASK-1328: Apply the migration to the live database

**Status:** [x] Done (2026-12-05, applied and verified)
**Feature:** dt-guided-self-repair
**Type:** infra
**Complexity:** XS (<1h)
**Depends On:** TASK-1317

**Description:**
Apply `migrations/dt_repair_drill_event.sql` through the Supabase tooling only when the owner says so, **First confirm the live constraint's name** (`SELECT conname FROM pg_constraint WHERE conrelid = 'public.dt_repair_event'::regclass AND contype = 'c'`): the files assume `dt_repair_event_kind_check`, PostgreSQL's automatic name for the unnamed inline CHECK in `dt_guided_self_repair.sql`, and a different live name would leave the old eight-value constraint in place beside the new one. Then verify the constraint lists the nine kinds and no row changed. Until then a database without it must still work (TASK-1320: `drill/finish` degrades).

**Acceptance Criteria:**
- [x] The owner said to apply it (2026-12-05); the live constraint name was confirmed first (`dt_repair_event_kind_check`, validated, eight kinds, 116 rows, no `drill_finished`); it was applied as migration `dt_repair_drill_event` (version 20261205010917); the constraint now lists the nine kinds, is validated, and the same 116 rows remain; the rollback file is kept.

**Verification:** `SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'dt_repair_event'::regclass AND contype = 'c'`.
