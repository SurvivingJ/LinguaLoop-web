---
title: "ADR-096: Level-test answers are counted in the vocabulary estimate"
status: accepted
date: 2026-12-28
---

# ADR-096: Level-test answers are counted in the vocabulary estimate

## Context
The owner answered about 90 questions of the N5 level test and the vocabulary estimate did not move: ADR-095
kept level answers out of it, because the words of an exam level are not a random sample of the pool. Owner,
2026-12-28: approved counting them.

## Decision
- A frame word with a level-test meaning answer (last 180 days, the estimate's definition language) is
  **measured**: it is counted as right − wrong picks / 3, not sampled.
- The estimate's sample answers on **other** words estimate the rest of each band. A band with fewer than 2
  such answers keeps its whole sample, so testing words never takes a range away.
- Whether a range is shown, and its label, still follow the sample's answers per band. Level answers alone
  give no range.
- The range never falls below the measured words counted as known.
- The same holds for the report's frequency groups and the nightly snapshot's stored range. The placement's
  own result and the growth comparison stay sample against sample.
- In the same change the report applies ADR-058's eligibility rule (b), which it did not: with a placement
  that ran to its end, 2 answers per band are enough (10 otherwise).

## Consequences
- The range moves only as much as the measured share of the pool: 87 words of 6,517 hardly move it.
- Lucky guesses among measured words add a small variance (4/9 per wrong pick); there is no sampling variance.
- A level answer counts for 180 days, even if a later check gets the same word wrong.

## Alternatives Considered
- **Treat level answers as more sample answers:** rejected, they would overstate the whole vocabulary.
- **A floor only (never show less than the words tested):** rejected, it uses none of the information until the
  tested words pass the sample's own figure.
