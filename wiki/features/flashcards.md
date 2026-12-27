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

## What a Card Shows

- **Front:** the word alone. The pinyin or kana reading is on the back, because reading the word is part of recalling it. (Until 2026-12-26 it stood on the front.) There is no setting for showing pinyin.
- **Back:** the reading, the recording when there is one, the meaning in the learner's language, and an example.
- A Japanese word is written the usual way: する, not 為る ([[decisions/ADR-092-japanese-usual-spelling-on-screen]]).
- A meaning without a translation says so. Its definition in the language being learned follows, under "This meaning is not translated yet", after the word's main meaning if that one is translated. `data/lexicon/senses_without_english_gloss.tsv` lists the missing translations learners meet most.
- An example is shown only when the word, or a form of it, is in the sentence.
- Entries on the quarantine list (wrong entries, and strings that are not words) are not shown and not counted as due.

## Constraints & Edge Cases

- One flashcard per user per word sense (unique constraint).
- Recordings exist for about 3,400 Japanese words, and for one Chinese word. No Chinese card has one yet.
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
