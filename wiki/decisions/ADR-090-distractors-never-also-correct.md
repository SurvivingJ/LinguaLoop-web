---
title: "ADR-090: A word check option is clearly different rather than as near as possible"
status: accepted
date: 2026-12-26
---

# ADR-090: A word check option is clearly different rather than as near as possible

## Context
[[decisions/ADR-025-semantic-distractor-selection]] made wrong options hard by taking the nearest senses under a cosine
ceiling (0.77 since [[decisions/ADR-038-one-sense-vector-native-standard-512]]). That close, most neighbours are synonyms:
了解 was offered "to know; to understand something", 改性 (to modify) was offered 改成, 改用 and 修更, and 抜く (to pull out)
was offered "to take out". One reader's judgement of 44 random Chinese and 42 Japanese questions with English definitions
found a second defensible answer in about 25 and 23 of them. A learner who knows the word is then marked wrong, which biases
the size estimate downwards. The only guard compared whole glosses of the one sense being asked.

## Decision
A foil must be clearly wrong for the word shown, whichever of its senses the learner has in mind. `semantic_distractors()`:
1. takes foils between cosine 0.30 and 0.50 (English words 0.25 and 0.45), nearest first, with the ceiling inside the search,
   so that a common word with hundreds of nearer neighbours still gets foils;
2. holds the ceiling against **every** sense of the word, not only the asked one;
3. drops a foil that shares a gloss, or a content word of a gloss, with any sense of the word in the definition language;
4. drops a foil whose word shares a Chinese character with the word shown;
5. puts foils of the same part of speech first, so that the form of the definition does not give the answer away.

Cached options are replaced in place with `scripts/build_calibration_distractor_cache.py --rebuild-before`.

## Consequences
- In a new random sample of 120 questions (zh/en and ja/en, 2026-12-26), 117 got three options. The same reader found no
  clear second answer and three arguable ones. (The rule was run as a query; the function was run on a small local database.) The other three words are Japanese ones without a vector.
- Options are easier to rule out for a learner with a vague idea of the word. The estimate already allows for guessing with four
  options, but answers given under the old options are not converted.
- Rule 3 works on words, so it is weaker for definitions in Chinese and Japanese, which are written without spaces.
  Those pairs rely on rules 1, 2 and 4; their options were not read.

## Alternatives Considered
- **Lower the ceiling only:** the asked sense is fine but another sense of the word can still match (心, 了解).
- **Have a model check each option:** about 45,000 questions to pay for, again after each change of definitions.
- **Wait for learners' answers** (ADR-025's plan): too few answers so far, and the questions are wrong meanwhile.
