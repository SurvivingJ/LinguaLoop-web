---
title: "ADR-062: Retire dt_card review cards in favour of repair daily practice, and select the /next window in SQL"
status: accepted
date: 2026-11-23
---

# ADR-062: Retire dt_card review cards in favour of repair daily practice, and select the /next window in SQL

**Decided 2026-12-18 (owner: "1. Yes  2. Leave parked for now").** Decision 1 (retire the `dt_card` review cards) is **accepted and built**, see "Amendment: as built". Decision 2 (choose the `/next` window in SQL) is **parked**: not accepted, not built, no date. Two related simplifications were bundled because both remove code from `GET /api/dual-translation/next`; the owner accepted one and not the other.

## Context

**Two remediation systems run side by side.**

- The FSRS card system ([[features/dual-translation-remediation.tech]]): `dt_error_profile_entry` (14 rows live on 2026-11-23: 1 queued, 4 drilling), `dt_card` (**4 cards**), `dt_card_review` (**0 reviews**).
- Guided self-repair ([[features/dt-guided-self-repair.tech]], [[decisions/ADR-045-dt-guided-self-repair]]): `dt_repair_session` / `dt_repair_item` (**22 sessions, 26 items**, live since 2026-11-16), with its own daily practice block. ADR-045 deliberately left `dt_card` alone.

Nobody has reviewed a `dt_card` yet. The card path also costs code and risk: card generation runs on `GET /api/dual-translation/next`, so **`/next` writes on a GET** when it materialises cards for queued entries; it needed its own batching (TASK-1003) and an own-language fix (a Chinese entry was once carded from a Japanese error: live cards 11 and 12).

**`/next` has two input paths.** The normal path calls the RPC `dt_next_inputs`; if it fails, a per-table fallback (`_TableInputs`, roughly 15 to 30 round trips) takes over for 10 minutes. The fallback duplicates the RPC path's logic by hand, so the two must be kept in sync. And the RPC returns the sentence rows of **every** candidate test (about 176 KB of JSON for zh, 274 tests, measured 2026-11-23) although `_choose_next` uses only the first eligible window; Python then builds materials for all of them on each call.

*Update 2026-12-22: the per-table fallback (`_TableInputs`) was deleted; `/next` reads only through `dt_next_inputs`. The payload-size point above still stands.*

## Decision

1. **Retire the `dt_card` review system** (ACCEPTED, built 2026-12-18) in favour of the repair daily practice. Remediation is then one queue keyed by sentence and language. Remove: the error-card branch of `/next` (and with it card generation on a GET), `cards.py` database wiring, the `/cards/due` and `/cards/<id>/review` routes, `metrics.compute_recurrence_metrics` (no caller outside tests), and the interleaving of error cards into practice sessions. Behaviour change for learners: error cards stop appearing in `/next` and in practice sessions. The existing 4 cards and the profile entries are exported or dropped by a migration chosen at implementation time; `dt_error_profile_entry` and the nightly synthesis can stay if the dashboard still uses them.
2. **Choose the `/next` window in SQL.** (PARKED: owner, 2026-12-18, "leave parked for now". The text below is the proposal as written; it is not scheduled.) `dt_next_inputs` returns the chosen window (or only the first K candidate tests in serving order) instead of all tests' sentence rows, and the per-table fallback path is deleted. The serving order (resume, new window from an attempted test, new window from an untaken test nearest the learner's level, skipped, re-serve) must stay identical; the hash-based rotation key currently computed in Python has to be reproduced in SQL (for example with `pgcrypto`) or replaced by a stable SQL order with the same semantics.

## Amendment: as built (2026-12-18, decision 1 only)

Owner, 2026-12-18: "1. Yes" (retire the cards) and "2. Leave parked for now", after an explanation in plain words: the cards had 4 rows and 0 reviews against 22 guided-repair sessions. Same day the owner set a standing rule: code changes ship live, with no environment-variable switch between new and old code, so the retirement is a plain removal.

**Removed from the code:** the error-card branch of `GET /next` (and with it card generation on a GET); `POST /cards/<id>/review` (and its study-time credit); `services/dual_translation/cards.py` and `metrics.py`; the error-card interleaving in `services/practice/session_assembly.py` (the `error_cards_injected` payload key, `DT_PRACTICE_ERROR_CARD_MAX` / `_FRACTION`); `DT_ERROR_CARD_INTERLEAVE_EVERY` and `DT_CARD_REVIEW_MAX_SECONDS`; the `is_error_exercise` special cases in `services/intro_drill.py` and the practice player; `static/js/dt-error-card.js`, its CSS (`.dtec*`, `.dt-errorcard*`), the `#dtErrorCard` containers, the `dt_card.*` and `session.dt_error_card_pending` strings in all four languages; and the tests that covered them (`tests/unit/dt-error-card.test.js`, `test_dual_translation_cards.py`, `test_dual_translation_metrics.py`, `test_practice_error_card_injection.py`, the card sections of the route tests).

**Kept:** the tables `dt_card` and `dt_card_review` (4 cards, 0 reviews, now read and written by nothing; dropping them is a live-database change and waits for the owner: TASK-1358); `dt_error_profile_entry`, the nightly synthesis and the `/profile` page (the synthesis still promotes entries to `queued`, which now has no consumer); `scripts/reset_test_user.py` and `scripts/dt_rewrite_history_v6.py` (they still name the tables, harmlessly); `PracticeSessionService._interleave_extras` (used by the prestudy and new-word-drill blocks).

**Verified:** `ruff check .` clean; `python -m pytest -q` and `npx vitest run` (1,756 tests) pass.

**Open:** TASK-1358 (export and drop the two tables, owner go-ahead). TASK-1359 (decision 2, parked).

## Consequences

- Easier: one remediation system to explain and maintain; `/next` becomes read-mostly (it still opens or creates a `dt_submission` row); a smaller payload (the order of 176 KB down to a few KB) and less Python work per call; no second input path to keep in sync.
- Harder: the SQL function grows in complexity and needs SQL tests; the sentence-reference review rules (tightness floor, reviewer agreement, [[decisions/ADR-050-reviewer-agreement-overrides-tightness-floor]]) must be reproduced exactly in SQL; the repair daily practice becomes the only spaced practice for DT errors, so its untuned thresholds matter more, and any future retention evidence for FSRS cards on DT errors is given up.
- Constrained: the Practice Engine's error-exercise stream and the dual-translation profile page lose their card source; the `dt_card` tables and `TASK-1003` follow-up disappear with it.

## Alternatives Considered

- **Keep both systems** (status quo). No migration or behaviour change; keeps unused code, a write on a GET and the duplicated `/next` path.
- **Retire the repair daily practice instead and keep FSRS cards.** FSRS is the better-studied scheduler, but ADR-045 rejected cards as the daily practice because FSRS ratings do not express the hint-level rules and the `card_type` CHECK would need a destructive change; guided repair is where the learner's actual usage is.
- **Retire the cards only; keep `/next` as is.** Smallest behaviour-relevant step; leaves the 176 KB payload and the duplicated path.
- **Fix `/next` by trimming the RPC without moving selection into SQL** (return the first K tests in a stable order). Cuts the payload but keeps the hash rotation in Python, so the RPC would have to return enough tests to cover the rotation.

## Related Pages
- [[features/dual-translation.tech]] — `GET /next`, error cards, input paths
- [[features/dual-translation-remediation.tech]] — the card system, retired 2026-12-18
- [[features/dt-guided-self-repair.tech]] — the system that would remain
- [[decisions/ADR-045-dt-guided-self-repair]]
- [[decisions/ADR-061-one-transactional-write-per-dt-submission]] — the companion decision (accepted and built the same day)
- [[tasklist/retire-dt-cards.tasks]] — follow-ups (table drop, parked window selection)
- [[api/rpcs.tech]] — `dt_next_inputs`
