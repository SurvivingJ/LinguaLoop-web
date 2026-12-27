---
title: Seal Calendar
type: feature
status: complete
tech_page: ./seal-calendar.tech.md
last_updated: 2026-12-27
open_questions: []
---

# Seal Calendar

## Purpose
A month on the Today page where every study day carries a seal, like a stamp book. It rewards finishing the day without counting points.

## User Story
"I want to see that I came back, and remember something I learnt that day."

## How It Works
- **Full seal:** the whole daily session was finished.
- **Part seal:** at least one activity that day: a test, a session block or a practice round.
- The seal carries **a character from that day**: the newest word the learner now knows best, or, on a day with no new word, a word they practised. Japanese and Chinese use the word's first character, other languages its first letter.
- The seal is pressed, with a short animation and sound, when the session ends. The animation can be switched off on Me.
- When a month is over its scroll opens by itself, once for the learner: in the first week of the new month, on whichever device and language they open first.

## Constraints & Edge Cases
- Days before this feature shipped (2026-12-19) can only show part seals.
- A missed day is simply empty. There is no streak to lose.

## Business Rules
The server decides whether the session is finished. The page asking for a full seal is not enough.

## Related Pages
- [[features/seal-calendar.tech]]
- [[pages/study-session]]
- [[decisions/ADR-081-ink-and-lacquer-redesign]]
