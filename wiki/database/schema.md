---
title: Data Model Overview
type: overview
status: complete
tech_page: ./schema.tech.md
last_updated: 2026-12-22
open_questions: []
---

# Data Model Overview

## Purpose

The database holds everything LinguaDojo knows: who is learning, what there is to study, what each learner did, and what the system now believes about each word they have met. It also holds much of the logic, as Postgres functions.

**Live on 2026-12-22:** PostgreSQL 17.4, about 327 MB; 105 tables, 9 views, 232 functions and 26 triggers in the `public` schema. Every table has row-level security on. 43 tables have at least one policy; the other 62 have none, so only the server can touch them. Numbers below are from that day.

Tables that were dropped are described in [[archive/database/schema-removed-tables]], not here. Columns, types, keys and policies are in [[database/schema.tech]].

## The five areas

### 1. Reference data
Small, stable tables that everything else points at: languages (`dim_languages`), the six difficulty tiers (`dim_complexity_tiers`), test and exercise types, account tiers, and which exercise types each language can use (`dim_exercise_capabilities`).

The two big ones are the dictionary:

- **`dim_vocabulary`**: 29,383 words with their frequency, part of speech and phrase type.
- **`dim_word_senses`**: 98,925 meanings of those words, each with a simple and a standard definition, a pronunciation, glosses in other languages, and a *meaning vector* used to find words with close meanings.

Almost everything about learning hangs on a **sense**, not a word: "bank" of a river and "bank" for money are tracked separately.

### 2. Content
- **Tests.** `tests` (1,192; 1,176 active: 576 Chinese, 485 Japanese, 131 English), `questions` (5,775), their topics and categories, and a rating per test and mode (`test_skill_ratings`).
- **Sentences.** `test_sentences` (11,296) and `test_sentence_references` (5,301 reviewed translations), used by prestudy, dual translation and shadowing. `test_sentence_audio` exists but is empty until the clips are made.
- **Exercises.** `exercises` (about 183,000 active, for 13,881 senses) keeps only selection data and statistics. The text of an exercise is a file in Storage, one per sense and version ([[decisions/ADR-049-exercise-content-in-storage]]). `word_assets` records the generated building blocks; their text is in Storage too ([[decisions/ADR-083-word-asset-content-in-storage]]).
- **Drill dictionaries.** Chinese measure words (146) and Japanese counters (59), with the nouns they go with and groups of plausible wrong answers.
- **Corpus.** A small set of source texts and 40 collocations. Little used.

### 3. What the learner did
- `test_attempts`, `question_attempt_results`, `word_quiz_results`: tests and their quizzes.
- `exercise_attempts`: every practice answer, first tries marked.
- `daily_test_loads`: the day's queue and which blocks are done. The seal calendar reads this ([[features/seal-calendar]]).
- `study_time_ledger`: measured study seconds, each activity counted once.
- `dt_submission`, `dt_grade`, `dt_error_instance` and the `dt_repair_*` tables: translations, their marks, their mistakes and the repair steps.
- `calibration_*`: vocabulary checks and placements, each question with the options shown.
- `grammar_drill_daily`: one row per topic and day for grammar, particle, conjugation, reading and idiom drills.

### 4. What the system believes
| Belief | Table | Model |
|---|---|---|
| How strong is the learner in each mode? | `user_skill_ratings` | [[algorithms/elo-ranking]] |
| How likely is it that they know this meaning? | `user_vocabulary_knowledge` | BKT, [[features/vocabulary-knowledge]] |
| Where is this word on its ladder? | `user_word_ladder` | [[algorithms/vocabulary-ladder]] |
| When should this card come back? | `user_flashcards` | FSRS, [[features/flashcards]] |
| Which translation mistakes keep returning? | `dt_error_profile_entry` | [[features/dual-translation]] |
| How many words do they know? | `user_knowledge_snapshots` (125 rows, nightly, kept 120 days) | [[features/knowledge-report]] |
| What should this week look like? | `user_study_plans`, `weekly_plan_states` | [[algorithms/study-plan-adaptation]] |

### 5. The machinery
- `prompt_templates`: 286 versioned prompts, 157 active. The model for each generation task is chosen here, not in code.
- `generation_queue`, `production_queue`, `generation_review_queue`, `word_upload_queue`: work waiting for the content pipelines.
- `llm_calls`: a log of model calls, moved to Storage every week.
- `selection_tuning`: a few numbers that tune which test is recommended.

## Left over on purpose

- **`user_tokens`, `token_transactions`** are from the retired token economy ([[archive/features/token-economy]]). A new account still gets a `user_tokens` row; nothing reads it.
- **`dt_card`, `dt_card_review`** are from the review-card system retired on 2026-12-18. Dropping them is TASK-1358.
- **`user_exercise_history`** is now a view over `exercise_attempts`, not a table kept by a trigger.
- **`users.stated_level`** and a few more columns are ahead of the code: they belong to an unmerged branch ([[database/schema.tech]] §14).

## Triggers, in plain words

26 triggers do small bookkeeping: stamp `updated_at`; keep a test's word-frequency numbers right when its words change; copy a word's language to its senses; refuse exercises or queue entries for a blocked sense; check that a sentence and its translation are in the right script; count attempts; clear a cache when the calibration pool changes; stop rating adjustments being edited; and create the starting rows for a new account. The list is in [[database/schema.tech]].

## How it connects

```
Word ─→ Sense ─→ Exercises, Assets, Knowledge, Ladder, Flashcard
Topic ─→ Test ─→ Questions, Sentences ─→ Translations
Learner ─→ Rating per language and mode            (ELO)
Learner ─→ Knowledge per sense                     (BKT)
Learner ─→ Ladder and Flashcard per sense          (ladder, FSRS)
Learner ─→ Translation ─→ Grade, Mistakes ─→ Repair session, Profile
Learner ─→ Study plan ─→ Week ─→ Day's queue
```

## Related Pages

- [[database/schema.tech]]: every table, column, index, trigger and policy
- [[database/rpcs.tech]]: every live function
- [[archive/database/schema-removed-tables]]: what used to exist
- [[features/security-hardening]]: who may read and write what
