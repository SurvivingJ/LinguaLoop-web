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
