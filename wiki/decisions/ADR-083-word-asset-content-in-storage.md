---
title: "ADR-083: word_assets.content moves to Storage, one file per sense"
status: accepted
date: 2026-12-12
---

# ADR-083: word_assets.content moves to Storage, one file per sense

Status: **accepted** (owner go-ahead 2026-12-13; code review 2026-12-11, item 8; TASK-1217). **Migration applied live 2026-12-13** (columns, move/restore functions, view, private bucket). **The backfill has not been run**: it needs the reader code deployed with `WORD_ASSET_CONTENT_MODE=read` first (PR #69 is not in `main`), otherwise the live site would read rows whose content is NULL. Pattern: [[decisions/ADR-049-exercise-content-in-storage]].

## Context
The database is at 439 of 500 MB. `word_assets` is 112 MB, of which `content` (jsonb) is about 81 MB across 96,930 rows and 13,876 senses. Content is read per sense (renderer, explanation writer, admin) and written by the asset pipeline once per (sense, asset_type).

## Decision
1. **One JSON file per sense**, `word-asset-content/{lang}/{sense_id}.{sha256[:16]}.json`, holding `{asset_type: content}` for every asset of that sense. One file per row would add ~97k `storage.objects` rows (~600 B each) to the same database and undo part of the saving.
2. Files are **content-addressed and never overwritten**. A write builds a new file from the sense's current content plus the new asset, then repoints every row of the sense. Readers verify the hash.
3. `word_assets` gains `content_path text` and `sentence_n smallint` (the one number `v_ladder_judge_reject_rates` read from content); `content` becomes nullable with a CHECK that one of `content` / `content_path` is set. Rows with inline content still win, so the change is reversible row by row.
4. `WORD_ASSET_CONTENT_MODE`: `off` (default; today's behaviour, no new columns needed), `read` (readers hydrate from files; writes stay inline), `write` (new assets go to files).
5. The backfill (`scripts/backfill_word_asset_content.py`) is dry-run by default, moves a sense only after reading its file back and comparing, and the move RPC only nulls a row whose content still equals what was written. `--verify` checks every pointer; `--restore` puts content back inline.

## Rollout
1. ~~Apply `migrations/word_assets_content_storage.sql`~~ (done 2026-12-13); merge PR #69, deploy with `WORD_ASSET_CONTENT_MODE=read` (owner).
2. Dry run, then `--apply --max-senses 500`, `--verify`, `VACUUM public.word_assets;` — repeat in chunks.
3. Switch to `write`. After a week, `VACUUM FULL public.word_assets;` to return the space.
4. Rollback: `--restore --apply`, mode `off`, then `migrations/word_assets_content_storage_rollback.sql`.

## Consequences
- About 80 MB returned to the database after VACUUM FULL; Storage grows by roughly the same (compressible JSON).
- A render or explanation of a sense costs one Storage GET on a cold cache (LRU of 512 bundles per process).
- SQL can no longer read word asset content directly; anything new that needs it must go through the Python reader. The offline snapshot tool (`scratch_offline/nt_snapshot.py`, and `staging/rest_snapshot.py` through it) selects `content_path` and fills `content` from Storage in `add`, so the fat-seed scripts' snapshots keep the old shape (2026-12-20).

## Alternatives Considered
- **One file per row** — rejected: ~97k Storage rows in the same database.
- **Compress content in place** (TOAST already compresses) — little left to gain.
- **Delete old asset types** — content is still rendered; not a size decision.
