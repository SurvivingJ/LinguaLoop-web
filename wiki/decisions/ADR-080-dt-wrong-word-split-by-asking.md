---
title: "ADR-080: Split wrong-word mistakes by asking the learner, stored in existing columns"
status: accepted
date: 2026-12-13
---

# ADR-080: Split wrong-word mistakes by asking the learner, stored in existing columns

## Context
"Wrong word" (`word_choice`) mixes two problems: a word the learner did not know (a vocabulary gap: learn the word)
and two words they know but mixed up (a usage problem: contrast them). The grader already guesses which in
`dt_error_instance.explanation_variant` (`wrong_word` / `false_synonym` / `wrong_sense`), but the dictionary check behind
`false_synonym` cannot run for English words, and live data (2026-12-12) had 15 `wrong_word` and 2 `false_synonym`
guesses out of 17. The owner (2026-12-12): finer categories can't be graded reliably "unless you ask the user". On
2026-12-13 the owner asked whether this needed a new table and approved the simpler design below.

## Decision
1. **Ask.** Under a wrong-word answer in the repair sheet: "Did you know this word?" with **New to me** / **Knew it,
   mixed them up**. Optional; not a hint. On the error profile the same choice is a button on each word that moves it
   between "New words" and "Mixed-up words".
2. **Store on the mistake.** The answer overwrites `explanation_variant`: new → `wrong_word`; mixed → `false_synonym`
   (a `wrong_sense` guess is kept, it is a mix-up too). The profile groups by it. The grader's original guess is lost
   for answered mistakes (grader accuracy is measured on the gold set, not live rows).
3. **Store on the word**, when the corrected form resolves to a dictionary sense (lemma lookup of
   `word_choice_variant`): new → one wrong word-test answer (`update_vocabulary_from_word_tests_batch`, no side
   effects); mixed → the pre-study self-report "I already know this" (ADR-078). **No flashcards** are added.
   `user_marked_unknown` is **not** used: that status is sticky in the BKT RPCs and keeps a word out of practice.
4. **No schema change, no new table, no new event kind.**

## Consequences
- No "already asked" marker exists, so the sheet asks on every wrong-word answer screen (once per mistake per
  sitting), and the same word can be asked about again on a later mistake.
- An answered mistake cannot later be told apart from a grader guess from the mistake row alone.
- Phrases that do not resolve to one dictionary word get only the mistake-level answer.
- "Knew it" raises the word's estimate to at least 0.90.

## Alternatives Considered
- A new event kind in `dt_repair_event` (one-line CHECK migration): cleaner audit, rejected as heavier than needed.
- Writing the answer into an unrelated JSON field: overloads a field, confusing later queries.
- `user_marked_unknown` for "new to me": sticky, would freeze the word out of practice.
- Splitting by a grader prompt alone: not reliable (owner).
