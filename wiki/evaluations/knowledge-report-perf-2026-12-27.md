---
title: "Knowledge report speed on live data"
type: evaluation
status: complete
last_updated: 2026-12-27
---

# Knowledge report speed on live data (2026-12-27)

TASK-1054, against the budgets of [[features/knowledge-report.tech]] §9. Postgres
17.4, `work_mem` 2,184 kB, `plan_cache_mode` auto. Every statement was a read;
`<u>` stands for the learner with the most rows (706, Chinese).

## Result

| Call | Budget | Best warm run | Verdict |
|---|---|---|---|
| `knowledge_report_summary`, 706 rows | ≤ 100 ms | 42 ms | met |
| `knowledge_report_words` (50 rows), 706 rows | ≤ 80 ms | 35 ms | met |
| `knowledge_frame_bands`, recount | ≤ 300 ms | 103 ms (cold: 1,560 ms) | met warm, not cold |
| summary at 26,000 rows | ≤ 600 ms | 519 ms (includes about 265 ms of row generator) | met |
| words page at 26,000 rows | ≤ 600 ms | 475 ms (same) | met |
| no temp-file writes at 26,000 rows | 0 blocks | summary 520, words 576 blocks (about 4 to 4.5 MB) | **not met** |

The snapshot-plus-delta fallback is **not** triggered: it is for a real learner
with 10,000 or more rows whose summary p50 is over 500 ms, and the largest
learner has 706.

## What the database has recorded since 2026-01-03

`pg_stat_statements`, calls made through the API (it keeps no percentiles, and it
includes calls made while the feature was being built):

| Function | Calls | Mean | Worst |
|---|---|---|---|
| `knowledge_report_summary` | 244 | 373 ms | 7.9 s |
| `knowledge_report_summary` (second query shape) | 16 | 1,646 ms | 4.8 s |
| `knowledge_frame_bands` | 149 | 1,689 ms | 7.2 s |
| `knowledge_list_buckets` | 15 | 209 ms | 1.6 s |

So real calls are sometimes far slower than the warm runs. The first summary call
of this measurement did not finish within the tool's 60 s limit; the same call
then ran in 42 to 44 ms twice and nothing was left running. The cause of that one
stall was not found. The reference probe (300,000-row `generate_series`) took
98 ms.

## How to fix what fails

1. **Temp files.** Give the two functions more sort memory, for example
   `ALTER FUNCTION public.knowledge_report_summary(uuid, smallint, timestamptz, integer, timestamptz[]) SET work_mem = '8MB';`
   and the same for `knowledge_report_words`, then re-run the 26,000-row probe
   (TASK-1398). Nothing is slow for a learner today.
2. **The cold recount.** The live `knowledge_frame_bands` saves its result for
   24 hours, so one learner a day pays for the recount. Calling it from the
   nightly snapshot job would move that cost away from learners (same task).

## Runs

Function calls, each in its own session:

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT public.knowledge_report_summary('<u>'::uuid, 1::smallint);   -- >60 s (once), 41.6, 44.3 ms
SELECT public.knowledge_report_words('<u>'::uuid, 1::smallint, 2::smallint);
                                                                    -- 1,623 (cold), 35.4, 35.7 ms
SELECT public.knowledge_calibration_inputs('<u>'::uuid, 1::smallint, now(), 180, NULL::smallint, NULL::uuid);
                                                                    -- 228 ms
```

A second learner (87 rows, English): summary 153 ms. The summary body with the
values written in as literals: 33 ms.

The recount (the function itself was not called, because it can write its saved
copy):

```sql
EXPLAIN (ANALYZE, BUFFERS)
WITH c AS (SELECT p.word_language_id l, p.definition_language_id d, p.zipf_band b,
                  count(DISTINCT p.vocab_id) n
             FROM calibration_anchor_pool p
            WHERE p.has_embedding
              AND NOT EXISTS (SELECT 1 FROM dim_word_senses s WHERE s.id = p.sense_id AND s.sense_rank <> 1)
              AND NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist bl WHERE bl.sense_id = p.sense_id)
            GROUP BY 1, 2, 3)
SELECT count(*), sum(n) FROM c;                                     -- 1,560 (cold), 103 ms
```

26,000 rows: in a read-only transaction, a `DO` block took each function's body
from `pg_proc`, put the parameter values in as literals, replaced
`user_vocabulary_knowledge k` with the generator below and ran
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` three times. Summary: 830, 522,
519 ms. Words: 474, 475, 475 ms. Generator alone: 272, 265, 265 ms.

```sql
(SELECT r.*
   FROM (SELECT t FROM user_vocabulary_knowledge t
          WHERE t.user_id = '<u>' AND t.language_id = 1 LIMIT 1) t0
  CROSS JOIN (SELECT id FROM dim_word_senses WHERE word_language_id = 1 ORDER BY id LIMIT 26000) d
  CROSS JOIN LATERAL jsonb_populate_record(t0.t, jsonb_build_object(
        'sense_id', d.id, 'p_known', (d.id % 100) / 100.0,
        'last_evidence_at', now() - (d.id % 120) * interval '1 day')) r) k
```

Literal values give a plan made for those values; a function call plans without
them, so the 26,000-row figures are a lower bound for the call.
