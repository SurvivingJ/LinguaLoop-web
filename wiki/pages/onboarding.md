---
title: Welcome Page
type: page
status: complete
tech_page: ./pages-overview.md
last_updated: 2026-12-22
open_questions:
  - "OPEN: a longer welcome flow is built on the unmerged branch claude/youthful-euler-k3gznj (39 commits ahead of main on 2026-12-22). Merge or drop it? This page describes main."
---

# Welcome Page

## Purpose
The first page a new learner sees after signing in (`/welcome`, `templates/onboarding.html`).

## How It Works
1. A short explanation of what LinguaDojo does and how tests work.
2. **What's your native language?** Optional. Skipping it is fine; translations then fall back to English.
3. Where to find the report button, the profile and the interface language.
4. **Get started** marks the page as seen and opens `/language-selection`, which asks "Have you studied this language before?". A learner who has is offered the placement ([[features/vocab-placement]]).

## Technical notes
- `static/js/pages/onboarding.js`: `PATCH /api/users/native-language` when a language was chosen, then `mark-welcome-seen`. Neither call can block the learner from moving on.
- `sessionStorage['ld_onboarding'] = '1'` tells the language page that this is onboarding.
- The page runs in the shell's *bare* mode ([[pages/app-shell]]).

## Related Pages
- [[pages/pages-overview]]
- [[features/vocab-placement]]
