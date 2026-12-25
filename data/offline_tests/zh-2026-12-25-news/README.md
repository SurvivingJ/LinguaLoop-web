# 100 Chinese tests: economics, finance and data (2026-12-25)

News reports and newspaper editorials in Chinese, five questions each. Nothing here is in the database yet.

| | Reports | Editorials | Total |
|---|---|---|---|
| Economics | 21 | 15 | 36 |
| Finance | 21 | 13 | 34 |
| Data | 17 | 13 | 30 |
| **Total** | **59** | **41** | **100** |

| Level in the app | Tests | Average length |
|---|---|---|
| 4 | 20 | 419 characters |
| 5 | 45 | 491 characters |
| 6 | 35 | 735 characters |

Each test has one question on a word in context, one on the main idea, one on a detail, one inference and one on
the writer's purpose. Every question has a short explanation of the answer in Chinese.

## Files

| File | What it is |
|---|---|
| `tests.jsonl.xz`, `manifest.json` | The bundle the upload script reads |
| `topics.sql` | The 100 topics. Run it first |
| `tests.md` | All tests to read, right answers in bold |
| `index.csv` | One line per test: level, subject, kind, title, id |
| `keep-explanations.patch` | Small code change that stores the explanations (step 2) |

## Upload

Run everything from the repository root, with the usual keys in `.env`.

1. **Topics.** Run `topics.sql` in the Supabase SQL editor. It adds 100 rows to `topics` in two existing categories
   and queues nothing. Do this before the dry run too: the script stops with an error at a missing topic.
   It is safe to run twice.
2. **Explanations (optional).** `GeneratedQuestion` has no field for the explanation, so the upload drops it.
   To keep the 500 explanations, apply the patch first:

   ```bash
   git apply data/offline_tests/zh-2026-12-25-news/keep-explanations.patch
   ```

3. **Dry run.** Writes nothing. Expect `100 loaded, 0 skipped, 0 failed`.

   ```bash
   python -m scripts.upload_offline_tests --bundle data/offline_tests/zh-2026-12-25-news
   ```

4. **Ten tests, then look at them in the app.** This makes audio with Azure and uses an LLM for words the
   dictionary lacks, so it costs a little.

   ```bash
   LLM_CALLS_DB_LOGGING=false python -m scripts.upload_offline_tests \
     --bundle data/offline_tests/zh-2026-12-25-news --apply --limit 10
   ```

5. **The rest.** The same command without `--limit 10`. Tests that are already in are skipped, so it can be
   stopped and started again. Expect about 4.5 MB in the database (45 KB a test, the figure in the script).

If the work words from pull request 138 (`data/sense_seeding/zh_work/`) are going in too, upload those first. Many of its work words appear in these passages, and
words that are already in the dictionary need no new meaning.

## What the upload does not do

Run these afterwards, in this order. `wiki/scripts/` describes each one.

| Step | Command | Cost |
|---|---|---|
| Pinyin over the passages | `python scripts/batch_generate_pinyin.py` | none, or an LLM with `--resolve-polyphones` |
| Example sentences | `python scripts/build_test_sentences.py --apply` | none |
| Level check | `python scripts/retier_tests_with_jev.py --apply` (try `--limit 10` first) | one LLM call a test |
| Embeddings, for the near-duplicate check | `python scripts/backfill_passage_embeddings.py --language 1 --apply` | small |

English translations of the sentences come from the sentence reference pipeline
(`wiki/scripts/dual-translation.md`) and are not part of this pack.

The levels here are the writer's own judgement. The level check may move some tests.

As of 2026-12-25 the live dictionary has wrong readings for 去重 (should be qù chóng), 标准差 (biāo zhǔn chā) and
方差 (fāng chā). The data tests use them.

## Check, hide or remove

```sql
-- expect 100 tests and 500 questions
SELECT count(DISTINCT t.id) AS tests, count(q.id) AS questions
FROM tests t JOIN questions q ON q.test_id = t.id
WHERE t.generation_model = 'claude-authored-2026-12-25-news';

-- hide them all
UPDATE tests SET is_active = false WHERE generation_model = 'claude-authored-2026-12-25-news';
```

## Facts, names and sources

The news is made up. Cities (云湾市, 岚港市, 澜州市, 望川市, 汐城), counties (泽远县, 青谷县), countries (南屿国,
海泽国, 北澜国), companies, people and all their figures are invented. No real company or person is quoted. The
invented names were searched for on the web and nothing turned up, which is weak evidence that no one uses them.

A few pieces, mostly editorials, use real facts:

| Test | Fact | Source |
|---|---|---|
| 30 | Baumol and Bowen's string quartet | https://www.chicagobooth.edu/review/diagnosing-william-baumols-cost-disease |
| 65 | The US yield curve inverted in 2022 and no recession had followed | https://www.nbcnews.com/business/economy/indicator-foretold-almost-every-recession-doesnt-seem-working-anymore-rcna163522 |
| 67 | ESG ratings agree far less than credit ratings (0.54 against 0.92) | https://mitsloan.mit.edu/sustainability-initiative/aggregate-confusion-project and https://papers.ssrn.com/abstract=3438533 |
| 70 | How Silicon Valley Bank failed | https://www.federalreserve.gov/publications/2023-april-svb-executive-summary.htm |
| 87 | Goodhart's law | https://en.wikipedia.org/wiki/Goodhart%27s_law |
| 96 | Benford's law | https://en.wikipedia.org/wiki/Benford%27s_law and https://www.journalofaccountancy.com/issues/1999/may/nigrini.html |
| 97 | The 1936 Literary Digest poll | https://en.wikipedia.org/wiki/The_Literary_Digest |
| 99 | Differential privacy in the 2020 US census | https://en.wikipedia.org/wiki/Differential_privacy and https://www.census.gov/content/dam/Census/library/factsheets/2021/differential-privacy-and-the-2020-census.pdf |

Three were checked less closely, from search results without opening the page: losses weigh about twice as much as
gains (test 54), the study of short selling bans (test 66, https://cepr.org/voxeu/columns/short-selling-bans-crisis-misguided-policy)
and the month the US yield curve turned back (test 65).

## Checked

- 123 sums in the passages (growth rates, shares, yields, totals) were recalculated.
- Every question has four different choices, the quoted words are in the passage, and right answers are spread evenly
  over A to D. The right answer is never the only longest choice.
- No title or topic matches a live test or topic, and no passage shares 13 characters in a row with an earlier Chinese
  bundle.
- The upload script was run on all 100 with a stand-in database and stand-in audio: 100 loaded, and a second run
  skipped all 100.

## Not checked

- No native speaker, economist or teacher has read these. The same writer wrote and reviewed them.
- The words were not compared with an official HSK list. Levels 5 and 6 are meant for about HSK 7 to 9.
- The dry run against the real database, the audio and the pinyin.
