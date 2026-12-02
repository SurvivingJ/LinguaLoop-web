---
title: "DT: past-mistake review as a re-translation, and a grader that skips exact matches — Task Breakdown"
feature: dt-guided-self-repair
prose_page: ../features/dt-guided-self-repair.md
tech_page: ../features/dt-guided-self-repair.tech.md
total_tasks: 2
done: 2
last_updated: 2026-12-02
---

# DT: past-mistake review as a re-translation, and a grader that skips exact matches — Task Breakdown

TASK-1306 and TASK-1307. Owner request, 2026-12-02: reviewing past mistakes must show the mistake, then (on Next) the
sentence in the learner's language with an empty box, then check and grade; and the grader must not be sent a
sentence that exactly matches the reference. Decisions: [[decisions/ADR-076-dt-review-is-a-retranslation]],
[[decisions/ADR-077-dt-grader-skips-exact-match-sentences]].

---

## TASK-1306: The single-call grader is not sent sentences identical to the reference

**Status:** [x] Done (2026-12-02, repo)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
Leave learner sentences that equal their reference sentence out of the single-call grader's user message, keep the
other sentences' numbers, say which were left out, drop any error the model puts in one anyway, and record the
count in the trace and the prompt variant. Switchable with `DT_SINGLE_CALL_SKIP_SAME`.

**Acceptance Criteria:**
- [x] Sentences equal to the reference are absent from the request; the others keep their numbers and decode to the same `sentence_index`.
- [x] An entry inside an omitted sentence is dropped and counted (`omitted_sentence_errors_dropped`), not an unusable-answer signal.
- [x] Switch off restores the old message byte for byte; the repair re-check's prompt is unchanged.
- [x] Variant suffix `_skipsame` (before `_guard`), `sentence_pairs.sent` / `skipped_same` in the trace.
- [x] If every pair is identical nothing is left out.

**Technical Notes:** `single_call_prompts.omitted_indices` / `build_user_prompt(..., skip_same)`; `single_call_grader._grade` and `_decode(omitted=...)`;
`config.DT_SINGLE_CALL_SKIP_SAME`. Two nasty-output fixtures that put their invented errors in sentence 1 (an exact-match
sentence) were moved to sentence 2 so they still exercise the sanitizer.

**Files to Create / Modify:**
- `services/dual_translation/single_call_prompts.py`, `single_call_grader.py`, `config.py`
- `tests/test_dual_translation_single_call_grader.py` (`TestSkipSameSentences`, 9 tests), `tests/test_dt_output_sanitizer.py`, `tests/fixtures/dt_nasty_model_outputs.json`

**Verification:** `pytest tests/test_dual_translation_single_call_grader.py tests/test_dt_output_sanitizer.py` (all DT test files after both tasks: 1,668 passed). Not run on the gold set (see ADR-077).

---

## TASK-1307: Review of past mistakes is a re-translation

**Status:** [x] Done (2026-12-02, repo)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** none

**Description:**
Daily practice ("Review past mistakes" and the daily session's "Fix your sentences" block) opens each sentence on a
"your mistake" screen; Next shows the sentence in the learner's language and an empty box; Check grades it with the
existing re-check. The server marks the flagged parts (`learner_marks`) and names the flow (`flow`); items without a
sentence-level L1 prompt keep the old pre-filled box.

**Acceptance Criteria:**
- [x] Daily steps carry `flow: "retranslate"` and `learner_marks`; pass steps carry `flow: "edit"` and `learner_marks: null`; neither ever carries the correction, explanation or kind before they are asked for.
- [x] Screen 1 shows the learner's own sentence with the wrong part struck (a missing word is a caret) and "Mine is fine"; screen 2 shows the L1 sentence and an empty box with the hint ladder from "what kind".
- [x] No `where` of the old sentence is painted on the new text; the server's `where` is used only once a checked text exists.
- [x] Typing the old mistake again is "what you wrote before", no request; the reference typed from an empty box is fixed with no model call.
- [x] `DT_REPAIR_DAILY_RETRANSLATE=false` and a missing sentence prompt give the old screen; a server without `flow` is treated as `edit`.
- [x] No scroll on any view at 390x844, 375x667, 1280x800 and keyboard-open viewports, light and dark, en / zh / ja UI.

**Technical Notes:** `repair/service.py` (`_flow`, `_mistake_marks`, `_sentence_rows`), `repair/settings.py`; sheet views `mistake` and `fix` (re-translation variant) in `static/js/dt-repair-sheet.js`; new strings in all four locale files; contract fixtures regenerated.

**Files to Create / Modify:**
- `services/dual_translation/repair/service.py`, `settings.py`; `static/js/dt-repair-sheet.js`, `static/css/dt-repair.css`, `static/i18n/{en,es,ja,zh}.json`
- `tests/test_dt_repair_service.py` (`TestDailyRetranslate`, 10 tests), `tests/unit/dt-repair-sheet.test.js`, `tests/unit/dt-repair-contract.test.js`, `tests/unit/fixtures/dt-repair/real/*.json`, `tests/e2e/dt-repair/{mock-api.js,noscroll.cjs,integrated.cjs}`

**Verification:** `pytest tests/test_dt_repair_*.py`; `npx vitest run` (1,673 passed); `node tests/e2e/dt-repair/noscroll.cjs` (1,817 checks, 0 failures); `integrated.cjs` against the dev server (200 checks, 0 failures with the resume stage skipped, see the log entry).

---
