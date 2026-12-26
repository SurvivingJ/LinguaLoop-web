---
title: Practice Extra Rounds
type: feature
status: complete
tech_page: practice-extra-rounds.tech.md
last_updated: 2026-12-23
open_questions: []
---

# Practice Extra Rounds

## Purpose
Practice mode (`/session?mode=practice`) lets a learner keep practising past the daily budget,
with no limit: more reviews, more new words, or both, one round at a time.

## User Story
"I've finished today's practice and want to keep going. Let me choose to keep reviewing and/or
learn a few more new words, as many rounds as I like."

## How It Works
0. Practice mode is exercises only (changed 2026-11-06). It shows today's review exercise chunks
   from the daily session and nothing else: no tests, flashcards, dual translation, speed round or
   prestudy blocks. Today's new-word chunks are held back. Once the exercises are done (or if there
   are none), the summary card asks **Learn new words** / **Not now**. Learning them runs today's
   new-word chunks, which count toward the daily session as normal. The **Keep practising** panel
   below appears once that question is answered or there are no new words left today.
   (2026-11-09) The panel is shown as soon as the summary appears; it no longer waits on the
   optional-tail check, so a slow or failed check can't leave the learner stuck on a finished
   card. In Practice mode the card's title reads **Exercises done!**, not "Session complete!".
1. When Practice mode runs out of work (or has nothing to start with), the summary card shows
   **Keep practising**:
   - **Reviews**: a checkbox. Up to 10 words per round: overdue ladder words first, longest
     waiting first (since 2026-12-23), then other due words, then words reviewed ahead of
     schedule (lowest predicted recall first). Each answered word leaves the overdue list.
   - **New words this round**: 0, 3, 5 or 10.
   Above the panel, and on the start card, **Reviews due, by exercise** shows how many words
   wait at each ladder step, by the exercise each word gets next. It is read again after every
   round.
2. **Start round** runs one round. Choosing both mixes new words in among the reviews.
3. After each round the learner is back on the panel, with the last choice already selected.
   **Done** hides the panel.
4. If any of the chosen new words go beyond what is left of today's goal, a warning says how
   many and that they add to future reviews. There is no hard cap.
5. Today's optional extra round ("Session done — N reviews and M new words left today") appears
   once the practice part of the session is done, even if today's tests were skipped or are not
   done. This holds in both Practice mode and the daily session (changed 2026-10-29).

## Constraints & Edge Cases
- At most 10 new words per round; the learner sees the selection screen again between rounds.
- Words admitted earlier but never started are used before new ones are admitted.
- Review-ahead skips words attempted in the last 10 minutes and the previous round's words.
- If no words have exercises ready, a round can be short or empty ("No practice items right now").
- Daily-session mode (`/session`) is unchanged; the panel appears only in Practice mode.

## Business Rules
- Extra-round answers update FSRS and BKT normally, including early reviews.
- Extra new words join the ladder and the normal review schedule.
- Extra rounds count toward the week's targets, like the optional extra round.
- Extra rounds never count toward session completion.

## Open Questions
None.

## Related Pages
- [[features/practice-extra-rounds.tech]]
- [[features/session-budget-settings]]
- [[decisions/ADR-036-open-ended-practice-beyond-budget]]
- [[tasklist/archive/practice-extra-rounds.tasks]]
