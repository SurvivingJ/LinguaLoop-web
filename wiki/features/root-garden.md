---
title: Root Garden
type: feature
status: complete
tech_page: ./root-garden.tech.md
last_updated: 2026-12-22
open_questions: []
---

# Root Garden

## Purpose
A picture of the learner's vocabulary as one tree. Each branch is a character root (氵 water, 言 speech), each blossom a word.

## User Story
"I want to see my words as something that grows, and notice which ones share a root."

## How It Works
1. The learner opens **Root garden** from Me (`/root-garden`).
2. The ten roots with the most words grow on the tree. **Grow more** adds ten; the rest wait below as chips.
3. A blossom shows how well the word is known: full bloom (known), opening (probably known), bud (learning), closed bud (met), leaf bud (not known yet).
4. Tapping a blossom shows the word, its reading and meaning; tapping a root shows its branch.

Chinese grows plum blossom, Japanese cherry blossom.

## Constraints & Edge Cases
- A word with characters from two roots sits on both branches.
- Several meanings of one written word are one blossom, at its best stage.
- Words written only in kana have no root. They stay off the tree and are counted under it.
- English has no characters to group by, so the page shows an empty state.

## Business Rules
Read-only. Looking at the garden never changes what the system believes about a word.

## Related Pages
- [[features/root-garden.tech]]
- [[features/vocabulary-knowledge]]: where the stages come from
- [[decisions/ADR-081-ink-and-lacquer-redesign]]
