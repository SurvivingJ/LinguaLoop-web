---
title: "ADR-093: A day fits its minutes, rotates its skills, and teaches only unknown words"
status: accepted
date: 2026-12-26
---

# ADR-093: A day fits its minutes, rotates its skills, and teaches only unknown words

## Context

A test run on 2026-12-26 with 30-minute Chinese and Japanese plans found that:

- days ran well over the promised time. The planner allowed tests 50% over their minutes, and pre-study, drill
  reviews and translation repair were added on top without being counted. A 10-minute practice block opened 22 drill
  words (about 15 minutes); a three-sentence clip got 16 minutes of pre-study;
- the first Chinese day held two tone tests and no reading, listening or dictation, because the shortest kind won
  every minute;
- words such as 到 and 坐 were taught as new to an HSK 4 learner;
- new words were halved or paused without a reason on the start screen.

## Decision

1. **One estimate, one budget.** Every item of the session has `minutes_est`, from the planner's own minutes per slot
   (`stamp_minutes`). `fit_day` keeps the day inside the plan (one minute of rounding allowed): a test counts together with
   its pre-study, and what does not fit moves to the end as optional. Finished tests and a retry stay, or else the first test.
2. **A practice block holds what fits its minutes.** Drill words are counted at the minutes per word (`fit_rows`),
   and ordinary exercises fill the rest. Words that do not fit stay due. New words come first in their own block, and a third of
   a review block is kept for ordinary exercises.
3. **Pre-study is no longer than its test.** A daily-session block drills as many words as fit in the test's own time
   estimate, at least three, best first; words the learner adds are always kept. Pre-study opened outside the
   session still drills every unknown word.
4. **Kinds take turns** (`migrations/daily_session_variety.sql`). Tests are placed in rounds: one of each kind before a
   second of any, the kind done longest ago first. No kind comes twice while another one with slots left this week is missing,
   even if a few minutes stay free. Only the first test of a day may run over the test minutes, by at most 15% of the day.
   A retry is only taken from active tests (a switched-off one opened as "not found"). A retry and an uploaded-word test use the day's minutes too; a retry that needs more than half of them comes at most every
   second day.
5. **Known words are not taught** (`prestudy.rated_known`). A word is skipped when the app rates it at 0.75 or more, the bar
   pre-study already uses. A word answered wrong twice in the last 28 days, in questions about the word
   itself (exercises, drill, pre-study, a test's word quiz), is not skipped; a missed comprehension question only lowers the rating
   ([[decisions/ADR-047-basic-word-knowledge-prior]]). A tested word's own estimate decides; otherwise the frequency prior may
   raise it. The prior uses the measured ability, else the default (5.0). It is not used for a
   learner who said they are a beginner (new, HSK 1, N5, A1) and has no measurement. Skipped words do not count against
   the quota and stay in ordinary practice.
6. **The start screen says why** there are fewer new words, with the review governor's own numbers.

## Consequences

- Days are shorter and more even. Some days leave a few planned minutes unused.
- A kind comes back every few days instead of in blocks. The welcome text says that skills take turns.
- Long drill backlogs take more days to clear.
- The prior cannot know that a learner misses a common word. Direct evidence (one tested answer) overrides it.
- Words just under the bar are still taught: 医者 (Zipf 4.46) is rated 0.72 at the default ability.
- Keeps the owner's decision of 2026-11-23 in [[decisions/ADR-047-basic-word-knowledge-prior]]: repeated recent misses override "known"; narrowed
  by the owner on 2026-12-26 to misses of the word itself, after 可以 was taught as new because two missed questions contained it.
- Amends [[decisions/ADR-046-untaught-words-start-the-drill]]: a never-taught word rated as known stays an ordinary exercise.
- Limits the rule of 2026-11-09 in [[features/test-prestudy]] (drill every unknown word) to pre-study outside the
  daily session.

## Alternatives Considered

- **Let a second test of a kind fill the last minutes.** Rejected: it brings back two tone tests on a day without
  listening whenever listening is one minute too long.
- **Skip a day's shortfall by making tests partial.** Rejected: a test is graded as a whole.
- **Bar at 0.90 for known words.** Rejected: at the default ability it still teaches 坐 and 読む.
- **Use the default ability for everyone.** Rejected: it would leave a real beginner without 我 and 是.

## Related Pages

- [[features/study-plans.tech]], [[features/study-session-package.tech]], [[features/new-word-drill.tech]],
  [[features/test-prestudy]], [[pages/study-session]]
- [[decisions/ADR-033-budget-scope-and-new-word-budget]], [[decisions/ADR-040-criterion-based-new-word-drill]]
