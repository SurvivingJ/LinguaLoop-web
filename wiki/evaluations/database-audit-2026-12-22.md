---
title: Database audit — speed, data shared, storage size (2026-12-22)
type: evaluation
status: complete
last_updated: 2026-12-22
open_questions:
  - "OPEN: move the Railway app out of California (region choice is the owner's; first raised 2026-11-26)?"
  - "OPEN: confirm in Railway that app sleeping is what starts the app about 42 times a day, and whether to turn it off."
  - "OPEN: is the per-exercise judge metadata in exercises.tags still wanted once a batch has been accepted?"
---

# Database audit — 2026-12-22

Read-only audit of project `kpfqrjtfxmujzolwsvdq` (Postgres 17, Sydney, Free plan) plus the code that
calls it. **The audit itself changed nothing**; fixes applied since are marked in place. Follow-up to [[evaluations/latency-2026-11-26]] and TASK-1217.

**Read timings with care.** A `word_assets` backfill was running throughout, so absolute milliseconds
are worse than normal. Page counts ("buffers", 8 kB each) and sizes do not depend on load.

## Position

| | |
|---|---|
| Database size | **453 MB of the 500 MB Free cap** |
| Largest tables | `word_assets` 106 MB, `exercises` 92 MB, `dim_word_senses` 72 MB, `storage.objects` 56 MB, `tests` 24 MB |
| Storage files | 311 MB (`exercise-content` 206, `word-asset-content` 92, `llm-logs-archive` 13) |
| Cache hit rate | 99.42 % (disk reads are not the bottleneck) |

## Findings: speed

### S1. The app and the database are on different continents
Edge logs, last 24 h, calls from Railway (California) to Sydney:

| Call | Total ms | Inside the database service ms |
|---|---|---|
| Median of all 3,215 REST calls | 549 | 57 |
| `rpc/update_vocabulary_from_word_test` (mean) | 278 | 62 |
| `test_attempts` read (mean) | 336 | 50 |
| `rpc/credit_study_time` (mean) | 286 | 58 |

Ordinary learner calls lose roughly 220–290 ms each to distance. No index can recover that. Railway's
Singapore region is the nearest option known to the wiki.

### S2. Every app start downloads the dictionary, badly
**Fixed in the repo 2026-12-22, live after the next deploy.** Correction: the loader could already read prebuilt files (added 2026-12-19),
but the files were never made. `data/lexicon/gloss_pool_1_2.json.gz` and `gloss_pool_3_2.json.gz` (560 KB) are now committed, and the loader
adds glosses newer than the file, so new words are not hidden by frequent restarts. Measured against the live database: 62 requests and
4.8 MB per start become 2 requests and 4 bytes, with identical pools. Edited or deleted glosses need a rebuild
(`scripts/build_gloss_pool_files.py`).

**Restarts:** starts are spread over every hour of the day, and one (06:53 UTC) coincides with a single page request that took 6.0 s
against 0.3-0.5 s for the next ones. This fits Railway putting the idle app to sleep; not confirmed, the setting is only visible in Railway.

`definition_serving._gloss_page` / `_vocab_page` load the zh→en and ja→en gloss pools at start-up
(and again after `POOL_TTL_S`, 6 h) in 1,000-row offset pages.

- **2,520 of 3,215 Railway REST calls in 24 h (78 %)** were these pages, from about 42 starts.
- About 5.1 MB of JSON per start, so about 210 MB a day before compression. The Free plan's egress
  allowance is 5 GB a month.
- One zh page (`offset=3000`) walks the primary key, discards 42,680 rows and touches **36,267 buffers
  (283 MB of page reads) to return 1,000 rows**; 3.4 s measured. Cause: no index on
  `(word_language_id, definition_language_id, id)`.

Fix: publish each pool as one versioned file in the `reference-data` bucket (the ADR-054 pattern), rebuilt when
senses change; about 60 calls become 2. The index alone is a smaller interim fix.

### S3. `recommended_tests_ranked` recomputes every test's vocabulary on every call
The `test_vocab` step unnests all active tests' `vocab_sense_ids` and looks up each sense and word:
44,541 sense links, **48,969 buffers** for zh. Only `p_known` depends on the learner; the frequencies are static.
`get_recommended_tests` averaged 2.2 s from the app today, under load; the ranked function's long-run mean is 70 ms.

Fix: store a `vocab_zipf real[]` beside `tests.vocab_sense_ids`, maintained when the ids or a frequency change.

**Done, live 2026-12-22 (owner approved):** `migrations/tests_vocab_zipf.sql`. `get_recommended_tests` for the heaviest zh learner:
first call on a new connection 1,230 to 272 ms, later calls about 157 to 92 ms; same 15,382 rows live before and after. Live timings of that step: first call on a new
connection 332 to 55 ms, later calls 113 to 46 ms. On a local copy of the live rows the function returns the same 47,000
rows for 12 learner/language pairs (both weights, two dates).

### S4. Distractor functions read almost the whole senses table
`get_quiz_distractors` (long-run mean 1,625 ms, 98 calls) and `get_distractors` (195–456 ms, about 1,980 calls) read
20,781 candidate rows to pick 3. The scan touches 5,778 heap pages out of 7,336.

Fix: index `(word_language_id, definition_language_id, definition_level, sense_rank) INCLUDE (vocab_id)`,
filter on `dim_word_senses.word_language_id` instead of joining to find the language. It replaces
`idx_dim_word_senses_wl_dl_level`.

**Done, live 2026-12-22 (owner approved), and simpler than planned: no new index.** `migrations/get_quiz_distractors_shuffle_headwords.sql`
shuffles the headwords and stops at the first matches. Live timings: first call on a new connection 500 to 960 ms before, 77 ms
after; later calls 66 to 37 ms. Same odds per headword (20,000 local calls each). `get_distractors` has no caller except as the
fallback for this function, so it is left alone.

**Why the long-run means are so far above the warm times:** the first call on each new database connection is the slow one
(2.9 s for the ranked function, 157 ms for the next). It reads about 60 MB of cached pages; with light traffic many
app calls probably land on new connections. Reading fewer pages is what helps, more than any single query plan.

### S5. Embeddings make the busiest table wide
`dim_word_senses` has 98,925 rows; 28,020 carry a 1,032-byte vector. That is about 28 MB of the 52 MB of live rows.
Every scan, and every update of an unrelated column, carries it.

Fix: a `sense_embeddings (sense_id PK, embedding halfvec(512))` table. Several functions and scripts use the column, so this
is a medium change. It speeds scans; it does not save much space.

### S6. Bulk jobs write one row per request
20,852 single `PATCH`es to `dim_word_senses` in 24 h from maintenance sessions, sharing one small instance with
learners. `set_sense_embeddings` already shows the batched form; use the same shape for other bulk columns.

**Done 2026-12-22, live (owner approved):** `migrations/bulk_update_rpc.sql` adds `bulk_update(p_table, p_rows)` (service role only),
called through `scripts/_common.py` `bulk_update()`, 500 rows a request (50 where a row holds a word map or vector). Nearly all
20,852 requests came from `scripts/backfill_pronunciations.py` (one per pronunciation value); 500 rows a request makes a similar run
about 40-200 requests. Twelve other scripts use it too. On a local PostgreSQL 16 table of 99,000 rows: 500 rows in 9 ms, 5,000 in 54 ms.
**Left one at a time:** jobs that spend seconds per item (model calls, pinyin, token maps), one-off clean-ups of small tables, and the
five or so `questions` writes per generated test.

## Findings: information shared

### I1. Anyone can download the dictionary without signing in
**Fixed 2026-12-22** (owner approved): `migrations/security_close_client_reads.sql` is live. `anon` and `authenticated` are refused on
all 105 tables; `service_role` reads all 105. The rest of this section is the state before the fix.

Confirmed by switching to the `anon` role: 98,925 senses, 29,383 words, all 28,020 embeddings, 10,480 internal
`validation_notes`, 27,131 character rows. `users` returned 0 rows to `anon`, and the other personal tables have own-row policies or no `anon` grant (policies read, not each one queried).
The app does not use this access: no non-service-role REST call appears in 24 h of logs, there is no
Supabase client in the browser code, and `DimensionService` is initialised with the service client.

Fix: `REVOKE SELECT ... FROM PUBLIC, anon, authenticated` on every `public` table, and extend [[decisions/ADR-034-no-client-db-writes]]
from writes to reads.

### I2. Every write returns the full row
**Fixed in the repo 2026-12-22** where rows are large or written in bulk: writes to `tests`, `topics`, `dim_word_senses`, `word_assets`,
`questions` and `corpus_sources` whose result is unused now ask for `returning='minimal'`. Left alone on purpose: small tables (about 1 KB a
row or less), where it would save almost nothing, and one-off repair scripts.

`postgrest-py` defaults to `return=representation`; in the services only `llm_calls_archive` asks for `minimal`. Average echoed row:
`tests` 55.7 kB, `topics` 19.8 kB, `dim_word_senses` 6.9 kB with a vector (0.55 kB without). Today's 1,158 `tests`
updates alone returned about 60 MB nobody read.

Fix: `returning='minimal'` wherever the result is unused, starting with `tests`, `dim_word_senses`, `topics`.

### I3. `GET /api/auth/profile` returns the whole `users` row
**Fixed in the repo 2026-12-22, live after the next deploy:** the route returns `id` only, and sign-in / device-restore read eight named
columns instead of `*`.

Includes `organization_id`, `deleted_at`, `anonymized_at` and free-test counters. The only caller found (`static/js/pages/login.js`)
checks the status code and ignores the body. Return `id` only.

### I4. Checked and fine
Answer keys and explanations are not sent when a test opens; the test queries name their columns; RLS is on for
every public table; `is_admin` / `is_moderator` are callable by anon but answer only about the caller.

## Findings: storage

**Done 2026-12-22.** D1: another session finished the move and ran `VACUUM FULL` (106 to 20 MB; see [[decisions/ADR-083-word-asset-content-in-storage]]).
D2: `VACUUM (FULL, ANALYZE) public.exercises` run at 10:55 UTC with the owner's approval: 92 to 63 MB, 183,909 rows before and after, same
ids and content versions, all 8 indexes valid. **Database now 344 MB of 500.**

| # | Item | Evidence | Saving (estimate) |
|---|---|---|---|
| D1 | `word_assets`: finish the backfill, then `VACUUM FULL` | 97 MB heap holds 29 MB of live data, 15 MB of which is still to move (1,981 of 13,876 senses) | **~84 MB** |
| D2 | `exercises`: `VACUUM FULL` | 77 MB heap holds 45 MB of live data | **~30 MB** |
| D3 | `exercises.tags` judge metadata | 11.4 MB on 90,131 rows; `sentence_validity_judge` has 7 distinct values over 52,081 rows | ~11 MB |
| D4 | Orphaned `exercise-content` files | **Corrected 2026-12-22:** 656 Japanese files (4.7 MB) have no row pointing at them. The first count (12,045 files, 51 MB) wrongly included 11,389 learner explanation files under `explanations/` (in use, 47 MB) | **Done 2026-12-22** by another session: the 656 files are deleted, nothing live is missing |
| D5 | `storage.objects` indexes | 36.6 MB of indexes for 18 MB of rows; one unique index is 15.6 MB against 4.7 MB for a similar one | **Done 2026-12-22 (owner approved): 21.7 MB.** Seven indexes rebuilt, 40.4 to 18.7 MB |
| D6 | `tests.passage_embedding`, `topics.embedding` as `vector(1536)` | 5.7 + 2.1 MB; used only for duplicate checks when generating | ~6 MB as `halfvec(512)` |
| D7 | `dim_word_senses` `VACUUM FULL` | 11 % dead space | ~6 MB |
| D8 | `corpus_sources.raw_text` | 2.9 MB for 8 rows | ~3 MB if moved to a file |
| D9 | `backup` schema | 2.4 MB, made 2026-12-21 | ~2 MB once that change is trusted |
| D10 | `idx_dv_level_tag` | index on a column that is NULL in every row | 0.3 MB |

D1 + D2 take the database to about **340 MB**; with D3 and D6–D10, about **310 MB**, before D5.

Notes:
- Dead space is reused by later rows, so it is not permanently lost, but it counts towards the cap.
- `VACUUM FULL` locks the table and writes a second copy first. Do `word_assets` first (peak about 475 MB), then
  `exercises` (peak about 430 MB). The other order peaks at about 515 MB, over the cap.
- D3: `v_ladder_judge_reject_rates` reads these keys. Archive or summarise before removing.
- D4: `scripts/sweep_exercise_content.py` removes only these; it never lists `explanations/` or `_archive/`. **Never delete the bucket's
  unreferenced files by comparing with `exercises` alone.** In the 2026-12-22 dry run en and zh had none and ja timed out while listing (2 s limit).
- D5: a Supabase-owned table; `postgres` holds `MAINTAIN`, so `REINDEX INDEX` works. Use the plain form, one index per transaction with
  `lock_timeout`: 0.05–0.9 s each and it rolls back cleanly. A failed `CONCURRENTLY` leaves an index `postgres` may not drop. Expect it to
  grow back after another large file move.
- D6: truncating to 512 dimensions shifts similarity scores, so the match thresholds need re-checking.

## Recommended order

1. **Let the backfill finish, then D1 and D2** (done 2026-12-22).
2. **I1** revoke public reads (done 2026-12-22); **I3** trim the profile response (repo, awaiting deploy).
3. **S1** region (owner decision, no code).
4. **S2** gloss pools as files (repo, awaiting deploy); find out why the app restarts so often.
5. **I2** minimal returns (repo, awaiting deploy) and **S6** batched bulk writes (done 2026-12-22; the converted scripts are in the repo).
6. **S4** and **S3** (done 2026-12-22).
7. **D4** and **D5** (done 2026-12-22); **D3**, D6–D10 can wait until the database nears about 430 MB (326 MB after D5).
8. **S5** embedding table; later, one `word_assets` row per sense instead of seven (`exercises.word_asset_id` depends on it).

## Looked at and not recommended

- **Indexing the 47 foreign keys** the Supabase linter lists: mostly tiny tables; it would add write cost for nothing.
- **Dropping all 39 "unused" indexes:** 1.3 MB in total. Only `idx_ea_user_response_gin` matters, because it is updated on every attempt.
- **Vector (HNSW) index on senses:** exact search over one language took 92 ms, and placement distractors are already cached.
- **Turning `exercise_type` into a number:** about 3 MB for a change across most of the code.

## Method and limits
Catalog sizes, `pg_column_size` sums, `pg_stat_statements` (since 2026-01-03, so partly historical), `EXPLAIN (ANALYZE, BUFFERS)`, Supabase
advisors, 24 h of edge logs, code search. Savings are arithmetic from live row sizes, not trial runs. No proposed index was built
or tested.

## Related Pages
- [[database/schema.tech]]
- [[decisions/ADR-049-exercise-content-in-storage]]
- [[decisions/ADR-083-word-asset-content-in-storage]]
- [[decisions/ADR-054-exam-word-lists-in-storage]]
