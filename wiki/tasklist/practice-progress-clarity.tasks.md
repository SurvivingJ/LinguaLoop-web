---
title: "Practice Progress Clarity — Task Breakdown"
feature: practice-progress-clarity
prose_page: ../pages/study-session.md
tech_page: ../pages/study-session.tech.md
total_tasks: 5
done: 4
---

# Practice Progress Clarity — Task Breakdown

Owner: "In practice mode, it needs to be clearer how many words/exercises are left — currently it
says session which isn't informative." Decisions (owner, 2026-12-04): the unit is **exercises left**;
queued retries **count**; speed round and the new-word drill get the same treatment. Mockup:
`wiki/demos/practice-progress-mockup.html`. Header right side: option B (accuracy only in practice
mode) — recommended, not explicitly confirmed (see TASK-1312).

---

## TASK-1308: Shared "left" helpers and wording

**Status:** [x] Done (repo)
**Feature:** practice-progress-clarity
**Type:** feature
**Complexity:** S
**Depends On:** none

**Description:** `static/js/session/progress.js`: `pendingProgress` (exercises left, distinct words,
markers excluded, optional extra work for the drill), `leftText`, `wordsLeftText`, `roundText`,
`shortLeftText`, `doneFraction`. Ten new i18n keys in en/es/ja/zh; `intro.progress` loses `{total}`.

**Acceptance Criteria:**
- [x] Singular/plural, "At least N" lower-bound and "All done" wording in all four locales.
- [x] Locale parity tests pass.

**Files to Create / Modify:** `static/js/session/progress.js`, `static/i18n/{en,es,ja,zh}.json`,
`tests/unit/session-practice-progress.test.js`

**Verification:** `npx vitest run tests/unit/session-practice-progress.test.js`; `pytest --noconftest tests/test_i18n_locale_parity.py`

---

## TASK-1309: Players report what is left

**Status:** [x] Done (repo)
**Feature:** practice-progress-clarity
**Type:** feature
**Complexity:** M
**Depends On:** TASK-1308

**Description:** `practice.js`, `speed_round.js` and the new-word drill call `frame.setProgress`.
Practice: left = rest of the list + `retryQueue`; a right answer updates at once, a miss after the
server says whether it requeues (the count never ticks down then up). Ladder markers are not
counted. Drill: `createDrill().exercisesLeft()` (right answers still needed, a lower bound) plus the
round's items, flagged `atLeast`. Header right side: accuracy only when `frame.progressInStrip`,
else "N left · accuracy". Header subtitle: "N words left" (drill keeps "New words — N left").

**Acceptance Criteria:**
- [x] Right answer: left −1. Miss that requeues: unchanged. Round finished: 0.
- [x] Speed round: rest of the list, no word figure.

**Files to Create / Modify:** `static/js/session/players/{practice,speed_round,intro_drill,_exercise_shell}.js`

**Verification:** `npx vitest run tests/unit/session-practice-progress.test.js`

---

## TASK-1310: Strip shows it in practice mode

**Status:** [x] Done (repo)
**Feature:** practice-progress-clarity
**Type:** feature
**Complexity:** M
**Depends On:** TASK-1309

**Description:** `controller.js` `makeFrame` gains `setProgress` and `progressInStrip`;
`updateProgressHeader` shows "N exercises left" in place of the label, the round dots plus
"Round i of n" (a bar of the round when there is one item) and keeps done/total outside practice
mode. `templates/study_session.html`, `session.css` (dots keep a 40px minimum; the count text
shrinks first), practice-mode `aria-label` "Practice progress".

**Acceptance Criteria:**
- [x] Practice mode: strip text, dots/bar and round text as above; daily session unchanged.
- [x] A report from an item no longer on stage is ignored.

**Files to Create / Modify:** `static/js/session/controller.js`, `templates/study_session.html`,
`static/css/redesign/session.css`, `tests/unit/session-practice-strip.test.js`

**Verification:** `npx vitest run tests/unit/session-practice-strip.test.js`; full `npx vitest run` (1,698 pass)

---

## TASK-1311: Wiki and spec updates

**Status:** [x] Done (repo)
**Feature:** practice-progress-clarity
**Type:** docs
**Complexity:** XS
**Depends On:** TASK-1310

**Description:** [[pages/study-session]], [[pages/study-session.tech]], this file, index, log.

**Acceptance Criteria:**
- [x] Strip behaviour and the `frame` contract are documented.

**Verification:** read the two pages.

---

## TASK-1312: Browser check in the real app, and the header choice

**Status:** [ ] Not Started (needs a live run)
**Feature:** practice-progress-clarity
**Type:** test
**Complexity:** S
**Depends On:** TASK-1310

**Description:** Not run in a real app session (no Supabase here): the strip was checked with the
real CSS and markup in a headless browser at 390 and 320 px, and all logic by unit tests. Run
`/session?mode=practice` with a real account and confirm: the strip text, a miss holding the count,
Round i of n across rounds, the new-word drill's "At least N", and a Spanish/Chinese 320 px phone.
Also confirm header option B (accuracy only) or switch to A ("N left · accuracy") by passing
`inStrip=false` in the practice player.

**Acceptance Criteria:**
- [ ] Owner confirms header option A or B.
- [ ] es/ja/zh strings reviewed by a native speaker (drafts).

**Verification:** manual, as above.
