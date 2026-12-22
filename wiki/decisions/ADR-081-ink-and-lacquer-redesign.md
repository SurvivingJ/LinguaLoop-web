---
title: "ADR-081: Ink and Lacquer — the clickable-prototype redesign, brought into the app in six pull requests"
status: accepted
date: 2026-12-19
---

# ADR-081: Ink and Lacquer — the clickable-prototype redesign, brought into the app in six pull requests

Status: **accepted** (built and live, checked 2026-12-22; was proposed) (owner request 2026-12-19: *"Can you now build out all of the required code changes to integrate
this into our app"*). Supersedes the colour palette of [[decisions/ADR-048-mobile-app-shell]]; the shell model of
ADR-048 (one task per screen, header / stage / dock, four bottom tabs) stays.

## Context
From 11 to 19 December 2026 the owner reviewed a clickable prototype of a new look for the app ("LinguaDojo clickable
prototype", v13, kept outside the repository). He asked for "a complete overhaul, like a work of art that draws you in",
not a reskin, and made these decisions along the way (his words where quoted):

- **Look.** Washi paper and lacquer black, vermilion for the current task, gold for reward and highlights. Cormorant
  Garamond for headings, Manrope for UI text, Noto Serif SC and Shippori Mincho for Chinese and Japanese study text.
- **Light and dark.** "Should be able to switch between light (option 4) and dark mode. Use the gold hairline
  (option 2) in dark mode outside the test page": light is "washi daylight" (white cards with a warm shadow), dark is
  lacquer with gold-hairline cards; test selection keeps paper cards in both.
- **Themes.** The six existing themes stay, each redrawn with a light and a dark variant. "The text colour needs to
  change with the theme change — red on blue doesn't work": highlight text is each study language's own red in Dojo and
  Inkstone & Vermilion, and the theme's own accent in Still Water, Midnight, Sakura and Forest.
- **Every language.** The app will add languages beyond Chinese and Japanese; every screen has to work for a Romance and
  a Germanic language too. Seals use colours that fit each language's culture (Chinese gold leaf and cinnabar, Japanese
  murasaki and sumi ink, Spanish Talavera and terracotta, German gold foil and blind emboss).
- **Shell.** The top bar shows only the current language; tapping it opens a language pop-up. Back always goes one
  level up the page hierarchy. Every dropdown has a chevron.
- **Me.** Settings grouped in one Settings card (language, appearance, colour theme, interface language, report).
  Root garden is its own page under Me: one tree of the learner's own words grouped by root, blossoms that open a
  word pop-up, ten roots at a time with "Grow more".
- **Practice.** An icon launcher with every icon showing, grouped Review / Drills / Trainer. No aspect trainer.
- **Today.** A seal calendar: each day's seal shows a character learnt (or met) that day; a full session and a single
  activity get different seals. A month-end scroll opens by itself when a month is complete and can be saved as a
  picture. A seal press with a tap sound that can be switched off.
- **Kept as they are, new colours only:** test selection and flow, language selection, tests, measure-word and counter
  drills.
- **Not approved, so not built:** retention ideas (weekly seal goal, exam list progress on Today, evening reminder,
  fresh-start card), pairing sky, mistake bowl, and the other dropped ideas.

## Decision
1. **Colours are tokens.** The app already draws every redesign component from the token layer in
   `static/css/styles.css` (no hex values in `static/css/redesign/` or `static/css/pages/`). The redesign replaces the
   token values, not the components: one block per theme and mode, written by `scripts/build_theme_tokens.py` from one
   table of prototype colours. The script refuses to write if any text pair falls under 4.5:1;
   `tests/test_theme_tokens.py` checks the file is up to date and `tests/unit/ink-lacquer-themes.test.js` repeats the
   contrast checks. `--brand` is both a fill and a text colour, so in dark mode it is the light accent (vermilion
   #f06a4a in Dojo) with dark ink on it, as the November palette did with teal; the deep vermilion of the prototype's
   buttons stays in light mode.
2. **Every theme has light and dark.** `html[data-theme]` picks the theme, `html[data-mode]` forces light or dark,
   otherwise the system decides. A named theme no longer fixes the scheme, so choosing light or dark keeps the theme
   (before, it switched back to the default).
3. **Two new card tokens**, `--card-line` and `--card-shadow`: a gold hairline with a faint glow in dark, a warm shadow
   in light. Card rules use them instead of `--line`; controls (buttons, inputs, chips, options) keep `--line`, so the
   gold selected state of an answer stays clear.
4. **Paper islands.** `.ld-paper` re-declares the theme's light tokens on a paper ground inside dark mode (generated
   with the rest, contrast-checked), so test selection cards stay paper in every mode without their own colours.
5. **`--accent-text`** is the highlight colour. Dojo and Inkstone & Vermilion take it from the study language, which
   `base-head.js` now puts on `<html data-study-lang="zh">` before first paint (`html[lang]` is the interface language).
6. **Six pull requests**, each reviewable and shippable alone:
   1. Look and themes (this ADR, tokens, card edges, fonts, chevrons, theme switching).
   2. Shell: language pop-up in the top bar, tab glyphs, Back one level up.
   3. Me settings card, Practice icon launcher, test selection paper cards.
   4. Today seal calendar, month-end scroll, seal press and sound.
   5. Root garden page and its data endpoint.
   6. Install sheet, grain textures, page transitions.
7. **Back follows one table.** `web/page_tree.py` gives every page one parent. Back goes there, except that it returns
   to the previous page as it is (history.back) when that page is one of the parent's ancestors or a tab root, so a
   drill opened from Today returns to Today. It never returns to a page further down, which is what made the old
   "history" Back jump and loop. A page that sets its own target (`LinguaShell.setTaskHeader({backHref})`) keeps it.
8. **Seals without a new table.** A day's full seal is the block id `session_done` in that day's
   `daily_test_loads.completed_blocks`, written by the server only when its own queue shows every required item done.
   Part seals and glyphs are read from existing rows (`services/seals.py`). Days before the change show part seals.
9. **No prototype sample data ships.** Screens that show the learner's data read it from the existing APIs or a new
   endpoint; where the app has no data for a language (Spanish and German today), the screen shows its empty state.
10. **Install without a service worker.** `/manifest.webmanifest` (`web/pages.py`) and the 道 icons
   (`static/icons`, drawn by `scripts/build_app_icons.py`) let iPhone and Android add LinguaDojo to the Home Screen and
   open it full screen. No service worker: the app needs the network for every screen, and a cache would risk serving
   old pages after a deploy. Chrome offers its own Install prompt without one; Me > Settings shows the steps for each
   device. Page transitions are the browser's cross-document view transitions (CSS only, off with reduced motion);
   grain is SVG turbulence in CSS, switchable on Me.

## Consequences
- The look changes for every learner at once on deploy; there is no switch back to the November teal palette.
  Still Water now reads as the teal theme for anyone who wants it.
- A learner on a named theme keeps the scheme that theme used to be fixed to: the first load after the change stores
  it as their light/dark choice, once (`linguadojo-theme-v` = 2), so nobody's screen flips. After that, System,
  Light and Dark work for every theme.
- Cormorant Garamond sits small for its size, so headings step up (h1 2rem, h2 1.5rem). Small labels that use
  `--f-display` read lighter than with Bricolage Grotesque.
- Japanese study text moves from Noto Serif JP to Shippori Mincho (registry `web_font_serif`).
- Card edges only reach the rules that pair `--surface` with a one-pixel `--line` border (25 rules); other cards keep
  their border until a later PR touches them.

## Related Pages
- [[decisions/ADR-048-mobile-app-shell]]
- [[tasklist/ink-and-lacquer.tasks]]
