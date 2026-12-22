---
title: "Shadowing — Task Breakdown"
feature: shadowing
prose_page: ../features/shadowing.md
tech_page: ../features/shadowing.tech.md
total_tasks: 10
done: 5
last_updated: 2026-12-18
---

# Shadowing — Task Breakdown

Decision: [[decisions/ADR-080-shadowing-energy-vad-and-sentence-clips]] (proposed). Specification: [[features/shadowing.tech]].

| ID | Title | Status | Complexity | Depends On |
|----|-------|--------|------------|------------|
| TASK-1329 | Migration `test_sentence_audio` (written, not applied) | [x] Done (2026-12-18, repo) | S | — |
| TASK-1330 | `services/shadowing.py` and `GET /api/tests/<id>/shadowing` | [x] Done (2026-12-18, repo) | M | — |
| TASK-1331 | Player, page, preview tile, styles, strings in 4 locales | [x] Done (2026-12-18, repo) | L | TASK-1330 |
| TASK-1332 | Tests: pytest (lines, route), vitest (endpointer, player) | [x] Done (2026-12-18, repo; route and vitest suites not run locally) | M | TASK-1331 |
| TASK-1333 | Documentation | [x] Done (2026-12-18) | S | TASK-1331 |
| TASK-1334 | Apply the migration to the live database | [x] Done (live 2026-12-22) | XS | TASK-1329 |
| TASK-1335 | Make the per-sentence clips (`scripts/build_sentence_audio.py`; brief in the tech page §9) | [ ] Not Started (owner's Claude Code) | M | TASK-1334 |
| TASK-1336 | Try it on real phones: iOS Safari and Android Chrome, speaker and earphones, quiet and noisy room | [?] Blocked (needs a device) | S | TASK-1331 |
| TASK-1337 | Offer shadowing in the daily session (player registry, planner) | [ ] Not Started (after TASK-1336) | M | TASK-1336 |
| TASK-1338 | Swap loudness detection for the Silero VAD model, if TASK-1336 shows false starts or cut-offs | [ ] Not Started (conditional) | M | TASK-1336 |

## Acceptance notes

- **TASK-1329**: RLS on, service role only (`tests/test_migration_security_lint.py`); rollback drops the table. Not applied.
- **TASK-1330**: lines from `test_sentences` or the split fallback; readings align for zh and ja (checked on 30 live
  tests); clips only when `text_hash` matches; 409 `DICTATION_PENDING`; works before the migration is applied.
- **TASK-1331**: hands-free loop; tap mode without a mic; device voice, then text, without clips; settings per language;
  keys; wake lock; pause on hidden tab; summary screen; no server writes.
- **TASK-1336**: check in particular that iOS keeps the playback volume and the loudspeaker while the mic is open, that
  the app does not hear its own voice on speaker, and that a slow learner is not cut off.
