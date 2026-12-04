---
title: "Prestudy: mark a word known — Task Breakdown"
feature: test-prestudy
prose_page: ../features/test-prestudy.md
tech_page: ../features/test-prestudy.tech.md
total_tasks: 4
done: 3
last_updated: 2026-12-04
---

# Prestudy: mark a word known — Task Breakdown

Decision: [[decisions/ADR-078-prestudy-self-reported-known-words]]. Owner request 2026-12-04. Built on branch
`claude/lucid-babbage-uk550g`; nothing deployed, the migration is **not applied**.

---

## TASK-1308: Migration — self-report evidence kind

**Status:** [?] Done in the repo, awaiting live apply (owner applies migrations)
**Feature:** test-prestudy
**Type:** infra
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
`user_vocabulary_knowledge.self_report_known`, `prestudy_sessions.marked_known_senses`, and the service-role-only RPC
`update_vocabulary_from_self_report_batch(uuid, smallint, jsonb)`.

**Acceptance Criteria:**
- [x] File and rollback written, in the security-lint shape (`SET search_path`, REVOKE from PUBLIC/anon/authenticated, GRANT service_role)
- [ ] Applied to the live database; `tests/sql/check_function_acls.sql` returns nothing
- [ ] Live probe: a mark on a word at 0.2 gives 0.90 / `known`; a second mark on a word at 0.97 leaves 0.97; `word_test_correct` unchanged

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
