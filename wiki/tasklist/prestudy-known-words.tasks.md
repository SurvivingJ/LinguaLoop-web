---
title: "Prestudy: mark a word known — Task Breakdown"
feature: test-prestudy
prose_page: ../features/test-prestudy.md
tech_page: ../features/test-prestudy.tech.md
total_tasks: 4
done: 4
last_updated: 2026-12-04
---

# Prestudy: mark a word known — Task Breakdown

Decision: [[decisions/ADR-078-prestudy-self-reported-known-words]]. Owner request 2026-12-04. Built on branch
`claude/lucid-babbage-uk550g`; the Python and JavaScript are not deployed. The migration is **applied to the live database** (2026-12-04).

---

## TASK-1308: Migration — self-report evidence kind

**Status:** [x] Done 2026-12-04 (applied to the live database)
**Feature:** test-prestudy
**Type:** infra
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
`user_vocabulary_knowledge.self_report_known`, `prestudy_sessions.marked_known_senses`, and the service-role-only RPC
`update_vocabulary_from_self_report_batch(uuid, smallint, jsonb)`.

**Acceptance Criteria:**
- [x] File and rollback written, in the security-lint shape (`SET search_path`, REVOKE from PUBLIC/anon/authenticated, GRANT service_role)
- [x] Applied to the live database (Supabase migration `prestudy_self_report_known`); catalog check: EXECUTE held only by `postgres` and `service_role`, not SECURITY DEFINER, `search_path=public, pg_temp`. `tests/sql/check_function_acls.sql` itself was not run
- [x] Live probe, rolled back: p 0.3975 -> 0.9000 / `known`; p 0.98 stays 0.98; a sense with no row is created at 0.90 and a duplicate id counts once; a sense of another language is ignored; `self_report_known` 1, `word_test_correct` 0, `word_test_wrong` 0. After the probe: 1,208 rows, none self-reported

**Files to Create / Modify:**
- `migrations/prestudy_self_report_known.sql`, `migrations/prestudy_self_report_known_rollback.sql`

**Verification:** apply, then call the RPC for a test learner and a sense at a known p_known, read the row back.

---

## TASK-1309: Service, route and evidence guard

**Status:** [x] Done 2026-12-04
**Feature:** test-prestudy
**Type:** feature
**Complexity:** M (3-8h)
**Depends On:** TASK-1308 (for the writes to persist)

**Description:**
`VocabularyKnowledgeService.update_from_self_report_batch` (no side effects), `prestudy.record_self_reported_known`,
`POST /api/tests/<id>/prestudy/known`, and `marked_known_sense_ids` honoured by the evidence route and `complete_session`.

**Acceptance Criteria:**
- [x] Only the test's own senses are written; at most 200 per call; 400 on a missing or empty list; 404 on an unknown test
- [x] `saved: false` when the write fails
- [x] Marked senses get no word evidence, exercise attempts, next-day review, generation request or intro-drill admission
- [x] The session record keeps `marked_known_senses`, and is still written when the column does not exist

**Files to Create / Modify:**
- `services/vocabulary/knowledge_service.py`, `services/prestudy.py`, `routes/tests/prestudy.py`, `tests/test_prestudy_known.py`

---

## TASK-1310: Prestudy page — mark known in the preview and the prime

**Status:** [x] Done 2026-12-04
**Feature:** test-prestudy
**Type:** feature
**Complexity:** M (3-8h)
**Depends On:** TASK-1309

**Acceptance Criteria:**
- [x] Popover button, Undo before the send, tag after it; no button on a word already at 0.9, in follow-up mode, or on a word that is both known and added
- [x] Dock button on main-prime items; the word's unanswered items leave the queue and it leaves `words_quizzed`
- [x] Marks flush when the preview is left, at once in the prime, on `pagehide` with keepalive; failures stay pending
- [x] Plan mode and unknown-share snapshot do not move; four locale files carry the new keys

**Files to Create / Modify:**
- `static/js/prestudy/prestudy.js`, `templates/test_prestudy.html`, `static/i18n/{en,es,ja,zh}.json`

---

## TASK-1311: Tests

**Status:** [x] Done 2026-12-04
**Feature:** test-prestudy
**Type:** test
**Complexity:** S (1-3h)
**Depends On:** TASK-1310

**Acceptance Criteria:**
- [x] `tests/test_prestudy_known.py` (19) and `tests/unit/prestudy-known.test.js` (10); existing prestudy, i18n and migration-lint suites still pass; full vitest 1,683 passed
- [ ] Browser walk-through of preview and prime (`tests/e2e/redesign`) not extended; not run here (no browser stack in this session)
