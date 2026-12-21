---
title: Dual Translation — Technical Specification (Feature 2: Error Synthesis + Spaced Remediation)
type: feature-tech
status: in-progress
prose_page: ./dual-translation.md
last_updated: 2026-12-19
open_questions:
  - "OPEN: there is no separate prose page for Feature 2 (error synthesis and card remediation); [[features/dual-translation]] covers both features, so prose_page keeps pointing there. A checker expects features/dual-translation-remediation.md; create it, or accept the shared prose page?"
  - "OPEN (owner): TASK-1358 — export and drop the unused `dt_card` / `dt_card_review` tables (4 cards, 0 reviews) once the owner agrees; until then they stay in the database, untouched by any code."
dependencies:
  - "table: dt_error_instance (from Feature 1) — source of all remediation"
  - "service: services/vocabulary/fsrs.py (FSRS-4) — reused scheduler"
  - "table: user_flashcards (stability/difficulty/due/reps/lapses/state) — card state pattern"
  - "new tables: dt_error_profile_entry, dt_card (or extend user_flashcards), dt_card_review"
breaking_change_risk: low
---

# Dual Translation — Technical Specification (Feature 2: Error Synthesis + Spaced Remediation)

> **RETIRED 2026-12-18 ([[decisions/ADR-062-retire-dt-card-and-select-next-window-in-sql]] part 1, owner: "1. Yes").** Steps 5 to 7 of the pipeline
> below (cards, FSRS scheduling, injection into `/next` and the practice sessions) and the `POST /cards/<id>/review` route no longer exist:
> `services/dual_translation/cards.py`, `metrics.py`, the `dt-error-card.js` renderer, its CSS and the `dt_card.*` strings were deleted.
> Steps 1 to 4 stay (the nightly synthesis still fills `dt_error_profile_entry` for the `/profile` page; its `queued` status now has no consumer).
> The `dt_card` and `dt_card_review` tables are kept, unused, until the owner agrees to drop them (TASK-1358). Learners work through their
> mistakes in guided self-repair ([[features/dt-guided-self-repair.tech]]). The text below describes the system as it was.

> **Status 2026-11-23 (before the retirement).** Built and live, with almost no use. Live counts: `dt_error_instance` 33 rows, `dt_error_profile_entry` 14 (1 `queued`, 4 `drilling`),
> `dt_card` 4, `dt_card_review` 0. The tables below exist. Card generation is `services/dual_translation/cards.py`
> (`generate_cards_for_queued_entries`, called from `GET /next` when it serves an error card, so `/next` writes on a GET). It is batched
> (a constant 9 round trips, asserted by the code's own test; all reads before any write, an entry set to `drilling` only with its cards) and builds a card only from an error in the
> entry's **own language**; before, a Chinese entry could get a card from a Japanese error (live cards 11 and 12; a data-fix migration is pending).
> Guided self-repair ([[features/dt-guided-self-repair.tech]]) was a second remediation system; this one was retired (above).

> Feeds entirely off `dt_error_instance` rows produced by Feature 1
> ([[features/dual-translation.tech]]). Implements the brief's §3.

## Pipeline

```
dt_error_instance[]                                (nightly Batch, async)
       │
       ▼
1. mistake gate     drop is_mistake=true (self-corrected/one-off slips)
       │
       ▼
2. cluster          DETERMINISTIC clustering by taxonomy subtype — cluster key
                    (user_id, l1↔l2 pair, subtype). The grader already emits a
                    structured subtype, so NO embeddings/LLM re-reads are needed for
                    MVP. (pgvector — already in-stack for sense embeddings — is an
                    optional later refinement for intra-subtype splitting.)
       │
       ▼
3. promote          an error subtype enters the SRS only when it RECURS ≥ N times
                    in window W, OR is "wrong under load but correct when attention
                    drawn" (proceduralization gap). N, W = tunable config.
       │
       ▼
4. profile          upsert dt_error_profile_entry: count, frequency×severity rank,
                    trend, remediation_status  → drives the self-regulation dashboard
       │
       ▼
5. cards            build remediation primitives (always toward corrected_form):
                    a) cloze card  — delete ONLY the corrected element inside the
                       full corrected sentence; productive recall; one atom/card
                       (SuperMemo minimum information principle)
                    b) isolate-and-re-translate — re-present the stored problem
                       sentence (via spans) for back-translation after a spaced delay
       │
       ▼
6. schedule         FSRS-4 (reuse services/vocabulary/fsrs.py); INTERLEAVE subtypes
                    within a review session (Rohrer & Taylor); immediate corrective
                    feedback within a card, spacing BETWEEN reviews
       │
       ▼
7. inject           interleave due error exercises into TWO surfaces:
                    (a) the dual-translation practice queue (GET /next), and
                    (b) the Practice Engine exercise sessions.
                    Error exercises are NOT sense-linked — they ride a separate
                    subtype-keyed stream, distinct from the sense-keyed candidate pools.
```

## Database Impact (new tables)

### `dt_error_profile_entry`
Aggregated cluster per learner per subtype — the self-regulation dashboard row.
| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | uuid NOT NULL | |
| `l1_language_id` | bigint NOT NULL | directed pair half |
| `l2_language_id` | bigint NOT NULL | directed pair half |
| `subtype` | text NOT NULL | taxonomy key |
| `count` | integer NOT NULL | occurrences in window |
| `severity_rank` | float NOT NULL | frequency × severity (global errors rank first) |
| `trend` | jsonb | time series for "article errors down 40% this month" |
| `remediation_status` | text NOT NULL | `watching` \| `queued` \| `drilling` \| `resolved` |
| `updated_at` | timestamptz | |
| | | UNIQUE (user_id, l1_language_id, l2_language_id, subtype) |

### `dt_card`
Remediation item built from an error_instance/profile entry. FSRS state mirrors `user_flashcards`.
| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | uuid NOT NULL | |
| `profile_entry_id` | bigint | FK → dt_error_profile_entry |
| `origin_error_id` | bigint | FK → dt_error_instance (provenance) |
| `card_type` | text NOT NULL | `cloze` \| `isolate_retranslate` |
| `subtype` | text NOT NULL | taxonomy subtype — the cluster/interleave key. **No `sense_id`: error cards are NOT sense-linked.** |
| `prompt_payload` | jsonb NOT NULL | built toward `corrected_form` — NEVER contains learner_form as the answer target |
| `stability` | float | FSRS |
| `difficulty` | float | FSRS |
| `due_date` | date | FSRS |
| `state` | text | new \| learning \| review \| relearning |
| `reps` | int | |
| `lapses` | int | |
| `last_review` | timestamptz | |

> Decision point for build: either add `dt_card` (clean separation) **or** extend
> `user_flashcards` with a `card_kind` discriminator. Recommendation: separate `dt_card`
> table to avoid polluting the vocab-sense-keyed `user_flashcards` (which is UNIQUE on
> `(user_id, sense_id)` and has no sense for a grammar-pattern card). Reuse the FSRS *code*,
> not the table.

### `dt_card_review`
Append-only review log — required for the recurrence-reduction instrumentation.
| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `card_id` | bigint NOT NULL | |
| `rating` | smallint NOT NULL | FSRS grade (again/hard/good/easy) |
| `was_correct` | boolean | for delayed re-test accuracy metric |
| `reviewed_at` | timestamptz | |

## Instrumentation requirement (non-negotiable per report)
Log **delayed re-test accuracy on previously-errored items** (`dt_card_review.was_correct`
keyed back to subtype). Monitored metric: if recurrence is not dropping within ~3–4 review
cycles, the card formulation is likely violating the minimum-information principle. This is a
dashboard metric, not an assumption — the spacing/interleaving evidence generalises from
vocab/math labs and must be validated on our own remediation data.

## API / RPC Surface

### `GET /api/dual-translation/profile`
- **Purpose:** the learner's error-profile dashboard (ranked by frequency×severity, with trend).
- **Returns:** `{entries: [{subtype, l1_language, l2_language, count, severity_rank, trend, remediation_status, title, what, text_lang, word_level}]}`. `title` / `what` are the plain name and one-line meaning in the learner's language (en, zh or ja; es and any other language falls back to English; an unknown subtype gets its humanized slug and `what: null`). `text_lang` is the language they are written in. `word_level` marks the word-level types (word_choice, collocation, kanji_choice, measure_word, counter, lexical_form, phrasal_verb).
- **Note:** gamify the *shrinking profile*, never the score (Black & Wiliam reward-chasing warning). The page never shows `severity_rank` or a percentage.

### `GET /api/dual-translation/profile/<l2>/<subtype>` (added 2026-12-12)
- **Purpose:** what one mistake type means, with the learner's own mistakes and correct examples. Loaded when the learner opens a card on the profile page.
- **Arguments:** `l2` must be en/zh/ja and `subtype` a known slug, otherwise 400. The L1 is resolved as for the other DT routes.
- **Returns:** `{subtype, l2, title, what, tip, lang, word_level, mistakes, words, examples, from_your_tests}`.
  - `mistakes` (at most 3, newest first, `is_mistake` slips dropped, repeats merged on learner/corrected form with `times`): `{learner_sentence, learner_marks, corrected_sentence, corrected_marks, learner_form, corrected_form, missing, explanation, times}`. The corrected sentence is the learner's sentence with the correction spliced in, or the reference sentence when the correction covers the whole sentence. `missing` means an omission, so there is nothing of the learner's to strike. Marks are code-point offsets.
  - `words` (word-level types only, at most 12): `{wrote, use, times}`.
  - `examples`: hand-written correct sentences for that type in that study language, `{text, marks, not, gloss, gloss_lang}`.
  - `from_your_tests` (word-level types only): up to 3 sentences from tests the learner has taken that contain a corrected word (at most 5 words searched, `ilike`, with words holding PostgREST-unsafe characters skipped), with the active L1 reference as gloss.
- **Reads:** `dt_submission`, `dt_error_instance`, `dt_passage`, `test_attempts`, `test_sentences`, `test_sentence_references`. No writes, no schema change.
- **Code:** `services/dual_translation/profile_view.py`. Content: `services/dual_translation/profile_content/explainers.json` (40 types × en/zh/ja `{title, what, tip}`), `examples_{en,zh,ja}.json` (two correct examples per type in that language's taxonomy, glossed in the other two languages).
- **Not reviewed:** the zh and ja explanations and all the written examples were written by Claude and have not been checked by a native speaker.
- **word_choice is split by asking the learner** (2026-12-13, [[decisions/ADR-085-dt-wrong-word-split-by-asking]]): each `words` entry of a `word_choice` detail also has `error_ids` (the merged mistakes, newest first, at most 20) and `group` (`new` when `explanation_variant` is `wrong_word` or empty, else `mixed`). The page shows "New words" and "Mixed-up words", each word with a button that moves it to the other group.

### `POST /api/dual-translation/word-known` (added 2026-12-13)
- **Purpose:** the learner's answer to "did you know this word?" for their wrong-word mistakes.
- **Body:** `{error_ids: [int] (1–20, all the learner's own word_choice mistakes, one study language), answer: 'new' | 'mixed'}`.
- **Returns:** `{group, updated, word_saved}`; `word_saved` is null when the corrected form is not one dictionary word, false when the vocabulary write failed (the mistake answer is still saved).
- **Errors:** 400 bad answer / ids / mixed languages; 404 when any id is missing, not `word_choice`, or another learner's; 401 without auth.
- **Writes:** `dt_error_instance.explanation_variant` (new → `wrong_word`; mixed → `false_synonym`, a `wrong_sense` kept); vocabulary evidence for the resolved senses (senses the learner already has, else the first-ranked native sense): new → one wrong answer through `update_vocabulary_from_word_tests_batch` without side effects, mixed → `update_vocabulary_from_self_report_batch`. No flashcards. Code: `services/dual_translation/word_known.py`; tests `tests/test_dt_word_known.py`.
- **Repair sheet:** answer payloads carry `ask_words: [{error_id, word, wrote}]` (the sentence's word_choice rows with a local correction, at most 3; empty on `no_issue`); see [[features/dt-guided-self-repair.tech]] §19.

### Error profile page (`/dual-translation/profile`, rebuilt 2026-12-12)
- Owner: the page was "too broad and not plain English enough"; it should show the error type, the learner's own sentences with corrections, and other correct examples.
- `static/js/dual_translation_profile.js`: one section per study language (heading only when there is more than one). Each type is a `<details class="dtp-type">` card with plain name, meaning, "N times recently", a trend in words and a plain status. Types seen once fold into "Seen once (n)"; sorted types are listed last with their language. Opening a card fetches the detail once, with a retry button on failure, and shows: tip, "Your mistakes" (struck / bold), "Words to learn", "Correct examples", "From tests you've done".
- Tests: `tests/test_dt_profile_view.py`, `tests/test_dual_translation_routes.py`, `tests/unit/dual-translation-profile.test.js`.

### `POST /api/dual-translation/cards/<id>/review` (**removed 2026-12-18**; `GET /cards/due` removed 2026-11-23, TASK-1221)
- Due cards reach the client through `GET /next` and the practice engine (subtypes are interleaved there); the separate `GET /cards/due` route had no caller and was removed.
- `review` updates FSRS state via the reused scheduler and appends `dt_card_review`.

## Key Architectural Decisions
1. **Reuse FSRS-4 code, new table.** Don't overload `user_flashcards`. Rationale: card identity
   is a grammar/lexical **subtype, not a word sense** — error cards are not sense-linked, which is
   exactly why the sense-keyed `user_flashcards` (UNIQUE on `(user_id, sense_id)`) is the wrong home.
2. **Deterministic subtype clustering, no embeddings.** The grader emits a structured subtype, so
   clustering is a plain `(user, pair, subtype)` group-by. Reserve all LLM spend for grading.
   pgvector optional for later intra-subtype refinement.
3. **Promotion gate before SRS.** Only systematic errors are drilled (Corder error-vs-mistake).
   → [[business-rules/translation-error-taxonomy]].
4. **Interleave into Practice Engine too.** Error exercises are injected into both the
   dual-translation queue and the broader Practice Engine sessions (a separate, non-sense-linked
   interleaved stream), so remediation happens in the flow of normal practice, not only in a
   dedicated review screen.

## Testing Strategy
- Mistake-gate unit: `is_mistake=true` never produces a card.
- Promotion: subtype with < N occurrences stays `watching`; crossing N → `queued`.
- Card invariant test: `prompt_payload` answer target equals `corrected_form`, never `learner_form`.
- Interleaving: due queue does not block-group a single subtype.
- Recurrence metric present and decreasing on a seeded fixture.

## Related Pages
- [[features/dual-translation]] — prose (covers both features)
- [[features/dt-guided-self-repair.tech]] — the second remediation system
- [[decisions/ADR-085-dt-wrong-word-split-by-asking]] — wrong-word mistakes split by asking the learner
- [[decisions/ADR-062-retire-dt-card-and-select-next-window-in-sql]] — proposed: one remediation system
- [[features/dual-translation.tech]] — Feature 1 (grading) + shared data model
- [[features/flashcards.tech]] — FSRS-4 implementation reused
- [[business-rules/translation-error-taxonomy]] — taxonomy, severity, promotion rule
