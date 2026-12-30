---
title: Level Test
type: feature
status: in-progress
tech_page: ./level-test.tech.md
last_updated: 2026-12-30
open_questions:
  - "Should missing English definitions for listed words be written, so more of each level can be asked? (TASK-1400)"
---

# Level Test

## Purpose
A learner picks one exam level (HSK 1 to 7-9 for Chinese, JLPT N5 to N1 for Japanese) and is asked every word
of it, so that what they know of that level is counted, not estimated from a sample of the whole dictionary.

## User Story
"I am preparing for HSK 3. I want to know which of its words I really know: what each one means and how it is
read."

## How It Works
1. The level test page lists the levels with what has been answered so far.
2. **Start** or **Continue** asks the words of the level in random order: the meaning (four choices or "I don't
   know"), then the reading. The answer is shown when both are done.
3. The learner stops whenever they like. The next visit carries on where they were.
4. Each level shows, for meanings and for readings: right, wrong, don't know, how many were asked, and how many
   are **known**.
5. Missed words can be listed, and asked again in a second round. The latest answer is the one counted.

It is reached from the vocabulary check ("Test every word of an exam level") and from each level on
My vocabulary. It is free.

## Constraints & Edge Cases
- Only words that are in our dictionary can be asked. The level shows how many are not.
- A meaning is asked only if the word has a definition in the reader's language. Many Chinese words have no
  English definition yet: in samples of 60 words per level, between a half and under a quarter had one. Those
  words are asked for their reading only, and the level says how many.
- A word written in kana has no reading question.
- A few words cannot be asked at all (no usable wrong choices). They are counted as "cannot be asked yet".
- English and Spanish as study languages have no exam list.

## Business Rules
- **Known** is right answers less a third of the wrong picks, because with four choices about one guess in three
  wrong ones was lucky. "I don't know" costs nothing beyond not being right.
- Until a level is finished, **known** is projected from the words asked so far and shown as a range. It needs
  20 answers. It covers only the words that can be asked.
- A word with its meaning and reading right (or its meaning right and no reading to ask) is **rated known**,
  however rare it is. Misses the level test itself recorded for the word are taken back, because the latest
  answer is the one counted. Misses from practice stay, so a word missed more often than answered right in
  practice is still "seen".
- A wrong meaning counts against the word and never raises it. Any later wrong answer can take the rating away.
- A half-right word (meaning right and reading wrong, or only a reading to ask and it was right) shows as
  **seen**, not known and not "not yet seen".
- Missed words join the queue of new words for practice.
- My vocabulary shows each tested level's own range on the "Your path" card.
- Level answers do not feed the vocabulary range on My vocabulary (a level is not a random sample), and do not
  stop the placement from asking the same word.

## Open Questions
- OPEN: write the missing English definitions (TASK-1400).

## Related Pages
- [[features/level-test.tech]]
- [[features/calibration]]
- [[features/vocab-placement]]
- [[features/knowledge-report]]
- [[decisions/ADR-095-level-test-asks-every-word]]
