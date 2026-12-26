---
title: Flashcards (FSRS)
type: feature
status: complete
tech_page: ./flashcards.tech.md
last_updated: 2026-12-26
open_questions: []
---

# Flashcards (FSRS)

> **Status note (2026-05-21):** With the merger documented in [[decisions/ADR-007-merge-exercises-vocab-dojo]], flashcards are now a sub-type of items inside the [[features/practice-engine|Practice Engine]]'s Maintenance mode — they are the FSRS-due slice of the Maintenance candidate pool. The `/flashcards` page below describes the original standalone-review surface, which remains functional. This page focuses on FSRS mechanics; selection/ranking lives in [[algorithms/practice-unified-score.tech]].

## Purpose

Flashcards provide spaced-repetition review for vocabulary that the learner has encountered through tests and exercises. The scheduling uses the FSRS (Free Spaced Repetition Scheduler) algorithm to optimize review timing.

## User Story

A learner navigates to `/flashcards`. The system shows cards due for review today — each card presents a word in the target language and asks the learner to recall its meaning. After revealing the answer, the learner rates their recall quality. The system reschedules the card accordingly: well-remembered cards come back later; forgotten cards come back sooner.

## How It Works

1. When a learner encounters new words through tests or exercises, flashcard entries are created automatically.
2. Each card tracks FSRS parameters: stability, difficulty, due date, reps, lapses, state.
3. Cards cycle through states: `new` → `learning` → `review` → `relearning` (on lapse).
4. The `/flashcards` page shows cards where `due_date ≤ today`, where "today" is the app-wide review day: it starts at midnight Sydney time (13:00 UTC during daylight saving, 14:00 UTC otherwise) for every learner, whatever their own time zone.
5. After review, FSRS recalculates the next due date based on recall quality. A word answered right on time comes back after about 2, 7, 21, 58, 145 and 337 days, then once a year at most. "Easy" waits longer than "good", and "good" longer than "hard". A miss brings the word back tomorrow and shortens the gaps after that.
6. A second right answer on the same day changes nothing: it proves little.
7. Under each rating button the learner sees when that answer would bring this card back, for example "29 days".
8. A right answer to an exercise about the word counts as "good", however fast it was. Only the learner's own "easy" on a flashcard counts as easy. (Until TASK-1384 any right exercise answer in under 5 seconds counted as easy, so three quick ones could hide a word for 325 days.)

Before TASK-1371 (December 2026) a slip in the formula kept nearly every card at 3 to 4 days. Those cards are corrected one by one, at their next review.

## Constraints & Edge Cases

- One flashcard per user per word sense (unique constraint).
- Cards include example sentences and audio URLs when available.
- A card that lapses too many times may need manual attention.

## Business Rules

- Flashcard creation is automatic upon vocabulary encounter — no manual card creation by users.
- Review sessions show all due cards for the selected language.
- One review calendar for everyone (owner decision 2026-11-23, TASK-1211): every review is dated, and every "is it due?" check is made, on the Sydney day. The flashcard page, practice sessions and the daily session all use it. The study plan's own time zone does not change when cards are due. Until the database half of this change is applied together with the code, the database side still uses the UTC day (see [[features/practice-engine.tech]]).
- If the daily session cannot load the learner's review cards, its "Open page" button now takes them to the `/flashcards` page (it used to go to a non-existent address and land on the login screen).

## Related Pages

- [[features/flashcards.tech]] — Technical specification
- [[features/vocabulary-knowledge]] — BKT state informs flashcard priority
- [[database/schema.tech]] — `user_flashcards` table
