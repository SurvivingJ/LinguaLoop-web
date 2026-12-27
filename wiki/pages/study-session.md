---
title: Daily Session Runner (`/session`)
type: page
status: complete
tech_page: study-session.tech.md
last_updated: 2026-12-26
open_questions:
  - "ANSWERED — flashcards and dual_translation are planned surfaces; listening_lab and mystery are outside the planner and are no longer test types at all ([[decisions/ADR-021-plannable-surface-boundary]]; TASK-711)."
  - "ANSWERED — the day boundary is the learner's local date from user_study_plans.timezone, UTC when unset ([[decisions/ADR-022-local-day-boundary]]; TASK-716). Known limitation: flashcard (FSRS) due dates are still read in UTC by several readers, see [[features/practice-engine.tech]]."
---

# Daily Session Runner (`/session`)

## Purpose

One page that runs a learner's whole day of study — comprehension tests and vocabulary
practice together, in a sensible order, on a single screen — instead of making them
discover and stitch together separate surfaces themselves.

## User Story

As a learner, I open one link and just work. I don't want to decide *what* to study
today, or bounce between a tests page and a practice page. I want the app to hand me
today's items one at a time, mix them up so I'm not doing eight listening tests in a
row, and remember where I got to if I close the tab halfway through.

## How It Works

1. **Entry.** The learner arrives from the **Today** tab (bottom tab bar on phones; "Daily
   Session" in the top bar on wide screens — see [[pages/app-shell]]) or the primary CTA after
   picking a language. The **Practice** tab opens the same runner in practice-only mode
   (`/session?mode=practice`). The runner reads the selected language from browser storage; with none
   set it redirects to language selection.

2. **Load.** The page asks the server for today's session. The server assembles one
   ordered queue containing today's test slots and today's practice time, split into
   chunks. Each item carries a flag saying whether it is already finished.

3. **Start or resume.** Before starting, the learner sees a one-line summary and, under it,
   a **run-sheet**: one row per kind of work in today's session, grouped as Words, Tests and
   Writing. Each row shows how much is left, the time it should take and a progress bar —
   **Review** (words due now), **Learn new** (today's new-word quota, e.g. "4 of 10 started
   today"), **Flashcards**, **Pre-study**, **Comprehension tests** (with the type breakdown) and
   the Dual Translation / repair blocks. A finished row shows a tick. Words that are due or still
   to learn but have no block in today's plan are marked "Optional · after your session" and
   do not count toward the header's "x / y done" (which counts session items, like the progress strip once a run starts) or its time estimate; tests that did not fit the day's minutes show as "+N optional" on the tests row; the time estimate is
   shown only when every unfinished row has one. If some items are already done the button
   reads "Resume session" instead of "Start session", the runner jumps straight to the first
   unfinished item, and returning to this card re-reads the live word counts. The Practice tab
   shows only the Review and Learn new rows. When overdue reviews reduce or pause new words, the Learn new
   row says so in one sentence, for example "5 new words today instead of 10: you have 34 overdue reviews to
   catch up on first."

4. **Ordering.** The queue is deliberately mixed rather than grouped:
   - No two tests of the same type sit next to each other while a different type is
     still available.
   - Practice is broken into chunks of at most ten minutes and spread through the
     session rather than dumped at the end.
   - The order is stable — reloading the page mid-session produces the same order, so
     resuming is never disorienting.

5. **One item at a time.** Each item mounts its own player (listening, reading,
   dictation, pinyin, pitch accent, classifier drill, or practice) into the same stage
   area. While an item runs the page becomes a one-task screen (since 2026-11-16,
   [[decisions/ADR-048-mobile-app-shell]]): the tab bar and top bar disappear, a header shows
   a **Back** button, the item's type as title, the test title as subtitle and sometimes a
   counter or clock on the right; under it a slim progress strip shows a row of dots — one
   per item — and a done/total count. **In Practice mode** (since 2026-12-04) the strip instead says how much is left in the round on
   screen — "7 exercises left" — with the round dots and "Round 1 of 3" (a plain bar when there is only
   one round); a missed exercise that will come back keeps the count where it was, the header's
   subtitle gives "4 words left", and the header's right side shows just the running accuracy. Speed round and
   the new-word drill ("At least 5 exercises left") report the same way. Only the middle of the screen scrolls; each player's
   Check / Next / Submit sits in a pinned action area at the bottom. **Back** returns to the
   start card, which then offers "Resume session".

6. **Finishing an item.** Completion is recorded on the server so it survives a reload.
   If saving fails the runner retries once, and if that also fails it tells the learner
   their progress may not have saved — but still lets them move on, because they did the
   work. A learner can also skip an item where the player offers it ("Skip for now" in the
   action area — there is no runner-wide Skip button since 2026-11-16): skipping advances
   without marking it done, so it comes back on the next visit.

7. **Summary.** At the end the learner sees a done/total figure and a per-item list —
   each item's title, its type, and whether it was completed or skipped. Skipped items
   are visually distinct (faded, struck through, and amber rather than green).

8. **Nothing scheduled.** If today's queue is empty, the runner says so and points at
   the Study Plan and the tests browser instead of showing an empty session.

## Constraints & Edge Cases

- **Failure to load is recoverable.** If the session request fails, the error card
  offers a Retry button that re-runs the load. A second failure re-renders the same
  retryable card rather than leaving a dead page.
- **Double-submission.** A player can fire "complete" more than once (e.g. an
  impatient second click). The runner latches the first one so completion is never
  recorded twice — which would otherwise award ELO twice.
- **Resume is server-authoritative.** Completion lives on the server, not in the
  browser, so switching devices mid-day resumes correctly.
- **Skipping is not completing.** A skipped item stays incomplete and reappears; it is
  only marked visually so the learner can tell "I passed on this" from "I haven't got
  there yet".
- **A study plan is required.** With no plan for the language, the session page sends the learner to
  the study plan page to choose one, then brings them back. A week that has not been computed yet is
  computed on the spot. If the day still cannot be built, the runner shows its error card with a retry.
- **Day boundary is the learner's local day.** The day rolls over at local midnight in the
  learner's plan timezone (UTC when none is set). Flashcard due dates are the exception: several
  readers still compare them in UTC (see [[features/practice-engine.tech]]).

## Business Rules

- Every item in the queue is either a test slot or a practice chunk; there is no third
  kind.
- Practice chunks are capped at ten minutes each.
- An item already completed today is never re-served within the same day.
- The order for a given learner and day is deterministic — the same learner reloading
  gets the same sequence.
- Accessibility: the progress region announces politely as it changes, every dot is
  individually labelled with its type and state, and completed-vs-skipped is conveyed
  by more than colour alone.
- Every user-visible string is a translation key present in **all four** locales
  (en/es/zh/ja) — a missing key renders as the raw key string.

## Open Questions

- **ANSWERED** — Flashcards and Dual Translation are in the planner; the Listening Lab and Mystery are outside it (ADR-021, TASK-711).
- **ANSWERED** — The day boundary follows the learner's plan timezone, UTC when unset (ADR-022, TASK-716).

## Related Pages

- [[pages/study-session.tech]] — technical counterpart
- [[pages/pages-overview]] — full route map
- [[pages/app-shell]] — the shell and task-screen layout the runner uses
- [[features/study-plans]] — what decides *what* is in today's queue
- [[features/practice-engine]] — what the practice chunks serve
- [[features/study-session-package]] — the code that builds the queue, in plain English
- [[algorithms/daily-session-implementation-analysis]] — the audit (F1–F16) this runner was hardened against
- [[tasklist/archive/daily-session-hardening.tasks]] — TASK-700–713
