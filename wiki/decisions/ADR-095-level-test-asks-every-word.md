---
title: "ADR-095: A level test asks every word of the level"
status: accepted
date: 2026-12-28
---

# ADR-095: A level test asks every word of the level

## Context
Owner, 2026-12-28: "we should be able to pick a level and get tested on all the meanings and readings for that
list so we can get direct estimates of knowledge". The vocabulary check and the placement both sample by
frequency; neither says which words of an exam level a learner knows.

## Decision
- A third kind of check session, `mode = 'level'`, that asks every askable word of one list level, meaning then
  reading, in random order, over as many sittings as the learner likes.
- It reuses the placement's four-choice builders and "I don't know". Typed recall was not built.
- "Known" corrects for guessing (right − wrong picks / 3) and, before the level is finished, is projected from
  the answers so far.
- A completed word counts as a direct check, like a word quiz, so it can raise a word to "rated known". This
  differs from the placement (ADR-059), which keeps separate counters and never rates a word known: the
  placement infers words it did not ask, a level test asks the word itself.
- A second round asks only the missed words again.
- The test is free. The level and missed word lists on My vocabulary stay Pro.


## Revised 2026-12-30: one right answer is enough, half right is "seen"
Owner, 2026-12-29: "The app seems to not be including my directly tested vocab in the estimate". The word went
through the word quiz's update, whose frequency prior and one right answer stop at p 0.69 under Zipf 5; "rated
known" needs 0.75. On 2026-12-30 291 of 440 fully right words were short of it, and 44 half-right words had no
row. Approved the same day ("Build the fix"):
- a fully right word is set to at least 0.75, and the misses the level test itself wrote for it are taken back;
- a half-right word gets a "seen" row that counts as no evidence;
- a wrong word never goes up;
- My vocabulary shows the level's own range. The vocabulary range still leaves level answers out.

Rejected: lowering the 0.75 line (it is shared by the drill, the report and the recommendations), and counting
a level answer as several right ones (it would misstate the counters).

## Consequences
- A large level is long: HSK 7-9 has 5,562 words. Progress is kept and a part-done level already gives a range.
- A four-choice hit can still be a lucky guess, and that word is then recorded as checked. The correction to
  "known" is for the counts, not for the single word.
- Coverage is limited by the dictionary: words not in it, or with no definition in the reader's language, are
  shown as such rather than asked in another language.

## Alternatives Considered
- **Sample the level and estimate:** rejected, the owner asked for all words.
- **Typed recall:** a stricter measure, but it needs answer matching for meanings and several input methods for
  readings, and would take far longer per word.
- **Self-rating ("I know this"):** fast, but not a direct measurement.
- **Fall back to a definition in the word's own language:** it measures something else for a beginner, and mixes
  two kinds of question in one count.
