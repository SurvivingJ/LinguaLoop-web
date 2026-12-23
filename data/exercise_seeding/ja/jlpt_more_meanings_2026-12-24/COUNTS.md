# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 179 | 298 | 232 |
| N4 | 162 | 256 | 0 |
| N3 | 412 | 602 | 0 |
| N2 | 182 | 235 | 0 |
| N1 | 71 | 86 | 0 |
| All | 1,006 | 1,477 | 232 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1477 meanings would be written (8862 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1477 meanings (8862 rows)` |
| `verify.sql` after | `pack_meanings = 1477`, `pack_rows = 8862` |
| `exercises` | `'to upload': 232`, 3 batches |
| after the upload | `ja_senses_with_core` up by 232, `ja_asset_rows` up by 1624 |
