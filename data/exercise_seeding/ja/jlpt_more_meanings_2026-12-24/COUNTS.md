# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 179 | 298 | 298 |
| N4 | 161 | 255 | 255 |
| N3 | 412 | 602 | 602 |
| N2 | 182 | 235 | 235 |
| N1 | 71 | 86 | 86 |
| All | 1,005 | 1,476 | 1,476 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1476 meanings would be written (8856 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1476 meanings (8856 rows)` |
| `verify.sql` after | `pack_meanings = 1476`, `pack_rows = 8856` |
| `exercises` | `'to upload': 1476`, 15 batches |
| after the upload | `ja_senses_with_core` up by 1476, `ja_asset_rows` up by 10332 |
