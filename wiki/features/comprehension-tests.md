---
title: Comprehension Tests
type: feature
status: in-progress
tech_page: ./comprehension-tests.tech.md
last_updated: 2026-11-23
open_questions:
  - "OPEN: should a retake of a test show the post-test word quiz again? Live today only words the system is unsure about are quizzed (probability known between 25% and 75%), so after a first attempt a retake often gets no quiz. A fix is written but not applied; it needs a product decision."
  - "Content generation pipeline still needs work on quality and consistency"
---

# Comprehension Tests

## Purpose

Comprehension tests are LinguaLoop's core assessment tool. They measure a learner's reading or listening ability in the target language and drive the ELO rating that governs all adaptive content matching.

## User Story

A learner opens the test list page, sees tests recommended for their current level, and picks one. For a **reading test**, they read a passage and answer 5 multiple-choice questions. For a **listening test**, they listen to an audio clip and answer the same 5 questions — the transcript is revealed only after submission. On submit, the system grades their answers, updates both the user's and the test's ELO ratings, and shows results with explanations.

## How It Works

1. User navigates to `/tests` and sees ELO-matched test recommendations.
2. User clicks a test -> preview page shows title, difficulty, type (reading/listening).
3. User starts the test -> passage or audio is presented with 5 MC questions (4 options each).
4. User selects answers and submits.
5. Server grades answers atomically via `process_test_submission` RPC:
   - Scores correct/incorrect per question
   - Calculates new ELO for both user and test
   - Records the attempt with before/after ELO snapshots
   - Updates vocabulary knowledge (BKT) for word senses appearing in the test
   - Deducts tokens if applicable
6. Results page shows score, ELO change, correct answers with explanations.
7. Unknown words from the test are surfaced for flashcard review.
8. A short word quiz of up to five words can follow the results. Only words the system is unsure the learner knows are quizzed, so on a retake there are often no such words and no quiz appears (see the open question above).

## Test Recommendation Algorithm

The recommendation system uses a **multi-stage filtering pipeline**:

1. **ELO filter** — Tests within +/-200 of the user's ELO rating (indexed query, <10ms)
2. **Vocabulary coverage filter** — Once sufficient user vocabulary data exists, recommend tests where the user knows **>90-95% of the words**. This targets the "i+1" comprehension zone based on Nation's research: learners need 95-98% known words for unassisted comprehension.
3. **Exclusion filter** — Previously attempted tests are excluded
4. **Tier/access filter** — Premium tests only shown to premium users

The vocabulary matching uses **set-based operations** (not vector embeddings): each test stores its unique lemma array, and the system computes `unknown_words = test_lemmas - user_known_lemmas` for each candidate. With proper indexes, this resolves in ~25-30ms for 10,000 tests even with 10,000-word user vocabularies.

## Test Types

- **Reading** — text transcript displayed; user reads and answers
- **Listening** — audio played; transcript hidden until after submission
- **Dictation** — audio played; user types the full transcript from memory. Grader emits per-word correctness that drives both ELO and vocabulary BKT. See [[features/dictation]].
- **Pinyin Tones** — Chinese only; interactive tone-guessing game using the test transcript. See [[features/pinyin-trainer]].

## Constraints & Edge Cases

- Tests have a difficulty rating 1-9 and an independent ELO rating (starting at 1400).
- Users start at ELO 1200; ratings clamped to [400, 3000].
- Free-tier users get a limited number of daily free tests; beyond that, tokens are consumed.
- Idempotency key prevents double-submission.
- Simultaneous submissions by one learner are applied one after the other so no rating change is lost. A very first submission in a language could in theory create a duplicate rating row if two arrive at the same instant; none exist, and a database fix is written but not yet applied ([[algorithms/elo-implementation-analysis]]).
- First attempt is flagged separately from repeat attempts.
- Tests can be tiered: free-tier, premium-tier, enterprise-tier.
- Pack-associated tests (study_pack_id set) follow inverted density logic: final tests use natural word frequency.

## Business Rules

- Each test has exactly 5 questions with 4 answer options.
- A test must be active (`is_active = true`) to appear in recommendations.
- Premium tests are only shown to premium users.
- Previously attempted tests are excluded from recommendations.
- Token cost is determined by the user's subscription tier.
- Pack comprehension tests update both global ELO and per-word BKT.

## Related Pages

- [[features/comprehension-tests.tech]] — Technical specification
- [[algorithms/elo-ranking]] — ELO calculation
- [[features/vocabulary-knowledge]] — BKT updates from test results
- [[archive/features/language-packs]] — Pack-associated comprehension tests
- [[features/pinyin-trainer]] — Pinyin tone trainer (Chinese-only test mode)
- [[database/schema.tech]] — `tests`, `questions`, `test_attempts`, `test_skill_ratings` tables
