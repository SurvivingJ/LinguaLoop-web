---
title: Welcome flow for new learners
type: feature
status: in-progress
tech_page: ./welcome-flow.tech.md
last_updated: 2026-12-26
open_questions:
  - "WQ1 ANSWERED (owner, 2026-12-22): the same opening words as today, two per frequency level, asked from the stated level outwards (ADR-087)."
  - "WQ2 OPEN: Offer sample sentences ('Can you read this?', prototype C) behind 'I'm not sure'? Default: not in the first version."
  - "WQ3 OPEN: Does a learner adding a second language see the level, time and skills steps too? Default: yes, starting from the level step."
  - "WQ4 OPEN: Show the older six-level HSK conversion? Default: yes, by number of words."
---

# Welcome flow for new learners

## Purpose
Takes a new learner from sign-up to a study plan and a placement in one path. Built in the repo on 2026-12-22, not live yet. It replaces the old
welcome page, the "Have you studied before?" question on the language page, and the separate plan picker.

## User Story
> I passed HSK 3 and have half an hour a day. I want to say so once, leave out dictation, and have the
> app check what I know from about my level instead of from zero.

## How It Works
Owner's choice (2026-12-22): prototype A, `wiki/demos/welcome-a-guided.html`, with the skills step laid out
as stamps. One question per screen, with a progress bar and Back on every step.

1. **Languages.** The language to learn, and the learner's own language for translations. "Other" means
   translations in English.
2. **Level.** "I'm brand new", each level of the official scale (HSK, JLPT or CEFR) with what a learner can do
   there, or "I'm not sure". Chinese also converts the older six-level HSK.
3. **Daily time.** 10 to 120 minutes, with 15, 30, 45 and 60 as shortcuts, and the weekly total.
4. **Skills.** A grid of stamps, four across, one per skill offered for the language. Their look belongs to the language (owner,
   2026-12-22): square red seals for Chinese, round purple seals (murasaki, as on the seal calendar) for Japanese, and postage
   stamps for English, each with its own picture and colour. All start on, and the page says that skills take turns through the week, as many a day as fit ([[decisions/ADR-093-day-fits-its-minutes]]). Each shows its character or picture, name and approximate minutes a day. Tapping one turns it into a dashed outline marked "Off", and its
   minutes go to the others. "I can't play sound" turns Listening and Dictation off together.
5. **Ready.** A summary and a short explanation of the word check. The plan is saved when the learner goes on, whether
   they start the check or choose "Skip for now".
6. **Word check.** The vocabulary placement ([[features/vocab-placement]]), opening at the stated level and working outwards.
7. **Result and first day.** The placement's range and words, then today's session.

On wide screens an enrolment card beside the questions gets a stamp for each answer.

## Constraints & Edge Cases
- **Brand new:** no placement. The learner goes from step 5 to the first day; the placement stays in My vocabulary.
- **Not sure:** the placement opens in today's order, commonest words first.
- **Leaving part-way:** nothing is saved before step 5, and the next login starts the flow again.
- **Placement unavailable** for the language: treated as skipped, with a line saying it can be taken later.
- **Leaving during the word check:** the plan is already saved; the check can be resumed for 24 hours.
- **Neighbouring levels can start alike.** HSK 1 to 4 open at the same word frequency, as do HSK 6 and 7–9, N4 and N3, N2 and N1.
- **Minutes on the stamps are approximate.** The real session depends on what is due and on the learner's results.

## Business Rules
- The stated level sets only where the placement starts. It never changes the result, the learner's test rating, or
  what counts as known.
- The result is a range, never an exam level.
- At least one skill stays on. The last one cannot be turned off here, although Study plan allows it when new words are on.
- Turned-off skills leave only the daily session and stay available elsewhere ([[features/session-modules]]).
- Everything chosen here can be changed later in Study plan.

## Open Questions
See the frontmatter. WQ1 is answered; the other three have defaults, so nothing blocks the work.

## Related Pages
- [[features/welcome-flow.tech]]
- [[features/vocab-placement]], [[features/session-modules]], [[features/study-plans]]
- [[decisions/ADR-086-study-plan-required]], [[decisions/ADR-087-stated-level-orders-placement-opening]]
- [[tasklist/welcome-flow.tasks]]
