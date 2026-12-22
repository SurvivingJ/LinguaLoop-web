---
title: Welcome flow for new learners — Technical Specification
type: feature-tech
status: planned
prose_page: ./welcome-flow.md
last_updated: 2026-12-22
dependencies:
  - "services/study_plan_settings.py: apply_template, update_plan, available_modules"
  - "services/calibration_placement.py and services/placement_design.py"
  - "tables: users, user_study_plans, dim_study_plan_templates, calibration_sessions"
  - "exam word lists in Storage (HSK, JLPT), services/vocabulary/word_lists.py"
breaking_change_risk: medium
---

# Welcome flow for new learners — Technical Specification

## Architecture Overview
`/welcome` (`templates/onboarding.html`, `static/js/pages/onboarding.js`) becomes a client-side stepper holding the
answers in memory. Step 5 makes one save call, then goes to `/placement?lang=L&from=welcome` or `/session`.

Login already sends learners with `hasSeenWelcome = false` to `/welcome` (`static/js/pages/login.js`). The save call sets
`has_seen_welcome`, so an abandoned flow is offered again.

Ship as one live path, with no switch. Delete in the same change: the old welcome content, the `ld_onboarding`
sessionStorage mark, and the "studied before" gate and its placement button in `language_selection.html` / `language-selection.js`.

## Database Impact
One migration, applied **before** the deploy with the owner's approval:
- `user_study_plans.stated_level text NULL`: a level code for the plan's language, `new`, or `unsure`.
- `calibration_sessions.start_band smallint NULL CHECK (start_band BETWEEN 1 AND 7)`: needed because the warm-up order is
  rebuilt from the session on every answer and on resume.

No new tables. See [[database/schema.tech]].

## API / RPC Surface
### `GET /api/welcome/options?language_id=L`
- **Purpose:** everything steps 2 to 4 show for one language.
- **Returns:** `levels` `[{code, label, words|null}]`; `modules` (from `available_modules`); `templates`
  `[{template_id, daily_minutes, weekly_test_counts, practice_total_minutes}]`; `minutes_per_slot` `{module: number}`;
  `placement_ready` (bool).
- **Errors:** 400 for an unknown language. **Auth:** signed-in learner.

### `POST /api/welcome`
- **Body:** `language_id`; `native_language_id` (1 to 3 or null); `stated_level`; `daily_minutes` (10 to 120);
  `excluded_modules`.
- **Behaviour, in order:** validate everything; `apply_template` with the largest template whose `daily_minutes` is not
  above the chosen value (the smallest if none); `update_plan` with `daily_minutes` and `excluded_modules`; store `stated_level`
  and the native language; set `has_seen_welcome` last.
- **New words:** left to the existing default, `max(10, minutes // 6)`. `_apply_new_words_default` runs on the template's
  minutes, so this call must recompute it from the chosen minutes.
- **Returns:** the saved plan and `next`: `placement` or `session`.
- **Errors:** 400 for an unknown level or module, or for every module excluded; 5xx with the learner kept on step 5 and a retry.
- **Safe to repeat:** a retry writes the same values.

### `POST /api/calibration/placement/start` (changed)
Reads `stated_level` from the learner's plan, maps it to a band and stores `start_band`. No new body field, so a placement
taken later from My vocabulary also starts there. A resumed session keeps its stored band.

## Placement start
Today `warmup_order` asks two words from each of seven frequency bands: band 7 (commonest) down to 1, then a random second pass.
`next_band` then chooses by variance.

**Decided ([[decisions/ADR-087-stated-level-orders-placement-opening]]):** `warmup_order(rng, start_band)` keeps two words per band but orders each pass by distance from
`start_band`, the commoner band first on ties. `start_band = NULL` keeps today's order. Quotas, scoring and stopping do not change.

**Level to band** must be measured, not guessed: for each HSK and JLPT level, the band holding the median of that level's words
in the placement pool, kept as a constant with the measurement date. CEFR has no word list in the app; until one exists English
levels map evenly across the bands (A1 = 7, A2 = 6, B1 = 5, B2 = 4, C1 = 3, C2 = 2), which is an assumption.

## Component Specification
### Welcome stepper
- **State:** `step`, `native`, `lang`, `level`, `minutes`, `off[]`. Changing `lang` clears `level` and `off`.
- **Skills grid:** four equal columns; `button role="switch" aria-checked`; character marked `aria-hidden` with `lang`; name and minutes
  as visible text. Off = dashed outline plus the word "Off", so colour is not the only signal. The last one on is `aria-disabled`,
  with a status message.
- **Minutes preview:** flashcards keep their fixed time; the rest scale by one factor to fill the day, as
  `apply_module_exclusions` does. Whole minutes that add up to the daily total.
- **Focus:** moves to the heading on each step and stays on the same control when a step redraws.
- **Text:** new `welcome.*` keys in `en`, `es`, `ja` and `zh`. The UI language stays separate from the learner's own language.
- **CSP:** no inline scripts or handlers in the real page ([[decisions/ADR-084-csp-enforced-and-access-token-storage]]); the prototype is a single file.

## Key Architectural Decisions
1. **Decision:** one save call at step 5.
   - **Rationale:** no half-made plans, and `/session` works whatever happens in the placement.
   - **Alternatives rejected:** saving per step; saving after the placement, which would lose the plan if the learner leaves.
2. **Decision:** the stated level changes only the order of the opening words.
   - **Rationale:** a wrong guess cannot bias the range.
   - **Alternatives rejected:** using it as a statistical prior, or dropping far bands, which would widen or bias the range.

## Security Considerations
The user id comes from the token, never the body. Level and module codes are checked against the language's own lists.
Rate-limit `POST /api/welcome` like the study-plan writes.

## Testing Strategy
- **Unit:** template choice at 10, 30, 44, 45 and 120 minutes; new-word default from the chosen minutes; warm-up order has two
  slots per band for every `start_band` and is unchanged for NULL; resume gives the same order.
- **API:** unknown level, all modules excluded, repeated save, failure part-way leaves `has_seen_welcome` false.
- **Browser:** brand new, stated level, not sure, skip, and save failure, in each study language at 360 px and desktop.
- **Placement simulation:** rerun with the new order before launch; range width and coverage must not get worse.
