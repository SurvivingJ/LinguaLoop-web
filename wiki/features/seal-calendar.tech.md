---
title: Seal Calendar — Technical Specification
type: feature-tech
status: complete
prose_page: ./seal-calendar.md
last_updated: 2026-12-22
dependencies:
  - "services/seals.py, routes/study_session.py"
  - "static/js/seals/seal-calendar.js, static/js/seals/seal-art.js"
  - "tables daily_test_loads, user_exercise_sessions, user_vocabulary_knowledge"
breaking_change_risk: low
---

# Seal Calendar — Technical Specification

## Architecture Overview
A full seal is the block id `session_done` in that day's `daily_test_loads.completed_blocks`. Everything else is worked out from existing rows when the calendar is read. There is no seal table.

## Database Impact
One write: appending `session_done`. Reads for one month: `daily_test_loads`, `user_exercise_sessions` (practice rounds) and `user_vocabulary_knowledge` (words created or practised that month, at most 3,000). See [[database/schema.tech]].

## API / RPC Surface
### `POST /api/study-session/seal` `{language_id}`
- Rebuilds the session and calls `mark_session_done`, which records the seal only if the queue is not empty and every required (non-bonus) item is complete. Idempotent. A failed write is logged and only costs the full seal.
### `POST /api/study-session/month-end` `{language_id}`
- **Purpose:** may last month's scroll open by itself now? The page asks only when that month has a seal.
- **Returns:** `{month}`: 'YYYY-MM' once per learner and month, on days 1 to 7 of the learner's month; else `null`.
- **Auth:** login. **Errors:** 400 without a language.
- **Side effects:** `users.exercise_preferences.month_end_seen` = that month (`services/seals.py::take_month_end`). A failed write returns `null`, so the scroll never opens twice. `localStorage['ld-seal-scroll']` only saves the question on a device that already asked.

### `GET /api/study-session/seals?language_id=&month=YYYY-MM`
- **Returns:** `{month, today, days_in_month, first_weekday (0 = Monday), complete, days: [{date, kind: full|part, word, glyph, how: learnt|met|null}]}`. `month` defaults to the learner's current month.
- Days follow the study plan's time zone, not UTC.
- **Auth:** both `@jwt_required`.

## Key Architectural Decisions
1. **Decision:** no new table; a block id in an existing list.
   - **Rationale:** the day's row already exists and is per learner, language and day.
   - **Alternatives rejected:** a `seals` table that would repeat what the day's rows already say.

## Security Considerations
The server checks its own queue before a full seal, so a client cannot claim one.

## Testing Strategy
Unit tests on `is_session_done`, the word choice and the month window; vitest for the calendar drawing.
