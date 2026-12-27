---
title: "ADR-087: The stated level sets only the order of the placement's opening words"
status: accepted
date: 2026-12-22
---

# ADR-087: The stated level sets only the order of the placement's opening words

## Context
New learners will pick a level on the official scale before the vocabulary placement ([[features/welcome-flow]]), and the
owner wants the placement calibrated to it. Today the placement opens with two words from each of seven frequency bands,
commonest band first, and then chooses bands by where another answer narrows the result most. A stated level can be wrong.

## Decision
Owner, 2026-12-22 ("Agree with option 1"). The opening keeps two words from each of the seven bands. Only their order changes:
both passes start at the band of the stated level and work outwards, the commoner band first on ties. Without a stated
level the order is as today. Adaptive choice after the opening, scoring, stopping and the result do not change.

## Amendment, 2026-12-26
The live test asked an HSK 4 learner for words of the rarest band within ten questions, because the opening finished all seven
bands first. Still two words from each band and the same scoring, but now:
- both words of a band come together, from the start band outwards;
- after the first ten words, every other word is an adaptively chosen one, so the far bands arrive later and alternate with
  words near the learner's level. The opening takes 18 words instead of 14, so "Stop here" can appear later;
- the placement page asks for the level when none is stored for the language, because the welcome asks it for one language only.

Simulated on 1,000 learners per case: the first question from the rarest band moved from about the 10th to the 23rd word for
HSK 4 and N3, and for those two levels coverage of the range moved by at most 0.012.

## Consequences
- A wrong stated level cannot bias the range.
- The first questions feel right for the learner; the opening still includes words far from their level.
- The placement does not get shorter.
- The band must be stored on the session, because the opening order is rebuilt on every answer and on resume.
- Each HSK and JLPT level needs a measured band. CEFR levels use an assumed one.

## Alternatives Considered
- **Step up after a right answer, down after a miss** (the first prototype): more responsive, but the scoring would need revalidating.
- **Skip bands far from the stated level:** shorter, but widens the range and hides a wrong guess.
- **Use the level as a statistical prior:** a wrong self-report would bias the result.
