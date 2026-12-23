---
title: Translation question check
type: feature
status: in-progress
tech_page: ./translation-question-check.tech.md
last_updated: 2026-12-23
open_questions:
  - "OPEN: does the nightly job's OpenRouter key work, and do its models judge as well as the one tested?"
---

# Translation question check

## Purpose
Makes sure a "pick the translation" question in word practice has exactly one right answer, and that the learner needs to
read the sentence to find it. It has nothing to do with [[features/dual-translation|dual translation]], where learners write their own.

## User Story
A learner who understood the sentence should never be marked wrong, and one who did not should not be able to guess from bad grammar.

## How It Works
1. Each night the app looks for questions that have not been checked, up to 100.
2. A question fails when its "translation" is the same sentence or language, its right answer is wrong, a wrong option is
   also right, or a wrong option gives itself away.
3. A failed question gets new wrong options, and a new translation if that was the fault. These go through the same check.
4. The question stays on throughout. If two attempts do not fix it, it keeps its old text and is recorded as unrepaired.

## Constraints & Edge Cases
- A wrong option that differs from the right one only in tense, number or articles always fails: Chinese and Japanese often leave these open.
- English sentences are translated into Chinese, as the 87 that already were real translations.
- If the AI service cannot be reached the run stops. Unchecked never counts as passed.
- Every repaired wrong option changes one detail of the right answer, so a sharp test-taker can sometimes spot the right one as the option most like the others.

## Business Rules
- The check never switches a question off.
- New questions from any source are picked up by the next nightly run.

## Related Pages
- [[features/translation-question-check.tech]]
- [[scripts/exercises]]
- [[features/practice-engine]]
