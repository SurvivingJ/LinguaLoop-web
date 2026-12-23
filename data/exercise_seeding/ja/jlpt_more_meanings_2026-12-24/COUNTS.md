# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 179 | 299 | 92 |
| N4 | 162 | 256 | 0 |
| N3 | 412 | 602 | 0 |
| N2 | 182 | 235 | 0 |
| N1 | 71 | 86 | 0 |
| All | 1,006 | 1,478 | 92 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1478 meanings would be written (8868 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1478 meanings (8868 rows)` |
| `verify.sql` after | `pack_meanings = 1478`, `pack_rows = 8868` |
| `exercises` | `'to upload': 92`, 1 batches |
| after the upload | `ja_senses_with_core` up by 92, `ja_asset_rows` up by 644 |
