---
title: "Ink and Lacquer redesign — Task Breakdown"
feature: ink-and-lacquer
total_tasks: 7
done: 4
last_updated: 2026-12-19
---

# Ink and Lacquer redesign — Task Breakdown

Decision: [[decisions/ADR-081-ink-and-lacquer-redesign]] (proposed). One pull request per task, each reviewable and
shippable alone, merged by the owner.

| ID | Title | Status | Complexity | Depends On |
|----|-------|--------|------------|------------|
| TASK-1339 | Look and themes: tokens for six themes in light and dark, card edges, fonts, chevrons, theme switching, study language on `<html>` | [x] Done (2026-12-19, repo, PR open) | L | — |
| TASK-1340 | Shell: language pop-up in the top bar, tab glyphs, Back one level up | [x] Done (2026-12-19, repo, PR open) | M | TASK-1339 |
| TASK-1341 | Me Settings card, Practice icon launcher (Review / Drills / Trainer), test selection paper cards | [x] Done (2026-12-19, repo, PR open) | M | TASK-1339 |
| TASK-1342 | Today seal calendar (per-language seals), month-end scroll, seal press and sound | [x] Done (2026-12-19, repo, PR open) | L | TASK-1339 |
| TASK-1343 | Root garden page under Me and its data endpoint | [x] Done (2026-12-19, repo, PR open) | L | TASK-1339 |
| TASK-1346 | Tests page follows the theme: test type colours per theme, neutral "New" tag | [x] Done (2026-12-19, repo, PR open) | S | TASK-1341 |
| TASK-1344 | Install sheet, grain textures, page transitions | [x] Done (2026-12-19, repo, PR open) | M | TASK-1340 |
| TASK-1360 | Today touches: Want more today?, seal flight to the calendar, wide Today layout, seal animation switch | [x] Done (2026-12-19, repo, PR open) | M | TASK-1342 |
| TASK-1345 | Check every page on real phones in light and dark, all six themes | [?] Blocked (needs a device) | M | TASK-1339 |

## Acceptance notes

- **TASK-1339**: every theme and mode has the same token set; every text pair reaches 4.5:1
  (`tests/unit/ink-lacquer-themes.test.js`); choosing light or dark keeps a named theme; a learner on a named theme
  keeps the scheme it used to be fixed to after the upgrade; `--accent-text` follows the study language in Dojo and
  Inkstone and the theme elsewhere.
- **TASK-1340**: Back's target comes from `web/page_tree.py` (one parent per page; a test's parent is its own preview,
  drills go to Practice, Me pages to Me); Back returns to the previous page as it is only when that page is an ancestor
  or a tab root (`tests/test_page_tree.py`, `tests/unit/shell-back-and-languages.test.js`). Per-template
  `task_back = 'history'` and `task_back_href` overrides removed. On phones the bar shows only the study language,
  which opens the language pop-up (languages this device has studied, kept in `ld-studied-languages`); a switch opens
  the current tab's root. Tabs show 今 練 試 我 (练 试 for Chinese learners).
- **TASK-1341**: Practice shows every tool as an icon in three groups (Review: flashcards, measure words / counters,
  Dual Translation; Drills: grammar, particles, conjugation, idioms, numbers and kana, calibration; Trainer: pinyin
  tones / pitch accent, which run on a test); a group with nothing for the study language hides itself. Today keeps
  its quick-access chips. Me keeps study tools only (My vocabulary, placement, Study Plan, Word List, Error Profile);
  Settings is one card (Language, Colour theme, Appearance, Interface language, Report, Logout). Highlight text on
  the Me tab uses `--accent-text`. Test selection cards are `.ld-paper` (a generated light island in dark mode) with a
  spine per test type.
- **TASK-1342**: `GET /api/study-session/seals?language_id&month` (`services/seals.py`): a seal per studied day, `full`
  when the day's `completed_blocks` holds `session_done`, else `part` (a completed block, test or practice round, or a
  word first met). The glyph is the first Han character (zh / ja) or first letter of the word first met that day that
  the learner now knows best, else of a word practised that day, else the language's glyph. `session_done` is written
  by the server only when it sees every required queue item done (on `GET /api/study-session` and on the new
  `POST /api/study-session/seal`, which the runner calls from "Session complete"). No migration. Today shows the
  month; the press animates once per seal (again when it turns full) with a Web Audio tap that Me > Settings can turn
  off; the month-end scroll opens by itself once in a new month and saves as a PNG (share sheet, else download).
- **TASK-1343**: `GET /api/knowledge/root-garden?language_id` (`services/root_garden.py`) groups the learner's own
  words (from `user_vocabulary_knowledge`) by the radicals of their Han characters (`dim_character_components`; Kangxi
  radical code points read through NFKC), with the stage K / P / L / E / U and p(known). Chinese and Japanese only;
  other languages get `supported: false` and the empty state. Page `/root-garden` (Me > Root garden, Back to Me) draws
  one tree: a branch and a sign per radical, a blossom per word (shape by stage), tap a blossom for the word pop-up,
  10 roots then "Grow more". No sample words.
