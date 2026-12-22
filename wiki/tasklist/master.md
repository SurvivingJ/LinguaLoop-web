---
title: Master Task List
last_updated: 2026-12-22
---

# Master Task List

This file lists **only incomplete work** (Not Started / Blocked). Completed tasks are not
enumerated here — see the archived per-feature tasklists in `wiki/tasklist/archive/` for full
history, per-task Acceptance Criteria, Files, and Verification steps.

This version supersedes the previous `master.md`, which had drifted: a 2026-07-13 codebase +
live-Supabase audit found the **Practice Engine Merger** and **Study Plans** features were almost
entirely shipped (committed 2026-05-21) but their task checkboxes were never flipped, and one
Dual Translation migration (TASK-609) was live but unmarked. See "Recently confirmed complete"
below.

## Summary

| Status | Rows in this file | All task files (union, file status wins) |
|--------|-------------------|------------------------------------------|
| Not Started | 91 | 107 |
| In Progress (`[~]`) | 25 | 32 |
| Blocked / Deferred / Awaiting decision (`[?]`; includes "Done (repo), awaiting live apply") | 86 | 85 |
| Won't Do (obsolete) | 3 | 4 |
| Superseded | 3 | 3 |
| Done | 274 | 426 |
| **Total distinct task ids** | **483** | **658** |

*2026-12-22 (Welcome flow migration applied live):* TASK-1361 `[?]` → Done (`[?]` −1, Done +1). The code is not deployed.

*2026-12-22 (Welcome flow, built in the repo):* TASK-1362 Done; 1361, 1363, 1364, 1365 `[?]` (awaiting the live migration and deploy, TASK-1367); 1366 `[~]` (native speaker). Not Started −6, `[~]` +1, `[?]` +4, Done +1.

*2026-12-22 (Welcome flow, specified):* seven new ids in [[tasklist/welcome-flow.tasks]] ([[decisions/ADR-087-stated-level-orders-placement-opening]]): TASK-1361–1367, all Not Started (+7).

*2026-12-22 (My vocabulary: applied live):* the two database changes and the exam-list upload are live (owner approved); TASK-1053 is Done: `[?]` −1, Done +1. The page is not deployed.

*2026-12-22 (My vocabulary: page fixed and goal path built):* TASK-1049, 1050 Not Started → In Progress; TASK-1052, 1072 `[?]` → In Progress ([[features/knowledge-report.tech]] §18): Not Started −2, In Progress +4, `[?]` −2. Two live writes and one upload await the owner.

*2026-12-19 (ADR-061 migration applied live):* TASK-1353 and TASK-1206 are Done, so Awaiting 88→86 (87→85) and Done 269→271 (421→423); total unchanged. A duplicate TASK-1207 row (the old "Decide ADR-062" one, left beside the Done row by a merge) was removed without recomputing the other counts.

*2026-12-19 (Ink and Lacquer redesign, proposed):* seven new ids in [[tasklist/ink-and-lacquer.tasks]] ([[decisions/ADR-081-ink-and-lacquer-redesign]]): TASK-1339 **Done in the repo** (+1 Done; PR open, not deployed); TASK-1340–1344 Not Started (+5); TASK-1345 (real phones) `[?]` (+1).

*2026-12-18 (Shadowing, proposed):* ten new ids in [[tasklist/shadowing.tasks]] ([[decisions/ADR-080-shadowing-energy-vad-and-sentence-clips]]): TASK-1329–1333 **Done in the repo** (+5 Done; not deployed, migration not applied); TASK-1334, 1335, 1337, 1338 Not Started (+4); TASK-1336 (real phones) `[?]` (+1).

*2026-12-13 (review item 16):* TASK-1201 (the nine November migrations) and TASK-1211 (FSRS review day, group 10) confirmed live by their post-checks and marked Done: Not Started 87→86 (union 103→102), Awaiting 80→79 (79→78), Done 260→262 (412→414).

*2026-12-04 (DT: lock-in drill after Show answer, proposed):* twelve new ids in [[tasklist/dt-answer-lockin-drill.tasks]] ([[decisions/ADR-079-dt-show-answer-lock-in-drill]]): TASK-1317–1326 **Done in the repo 2026-12-04** (+10 Done; the code is not deployed), TASK-1328 (apply the migration) was **applied and verified live 2026-12-05** (+1 Done); TASK-1327 (real phone / IME try-out) is `[?]` (+1).

*2026-12-04 (prestudy: mark a word known):* four new ids in [[tasklist/prestudy-known-words.tasks]] ([[decisions/ADR-078-prestudy-self-reported-known-words]]): TASK-1309, 1310 and 1311 Done (Done +3), TASK-1308 (the migration) was Awaiting live apply and is now Done too (applied 2026-12-04): net Done +4, Awaiting 0; total +4.

*2026-12-02 (DT: past-mistake review is a re-translation):* two new ids in [[tasklist/dt-review-retranslate.tasks]]: TASK-1307 (the review re-translation, [[decisions/ADR-076-dt-review-is-a-retranslation]]) is **Done** in the repo; TASK-1306 (leave sentences identical to the reference out of the grader request, [[decisions/ADR-077-dt-grader-skips-exact-match-sentences]]) was built and then **withdrawn** the same day, so it is Won't Do and not in the code. Nothing is incomplete, so no row joins this file; in the union Done +1, Won't Do +1 and two new ids (612). Not deployed.

*2026-12-01 (planner: flashcards and translation reach the queue):* eight new ids, TASK-1298–1305 ([[tasklist/planner-surface-fixes.tasks]]). The owner said yes to the real-data run, the live apply and the tests' cap (TASK-1299 applied and verified by body hash; 1300 and 1304 Done), decided ADR-075 (TASK-1302 Done), then approved the wiring: TASK-1303 is **Done** (both migrations applied and verified; the owner still has to deploy the Python). TASK-1305 is new and `[?]`: the nightly `refresh_practice_time_estimates()` cannot run (a `round(double precision, int)` type error) and fixing it changes test minutes, so it waits for a decision. Counts: in this file In Progress −1 and `[?]` +1 (row 1303 left the list, row 1305 joined it: 437 rows, checked by counting the ids listed); in the union In Progress −1, `[?]` +1, Done +1 and one new id (610).

*2026-11-29 (second merge of main, PR #49):* both sides' rows kept. Not Started is main's 88/104 plus this branch's +2 (90/106); the other rows are this branch's (main did not change them); the total adds main's five new ids to this branch's 431/597. This branch's ids were renumbered again, TASK-1276–1290 → TASK-1283–1297 and ADR-069/068 → ADR-069/070, because main took TASK-1276–1275, ADR-069 and ADR-070.

*2026-11-28 (idiom full tier):* TASK-1297 Awaiting → Done (Awaiting −1, Done +1).

*2026-11-28 (tracking migration applied):* TASK-1259 `[?]` awaiting live apply → Done (Awaiting −1, Done +1).

*2026-11-28 (idiom trainer):* new TASK-1294 and TASK-1295 Done, TASK-1296 and TASK-1297 Awaiting (Done +2, Awaiting +2, 4 ids).

*2026-11-28 (more drills for Japanese and Chinese):* new TASK-1291 Done, TASK-1292 Done, TASK-1293 Awaiting (Done +2, Awaiting +1, 3 ids).

*2026-11-28 (shared grammar-drill tracking):* TASK-1280 Awaiting → Superseded (its table was withdrawn); new TASK-1289 Done and TASK-1290 Not Started (Awaiting −1, Superseded +1, Done +1, Not Started +1, 2 ids).

*2026-11-28 (merge of main into the particle-drill branch):* both sides' rows kept; the summary is main's (83/99, 18/25, 73/72, 230/374, 409/575) plus this branch's changes (Not Started +1, Awaiting +5, Done +7, 13 ids). This branch's ids were renumbered TASK-1276–1246 → TASK-1276–1281 and its ADR-069 → ADR-069, because main took those numbers.

*2026-11-27 (grammar drill):* added TASK-1285 to TASK-1288 by arithmetic on the table above (Done +3, Awaiting +1); no other row changed.

*2026-11-27 (particle drill):* added TASK-1276 to TASK-1284 by arithmetic on the table above (Done +4, Not Started +1, Awaiting +4); no other row changed.

*2026-11-27 (merge of main into the grammar-drills branch):* both sides' rows kept; the summary above is the pre-merge base (71/87, 18/25, 59/58, 221/365, 374/540) plus both sides' changes (grammar drills: +4, +6, +5; main: +8, +8, +4). The grammar-drill ids were renumbered from TASK-1234–1248 to TASK-1254–1268 because main had taken TASK-1234–1253. Added by hand, not recounted with the checker.

*2026-11-27 (grammar-drill tracking built, TASK-1259):* TASK-1259 Not Started → `[?]` Done (repo), awaiting live apply (owner decision "Do daily with the current space limit raised to 480mb", [[decisions/ADR-066-grammar-drill-daily-tracking]]; the database stop line is now 480 MB). Both columns moved by one: Not Started 76 → 75 (92 → 91), Blocked/awaiting 64 → 65 (63 → 64). No new task id. Counts adjusted by hand from the previous line, not re-run with the checker.

*2026-11-27 (NEW — Chinese Grammar Drills, TASK-1254–1268):* 15 new ids, each with a row here and a block in [[tasklist/grammar-drills.tasks]]: 5 Done (repo, not deployed), 5 Not Started, 5 `[?]` awaiting an owner decision. Both columns moved by the same amounts (Not Started +5, Blocked/awaiting +5, Done +5, total +15), added by hand to the counts above; the checker (`check_wiki.py`) is not in this repository and was not run. The TASK-1034–1043 collision is untouched.


*2026-11-27 (placement entry points):* TASK-1085 Blocked (PQ7) → Done (PQ7 answered; all four entry points built).
*2026-11-27 (llm_calls archive):* added TASK-1253; then Not Started → Done (repo), awaiting deploy (weekly job; counted under Blocked / awaiting).

*2026-11-27 (word-option batches):* TASK-1247 awaiting → Done, TASK-1248 Not Started → Done; added TASK-1252 (awaiting the owner).

*2026-11-27 (word-option explanations):* TASK-1242 Not Started → Done (repo), awaiting deploy (counted under Blocked / awaiting); added TASK-1247 (awaiting the owner) and TASK-1248–1251 (Not Started).

*2026-11-27:* TASK-1244 In Progress → Done (5,936 Japanese explanation files written, 17,218 items, $53.10); TASK-1244–1246 had been added the same day (1245 awaiting the owner, 1246 Not Started).

*2026-11-26 (fixes: definition language, session speed, spot-the-error explanations):* added
TASK-1234–1243 ([[tasklist/fixes-2026-11-26.tasks]]): 1234–1236 Done (repo), awaiting deploy, and 1237/1239
awaiting the owner (counted under Blocked / awaiting); 1238, 1240–1243 Not Started.

*2026-11-25 (after merging main, PR #44, into the JLPT seeding branch):* kept main's checker-based table and moved
the one status this branch changed: TASK-1058 Not Started → Done (repo), awaiting deploy (counted under Blocked /
awaiting live apply). TASK-1088 stays In Progress. Wiki conflicts were only in this file and [[log]]; both sides kept.

*2026-11-23 (after merging main, PR #43 zh/ja content seeding):* summary recounted with the checker (`check_wiki.py`), not picked from either side. **TASK id collision, not renumbered (owner to decide):** TASK-1034 to TASK-1043 are defined twice: by [[tasklist/knowledge-report.tasks]] (this branch, mostly Done) and by [[tasklist/zh-ja-content-seeding.tasks]] (main, 8 Not Started, 2 awaiting decision). The checker counts each id once: in the left-hand column it took the zh-ja rows' status for those ten ids (hence Not Started 64 to 72, Blocked 56 to 58, Done 231 to 221 with no task actually changing), and in the right-hand column the knowledge-report files' status (unchanged). Counted by row instead, the zh-ja tasks add 8 Not Started and 2 awaiting decision on top of the previous 64 / 56, and the knowledge-report Done count stays 231.

*Recount 2026-11-23 (replaces the earlier stated counts of 78 / 17 / 59 / 5 / 305, which had drifted).* Method: the wiki checker (`check_wiki.py`) parsed every `| TASK-nnn |` table row in this file (374 distinct ids; duplicate rows of the same id counted once) and every `## TASK-nnn:` block in the 35 task files under `wiki/tasklist/` and `wiki/tasklist/archive/`, and mapped each status marker (`[ ]`, `[~]`, `[x]`, `[?]`, "Done", "Won't Do", "Superseded") to the buckets above; the right-hand column takes the task file's status where file and master disagree. The right-hand total includes 166 ids that exist only in task files (older archived work not given a master row, of which 25 are open: TASK-101 to 112, 609, 723 and 783 to 794, left as they are). 14 file-versus-master status disagreements remain in the archived lists (TASK-517 to 534 in `archive/exercise-generation-v2.tasks.md` and TASK-612 in `archive/dual-translation.tasks.md`): the truth is not checkable without the old live state and they were not changed. TASK-1200 to 1233 (34 rows, 10 of them `[?]`) were added by [[tasklist/review-2026-11-22.tasks]].

*2026-11-23 (DT grader defaults reverted):* summary recounted with the checker: TASK-1202 Done (Blocked 57 to 56, Done 230 to 231; file union Blocked 58 to 57, Done 364 to 365). Not Started 64 (88), In Progress 18 (25) unchanged.

*2026-11-23 (after merging the Sydney review-day, unused-routes and scripts `--apply` branches):* summary recounted again from the task rows with the checker (`check_wiki.py`): Not Started 64 (file union 88), In Progress 18 (25), Blocked/awaiting 57 (58), Won't Do 3, Superseded 2, Done 230 (364); 374 distinct row ids, 540 in the union. Changes against the count below: TASK-1221 Done (Blocked 58 to 57, Done 229 to 230) and TASK-1218 In Progress, convention and skill text done (Not Started 65 to 64, In Progress 17 to 18). TASK-1211 stays awaiting live apply; its review zone is now `Australia/Sydney` (see [[evaluations/codebase-review-2026-11-22]]).

*2026-11-23 (after merging the three owner-decision branches):* summary recounted from the task rows with the checker, not summed from the branch deltas: Not Started 65 (file union 89), In Progress 17 (24), Blocked/awaiting 58 (59), Done 229 (363). TASK-1210 and TASK-1227 Done, TASK-1211 awaiting live apply.

*2026-11-23 (TASK-1227 Done):* the owner decided to remove Mystery and Listening Lab; the last code references, the `UNPLANNED_TEST_TYPES` constant and its guard tests were removed by hand (82a80de not cherry-picked); nothing remained live, so no migration. Counts: Blocked/awaiting 59→58 (file union 60→59), Done 227→228 (361→362).

*2026-11-23 (TASK-1211, owner decision "AEST midnight"):* FSRS dates moved to one app-wide review day (midnight AEST, `Australia/Brisbane`) instead of per-learner local days (not pursued). Python done; `migrations/fsrs_review_day_aest.sql` (PENDING group 10) awaits live apply together with the deploy. Counts: Not Started 66→65, Blocked/awaiting 59→60 (task files: 90→89, 60→61).

*2026-11-23 (feature switches removed):* owner: "Just make it so the code uses it, don't have env vars to switch". `PLACEMENT_ENABLED_LANGS` and `KNOWLEDGE_REPORT_ENABLED` removed; placement always on for zh/en/ja, report always on. TASK-1058 Done (repo); TASK-1088 in progress (deploy + owner checks). Counts: Not Started 78→77, Done 305→306.

*2026-11-23 (placement gates pass after owner decisions):* PQ23 → words with no buildable reading item are asked meaning-only (`calibration_responses.reading_exempt`, applied live); OQ29 → zh pool refreshed now (TASK-1063 Done; zh/zh frame 12,711). Gates: zh (1,2)/(1,3) PASS 99.4%, ja (3,2)/(3,3) PASS, ja (3,1) fails by two band-1 words, en PASS. Live smoke test passed on the test account. Counts: Blocked/awaiting 60→59, Done 304→305.

*2026-11-22 (Knowledge Report + Vocabulary placement migrations APPLIED LIVE):* all 12 migrations applied in runbook order (1.3 in four parts by the agent; 1.3 part 4 – 2.2 pasted by the owner in the SQL editor). All 46 functions identical to the verified local copy (ignoring the editor's CRLF; two zh helpers hold the tone marks as characters rather than `\uXXXX` regex escapes, same results on 20,000 readings). Security checks clean for every new object. TASK-1034, 1036, 1044, 1074, 1076, 1079, 1092 Done; TASK-1077 Done after the live smoke test (all five pairs pass; In Progress 18→17, Done 303→304); TASK-1081 (intro-drill check after deploy) in progress; TASK-1075 data steps remain. Counts: In Progress 16→18, Blocked/awaiting 69→60, Done 296→303.

*2026-11-19 (Knowledge Report + Vocabulary placement BUILT, nothing applied live):* re-review after main's exercise cut-over: every cited code location still holds, frames unchanged (3:2 = 3,175, 1:2 = 3,623, 2:2 = 3,754), database 358 MB so the size gate (report OQ13, placement PQ15) no longer binds. Built on `claude/beautiful-planck-0fftk4` (orchestrator + 5 parallel workers): report TASK-1035, 1037–1043 Done (repo); TASK-1034, 1036, 1044 awaiting live apply; placement TASK-1078, 1080, 1082, 1084, 1087 Done (repo); TASK-1074, 1075 (code), 1076, 1077, 1079, 1081, 1092 awaiting live apply; TASK-1088 in progress (owner launch steps). All migrations applied in order to one local PostgreSQL 16 copy of the live schema with real pool data: SQL suites 13 + 5 + 94 checks green; the placement service driven end to end against the real SQL. Full suite 6,242 passed (1 pre-existing order-dependent failure), vitest 838 passed. New TASK-1096 (heteronym seed). Apply order and launch steps: [[tasklist/report-and-placement-apply-runbook]]. Counts: Not Started 101→78, In Progress 15→16, Blocked/awaiting 59→69, Done 283→296.

*2026-11-19 (main merged into the Knowledge Report / placement branch):* main's exercise-content cut-over (TASK-1026–1031) merged into `claude/beautiful-planck-0fftk4`. Counts = merge base (52 / 16 / 30 / 2 / 277) + this branch's changes (+54 / 0 / +29 / +2 / +1: billing, Knowledge Report, placement) + main's changes (−5 / −1 / 0 / +1 / +5).

*2026-11-22 (NEW — zh/ja Content Seeding, TASK-1034–1043):* staged fat-seed exercise assets (ja 3,298 senses, zh 15,624 senses) and 573 staged topics, none applied. Applying everything would take the database from 362 MB to ~690–740 MB, over the 500 MB Free cap, so TASK-1034 (owner: Pro, a Free-plan subset, or `word_assets` to Storage) and TASK-1042 (owner: fix the level_6 defect before render or not) gate the pilot (TASK-1037). TASK-1036 (REST applier) and TASK-1041 (topic import) do not wait on them. Draft for owner review. Counts: Not Started 47→55, Awaiting decision 30→32. See [[tasklist/zh-ja-content-seeding.tasks]].

*2026-11-19 (Exercise Content in Storage — TRANSITION CODE REMOVED, TASK-1031):*
- No read/write modes, no DB fallback, no shadow comparer and no `EXERCISE_CONTENT_SOURCE` / `_WRITE` / `_DB_FALLBACK` / `_SHADOW_SAMPLE` flags: content is read only from the files and written file first. Production behaviour unchanged (it already ran Storage reads and dual writes).
- `scripts/backfill_exercise_content.py` and `scripts/sql/check_jumbled_and_definition_match.sql` deleted; the sweep keeps its keyset-paging fallback.
- 7 superseded migration files archived (rows in `migrations/archive/README.md`); `exercise_content_drop_column.sql` is canonical for the commit and session RPCs.
- Offline suite: only the environment-baseline failures. See [[decisions/ADR-049-exercise-content-in-storage]] "Transition code removed".
- Counts: Not Started 48→47, Done 281→282.

*2026-11-19 (Exercise Content in Storage — CUT-OVER DONE, TASK-1026–1030):*
- `exercises.content` is dropped and exercise content is served only from the private Storage bucket `exercise-content`. The defaults are Storage reads and dual writes (PR #39), with a GET retry and a 60 s keepalive (PR #40).
- Database 523 MB (2026-11-17) → **342 MB**; `exercises` 200 → 72 MB.
- The shadow week (TASK-1028) and the archive-all copy were skipped by owner decision; a clean full verify and checks against real sessions stood in for them.
- Next: TASK-1031, removing the transition code. Counts: Not Started 52→48, In Progress 16→15, Won't Do 2→3, Done 277→281.

*2026-11-18 (Vocabulary placement: owner answers PQ2, PQ3, PQ5, PQ10):* zh tones scored with wrong tone combinations built only from syllable+tone pairs that exist ([[decisions/ADR-060-zh-placement-scores-tones]], proposed); evidence rules approved ([[decisions/ADR-059-placement-evidence-kind]] accepted); no exam-level output for now; about 60 questions for zh/ja. TASK-1081 and TASK-1092 unblocked (TASK-1092 rewritten as the zh tone-variant task, a zh launch item); TASK-1090 parked. Counts: Not Started 104→106, Blocked 61→59.

*2026-11-18 (Vocabulary placement specced, no code changed):* research workflow (literature, products, code and data audit, simulation → draft → 2 challengers → synthesis) → [[features/vocab-placement]], [[features/vocab-placement.tech]], ADR-057–059 (proposed), [[evaluations/vocab-placement-research-2026-11-18]], [[tasklist/vocab-placement.tasks]] TASK-1074–1095 (22: 13 Not Started, 9 Blocked [?]). TASK-1073 done. TASK-1063 now depends on TASK-1074. Counts: Not Started 91→104, In Progress 17→16, Blocked 52→61, Done 277→278.

*2026-11-18 (Knowledge Report: goal-path layout preferred, placement test proposed):* TASK-1072 (goal-path layout, [?] OQ35/OQ36) and TASK-1073 (vocabulary placement test research and design, [?] OQ37) added. Counts: Blocked 51→53.

*2026-11-17 (Knowledge Report specced, no code changed):* agent swarm (5 research, design, 2 challengers, synthesis) → [[features/knowledge-report]], [[features/knowledge-report.tech]], ADR-051–056 (proposed), [[tasklist/knowledge-report.tasks]] TASK-1034–1071 (38: 22 Not Started, 16 Blocked [?]). Billing TASK-993 superseded (pointer kept); billing TASK-980/997 cross-referenced to TASK-1038/TASK-1059. IDs start after main's ADR-050 / TASK-1033. Counts: Not Started 69→91, Blocked 36→51 (+16, −TASK-993).

*2026-11-17 (billing branch merged into this branch):* `claude/tender-dirac-v603du` (billing plan, TASK-976–1000 in [[tasklist/billing.tasks]], [[decisions/ADR-047-credits-and-subscription-model]]) merged; its counts added (Not Started +17, Blocked +6, Won't Do +2). **ID clash, not renumbered here:** billing's TASK-976–1000 reuse ids already used by [[tasklist/mobile-redesign.tasks]] (976–988, 1007) and [[tasklist/fixes-2026-11-16.tasks]] (989–1006), and its ADR-047 reuses [[decisions/ADR-047-basic-word-knowledge-prior]]'s number. In this file the billing table is the one under "Billing, Credits and Plans"; read a billing id as `billing/TASK-nnn`.

*2026-11-17 (Exercise Content in Storage Phase 1 built and integrated, TASK-1008–1025):* the six work-package branches (a store, b writers, c SQL, d1 session readers, d2 prestudy + route readers, e backfill + sweep) were merged into `claude/dreamy-brahmagupta-40a4gq` without conflicts; TASK-1025 aligned `FakeContentDB` with the commit SQL, added `tests/test_exercise_content_integration.py` (scenarios 1–8 in db/db, shadow/dual, storage/dual) and checked that `db` mode issues exactly the pre-ADR calls. Prestudy now loads exercise content only for the words it drills, with an on-demand endpoint for words the learner adds (owner decision). Migrations are written, **not applied**; flags stay `db`. Offline suite: same 48 environmental failures + 1 collection error as the foundation commit. Next: operator tasks TASK-1026–1030. Counts: Not Started 55→37, Done 250→268. See [[tasklist/exercise-content-storage.tasks]], [[decisions/ADR-049-exercise-content-in-storage]] "Implementation status".

*2026-11-17 (NEW — Exercise Content in Storage, ADR-049, TASK-1008–1031):* exercise `content` (119 MB of a 470 MB database on the 500 MB Free cap) moves to one immutable JSON file per sense in the private Storage bucket `exercise-content`. Phase 0 (architect) done: reader/writer inventory (ADR-049 Appendix A), design and contracts. 24 tasks added, all Not Started: package a store (1008–1011; 1008 lands first), b writers (1012–1015), c migrations (1016–1018), d readers (1019–1022), e backfill + sweep (1023–1024), integration (1025); TASK-1026–1030 are operator steps (live DB, deploy, flags, measurement) and not for agents; TASK-1031 post-cut-over clean-up. Two owner questions in the ADR (prestudy fan-out, semdisc leftovers), neither blocking. Counts: Not Started 31→55. See [[tasklist/exercise-content-storage.tasks]].

*2026-11-17 (sentence references, branch claude/happy-sagan-wkcpgs merged with main):* TASK-908 Not Started → In Progress (English references for every Japanese and Chinese test live; English → Chinese deferred). New TASK-1032 Won't Do (English glosses in Chinese transcripts are intended) and TASK-1033 Done (`faithful_reviews` column, `dt_next_inputs` `ag`, `build_daily_session_dt_agreed.sql` applied live; Python deploy pending): two agreeing reviews override the tightness floor ([[decisions/ADR-050-reviewer-agreement-overrides-tightness-floor]]). This branch's own `/next` rewrite (filed as TASK-976 before the merge, an id main had already used) was dropped in favour of main's `_choose_next`. Counts (after main's exercise-content tasks): Not Started 53→52, In Progress 15→16, Done (repo)/awaiting 29→30, Won't Do 1→2. Renumbered at the second merge with main (exercise content took ADR-049 / TASK-1008–1031): ADR-050, TASK-1032, TASK-1033. See [[tasklist/test-sentence-references.tasks]].

*2026-11-17 (dual translation, measure-word drill, basic-word mastery, session/pinyin integrated):* TASK-989, 990, 993, 994, 997, 998, 999 Done (each verified on the real app at 393x659; four reviewed migrations applied live by the reviewers — `dt_next_inputs`, `task998_classifier_drill_levels`, `task998_classifier_cloze_sentences_fill`, `task994_vocab_frequency_fill`). TASK-991 Not Started → Blocked (owner: no row on skip, overlap; parts a and c done in repo). TASK-1000 Not Started → In Progress. New: TASK-1001 (DT owner decisions), 1002 (measure-word decisions and content gaps), 1004 (ADR-047 proposals) Blocked; TASK-1003 (slow error-card materialisation on `/next`), 1005 (last numbered-pinyin surfaces), 1006 (DT UX gaps) Not Started. ADR-047 filed as proposed. Counts: Not Started 47→46, In Progress 13→14, Blocked 35→34, Done 252→259.

*2026-11-16 (dual translation, prestudy and pinyin fixes integrated):* new breakdown [[tasklist/fixes-2026-11-16.tasks]] (TASK-989–1000) for what the three fixes left open. Not Started: TASK-991, 992, 993, 995, 999, 1000. Blocked / awaiting decision: TASK-989 (owner: "all done" vs re-serve), 990 (LIVE-DB migration), 994 (content write), 996 (data write), 997 (owner: product choice), 998 (LIVE-DB migration). Counts: Not Started 41→47, Blocked 29→35.

*2026-11-16 (i18n gaps filled):* TASK-985 Done. `es.json` gained the 57 keys it lacked (the `dt_repair.*` family plus `session.dt_repair_heading` / `_none`); 17 keys used in code but present in no locale (`session.speed_*`, `dual_translation.target_*`) added to all four. The four locale files now have identical key sets (1175). Counts: Not Started 42→41, Done 251→252.

*2026-11-16 (mobile redesign built — app shell and design system, ADR-048):* new breakdown [[tasklist/mobile-redesign.tasks]] (TASK-976–988 and TASK-1007) for every open issue and unverified item the redesign engineers reported. TASK-987 Done (i18n merge, Me page links, hard-coded colours — closed during integration, verified in the tree). TASK-982 (Playwright E2E, needs credentials) and TASK-988 (commit, review, deploy — owner) Blocked. The other 11 Not Started. Counts: Not Started 31→42, Blocked 27→29, Done 250→251.

*2026-11-17 (billing plan filed, no code changed):* TASK-976–1000 added for Core/Pro plans, PAYG credits and the tutor step — 17 Not Started, 8 Blocked ([?]: D4 provider, D17 age policy, launch-scope questions for the knowledge report and custom tests, trainer cap, tutor spec). Counts: Not Started 31→48, Blocked 27→35. See [[tasklist/billing.tasks]].

*2026-11-14 (DT guided self-repair built + integrated, WP-INT):* TASK-952–965 Done (WP-BE + WP-FE), TASK-968 and TASK-969 Done (WP-INT: contract test against the real routes, nine frontend/backend mismatches fixed, real-app browser run over an in-memory DB). TASK-966 (apply `dt_guided_self_repair.sql`, owner decision) and TASK-967 (authenticated E2E on a staging DB) Blocked. New: TASK-971 Not Started (real devices / Safari / screen reader / IME), TASK-972 / TASK-973 / TASK-974 Blocked (native review, re-check evaluation, deploy). TASK-939 and TASK-940 superseded by that breakdown. No task id is duplicated (TASK-970 is dt-taxonomy-v6 only). Counts: Not Started 30→31, Blocked 24→27 (+966, 967, 972, 973, 974; −939, 940), Done 234→250. See [[tasklist/dt-guided-self-repair.tasks]].

*2026-11-14 (DT taxonomy v6 cutover + grading-assets migration applied):* TASK-853 Done (ADR-031 accepted by owner decision with the TASK-850 gate still NO-GO): v6 columns (no snapshot tables), v6 seed, deletion of all DT learner history (developer's test data) and v6 activation applied in production, then `dt_grading_assets.sql` (TASK-935, now In Progress: post-deploy checks remain). History was deleted rather than rewritten, so TASK-852's script is not needed and TASK-854's snapshot retirement is moot. `DT_TAXONOMY_COLUMNS` now defaults on. Still owed by the owner: restart all web workers, deploy. TASK-970 added (taxonomy business-rule page rewrite, Not Started). Counts: Not Started 30→30 (+TASK-970, −TASK-935), In Progress 12→13, Blocked 25→24, Done 233→234. See [[tasklist/dt-taxonomy-v6.tasks]] TASK-853.

*2026-11-14 (DT single-call grader revised and turned on by default):* owner review of the first build led to prompt v2 (five dimensions scored, model confidence and source, the model's L1 explanation shown, quote-based span location, exhaustive type list) and to `DT_SINGLE_CALL_GRADER` / `DT_GRADING_ASSET_COLUMNS` defaulting to on. Taxonomy v6 is live, so the grader goes live on deploy. TASK-937 Blocked → In Progress (repo done, deploy and live checks remain); TASK-936 stays Blocked on a new owner decision (the shadow run was skipped); TASK-935 unchanged (migration final, not applied; now seven columns). Counts: In Progress 11→12, Blocked 26→25.

*2026-11-14 (DT single-call grader built, flag off):* [[decisions/ADR-044-dt-single-call-generative-grader]] accepted and built behind `DT_SINGLE_CALL_GRADER` (default off); `migrations/dt_grading_assets.sql` written, not applied. Seven rollout tasks added (TASK-935–941, [[tasklist/dt-single-call-grader.tasks]]): 2 not started, 5 blocked on open decisions. Counts: Not Started 28→30, Blocked 21→26.

*2026-11-11 (Merges + consolidation live):* TASK-930 (study-session 14 → 6 DB calls, −58% median) and TASK-932 (49 merged policies on 22 tables) applied live by the developer and verified. Counts: In Progress 12→11, awaiting live apply 22→21, Done 231→233.

*2026-11-11 (Security applied):* developer applied TASK-875, 880, 882 by hand; verified live. Catalog check also found TASK-876, 877, 879 applied on 2026-10-14 (wiki had them unapplied). TASK-932 unblocked, rollback captured in `migrations/rls_consolidate_permissive_policies_rollback.sql`. Counts: awaiting live apply 28→22, Done 225→231.

*2026-11-11 (Latency, third pass):* TASK-933 Done (vendored Bootstrap/Font Awesome/Bootstrap Icons, non-blocking Latin fonts, CJK fonts lazily per language; first paint −58 to −62%, [[evaluations/first-paint-2026-11-11]]); TASK-934 added (pre-existing CLS, needs a layout decision); TASK-930 option B built (study-session 14→11 calls, 6 after `migrations/latency_2026_11_session_merges.sql`); TASK-932 migration written, blocked behind the security-hardening policy drops. Counts: Not Started 30→28, In Progress 11→12, awaiting/blocked 27→28, Done 224→225.

*2026-11-11 (Latency, second pass):* migration applied live by the developer and verified; TASK-925, 928, 929 Done after the before/after measurement and a 16/16 browser walkthrough ([[evaluations/latency-2026-11-11]]). Counts: In Progress 13→11, awaiting live apply 28→27, Done 221→224.

*2026-11-11 (NEW — Latency, TASK-925–933):* latency audit + fixes ([[evaluations/latency-2026-11-11]], [[decisions/ADR-042-request-scoped-caching-and-static-asset-caching]]). TASK-926–927 Done (per-request plan-row / new-word-state cache, cached `dim_test_types`); TASK-928–929 Done in repo, after-measurement + browser walkthrough pending; TASK-925 (tz lookup + advisor fixes) written, awaiting live apply (Supabase confirmation timed out unanswered); TASK-930–933 Not Started follow-ups. Gunicorn concurrency deliberately unchanged (developer: hobby-tier Railway). Counts: Not Started 26→30, In Progress 11→13, awaiting live apply 27→28, Done 219→221.

*2026-11-10 (second pass):* New-Word Drill fully done — TASK-919, 921 Done; TASK-922–924 added and Done: Practice attempts now move the ladder ([[decisions/ADR-041-practice-moves-the-ladder]] — no word had left ring 1 since Vocab Dojo was retired), gate/stress batteries in the Practice player, atomic drill commits, spacers, shared counting. Counts: Not Started 27→26, In Progress 12→11.

*2026-11-10 (New-Word Drill built):* TASK-912–918 and 920 Done (migration applied live, browser walkthrough with the test account: session 1 → 2 → 3 → 4 → ring 2, prestudy admission and overload notice); TASK-919 In Progress (governor/forecast remain); TASK-921 Not Started. Counts: Not Started 36→27, In Progress 11→12.

*2026-11-09 (NEW — New-Word Drill, TASK-912–921):* every newly admitted word goes through four criterion-based intro sessions (day 0/1/2/4; 5/3/2/2 counted correct answers, +1 on a missed cold recall) that replace ladder ring 1; prestudy words enter the drill; `new_words_per_day` default 5 → 10. See [[features/new-word-drill]], [[decisions/ADR-040-criterion-based-new-word-drill]], [[tasklist/new-word-drill.tasks]]. All design questions answered 2026-11-09 (overload with notice, existing plans 5→10, full restart on ring-2 demotion). TASK-912 and TASK-920 are LIVE-DB (approval). Counts: Not Started 26→36.

*2026-10-30 (executed, repo side):* TASK-900–907 Done (repo): migrations + SQL test, audit (2 affected en tests live), segmenter, runner, two skills, upload path, and the pilot ([[evaluations/sentence-refs-pilot-2026-10-30]]: arm = sentencewise, 2,072 reviewed references assembled). TASK-908 unblocked; TASK-909–911 Done (repo; two TASK-910 gaps noted in the tasks file). LIVE-DB applies still await approval.

*2026-10-30 (NEW — Test Sentence References, TASK-900–911):* sentence-grain L1 references for every active transcript ([[decisions/ADR-037-sentence-level-l1-references]]), authored by Claude subagents through two new skills (word-asset pattern), reviewed blind with a tightness score, uploaded through the repo write path; OpenRouter stays live-grading only. Serves the Produce stage of [[features/test-prestudy]]. TASK-900 and TASK-901 are LIVE-DB (approval). TASK-908 Blocked on the pilot. See [[tasklist/test-sentence-references.tasks]]. Counts: Not Started 25→36, Blocked 27→28.

*2026-10-14 (NEW — Weekly Minutes, TASK-885–896):* the Study Plan page's "practice done" counted vocabulary practice only; tests, flashcards, dual translation and out-of-session activity credited 0 minutes, the reader used the server week, and a missing weekly row dropped credit. Fix: event-row ledger `study_time_ledger` ([[decisions/ADR-035-study-time-ledger]]), measured clamped time per kind, page shows "Studied this week: X / Y min" + breakdown, current-week backfill. TASK-885, 886 and 896 are LIVE-DB (user approval to apply). Counts: Not Started 23→35 (+12). See [[features/weekly-minutes]], [[tasklist/weekly-minutes.tasks]].

*2026-10-14 (NEW — Security Hardening, TASK-875–884):* swarm security audit findings S1–S17 (self-escalation on `users`, 32 RLS-off tables, anon-callable SECURITY DEFINER functions, open views, client-writable progress tables, answer keys before submit). Developer decisions: drop `users_admin_all`, no admin session rotation, full client write revoke on `users`, revoke `authenticated` SELECT on `vw_exercise_type_effectiveness`, in-function `auth.uid()` checks only where `authenticated` keeps EXECUTE; TASK-884 (rate limiting) Deferred as a potential future improvement. TASK-875, 876, 877, 879, 880 are LIVE-DB and require user approval to apply; TASK-882 has LIVE-DB policy/migration parts. Nothing applied. See [[features/security-hardening]], [[decisions/ADR-034-no-client-db-writes]], [[tasklist/security-hardening.tasks]]. Counts: Not Started 22→31 (+9), Blocked/Deferred 18→19 (+1).

*2026-10-14 (Security Hardening, repo side):* TASK-875/876/877/879/880/882 written and tested in the repo, awaiting live apply approval (Not Started 31→23, awaiting-apply +6; TASK-881 and TASK-883 Done, not counted; TASK-878 still Not Started, TASK-884 Deferred).

*2026-10-12 (NEW — Daily Session Modules, TASK-863–869):* learners can include/exclude daily-session modules (reading, listening, dictation, pinyin, classifier_drill, pitch_accent, flashcards, dual_translation, practice) per language. Excluded modules are dropped from Tier B with time redistributed by one common factor (flashcards fixed), filtered again in Tier C, and applied immediately via a same-day `build_daily_session` rebuild. See [[features/session-modules]], [[decisions/ADR-032-session-module-exclusion]], [[tasklist/session-modules.tasks]]. Counts: Not Started 21→28.

*2026-10-13 (c) (IMPLEMENTED, code only):* TASK-863, 864, 866–868 and 870–874 are code complete (migrations written, NOT applied live); TASK-865 is In Progress (its `build_daily_session` SQL scenarios have not been run); TASK-869 (live rollout) stays Not Started and now lists the `user_word_watchlist` / `word_upload_slot_scheduling.sql` prerequisites. Counts: Not Started 33→22, In Progress 10→11, Done 10 (not enumerated here).

*2026-10-13 (b) (FINAL DECISIONS + 2 new tasks — TASK-873, TASK-874):* new words are an Anki-style daily quota **inside** the planner (the "extra pool outside the budget", `extra_weekly_minutes` and `scale_up_to_target` are removed): Tier C fits whole new words into the in-budget practice share after due reviews, unused minutes return to tests, the remainder is an optional tail (not required, counted toward weekly targets). Review-load governor and review forecast (TASK-874); calibration writes BKT evidence and a single wrong calibration answer admits a sense to Queue A2 (TASK-873); layout Option A resolved (TASK-868); backfill 5/day accepted. TASK-864/865/866/868/869/871/872 amended; TASK-872 retitled and grown to M (tail serving). Counts: Not Started 31→33. See [[decisions/ADR-033-budget-scope-and-new-word-budget]] (Revision (b)), [[tasklist/session-budget-settings.tasks]].

*2026-10-13 (AMENDED + 3 new tasks — Session budget settings, TASK-870–872):* `practice` now means Vocabulary review only; new words are a learner-set `new_words_per_day` (first version: outside `daily_minutes`, **superseded by the (b) note above**); `budget_scope` (`tests_and_review` / `tests_only`). TASK-863/864/865/866/868/869 amended (marked "amended 2026-10-13" in title); new tasks in [[tasklist/session-budget-settings.tasks]]. See [[features/session-budget-settings]], [[decisions/ADR-033-budget-scope-and-new-word-budget]]. Counts: Not Started 28→31.

*2026-10-09 (TASK-850 re-run BLOCKED — OpenRouter credit exhausted, $89.92 of $90):* every call returned 402 and
there are no results. The invalid outputs are quarantined in `data/eval/dt_v6_gate_2026-10-09/invalid_402_credit_exhausted/`.
The re-run needs a top-up, and TASK-853 stays blocked. Counts unchanged.

*2026-10-09 (TASK-862 done — DT decode fix, local only, NOT deployed):* `_decode_error` no longer drops an error whose `category` index is invalid (qwen copies the subtype index into it, e.g. `category: 8, subtype: 8`); the category is derived from the subtype's `subtype_meta` and a WARNING logs the raw value. Undecodable subtypes still drop. Recovers the zh 2 / ja 3 gate drops. Once deployed this changes live v5 behaviour (errors previously dropped are kept). Tests: `tests/test_dt_decode_category_repair.py` 20 passed. Counts: Done 209→210.

*2026-10-08 (TASK-856 done — ADR-028 wrap-up; target not met):* reasoning-off is the cause of the Phase 2 regression. Best validated config (`LADDER_QWEN_REASONING=budget`, JA/EN 1024, ZH 2048, bundle off) costs ja $0.034 / zh $0.039 / en $0.022 per sense (~45-50% below Phase 1); <$0.01 is not reachable at non-inferior quality. Per-language budget env overrides shipped (code defaults unchanged). New: TASK-857 (flip prod, awaiting approval), 858 (arm F re-run, blocked on credit), 859 (bundle re-test), 860 (coverage variance), 861 (user applies 3 migrations). See [[decisions/ADR-028-exercise-gen-cost-under-1c]] and [[evaluations/exercise-gen-phase2-2026-10]]. Counts: Not Started 19→21, Blocked 16→18, Done 208→209.

*2026-10-08 (TASK-850 done — DT taxonomy v6 acceptance gate ran; verdict **NO-GO**):*
- **Run.** 9 paid arms (en/zh/ja × v5 control / v6 gold / v6 silver), 282 items, $2.20 harness cost
  (key delta $3.21), ~2 h. No DB writes, no migrations, no code changes.
- **Results.** EN fails subtype (.769) and overall QWK (.431 vs .695). ZH fails span F1 (.826 vs .898) and subtype
  (.789). JA fails subtype by one item (.810 vs a .814 minimum).
- **v6 behaviour.** meaning_inversion recall is ≥ .90 in every L2. All de_particle probes pass, and en/zh have 0
  warnings.
- **Causes.** The v6 gold contradicts the v6 glosses (ja keigo だ/です → register; zh 个 acceptable; en it→them
  pronoun vs word_choice). A decode bug from before v6 drops errors whose `category` index is out of range.
- **Owed.** Gold rulings, a decode fallback task and the ja exemplar swap, then a re-run. TASK-853 stays blocked.
  See [[evaluations/dt-taxonomy-v6-gate-2026-10-08]]. Counts: Not Started 20→19, Done 207→208.

*2026-10-08 (TASK-840 done — AI review (Opus) at the developer's direction 2026-10-08, not a native-speaker review):*
- **Review.** The ja string review (125 entries: 93 ok, 32 fix) is `data/eval/taxonomy_merge_2026-09-27/string_review_2026-10-07/ja_review.json`.
  All fixes were applied: 23 strings in `v6_strings.json`, 4 ja `native_name`s and 5 `prompts.py` blocks. Revised strings stay `ai_draft`.
- **Prompts.** The ja precedence block and ja variant block now match the en/zh structure: reversal-only, required,
  decision-ordered, L1 named, with per-L1 examples. ja `{co}` has no connective limb (ja connectives are `clause_linkage`).
- **Exemplar.** The live ja rubric exemplar (main-clause は/が) is not an error under the narrowed `wa_ga`. A replacement
  is proposed in ADR-031 (2026-10-08 note) for the optional rubric v7 re-slug; the SQL is not edited.
- **Unchanged.** No type judgement changed. v5 sha256 pins are unchanged. Seed regenerated, `--check` OK.
  No DB writes, no paid calls. DT selection 997 passed. Counts: Not Started 21→20, Done 206→207.

*2026-10-07 (TASK-839 done — AI review (Opus) at the developer's direction 2026-10-07, not a native-speaker review; en string review applied under TASK-838):*
- **Reviews.** AI string reviews of the en strings (88 entries, 18 fixes) and the zh strings (109 entries,
  39 fixes) are in `data/eval/taxonomy_merge_2026-09-27/string_review_2026-10-07/`. Every fix was applied;
  one zh template was modified to keep the ruling's 一律算作错误. Revised strings stay `ai_draft`.
- **Precedence.** The en and zh precedence blocks were rewritten: each placeholder is used once, the
  inversion rule is narrowed to a reversal visible only against the reference, and `{co}` has both limbs.
  Every `index (label)` reference now renders the gloss short name (`prompts._short_label`) in all 3 L2s.
- **Variant block.** In en and zh, `explanation_variant` is required, the decision order is given, and
  the learner's L1 is named: the builders take `l1_code=`, so the v6 cached prefix is per-(L1, L2). Examples
  are per-L1.
- **Empty quotes.** A v6 template that quotes an empty form now renders L1 fallback phrasing
  (`explainer.empty_form_explanation`) instead of “”.
- **zh boundary (pending user confirmation).** 跑快 → 跑得快 is `de_particle`. A new ADR-031 Open Question
  covers `separable_verb` duration scope.
- **Gold.** The developer approved `en_v6_ws_02` for v6 gold.
- **Unchanged.** v5 prompt hashes are unchanged and the seed was regenerated. Nothing applied, no DB
  writes, no paid calls.
- **Still open.** TASK-840 (ja): its AI review was blocked and is pending.
- **Tests.** DT selection 994 passed. Counts: Not Started 22→21, Done 205→206.

*2026-10-03 (exercise-gen-cost Phase 2 pairwise review failed non-inferiority):* TASK-814/815/816
moved Not Started → `[?]` Blocked — the Phase 2 blind pairwise review (bundle mode on, qwen
reasoning off) failed non-inferiority vs. Phase 1 in all three languages, but the eval couldn't
separate bundling from qwen's reasoning state (both changed vs. Phase 1 at once), so attribution
is pending a clean eval. New TASK-856 filed for that clean eval (blocked on OpenRouter credit —
account has ~$0.04 left of $80). See [[evaluations/exercise-gen-phase2-2026-10]] "Pairwise quality
(blind)" and [[tasklist/exercise-gen-cost.tasks]]. Counts: Not Started 39→36, Blocked 12→16.

*2026-10-04 (TASK-836 done — live DT data inventory):* operator-approved read-only pass against Supabase project `kpfqrjtfxmujzolwsvdq`. Live DT data is tiny: 4 `dt_submission` rows (one user/L1), 16 `dt_error_instance`, 4 `dt_error_profile_entry`, 4 `dt_card`, 5 `dt_card_review` — **all zh**; ja/en have zero rows despite 67 `dt_passage` rows across all 3 languages. Zero collisions, zero `script_choice` rows, exactly 3 subtype-bearing columns (all already covered by TASK-842), FK confdeltype confirmed NO ACTION. Full results: [[evaluations/dt-taxonomy-v6-inventory-2026-10-04]]. Counts: Not Started 36→35, Done 191→192.

*2026-10-04 (TASK-837 done — v6 builder + inactive seed, NOT applied):* `scripts/build_dt_taxonomy_v6.py` generates `migrations/dt_taxonomy_v6_seed.sql` (v6 inserted `is_active = false`, no other row touched; byte-identical on re-run, `--check` mode) from `merged_taxonomy.json` + `v5_to_merged.csv` (+ `v6_strings.json` once TASK-838 lands). `subtype_meta` = 40 v6 slugs + 20 v5 `historical_alias` entries; `legacy_aliases` = 33 v5 slugs. Seed glosses/templates are EMPTY until TASK-838 — do not activate before. Not applied to any database (applies at TASK-853). Tests: `tests/test_dual_translation_taxonomy_v6.py` (45 passed) + v5 (28 passed). Counts: Not Started 35→34, Done 192→193.

*2026-10-04 (TASK-842 done — v6 columns + snapshot tables, NOT applied):* `migrations/dt_taxonomy_v6_columns.sql` adds nullable `taxonomy_version` (dt_error_instance / dt_error_profile_entry / dt_card), `explanation_variant` (word_choice-only CHECK) and `remap_flag` CHECKs, plus 5 empty RLS-locked `dt_v5_snapshot_*` tables for TASK-852. Code side (insert whitelist, `_cached_grade` read-back, `_grade_v2` stamp) is gated on new `DT_TAXONOMY_COLUMNS` env (default OFF → behaviour unchanged) because PostgREST would reject the new columns before the migration is applied; TASK-853 runbook now sets it after applying. Tests: routes + grader cascade 108 passed. Counts: Not Started 34→33, Done 193→194.

*2026-10-04 (TASK-843 done — meaning_inversion by-effect precedence block, v6-gated):* `services/dual_translation/prompts.py` gains `_PRECEDENCE_V6` (en/zh/ja, each in its L2) + a Verifier re-type addendum, appended after the subtype list in both Detector and Verifier prompts only when the resolved subtype list contains `meaning_inversion` — i.e. only under the v6 taxonomy row the grader resolves at runtime (active or, after TASK-841, pinned). v5 prompts byte-identical (pre-change sha256 snapshot in tests). Subtypes are referenced as live `index (label)`, not bare slugs. Tests: prompts 53 passed (+15 new); all DT tests 707 passed. Counts: Not Started 33→32, Done 194→195.

*2026-10-04 (TASK-847 done — v6 gold/silver fixtures + taxonomy-aware seed helper):* `scripts/build_dt_gold_v6.py` writes `tests/fixtures/dt_gold_v6/{zh,ja,en}.json` (30 items each, v5 ids/order) and `tests/fixtures/dt_silver_v6/{zh,ja,en}.json` (34/32/34 items) from `v6_label_overlay.json` — all 175 labels consumed, every item passes `verify_item`. `derive_bands(..., taxonomy_version=5|6)` (default 5; `V6_DIMENSION` read from `merged_taxonomy.json`). v5 fixtures byte-identical. Band changes: 11, not 12 — `overlay_band_changes.json`'s en_silver_24 entry predates its 2026-09-28 repair. Counts are 22 meaning_inversion (spec said 21; +1 = repaired en_silver_24) and 28 word_choice (20/0/8). **en_silver_26 held out** of v6 silver: kind=single with 0 errors (merge dropped its 90→9 error, no severity majority) — needs a tie-break label. Tests: 41 passed (+22). Counts: Not Started 32→31, Done 195→196.

*2026-10-04 (TASK-851 done — remediation writers stamp taxonomy_version + legacy-slug guard):* reuses TASK-842's `DT_TAXONOMY_COLUMNS` flag (default OFF → no new DB reads, no new keys, writes byte-identical). Flag ON: `scripts/dt_nightly_synthesis.upsert_profile_rows` and `cards.generate_cards_for_queued_entries` stamp `taxonomy_version = grader_cascade.get_active_taxonomy_version(db)` (omitted, with a WARNING, if the version read fails — never overwrites with NULL); `fetch_error_records` logs ONE WARNING per run listing slugs outside the union of the active taxonomy's pair lists, still clustering them as-is (skipped with a WARNING if the taxonomy is unreadable). No DB writes, nothing applied. Tests: synthesis + cards + remediation infra 80 passed (+11); routes + grader cascade 108 passed. Counts: Not Started 31→30, Done 196→197.

*2026-10-06 (TASK-848 done, short: 1 of 6 wrong_sense items):* one item kept, `en_v6_ws_02` ("This is like a hand" → "This likes a hand", headword `like`, verb sense used where the preposition sense is needed) = `word_choice`/`wrong_sense`/major, appended to `dt_gold_v6/en.json` only. `scripts/build_dt_gold_v6.py` now also builds v6-only specs from `data/eval/taxonomy_merge_2026-09-27/v6_only_gold_items.json`. Author/blind-reviewer pairing (opus): `en_v6_ws_01` pick up→pick dropped, because the reviewer read it as `phrasal_verb`. zh and ja have none, so the variant stays a grader judgement there. zh has no inflection, so any same-lemma diff is a function-word change that another type claims, and the 工作 probe is swallowed by Tier 0. ja has only 20 of 3,439 lemmas with ≥2 senses, and none occurs in the passages. word_choice is now 29 = 20/1/8. Tests: 153 passed; DT selection 961. No DB writes. Counts: Not Started 23→22, Done 204→205.

*2026-10-05 (TASK-852 done — v5→v6 history rewrite + restore, NOT applied):* `scripts/dt_rewrite_history_v6.py` (pure planner: v6 slug / split flag / merge survivor + summed count + `synthesis.severity_rank`/`build_trend` / child-first script_choice delete set) + `migrations/dt_rewrite_history_v6.sql` (`dt_rewrite_history_v6(p_plan, p_dry_run)` executes the plan in one locked transaction: snapshot first, fails closed on non-empty snapshot / stale plan, per-statement row counts = plan, post-conditions; `dt_restore_history_v5` restores parent-first with OVERRIDING SYSTEM VALUE). `--dry-run` (default, SELECT-only) / `--rehearse` (rolled back) / `--apply` (needs v6 active) / `--restore`. Empty plan → noop, so a second run is a no-op. Tests: 30 passed incl. 7 on a disposable local PG 16 (apply → noop → restore byte-equal). Never run against Supabase; inert until TASK-853. Counts: Not Started 25→24, Done 202→203.

*2026-10-05 (TASK-846 done — variant-aware word_choice Rule templates + explainer context):* `grader_cascade.render_explanation(..., variant=None)` uses `variant_templates[subtype][variant][l1]` when present (else the plain `templates["word_choice"]` path, `used_fallback=False`); new `rerender_variant_explanations` runs in `_grade_v2` right after `resolve_variants`, before the explainer. Explainer items gain `"variant"` (only when set) and the explainer system prompt gains one per-L1 sentence per variant (only when some item has one). Variant templates are reachable from the taxonomy JSONB as already seeded by TASK-838 (live row and TASK-849 harness), so no loader change was needed. v5 Rule text + explainer prompts byte-identical. Tests: cascade +18, explainer +8; DT selection 953 passed, 7 skipped. Counts: Not Started 24→23, Done 203→204.

*2026-10-05 (TASK-845 done — word_choice `explanation_variant`, v6-gated):* new `services/dual_translation/word_choice_variant.py` decides the variant after the Verifier/arbiter merge and before the explainer: same lemma (exact `dim_vocabulary.lemma`, else a single resolving token) → `wrong_sense`; exact shared L1 gloss term (`dim_word_senses` filtered on `definition_language_id` = learner L1) → `false_synonym`; else the model's call (new optional `explanation_variant` index in the Detector/Verifier schema + one per-L2 line). No glosses / unresolvable lemma (always the case for an en L2 today) → the model's call stands. ≤2 DB round trips per submission; DB failure → `wrong_word`/basis `default`; `grader_trace.variant_basis` counts. Gate `prompts.variants_enabled` (v6 marker `meaning_inversion` + `word_choice`) → v5 prompts byte-identical, no new keys. Tests: 33 new + 8 cascade; DT selection 904 passed. Counts: Not Started 26→25, Done 201→202.

*2026-10-04 (TASK-841 done — `DT_TAXONOMY_VERSION` pin + rubric-exemplar v5 alias):* `grader_cascade.get_active_taxonomy` / `get_active_taxonomy_version` read the `DT_TAXONOMY_VERSION` env at call time: unset/blank → unchanged (highest active row, same cache key); an int → `.eq("version", N)` regardless of `is_active`, cached under `taxonomy@N`, missing row → RuntimeError, non-int → RuntimeError; the version reported (grader_trace, TASK-842/851 stamps) is the pinned one. The pinned row feeds the same `subtypes` list TASK-843's gate reads. New `alias_rubric_exemplars` (called once in `grade_submission`, so v1/v2/arbiter all see it) rewrites an exemplar `subtype_slug` missing from the subtype list via the taxonomy's `legacy_aliases` (1:1/merge only, target must be in the list); returns the same rubric object under v5 (no `legacy_aliases`) → prompts byte-identical. Under v6: en `tense_aspect`→`verb_form_tense`, zh `aspect_marker`→`aspect_negation` render; ja `particle_wa_ga` (split) still dropped with the existing warning — needs the rubric v7 re-slug after TASK-840. Deviation: no `prompts.py` change (TASK-844 owns it) — aliasing happens on the rubric before the builders. Nothing applied, no DB writes. Tests: `tests/test_dt_taxonomy_pin.py` 19 passed; all DT tests 830 passed, 2 failed (both in `test_dual_translation_taxonomy_v6.py` ja strings/builder — in-flight TASK-838 seed work, unrelated). Counts: Not Started 29→28, Done 198→199.

*2026-10-04 (TASK-849 done — eval harness taxonomy candidate + v6 fixtures + v6 metrics, offline only):* `scripts/run_dt_grading_eval.py` gains `--taxonomy-file <dt_taxonomy_v*_seed.sql>` and `--fixture-set {v5,v6,v6_silver}` (default v5, so default behaviour is unchanged). `--taxonomy-file` parses the `$taxonomy$` literal offline and pre-seeds `grader_cascade._cfg_cache` (`taxonomy`, `taxonomy@<v>`, `taxonomy_version`), so v6 can be graded before its seed is applied; a conflicting `DT_TAXONOMY_VERSION` pin aborts the run. The report adds a "Taxonomy v6 metrics" section: MI confusion vs omission/word_choice/preposition/contradiction, MI recall/precision, explanation_variant accuracy + variant_basis, and exemplar-drop / no-template log counts. `aggregate_metrics`/QWK are unchanged. Tests: 82 passed (eval metrics + new harness-taxonomy + retry). No model calls, no DB writes. Counts: Not Started 27→26, Done 200→201.

*2026-10-04 (TASK-838 done — v6 glosses/templates/variant templates, AI first draft, NOT applied):* new `data/eval/taxonomy_merge_2026-09-27/v6_strings.json` (gloss + template in en/ja/zh for all 40 v6 slugs, plus `variant_templates.word_choice` wrong_word/wrong_sense/false_synonym × 3 L1) with a per-string `provenance` map: 76 `v5_verbatim` (byte-identical, test-pinned), 173 `ai_draft` (native review TASK-839/840; **user EN review outstanding**). Builder gains `validate_strings` (totality, placeholders ⊆ {learner_form, corrected_form}, provenance) and lists AI-drafted slugs per language in the seed header; seed regenerated, `--check` OK. Beyond the description's rewrite list, `measure_word`/`keigo`/`conjugation`/`article_determiner`/`verb_form_tense` were redrafted because v5 text contradicts v6/jev scope (个 acceptable, 丁寧語 level → register, ら抜き tolerated, determiners, participle forms). zh `de_particle` `native_name` fixed to `结构助词“的/地/得”`. Tests: v6 taxonomy 111 passed (+66), v5 28; all DT tests 837 passed. Counts: Not Started 28→27, Done 199→200.

*2026-10-04 (DT taxonomy v6 finalised):* user reviewed the draft; 841/851 shrunk, 852 became a one-time history rewrite (M→L), deps of 851/852/853 changed; variant `shared_translation` → `false_synonym`; ja `script_choice` rows deleted at cutover. Counts unchanged.

*2026-09-28 (DT taxonomy v6 filed — DRAFT, awaiting user review):* TASK-836–855 added from
[[decisions/ADR-031-dt-taxonomy-v6-merge]] — see [[tasklist/dt-taxonomy-v6.tasks]]. +18 Not Started,
+2 Blocked (TASK-853 cutover: needs ADR-031 accepted + gate GO + operator approval; TASK-855 optional
jev question flow). Counts: Not Started 21→39, Blocked 10→12.

*2026-09-27 (exercise-gen-cost Phase 1 scored):* TASK-809/810/811/813 **done** (809 confirmed
no-op), TASK-812 → In Progress (cache-token logging shipped, stable-prefix reorder deferred). See
[[evaluations/exercise-gen-phase1-2026-09]]. Counts: Not Started 26→21, In Progress 9→10, Done
187→191.

*2026-09-27 (jev entailment judge, later):* **TASK-835 done — the default is now `jev`**, at the
operator's explicit instruction; `ENTAILMENT_JUDGE_BACKEND=llm` rolls back. Blocked 11→10, Done 186→187.

*2026-09-27 (jev entailment judge):* TASK-833 (shadow window) **done** — 216 comparisons, 0 jev
failures, jev p50 296 ms vs 1,336 ms; two gaps (70-76 not 300 judged questions per language; regeneration
effect unmeasured). TASK-834 → In Progress: 300 items labelled by two blind **model** adjudicators
(kappa 0.887), cutoffs confirmed; human confirmation of a 22-item sheet owed. TASK-835 (flip default)
stays Blocked — the operator's call (an in-session flip was reverted after the permission guard refused
it). See [[evaluations/jev-entailment-shadow-and-adjudication-2026-09-27]]. Counts: Not Started 28→26,
In Progress 8→9, Done 185→186.

*2026-09-26 (jev entailment judge):* **jev backend for the answer-entailment judge built,
default unchanged (`llm`).** +3 Done (TASK-830 client, TASK-831 backend + flag, TASK-832
calibration), +2 Not Started (TASK-833 shadow window, TASK-834 human gold), +1 Blocked
(TASK-835 flip default — needs approval). See [[tasklist/jev-entailment-judge.tasks]],
[[decisions/ADR-030-jev-entailment-judge-backend]],
[[evaluations/jev-entailment-calibration-2026-09-26]].

*2026-09-24:* **Exercise Generation Cost Reduction filed**
([[tasklist/exercise-gen-cost.tasks]], [[decisions/ADR-028-exercise-gen-cost-under-1c]]).
+3 In Progress (TASK-804–806, instrumentation + budget-ceiling verification + reference set),
+7 Not Started (TASK-807–813; TASK-809–813 are explicitly DRAFT pending user review), +5
Blocked (TASK-814–818, gated on the Phase 0 baseline). Target: <$0.01/sense via call collapse
(~26 calls/sense in en today, ~14-16 zh/ja); zh/ja **generation** moves to the qwen family only
(judges stay as-is — qwen has repeatedly been the outlier judge model, see
[[evaluations/distractor-judge-language-divergence-2026-08-16]] and
[[evaluations/entailment-judge-model-ab-2026-08-17]]).

*2026-09-27:* **jev tier assignment shipped** (TASK-819–823, all Done — nothing outstanding here; see [[tasklist/jev-tier-assignment.tasks]] and [[decisions/ADR-029-jev-tier-assignment]]). TASK-819–829 are reserved for this feature; the entailment judge uses TASK-830–835.

*2026-09-26:* User approved TASK-809–813 (Phase 1) — draft status removed. TASK-814–816
(Phase 2, call/judge bundling) unblocked `[?]`→`[ ]` Not Started, gated on the Phase 0 baseline
(TASK-808) and a Phase 1 non-inferiority score. TASK-817/818 (Phase 3) remain `[?]` Blocked —
**user: do not do Phase 3.** Verification against live `prompt_templates` found TASK-809's
target state (zh/ja generation on qwen) is **already live** — see
[[tasklist/exercise-gen-cost.implementation-plan]] and the TASK-809 note in
[[tasklist/exercise-gen-cost.tasks]]. Per-task implementation plans (file:line anchors,
function signatures, test lists, risks) for TASK-809–816 are filed at
[[tasklist/exercise-gen-cost.implementation-plan]].

*2026-09-10:* the two new sections below (Vocabulary-Aware Test Selection,
Calibration) were never entered here when filed. Counts now include them:
- +3 Blocked / awaiting decision: TASK-750, TASK-763, and TASK-751 (design
  proposed).
- +20 Done: Calibration's 13 (TASK-753–762, 764, 766 and 765), plus TASK-744,
  745, 746, 747, 748, 749 and 752.

*2026-09-11:* +2 Done — TASK-767 and TASK-768 (sense blocklist enforced for all
exercise consumers; blocklisted dictionary rows repaired at source).

*2026-09-13:* +7 Done — Calibration Phase 5 (latency): TASK-769, 770, 771, 772,
773, 773b, 774, 775. The per-item cycle goes from 2.9-3.7 s to 0.6 s / learner-paced;
TASK-774's token cache is app-wide, not calibration-only.

*2026-09-14:* +1 In Progress (TASK-776, synonym-foil headword guard — written, not
applied) and +1 Blocked / open question (TASK-777, LLM synonym judge — paused).

*2026-09-15:* +1 Done — TASK-779 (47 ja token maps pointed at senses TASK-778
deleted; rebuilt). First step of the ELO × word-coverage plan (TASK-780–783, not
yet filed).

*2026-09-17:* +1 Done — TASK-781 (three-arm replay). It is a decision, not a
build: **`combine_mode` stays `'sum'`**, and `vocab_weight` is left to the
operator.

*2026-09-16:* +1 Done — TASK-780 (multiplicative `combine_mode`, applied live and
inert). It is **not** the per-occurrence coverage term TASK-779 anticipated under
that ID; per-occurrence counting was considered and dropped (the two measures
nearly coincide at 1.15-1.44 occurrences per linked word).

*2026-09-19:* **Lookahead Pre-Teaching filed** ([[tasklist/lookahead-preteaching.tasks]],
[[features/lookahead-preteaching.tech]], [[decisions/ADR-026-lookahead-preteaching]]).
+1 Done (TASK-782, variant simulation), +9 Not Started (TASK-783 to TASK-792),
+1 Blocked (TASK-793, `target_new_rate` vs cohort budget).

**TASK-784 is the critical path for the whole feature and is not an algorithm
task.** The variant simulation found the design reaches 98% of the ja catalogue
in band with exercises available, and **0% without** — of the ~17 words blocking
an average ja test, 1.8 are drillable; in zh, using ladder levels only, zero are.
TASK-783 (the queue has been jammed since 2026-08-21) and TASK-784
(demand-first generation, ~500 senses/language) gate everything else.

*2026-09-19:* **CSV Exercise Authoring filed**
([[tasklist/csv-exercise-authoring.tasks]], [[features/csv-exercise-authoring.tech]]):
the infrastructure TASK-784 needs. +5 Done (TASK-795–799), +1 In Progress
(TASK-800, the 8-sense e2e; its judge stages need a fresh-context subagent the
auto-mode classifier denied), +2 Not Started (TASK-801 ja suru-noun L4 plan,
TASK-802 ESLint `session/` module config). *Later the same day:* TASK-800 done
(153 rows, all linked, no API calls — stage 8 replays subagent answers to the
renderer's judges); +1 Not Started TASK-803 (ja L1 stem bug).
*2026-09-20:* TASK-803 done (L1 now gets the dictionary form; -1 Not Started,
+1 Done). TASK-801 done the same day (POS-aware gate, option (a); -1 Not Started, +1 Done).
TASK-802 awaits the `eslint.config.js` edit; both stay in Not Started.

Earlier counts were not re-audited.

**TASK-732 done 2026-08-24 — `build_daily_session` now guarantees a practice
(ladder Acquisition/Maintenance) slice of every day instead of a slice of zero.**
A live-account audit (both language plans, every `daily_test_loads` row back to
2026-05-22) found `practice_acquisition_min` / `practice_maintenance_min` were
**0 on every single row** — the ladder had never once been scheduled into
`/session`. Root cause: the resolver's single greedy loop ranked test/surface
candidates and 10-min practice chunks in one shared pool by a per-minute value
score; test candidates score ~0.06-0.15/min (`skill_value / test_time_estimate`)
against practice's flat `alpha_m/alpha_a × share` (0.006-0.014/min) — 5-15×
lower by construction — so practice, sorted last, was never reached once
remaining weekly test-slot counts alone could fill the day (which they always
could, since `target_counts` and `practice_target_minutes` are sized
independently against the same weekly ceiling in
`services/study_plan_service.py:472-489` and never reconciled against each
other — a separate, still-open sizing issue this task did not touch). Fix:
`migrations/task732_build_daily_session_split_budget.sql` splits today's
budget into `v_test_budget` / `v_practice_budget` *before* ranking,
proportional to each side's still-outstanding weekly minutes, then runs the
existing value-density ranking as two independent loops, one per side. Applied
live and verified by round-tripping the resolver: the test account's zh and ja
plans both went from `practice_acquisition_min: 0` to `10` on the first
post-migration call. `task714_build_daily_session_surfaces.sql` archived
(superseded). See [[algorithms/study-plan-adaptation.tech]] and
[[pages/study-session.tech]] (both docs' Tier C section predates this split
and should be read with that in mind until they're rewritten).

**TASK-731 done 2026-08-21 — DT spaced remediation is live for the first time; four `[x]` rows
above were wrong.** `migrations/dt_cards.sql` was written 2026-07-14 and **never applied**:
`dt_card` and `dt_card_review` did not exist in the live project (the only 2 missing of 30
migration-defined tables checked). Nothing scheduled `scripts/dt_nightly_synthesis.py` either —
`app.py::_initialize_scheduler` registered 5 jobs and that was not one of them — so
`dt_error_profile_entry` sat at **0 rows against 16 `dt_error_instance` rows**, and no frontend
rendered a `cloze`/`isolate_retranslate` card on any of the three surfaces. The feature was dead
three ways and none of it showed, because `cards.py` early-returns before touching `dt_card` when
a user has no `queued` entries. Fixed in dependency order (migration → scheduler → renderer);
verified live end to end: 4 profile rows (2 promoted), 4 cards materialised, `GET /next` serves an
`error_card` 200 and `POST /cards/<id>/review` advances FSRS. Three findings worth carrying:

* **A `[x]` that claims a live migration is unverified until the live schema says otherwise.**
  This is the second such reconciliation (see the 2026-07-13 audit note above). Four tasks were
  marked Done on a migration that never ran.
* **The nightly runner had never been executed even once.** `main()` called `get_supabase_admin()`
  without `SupabaseFactory.initialize()`, so the CLI path raised on line 1. Only the in-app
  scheduler path (where `_initialize_services` runs first) would ever have worked.
* **Grader spans and `corrected_form` drift apart, and it produces broken cards.** 1 of the 2 live
  cloze cards blanked an unrelated clause and left its own answer in the prompt. `build_cloze_card`
  now realigns to a unique verbatim occurrence of `corrected_form`, and `build_cards` drops a cloze
  that would still leak. The underlying span-discipline defect (TASK-624's remit) is **not fixed** —
  see `wiki/log.md` 2026-08-21.

**TASK-719 + TASK-720 done 2026-08-20 — the distractor judge has two axes; rows staged, not
activated.** The single 1-5 rating split onto **fit** (is this the passage's subject?) and
**confusability** (would a learner take it for the answer?), with the verdict arithmetic moved into
`schemas.axes_to_verdict` behind named cut points, and band 3 on both axes redefined as *the judge
is not confident* with the triggering axis written into `generation_review_queue`. v7 prompt rows
authored in all three languages (zh/ja natively, qwen3.8-max) and landed **`is_active = false`**.
Measured live-vs-v7 on the 179-question TASK-721 sample, same model in every cell, 358 calls,
**$0.2738**. Three findings worth carrying forward:

* **The attribution is unanimous, not merely present.** 100% of v7 flags are *confusability*
  flags — zh 31, en 13, ja 17 — and the fit axis produced **zero**. The queue now says something
  specific enough to act on.
* **The fit axis went near-binary.** Zero 3s anywhere and band 4 nearly gone (zh 47→2, ja 65→2).
  Splitting made the model *more* decisive about subject membership, so fit alone now carries
  almost no information — it cannot be kept and confusability dropped.
* **The also-correct failure is rare, not newly detectable.** 1/537 on the confusability axis vs
  3/1,800 for the old band 1 — the same rate. TASK-719's acceptance criterion is met, but the case
  for v7 rests on the review signal, not on catching also-correct distractors.

**Why staged:** question-level review volume goes from 0-3% to **22-47%**, and TASK-726's gold set
— the only thing that could say whether that is honest uncertainty or a timid prompt — is still
unadjudicated. Third prompt intervention in this workstream to be built, measured and staged
(after TASK-717 v5 and TASK-721). The code is live-safe against the current v4/v6 rows, so staging
costs nothing. Suite 1843 → **1869**. Not Started 10 → **8**.
See [[evaluations/distractor-judge-two-axis-2026-08-20]].

**TASK-726 machine half done 2026-08-19 — the gold-set frame exists; only adjudication remains.**
573 items (zh 213 / en 180 / ja 180) drawn from live-stack output, pre-rated by both TASK-718
models, post-stratified to the production question mix, and split into primary + 60-item overlap
labeller sheets, with the merge/κ-gate/scoring harness shipped and unit-tested (37 tests; suite
1806 → **1843**). **Spend $0.73.** Two findings on the way: the **reject-set disjointness
reproduces on fresh content** and is worse than on the frozen 150 (qwen 56 rejects, gemini 3,
overlapping on 3; en agrees on **zero** across 180 items; of the 55 items qwen bands "off-topic,
reject" gemini rates **35 a 5**) — and **uniform-by-type sampling has been mis-weighting every
rate in this workstream**, so reweighting the live judge to the production mix moves it
**0.52% → 0.92%** and TASK-721's "0.6% on fresh output" understates production by ~1.8×. What is
left is human time, not spend: native zh/en/ja adjudication of 573 items plus a 180-item overlap.
Not Started 11 → **10**, In Progress 6 → **7**.
See [[evaluations/distractor-gold-frame-2026-08-19]].

**TASK-723 entailment half closed 2026-08-19 — v3 activated, measured, and the ja judge model
fixed.** The tasklist's "staged, NOT activated" status line was **stale**: v3 has been live in all
three languages since 2026-08-19 10:11:32Z. The third cutover move (restart) is **moot, not
skipped** — no app process exists, so no stale `_cfg_cache` can be holding a pre-Likert row.
Gold re-measurement and post-rollout band usage both ran (450 + 300 calls, **$0.2135**): **all five
bands fire in all three languages, 0 unparsed**, overall AUC 0.957 — the first time this judge
family has used its full scale. ja was the outlier (AUC 0.870, 18% false-accept) and it was the
**model, not the language**: moved `qwen/qwen-2.5-72b-instruct` →
`google/gemini-3.5-flash-lite` (AUC 0.940, false-accept 18% → 2%, review load 24.7% → 2.7%),
applied live. Two false premises corrected: the "no production telemetry" finding was a query
against the wrong namespace (784 rows exist under `judge_answer_entailment`), and the gold set was
never a blocker for entailment — its labels are structural and free. **New TASK-726** files the
*distractor* gold set, which is the genuine blocker on TASK-719/720, with a construction plan.
Only "one verdict mapper, not two" stays open, and it cannot close until cloze converts.
Not Started 10 → **11** (TASK-726 filed).
See [[evaluations/entailment-likert-v3-rollout-2026-08-19]].

**TASK-718 done 2026-08-16 — the zh divergence was the judge; model swapped, applied live.**
A 2×2×3 factorial (v4/v5 × qwen3.6-flash/gemini-3.1-flash-lite × zh/en/ja, 600 calls, **$1.11**)
over the frozen 150-question sample. zh rejects **16/50 → 1/50** on the live v4 prompt when only the
model changes; under a common judge zh is the cleanest language, so the content contribution is
~zero. zh and ja moved to `google/gemini-3.1-flash-lite`
(`migrations/distractor_judge_model_zh_ja_gemini.sql`), which also restores a middle band in zh/ja
and costs 6.7× less per call. Harness promoted to `scripts/measure_judge_flag_rate.py`.
**Caveat:** the two judges' reject sets are disjoint, so no reject signal is validated in absolute
terms — a gold set now gates TASK-719/720. Not Started 10 → **9**.
See [[evaluations/distractor-judge-language-divergence-2026-08-16]] §11.

**TASK-717 partially done 2026-08-16 — plumbing shipped, prompt fix measured and reverted.**
The v5 judge prompt was built, applied live, measured on the frozen 150-question sample across
four arms, and rolled back the same day. zh `vocabulary_context` rejects held at **9/16 in every
arm** — invariant to the `type_code` string, the type-conditional rubric and the subject line —
so that bucket is judge-model behaviour, not a rubric defect, and **TASK-718 is now the
load-bearing task**. The v5 rubric additionally created 5 en `vocabulary_context` rejects (v4:
0) and the subject line raised ja rejects in both arms containing it, so v4 is live and the
caller fix is gated `JUDGE_SUBJECT_KEYWORDS`, default off. Suite **1781 → 1792 passed, 3
skipped**. Not Started 11 → **10**, In Progress 5 → **6**.
See [[evaluations/distractor-judge-language-divergence-2026-08-16]] §10.

**Exercise Generation v2 batch closed 2026-08-12 — TASK-521/530/531/534 done,
526/535/536 deferred, 515 still open.** Suite **1676 → 1718 passed, 3 skipped**
(+42 tests, no regressions). In Progress 8 → **5**, Done 125 → **128**.

*Four defects were found and fixed along the way, three of which made a feature
silently inert rather than broken:*

1. **`llm_calls.cost_usd` was never written** — 12,947 rows, all NULL. Every
   budget ceiling reading it (including TASK-515's `--ceiling`) computed $0 spent
   and could never fire. Now populated from OpenRouter usage accounting.
2. **`sense_neighbours` called an RPC signature that has never existed**, and its
   `except Exception` logged the resulting PGRST202 at INFO as "RPC unavailable".
   TASK-522's embedding band checks would have stayed inert *after* the TASK-521
   backfill, indistinguishable from the backfill not having run. Fourth instance
   of the ADR-020 class.
3. **`word_assets_asset_type_check` rejected every typed-LLM asset** (23514), so
   `synonym_antonym_match` / `word_family` / `particle_selection` produced nothing
   while the pipeline reported success per sense.
4. **The audio backfill read `content.audio_url` for all types**, reporting
   0/56 coverage over 56 fully-voiced `listening_flashcard` items (they use
   `front_audio_url`) — and would have written new audio to a key the renderer
   never reads.

*Repo-record gaps closed (`migrations/CLAUDE.md`):* `dim_word_senses.embedding`,
its HNSW index and `nearest_senses()` were live since 2026-08-08 with **no
migration file at all**; the `counter_drill` test type was missing entirely, so
every counter-drill submission would have 500'd.

**TASK-537–540 closed 2026-08-11 — ladder numeric-key contract APPLIED LIVE.** All 16 ladder
prompt rows (EN/ZH/JA) now declare a numeric-key output contract with the legend written in the
prompt's own language, so no English field name sits in the output contract of a ZH or JA prompt.
`prompt_version` stayed at **1** (replace in place — `word_assets` has 0 rows bound to the v1
shape, so a bump would have left dead schema code). The 6 live EN rows were changed with
`ON CONFLICT … DO UPDATE`, since the files' previous `DO NOTHING` made a corrected re-run a
silent no-op. Every row's `md5(template_text)` was hash-matched against the `$PROMPT$` body in
its migration file (16/16) to rule out a transcription error in the CJK payload. Also landed:
worked examples for every rule that asserts a distinction (notably the JA `syn_ant` polysemy rule,
which was the only one of the three stated abstractly — now names 甘い taste-vs-lenient), the
error escape `{"9": "<token>"}` as a *clean skip* rather than a failure, provider-enforced
`response_format='json_object'` at all seven ladder call sites, and a regression test pinning the
two ladder judges to one shared Likert polarity. Step 7 of `ladder_prompt_split_l4_l8.sql`, held
back on 2026-08-10, applied. Suite 1609 → **1634 passed, 3 skipped**.
Not Started 9 → **5**, Done 121 → **125**.

**TASK-629 closed 2026-08-10 — rubric v6 APPLIED LIVE.** `migrations/dt_rubric_v6_seed.sql` was
applied to Supabase via MCP `apply_migration`; v5 → v6 is now the active rubric and live grading
uses the v3 band descriptors. Both seed guards passed, and the descriptors-only contract was
verified live (band_descriptors differ from v5; weights/exemplars/acceptable_variation/
band_thresholds/severity_weights/understandability_weights all still equal v5). All 336 descriptor
leaves were hash-matched against the repo file (md5 `62e6c6c3…`, both sides) to rule out a
transcription error in the 46 KB payload. In Progress 9 → **8**, Done 120 → **121**.
**Evidence-First Grading (TASK-620–649) is now fully closed — no open rows.**

**Recount 2026-08-10 (TASK-638/642/645/647/648 closed — reconciliation, not new code).**
All five were already implemented, committed and covered by tests; only their checkboxes were
stale — the same drift class as the 2026-07-13 audit below. Verified per-task against the source
(not just the test names) and by `pytest -k "dual_translation or dt_"` → **600 passed**.
`git status` on `services/dual_translation/` is clean, so this was shipped code, not
working-tree-only work. Evidence-First Grading Not Started 5 → **0**; the feature's only
remaining open row is TASK-629 (`[~]`, live rubric-v6 apply owed). Totals: Not Started 14 → **9**,
Done 115 → **120**. In Progress unchanged at 9.

**Caveat carried forward:** TASK-642's Verification also named a live/staging smoke proving one
rubric+taxonomy fetch per activated version rather than per submission. That smoke has **not**
been run — the in-process caching is proven by tests, the deployment-shape claim is not. Noted on
the task rather than silently absorbed into the Done count.

**Recount 2026-08-11 (operator-gated batch cleared).** Nine rows moved `[~]` → `[x]`:
TASK-517, 520, 522, 523, 525, 527, 529, 532, 533. Exercise Generation v2 In Progress
14 → **5** (515, 521, 526, 530, 531). The full suite is green at **1676 passed, 3 skipped**.

Three of those nine were **already satisfied and only the checkbox was stale** — the same
drift class as the 2026-07-13 audit. `ladder_prompt_split_l4_l8.sql` (TASK-520),
`syn_ant_word_family_prompts.sql` (TASK-522) and `particle_selection_prompts.sql` (TASK-527)
were all verified present live by querying `prompt_templates` directly; only TASK-525's three
`translation_uniqueness_judge` rows were genuinely missing, and they were applied. **Verify
against the live DB before trusting a "migration not applied" note** — the note outlived the
condition by a day in three cases out of four.

The other six were real work:
- **517** — `run_nightly_drain()` behind `pg_try_advisory_lock_for_queue_drain` (key
  1363440238, `task517_queue_drain_advisory_lock.sql`, applied), a 04:15 UTC cron in
  `_initialize_scheduler`, and the `subscribe_topup` enqueue on the dojo word-open path.
  The lock is what makes `_claim_batch`'s non-atomic claim safe — its docstring already
  assumed a lock that did not exist.
- **523** — the OANC list is vendored: `data/collocations/en_collocations.tsv`, 73.7k
  dependency-parsed pairs from 18.3M words, public domain, built by
  `scripts/build_en_collocations.py`. The finding-G6 case now behaves: `personalize` +
  `advertising` returns no match and tags `llm_asserted`.
- **525** — the migration was rewritten to `ON CONFLICT ... DO UPDATE` before applying. Its
  header claimed "re-runnable" but the bare `INSERT` would have aborted on the unique index
  `idx_prompt_templates_task_lang_ver`, *after* the deactivating `UPDATE` in the same
  transaction — so a second run would have rolled back to a deactivated judge.
- **529** — `dim_character_components` populated, 27,131 rows, 100% radical/stroke coverage.
  Source decision: **cjk-decomp (Apache-2.0) + Unihan (Unicode License)**. `cjkvi-ids` was
  rejected as **GPLv2** — copyleft on a vendored data file would follow it to every
  deployment, the same test `data/collocations/README.md` applies to the English list.
- **532** — `cloze_typed` renderer with IME composition handling, plus **server-side
  grading**: the normalisation rule (NFKC/t2s/case/punctuation) lives in Python, so the
  client's `is_correct` is overwritten for this type rather than reimplemented in JS.
  39-case normalisation matrix in `tests/test_answer_normalization.py`.
- **533** — the session queue now emits a `speed_round` bonus block. Deliberately **not** a
  `_SURFACE_BLOCKS` member: ADR-021 puts it outside the planner (mastered-only, no weekly
  target, must not move family confidence), so it is appended after the planned queue and
  credits no counter.

**Two latent defects were found while doing this and are fixed:**
1. `deterministic._load_builders()` guarded on `if _REGISTRY:`. A non-empty registry only
   means *one* builder was imported — and `routes/practice.py` now imports `cloze_typed`
   directly for `grade`. Under the old guard that single import made the loader a no-op and
   left the other six builders unregistered: every sense would generate one exercise type
   instead of seven, with no skip reason. Now guarded on a dedicated `_BUILDERS_LOADED` flag.
2. `BundledCollocationList.load()` skipped **any** row whose first column was `head`, not
   just the header — silently discarding every collocation headed by the noun *head*
   (head/coach, head/department). Now only the first non-comment row is treated as a header.

**Repo-record gaps closed** (`migrations/CLAUDE.md`: the directory must reflect every live
object). `dim_character_components` and the three `dim_counter_*` tables were live with **no
migration file at all**; `migrations/dim_character_components.sql` and
`migrations/counter_drill.sql` now record them, written `IF NOT EXISTS` to match live.

**Recount 2026-08-09 (TASK-520/522/523/526/527/531/533 opened).** All seven moved
`[ ]` → `[~]`: code, tests and migrations are written and the full suite is green
(1609 passed), but each is held short of `[x]` by something only an operator can do —
four unapplied prompt migrations, an un-vendored English collocation list, an Azure TTS
run, and a live 發/髮 spot-check. Totals: Not Started 21 → **14**, In Progress 2 → **9**,
Done unchanged at 115. The per-task "what is outstanding" column in
`archive/exercise-generation-v2.tasks.md` is the authoritative list.

**Recount 2026-08-08 (TASK-510/512/519 shipped, TASK-514 opened).** Exercise Generation v2
Not Started 23 → **19**: TASK-510, 512, 519 closed and TASK-514 moved to `[~]`. Totals:
Not Started 28 → **24**, In Progress 1 → **2** (TASK-629, TASK-514), Done 109 → **112**.

**Fourth recount, same day (TASK-513/514/524 closed, TASK-525 opened).** Exercise
Generation v2 Not Started 19 → **16**: TASK-513 and TASK-524 closed, TASK-514 moved
`[~]` → `[x]`, TASK-525 moved `[ ]` → `[~]`. Totals: Not Started 24 → **21**,
In Progress 2 → **2** (TASK-629, TASK-525), Done 112 → **115**.

TASK-514's B5 is now closed: gating is per exercise *type*, not per level, on both the
generation and render sides — a ZH concrete noun keeps L4 (classifier_match, cloze_typed)
while P3 stops asking for morphology. The one AC still owed is the regen smoke on a real
sense, which needs live LLM + DB spend.

TASK-525 is `[~]` rather than `[x]` because
`migrations/translation_uniqueness_judge_prompts.sql` is written but **not applied live**.
The judge fails open on a missing template, so until an operator runs it, tl_nl items ship
unjudged outside a batch.

**Third recount, same day, after TASK-714/715/716 shipped.** Those three were the last open rows in
Daily Session Hardening; closing them takes Not Started 31 → **28** and Done 106 → **109**. The
feature now has no open work.

**Counts recomputed 2026-08-07 (TASK-713).** The previous "Not Started 40" was stale — it did not
match this file's own tables. Recounted directly from the `[ ]` rows below: Exercise Generation v2
**23** (TASK-510, 512–533) + Evidence-First Grading **5** (TASK-638, 642, 645, 647, 648) + Daily
Session Hardening **0** = **28**. Blocked `[?]` = TASK-534, 535, 536, 711, 712 = **5**. In progress
`[~]` = TASK-629 (v6 authored + evaluated, live apply owed). Done incremented 102 → **104** for
TASK-709 and TASK-713. Note the Study Plans TASK-201–219 flip in
[[tasklist/archive/study-plans.tasks]] did **not** move the Done total — those were already counted
as complete in the 2026-07-13 audit below; only their per-task checkboxes were stale.

**Second recount, same day, after the TASK-711/712 decisions landed.** Those two moved from
Blocked to Done (Blocked 5 → **3**: only TASK-534/535/536 remain, all awaiting launch data; Done
104 → **106**), and the decisions filed three new implementation tasks — TASK-714, 715, 716 —
taking Not Started 28 → **31**. Net: the Daily Session Hardening *batch* is closed, but the work it
uncovered is not, and the counts say so rather than hiding it.

**Completed 2026-07-18:** **TASK-627** (derived-scoring module + rubric v5). `services/dual_translation/scoring.py`
— pure `compute_dimension_bands` (severity-weighted accuracy/fidelity penalties + understandability
axis, `is_mistake` excluded) and `compute_overall` (weighted mean **renormalized over present
dims**, so an absent judged dimension isn't defaulted to full marks); `scoring_params` RAISES on a
pre-v5 config rather than silently full-marking. §4 worked example reproduced exactly against the
real seeded v5 config + taxonomy v5 (acc 3 / fid 4 / und 4 / overall 4); 25 scoring tests + 502 DT
green; the gold-seed-helper pinning + v5-key guards now fire green. `dt_rubric_v5_seed.sql`
self-contained, `band_thresholds` FLAT `{dim:[t4,t3,t2]}` per the pinned TASK-641 contract (not the
tech-spec §4 nested example), provisional defaults sev 1/5/25 · und 0/2/25 · thresholds 1/6/15 &
und 2/6/25 — applied live as active v5, verified byte-identical to `v4 + keys` with
descriptors/weights = v2. `scripts/rescore_dt_grades.py --rubric-version N --dry-run` re-scores
stored grades with zero model calls; dry-run over 2 live grades printed before/after deltas, no
writes. NOT wired into `grade_submission` — TASK-628 owns that.

**Completed 2026-07-19:** **TASK-628 / 630 / 631 / 632** — the Evidence-First v2 stack is LIVE.
The TASK-632 harness ran the full gold sets through the v2 Detector/Verifier flow with the rubric
v6 config as a candidate (`--rubric-file`, new): EN span F1 .543→**.941**, clean FP .200→**.000**,
overall QWK .512→**.824**; JA span F1 .696→**.880** (clean FP .000→.100, one item — documented);
ZH filed. Results: [[evaluations/dt-grading-v2-2026-07-19]]. `Config.DT_FRAMEWORK_V2` now defaults
**ON** (rollback = env `DT_FRAMEWORK_V2=false`). v1 cascade pages marked deprecated/superseded.
**TASK-629 stays [~]:** v6 is authored+tested+evaluated but its live Supabase apply was blocked by
this session's permission classifier on every DB-write wire — apply
`migrations/dt_rubric_v6_seed.sql` manually (idempotent, guarded); live grading uses v5
descriptors until then (same scoring keys).

**Completed 2026-07-16:** **TASK-649** (wiki hygiene lint pass — no code touched. Flipped stale
`status: planned` frontmatter: `evidence-first-grading.md`/`.tech.md` → `in-progress`,
`translation-grading-cascade.md`/`.tech.md` → `complete` (v1 is shipped; prose counterpart flipped
too so it doesn't disagree with its tech page). Reconciled TASK-625's completion date to **2026-07-06**
across the tasklist ↔ `log.md` ↔ tech-spec §11 (the tasklist's 07-07 was the lone outlier; git
inconclusive — the work is uncommitted). Registered the `wiki/evaluations/` category in CLAUDE.md
§2/§8. `dt-grading-baseline-2026-07-05.md` was already linked from `index.md`.)

**Completed 2026-07-16 (cont.):** **TASK-644** (the eval-harness resume checkpoint in
`scripts/run_dt_grading_eval.py` no longer rewrites the whole records+skipped payload as indented
JSON after every item — O(n²) I/O over a run, worst late between paid calls. `_save_checkpoint` now
appends one `{"type","data"}` envelope per completed item (O(1), flush+fsync each), `_load_checkpoint`
streams the JSONL and skips a torn trailing line, and a legacy whole-file sidecar is migrated to JSONL
in place on first load. A torn newline-less final line was found to glue the next append onto it and
lose that item, so an append after a torn tail now leads with a newline. 20 tests green; a simulated
`--resume` after interrupt recovers the same done-ids).

**Completed 2026-07-16 (cont.):** **TASK-643** (the forced Tier-2 re-check — the `mismatch_ratio >
LARGE_DIFF_RATIO` branch, where the re-check is unconditional and its inputs are fixed before
Tier-1 returns — now issues the two multi-second model calls concurrently via a request-scoped
`ThreadPoolExecutor`, merging byte-identically to the sequential path; the confidence-gated
re-check stays sequential since its `extra_dims` depend on Tier-1's output. `_CallRecorder.append`
is lock-guarded. Two tests added: a barrier proving overlap on the forced path, an in-flight
tracker proving none on the confidence path).

**Completed 2026-07-16 (cont.):** **TASK-641** (the gold set's band derivation no longer hardcodes
the severity weights TASK-627 will seed: `derive_bands` now requires an explicit source — the live
rubric config, or `offline=True` for the pinned `OFFLINE_SCORING_CONFIG` the fixtures were frozen
under — and a pre-627 config raises rather than silently degrading to constants that may no longer
match the grader. Correction landed: TASK-641 and the v4 seed header call the keys
`severity_weights`/`thresholds`, but TASK-627's AC declares `severity_weights` +
`understandability_weights` + `band_thresholds`; followed TASK-627, since reading keys nobody seeds
would be dead on arrival. `severity_v1` is now optional residue. The helper had **zero** tests
despite the AC citing "existing gold-seed tests" — 18 written, incl. the pinning test and a guard
that fires if a v5 seed lands under renamed keys, which would otherwise leave that pinning test
skipping forever in silence).

**Completed 2026-07-16:** **TASK-639** (severity→style/label mapping centralised behind one
`SEVERITY_META` map in `static/js/dual_translation.js`; legacy `global`/`local` severities now fold
onto the triad before lookup, so an un-backfilled row renders styled and localised instead of
falling through to a raw English label in zh/ja) and **TASK-640** (the TASK-622 regression gate's
own drift risks closed: `eval_metrics.DIMENSIONS` and `SEVERITY_TRIAD_ORDER` are now pinned by
test to `tier0.RUBRIC_DIMENSIONS` / `prompts.SEVERITY_ENUM`, `aggregate_metrics` defaults to the
triad with V1 retained as an explicit baseline opt-in, and one shared `_match_score` helper
replaces the duplicated span match-score formula. The V1 default was latent — the only production
caller already passed the triad — so no shipped baseline number was affected. 35 metric tests
green).

**Completed 2026-07-15:** **TASK-636** (rubric v4 seed made self-contained + downgrade/post-condition
guards) and **TASK-637** (JA exemplar's retired `particle` slug -> `particle_wa_ga`; exemplar
severity moved to `severity_slug`; `_exemplar_text` now drops-and-logs instead of falling back to
subtype 0). The pair produced [[decisions/ADR-020-late-symbolic-resolution-must-fail-safe]] — the
fourth instance of one recurring class, not a one-off. 436 DT tests green. The JA slug rot **was
live** — production JA prompts had been mislabelling a は/が swap as `omission`; the seed was
applied to Supabase the same day and verified. See the 2026-07-15 incident entry in [[log]].

**Completed 2026-07-14:** **TASK-610** (Dual Translation error synthesis) — mistake gate +
deterministic subtype clustering + recurrence promotion. Pure logic in
`services/dual_translation/synthesis.py`, nightly runner `scripts/dt_nightly_synthesis.py`,
20 unit tests (`tests/test_dual_translation_synthesis.py`) all green. No embeddings/LLM —
clustering is a plain `(user, l1↔l2 pair, subtype)` group-by. Live nightly run pending real
`dt_error_instance` volume (feature freshly live; profile table still ~0 rows). Unblocks
TASK-611 (dashboard) and TASK-613 (card generation).

**Also completed 2026-07-14:** **TASK-611** (Dual Translation error-profile dashboard) —
`GET /api/dual-translation/profile` + `/dual-translation/profile` page, ranked by
`severity_rank` with per-subtype trend. UI shows never the raw score, only status
(watching/queued/drilling/resolved) and a shrinking-profile framing. See
[[tasklist/archive/dual-translation.tasks]] for full notes.

**Also completed 2026-07-14:** **TASK-613** (Dual Translation card generation) — pure
`services/dual_translation/cards.py` builds cloze + isolate-and-re-translate `dt_card`
payloads from a `dt_error_instance` record, always toward `corrected_form` (`learner_form`
never appears in the payload at all). Cards scope to the sentence containing the error, not
the whole passage. 8 unit tests (`tests/test_dual_translation_cards.py`) all green; no DB/FSRS
wiring yet (TASK-614). Unblocks TASK-614.

**Also completed 2026-07-14:** **TASK-614** (Dual Translation FSRS scheduling + interleaving +
review endpoints) — `services/dual_translation/cards.py` gained
`generate_cards_for_queued_entries` (materialises `dt_card` rows from promoted
`dt_error_profile_entry` clusters, `queued` → `drilling`) and the pure `interleave_by_subtype`
round-robin. `routes/dual_translation.py` reuses `services/vocabulary/fsrs.py`'s
`CardState`/`schedule_review` as-is for the new `GET /cards/due` and
`POST /cards/<id>/review` endpoints, and `GET /next` now probabilistically interleaves due
error cards (~1-in-4, env-tunable) alongside passages, tagging responses with a `type` field
(`'passage'` | `'error_card'`). 26 new unit tests; full suite green (927 passed / 1 skipped).
Frontend rendering of `error_card` responses is not wired yet (left for TASK-618). Unblocks
TASK-615 and TASK-618.

**Also completed 2026-07-14:** **TASK-615** (Dual Translation recurrence-reduction
instrumentation) — pure `services/dual_translation/metrics.py` turns already-joined
`dt_card_review` rows (`card_id`/`subtype`/`was_correct`/`reviewed_at`) into a per-subtype
recurrence-rate curve keyed by review-cycle number (1st review, 2nd review, ... per card, not
calendar time), and flags any subtype whose recurrence hasn't dropped below its cycle-1
baseline by cycle 3–4 (`not_improving`) vs `improving` vs `insufficient_data` (fewer than 3
cycles observed — never flagged early). `dt_card_review.was_correct` logging itself was already
wired by TASK-614's `submit_card_review`; this task only adds the metric computation. 8 unit
tests (`tests/test_dual_translation_metrics.py`), including a seeded-improving fixture asserting
monotonically decreasing recurrence and a seeded-stalled fixture asserting the flag fires; full
suite green (356 dual-translation tests passed). Not yet wired into a dashboard endpoint/route —
that consumption step (analogous to TASK-611 reading `synthesis.py`'s output) is a future task,
out of scope per this task's own Files list.

**Also completed 2026-07-14:** **TASK-618** (Inject error exercises into Practice Engine sessions)
— `services/dual_translation/cards.py` gained `select_error_exercises_for_practice`, which
materialises due cards (idempotent), fetches due `dt_card` rows **scoped to the session's L2**
(`dt_card` has no language column, so scope resolves through
`profile_entry_id → dt_error_profile_entry.l2_language_id` — a JA practice session never surfaces
a ZH card), interleaves them by subtype, and caps the count at
`min(MAX, ceil(FRACTION × normal_items))` (env knobs `DT_PRACTICE_ERROR_CARD_MAX`=3,
`DT_PRACTICE_ERROR_CARD_FRACTION`=0.34, matching the `DT_ERROR_CARD_INTERLEAVE_EVERY` env
convention). `services/practice_session_service.py`'s `get_session` now spreads those
**non-sense-linked** items evenly through the RPC's normal items via a new `_interleave_extras`
helper — best-effort (a remediation hiccup never breaks the session) and only into a *non-empty*
session (an empty practice session stays empty; `GET /next` remains the surface for a due queue
with no accompanying practice). The legacy `get_or_create_daily_session` shape and the v1
practice player (`static/js/session/players/practice.js`) both **skip** `is_error_exercise` items
the same way they skip gate/stress markers — the error-card *renderer* in the practice player is
the tracked follow-up (the cards still ride in the payload so that follow-up and API-level
verification see them). 12 new unit tests (`tests/test_practice_error_card_injection.py`,
`tests/test_dual_translation_cards.py`); full suite green (951 passed / 1 skipped, no regressions).

## Recently confirmed complete (this audit, 2026-07-13)

Verified via codebase inspection + live Supabase `list_tables` check — not previously marked done:

- **Practice Engine Merger — TASK-101–110, TASK-112** (11 of 12 tasks). `dim_exercise_types`,
  `dim_practice_modes`, `practice_unified_score`, `get_practice_session` (both modes), `auto`
  dispatch, `/api/practice/session` + `/attempt` routes, deprecation wrappers, and the nightly
  `_refresh_exercise_time_estimates` cron are all live. **TASK-111** (parity tests) was the last
  open item — now closed as **Won't Do / obsolete** (see below). The epic is complete.
- **Study Plans — TASK-201–219** (19 of 20 tasks). All `phase13_*` migrations applied and
  confirmed live (`user_study_plans`, `weekly_plan_states`, `dim_study_plan_templates`, etc. all
  populated); `services/study_plan_service.py`, `routes/study_plan.py`, the
  `study_plan_weekly_recompute` cron, and `Config.STUDY_PLAN_ENABLED` (defaults `True`) are all
  wired. **TASK-220** (deprecation cleanup) closed 2026-07-14 — the epic is complete.
- **Dual Translation — TASK-609** (`dt_error_profile_entry` migration). Confirmed applied live
  (table exists with correct schema, 0 rows pending the TASK-610 pipeline that populates it).

Full detail for these tasks lives in `archive/practice-merger.tasks.md`,
`archive/study-plans.tasks.md`, and `archive/dual-translation.tasks.md` (each carries an audit
banner at the top).

**Security note (incidental finding, not a task list item):** the live Supabase advisor flagged
41 tables — including all `dt_*` tables — with Row Level Security **disabled**, exposing them to
the anon/authenticated Supabase client keys. This was not remediated (enabling RLS without
policies would break access); flagging here for the user to decide on a fix and policies.

## All Tasks

### Practice Engine Merger — COMPLETE
Full spec: [[tasklist/archive/practice-merger.tasks]]. Implements [[decisions/ADR-007-merge-exercises-vocab-dojo]]. Feature is live in production. No open tasks remain.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-111 | practice-engine | Parity tests — Jaccard ≥ 0.70 | ~~[ ]~~ Won't Do (obsolete) | M | TASK-110 (done) |

**TASK-111 closed 2026-07-13 as obsolete — not implemented.** The parity test was designed as a
*pre-cutover* safety net: run the old independent `get_ladder_session` / `get_exercise_session`
implementations against the new `get_practice_session` and prove Jaccard ≥ 0.70 before
decommissioning the old ones. That window closed on 2026-05-21 when TASK-110
(`phase12_deprecation_wrappers.sql`) replaced both legacy RPC bodies with **thin wrappers that call
`get_practice_session` internally**. There is no longer an independent old implementation to diff
against — the test would compare `get_practice_session` to a wrapper of itself (Jaccard ≈ 1.0 by
construction), yielding false confidence rather than real coverage. It also can't run in CI (the
pytest harness fully mocks Supabase; it would need live staging creds). The regression evidence it
was meant to produce has been supplied by ~2 months of production traffic without rollback.
Resurrecting the pre-merger RPC bodies from git history to get a meaningful diff was judged not
worth the effort for a shipped, stable feature.

### Study Plans — COMPLETE
Full spec: [[tasklist/archive/study-plans.tasks]]. Implements [[decisions/ADR-008-study-plan-orchestration-layer]]. Feature is live in production (`STUDY_PLAN_ENABLED=True`). No open tasks remain.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-220 | study-plans | Deprecation cleanup — drop `get_exercise_session`/`get_ladder_session` wrappers, 302 legacy routes | [x] Done (2026-07-14) | M | TASK-219 (done) |

**TASK-220 closed 2026-07-14.** `phase17_drop_deprecation_wrappers.sql` drops both wrapper RPCs (`phase12_deprecation_wrappers.sql` moved to `migrations/archive/`). `/api/exercises/session` and `/api/vocab-dojo/session` now 302 to `/api/practice/session` (`auto` / `acquisition` mode). The last live `get_ladder_session` RPC caller (the vocab-dojo route) and the `get_exercise_session_service` alias + shim were removed; grep of `*.py` is clean. The two standalone pages (`/exercises`, `/vocab-dojo`) were retired (routes, templates, and the Vocab Dojo nav link removed) — the unified `/session` Practice player is the sole live surface.

### Exercise Generation v2
Full spec: [[tasklist/archive/exercise-generation-v2.tasks]]. Implements [[features/exercise-generation-v2]]. TASK-515 (top-1,000 × 3-language batch run) is the integration gate most other rows depend on transitively.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-510 | exercise-generation-v2 | Slug health cron + fail-closed batch judges | [x] | S | TASK-501 |
| TASK-512 | exercise-generation-v2 | Consolidation — ladder is the sole vocab generator | [x] | M | TASK-501 |
| TASK-513 | exercise-generation-v2 | Transcript mining as a P1 sentence source | [x] | M | TASK-512 |
| TASK-514 | exercise-generation-v2 | Robustness: non-destructive regen, P1 retry, matrix-gated L4 | [x] | M | TASK-504 |
| TASK-515 | exercise-generation-v2 | Batch run — top 1,000 senses × EN/ZH/JA | [~] | L | 504–511, 513, 514, 519 |
| TASK-516 | exercise-generation-v2 | Deterministic generators (def-match, jumbled, readings, tone) | [x] | L | 503, 506 |
| TASK-517 | exercise-generation-v2 | Coverage check + batch report + queue drain | [x] Done (2026-08-11) | M | 504, 511 |
| TASK-518 | exercise-generation-v2 | Per-sense legacy exercise dedupe | [x] | S | TASK-515 |
| TASK-519 | exercise-generation-v2 | Multi-nl content rules (`content.nl` keyed maps) | [x] | S | TASK-501 |
| TASK-520 | exercise-generation-v2 | Prompt split — L4 + L8 out of P3 monolith | [x] Done (2026-08-11) | M | TASK-515 |
| TASK-521 | exercise-generation-v2 | Sense embeddings (pgvector) | [~] | M | TASK-501 |
| TASK-522 | exercise-generation-v2 | `synonym_antonym_match` + `word_family` generators | [x] Done (2026-08-11) | L | 504, 521 |
| TASK-523 | exercise-generation-v2 | Collocation grounding for L5/L8 | [x] Done (2026-08-11) | M | TASK-515 |
| TASK-524 | exercise-generation-v2 | Sentence-tier hard gate | [x] | S | TASK-513 |
| TASK-525 | exercise-generation-v2 | tl_nl uniqueness judge | [x] Done (2026-08-11) | S | TASK-501 |
| TASK-526 | exercise-generation-v2 | Traditional-script serve toggle (practice surfaces) | [~] | M | 509, 515 |
| TASK-527 | exercise-generation-v2 | JA `particle_selection` generator + judge | [x] Done (2026-08-11) | M | 508, 515 |
| TASK-528 | exercise-generation-v2 | ZH `classifier_match` as ladder L4 | [x] | M | TASK-504 |
| TASK-529 | exercise-generation-v2 | `reading_to_kanji` / `pinyin_to_hanzi` + component table | [x] Done (2026-08-11) | M | TASK-516 |
| TASK-530 | exercise-generation-v2 | JA counter drill (助数詞) + `counter_match` | [~] | L | TASK-504 |
| TASK-531 | exercise-generation-v2 | Audio at scale (L1 + listening) | [~] | M | TASK-515 |
| TASK-532 | exercise-generation-v2 | `cloze_typed` free input (normalised match) | [x] Done (2026-08-11) | M | TASK-515 |
| TASK-533 | exercise-generation-v2 | `timed_speed_round` serve-time composer | [x] Done (2026-08-11) | M | TASK-515 |
| TASK-534 | exercise-generation-v2 | Exercise-type effectiveness view | [?] | M | 515 + launch data |
| TASK-535 | exercise-generation-v2 | Thompson-sampling type tie-breaker | [?] | L | TASK-534 |
| TASK-536 | exercise-generation-v2 | Per-user format prefs + item retirement | [?] | M | TASK-534 |
(TASK-537–540, the ladder numeric-key output contract, closed 2026-08-11 — see the
note under Summary. Removed from this table per the "incomplete work only" rule above;
full record in [[tasklist/ladder-numeric-keys.tasks]].)

### Dual Translation
Full spec: [[tasklist/archive/dual-translation.tasks]]. Implements [[features/dual-translation]]. Stage 1 (grading MVP) and Stage 4 (localisation) are done; remaining work is Stage 2 (error synthesis) and Stage 3 (spaced remediation).

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-601 | dual-translation | Budget guardrail + cost dashboard hooks | [x] | S | TASK-600 (done) |
| TASK-610 | dual-translation | Mistake gate + deterministic subtype clustering + promotion | [x] | L | TASK-609 (done) |
| TASK-611 | dual-translation | Error-profile dashboard endpoint + UI | [x] Done (2026-07-14) | M | TASK-610 (done) |
| TASK-612 | dual-translation | Migration — `dt_card`, `dt_card_review` | [x] Written 2026-07-14, **APPLIED LIVE 2026-08-21** (TASK-731) | S | TASK-609 (done) |
| TASK-614 | dual-translation | FSRS scheduling (reuse) + interleaving + review endpoints | [x] Backend 2026-07-14; **latent until 2026-08-21** — target tables did not exist | M | TASK-613 (done) |
| TASK-615 | dual-translation | Recurrence-reduction instrumentation | [x] Code 2026-07-14; **first real input 2026-08-21** — `dt_card_review` did not exist before | S | TASK-614 (done) |
| TASK-618 | dual-translation | Inject error exercises into Practice Engine sessions (non-sense-linked) | [x] Backend 2026-07-14; **renderer landed 2026-08-21** (TASK-731) | M | TASK-614 (done) |
| TASK-731 | dual-translation | DT remediation infrastructure — apply migration, schedule synthesis, build card renderer | [x] Done (2026-08-21) | L | TASK-612/614/618 |

### Evidence-First Grading (Dual Translation v2)
Full spec: [[tasklist/archive/evidence-first-grading.tasks]]. Implements [[algorithms/evidence-first-grading.tech]] per [[decisions/ADR-019-evidence-first-scoring]]. TASK-633–649 are a code-review hardening batch (filed 2026-07-13) on the TASK-624/625/626 work — recommended **before** TASK-627 continues, since TASK-640/641 fix integrity bugs in the TASK-622 regression gate itself. Both are now done (2026-07-16); TASK-641 leaves a hand-off note on TASK-627 pinning the rubric-v5 scoring key names + values. **The whole batch is closed as of 2026-08-10** — the last five rows (638/642/645/647/648) were a status reconciliation, not new code. TASK-629's owed live apply also landed that day, so the feature has **no open rows**.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-638 | evidence-first-grading | Fix empty-correction dangling explanation text | [x] Done (2026-08-10) | XS | — |
| TASK-642 | evidence-first-grading | Cache active rubric/taxonomy config on grading hot path | [x] Done (2026-08-10) | S | — |
| TASK-645 | evidence-first-grading | Remove dead re-normalization in tier-0 full-marks gate | [x] Done (2026-08-10) | XS | — |
| TASK-646 | evidence-first-grading | Migration-authoring guidance: lock hold time on backfills | [x] Done (2026-07-16) | XS | — |
| TASK-647 | evidence-first-grading | Replace hand-rolled eval retry loop with tenacity | [x] Done (2026-08-10) | S | — |
| TASK-648 | evidence-first-grading | Delete stale severity comment + dead parameters | [x] Done (2026-08-10) | XS | — |
| TASK-649 | evidence-first-grading | Wiki hygiene — status frontmatter, dates, evaluations category | [x] Done (2026-07-16) | XS | — |
| TASK-628 | evidence-first-grading | Detector/Verifier cascade restructure | [x] | XL | TASK-627 (done) |
| TASK-629 | evidence-first-grading | Band descriptors v3 rewrite | [x] Done (2026-08-10) | L | TASK-627 (done) |
| TASK-630 | evidence-first-grading | Explainer pass — instance Application layer | [x] | M | TASK-628 |
| TASK-631 | evidence-first-grading | Result UI v2 — highlights, "because" lines, next focus | [x] | L | TASK-630 |
| TASK-632 | evidence-first-grading | Final eval + wiki reconciliation | [x] | S | TASK-631 |

### Daily Session Hardening
Full spec: [[tasklist/archive/daily-session-hardening.tasks]]. Remediates findings F1–F16 from [[algorithms/daily-session-implementation-analysis]]. TASK-700–702 are the scheduling-correctness tier and unblock everything user-visible.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-701 | daily-session-hardening | Real practice timing → weekly minute counters advance | [x] | M | — |
| TASK-702 | daily-session-hardening | Surface + reduce hydration shortfalls | [x] | M | — |
| TASK-703 | daily-session-hardening | Interleave the session queue | [x] | M | TASK-701 |
| TASK-704 | daily-session-hardening | Retry slots in the plan path (ADR-006) | [x] | S | TASK-702 |
| TASK-705 | daily-session-hardening | Make build_daily_session same-day-safe | [x] | S | — |
| TASK-706 | daily-session-hardening | Advisory lock actually guards the weekly cron | [x] | S | — |
| TASK-707 | daily-session-hardening | Legacy fallback correctness (type labels + ELO band) | [x] Done (2026-07-20) | S | — |
| TASK-709 | daily-session-hardening | Runner UX/a11y hardening | [x] Done (2026-08-07) | S | — |
| TASK-710 | daily-session-hardening | Consolidate the duplicated greedy pass | [x] Done (2026-08-07) | S | 702, 704, 705 |
| TASK-711 | daily-session-hardening | Document the plannable-type boundary | [x] Done (2026-08-07) | XS | product decision (taken) |
| TASK-712 | daily-session-hardening | Day-boundary timezone decision | [x] Done (2026-08-07) | XS | product decision (taken) |
| TASK-713 | daily-session-hardening | Wiki truth reconciliation (Phase 13) | [x] Done (2026-08-07) | S | — |
| TASK-714 | daily-session-hardening | `flashcards` + `dual_translation` as plannable surfaces | [x] Done (2026-08-07) | L | TASK-711 (done) |
| TASK-715 | daily-session-hardening | Tier-scaled dictation transcript cap | [x] Done (2026-08-07) | M | TASK-711 (done) |
| TASK-716 | daily-session-hardening | Local-day boundary via plan timezone | [x] Done (2026-08-07) | L | TASK-712 (done) |

**The Daily Session Hardening feature (TASK-700–716) is now fully closed.** TASK-701's owed
live verification was closed 2026-08-07 via a rollback-only DB check (24 × 25 s attempts →
`practice_completed_acq_sec 0 → 600`, `_min 0 → 10`). TASK-711 and TASK-712 were unblocked by user
decisions on 2026-08-07, producing [[decisions/ADR-021-plannable-surface-boundary]] and
[[decisions/ADR-022-local-day-boundary]]; **TASK-714/715/716 were the implementation work those
decisions generated** and landed the same day — applied live and verified against the DB. See
[[tasklist/archive/daily-session-hardening.tasks]] for per-criterion evidence.

### Distractor Judge Calibration

Full spec: [[tasklist/distractor-judge-calibration.tasks]]. Remediates
[[evaluations/distractor-judge-language-divergence-2026-08-16]] — the v4 Likert distractor judge
rejects 30% of zh questions vs 4% of en, and its review-queue channel fires only in English.
TASK-717 is the entry point and is correct regardless of every downstream outcome.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-717 | comprehension-tests | Make the judge's dead prompt slots load-bearing (`keywords`, `type_code`) | [~] | M | — |
| TASK-718 | comprehension-tests | Cross-model judge A/B — judge harshness vs content quality | [x] Done (2026-08-16) | S | TASK-717 (partial — not blocking) |
| TASK-719 | comprehension-tests | Split the rating onto two axes (topical fit / confusability) | [x] Done (2026-08-20) — v7 rows staged, inactive | M | TASK-718 |
| TASK-720 | comprehension-tests | Redefine the review band as explicit uncertainty | [x] Done (2026-08-20) — shipped with TASK-719 | S | TASK-719 |
| TASK-721 | comprehension-tests | Give the 18 generator prompts a distractor specification | [x] Done 2026-08-19 — built and measured, staged INACTIVE (not activated) | M | TASK-717 |
| TASK-722 | comprehension-tests | Rewrite the zh/ja `vocabulary_context` prompts natively | [x] Done 2026-08-17 — applied live | M | — |
| TASK-726 | comprehension-tests | Build the distractor-plausibility gold set | [~] | M | none — this is the blocker |

**Sequencing revised 2026-08-16 by the TASK-718 result.** The zh divergence was the judge, not the
content: swapping zh/ja to `gemini-3.1-flash-lite` takes zh from **32% → 2%**, and under a common
judge zh is the *cleanest* of the three languages (zh 2%, en 4%, ja 6%). Applied live.

But the same run showed the two judges' reject sets are **disjoint** — across 150 questions they
agree on one reject, and all 25 zh distractors qwen rejected were rated 4–5 by gemini. The reject
signal is not merely mis-scaled, it is unvalidated. **A gold set is now the gate on TASK-719 and
TASK-720** and needs a task ID. TASK-721 and TASK-722 depend on none of this and are the best next
work.

The middle band is no longer missing: the model swap alone gives zh and ja band-3 ratings, so
`generation_review_queue` is multilingual without a prompt change. Band 1 has now fired three times
in 1,800 ratings — still rare enough that "the judge does not catch the failure it was built for"
holds in substance.

**Sequencing revised again 2026-08-20 by TASK-719/720.** The axis split was executed ahead of the
gold set on an explicit operator decision, on the ground that the blocker applies to *retuning cut
points* rather than to *asking the judge two questions instead of one*, and the rows are staged so
nothing changes at runtime. The gold set is still the gate — it is now the gate on **activation**
rather than on construction, and the question it has to answer is sharper: is a 22-47% review rate
honest uncertainty or a prompt that made a confident model timid? That question did not exist
before the split; it is the one thing that makes TASK-726 worth finishing. It also learned that
"the judge does not catch also-correct distractors" was **the wrong complaint** — the failure is
simply rare (1/537 on a dedicated axis). TASK-726 remains the best next work, and it is now the
only work between v7 and a rollout decision.

### Test Generation — Fail-Closed Judging (new 2026-08-21)

Full spec: [[tasklist/test-gen-fail-closed-judging.tasks]]. The `batch_mode()` fail-closed guard
(`services/exercise_generation/judges/base.py`, TASK-510) is wired into **exercise** generation
only. Test generation never enters it, so a bulk run with a delisted model slug or a missing
prompt row writes unjudged questions with nothing louder than a log warning — the exact shape of
the two outages the guard was built for. Blocks any large test-generation run.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-727 | comprehension-tests | Wrap both test-gen batch entry points in `batch_mode()` | [x] Done (2026-08-21) | S | — |
| TASK-728 | comprehension-tests | Audit the orchestrator's 15 handlers so `JudgeUnavailable` propagates | [x] Done (2026-08-21) | M | TASK-727 |
| TASK-729 | comprehension-tests | Prove the guard actually fires (batch aborts, writes nothing) | [x] Done (2026-08-21) | M | TASK-728 |
| TASK-730 | comprehension-tests | Measure a 20-test run — cost and wall clock | [x] Done (2026-08-21) | S | TASK-729 |

**All four done 2026-08-21 — the guard is live in test generation and the 20-test number is
measured.** `run()`/`run_batch()` now execute inside `batch_mode()`, five judge-path
`except Exception` handlers re-raise `JudgeUnavailable`, and 14 tests pin it — including the
check that the suite goes **red** when either half of the fix is reverted (handlers removed:
3 end-to-end tests fail; `batch_mode` wrap removed: 4 fail). Thread fan-out: audited, none
exists in `services/test_generation/`, so no `BatchModeThreadPoolExecutor` was needed — but
that is now the assumption a future parallelisation would silently break. Suite 1869 →
**1883 passed, 3 skipped**.

**Measured run: 20/20 tests, $0.175 ($0.00875/test), 3,532 s (2.9 min/test).** Spend is a
non-issue at any plausible scale (~$8.75 per 1,000 tests); wall clock is the constraint
(~49 h per 1,000), and **82% of it is vocabulary enrichment for 16% of the spend**. Judges
are 38.2% of spend and rejected 2 questions in 163 calls. See
[[evaluations/test-gen-20-run-2026-08-21]].

TASK-728 is the substance, not TASK-727: `JudgeUnavailable` is an ordinary exception and five
`except Exception` blocks sit on the judge path, where they would degrade a loud abort into "that
one test quietly failed" — quieter than the bug it replaces. TASK-729 exists because four
guardrails in this codebase were silently inert for months (the exercise-gen v2 batch: NULL
`cost_usd` disarming every budget ceiling, a band-check RPC signature that never existed, an
`asset_type` CHECK rejecting all typed-LLM assets, a per-type audio-field mismatch); a happy-path
test is not evidence that a guard fires.

### Vocabulary-Aware Test Selection (new 2026-09-08)

Full spec: [[tasklist/vocabulary-aware-test-selection.tasks]] · ADR:
[[decisions/ADR-024-vocabulary-aware-test-selection]]. `get_recommended_tests` ranks
on ELO alone and never reads vocabulary; ELO cannot express the measured 448-point
ability spread (88 assigned). Adds a vocabulary coverage term, a guarded
calibration→ELO writer, and a measurement harness.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-744 | vocabulary-aware-test-selection | `selection_tuning` settings table | [x] Done (applied live 2026-09-10) | XS | — |
| TASK-745 | vocabulary-aware-test-selection | `calibration_zipf_to_elo` map | [x] Done — delivered by Calibration TASK-766/765 | S | — |
| TASK-746 | vocabulary-aware-test-selection | `user_skill_rating_adjustments` audit table | [x] Done (applied live 2026-09-10) | XS | — |
| TASK-747 | vocabulary-aware-test-selection | `apply_calibration_to_skill_ratings` guarded writer | [x] Done (applied live 2026-09-10) | M | TASK-746 |
| TASK-748 | vocabulary-aware-test-selection | Vocabulary-aware `get_recommended_tests` | [x] Done (applied live 2026-09-10; **`vocab_weight` raised to 1 on 2026-09-17 — LIVE**) | L | TASK-744 |
| TASK-749 | vocabulary-aware-test-selection | Measurement harness + offline replay | [x] Done (2026-09-10) | M | TASK-747, TASK-748 |
| TASK-750 | vocabulary-aware-test-selection | Per-test-type ELO offsets | [?] Blocked — needs ≥30 first attempts per (language, type) | M | TASK-749 |
| TASK-751 | vocabulary-aware-test-selection | Per-test-type test ELO reseed | [?] Design proposed — awaiting decision | L | — |
| TASK-752 | vocabulary-aware-test-selection | Wire calibration completion to the rating writer | [x] Done (2026-09-10) | S | TASK-747 |
| TASK-779 | vocabulary-aware-test-selection | Repair token-map drift (ja maps → deleted senses) | [x] Done (applied live 2026-09-15) | S | — |
| TASK-780 | vocabulary-aware-test-selection | Multiplicative ELO × coverage scoring (`combine_mode`) | [x] Done (applied live 2026-09-16, **inert**) | M | TASK-748 |
| TASK-781 | vocabulary-aware-test-selection | Replay the three arms (weight 0 / sum / product) | [x] Done (2026-09-17, **neither switch moved**) | M | TASK-780 |

**2026-09-16 — a second switch, also shipped off (TASK-780).**
`selection_tuning.combine_mode` = `'sum'` (default) | `'product'`, where product
scores `(1+e)·(1+v)` — the sum plus the cross term `e·v`, so a candidate wrong on
both difficulty and vocabulary is demoted below one equally wrong on a single
axis. `'sum'` is row-identical to TASK-748 (proven live against a frozen copy of
the old body, 42 user × language pairs, at `vocab_weight` 0 and 1), and
`combine_mode` is inert while `vocab_weight = 0` because that branch never
reaches the ranker. Coverage still counts each **distinct** sense once — the
per-occurrence shape TASK-779 anticipated was considered and dropped. **TASK-781 (done
2026-09-17) answered half of it: `combine_mode` stays `'sum'`** — product scores
0.938 in-band against sum's 0.952, is better on 0 of 21 replayed attempts, and
re-admits unlinked zh tests that sum had cleared out. `vocab_weight` is now the
only live question (0.786 → 0.952 in-band, M5 intact, but n=1 learner). See
[[evaluations/selection-three-arm-replay-2026-09-17]].

**2026-09-17 — SWITCHED ON.** `selection_tuning.vocab_weight` = 1,
`combine_mode` = `'sum'`. Verified live from the recommender's own output rather
than the settings row: **0 unlinked tests served in any zh type** (7-9 of 10
before), `elo_diff` non-monotonic in 6 of 8 (language, type) lists — impossible
on the weight-0 branch, whose final sort *is* `elo_diff ASC` — and still 10
candidates per type, so M5 holds in production. `get_recommended_tests` latency
5-14 ms → 25-69 ms, measured in all three languages. Taken on the TASK-781
replay (0.786 → 0.952 in-band) rather than after a 7-day shadow window, because
rollback is one statement:
`UPDATE selection_tuning SET value = 0 WHERE key = 'vocab_weight';`

**2026-09-10 — built, applied live, switched OFF (superseded by the line above).**
The vocabulary term shipped behind `selection_tuning.vocab_weight = 0`, whose
branch runs the pre-TASK-748 query verbatim. Parity was proven on all 13 users ×
3 languages before applying. Replay:
[[evaluations/selection-replay-2026-09-10]].

### Calibration (open tasks only)

Full spec: [[tasklist/calibration.tasks]]. 23 of 24 done; TASK-765 (apply the
Phase 4 migration) verified live 2026-09-10; TASK-767/768 (blocklist binds every
exercise consumer; 430 definitions repaired at source) done 2026-09-11;
**Phase 5 (TASK-769 - TASK-775, latency) applied live 2026-09-13** - 20 items now
build in 348 ms where twenty singular builds cost ~38 s.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-765 | calibration | Apply the Phase 4 migration | [x] Done (verified live 2026-09-10) | XS | TASK-766 |
| TASK-763 | calibration | Re-tune the cosine ceiling from response data | [?] Blocked — needs real learner traffic | S | TASK-759 |
| TASK-767 | calibration | Make the sense blocklist bind exercise generation and practice | [x] Done (applied live 2026-09-11) | S | TASK-757 |
| TASK-768 | calibration | Repair the blocklisted dictionary rows at source | [x] Done 2026-09-11 (817 → 355; 355 need upstream re-segmentation) | L | TASK-767 |
| TASK-769 | calibration | Grade an answer in one round trip | [x] Done (applied live 2026-09-13) | S | TASK-759 |
| TASK-772 | calibration | Materialise a narrow anchor pool | [x] Done (applied live 2026-09-13) | M | TASK-758 |
| TASK-773 | calibration | Cache the distractor sets | [x] Done (applied live 2026-09-13) | M | TASK-772 |
| TASK-773b | calibration | Stop the bulk builder retrying a short anchor forever | [x] Done (applied live 2026-09-13) | XS | TASK-773 |
| TASK-770 | calibration | Build items in batches | [x] Done (applied live 2026-09-13) | M | TASK-772, TASK-773 |
| TASK-771 | calibration | Prefetch items into a client-side queue | [x] Done 2026-09-13 | S | TASK-770 |
| TASK-774 | calibration | Stop revalidating every token over the network | [x] Done 2026-09-13 (app-wide) | S | — |
| TASK-775 | calibration | Learner-paced advance after a wrong answer | [x] Done 2026-09-13 | XS | TASK-771 |
| TASK-776 | calibration | Drop foils that share a head gloss with the right answer (synonyms) | [x] Done — guard live in `semantic_distractors()`; cache refilled, 0 head-gloss overlaps (verified 2026-10-09) | S | TASK-773 |
| TASK-777 | calibration | Offline LLM synonym judge over the distractor cache | [?] Open question — paused by decision | M | TASK-776 |

### CSV Exercise Authoring (open tasks only)

Full spec: [[tasklist/csv-exercise-authoring.tasks]]. TASK-795–799 done 2026-09-19
(mining split proven byte-identical on 12 ja senses; stage runner, two skills,
typed upload path; 21 unit tests).

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-802 | tooling | ESLint parses `static/js/session/**` as script (`npm run check` exit 1) | [x] Done 2026-10-09 — module override + globals added; `eslint .` 0 errors | XS | — |

### Exercise Generation Cost Reduction (new 2026-09-24)

Full spec: [[tasklist/exercise-gen-cost.tasks]] · ADR:
[[decisions/ADR-028-exercise-gen-cost-under-1c]]. A 2026-09-24 four-agent analysis found
ladder generation makes ~26 LLM calls/sense in en, ~14-16 in zh/ja, and cost is unmeasured
(`llm_calls.cost_usd` is 100% NULL again — same defect class as 2026-08-12). Target: every
exercise for one sense costs < $0.01, measured, at quality non-inferior to a frozen reference
set. Phase 0 (TASK-804–808) gates all later phases.

**2026-09-26: Phase 0 (TASK-804–808) done**, with one real gap: **zh's baseline never ran**
(`data/eval/runs/baseline_zh/` does not exist — only ja and en completed). Result:
[[evaluations/exercise-gen-baseline-2026-09]] — neither language clears the <$0.01/sense target
(ja 3.1-5.9×, en 10.1-10.8× over), and ja additionally FAILs the coverage gate vs. the frozen
reference (45.8% vs. 95% min), driven by a 50% ja sense-failure rate at P1 generation, not an
exercise-quality problem. en's `prompt3_transforms` asset type is 96.4% invalid — the single
most actionable finding, independent of cost. See the tasklist file for full closure notes per
task, including a scorer-adapter bug fixed in `scripts/score_exercise_gen_run.py` along the way
and an open TASK-805 verification gap (budget-ceiling abort was never actually exercised).
Completed rows removed from this table; see [[tasklist/exercise-gen-cost.tasks]] for their full
history. TASK-809 (zh→qwen) is unblocked on dependencies but is largely moot per the ADR-028
2026-09-26 correction (zh generation is already 100% qwen/qwen3.7-plus).

**2026-09-27: Phase 1 (TASK-809–813) scored, see
[[evaluations/exercise-gen-phase1-2026-09]].** TASK-809 (no-op, confirmed), TASK-810, TASK-811,
and TASK-813 done; rows removed from this table. TASK-812 is In Progress (cache-token logging
shipped and confirmed non-zero on real qwen calls; the stable-prefix reorder itself is deferred).
en's calls-mean $/sense fell 73.4% on the same senses vs. baseline_en; ja's rose 10.2% on the
same completed senses (more senses now complete at all, which is a reliability win but reads as
a cost regression). zh got its first-ever run and is now the zh reference set going forward.
Open question (b) partially answered: OpenRouter prompt caching does engage for qwen calls
without any reorder (ja 18,304 cached tokens, zh 4,992) but not reliably (en: 0 on the same
model) — and a new, larger finding surfaced: qwen/qwen3.7-plus reasoning-token volume
(85-90% of completion tokens on the highest-cost tasks) is now the largest identified remaining
cost driver, not yet addressed by any filed task.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-812 | exercise-gen-cost | Stable-prefix ordering + cache-token logging + judge `max_tokens` caps | [~] In Progress — cache-token logging done 2026-09-27, reorder deferred | M | TASK-804 |
| TASK-814 | exercise-gen-cost | Collapse A/B variant doubling (13 of 18 sites) | [?] Blocked — bundle failed non-inferiority 2026-10-03; attribution pending clean reasoning-off/bundle-off eval (needs OpenRouter credit) | L | TASK-808 |
| TASK-815 | exercise-gen-cost | Bundle generation call (P2+P3+L4+typed) | [?] Blocked — bundle failed non-inferiority 2026-10-03; attribution pending clean reasoning-off/bundle-off eval (needs OpenRouter credit) | XL | TASK-814 |
| TASK-816 | exercise-gen-cost | Bundle judge call (7 render judges → 1; P1 sentence judge stays separate) | [?] Blocked — bundle failed non-inferiority 2026-10-03; attribution pending clean reasoning-off/bundle-off eval (needs OpenRouter credit) | L | TASK-815 |
| TASK-817 | exercise-gen-cost | Model bake-off — qwen arms zh/ja, any-model arms en | [?] Blocked — Phase 3, user: do not do Phase 3 | M | 806, 807 |
| TASK-818 | exercise-gen-cost | Batch API backfill (OpenRouter Batch, ~50% off, 24h SLA) | [?] Blocked — Phase 3, user: do not do Phase 3 | M | 809, 815 |
| TASK-857 | exercise-gen-cost | Flip production to recommended reasoning config (budget; JA/EN 1024, ZH 2048) | [x] Done (code default switched 2026-10-09; rollback `LADDER_QWEN_REASONING=on`) | XS | 856 |
| TASK-858 | exercise-gen-cost | Re-run arm F (en on gemini-3.5-flash-lite) | [?] Blocked — OpenRouter credit | S | none |
| TASK-859 | exercise-gen-cost | Re-test bundle mode with budget reasoning | [ ] | M | 856 |
| TASK-860 | exercise-gen-cost | Coverage-metric variance study (control-vs-control) | [ ] | M | none |
| TASK-861 | exercise-gen-cost | Apply llm_calls_cost_instrumentation / exercise_gen_en_p2_p3_off_sonnet / ladder_ja_cloze_judge_slug_fix migrations (user) | [x] Done | XS | none |

**Open questions carried from the ADR:** (a) whether the qwen-only rule extends to zh/ja
*judges* (current evidence says no — qwen has been the outlier judge model twice); (b) whether
OpenRouter's prompt caching / Batch API cover the qwen models — **partially answered
2026-09-27:** prompt caching does engage for qwen without any deliberate reorder (ja: 18,304
cached tokens in the Phase 1 run; zh: 4,992) but is not reliable (en: 0 cached tokens on the same
model/tasks) — see [[evaluations/exercise-gen-phase1-2026-09]] §5; Batch API coverage still
unknown; (c) how to attribute Claude-Code-subagent generation cost, currently $0-logged; (d)
**new 2026-09-27:** qwen/qwen3.7-plus reasoning cannot be fully disabled and burns 85-90% of
completion tokens as `reasoning_tokens` on the highest-volume tasks — now the largest identified
remaining cost driver, unaddressed by any filed task.

### jev Answer-Entailment Judge (new 2026-09-26)

Full spec: [[tasklist/jev-entailment-judge.tasks]] · ADR:
[[decisions/ADR-030-jev-entailment-judge-backend]]. TASK-830–833 and TASK-835 done (client, flag-gated
backend with LLM fallback and shadow mode, cutoff calibration, shadow window, default flipped to `jev`). Production behaviour is
unchanged until `ENTAILMENT_JUDGE_BACKEND` is set.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-834 | answer-entailment-judge | Human confirmation of the entailment gold (22-item sheet; model-adjudicated 300 done) | [~] | S | — |

### DT Taxonomy v6 (new 2026-09-28, finalised 2026-10-04)

Full spec: [[tasklist/dt-taxonomy-v6.tasks]] · ADR: [[decisions/ADR-031-dt-taxonomy-v6-merge]] (proposed).
Critical path 837 → 838 → 845 → 846 → 850 → 853 → 854 (joined by 841 → 849, 847 → 849 and 836/842 → 852 → 853). User decisions 2026-10-04: variant renamed `false_synonym`; one-time rewrite of all history to v6 at cutover (snapshot + restore); ja `script_choice` rows deleted.
Native review (839/840) runs in parallel and does not gate cutover (v5 precedent, ADR-019).

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-838 | dt-taxonomy-v6 | Author v6 glosses, Rule templates, word_choice variant templates (AI draft) | [x] (EN user review pending) | L | TASK-837 |
| TASK-841 | dt-taxonomy-v6 | Taxonomy version pin (`DT_TAXONOMY_VERSION`) + grader-side v5 alias for rubric exemplars | [x] | S | TASK-837 |
| TASK-846 | dt-taxonomy-v6 | Variant-aware Rule templates + explainer context | [x] | S | TASK-845 |
| TASK-854 | dt-taxonomy-v6 | Post-cutover verification (1 week); snapshot retirement moot (history deleted, no snapshot tables). Owed first: worker restart + deploy, then one test grade per L2 | [ ] | S | TASK-853 (done 2026-11-14) |
| TASK-970 | dt-taxonomy-v6 | Rewrite `business-rules/translation-error-taxonomy.md` for v6 (page carries only a banner) | [ ] | S | TASK-853 |
| TASK-855 | dt-taxonomy-v6 | (Optional) jev bucket question flow for DT grading | [?] | XL | TASK-853; jev porting of `pending` buckets; new ADR |
| TASK-862 | dt-taxonomy-v6 | Bug: `_decode_error` drops errors with an invalid `category` index (derive from subtype) | [x] (local; not deployed) | S | none |

### Daily Session Modules (new 2026-10-12)

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-863 | session-modules | Migration: `user_study_plans.excluded_modules text[]` + CHECK (amended 2026-10-13: + `budget_scope`, `new_words_per_day`, weekly_plan_states budget columns, relaxed shares CHECK, `dim_languages.new_word_minutes_est`, SQL helpers, redefined `compute_weekly_plan_persist`) | [x] | S | none |
| TASK-864 | session-modules | Tier B: `apply_module_exclusions` + `compute_weekly_plan` wiring (amended 2026-10-13 (b): practice pool + review share, in-budget acquisition minutes, `tests_only` tail target, derived shares, no scale-up) | [x] | M | TASK-863, TASK-870, TASK-874 |
| TASK-865 | session-modules | Tier C: `build_daily_session` honours `excluded_modules` (+ SQL test) (amended 2026-10-13 (b): one pool, reviews first then whole new words, unused minutes return to tests) | [~] | M | TASK-863, TASK-874 |
| TASK-866 | session-modules | API: GET/PUT `excluded_modules`, validation, immediate week recompute + today rebuild (amended 2026-10-13 (b): + `budget_scope`, `new_words_per_day`, `typical_day`, `governor`, `forecast`) | [x] | M | TASK-864, TASK-865, TASK-874 |
| TASK-867 | session-modules | Session runner speed-round gate + legacy fallback filter | [x] | S | TASK-865 |
| TASK-868 | session-modules | Settings UI "Daily session" card (was "Daily session modules") + i18n (en/zh/ja/es) (amended 2026-10-13 (b): layout resolved, Option A single card with stacked sections; forecast + typical-day text) | [x] | M | TASK-866 |
| TASK-869 | session-modules | Live rollout: apply migrations + e2e check (user-approved) (amended 2026-10-13 (b): covers new columns, six migrations in order) | [ ] | S | TASK-863–868, TASK-870–874 |
| TASK-870 | session-budget-settings | Per-language `minutes_per_new_word` estimate in `_refresh_exercise_time_estimates` (default 3.0; `dim_languages.new_word_minutes_est` + `get_minutes_per_new_word`) | [x] | S | TASK-863 |
| TASK-871 | session-budget-settings | Ladder intake rework: per-local-day governed new-word quota; Queue A1 test/word-quiz unknowns → A2 calibration wrongs → B pre-teaching; one-off rebuild on unobtainable words | [x] | M | TASK-863, TASK-864, TASK-865, TASK-874 |
| TASK-872 | session-budget-settings | Accrue `new_words_completed` + tail stats (`record_session_progress` gains `p_sense_id`, `p_is_tail`); serve the optional tail (`tail`, `tail_queue`, "Keep going?" prompt) | [x] | M | TASK-863, TASK-871, TASK-874 |
| TASK-873 | session-budget-settings | Calibration BKT evidence at `/end` (definition mode only, batch RPC, no ladder side effects) + single-wrong-answer admission to Queue A2 below test/word-quiz evidence | [x] | M | TASK-871 |
| TASK-874 | session-budget-settings | Review-load governor (backlog thresholds T / 2T) and review forecast (`review_governor_state`, `new_words_effective`, `review_forecast_min_per_day`) | [x] | S | TASK-863 |

### Security Hardening (new 2026-10-14)

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-875 | security-hardening | LIVE-DB: close self-escalation and balance forgery on `users`, `user_tokens`, `user_reports` (full client write revoke, drop `users_admin_all`; S1, S4, S9) | Done (applied live 2026-11-11) | M | — |
| TASK-876 | security-hardening | LIVE-DB: enable RLS and revoke client access on the 32 unprotected tables (S2) | Done (applied live 2026-10-14) | S | — |
| TASK-877 | security-hardening | LIVE-DB: function-grant hardening, REVOKE/GRANT per function + pinned search_path, groups A/B/C (S3, S5-S8, S13, S17) | Done (applied live 2026-10-14) | L | — |
| TASK-878 | security-hardening | Read-only tampering check on study-plan minutes before debugging the minutes bug | [ ] | S | TASK-877 |
| TASK-879 | security-hardening | LIVE-DB: analytics views to invoker, drop client grants incl. `vw_exercise_type_effectiveness` (S11) | Done (applied live 2026-10-14) | M | TASK-876 |
| TASK-880 | security-hardening | LIVE-DB: lock down client-writable progress tables + default privileges (S10, S12) | Done (applied live 2026-11-11) | M | TASK-875, TASK-877 |
| TASK-881 | security-hardening | Regression guard: static migration lint, catalog ACL/RLS test, `migrations/CLAUDE.md` rule | Done | M | TASK-875, TASK-876, TASK-877 |
| TASK-882 | security-hardening | Route hardening: no answer keys pre-submit, server-side duration caps, bounded results (S14, S15; policy parts LIVE-DB) | Done (applied live 2026-11-11) | L | TASK-876, TASK-880 |
| TASK-883 | security-hardening | Remove anon-client fallback in `routes/users.py`, delete dead `payment_service` factory (S17) | Done | S | TASK-877 |
| TASK-884 | security-hardening | Rate limiting on LLM and auth endpoints (S16) — **Deferred**: potential future improvement, not implemented | Deferred | L | — |
| TASK-885 | weekly-minutes | LIVE-DB (apply gated): `study_time_ledger` table + `credit_study_time` + `get_weekly_study_seconds` | [x] Done (live objects verified 2026-11-23: `study_time_ledger`, `credit_study_time`, `get_weekly_study_seconds`) | M | — |
| TASK-886 | weekly-minutes | Idempotent current-week backfill script for the ledger (LIVE-DB, apply gated) | Done (repo) — awaiting live apply approval | M | TASK-885 |
| TASK-887 | weekly-minutes | SQL tests for ledger, credit function, week attribution and backfill | Done | M | TASK-885, TASK-886 |
| TASK-888 | weekly-minutes | `services/study_time.py`: caps, clamp, best-effort credit wrapper, weekly summary | Done | S | — |
| TASK-889 | weekly-minutes | Credit tests and classifier/counter drills from measured duration | Done | S | TASK-888 |
| TASK-890 | weekly-minutes | Credit every vocabulary practice attempt (in or out of a session) | Done | S | TASK-888 |
| TASK-891 | weekly-minutes | Flashcard and dual-translation endpoints accept and credit `active_ms` | Done | M | TASK-888 |
| TASK-892 | weekly-minutes | Study Plan reader: learner-local week everywhere + `weekly_study` response field | Done | M | TASK-888 |
| TASK-893 | weekly-minutes | Client active-time helper; flashcards and dual translation send `active_ms` + `client_event_id` | Done | M | — |
| TASK-894 | weekly-minutes | Audit: every test and drill client sends `started_at` and `finished_at` | Done | S | — |
| TASK-895 | weekly-minutes | Study Plan page: "Studied this week: X / Y min" + breakdown, i18n en/zh/ja/es | Done | M | TASK-892 |
| TASK-896 | weekly-minutes | Integration, wiki sync and rollout (live apply approval-gated) | [ ] | M | TASK-885..895 |
| TASK-899 | practice-extra-rounds | Apply practice_review_ahead.sql live and smoke-test (LIVE-DB, approval-gated) | [ ] | S | TASK-898 |
| TASK-900 | test-sentence-references | Transcript preamble audit and cleanup (LIVE-DB, approval) | Done (repo) | S | — |
| TASK-901 | test-sentence-references | Migration: test_sentences, test_sentence_references, dt_passage range columns (LIVE-DB) | [x] Done (live 2026-10-30; tables and `dt_passage.sentence_start/end` verified 2026-11-23) | S | TASK-900 |
| TASK-902 | test-sentence-references | Segmenter backfill `build_test_sentences.py` | Done (repo) | M | TASK-901 |
| TASK-903 | test-sentence-references | Runner `sentence_ref_runner.py` + validators + tightness | Done (repo) | L | TASK-902 |
| TASK-904 | test-sentence-references | Skill `sentence-reference-authoring` (Sonnet authors, two arms) | Done (repo) | S | TASK-903 |
| TASK-905 | test-sentence-references | Skill `sentence-reference-review` (blind back-translation first; Opus sample) | Done (repo) | S | TASK-903 |
| TASK-906 | test-sentence-references | Upload path `upload_sentence_references.py` | Done (repo) | S | TASK-901, TASK-903 |
| TASK-907 | test-sentence-references | Two-arm pilot, 30 tests/language, evaluation page, tightness floor | Done (repo) | M | TASK-904, TASK-905, TASK-906 |
| TASK-908 | test-sentence-references | Full run, all active tests, first L1 set; retire covered dt_passage rows | [~] ja/zh → en done live 2026-11-17; en → zh deferred | L | TASK-907, TASK-901 live |
| TASK-909 | test-sentence-references | Sentences endpoint, passage-from-sentences, primed-window selector | Done (repo) | M | TASK-901 |
| TASK-910 | test-sentence-references | Grader target words → per-word contextual_use evidence | Done (repo) | M | TASK-909 |
| TASK-911 | test-sentence-references | Preview and cloze use `test_sentences` | Done (repo) | S | TASK-902 |
| TASK-1032 | test-sentence-references | Clean English glosses out of 15 Chinese transcripts | Won't Do (glosses intended, developer 2026-11-17) | S | — |
| TASK-1033 | test-sentence-references | Two agreeing reviews override the tightness floor (ADR-050) | Done (DB changes live), Python deploy pending | S | TASK-909 |

### New-Word Drill (new 2026-11-09)

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-912 | new-word-drill | Migration: intro columns, attempt source 'intro', quota default 10 (LIVE-DB, approval) | Done | S | — |
| TASK-913 | new-word-drill | SQL: intro RPCs, ladder-pool exclusion, admission gate, R2 demotion → full intro restart | Done | L | TASK-912 |
| TASK-914 | new-word-drill | Shared drill engine extracted from prestudy (criterion counting) | Done | M | — |
| TASK-915 | new-word-drill | Server: intro block builder + POST /api/practice/intro/complete | Done | M | TASK-913, TASK-914 |
| TASK-916 | new-word-drill | Session player, practice-mode split, i18n | Done | M | TASK-915 |
| TASK-917 | new-word-drill | Admission creates intro rows; relaxed supply gate | Done | S | TASK-913 |
| TASK-918 | new-word-drill | Prestudy words enter the drill; overload notice and choice | Done | M | TASK-917 |
| TASK-919 | new-word-drill | Time estimate and review governor count intro load | Done | S | TASK-915 |
| TASK-920 | new-word-drill | Feature flag and rollout (LIVE-DB, approval) | Done | S | TASK-912..919 |
| TASK-921 | new-word-drill | Measurement script and baseline | Done | S | TASK-920 |
| TASK-975 | new-word-drill | Never-taught words met in practice start the drill (ADR-046) | Done | S | TASK-915 |
| TASK-922 | new-word-drill | Practice attempts move the ladder (ladder_apply_progress, ADR-041) | Done | M | — |
| TASK-923 | new-word-drill | Practice player runs gate/stress-test batteries | Done | M | TASK-922 |
| TASK-924 | new-word-drill | Drill cleanups: atomic commit, spacers, shared counting | Done | M | TASK-915 |

### Latency (new 2026-11-11)

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-925 | latency | `tz_names` lookup in `resolve_plan_timezone`; duplicate/FK indexes; RLS initplan (LIVE-DB, approval) | Done (applied live) | S | — |
| TASK-926 | latency | Per-request cache for the `user_study_plans` row | Done | M | — |
| TASK-927 | latency | Memoise new-word state; cache `dim_test_types` minutes map | Done | S | TASK-926 |
| TASK-928 | latency | Compression + content-hashed, long-cached static files | Done | S | — |
| TASK-929 | latency | Remove browser start-up waterfalls | Done | M | TASK-928 |
| TASK-930 | latency | Daily-session read merges (ADR-043 option B; one-RPC option A deferred) | Done (applied live) | L | TASK-926 |
| TASK-931 | latency | Keep content-generation batch jobs off learners' hours | [ ] | S | — |
| TASK-932 | latency | Consolidate multiple permissive RLS policies (LIVE-DB, developer applies) | Done (applied live) | M | TASK-925, TASK-875, TASK-880, TASK-882 |
| TASK-933 | latency | Trim render-blocking fonts and CSS in base.html | Done | S | — |
| TASK-934 | latency | Stop late-loading sections from pushing the page down (CLS) | [ ] needs layout decision | S | — |

### DT Single-Call Grader (ADR-044) — NEW 2026-11-14
Full spec: [[tasklist/dt-single-call-grader.tasks]]. Implements [[decisions/ADR-044-dt-single-call-generative-grader]]. Grader and tests are built; as of 2026-11-14 the migration is applied and taxonomy v6 is active in production, but the code is not deployed and workers are not restarted.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-935 | dt-single-call-grader | `dt_grading_assets.sql` (seven columns + `dt_grading_call`): APPLIED 2026-11-14; post-deploy checks on a graded submission remain | [~] | XS | — |
| TASK-936 | dt-single-call-grader | Shadow run of the single-call grader on real submissions | [?] skipped when the grader was turned on; owner to choose reverse shadow, manual read of first live grades, or drop | M | TASK-935 |
| TASK-937 | dt-single-call-grader | Enable `DT_SINGLE_CALL_GRADER` in production | [~] defaults on in repo (2026-11-14); v6 live in DB; worker restart, deploy + live checks remain | S | TASK-935 |
| TASK-938 | dt-single-call-grader | Native-speaker review of explanations and hint templates | [?] no reviewer named | M | TASK-936 |
| TASK-939 | dt-single-call-grader | Guided self-repair UI (design option 2) | Superseded by TASK-952–974 | XL | TASK-935, TASK-937 |
| TASK-940 | dt-single-call-grader | Re-use a learner's own erroneous sentences in daily practice | Superseded (daily `dt_repair` block, TASK-956/958/964) | L | TASK-935, TASK-939 |
| TASK-941 | dt-single-call-grader | Keep whole-sentence spans/corrections out of cloze cards; check synthesis use of model confidence/source | [ ] | S | TASK-935 |

### DT Guided Self-Repair (design option 2, ADR-045) — NEW 2026-11-14
Full spec: [[tasklist/dt-guided-self-repair.tasks]] · [[features/dt-guided-self-repair.tech]] · [[decisions/ADR-045-dt-guided-self-repair]]. Built and integration-tested; migration not applied, not deployed.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-952 | dt-guided-self-repair | Migration `dt_guided_self_repair.sql` (applied live) | [x] Done (tables `dt_repair_session/item/event` verified live 2026-11-23; the grader contract check stays in TASK-966) | S | — |
| TASK-953 | dt-guided-self-repair | Settings, hint templates, `hints.py` | Done | M | — |
| TASK-954 | dt-guided-self-repair | Sentence model and step planner | Done | M | TASK-953 |
| TASK-955 | dt-guided-self-repair | Re-check function and outcome classifier | Done | M | TASK-953 |
| TASK-956 | dt-guided-self-repair | Store, scheduling, budget, service orchestration | Done | L | TASK-952, TASK-954, TASK-955 |
| TASK-957 | dt-guided-self-repair | Blueprint `routes/dt_repair.py`, registration, rate limits | Done | M | TASK-956 |
| TASK-958 | dt-guided-self-repair | Daily-session block `dt_repair` | Done | S | TASK-956 |
| TASK-959 | dt-guided-self-repair | Submit hook and budget wrapper | Done | S | TASK-956 |
| TASK-960 | dt-guided-self-repair | Sheet shell, layout, theming, i18n keys | Done | M | — |
| TASK-961 | dt-guided-self-repair | Fix step | Done | L | TASK-960 |
| TASK-962 | dt-guided-self-repair | Result, clean, success, kept, answer, summary views | Done | M | TASK-960 |
| TASK-963 | dt-guided-self-repair | Open the sheet from the DT page and the session DT player | Done | M | TASK-961, TASK-962 |
| TASK-964 | dt-guided-self-repair | Daily practice player `dt_repair` | Done | S | TASK-961, TASK-962 |
| TASK-965 | dt-guided-self-repair | Frontend unit tests and no-scroll harness | Done | M | TASK-961, TASK-962 |
| TASK-966 | dt-guided-self-repair | Apply the migration (LIVE-DB) and verify the grader contract live | [?] owner decision | S | TASK-952, TASK-959, TASK-935 |
| TASK-967 | dt-guided-self-repair | Authenticated end-to-end test | [?] staging DB + credential | M | TASK-963, TASK-964, TASK-966 |
| TASK-968 | dt-guided-self-repair | Wiki integration | Done | S | TASK-959, TASK-965 |
| TASK-969 | dt-guided-self-repair | WP-INT: contract, leaks, degradation, real-app browser run | Done | L | TASK-959, TASK-965 |
| TASK-971 | dt-guided-self-repair | Real-device, Safari, screen-reader and IME testing | [ ] | M | TASK-974 |
| TASK-972 | dt-guided-self-repair | Native-speaker review of hint templates and zh/ja UI strings | [?] no reviewer | M | — |
| TASK-973 | dt-guided-self-repair | Evaluate the one-sentence re-check on real submissions | [?] needs real sessions | M | TASK-966, TASK-974 |
| TASK-974 | dt-guided-self-repair | Deploy: worker restart, deploy, post-deploy checks | [?] owner | S | TASK-966, TASK-937 |

### zh/ja Content Seeding — NEW 2026-11-22
Full spec: [[tasklist/zh-ja-content-seeding.tasks]]. Staged packages in `data/exercise_seeding/` (archives on the branch), topics in `data/topics/staged/2026-11-17/`. Live writes are operator tasks.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1034 | zh-ja-content-seeding | Decide the database-space approach (Pro / Free subset / word_assets to Storage) | [?] Awaiting owner decision | XS | — |
| TASK-1035 | zh-ja-content-seeding | Rebuild the packages for the current database (ja POS rule, blocklist, subset) | Not Started | S | TASK-1034 |
| TASK-1036 | zh-ja-content-seeding | REST applier for a staged package (`scripts/apply_staged_word_assets.py`) | Not Started | M | — |
| TASK-1037 | zh-ja-content-seeding | Pilot: 100 zh + 50 ja senses end to end, measured (operator) | Not Started | M | TASK-1034, TASK-1035, TASK-1036, TASK-1042 |
| TASK-1038 | zh-ja-content-seeding | Apply the remaining assets in tranches (operator) | Not Started | M | TASK-1037 |
| TASK-1039 | zh-ja-content-seeding | Render the remaining senses in shards + sweep (operator) | Not Started | L | TASK-1038 |
| TASK-1040 | zh-ja-content-seeding | Audio for the new listening items + sweep (operator) | Not Started | M | TASK-1039 |
| TASK-1041 | zh-ja-content-seeding | Import the 573 staged topics + stamp tiers (operator) | Not Started | S | — |
| TASK-1042 | zh-ja-content-seeding | Decide on the level_6 "incorrect sentence is correct" defect before render | [?] Awaiting owner decision | XS | — |
| TASK-1043 | zh-ja-content-seeding | Close-out (sizes, reject rates, wiki) | Not Started | S | TASK-1040, TASK-1041 |

### Exercise Content in Storage (ADR-049) — NEW 2026-11-17
Full spec: [[tasklist/exercise-content-storage.tasks]] · [[decisions/ADR-049-exercise-content-in-storage]]. Phase 0 done (inventory, design, contracts). Phase 1 built and integrated 2026-11-17 (TASK-1008–1025). The two Phase-1 migrations are live since 2026-11-17 (TASK-1026, deploy of the Phase-1 code still pending; flags `db`). TASK-1026–1030 are operator tasks, not for agents.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1008 | exercise-content-storage | Store facade, flags, `db` mode, codec, in-memory backend (lands first) | Done | S | — |
| TASK-1009 | exercise-content-storage | Supabase Storage backend (httpx) and byte-bounded caches | Done | M | TASK-1008 |
| TASK-1010 | exercise-content-storage | Read path: `storage` and `shadow` hydration, `fetch_sense` | Done | L | TASK-1008, TASK-1009 |
| TASK-1011 | exercise-content-storage | Write path: `dual` mode, file first then rows by compare-and-swap | Done | L | TASK-1008 |
| TASK-1012 | exercise-content-storage | Renderer and stage-runner render through `store.write_sense` | Done | S | TASK-1008 |
| TASK-1013 | exercise-content-storage | Regeneration writers (queue drain, generation batch) through the store | Done | S | TASK-1008 |
| TASK-1014 | exercise-content-storage | Content fix scripts (audio URLs, Traditional mirrors) through the store | Done | S | TASK-1008 |
| TASK-1015 | exercise-content-storage | Static guard: no content write outside the store | Done | XS | TASK-1012, TASK-1013, TASK-1014 |
| TASK-1016 | exercise-content-storage | Migration: columns, sequence, write-side RPCs, bucket | Done (live 2026-11-17) | M | — |
| TASK-1017 | exercise-content-storage | Migration: session RPCs `p_include_content`; drop dead content RPCs | Done (live 2026-11-17) | M | — |
| TASK-1018 | exercise-content-storage | Cut-over migration file (drop column, dedupe_key index, VACUUM FULL runbook) | Done (repo) | M | TASK-1016, TASK-1017 |
| TASK-1019 | exercise-content-storage | Practice session and intro-drill readers hydrate content | Done | M | TASK-1008 |
| TASK-1020 | exercise-content-storage | Battery readers (speed round, gate/stress) hydrate content | Done | S | TASK-1008 |
| TASK-1021 | exercise-content-storage | Prestudy loads content only for the drill words (+ on-demand endpoint) | Done | M | TASK-1008 |
| TASK-1022 | exercise-content-storage | Route readers (typed grading, admin preview) and reference-set script | Done | S | TASK-1008 |
| TASK-1023 | exercise-content-storage | Backfill, verify and archive script | Done | M | TASK-1008 |
| TASK-1024 | exercise-content-storage | Orphan-file sweep script | Done | S | TASK-1008 |
| TASK-1025 | exercise-content-storage | Phase-1 integration run (offline) and wiki update | Done | M | TASK-1009..1024 |
| TASK-1026 | exercise-content-storage | OPERATOR: apply Phase-1 migrations, deploy with flags `db` (LIVE-DB, approval) — migrations live, SQL test passed, code merged to `main` (PR #36) 2026-11-17; in-app check pending | Done (2026-11-18) | S | TASK-1016, TASK-1017, TASK-1025 |
| TASK-1027 | exercise-content-storage | OPERATOR: dual writes on, backfill and verify | Done (2026-11-18) | M | TASK-1026 |
| TASK-1028 | exercise-content-storage | OPERATOR: shadow reads ≥ 7 days | Won't Do (owner: shadow week skipped) | S | TASK-1027 |
| TASK-1029 | exercise-content-storage | OPERATOR: serve from Storage, latency within +10% warm | Done (2026-11-18) | S | TASK-1028 |
| TASK-1030 | exercise-content-storage | OPERATOR: cut-over — archive, drop column, VACUUM FULL, sweep (LIVE-DB, approval) | Done (2026-11-19) | M | TASK-1029, TASK-1018 |
| TASK-1031 | exercise-content-storage | Post-cut-over clean-up (remove transition code, archive superseded migrations) | Done (2026-11-19) | M | TASK-1030 |

### Mobile Redesign — App Shell and Design System (ADR-048) — NEW 2026-11-16
Full spec: [[tasklist/mobile-redesign.tasks]] · [[pages/app-shell.tech]] · [[decisions/ADR-048-mobile-app-shell]]. Built in the working tree; not committed, not deployed.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1007 | mobile-redesign | Real-device check — iOS Safari and Android Chrome (dvh, safe areas, keyboard) | [ ] | M | — |
| TASK-976 | mobile-redesign | Check rendering with the real web fonts | [ ] | S | — |
| TASK-977 | mobile-redesign | Render the Forest, Inkstone and Still Water themes | [ ] | S | — |
| TASK-978 | mobile-redesign | Open the bottom sheets, theme dropdown and toast | [ ] | S | — |
| TASK-979 | mobile-redesign | Check pages with real data against the global restyle | [ ] | M | — |
| TASK-980 | mobile-redesign | Run the full Python test suite | [ ] | S | — |
| TASK-981 | mobile-redesign | Measure colour contrast of every theme | [ ] | S | — |
| TASK-982 | mobile-redesign | Run the Playwright E2E specs | [?] needs credentials | S | — |
| TASK-983 | mobile-redesign | Clear the remaining lint and format failures | [ ] | S | TASK-988 |
| TASK-984 | mobile-redesign | Make the preview harness reproducible | [ ] | S | — |
| TASK-985 | mobile-redesign | Fill the remaining i18n gaps (es `session.dt_repair_heading`; 10 fallback-only keys) | Done | XS | — |
| TASK-986 | mobile-redesign | Regression tests for logout delegation and the study-language chip | [ ] | S | — |
| TASK-987 | mobile-redesign | Integration requests — i18n merge, Me page links, hard-coded colours | Done | M | — |
| TASK-988 | mobile-redesign | Commit, review and deploy the redesign | [?] owner | M | TASK-1007, TASK-980 |

### Dual Translation, Prestudy and Pinyin Fixes (2026-11-16, updated 2026-11-17)
Full spec: [[tasklist/fixes-2026-11-16.tasks]] · [[features/dual-translation.tech]] · [[features/test-prestudy]] · [[features/measure-word-trainer.tech]] · [[decisions/ADR-047-basic-word-knowledge-prior]]. Code in the working tree / checkpoint commits, not deployed; the four 2026-11-17 migrations are live.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-989 | fixes-2026-11-16 | Decide "all done" vs re-serving graded DT passages | Done | XS | — |
| TASK-990 | fixes-2026-11-16 | Cut `/next` database round trips (SQL read function) | Done | M | TASK-989 |
| TASK-991 | fixes-2026-11-16 | DT `/next` loose ends (retired range passage, empty submissions, unfiltered cards) — resume + skip built, old passage pool retired | Done | S | — |
| TASK-992 | fixes-2026-11-16 | Return `produce_available` from test submit | [ ] | S | — |
| TASK-993 | fixes-2026-11-16 | "Take the test" from prestudy resumes the session (`?resume=<slug>`) | Done | S | — |
| TASK-994 | fixes-2026-11-16 | Fill `dim_vocabulary.frequency_rank` (770 of 846 rows incl. 是/都/有/不) | Done | M | — |
| TASK-995 | fixes-2026-11-16 | Stale stored Produce flag (key by reference language) | [ ] | XS | TASK-992 |
| TASK-996 | fixes-2026-11-16 | Pinyin data clean-up (classifier display column, combined pronunciations) | [?] LIVE-DB | M | — |
| TASK-997 | fixes-2026-11-16 | New-word drill: "Type it as" after a wrong typed reading | Done | XS | — |
| TASK-998 | fixes-2026-11-16 | Classifier drill session RPC: levels and mastery | Done | M | — |
| TASK-999 | fixes-2026-11-16 | Tone-marked pinyin on the remaining surfaces | Done | S | — |
| TASK-1000 | fixes-2026-11-16 | Verify the paths the 2026-11-16 fixes could not reach | [~] | M | — |
| TASK-1001 | fixes-2026-11-16 | DT owner decisions: spoiler half-weight, what a repeat counts towards, unusable-answer rule (spoiler: full weight, decided) | [?] owner | S | — |
| TASK-1002 | fixes-2026-11-16 | Measure-word drill: manual-mode promotion, content gaps, cloze sentence leak (manual-mode promotion: counts, decided) | [ ] | M | TASK-998 |
| TASK-1003 | fixes-2026-11-16 | DT `/next`: batch error-card materialisation (8.5 s observed) | [x] Done (2026-11-23: card generation batched, 2 + 8 per queued entry down to a constant 9 round trips; production timing not yet measured) | S | — |
| TASK-1004 | fixes-2026-11-16 | Basic-word knowledge: ADR-047 proposals (P1–P6, INT-2/3, ja compounds, default ability) — ADR-047 accepted | [ ] | L | TASK-994 |
| TASK-1005 | fixes-2026-11-16 | Tone marks on the last numbered-pinyin surfaces (classifier_match, counter drill, admin check) | [ ] | S | — |
| TASK-1006 | fixes-2026-11-16 | DT UX gaps: test-available for done tests, all-done wording, 404 console error | [ ] | XS | — |

### Billing, Credits and Plans — NEW 2026-11-17
Full spec: [[tasklist/billing.tasks]] · [[business/pricing-plan.tech]] · [[decisions/ADR-047-credits-and-subscription-model]]. Planning only; no code changed.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-976 | billing | Docs reconciliation before billing work | [ ] | XS | — |
| TASK-977 | billing | Settle the balance store (`users.tokens` vs `user_tokens`) | [ ] | S | TASK-976 |
| TASK-978 | billing | Migration — plans, prices, subscriptions, entitlements (LIVE-DB) | [ ] | M | TASK-977 |
| TASK-979 | billing | Migration — credit ledger and RPCs (LIVE-DB) | [ ] | L | TASK-978 |
| TASK-980 | billing | Entitlements service, `ENTITLEMENTS_ENFORCED` flag, endpoint | [ ] | M | TASK-979 |
| TASK-981 | billing | Credits service and quote endpoint | [ ] | S | TASK-980 |
| TASK-982 | billing | Retire dead token code (`PaymentService`, `TOKEN_PACKAGES`) | [?] needs credentials | S | TASK-981 |
| TASK-983 | billing | Stripe webhook with idempotency and event dispatch | [ ] | L | TASK-981 |
| TASK-984 | billing | Stripe provisioning, checkout and portal | [ ] | M | TASK-983 |
| TASK-985 | billing | Merchant-of-record adapter | Done | L | TASK-983 |
| TASK-986 | billing | Scheduled billing jobs and nightly reconciliation | [ ] | S | TASK-983 |
| TASK-987 | billing | Daily new-test limit: page pre-check + submit backstop | Done | M | TASK-980 |
| TASK-988 | billing | Daily session and prestudy clamps for Free | [?] owner | M | TASK-980 |
| TASK-989 | billing | DT caps, over-cap credits, refunds, per-tier token backstop | Done | M | TASK-981 |
| TASK-990 | billing | Word-list import: dictionary gate and per-new-sense credits | Done | M | TASK-981 |
| TASK-991 | billing | Trainer level cap for Free | Done | S | TASK-980 |
| TASK-992 | billing | Fix DT cost logging (D9 data) | [ ] | S | — |
| TASK-993 | billing | Knowledge report — superseded by [[tasklist/knowledge-report.tasks]] (TASK-1034–1071) | Done | — | — |
| TASK-994 | billing | User custom tests (10 credits, +30 references) | Done | XL | TASK-981 |
| TASK-995 | billing | Billing UI: pricing page, paywall, credit chips, billing settings | [ ] | L | TASK-984, TASK-981 |
| TASK-996 | billing | Trial and lifecycle emails (21-day Pro trial) | [?] D17 | M | TASK-980, TASK-986 |
| TASK-997 | billing | Staging end-to-end and rollout (LIVE, owner) | Done | M | TASK-978–990, TASK-995 |
| TASK-998 | billing | Re-create organizations for tutors (LIVE-DB) | Done | M | TASK-997 |
| TASK-999 | billing | Tutor billing: base + per-seat subscription | Done | M | TASK-998, TASK-984 |
| TASK-1000 | billing | Tutor workspace: invite, assign, results | [~] | XL | TASK-998 |

### Knowledge Report — NEW 2026-11-17
Full spec: [[tasklist/knowledge-report.tasks]] · [[features/knowledge-report]] · [[features/knowledge-report.tech]] · [[decisions/ADR-051-vocabulary-size-from-calibration-frame]] – [[decisions/ADR-056-report-actions-reuse-existing-study-paths]]. Planning only; no code changed. Supersedes billing TASK-993. v1 = TASK-1034–1059; deferred = TASK-1060–1071.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1034 | knowledge-report | Foundation migration — snapshot table, frame, pairs and prune functions, `reference-data` bucket (LIVE-DB) | Done — applied live 2026-11-22 | M | none |
| TASK-1035 | knowledge-report | Pure estimator and rules module (`knowledge_estimate.py`) | Done (repo) | M | none |
| TASK-1036 | knowledge-report | Summary RPC `knowledge_report_summary` (LIVE-DB) | Done — applied live 2026-11-22 | L | TASK-1034, TASK-1079 |
| TASK-1037 | knowledge-report | Nightly snapshot job | Done (repo) | M | TASK-1034, TASK-1035, TASK-1036 |
| TASK-1038 | knowledge-report | Entitlement seam, shared 402 helper, feature flags and intent logging | Done (repo) | S | none |
| TASK-1039 | knowledge-report | `GET /api/knowledge/summary` and the summary service | Done (repo) | M | TASK-1035, TASK-1036, TASK-1038 |
| TASK-1040 | knowledge-report | `/knowledge` page — summary cards, states, Me row, i18n | Done (repo) | L | TASK-1039 |
| TASK-1041 | knowledge-report | Prestudy next step (`GET /api/knowledge/prestudy-suggestion`) | Done (repo) | S | TASK-1039, TASK-1040 |
| TASK-1042 | knowledge-report | Calibration result shows the same vocabulary range | Done (repo) | S | TASK-1039 |
| TASK-1043 | knowledge-report | Practice deep link `?mode=practice&extra=reviews` | Done (repo) | XS | TASK-1040 |
| TASK-1044 | knowledge-report | Words RPC `knowledge_report_words` (LIVE-DB) | Done — applied live 2026-11-22 | M | TASK-1034 |
| TASK-1045 | knowledge-report | `GET /api/knowledge/words` (Pro) with validation, gate and intent log | [ ] | M | TASK-1044, TASK-1038, TASK-1039 |
| TASK-1046 | knowledge-report | Pro UI — All words and Missed recently tabs, filters, sorts, search | [ ] | L | TASK-1045, TASK-1040 |
| TASK-1047 | knowledge-report | Word sheet — detail RPC, route and UI (LIVE-DB) | [ ] | M | TASK-1044, TASK-1046 |
| TASK-1048 | knowledge-report | Export — filtered and list CSV, Anki text (Pro) | [ ] | M | TASK-1045, TASK-1046, TASK-1049 |
| TASK-1049 | knowledge-report | List RPCs, word-list store and route (LIVE-DB) | [~] applied live, one RPC not written | L | TASK-1034, TASK-1038 |
| TASK-1050 | knowledge-report | List cards (summary) and the Pro Lists tab | [~] level path built | M | TASK-1049, TASK-1046 |
| TASK-1051 | knowledge-report | "Add these words to my word list" (Pro study action) | [ ] | S | TASK-1050, TASK-1046 |
| TASK-1052 | knowledge-report | Word-list builder and upload script | [~] built and used | M | TASK-1049 |
| TASK-1053 | knowledge-report | Upload the exam lists to Storage [?] (LIVE-STORAGE, owner) | Done — uploaded 2026-12-22 | S | TASK-1034, TASK-1052 |
| TASK-1054 | knowledge-report | Performance evaluation on live data | [ ] | S | TASK-1036, TASK-1044 |
| TASK-1055 | knowledge-report | End-to-end smoke and visual fixtures | [ ] | S | TASK-1040, TASK-1046 |
| TASK-1056 | knowledge-report | Validate the estimator and the ratings | [?] needs OQ6 (exclude 110fb390?), TASK-1061 (forced-choice items, OQ5)… | M | TASK-1035, TASK-1037, TASK-1061 |
| TASK-1057 | knowledge-report | Documentation reconciliation | [ ] | S | TASK-1034, TASK-1036, TASK-1038, TASK-1040 |
| TASK-1058 | knowledge-report | Enable the report in production (LIVE environment change) | Done (repo) — switch removed 2026-11-23; live on deploy | XS | TASK-1037, TASK-1040, TASK-1041, TASK-1054 |
| TASK-1059 | knowledge-report | Pro launch gate | [?] needs TASK-1053 (OQ2, OQ3; no longer the database size gate OQ13 — ADR-054, revised… | XS | TASK-1046, TASK-1048, TASK-1051, TASK-1053 |
| TASK-1060 | knowledge-report | Import not-in-dictionary words with credits | [?] billing's credit spend path (`spend_credits(8, 'sense_import')`, `w… | L | TASK-1051 |
| TASK-1061 | knowledge-report | Calibration forced-choice probe items [?] (LIVE-DB) | [?] OQ5 (owner approval of a Calibration change) | M | none |
| TASK-1062 | knowledge-report | Calibration selector — one lemma, rank-1 sense [?] (LIVE-DB) | [?] OQ9 (owner approval of a live Calibration function change) | M | none |
| TASK-1063 | knowledge-report | Refresh the zh calibration anchor pool [?] (LIVE-DB data) | Done — 2026-11-23 (OQ29: refresh now) | S | TASK-1074 |
| TASK-1064 | knowledge-report | Targeted practice of an explicit word set | [?] OQ15 (scope with the Practice owner) | L | TASK-1046, TASK-1050 |
| TASK-1065 | knowledge-report | Evidence-kind counters or an evidence log [?] (LIVE-DB) | [?] OQ16 (worth changing the seven writer functions?) and the size gate | L | none |
| TASK-1066 | knowledge-report | Decay function clean-ups [?] (LIVE-DB) | [?] OQ14 (owner approval for a live change with no staging) | S | none |
| TASK-1067 | knowledge-report | Frequency-aware decay and a model review flag | [?] OQ17 (its own ADR and validation data) | XL | TASK-1065, TASK-1066 |
| TASK-1068 | knowledge-report | Learner corrections on the word sheet | [?] OQ18 (should self-reports write BKT state?) | M | TASK-1047 |
| TASK-1069 | knowledge-report | Today card | [?] OQ19 (placement on Today) | S | TASK-1040 |
| TASK-1070 | knowledge-report | "Upcoming tests" coverage card (Pro) | [?] OQ32 | M | TASK-1041, TASK-1046 |
| TASK-1071 | knowledge-report | Estimated percentage per exam level | [?] OQ34 and TASK-1056 | M | TASK-1050, TASK-1056 |
| TASK-1072 | knowledge-report | Goal-path layout (mockup C) in the spec and the page | [~] database live, page not deployed | L | TASK-1040, TASK-1046, TASK-1050, TASK-1037 |
| TASK-1073 | knowledge-report | Vocabulary placement test — research and design | [x] Done (2026-11-18) → [[tasklist/vocab-placement.tasks]] | M | — |

### Vocabulary placement — NEW 2026-11-18
Full spec: [[tasklist/vocab-placement.tasks]] · [[features/vocab-placement]] · [[features/vocab-placement.tech]] · [[decisions/ADR-057-adaptive-placement-with-conditional-reading]] – [[decisions/ADR-059-placement-evidence-kind]] · [[evaluations/vocab-placement-research-2026-11-18]]. Planning only; no code changed. LIVE-DB tasks are written by the agent and applied by the owner. Launch needs TASK-1081 and, for zh, TASK-1082 and TASK-1092; ja also TASK-1075. Owner answered PQ2, PQ3 (zh), PQ5 and PQ10 on 2026-11-18.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1074 | vocab-placement | Fix the zh reading normaliser and syllable count (LIVE-DB, owner) | Done — applied live 2026-11-22 | S | — |
| TASK-1075 | vocab-placement | ja reading readiness: katakana, kana-consistent foils, ja-only refresh, refill (LIVE-DB, owner) | [~] data steps done 2026-11-23; ja gates (3,2) (3,3) PASS, (3,1) fails by 2 words; exam-list check open | M | TASK-1077 (gate) |
| TASK-1076 | vocab-placement | Placement schema migration (LIVE-DB, owner) | Done — applied live 2026-11-22 | M | — |
| TASK-1077 | vocab-placement | Placement SQL functions (LIVE-DB, owner) | Done — applied live 2026-11-22, live smoke test passed | L | TASK-1076; TASK-1092 (zh) |
| TASK-1078 | vocab-placement | Pure placement design and estimator functions | Done (repo) | M | TASK-1035 |
| TASK-1079 | vocab-placement | `knowledge_calibration_inputs` (LIVE-DB, owner) | Done — applied live 2026-11-22 | M | TASK-1076, TASK-1034 |
| TASK-1080 | vocab-placement | Placement service and routes | Done (repo) | L | TASK-1077, TASK-1078, TASK-1079 |
| TASK-1081 | vocab-placement | Placement evidence: pair-based BKT, A2/A2r on the native sense (LIVE-DB, owner) | [~] applied live 2026-11-22; intro-drill check after deploy | L | TASK-1076, TASK-1080 |
| TASK-1082 | vocab-placement | Intro drill (and prestudy) show zh pinyin for diacritic-only readings | Done (repo) | S | — |
| TASK-1083 | vocab-placement | Placement feeds test selection and the rating writer | [?] OQ33 | M | TASK-1080 |
| TASK-1084 | vocab-placement | Placement page and i18n | Done (repo) | L | TASK-1080 |
| TASK-1085 | vocab-placement | Entry points incl. onboarding gate | Done 2026-11-27 (not deployed) | S | TASK-1084, TASK-1040 |
| TASK-1086 | vocab-placement | Report integration (LIVE-DB, owner) | [ ] | L | TASK-1078, TASK-1079, TASK-1081, TASK-1036, TASK-1039, TASK-1040, TASK-1044 |
| TASK-1087 | vocab-placement | Simulation regression harness (V0) | Done (repo) | M | TASK-1078 |
| TASK-1088 | vocab-placement | Launch per language (LIVE env, owner) | [~] switch removed 2026-11-23 (always on zh/en/ja); deploy + owner checks remain | S | TASK-1080, TASK-1081, TASK-1082, TASK-1084, TASK-1087, TASK-1092 (zh) (ja: TASK-1075) |
| TASK-1089 | vocab-placement | Validation study V1–V10 | [?] learners | M | TASK-1088 |
| TASK-1090 | vocab-placement | Exam-level output — redesign and gate | [?] parked (owner PQ2: not now), V5 | L | TASK-1089, TASK-1049 |
| TASK-1091 | vocab-placement | Check meaning items become the bare instrument (LIVE-DB, owner) | [?] PQ11 | M | TASK-1076, TASK-1077 |
| TASK-1092 | vocab-placement | zh tone variants: inventory, generator, readiness (LIVE-DB, owner; zh launch item) | Done — applied live 2026-11-22 | M | — |
| TASK-1093 | vocab-placement | IRT scoring v2 | [?] data | XL | TASK-1089 |
| TASK-1094 | vocab-placement | Goal-path placement segment and hero copy | [?] TASK-1072 | S | TASK-1081, TASK-1086, TASK-1072 |
| TASK-1095 | vocab-placement | Documentation reconciliation | [ ] | S | TASK-1086 |
| TASK-1096 | vocab-placement | zh tone variants: heteronym list for single-character lemmas | [ ] | S | TASK-1092 |

### Codebase Review 2026-11-22 (TASK-1200 to TASK-1233)
Full spec: [[tasklist/review-2026-11-22.tasks]]. Record: [[evaluations/codebase-review-2026-11-22]]. Seven rows are `[?]` (six owner decisions: TASK-1203, 1206, 1207, 1208, 1224 and 1231; plus TASK-1211 done in the repo and awaiting its live SQL). TASK-1210, 1211 and 1227 were decided 2026-11-23 and TASK-1221 was resolved the same day (20 routes removed, Done). Order of the owner actions: TASK-1200, deploy (TASK-1233), TASK-1201.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1200 | codebase-review-2026-11-22 | Smoke-test `record_exercise_attempt` on the live database before deploying | [ ] | S | — |
| TASK-1201 | codebase-review-2026-11-22 | Apply the nine pending migrations in the order of `migrations/PENDING-2026-11-23.md` (all confirmed live 2026-12-13) | [x] | M | TASK-1200 |
| TASK-1202 | codebase-review-2026-11-22 | Decide the DT grader models (production defaults failed the gold set) | Done (repo) — defaults reverted to the ADR-044 pair 2026-11-23; owner checks host env and key limit | S | — |
| TASK-1203 | codebase-review-2026-11-22 | Re-grade or mark the 21 live grades made by unvalidated models | [?] | S | TASK-1202 |
| TASK-1204 | codebase-review-2026-11-22 | Add numeric pass thresholds to ADR-044 | [ ] | XS | — |
| TASK-1205 | codebase-review-2026-11-22 | Repair re-check parity with the grader | [ ] | L | TASK-1202 |
| TASK-1207 | codebase-review-2026-11-22 | ADR-062 part 1: retire the `dt_card` review cards (part 2 is TASK-1359) | [x] Done 2026-12-18 (repo) | L | — |
| TASK-1206 | codebase-review-2026-11-22 | ADR-061: one transactional write per DT submission (accepted; Done 2026-12-18, migration applied live 2026-12-19) | [x] Done | XL | — |
| TASK-1208 | codebase-review-2026-11-22 | Decide ADR-063: ladder generation paths | [?] | XL | — |
| TASK-1209 | codebase-review-2026-11-22 | Generation queue health and requeue policy | [ ] | M | — |
| TASK-1210 | codebase-review-2026-11-22 | Token economy: rebuild or retire | Done (repo) — retired 2026-11-23, future implementation proposed | L | — |
| TASK-1211 | codebase-review-2026-11-22 | FSRS review dating on one app-wide review day (midnight Sydney time); `fsrs_review_day_aest.sql` confirmed live 2026-12-13 | [x] | M | — |
| TASK-1212 | codebase-review-2026-11-22 | Make two submission functions return the generic error like the other three | [ ] | S | — |
| TASK-1213 | codebase-review-2026-11-22 | Database leftovers: ambiguous overloads, documented-as-dropped functions, backups | [ ] | M | TASK-1201 |
| TASK-1214 | codebase-review-2026-11-22 | Audit EXECUTE grants on public functions | [ ] | S | — |
| TASK-1215 | codebase-review-2026-11-22 | Enforce the Content-Security-Policy and review access-token storage | [x] | XL | TASK-1216 |
| TASK-1216 | codebase-review-2026-11-22 | Cut /session page weight | [~] | XL | E2E coverage for /session (first sub-step) |
| TASK-1217 | codebase-review-2026-11-22 | Database size: 349 MB of the 500 MB Free-plan cap (2026-12-13: migration, two index drops and llm_calls VACUUM FULL applied; 2026-12-22: word_assets backfill done and verified; VACUUM FULL word_assets run the same day, database 374 MB; open: exercises.tags, re-measure) | [~] | L | — |
| TASK-1218 | codebase-review-2026-11-22 | Pipeline script safety: align write conventions and fix the skill text (convention + skill text done 2026-11-23; transactional classifier rebuild / sentence-reference upload RPCs and `Corpuses/ingest_corpus.py` open) | [~] | L | — |
| TASK-1219 | codebase-review-2026-11-22 | Test-suite follow-ups | [ ] | L | — |
| TASK-1220 | codebase-review-2026-11-22 | Unknown test slug on the submit routes probably returns 500 instead of 404 | [ ] | S | — |
| TASK-1221 | codebase-review-2026-11-22 | Remove routes with no in-repo client | Done (repo) — 20 unused routes removed 2026-11-23, `/api/health` and `/api/tests/` kept | M | — |
| TASK-1222 | codebase-review-2026-11-22 | LLM plumbing follow-ups that touch routing or judging | [ ] | L | — |
| TASK-1223 | codebase-review-2026-11-22 | `llm_calls` retention | [ ] | M | — |
| TASK-1224 | codebase-review-2026-11-22 | Watchlist sweep: keep or unschedule | [?] | XS | TASK-1201 item 9 |
| TASK-1225 | codebase-review-2026-11-22 | DT route follow-ups | [ ] | M | TASK-1206 |
| TASK-1226 | codebase-review-2026-11-22 | Migrations hygiene | [ ] | M | TASK-1201 |
| TASK-1227 | codebase-review-2026-11-22 | Unmerged commit 82a80de "Remove Mystery and Listening Lab completely" | [x] Done 2026-11-23 | L | — |
| TASK-1228 | codebase-review-2026-11-22 | Pin the first admission queue behaviour for a "known" word with recent misses | [ ] | S | — |
| TASK-1229 | codebase-review-2026-11-22 | Owner checks on live data | [ ] | XS | — |
| TASK-1230 | codebase-review-2026-11-22 | Frontend follow-ups | [ ] | M | TASK-1216 |
| TASK-1231 | codebase-review-2026-11-22 | Wiki structure decisions | [?] | M | — |
| TASK-1232 | codebase-review-2026-11-22 | Wiki pages still citing deleted files, and code with no spec | [ ] | L | — |
| TASK-1233 | codebase-review-2026-11-22 | Deploy checklist for this review's code | [ ] | S | TASK-1200 |

### Fixes 2026-11-26 — [[tasklist/fixes-2026-11-26.tasks]]

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1234 | fixes-2026-11-26 | definition_match options in the learner's language | Done (repo) — not deployed | M | — |
| TASK-1235 | fixes-2026-11-26 | Session-load latency cuts | Done (repo) — not deployed | M | — |
| TASK-1236 | fixes-2026-11-26 | Per-option explanations: spot the error, pick the correct sentence (ADR-064) | Done (repo) — not deployed | L | — |
| TASK-1237 | fixes-2026-11-26 | OWNER: apply `migrations/exercise_explanations.sql` | [?] | XS | TASK-1236 |
| TASK-1238 | fixes-2026-11-26 | English glosses for Chinese words that have none | [ ] | L | — |
| TASK-1239 | fixes-2026-11-26 | Verify ES256 tokens locally (JWKS) or lengthen the auth cache | [x] | S | — |
| TASK-1240 | fixes-2026-11-26 | Serialise new-word admission per (user, language) | [ ] | M | — |
| TASK-1241 | fixes-2026-11-26 | Prestudy spot-the-error / pick-the-sentence show per-option explanations | [ ] | S | TASK-1236 |
| TASK-1242 | fixes-2026-11-26 | Explanations in the learner's language for particle, word form and synonym / antonym | Done (repo) — not deployed | M | TASK-1236 |
| TASK-1243 | fixes-2026-11-26 | Generator writes learner-language definition options | [ ] | S | TASK-1234 |
| TASK-1244 | fixes-2026-11-26 | Write every Japanese explanation ahead into Storage files (Sonnet 5.5, Message Batches) | [x] | M | TASK-1236 |
| TASK-1245 | fixes-2026-11-26 | OWNER: OpenRouter key almost out of credit ($0.22 of $11.25 left) | [?] | XS | — |
| TASK-1246 | fixes-2026-11-26 | Chinese explanations ahead of time | [ ] | M | TASK-1244 |
| TASK-1247 | fixes-2026-11-26 | Write every Japanese particle / word-form / synonym explanation ahead ($28.39) | [x] | S | TASK-1242 |
| TASK-1248 | fixes-2026-11-26 | Chinese synonym / antonym explanations ahead ($3.59) | [x] | XS | TASK-1247 |
| TASK-1249 | fixes-2026-11-26 | Explanations for fill the blank, typed fill-in and word order (not chosen) | [ ] | M | TASK-1242 |
| TASK-1250 | fixes-2026-11-26 | English word definitions in fill the blank, word form and synonym questions | [ ] | S | TASK-1234 |
| TASK-1251 | fixes-2026-11-26 | Listening questions: notes in English, wrong-option notes shown | [ ] | S | — |
| TASK-1252 | fixes-2026-11-26 | OWNER: Anthropic credit exhausted; then finish 2 held-back senses | [?] | XS | TASK-1247 |
| TASK-1253 | fixes-2026-11-26 | Keep llm_calls small: archive it to Storage regularly (weekly job) | Done (repo) — not deployed | S | — |

### Chinese Grammar Drills — NEW 2026-11-27
Full spec: [[tasklist/grammar-drills.tasks]]. Feature: [[features/grammar-drills]]. Decision: [[decisions/ADR-065-grammar-drills-static-content-local-progress]]. Built on `claude/happy-gates-qp9ifs`, not deployed. The five `[?]` rows each wait on an owner decision stated in the task.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1254 | grammar-drills | Content contract, topic plan and the `grammar_drills.py` script | Done | L | — |
| TASK-1255 | grammar-drills | Topic guides (39) written, validated and reconciled with reviewer notes | Done | L | TASK-1254 |
| TASK-1256 | grammar-drills | Drill content authored, blind-reviewed and built (105 batches, 10,209 items) | Done | XL | TASK-1254, TASK-1255 |
| TASK-1257 | grammar-drills | `/grammar-drill` page: engine, four-stage ladder, local progress, i18n, profile link | Done | XL | TASK-1254 |
| TASK-1258 | grammar-drills | Infinite-practice generators (22 generators, 13 topics) and Endless mode | Done | L | TASK-1257 |
| TASK-1259 | grammar-drills | Track grammar-drill progress on the server (daily summaries + state row; ADR-066) — repo 2026-11-27; migration applied to the live project 2026-11-28 | [x] | L | — |
| TASK-1260 | grammar-drills | Decide whether grammar drills join the Study Plan / daily session and feed ELO | [?] | XL | TASK-1259 |
| TASK-1261 | grammar-drills | Native-speaker audit of the drill content | [ ] | XL | — |
| TASK-1262 | grammar-drills | Decide the languages for guide and explanation text | [?] | XL | — |
| TASK-1263 | grammar-drills | Review the es / ja / zh interface strings for the grammar-drill page | [ ] | S | — |
| TASK-1264 | grammar-drills | Decide how Recall time is measured | [?] | M | — |
| TASK-1265 | grammar-drills | Improve the meaning of generated sentences | [ ] | M | — |
| TASK-1266 | grammar-drills | Make the contract and script reusable for Japanese particles | [ ] | M | — |
| TASK-1267 | grammar-drills | Decide whether grammar drills get audio | [?] | L | — |
| TASK-1268 | grammar-drills | Decide the relation between the measure-words topic and the Measure Word Trainer | [?] | S | — |
| TASK-1271 | new-language-content-packs | Second Italian pilot with the amended briefs | [ ] | M | — |
| TASK-1272 | new-language-content-packs | Scale the Italian pack to the profile's targets | [ ] | XL | TASK-1271 |
| TASK-1273 | new-language-content-packs | Drill page reads a pack's built files | [ ] | M | — |
| TASK-1274 | new-language-content-packs | Cross-field checks for pack dictionaries | [ ] | S | — |
| TASK-1275 | language-registry | Language registry follow-ups (glyph tables, dim_languages check, feature gates) | [ ] | M | — |
| TASK-1347 | word-upload-queue | Queue uploaded words for offline asset building (ADR-082) — Done (repo) 2026-11-28, awaiting live apply of `migrations/word_upload_queue.sql` | [?] | L | — |
| TASK-1348 | word-upload-queue | Japanese inflection and CJK compounds in the shared word resolver | [ ] | S | — |

### Particle Drill (Japanese) — NEW 2026-11-27
Full spec: [[tasklist/particle-drill.tasks]]. Feature: [[features/particle-drill]]. Built in one session: 10,549 reviewed exercise items, 138 guides, 278 pattern packs, the conjugation gym and the `/particle-drill` page. Four rows are `[?]` (owner: spot check, live apply, two decisions).

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1276 | particle-drill | Content format, catalog, validator and authoring pipeline | [x] | L | — |
| TASK-1277 | particle-drill | Author and review the content (guides, items, packs, conjugation) | [x] | XL | TASK-1276 |
| TASK-1278 | particle-drill | Drill page, engine, routes and tests | [x] | L | TASK-1276 |
| TASK-1279 | particle-drill | Native-speaker spot check of the answer keys | [?] | M | TASK-1277 |
| TASK-1280 | particle-drill | Apply the progress table (`migrations/particle_drill_progress.sql`) | Superseded by TASK-1259 / TASK-1289 | XS | TASK-1278 |
| TASK-1281 | particle-drill | Count particle drilling in study time, the daily session and (optionally) ELO | [?] | M | TASK-1280 |
| TASK-1282 | particle-drill | Guides and reasons in the learner's interface language | [?] | L | TASK-1277 |
| TASK-1283 | particle-drill | "Report this sentence" from the drill | [ ] | S | TASK-1278 |
| TASK-1284 | particle-drill | Conjugation drill as its own page, fed by the words the learner knows | [x] | M | TASK-1278 |
| TASK-1289 | particle-drill | Shared tracking structure; a grammar-drill page per language | [x] | L | TASK-1278, TASK-1259 |
| TASK-1290 | particle-drill | Progress charts for the Japanese drills | [ ] | M | TASK-1289, TASK-1259 |
| TASK-1291 | particle-drill | Depth and five more areas for the Japanese drills | [x] | XL | TASK-1277, TASK-1286 |
| TASK-1292 | grammar-drills | Five more Chinese topics and a worker runner | [x] | L | TASK-1254 |
| TASK-1293 | particle-drill | Listening drills (Japanese sound length; Chinese tones and initials) | [?] | L | — |

### Idiom Trainer (Chinese and Japanese)

Full spec: [[tasklist/idiom-trainer.tasks]]. Feature: [[features/idiom-trainer]]. A card per idiom with its story where one exists, six contexts each, a five-step ladder with spaced reviews; core tier 652 idioms.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1294 | idiom-trainer | Idiom trainer: contract, engine, pages, tracking | [x] | L | TASK-1289 |
| TASK-1295 | idiom-trainer | Author and review the core tier | [x] | XL | TASK-1294 |
| TASK-1296 | idiom-trainer | Native-speaker check of the lists, cards and stories | [?] | M | TASK-1295 |
| TASK-1297 | idiom-trainer | The full tier | [x] | XL | TASK-1295 |

### Grammar Drill and Reading Drill (Japanese)

Full spec: [[tasklist/japanese-grammar-drill.tasks]]. Feature: [[features/japanese-grammar-drill]]. A second course on the particle pipeline and ladder (182 skills, 8,340 reviewed items, 48 guides) and a rule-generated reading drill.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1285 | japanese-grammar-drill | Second course in the pipeline, service, routes and page | [x] | L | TASK-1278 |
| TASK-1286 | japanese-grammar-drill | Author and review the grammar content | [x] | XL | TASK-1285 |
| TASK-1287 | japanese-grammar-drill | Reading drill (numbers, prices, times, dates, durations, ages, katakana) | [x] | M | TASK-1284 |
| TASK-1288 | japanese-grammar-drill | Native-speaker spot check of the grammar answer keys | [?] | M | TASK-1286 |

### Planner: flashcards and translation reach the daily queue

Full spec: [[tasklist/planner-surface-fixes.tasks]]. Decision: [[decisions/ADR-075-measured-time-estimates]] (accepted and applied). TASK-1298 (surfaces no longer snowball), TASK-1299 (pool cap, applied), TASK-1300 (real-data run), TASK-1301 (measured-minutes prep, test account excluded), TASK-1302 (ADR decided), TASK-1303 (measured minutes and 10-card blocks wired and applied) and TASK-1304 (tests' carry-over capped) are Done and not listed.

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1305 | planner-surface-fixes | Decide what to do about the nightly `refresh_practice_time_estimates()` that cannot run (type error; fixing it changes test minutes) | [?] | XS | owner decision |

### Language Packs (existing — unchanged)

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| — | language-packs | (all tasks blocked) | [?] | — | Design resolution needed |

See [[tasklist/archive/language-packs.tasks]] and [[features/language-packs.tech]] `open_questions` for blockers.

### DT lock-in drill after Show answer (ADR-079, proposed) — NEW 2026-12-04
Full spec: [[tasklist/dt-answer-lockin-drill.tasks]] · [[features/dt-guided-self-repair.tech]] §18 · [[decisions/ADR-079-dt-show-answer-lock-in-drill]].

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1317 | dt-guided-self-repair | Migration widening the `dt_repair_event.kind` CHECK (written, not applied) | [x] Done (2026-12-04, repo; not deployed) | S | — |
| TASK-1318 | dt-guided-self-repair | Drill planner: units, random gap rounds, sentence penalty | [x] Done (2026-12-04, repo; not deployed) | M | — |
| TASK-1319 | dt-guided-self-repair | Settings and the `drill` payload on the answer responses | [x] Done (2026-12-04, repo; not deployed) | L | TASK-1318 |
| TASK-1320 | dt-guided-self-repair | `drill/check` and `drill/finish` endpoints | [x] Done (2026-12-04, repo; not deployed) | L | TASK-1317, TASK-1319 |
| TASK-1321 | dt-guided-self-repair | Sheet: "Practise it" button and copy x5 phase; strings | [x] Done (2026-12-04, repo; not deployed) | L | TASK-1319 |
| TASK-1322 | dt-guided-self-repair | Sheet: fill-the-gaps phase | [x] Done (2026-12-04, repo; not deployed) | L | TASK-1321 |
| TASK-1323 | dt-guided-self-repair | Sheet: full phase, finish, close behaviour | [x] Done (2026-12-04, repo; not deployed) | L | TASK-1322, TASK-1320 |
| TASK-1324 | dt-guided-self-repair | Drill styling and no-scroll checks | [x] Done (2026-12-04, repo; not deployed) | M | TASK-1323 |
| TASK-1325 | dt-guided-self-repair | Contract fixtures and leak tests | [x] Done (2026-12-04, repo; not deployed) | M | TASK-1320, TASK-1323 |
| TASK-1326 | dt-guided-self-repair | Documentation sync | [x] Done (2026-12-04, repo; not deployed) | S | TASK-1320 |
| TASK-1327 | dt-guided-self-repair | Try the drill on a real phone with Japanese and Chinese IMEs | [?] Blocked (needs a device) | S | TASK-1324 |
| TASK-1328 | dt-guided-self-repair | Apply the migration to the live database | [x] Done (2026-12-05, applied and verified) | XS | TASK-1317 |
| TASK-1358 | retire-dt-cards | Export and drop the unused `dt_card` / `dt_card_review` tables | [?] Blocked (owner go-ahead) | S | TASK-1207 |
| TASK-1359 | retire-dt-cards | ADR-062 part 2: choose the `/next` window in SQL | [?] Parked (owner: leave parked for now) | L | — |
| TASK-1353 | dt-transactional-save | Apply `dt_transactional_save.sql` to the live database | [x] Done 2026-12-19 (live) | XS | TASK-1206 |
| TASK-1354 | dt-transactional-save | Delete the statement-by-statement write path (done with the build: no switch, one path) | [x] Done 2026-12-18 (repo) | M | TASK-1206 |
| TASK-1355 | dt-transactional-save | Decide: take the submission lock before grading? | [?] Blocked (owner decision) | M | TASK-1353 |
| TASK-1356 | review-2026-12-11 | Rewrite prompt templates so fixed text comes first (prompt caching) | [?] Deferred (owner: leave for now) | L | — |
| TASK-1357 | review-2026-12-11 | Move `Portal/` out of the repository | [?] Deferred (owner: leave for now) | M | — |
| TASK-1349 | answer-length-distractors | Judged preview of 10 rewrites per language | [?] Blocked (OpenRouter key limit; owner go-ahead) | S | — |
| TASK-1350 | answer-length-distractors | First live batch of 50 rewritten questions | [?] Blocked (after TASK-1349; owner go-ahead) | S | TASK-1349 |
| TASK-1351 | answer-length-distractors | Rewrite the remaining flagged questions in batches | [?] Blocked (after TASK-1350) | M | TASK-1350 |
| TASK-1352 | answer-length-distractors | Give the distractor judge a token cap | [ ] | XS | — |

### Shadowing (ADR-080, proposed) — NEW 2026-12-18
Full spec: [[tasklist/shadowing.tasks]] · [[features/shadowing.tech]] · [[decisions/ADR-080-shadowing-energy-vad-and-sentence-clips]].

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1329 | shadowing | Migration `test_sentence_audio` (written, not applied) | [x] Done (2026-12-18, repo) | S | — |
| TASK-1330 | shadowing | Lines service and `GET /api/tests/<id>/shadowing` | [x] Done (2026-12-18, repo) | M | — |
| TASK-1331 | shadowing | Player, page, preview tile, styles, strings | [x] Done (2026-12-18, repo) | L | TASK-1330 |
| TASK-1332 | shadowing | Tests (pytest, vitest) | [x] Done (2026-12-18, repo) | M | TASK-1331 |
| TASK-1333 | shadowing | Documentation | [x] Done (2026-12-18) | S | TASK-1331 |
| TASK-1334 | shadowing | Apply the migration | [ ] Not Started (owner) | XS | TASK-1329 |
| TASK-1335 | shadowing | Make the per-sentence clips | [ ] Not Started | M | TASK-1334 |
| TASK-1336 | shadowing | Real-phone try-out | [?] Blocked (needs a device) | S | TASK-1331 |
| TASK-1337 | shadowing | In the daily session | [ ] Not Started | M | TASK-1336 |
| TASK-1338 | shadowing | Silero VAD, if needed | [ ] Not Started (conditional) | M | TASK-1336 |

### Welcome flow (ADR-087) — NEW 2026-12-22
Full spec: [[tasklist/welcome-flow.tasks]] · [[features/welcome-flow.tech]].

| ID | Feature | Title | Status | Complexity | Depends On |
|----|---------|-------|--------|------------|------------|
| TASK-1361 | welcome-flow | Migration: stated level and start band | [x] | S | — |
| TASK-1362 | welcome-flow | Measure the frequency band of each exam level | [x] | S | — |
| TASK-1363 | welcome-flow | Open the placement at the stated level | [?] | M | TASK-1361, TASK-1362 |
| TASK-1364 | welcome-flow | Welcome API: options and save | [?] | M | TASK-1361 |
| TASK-1365 | welcome-flow | Welcome page: the guided steps | [?] | L | TASK-1364 |
| TASK-1366 | welcome-flow | Translate and review the welcome text | [~] | S | TASK-1365 |
| TASK-1367 | welcome-flow | Launch and check the welcome flow | [ ] | S | TASK-1363, TASK-1365 |

## Fully complete (archived, nothing remaining)

- **Ladder Judge Layer** (TASK-401–416) — all 16 tasks done 2026-06-07–09. See [[tasklist/archive/ladder-judge-layer.tasks]].

## Notes

The Practice Engine merger and Study Plans are both live in production (only their respective
cleanup/test tasks remain open) — the old sequencing note ("ship 101–112 before starting
TASK-201") is no longer operative and has been removed.

Evidence-First Grading's hardening batch (TASK-633–649) was filed 2026-07-13 and is now **fully
closed** (last five reconciled 2026-07-16 … 2026-08-10). Its original sequencing note ("triage
before resuming TASK-627") is spent — TASK-627 and the whole TASK-628/630/631/632 v2 stack shipped
2026-07-18/19. **TASK-629 closed 2026-08-10**: `migrations/dt_rubric_v6_seed.sql` was applied live
via Supabase MCP, so grading now serves v6 band descriptors rather than v5. Evidence-First Grading
has no open rows.
