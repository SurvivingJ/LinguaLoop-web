---
title: Root Garden — Technical Specification
type: feature-tech
status: complete
prose_page: ./root-garden.md
last_updated: 2026-12-22
dependencies:
  - "services/root_garden.py"
  - "templates/root_garden.html, static/js/pages/root-garden.js, static/css/pages/root-garden.css"
  - "tables user_vocabulary_knowledge, dim_word_senses, dim_vocabulary, dim_character_components"
breaking_change_risk: low
---

# Root Garden — Technical Specification

## Architecture Overview
`GET /api/knowledge/root-garden?language_id=L` (`routes/knowledge.py: root_garden`) → `services/root_garden.build_tree(db, user_id, language_id)` → the page draws an SVG tree. No writes, no RPC, no table of its own.

## Database Impact
Reads the learner's rows in `user_vocabulary_knowledge` (at most 5,000), their senses and lemmas in chunks of 200, and `dim_character_components.radical` for every Han character. See [[database/schema.tech]].

## API / RPC Surface
### `build_tree(db, user_id, language_id) -> dict`
- **Returns:** `{supported, language_id, words: [{id, w, rd, d, st, p}], roots: [{key, main, alt, gloss, words: [index]}], rootless}`. `st` is K, P, L, E or U (known, probably known, learning, encountered, unknown); `p` is `p_known` as a whole percentage.
- **Order:** words by stage, then `p`, then text; roots by `10 × words + words in bloom (K or P)`.
- **Languages:** 1 (zh) and 3 (ja); any other returns `supported: false`.
- **Radicals** are stored as Kangxi code points (U+2F00–U+2FD5); NFKC turns them into ordinary characters. `VARIANT` holds the form a radical takes inside a character (水 → 氵), per script.
- **Auth:** `@jwt_required`; the knowledge-report guard applies.

## Key Architectural Decisions
1. **Decision:** group by Kangxi radical.
   - **Rationale:** the data was already in `dim_character_components`, and one radical per character keeps the tree readable.
   - **Alternatives rejected:** all components of a character (a word would sit on too many branches).

## Security Considerations
The user id comes from the token. Only that learner's rows are read.

## Testing Strategy
Python tests cover the grouping; pure helpers on `window.LinguaRootGarden` are tested with vitest.
