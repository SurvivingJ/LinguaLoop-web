---
title: Master Task List
last_updated: 2026-12-22
---

# Master Task List

Open work only, one table per topic, built from the task files on 2026-12-22. A task's own file has its full description and wins if the two disagree. Finished tasks stay in their files; fully finished files are in `wiki/tasklist/archive/`. The previous version of this page, with its long change history, is [[tasklist/archive/master-pre-2026-12-22]].

## Summary

| Status | Count |
|--------|-------|
| `[ ]` To do | 109 |
| `[~]` Started | 19 |
| `[?]` Waiting for a decision, a device, data or money | 77 |
| `[x]` Done, in files that still have open work | 301 |
| Won't do or replaced | 6 |

## Worth a decision first

| ID | Why |
|---|---|
| TASK-1375 | The live server has not been able to write new exercises since November. |
| TASK-1373 | "Weakest word first" does not work for Chinese and Japanese. The fix is planned; the database change needs a yes. |
| TASK-1237 | One written migration is not live, so model-written explanations are lost at every restart. |
| TASK-1335 | Shadowing works, but without per-sentence audio. |
| TASK-1034 (content seeding) | How much database space to buy or save before adding more words. |

## Two tasks, one number

Branches that ran side by side reused some numbers. They were left as they are because code and commits quote them. Name the topic as well as the number for: TASK-976 to TASK-1000 (billing; mobile shell or 16 November fixes) and TASK-1034 to TASK-1043 (My vocabulary; content seeding). **The next free number is TASK-1379** (1361 to 1367 are used on the unmerged branch `claude/youthful-euler-k3gznj`).

## Open tasks

### Welcome flow for new learners
[[tasklist/welcome-flow.tasks]] · 2 of 7 done

| ID | Task | Status | Size | Note |
|----|------|--------|------|------|
| TASK-1363 | Open the placement at the stated level | [?] Waiting | M | deploy (TASK-1367) |
| TASK-1364 | Welcome API: options and save | [?] Waiting | M | deploy (TASK-1367) |
| TASK-1365 | Welcome page: the guided steps | [?] Waiting | L | deploy (TASK-1367) |
| TASK-1366 | Translate and review the welcome text | [~] Started | S | native speaker |
| TASK-1367 | Launch and check the welcome flow | [ ] To do | S |  |

### Test answers that give themselves away by length
[[tasklist/answer-length-distractors.tasks]] · 0 of 4 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1349 | Judged preview of 10 rewrites per language | [?] Waiting | S | needs an OpenRouter key whose limit allows the judge's calls (owner), and the owner's go-ahead to spend on it |
| TASK-1350 | First live batch of 50 | [?] Waiting | S | after TASK-1349 and the owner's go-ahead |
| TASK-1351 | Rewrite the remaining flagged questions in batches | [?] Waiting | M | after TASK-1350 |
| TASK-1352 | Give the distractor judge a token cap | [ ] To do | XS |  |

### Billing and plans
[[tasklist/billing.tasks]] · 11 of 25 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-976 | Docs reconciliation before billing work | [ ] To do | XS |  |
| TASK-977 | Settle the balance store (users.tokens vs user_tokens) | [ ] To do | S |  |
| TASK-978 | Migration — plans, prices, subscriptions, entitlements (LIVE-DB, approval) | [ ] To do | M |  |
| TASK-979 | Migration — credit ledger and RPCs (LIVE-DB, approval) | [ ] To do | L |  |
| TASK-980 | Entitlements service, flag and endpoint | [ ] To do | M |  |
| TASK-981 | Credits service and quote endpoint | [ ] To do | S |  |
| TASK-983 | Stripe webhook route with idempotency and event dispatch | [ ] To do | L |  |
| TASK-984 | Stripe provisioning, checkout and portal | [ ] To do | M |  |
| TASK-986 | Scheduled billing jobs and nightly reconciliation | [ ] To do | S |  |
| TASK-988 | Daily session and prestudy clamps for Free | [?] Waiting | M | owner decision |
| TASK-992 | Fix DT cost logging (prerequisite for the D9 re-price data) | [ ] To do | S |  |
| TASK-995 | Billing UI — pricing page, paywall, credit chips, billing settings | [ ] To do | L |  |
| TASK-996 | Trial and lifecycle emails (21-day Pro trial, no card) | [?] Waiting | M | needs D17 (age policy). The trial shape is decided (D5). |
| TASK-1000 | Tutor workspace — invite students, assign tests and word lists, see results | [~] Started | XL |  |

### Vocabulary check
[[tasklist/calibration.tasks]] · 23 of 26 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-763 | Re-tune the cosine ceiling from response data | [?] Waiting | S | needs real learner traffic (harness ready) |
| TASK-777 | Offline LLM synonym judge over the distractor cache | [?] Waiting | M | Open question — paused 2026-09-14 by decision; do not start |

### Judges for wrong options
[[tasklist/distractor-judge-calibration.tasks]] · 7 of 10 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-717 | Make the judge's dead prompt slots load-bearing | [~] Started | M | Partially done (2026-08-16) — plumbing shipped, prompt fix measured and |
| TASK-723 | Put every judge on one Likert 1-5 scale with anchored band definitions | [~] Started | M | Entailment half DONE, activated, measured and verified (2026-08-19). Cloze half |
| TASK-726 | Build the distractor-plausibility gold set | [~] Started | M | machine half done 2026-08-19; blocked on human adjudication |

### Translation: lock-in drill
[[tasklist/dt-answer-lockin-drill.tasks]] · 11 of 12 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1327 | Try the drill on a real phone with a Japanese and a Chinese IME | [?] Waiting | S | (needs a person with a device) |

### Translation: guided repair
[[tasklist/dt-guided-self-repair.tasks]] · 18 of 22 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-967 | Authenticated end-to-end test | [?] Waiting | M | needs a staging database (or the owner's permission to write test rows in production) plus a test-account credential; and TASK-966. Closest… |
| TASK-971 | Real-device, Safari, screen-reader and IME testing | [ ] To do | M |  |
| TASK-972 | Native-speaker review of hint templates and zh/ja UI strings | [?] Waiting | M | no reviewer named (same as TASK-938) |
| TASK-973 | Evaluate the one-sentence re-check on real submissions | [?] Waiting | M | needs real repair sessions (TASK-966, TASK-974) |

### Translation: the grader
[[tasklist/dt-single-call-grader.tasks]] · 2 of 7 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-936 | Shadow run of the single-call grader on real submissions | [?] Waiting | M | owner decision needed. The grader was turned on by default on 2026-11-14 without this run (no shadow run on real submissions has been done), and… |
| TASK-938 | Native-speaker review of single-call explanations and hint templates | [?] Waiting | M | no reviewer named (open question in [[evaluations/dt-decision-grading-2026-11-14]]). More pressing since 2026-11-14: the grading model's own L1… |
| TASK-941 | Keep whole-sentence corrections out of cloze cards and profile synthesis | [ ] To do | S |  |

### Translation: mistake types
[[tasklist/dt-taxonomy-v6.tasks]] · 19 of 22 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-854 | Post-cutover verification (1 week) (snapshot retirement moot) | [ ] To do | S | unblocked by TASK-853 (done 2026-11-14), but the clock starts only once workers are restarted and the branch is deployed |
| TASK-855 | (Optional, later) jev bucket question flow for DT grading | [?] Waiting | XL | needs: jev porting of plural_number / zh+ja topic_comment finished (their jev_bucket is still "pending"), a new ADR deciding a jev-backed DT typer is… |
| TASK-970 | Rewrite business-rules/translation-error-taxonomy.md for taxonomy v6 | [ ] To do | S | TODO added 2026-11-14 by the cutover update; the page only got an additive banner |

### Translation: saving
[[tasklist/dt-transactional-save.tasks]] · 2 of 3 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1355 | Decide: take the submission lock before grading? | [?] Waiting | M | owner decision |

### Cost of making exercises
[[tasklist/exercise-gen-cost.tasks]] · 12 of 21 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-812 | Stable-prefix ordering + cache-token logging + judge max_tokens caps | [~] Started | M | cache-token logging done 2026-09-27; stable-prefix reorder deferred |
| TASK-814 | Collapse A/B variant doubling | [?] Waiting | L | bundle failed non-inferiority 2026-10-03; attribution pending clean |
| TASK-815 | Bundle generation call (P2+P3+L4+typed) | [?] Waiting | XL | bundle failed non-inferiority 2026-10-03; attribution pending clean |
| TASK-816 | Bundle judge call | [?] Waiting | L | bundle failed non-inferiority 2026-10-03; attribution pending clean |
| TASK-817 | Model bake-off (qwen arms zh/ja, any-model arms en) | [?] Waiting | M | pending Phase 0 reference set (TASK-806) and scoring protocol |
| TASK-818 | Batch API backfill | [?] Waiting | M | pending Phase 0 baseline and the collapsed call shape. Phase 3 — |
| TASK-858 | Re-run arm F (en generation on gemini-3.5-flash-lite) | [?] Waiting | S | OpenRouter credit exhausted (402) |
| TASK-859 | Re-test bundle mode with budget reasoning | [ ] To do | M |  |
| TASK-860 | Coverage-metric variance study (control-vs-control rerun) | [ ] To do | M |  |

### Fixes, 16 November
[[tasklist/fixes-2026-11-16.tasks]] · 9 of 18 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-992 | Return produce_available from test submit | [ ] To do | S |  |
| TASK-995 | Stale stored Produce flag | [ ] To do | XS |  |
| TASK-996 | Pinyin data clean-up (classifier display column, combined pronunciations) | [?] Waiting | M | needs LIVE-DB approval (data write) |
| TASK-1000 | Verify the paths the 2026-11-16 fixes could not reach | [~] Started | M |  |
| TASK-1001 | Dual translation — owner decisions left by the 2026-11-17 work | [?] Waiting | S | owner decision on (2) and (3); (1) decided 2026-11-17 |
| TASK-1002 | Measure-word drill — owner decisions and content gaps after TASK-998 | [ ] To do | M | (content gaps); promotion question decided 2026-11-17 |
| TASK-1004 | Basic-word knowledge — the open proposals of ADR-047 | [ ] To do | L |  |
| TASK-1005 | Tone marks on the last numbered-pinyin surfaces | [ ] To do | S |  |
| TASK-1006 | Dual translation — small UX gaps after the all-done / preview work | [ ] To do | XS |  |

### Fixes, 26 November
[[tasklist/fixes-2026-11-26.tasks]] · 9 of 20 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1237 | OWNER — apply migrations/exercise_explanations.sql | [?] Waiting | XS | live apply (owner) |
| TASK-1238 | English glosses for Chinese words that have none | [ ] To do | L |  |
| TASK-1240 | Serialise new-word admission per (user, language) | [ ] To do | M |  |
| TASK-1241 | Prestudy spot-the-error / pick-the-sentence show per-option explanations | [ ] To do | S |  |
| TASK-1243 | Generator writes NL definition options | [ ] To do | S |  |
| TASK-1245 | OWNER — the OpenRouter key is almost out of credit | [?] Waiting | XS | the owner |
| TASK-1246 | Chinese explanations ahead of time | [ ] To do | M |  |
| TASK-1249 | Explanations for fill the blank, typed fill-in and word order | [ ] To do | M | (not chosen by the owner, 2026-11-27) |
| TASK-1250 | English word definitions in fill the blank, word form and synonym questions | [ ] To do | S |  |
| TASK-1251 | Listening questions: notes in English, wrong-option notes shown | [ ] To do | S |  |
| TASK-1252 | OWNER — Anthropic API credit is exhausted; then finish two held-back senses | [?] Waiting | XS | the owner |

### Found by the December wiki audit
[[tasklist/fixes-2026-12-22.tasks]] · 5 of 11 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1370 | Migration notes say "pending" for migrations that are live | [ ] To do | XS |  |
| TASK-1373 | "Weakest word first" does not work for words without collocation | [?] Waiting | S | plan ready; owner's approval |
| TASK-1375 | New exercises have not been written on the live server since November | [?] Waiting | S | owner: OpenRouter key and credit |
| TASK-1376 | Traditional Chinese text is sometimes converted wrongly | [ ] To do | S |  |
| TASK-1377 | The quarantine list cannot be written through the API | [ ] To do | XS | a database change: owner's yes |
| TASK-1378 | 干 has the wrong tone in four tests | [ ] To do | XS |  |

### Chinese grammar drills
[[tasklist/grammar-drills.tasks]] · 7 of 16 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1260 | Decide whether grammar drills join the Study Plan / daily session and feed ELO | [?] Waiting | XL | owner decision |
| TASK-1261 | Native-speaker audit of the drill content | [ ] To do | XL |  |
| TASK-1262 | Decide the languages for guide and explanation text | [?] Waiting | XL | owner decision |
| TASK-1263 | Review the es / ja / zh interface strings for the grammar-drill page | [ ] To do | S |  |
| TASK-1264 | Decide how Recall time is measured | [?] Waiting | M | owner decision |
| TASK-1265 | Improve the meaning of generated sentences | [ ] To do | M |  |
| TASK-1266 | Make the contract and script reusable for Japanese particles | [ ] To do | M |  |
| TASK-1267 | Decide whether grammar drills get audio | [?] Waiting | L | owner decision |
| TASK-1268 | Decide the relation between the measure-words topic and the Measure Word Trainer | [?] Waiting | S | owner decision |

### Idiom trainer
[[tasklist/idiom-trainer.tasks]] · 3 of 4 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1296 | Native-speaker check of the lists, cards and stories | [?] Waiting | M | owner |

### Ink and Lacquer look
[[tasklist/ink-and-lacquer.tasks]] · 8 of 9 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1345 | Check every page on real phones in light and dark, all six themes | [?] Waiting | M | (needs a device) |

### Japanese grammar drill
[[tasklist/japanese-grammar-drill.tasks]] · 3 of 4 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1288 | Native-speaker spot check of the grammar answer keys | [?] Waiting | M | owner |

### Answer-entailment judge
[[tasklist/jev-entailment-judge.tasks]] · 5 of 6 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-834 | Human-adjudicated entailment gold sample | [~] Started | M | model-adjudicated part done 2026-09-27; human confirmation owed |

### My vocabulary
[[tasklist/knowledge-report.tasks]] · 15 of 40 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1045 | GET /api/knowledge/words (Pro) with validation, gate and intent log | [ ] To do | M |  |
| TASK-1046 | Pro UI — All words and Missed recently tabs, filters, sorts, search | [ ] To do | L |  |
| TASK-1047 | Word sheet — detail RPC, route and UI (LIVE-DB) | [ ] To do | M |  |
| TASK-1048 | Export — filtered and list CSV, Anki text (Pro) | [ ] To do | M |  |
| TASK-1049 | List RPCs, word-list store and route (LIVE-DB) | [~] Started | L | store, knowledge_list_buckets (applied live 2026-12-22), level-words route built (§18); knowledge_report_list_words not written |
| TASK-1050 | List cards (summary) and the Pro Lists tab | [~] Started | M | level path built 2026-12-22 (§18); imported-list tab not built |
| TASK-1051 | "Add these words to my word list" (Pro study action) | [ ] To do | S |  |
| TASK-1052 | Word-list builder and upload script [?] | [~] Started | M | builder built and used for TASK-1053 on 2026-12-22; its tests are in tests/test_word_lists.py; HSK rates not reconciled with the research table… |
| TASK-1054 | Performance evaluation on live data | [ ] To do | S |  |
| TASK-1055 | End-to-end smoke and visual fixtures | [ ] To do | S |  |
| TASK-1056 | Validate the estimator and the ratings [?] | [?] Waiting | M | needs OQ6 (exclude 110fb390?), TASK-1061 (forced-choice items, OQ5) for part (a), and enough data (≥ 100 distinct senses for part (b); expect months) |
| TASK-1057 | Documentation reconciliation | [ ] To do | S |  |
| TASK-1059 | Pro launch gate [?] (owner) | [?] Waiting | XS | needs TASK-1053 (OQ2, OQ3; no longer the database size gate OQ13 — ADR-054, revised 2026-11-18) and the owner's acceptance of the gate (OQ28) |
| TASK-1060 | Import not-in-dictionary words with credits [?] | [?] Waiting | L | billing's credit spend path (spend_credits(8, 'sense_import'), wiki/business/pricing-plan.tech.md:401) does not exist yet; OQ30 (database growth) and… |
| TASK-1061 | Calibration forced-choice probe items [?] (LIVE-DB) | [?] Waiting | M | OQ5 (owner approval of a Calibration change) |
| TASK-1062 | Calibration selector — one lemma, rank-1 sense [?] (LIVE-DB) | [?] Waiting | M | OQ9 (owner approval of a live Calibration function change) |
| TASK-1064 | Targeted practice of an explicit word set [?] | [?] Waiting | L | OQ15 (scope with the Practice owner) |
| TASK-1065 | Evidence-kind counters or an evidence log [?] (LIVE-DB) | [?] Waiting | L | OQ16 (worth changing the seven writer functions?) and the size gate |
| TASK-1066 | Decay function clean-ups [?] (LIVE-DB) | [?] Waiting | S | OQ14 (owner approval for a live change with no staging) |
| TASK-1067 | Frequency-aware decay and a model review flag [?] | [?] Waiting | XL | OQ17 (its own ADR and validation data) |
| TASK-1068 | Learner corrections on the word sheet [?] | [?] Waiting | M | OQ18 (should self-reports write BKT state?) |
| TASK-1069 | Today card [?] | [?] Waiting | S | OQ19 (placement on Today) |
| TASK-1070 | "Upcoming tests" coverage card (Pro) [?] | [?] Waiting | M | OQ32 |
| TASK-1071 | Estimated percentage per exam level [?] | [?] Waiting | M | OQ34 and TASK-1056 |
| TASK-1072 | Goal-path layout (mockup C) in the spec and the page [~] | [~] Started | L | page built 2026-12-22 (§18); not deployed; goal stored in the browser (OQ35); per-level 30-day change not built (OQ36) |

### Speed
[[tasklist/latency.tasks]] · 8 of 10 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-931 | Keep content-generation batch jobs off learners' hours | [ ] To do | S |  |
| TASK-934 | Stop late-loading sections from pushing the page down (CLS) | [ ] To do | S | needs a layout decision |

### Teaching words ahead of a test
[[tasklist/lookahead-preteaching.tasks]] · 1 of 13 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-783 | Unjam generation_queue and give it a lease + priority | [ ] To do | S |  |
| TASK-784 | Demand-first generation — rank and generate 500 senses per language | [ ] To do | XL |  |
| TASK-785 | Extract selection_p_known as the single implementation | [ ] To do | S |  |
| TASK-786 | preteach_cohorts schema | [ ] To do | S |  |
| TASK-787 | open_preteach_cohort RPC | [ ] To do | L |  |
| TASK-788 | preteach_cohort_status + close_preteach_cohort | [ ] To do | M |  |
| TASK-789 | Queue C in the ladder intake | [ ] To do | M |  |
| TASK-790 | preteach_boost in the unified score | [ ] To do | S |  |
| TASK-791 | build_daily_session release tiebreak | [ ] To do | M |  |
| TASK-792 | Cohort telemetry and the FE surface | [ ] To do | M |  |
| TASK-793 | Reconcile target_new_rate with the cohort budget | [?] Waiting | S | needs a product decision |
| TASK-794 | Measure the fat-prompt route against the 13-call chain | [ ] To do | M |  |

### Mobile shell checks
[[tasklist/mobile-redesign.tasks]] · 3 of 14 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1007 | Real-device check — iOS Safari and Android Chrome | [ ] To do | M |  |
| TASK-976 | Check rendering with the real web fonts | [ ] To do | S |  |
| TASK-977 | Render the Forest, Inkstone and Still Water themes | [ ] To do | S |  |
| TASK-978 | Open the bottom sheets, theme dropdown and toast | [ ] To do | S |  |
| TASK-979 | Check pages with real data against the global restyle | [ ] To do | M |  |
| TASK-980 | Run the full Python test suite | [ ] To do | S |  |
| TASK-981 | Measure colour contrast of every theme | [ ] To do | S |  |
| TASK-982 | Run the Playwright E2E specs | [?] Waiting | S | needs test credentials |
| TASK-983 | Clear the remaining lint and format failures | [ ] To do | S |  |
| TASK-984 | Make the preview harness reproducible | [ ] To do | S |  |
| TASK-986 | Regression tests for the small behaviour changes | [ ] To do | S |  |

### New languages
[[tasklist/new-language-content-packs.tasks]] · 2 of 7 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1271 | Second Italian pilot with the amended briefs | [ ] To do | M |  |
| TASK-1272 | Scale the Italian pack to the profile's targets | [ ] To do | XL | (NQ3 answered: the pack stays in the repository) |
| TASK-1273 | Drill page reads a pack's built files | [ ] To do | M |  |
| TASK-1274 | Cross-field checks for pack dictionaries | [ ] To do | S |  |
| TASK-1275 | Language registry follow-ups | [ ] To do | M |  |

### Japanese drills
[[tasklist/particle-drill.tasks]] · 6 of 13 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1279 | Native-speaker spot check of the answer keys | [?] Waiting | M | owner |
| TASK-1290 | Progress charts for the Japanese drills | [ ] To do | M |  |
| TASK-1281 | Count particle drilling in study time, the daily session and (optionally) ELO | [?] Waiting | M | owner decision |
| TASK-1282 | Guides and reasons in the learner's interface language | [?] Waiting | L | owner decision |
| TASK-1283 | "Report this sentence" from the drill | [ ] To do | S |  |
| TASK-1293 | Listening drills (Japanese sound length; Chinese tones and initials) | [?] Waiting | L | owner decision |

### Study planner
[[tasklist/planner-surface-fixes.tasks]] · 7 of 8 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1305 | Decide what to do about the nightly refresh_practice_time_estimates() that cannot run | [?] Waiting | XS | the owner's decision (it would change the planner's test minutes, which the owner asked to leave alone) |

### Practice progress display
[[tasklist/practice-progress-clarity.tasks]] · 4 of 5 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1316 | Browser check in the real app, and the header choice | [ ] To do | S | (needs a live run) |

### Left-over review-card tables
[[tasklist/retire-dt-cards.tasks]] · 0 of 2 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1358 | Export and drop the unused dt_card and dt_card_review tables | [?] Waiting | S | owner go-ahead (drops live tables) |
| TASK-1359 | ADR-062 part 2: choose the /next window in SQL | [?] Waiting | L | owner, 2026-12-18: "Leave parked for now" |

### Code review, 22 November
[[tasklist/review-2026-11-22.tasks]] · 15 of 34 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1203 | Re-grade or mark the 21 live grades made by unvalidated models | [?] Waiting | S | owner decision |
| TASK-1204 | Add numeric pass thresholds to ADR-044 | [ ] To do | XS |  |
| TASK-1205 | Repair re-check parity with the grader | [ ] To do | L |  |
| TASK-1208 | Decide ADR-063: ladder generation paths | [?] Waiting | XL | owner decision |
| TASK-1209 | Generation queue health and requeue policy | [ ] To do | M |  |
| TASK-1212 | Make two submission functions return the generic error like the other three | [ ] To do | S |  |
| TASK-1213 | Database leftovers: ambiguous overloads, documented-as-dropped functions, backups | [ ] To do | M |  |
| TASK-1216 | Cut /session page weight | [~] Started | XL | 2026-12-12: own JS/CSS served minified (built once per deploy in the gunicorn master; STATIC_MINIFY=0 off). Measured locally with Chromium, JS+CSS… |
| TASK-1217 | Database size: 349 MB of the 500 MB Free-plan cap | [~] Started | L | 2026-12-13 (owner go-ahead): applied live migrations/word_assets_content_storage.sql; dropped idx_dim_character_components_components and… |
| TASK-1218 | Pipeline script safety: align write conventions and fix the skill text | [~] Started | L | the write convention and the skill text are done (2026-11-23, branch followup/scripts-apply-convention); the two RPCs and Corpuses/ingest_corpus.py… |
| TASK-1219 | Test-suite follow-ups | [ ] To do | L |  |
| TASK-1220 | Unknown test slug on the submit routes probably returns 500 instead of 404 | [ ] To do | S |  |
| TASK-1222 | LLM plumbing follow-ups that touch routing or judging | [ ] To do | L |  |
| TASK-1225 | DT route follow-ups | [ ] To do | M |  |
| TASK-1226 | Migrations hygiene | [ ] To do | M |  |
| TASK-1228 | Pin the first admission queue behaviour for a "known" word with recent misses | [ ] To do | S |  |
| TASK-1229 | Owner checks on live data | [ ] To do | XS |  |
| TASK-1230 | Frontend follow-ups | [ ] To do | M |  |
| TASK-1232 | Wiki pages still citing deleted files, and code with no spec | [~] Started | L | dead file references fixed 2026-12-22; a spec page for services/exercise_content is still missing (ADR-049 is the best description) |

### Code review, 11 December
[[tasklist/review-2026-12-11.tasks]] · 0 of 2 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1356 | Rewrite the prompt templates so their fixed text comes first (prompt caching) | [?] Waiting | L | owner, 2026-12-18: "No, leave for now" |
| TASK-1357 | Move Portal/ out of the repository | [?] Waiting | M | owner, 2026-12-18: "No, leave it for now" |

### Security
[[tasklist/security-hardening.tasks]] · 8 of 10 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-878 | Rule out tampering before debugging the study-plan minutes | [ ] To do | S |  |
| TASK-884 | Rate limiting on LLM and auth endpoints (potential future improvement) | [?] Waiting | L | (developer decision 2026-10-14: do NOT implement now; filed as a potential future improvement) |

### Shadowing
[[tasklist/shadowing.tasks]] · 6 of 10 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1335 | Make the per-sentence clips (scripts/build_sentence_audio.py; brief in the tech page §9) | [ ] To do | M | (owner's Claude Code) |
| TASK-1336 | Try it on real phones: iOS Safari and Android Chrome, speaker and earphones, quiet and noisy room | [?] Waiting | S | (needs a device) |
| TASK-1337 | Offer shadowing in the daily session (player registry, planner) | [ ] To do | M | (after TASK-1336) |
| TASK-1338 | Swap loudness detection for the Silero VAD model, if TASK-1336 shows false starts or cut-offs | [ ] To do | M | (conditional) |

### Sentence translations
[[tasklist/test-sentence-references.tasks]] · 12 of 14 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-908 | Full run — all active tests, winning arm | [~] Started | L | English references for every Japanese and Chinese test done live 2026-11-17; Chinese references for English tests deferred (developer, 2026-11-17: no… |

### Placement
[[tasklist/vocab-placement.tasks]] · 12 of 23 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1075 | Japanese reading readiness — katakana exclusion, kana-consistent foils, ja-only pool refresh and cache refill… | [~] Started | M | Code done (2026-11-19); both migrations applied live 2026-11-22; ja pool refreshed, 277 inconsistent cache anchors deleted and all ja pairs refilled… |
| TASK-1081 | Placement evidence — UVK counters, pair-based BKT batch, A2 and A2r admission on the native sense (LIVE-DB… | [~] Started | L | Applied live 2026-11-22 (columns present; function service role only); end-to-end intro-drill check after deploy … |
| TASK-1083 | Placement feeds test selection and the guarded rating writer [?] | [?] Waiting | M | OQ33 of the Knowledge Report (how a skip is scored in the ability fit) and PQ19 |
| TASK-1086 | Report integration — inputs, instrument and D rule, second range, gap, guard, eligibility, placement evidence… | [ ] To do | L |  |
| TASK-1089 | Validation study V1–V10 [?] | [?] Waiting | M | needs learners (V2 needs 10–30 retest pairs per language) and PQ16 (exclusions) |
| TASK-1090 | Exam-level output — redesign and gate [?] | [?] Waiting | L | parked: the owner answered PQ2 "No, not at the moment" (2026-11-18). Reopen only if the owner asks for a level output; it also needs V5 data (≥ 30… |
| TASK-1091 | The check's meaning items become the bare instrument (LIVE-DB, owner-applied) [?] | [?] Waiting | M | PQ11 (owner approval of a change to the live check's items) |
| TASK-1093 | IRT scoring v2 — item calibration and shadow model [?] | [?] Waiting | XL | data: per (language, L1 group), ≥ 6 exposures for ≥ 80% of frame words |
| TASK-1094 | Goal-path placement segment and hero copy [?] | [?] Waiting | S | TASK-1072 (goal-path layout in the spec and page) and report OQ35 (stored goal) |
| TASK-1095 | Documentation reconciliation | [ ] To do | S |  |
| TASK-1096 | zh tone variants — heteronym list for single-character lemmas | [ ] To do | S |  |

### Choosing tests
[[tasklist/vocabulary-aware-test-selection.tasks]] · 10 of 12 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-750 | per-test-type ELO offsets (BLOCKED) | [?] Waiting | M |  |
| TASK-751 | per-test-type test ELO reseed | [?] Waiting | L | Design proposed 2026-09-10 — awaiting a decision (see Technical Notes); nothing reseeded |

### Word uploads
[[tasklist/word-upload-queue.tasks]] · 1 of 2 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1348 | Japanese inflection and CJK compounds in the shared word resolver | [ ] To do | S |  |

### Chinese and Japanese content
[[tasklist/zh-ja-content-seeding.tasks]] · 0 of 10 done

| ID | Task | Status | Size | Note |
|---|---|---|---|---|
| TASK-1034 | Decide the database-space approach | [?] Waiting | XS | owner decision |
| TASK-1035 | Rebuild the packages for the current database | [ ] To do | S |  |
| TASK-1036 | REST applier for a staged package | [ ] To do | M |  |
| TASK-1037 | Pilot — 100 zh + 50 ja senses end to end (operator) | [ ] To do | M |  |
| TASK-1038 | Apply the remaining assets in tranches (operator) | [ ] To do | M |  |
| TASK-1039 | Render the remaining senses (operator) | [ ] To do | L |  |
| TASK-1040 | Audio for the new listening items (operator) | [ ] To do | M |  |
| TASK-1041 | Import the 573 staged topics (operator) | [ ] To do | S |  |
| TASK-1042 | Decide on the level_6 "incorrect sentence is correct" defect before render | [?] Waiting | XS | owner decision |
| TASK-1043 | Close-out | [ ] To do | S |  |

## Finished files still kept here

Code or tests point at them: [[tasklist/exercise-content-storage.tasks]], [[tasklist/session-budget-settings.tasks]], [[tasklist/session-modules.tasks]]. Plans and runbooks that code points at: [[tasklist/word-list-import.plan]], [[tasklist/content-pipeline-remediation.plan]], [[tasklist/exercise-gen-cost.implementation-plan]], [[tasklist/grammar-drill-tracking-runbook]], [[tasklist/report-and-placement-apply-runbook]].
