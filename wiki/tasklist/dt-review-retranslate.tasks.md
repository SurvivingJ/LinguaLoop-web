---
title: "DT: past-mistake review as a re-translation — Task Breakdown"
feature: dt-guided-self-repair
prose_page: ../features/dt-guided-self-repair.md
tech_page: ../features/dt-guided-self-repair.tech.md
total_tasks: 2
done: 1
last_updated: 2026-12-02
---

# DT: past-mistake review as a re-translation — Task Breakdown

TASK-1306 (withdrawn) and TASK-1307 (done). Owner request, 2026-12-02: reviewing past mistakes must show the mistake, then (on Next)
the sentence in the learner's language with an empty box, then check and grade; and the grader must not be sent a sentence that
exactly matches the reference. The second was built, then withdrawn the same day. Decisions:
[[decisions/ADR-076-dt-review-is-a-retranslation]], [[decisions/ADR-077-dt-grader-skips-exact-match-sentences]] (withdrawn).

---

## TASK-1306: The single-call grader is not sent sentences identical to the reference

**Status:** [-] Won't Do (built and withdrawn, 2026-12-02; not in the code)
**Feature:** dt-guided-self-repair
**Type:** feature
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
Leave learner sentences that equal their reference sentence out of the single-call grader's request. It was built (the other sentences
kept their numbers, one note line named what was left out, an error the model put in an omitted sentence was dropped) and tested, then
**taken out again** after the preview showed the saving is about nothing: -0.1 % to 2.2 % of a request in estimated tokens, none for short
Chinese or Japanese sentences, because the note costs as much as they do. Owner: "Just leave the perfect sentences in there then."
The seven files it touched were restored to their earlier state in a later commit of the same pull request; the history keeps it.

**Acceptance Criteria:**
- [-] Withdrawn. See [[decisions/ADR-077-dt-grader-skips-exact-match-sentences]] for what was tried and the two options left open (skip only when the omitted sentences are longer than the note; a terser note).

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
- [x] A missing sentence prompt gives the pre-filled screen; a server without `flow` is treated as `edit`. No switch.
- [x] No scroll on any view at 390x844, 375x667, 1280x800 and keyboard-open viewports, light and dark, en / zh / ja UI.

**Technical Notes:** `repair/service.py` (`_flow`, `_mistake_marks`, `_sentence_rows`), `repair/settings.py`; sheet views `mistake` and `fix` (re-translation variant) in `static/js/dt-repair-sheet.js`; new strings in all four locale files; contract fixtures regenerated.

**Files to Create / Modify:**
- `services/dual_translation/repair/service.py`, `settings.py`; `static/js/dt-repair-sheet.js`, `static/css/dt-repair.css`, `static/i18n/{en,es,ja,zh}.json`
- `tests/test_dt_repair_service.py` (`TestDailyRetranslate`, 10 tests), `tests/unit/dt-repair-sheet.test.js`, `tests/unit/dt-repair-contract.test.js`, `tests/unit/fixtures/dt-repair/real/*.json`, `tests/e2e/dt-repair/{mock-api.js,noscroll.cjs,integrated.cjs}`

**Verification:** `pytest tests/test_dt_repair_*.py`; `npx vitest run` (1,673 passed); `node tests/e2e/dt-repair/noscroll.cjs` (1,817 checks, 0 failures); `integrated.cjs` against the dev server (200 checks, 0 failures with the resume stage skipped, see the log entry).

---
