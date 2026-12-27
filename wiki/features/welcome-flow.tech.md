---
title: Welcome flow for new learners — Technical Specification
type: feature-tech
status: in-progress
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
> **Built in the repo 2026-12-22, not deployed.** `migrations/welcome_flow.sql` is applied live (2026-12-22).

`/welcome` (`templates/onboarding.html`, `static/js/pages/onboarding.js`) is a client-side stepper holding the
answers in memory. Step 5 makes one save call, then goes to `/placement?lang=L&def=D&from=welcome` or `/session`.
Server side: `routes/welcome.py` (blueprint `welcome_api`), `services/welcome.py`, `models/welcome.py`.

With `from=welcome`, `placement.js` skips its intro and starts at once, its Done, Leave and Back links go to `/session`, and
message screens with no action of their own (unavailable, rate limited) show the way on to the session. `def` is the language of
the meanings: English words have only English meanings, so a Japanese or Chinese interface cannot use its own language there.

Login already sends learners with `hasSeenWelcome = false` to `/welcome` (`static/js/pages/login.js`). The save call sets
`has_seen_welcome`, so an abandoned flow is offered again.

One live path, no switch. Deleted in the same change: `POST /api/auth/mark-welcome-seen`, the old welcome content, the `ld_onboarding`
sessionStorage mark, and the "studied before" gate and its placement button in `language_selection.html` / `language-selection.js`.

## Database Impact
One migration, applied live 2026-12-22 with the owner's approval, before the deploy:
- `user_study_plans.stated_level text NULL`: a level code for the plan's language, `new`, or `unsure`.
- `calibration_sessions.start_band smallint NULL CHECK (start_band BETWEEN 1 AND 7)`: needed because the warm-up order is
  rebuilt from the session on every answer and on resume.

No new tables. See [[database/schema.tech]].

## API / RPC Surface
### `GET /api/welcome/options?language_id=L[&definition_language_id=D]`
- **Purpose:** everything steps 2 to 4 show for one language.
- **Returns:** `levels` `[{code, label, words|null}]`; `modules` (from `available_modules`); `templates`
  `[{template_id, daily_minutes, weekly_test_counts, practice_total_minutes}]`; `minutes_per_slot` `{module: number}`;
  `placement_ready` (bool, for meanings in D or, without a pool in D, English).
- **Errors:** 400 for an unknown language. **Auth:** signed-in learner.

### `POST /api/welcome`
- **Body:** `language_id`; `native_language_id` (1 to 3 or null); `stated_level`; `daily_minutes` (10 to 120);
  `excluded_modules`; optional `definition_language_id`. `native_language_id` is required (null = Other) and must differ
  from `language_id`.
- **Behaviour, in order:** validate everything; `apply_template` with the largest template whose `daily_minutes` is not
  above the chosen value (the smallest if none); `update_plan` with `daily_minutes`, `excluded_modules` and `stated_level` (a new
  level seeds the untested ratings, [[decisions/ADR-094-stated-level-stands-in-for-ability]]); store the native language; set `has_seen_welcome` last.
- **New words:** left to the existing default, `max(10, minutes // 6)`. `_apply_new_words_default` runs on the template's
  minutes, so this call recomputes it from the chosen minutes, and rebuilds the week when they differ from the template's
  (`study_plan_settings.recompute_and_rebuild`).
- **Returns:** `plan`, `next` (`placement` or `session`) and `definition_language_id` (id or null).
- **Errors:** 400 for an unknown level or module, or for every module excluded; 5xx with the learner kept on step 5 and a retry.
- **Safe to repeat:** a retry writes the same values.

### `POST /api/calibration/placement/start` (changed)
Reads `stated_level` from the learner's plan, maps it to a band and stores `start_band`. The welcome asks for one language
only, so the placement page asks when the plan has none and sends it as `stated_level` (saved on that plan). An open session
started at another band is closed and a new one starts, if a start is left today (2026-12-27). Coming from the welcome, the page does not
show an older unseen result first.

## Placement start
`warmup_order(start_band)` asks two words from each of seven frequency bands, without a stated level from band 7 (commonest) down to 1.
`next_band` mixes in words chosen by variance after the tenth word and chooses all of them after the opening.

**Decided ([[decisions/ADR-087-stated-level-orders-placement-opening]]):** bands are ordered by distance from
`start_band`, the commoner band first on ties. Quotas, scoring and stopping do not change.

**Order.** Start 5: 5, 5, 6, 6, 4, 4, 7, 7, 3, 3, then adaptive and opening words in turn (amended 2026-12-26). The service counts
the word on screen as asked when it picks the next band.

**Level to band** is measured (`scripts/measure_level_bands.py`, read-only, live pool 2026-12-22): for each HSK and JLPT level,
the band holding the median of that level's words in the placement pool, kept in `placement_design.START_BAND`:

| Scale | Bands |
|---|---|
| HSK | 1 to 4: 6 · 5: 5 · 6: 4 · 7–9: 4 |
| JLPT | N5: 5 · N4: 4 · N3: 4 · N2: 3 · N1: 3 |

So HSK 1 to 4 open alike, as do HSK 6 and 7–9, N4 and N3, N2 and N1. CEFR has no word list in the app; until one exists English
levels map evenly across the bands (A1 = 7, A2 = 6, B1 = 5, B2 = 4, C1 = 3, C2 = 2), which is an assumption.

## Component Specification
### Welcome stepper
- **State:** `step`, `native`, `lang`, `level`, `minutes`, `off[]`. Changing `lang` clears `level` and `off`.
- **Skills grid:** four equal columns; `button role="switch" aria-checked`; character marked `aria-hidden` with `lang`; name and minutes
  as visible text. Off = dashed outline plus the word "Off", so colour is not the only signal. The last one on is `aria-disabled`,
  with a status message.
- **Stamp art** (`onboarding.js`, mock-up `wiki/demos/welcome-stamp-ideas.html`): `STAMP` holds the zh and ja characters, styled by
  `.wl-stamps--<code>`; `POSTAGE` holds the English pictures and colours, drawn as SVG with the minutes a day as the stamp's value
  (½ under one minute); off leaves the perforated outline. The enrolment card uses the same art. All of it is `aria-hidden`.
  A new study language needs its own entry.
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
  slots per band for every `start_band`; resume gives the same order.
- **API:** unknown level, all modules excluded, repeated save, failure part-way leaves `has_seen_welcome` false.
- **Browser:** brand new, stated level, not sure, skip, and save failure, in each study language at 360 px and desktop.
- **Placement simulation** (`test_stated_level_order_costs_no_precision`, slow; 1,500 learners per case, 2026-12-22). Coverage of
  the range (target 0.95); widths are equal within 0.003:

  | | no level | right level | two levels off (either way) |
  |---|---|---|---|
  | en | .955 | .945 | .942 / .947 |
  | zh | .948 | .930 | .956 / .953 |
  | ja | .944 | .947 | .948 / .949 |

  The zh .930 was noise: with about 9,900 learners it is .9516 against .9514 without a level.
