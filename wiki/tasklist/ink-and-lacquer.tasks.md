---
title: "Ink and Lacquer redesign — Task Breakdown"
feature: ink-and-lacquer
total_tasks: 7
done: 1
last_updated: 2026-12-19
---

# Ink and Lacquer redesign — Task Breakdown

Decision: [[decisions/ADR-081-ink-and-lacquer-redesign]] (proposed). One pull request per task, each reviewable and
shippable alone, merged by the owner.

| ID | Title | Status | Complexity | Depends On |
|----|-------|--------|------------|------------|
| TASK-1339 | Look and themes: tokens for six themes in light and dark, card edges, fonts, chevrons, theme switching, study language on `<html>` | [x] Done (2026-12-19, repo, PR open) | L | — |
| TASK-1340 | Shell: language pop-up in the top bar, tab glyphs, Back one level up | [ ] Not Started | M | TASK-1339 |
| TASK-1341 | Me Settings card, Practice icon launcher (Review / Drills / Trainer), test selection paper cards | [ ] Not Started | M | TASK-1339 |
| TASK-1342 | Today seal calendar (per-language seals), month-end scroll, seal press and sound | [ ] Not Started | L | TASK-1339 |
| TASK-1343 | Root garden page under Me and its data endpoint | [ ] Not Started | L | TASK-1339 |
| TASK-1344 | Install sheet, grain textures, page transitions | [ ] Not Started | M | TASK-1340 |
| TASK-1345 | Check every page on real phones in light and dark, all six themes | [?] Blocked (needs a device) | M | TASK-1339 |

## Acceptance notes

- **TASK-1339**: every theme and mode has the same token set; every text pair reaches 4.5:1
  (`tests/unit/ink-lacquer-themes.test.js`); choosing light or dark keeps a named theme; a learner on a named theme
  keeps the scheme it used to be fixed to after the upgrade; `--accent-text` follows the study language in Dojo and
  Inkstone and the theme elsewhere.
