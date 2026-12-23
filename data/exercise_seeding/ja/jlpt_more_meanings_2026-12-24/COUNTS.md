# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 196 | 341 | 0 |
| N4 | 172 | 277 | 0 |
| N3 | 417 | 615 | 0 |
| N2 | 184 | 239 | 0 |
| All | 969 | 1,472 | 0 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1472 meanings would be written (8832 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1472 meanings (8832 rows)` |
| `verify.sql` after | `pack_meanings = 1472`, `pack_rows = 8832` |
| `exercises` | `'to upload': 0`, 0 batches |
| after the upload | `ja_senses_with_core` up by 0, `ja_asset_rows` up by 0 |
