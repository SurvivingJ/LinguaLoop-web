---
title: "ADR-083: word_assets.content moves to Storage, one file per sense"
status: accepted
date: 2026-12-12
---

# ADR-083: word_assets.content moves to Storage, one file per sense

Status: **accepted** (owner go-ahead 2026-12-13; code review 2026-12-11, item 8; TASK-1217). **Migration applied live 2026-12-13** (columns, move/restore functions, view, private bucket). **Backfill run 2026-12-21 to 2026-12-22** (owner go-ahead): all 96,930 rows (13,876 senses) have a `content_path` and `content` is NULL; `--verify` checked every row (see Rollout). `VACUUM FULL` run 2026-12-22. Pattern: [[decisions/ADR-049-exercise-content-in-storage]].

## Context
The database is at 439 of 500 MB. `word_assets` is 112 MB, of which `content` (jsonb) is about 81 MB across 96,930 rows and 13,876 senses. Content is read per sense (renderer, explanation writer, admin) and written by the asset pipeline once per (sense, asset_type).

## Decision
1. **One JSON file per sense**, `word-asset-content/{lang}/{sense_id}.{sha256[:16]}.json`, holding `{asset_type: content}` for every asset of that sense. One file per row would add ~97k `storage.objects` rows (~600 B each) to the same database and undo part of the saving.
2. Files are **content-addressed and never overwritten**. A write builds a new file from the sense's current content plus the batch of new assets, then repoints every row of the sense. Readers verify the hash. Since 2026-12-27 a sense's assets written together make one file (before, one per asset, each leaving the previous file unused).
3. `word_assets` gains `content_path text` and `sentence_n smallint` (the one number `v_ladder_judge_reject_rates` read from content); `content` becomes nullable with a CHECK that one of `content` / `content_path` is set. Rows with inline content still win, so the change is reversible row by row.
4. ~~`WORD_ASSET_CONTENT_MODE`: `off` / `read` / `write`~~ **Removed 2026-12-19** (owner, 2026-12-18: code changes ship live, no environment switch between new and old code). There is one path: readers select `content_path` and hydrate from files where `content` is NULL; new and regenerated assets are written to files. Inline content still wins, so rows not yet moved keep working. Deploying the code is therefore also what starts writing new assets to Storage.
5. The backfill (`scripts/backfill_word_asset_content.py`) is dry-run by default, moves a sense only after reading its file back and comparing, and the move RPC only nulls a row whose content still equals what was written. `--verify` checks every pointer; `--restore` puts content back inline.

## Rollout
1. **Done.** `migrations/word_assets_content_storage.sql` applied 2026-12-13. PR #69 merged; the reader code with no environment switch was on `main` and deployed by 2026-12-21 20:21 UTC (Railway status on GitHub).
2. **Done 2026-12-21 to 2026-12-22.** Dry run: 13,876 senses, 96,930 rows, 117.2 MB of JSON (the "about 81 MB" below was the compressed size in the database). Moved in chunks of up to 2,000 senses, each followed by `--verify` and `VACUUM public.word_assets;`. The last verify checked 96,930 rows; one file (sense 117928) could not be read at first and passed on a second read. 13,876 files (112 MB) in the bucket, all referenced. `v_ladder_judge_reject_rates` returns the same numbers as before.
3. **Done 2026-12-22** (owner asked, sooner than the planned week): `VACUUM FULL public.word_assets;`, table 106 MB to 20 MB, database 459 MB to 374 MB. New and regenerated assets already go to files.
4. Rollback: `--restore --apply`, deploy code that no longer writes files, then `migrations/word_assets_content_storage_rollback.sql`.

## Consequences
- The database went from 418 MB before the move to 374 MB after `VACUUM FULL`; Storage grew by 112 MB (uncompressed JSON).
- A render or explanation of a sense costs one Storage GET on a cold cache (LRU of 512 bundles per process).
- SQL can no longer read word asset content directly; anything new that needs it must go through the Python reader. The offline snapshot tool (`scratch_offline/nt_snapshot.py`, and `staging/rest_snapshot.py` through it) selects `content_path` and fills `content` from Storage in `add`, so the fat-seed scripts' snapshots keep the old shape (2026-12-20).

## Alternatives Considered
- **One file per row** — rejected: ~97k Storage rows in the same database.
- **Compress content in place** (TOAST already compresses) — little left to gain.
- **Delete old asset types** — content is still rendered; not a size decision.
