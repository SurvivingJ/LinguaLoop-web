# LinguaDojo Wiki

Last updated: 2026-12-28 · Pages: 412

**New here?** Read [[overview/project]], then open the articles in [[blog/README]]. **Looking for work to do?** [[tasklist/master]]. **What changed lately?** [[log]].

How the wiki is laid out: a plain-English page and, beside it, a `tech` page with the same name for the exact details. Decisions are in `decisions/`, measurements in `evaluations/`, anything retired in `archive/`. The rules are in `CLAUDE.md` at the top of the repository.

## Overview
- [[overview/project]] · [[overview/project.tech|tech]]: what LinguaDojo is; how it is put together
- [[blog/README]]: interactive articles about the design, the learning algorithms and the engineering

## Features

### Starting out
- [[features/welcome-flow]] · [[features/welcome-flow.tech|tech]]: The first steps of a new learner (built, not yet launched)

### Tests
- [[features/comprehension-tests]] · [[features/comprehension-tests.tech|tech]]: Reading and listening tests with five questions
- [[features/test-prestudy]] · [[features/test-prestudy.tech|tech]]: Study a test's key words before taking it
- [[features/vocabulary-aware-test-selection]] · [[features/vocabulary-aware-test-selection.tech|tech]]: Choosing the next test by level and by unknown words
- [[features/test-tier-assignment]] · [[features/test-tier-assignment.tech|tech]]: How a test gets its difficulty tier
- [[features/test-sentence-references]] · [[features/test-sentence-references.tech|tech]]: Reviewed translations of every test sentence
- [[features/dictation]] · [[features/dictation.tech|tech]]: Listen and type
- [[features/pinyin-trainer]] · [[features/pinyin-trainer.tech|tech]]: Chinese tones
- [[features/pitch-accent-trainer]] · [[features/pitch-accent-trainer.tech|tech]]: Japanese pitch accent
- [[features/shadowing]] · [[features/shadowing.tech|tech]]: Say it back, line by line
- [[features/offline-test-bundles]] · [[features/offline-test-bundles.tech|tech]]: Writing tests offline
- [[features/answer-entailment-judge]] · [[features/answer-entailment-judge.tech|tech]]: The judge that checks answers against the text

### Words and practice
- [[features/practice-engine]] · [[features/practice-engine.tech|tech]]: What practice asks, and in what order
- [[features/practice-package]] · [[features/practice-package.tech|tech]]: The code behind practice
- [[features/practice-extra-rounds]] · [[features/practice-extra-rounds.tech|tech]]: Practising beyond the day's plan
- [[features/new-word-drill]] · [[features/new-word-drill.tech|tech]]: Four short sessions for a new word
- [[features/flashcards]] · [[features/flashcards.tech|tech]]: Spaced repetition with FSRS
- [[features/vocabulary-knowledge]] · [[features/vocabulary-knowledge.tech|tech]]: How sure the system is that you know a word
- [[features/word-upload-queue]] · [[features/word-upload-queue.tech|tech]]: Learners' own words
- [[features/translation-question-check]] · [[features/translation-question-check.tech|tech]]: Nightly check and repair of "pick the translation" questions
- [[features/exercise-explanations]] · [[features/exercise-explanations.tech|tech]]: Why each option is right or wrong
- [[features/exercise-generation-v2]]: The design of the exercise set
- [[features/exercise-generation-prompts]]: The prompts that write exercises
- [[features/csv-exercise-authoring]] · [[features/csv-exercise-authoring.tech|tech]]: Writing exercises in bulk from a file
- [[features/lookahead-preteaching]] · [[features/lookahead-preteaching.tech|tech]]: Teaching words ahead of a test (planned)

### The day and the week
- [[features/study-plans]] · [[features/study-plans.tech|tech]]: Weekly plans per language
- [[features/study-session-package]] · [[features/study-session-package.tech|tech]]: How the day's queue is built
- [[features/session-budget-settings]] · [[features/session-budget-settings.tech|tech]]: Minutes and new words per day
- [[features/session-modules]] · [[features/session-modules.tech|tech]]: Choosing which activities appear
- [[features/weekly-minutes]] · [[features/weekly-minutes.tech|tech]]: Counting study time once
- [[features/seal-calendar]] · [[features/seal-calendar.tech|tech]]: A stamp for every study day

### Drills
- [[features/measure-word-trainer]] · [[features/measure-word-trainer.tech|tech]]: Chinese measure words and Japanese counters
- [[features/grammar-drills]] · [[features/grammar-drills.tech|tech]]: Chinese grammar
- [[features/japanese-grammar-drill]] · [[features/japanese-grammar-drill.tech|tech]]: Japanese grammar, verb forms and kanji readings
- [[features/particle-drill]] · [[features/particle-drill.tech|tech]]: Japanese particles
- [[features/idiom-trainer]] · [[features/idiom-trainer.tech|tech]]: 成语 and 四字熟語

### Translation
- [[features/dual-translation]] · [[features/dual-translation.tech|tech]]: Translate back and get marked
- [[features/dt-guided-self-repair]] · [[features/dt-guided-self-repair.tech|tech]]: Fix your own mistakes with hints
- [[features/dual-translation-remediation.tech]]: The mistake profile

### Measuring vocabulary
- [[features/calibration]] · [[features/calibration.tech|tech]]: The open-ended vocabulary check
- [[features/vocab-placement]] · [[features/vocab-placement.tech|tech]]: The adaptive placement
- [[features/level-test]] · [[features/level-test.tech|tech]]: Every meaning and reading of one exam level
- [[features/knowledge-report]] · [[features/knowledge-report.tech|tech]]: My vocabulary
- [[features/root-garden]] · [[features/root-garden.tech|tech]]: Your words as a tree

### Under the hood
- [[features/language-registry]] · [[features/language-registry.tech|tech]]: What each study language has
- [[features/new-language-content-packs]] · [[features/new-language-content-packs.tech|tech]]: Preparing a new language
- [[features/furigana-overlay]] · [[features/furigana-overlay.tech|tech]]: Readings above kanji
- [[features/corpus-analysis]] · [[features/corpus-analysis.tech|tech]]: Source texts and collocations
- [[features/judge-eval-campaign]] · [[features/judge-eval-campaign.tech|tech]]: Comparing judges (planned)
- [[features/web-package]] · [[features/web-package.tech|tech]]: Wiring around the app
- [[features/routes-tests-package]] · [[features/routes-tests-package.tech|tech]]: The tests API code
- [[features/security-hardening]] · [[features/security-hardening.tech|tech]]: Who may read and write what

## Algorithms
- [[algorithms/elo-ranking]] · [[algorithms/elo-ranking.tech|tech]]: Matching learners and tests
- [[algorithms/vocabulary-ladder]] · [[algorithms/vocabulary-ladder.tech|tech]]: From first meeting to mastery
- [[algorithms/practice-unified-score]] · [[algorithms/practice-unified-score.tech|tech]]: Which exercise comes next
- [[algorithms/study-plan-adaptation]] · [[algorithms/study-plan-adaptation.tech|tech]]: How a week adapts
- [[algorithms/evidence-first-grading]] · [[algorithms/evidence-first-grading.tech|tech]]: Marking translations from evidence (the earlier grader and its scoring)
- [[algorithms/elo-implementation-analysis]] · [[algorithms/elo-implementation-analysis.tech|tech]]: ELO: code compared with design
- [[algorithms/bkt-implementation-analysis]] · [[algorithms/bkt-implementation-analysis.tech|tech]]: Word knowledge: code compared with design
- [[algorithms/ladder-implementation-analysis]] · [[algorithms/ladder-implementation-analysis.tech|tech]]: Ladder: code compared with design
- [[algorithms/daily-session-implementation-analysis]] · [[algorithms/daily-session-implementation-analysis.tech|tech]]: Daily session: code compared with design

## Database and API
- [[database/schema]] · [[database/schema.tech|tech]]: what is stored; every table, checked against the live database on 2026-12-22
- [[database/rpcs.tech]]: every live database function
- [[api/rpcs]] · [[api/rpcs.tech|tech]]: the HTTP API; every route

## Pages
- [[pages/pages-overview]]: every address in the app
- [[pages/app-shell]] · [[pages/app-shell.tech|tech]]: tabs, task pages, themes
- [[pages/study-session]] · [[pages/study-session.tech|tech]]: Today
- [[pages/onboarding]]: the welcome page

## Business rules
- [[business-rules/auth-and-access]]: Authentication & Access Control
- [[business-rules/data-write-paths]]: Data Write Paths
- [[business-rules/translation-error-taxonomy]]: Translation Error Taxonomy

## Decisions

Each says what was decided, why, and what was turned down. Two shared numbers were cleared up on 2026-12-22: the old second ADR-014 is ADR-088 and the old second ADR-047 is ADR-089. ADR-087 is used on an unmerged branch.

- [[decisions/ADR-001-dual-elo|ADR-001]]: Dual ELO Rating System
- [[decisions/ADR-002-bkt-per-sense|ADR-002]]: BKT Vocabulary Tracking at Word-Sense Level
- [[decisions/ADR-003-age-tiers|ADR-003]]: Age Tier Difficulty System Replacing CEFR
- [[decisions/ADR-004-brand-name|ADR-004]]: Brand name — LinguaDojo
- [[decisions/ADR-005-momentum-bands|ADR-005]]: Momentum Bands — Family-BKT × Rings × Gates × Stress Test
- [[decisions/ADR-006-retry-slot-reduced-elo|ADR-006]]: Reduced-Volatility ELO on Daily-Load Retry-Slot Repeats
- [[decisions/ADR-007-merge-exercises-vocab-dojo|ADR-007]]: Merge Exercises and Vocab Dojo into a Unified Practice Engine
- [[decisions/ADR-008-study-plan-orchestration-layer|ADR-008]]: Study Plan as a Cross-Surface Orchestration Layer
- [[decisions/ADR-009-two-budget-tests-vs-practice|ADR-009]]: Two Budgets — Tests vs Practice — with Maintenance/Acquisition Split Within Practice
- [[decisions/ADR-010-value-weighted-thompson-skill-mix|ADR-010]]: Value-Weighted Thompson Sampling for Weekly Test-Skill Allocation
- [[decisions/ADR-011-per-language-independent-budgets|ADR-011]]: Per-Language Independent Study Plan Budgets
- [[decisions/ADR-012-grammar-items-excluded-v1|ADR-012]]: Grammar / Style / Collocation Items Without sense_id Excluded from V1 Practice Pool
- [[decisions/ADR-013-global-feature-flag-rollout|ADR-013]]: Global Config Flag for Study Plan Rollout (Immediate Flip + Rollback)
- [[decisions/ADR-014-batch-service-credential|ADR-014]]: Dedicated Batch-Service Credential, Scoped to `jwt_required` Only
- [[decisions/ADR-015-eager-error-explanations|ADR-015]]: Eager, First-Class Error Explanations (override of brief §4.4)
- [[decisions/ADR-016-per-pair-error-taxonomy|ADR-016]]: Per-Directed-Pair Error Taxonomy (per-user L1)
- [[decisions/ADR-017-dual-translation-standalone-l1l2-mvp|ADR-017]]: Dual Translation as a Standalone Surface, L1→L2-only MVP
- [[decisions/ADR-018-level-neutral-grading|ADR-018]]: Level-Neutral Grading (difficulty controlled at selection)
- [[decisions/ADR-019-evidence-first-scoring|ADR-019]]: Evidence-First Scoring & Three-Layer Explanations
- [[decisions/ADR-020-late-symbolic-resolution-must-fail-safe|ADR-020]]: Late symbolic resolution across independently versioned artifacts must fail safe
- [[decisions/ADR-021-plannable-surface-boundary|ADR-021]]: Plannable-surface boundary — which surfaces the daily planner owns
- [[decisions/ADR-022-local-day-boundary|ADR-022]]: Daily-load day boundary resolves through the plan timezone, not UTC
- [[decisions/ADR-023-topic-recency-session-exclusion|ADR-023]]: Per-user topic-recency exclusion in get_recommended_tests
- [[decisions/ADR-024-vocabulary-aware-test-selection|ADR-024]]: Vocabulary ranks test candidates; difficulty stays ELO-mediated
- [[decisions/ADR-025-semantic-distractor-selection|ADR-025]]: Semantic distractor selection for Calibration
- [[decisions/ADR-026-lookahead-preteaching|ADR-026]]: Pre-teach the vocabulary that blocks the next tests, from a pool, to Ring 2
- [[decisions/ADR-027-sense-embeddings-halfvec768-no-ann|ADR-027]]: Sense embeddings stored as halfvec(768) with no ANN index
- [[decisions/ADR-028-exercise-gen-cost-under-1c|ADR-028]]: Exercise generation cost target <$0.01/sense via call collapse, qwen for zh/ja generation
- [[decisions/ADR-029-jev-tier-assignment|ADR-029]]: jev assigns every test's age tier
- [[decisions/ADR-030-jev-entailment-judge-backend|ADR-030]]: jev as a flag-gated backend for the answer-entailment judge (default stays llm)
- [[decisions/ADR-031-dt-taxonomy-v6-merge|ADR-031]]: Dual Translation Taxonomy v6 — Merge with jev Grammar Taxonomy
- [[decisions/ADR-032-session-module-exclusion|ADR-032]]: Session module exclusion — redistribute in Tier B, filter in Tier C
- [[decisions/ADR-033-budget-scope-and-new-word-budget|ADR-033]]: Budget scope and a daily new-word quota
- [[decisions/ADR-034-no-client-db-writes|ADR-034]]: No direct client database writes
- [[decisions/ADR-035-study-time-ledger|ADR-035]]: Study-time ledger table for weekly minutes
- [[decisions/ADR-036-open-ended-practice-beyond-budget|ADR-036]]: Open-ended practice beyond the daily budget
- [[decisions/ADR-037-sentence-level-l1-references|ADR-037]]: Sentence-level L1 references for test transcripts, authored by Claude agents
- [[decisions/ADR-038-one-sense-vector-native-standard-512|ADR-038]]: One sense vector per meaning, on the native standard row, halfvec(512)
- [[decisions/ADR-039-packed-calibration-distractor-cache|ADR-039]]: Calibration distractor cache stores one packed row per anchor
- [[decisions/ADR-040-criterion-based-new-word-drill|ADR-040]]: Criterion-based intro drill for new words (5 / 3 / 2 / 2), replacing ladder ring 1
- [[decisions/ADR-041-practice-moves-the-ladder|ADR-041]]: Practice attempts move the ladder; checkpoints run in the Practice player
- [[decisions/ADR-042-request-scoped-caching-and-static-asset-caching|ADR-042]]: Request-scoped read cache, tz_names lookup, and long-cached static assets
- [[decisions/ADR-043-one-call-daily-session|ADR-043]]: One database call for GET /api/study-session (read bundle) — evaluation
- [[decisions/ADR-044-dt-single-call-generative-grader|ADR-044]]: Dual Translation is graded by one structured generative call; decision models are not used for DT feedback
- [[decisions/ADR-045-dt-guided-self-repair|ADR-045]]: Dual Translation feedback is guided self-repair (design option 2)
- [[decisions/ADR-046-untaught-words-start-the-drill|ADR-046]]: A never-taught word the practice engine picks starts the new-word drill
- [[decisions/ADR-047-basic-word-knowledge-prior|ADR-047]]: How the app decides a learner already knows basic words
- [[decisions/ADR-048-mobile-app-shell|ADR-048]]: Mobile app shell — one task per screen, header / stage / dock, bottom tabs, dvh sizing, new default theme
- [[decisions/ADR-049-exercise-content-in-storage|ADR-049]]: Exercise content moves from Postgres to Supabase Storage (one immutable file per sense)
- [[decisions/ADR-050-reviewer-agreement-overrides-tightness-floor|ADR-050]]: Two agreeing reviews override the tightness floor
- [[decisions/ADR-051-vocabulary-size-from-calibration-frame|ADR-051]]: Estimate vocabulary size from the calibration sample, over the check's own word pool
- [[decisions/ADR-052-report-leads-with-measured-evidence|ADR-052]]: The report leads with measured evidence; model ratings are secondary and decay is not shown in v1
- [[decisions/ADR-053-daily-knowledge-snapshots|ADR-053]]: Growth comes from daily per-learner, per-language snapshots that store the estimator's inputs
- [[decisions/ADR-054-exam-word-lists-in-storage|ADR-054]]: Exam word lists are versioned reference files in Storage; v1 shows measured coverage buckets only
- [[decisions/ADR-055-knowledge-report-entitlement-seam-and-launch-gate|ADR-055]]: Knowledge Report entitlement seam, one 402 envelope, and a Pro launch gate
- [[decisions/ADR-056-report-actions-reuse-existing-study-paths|ADR-056]]: Knowledge Report actions reuse existing study paths (word-list import, Practice, prestudy)
- [[decisions/ADR-057-adaptive-placement-with-conditional-reading|ADR-057]]: Vocabulary placement is an adaptive, band-stratified run of the vocabulary check with a conditional reading item and a cap-or-precision stop
- [[decisions/ADR-058-meaning-and-reading-recognition-pair-estimator|ADR-058]]: For Chinese and Japanese the placement reports meaning-and-reading recognition with a pair estimator, pools only same-instrument answers, and…
- [[decisions/ADR-059-placement-evidence-kind|ADR-059]]: Placement answers are their own evidence kind, written per word pair; meaning-only words go to reading practice; never 'rated known' on their own
- [[decisions/ADR-060-zh-placement-scores-tones|ADR-060]]: Chinese placement reading items score tones with two tone pairs built only from syllable+tone pairs that exist, and count right tones minus…
- [[decisions/ADR-061-one-transactional-write-per-dt-submission|ADR-061]]: One transactional write per Dual Translation submission
- [[decisions/ADR-062-retire-dt-card-and-select-next-window-in-sql|ADR-062]]: Retire dt_card review cards in favour of repair daily practice, and select the /next window in SQL
- [[decisions/ADR-063-vocabulary-ladder-generation-paths|ADR-063]]: Vocabulary-ladder generation: one bulk path and one top-up path *(proposed)*
- [[decisions/ADR-064-exercise-explanations-generated-once-and-cached|ADR-064]]: Per-option exercise explanations are generated once per item and learner language, and cached *(proposed)*
- [[decisions/ADR-065-grammar-drills-static-content-local-progress|ADR-065]]: Grammar drills as static files, client-side generators and localStorage progress
- [[decisions/ADR-066-grammar-drill-daily-tracking|ADR-066]]: Grammar drill progress on the server as daily summaries plus one state row
- [[decisions/ADR-067-new-language-content-as-file-packs|ADR-067]]: A new language's content is built as a file pack before the language is wired *(proposed)*
- [[decisions/ADR-068-language-registry|ADR-068]]: One language registry in code, with a generated browser copy and a guard test
- [[decisions/ADR-069-particle-drill-static-content-client-engine|ADR-069]]: Particle drill content ships as files and is drilled in the browser
- [[decisions/ADR-070-one-tracking-structure-for-every-language|ADR-070]]: One tracking structure for the grammar drills of every language
- [[decisions/ADR-071-claude-only-offline-test-generation|ADR-071]]: Claude-only test generation and offline test bundles
- [[decisions/ADR-072-dt-retry-wrong-never-bypass-never-reserve-skipped|ADR-072]]: Dual translation re-serves what was got wrong, never what was skipped, and never skips the repair pass
- [[decisions/ADR-073-dt-entry-choice-and-review-ahead|ADR-073]]: Dual Translation opens on a choice, and review can continue past what is due
- [[decisions/ADR-074-japanese-lemmas-are-bare-headwords|ADR-074]]: Japanese lemmas are bare headwords — no annotations, spaces, numbers or single letters
- [[decisions/ADR-075-measured-time-estimates|ADR-075]]: Budget flashcards and dual translation with measured minutes, not hand-set seeds
- [[decisions/ADR-076-dt-review-is-a-retranslation|ADR-076]]: Reviewing past mistakes is a re-translation
- [[decisions/ADR-077-dt-grader-skips-exact-match-sentences|ADR-077]]: The dual-translation grader is not sent sentences that exactly match the reference *(deprecated)*
- [[decisions/ADR-078-prestudy-self-reported-known-words|ADR-078]]: A learner can mark a word known in prestudy, and the estimate treats it as known
- [[decisions/ADR-079-dt-show-answer-lock-in-drill|ADR-079]]: Show answer is followed by a forced lock-in drill (copy ×5, random gaps, full)
- [[decisions/ADR-080-shadowing-energy-vad-and-sentence-clips|ADR-080]]: Shadowing detects the learner's turn on the device by loudness, and plays one clip per sentence
- [[decisions/ADR-081-ink-and-lacquer-redesign|ADR-081]]: Ink and Lacquer — the clickable-prototype redesign, brought into the app in six pull requests
- [[decisions/ADR-082-word-upload-queue|ADR-082]]: Word-list uploads go to a queue, built offline
- [[decisions/ADR-083-word-asset-content-in-storage|ADR-083]]: word_assets.content moves to Storage, one file per sense
- [[decisions/ADR-084-csp-enforced-and-access-token-storage|ADR-084]]: Enforce a nonce-based CSP; keep the access token in Web Storage for now
- [[decisions/ADR-085-dt-wrong-word-split-by-asking|ADR-085]]: Split wrong-word mistakes by asking the learner, stored in existing columns
- [[decisions/ADR-086-study-plan-required|ADR-086]]: A study plan is required before there is a daily session
- [[decisions/ADR-087-stated-level-orders-placement-opening|ADR-087]]: The stated level sets only the order of the placement's opening words
- [[decisions/ADR-088-reference-first-grading|ADR-088]]: Reference-First Deterministic Grading for Dual Translation
- [[decisions/ADR-089-credits-and-subscription-model|ADR-089]]: Hybrid subscription + credits monetisation model *(proposed)*
- [[decisions/ADR-090-distractors-never-also-correct|ADR-090]]: Word-check options stay clear of near-synonyms, and a check opens gently
- [[decisions/ADR-091-grader-sees-the-prompt|ADR-091]]: Translation repair marks only what is wrong, and says why
- [[decisions/ADR-092-japanese-usual-spelling-on-screen|ADR-092]]: Japanese words are shown in their everyday spelling
- [[decisions/ADR-093-day-fits-its-minutes|ADR-093]]: A day fits its minutes, rotates its skills, and teaches only unknown words
- [[decisions/ADR-094-stated-level-stands-in-for-ability|ADR-094]]: The stated level stands in for a measured ability, and a placement measures it
- [[decisions/ADR-095-level-test-asks-every-word|ADR-095]]: A level test asks every word of the level

## Measurements

Newest first. They record what was true on their date and are not updated.

- [[evaluations/spanish-pack-plan-2026-12-27]]: Spanish content pack — word lists, topics and exercises up to B2
- [[evaluations/spanish-a1-a2-content-2026-12-30]]: Spanish A1 and A2 — meanings, word exercises and tests written and checked
- [[evaluations/italian-pack-plan-2026-12-27]]: Italian content pack — word lists, topics and exercises up to B2
- [[evaluations/latency-2026-12-26]]: Session load round trips, before and after (2026-12-26)
- [[evaluations/german-pack-plan-2026-12-27]]: German content pack — word lists, topics and exercises up to B2
- [[evaluations/load-test-2026-12-22]]: Realistic journeys at 200 to 1,000 learners against a staging copy
- [[evaluations/database-audit-2026-12-22]]: Database audit — speed, data shared, storage size (2026-12-22)
- [[evaluations/korean-pack-plan-2026-12-27]]: Korean content pack — word lists, Hangul course, topics and exercises up to B2
- [[evaluations/answer-length-distractors-2026-12-13]]: Questions whose right answer is clearly the longest choice: live count and rewrite trial
- [[evaluations/italian-pack-pilot-2026-11-28]]: Italian content pack — pilot run of the new-language swarm
- [[evaluations/french-pack-plan-2026-12-27]]: French content pack — word lists, topics and exercises up to B2
- [[evaluations/exercise-explanation-coverage-2026-11-27]]: Which exercise types need explanations — survey and word-option pilot, 2026-11-27
- [[evaluations/explanation-storage-2026-11-27]]: Storage cost of pre-writing exercise explanations — 2026-11-27
- [[evaluations/latency-2026-11-26]]: Session load latency — 2026-11-26
- [[evaluations/dt-free-grader-goldset-2026-11-23]]: DT single-call grader: gold-set check of the two free stand-in models
- [[evaluations/codebase-review-2026-11-22]]: Codebase Review, Clean-up and Wiki Sync (2026-11-22 to 2026-11-23)
- [[evaluations/vocab-placement-research-2026-11-18]]: Vocabulary placement — research, simulation and review record (2026-11-18)
- [[evaluations/theme-contrast-2026-12-27]]: contrast of every theme, ratio per colour pair
- [[evaluations/knowledge-report-perf-2026-12-27]]: Knowledge Report speed on live data
- [[evaluations/dt-decision-grading-2026-11-14]]: Cheap grading and feedback for Dual Translation: decision models vs cheap LLMs — Experiment Report
- [[evaluations/codebase-review-2026-11-13]]: Codebase Review and Refactor Swarm (2026-11-13)
- [[evaluations/zh-tagger-stanza-vs-jieba-2026-11-12]]: Chinese tagger trial — Stanza vs jieba
- [[evaluations/first-paint-2026-11-11]]: First paint — self-hosted vendor CSS and lazy CJK fonts (2026-11-11)
- [[evaluations/latency-2026-11-11]]: Latency audit and fixes — 2026-11-11
- [[evaluations/new-word-drill-baseline-2026-11-10]]: New-word drill evaluation — baseline-2026-11-10
- [[evaluations/sentence-refs-pilot-2026-10-30]]: Sentence-reference pilot — two authoring arms, 30 tests per language (TASK-907)
- [[evaluations/dt-taxonomy-v6-gate-2026-10-08]]: DT Taxonomy v6 Acceptance Gate (TASK-850, 2026-10-08)
- [[evaluations/dt-taxonomy-v6-inventory-2026-10-04]]: Mistake types v6: what the live data held
- [[evaluations/exercise-gen-phase2-2026-10]]: Exercise Generation Cost — Phase 2 Eval (2026-10-03)
- [[evaluations/jev-entailment-shadow-and-adjudication-2026-09-27]]: jev entailment judge — shadow window and adjudicated gold (2026-09-27)
- [[evaluations/jev-dt-tuning-2026-09-27]]: Tuning jev (typesafe/jev-1.13) to grade Dual Translation — Experiment Report
- [[evaluations/jev-tier-calibration-2026-09-27]]: jev tier calibration — blind gold sets, 2026-09-27
- [[evaluations/jev-judge-feasibility-2026-09-26]]: Jev (typesafe/jev-1.13) as a Judge — Feasibility Report
- [[evaluations/jev-entailment-calibration-2026-09-26]]: jev vs live answer-entailment judge — cutoff calibration (2026-09-26)
- [[evaluations/preteach-variants-2026-09-19]]: Lookahead pre-teaching: variant simulation (TASK-782)
- [[evaluations/selection-three-arm-replay-2026-09-17]]: Selection arms replayed: weight 0 vs sum vs product (TASK-781)
- [[evaluations/selection-replay-2026-09-10]]: Vocabulary-aware selection — baseline reproduction and offline replay
- [[evaluations/exercise-gen-phase1-2026-09]]: Exercise Generation Cost — Phase 1 Eval (2026-09-27)
- [[evaluations/exercise-gen-baseline-2026-09]]: Exercise Generation Cost Baseline (2026-09-26)
- [[evaluations/test-gen-20-run-2026-08-21]]: Test Generation — 20-Test Run: Cost and Wall Clock (2026-08-21)
- [[evaluations/distractor-judge-two-axis-2026-08-20]]: Distractor judge v7 — two axes, and what the split actually shows
- [[evaluations/distractor-judge-unsure-band-audit-2026-08-20]]: Is the v7 unsure band honest, or did the wording make a confident model timid?
- [[evaluations/entailment-likert-v3-rollout-2026-08-19]]: Answer-Entailment Likert v3 — Post-Rollout Band Usage and Gold Re-Measurement
- [[evaluations/distractor-gold-frame-2026-08-19]]: Distractor gold set — frame construction and pre-rating
- [[evaluations/entailment-judge-model-ab-2026-08-17]]: Answer-Entailment Judge — Cross-Model A/B (gold-labelled)
- [[evaluations/distractor-judge-language-divergence-2026-08-16]]: Distractor Judge — ZH/JA Language Divergence Analysis (2026-08-16)
- [[evaluations/dt-grading-v2-2026-07-19]]: DT Grading Eval — Evidence-First v2 Final (2026-07-19)
- [[evaluations/dt-grading-baseline-2026-07-05]]: DT Grading Eval — v1 Baseline (2026-07-05)
- [[evaluations/exercise-pipeline-eval-2026-06-09]]: Exercise-Generation Pipeline Evaluation — 2026-06-09 (EN vocabulary)
- [[evaluations/vocab-placement-research-2026-11-18/README]]: raw material of the placement research

## Tasks
- [[tasklist/master]]: all open work
- By topic: [[tasklist/answer-length-distractors.tasks|answer-length-distractors]], [[tasklist/billing.tasks|billing]], [[tasklist/calibration.tasks|calibration]], [[tasklist/distractor-judge-calibration.tasks|distractor-judge-calibration]], [[tasklist/dt-answer-lockin-drill.tasks|dt-answer-lockin-drill]], [[tasklist/dt-guided-self-repair.tasks|dt-guided-self-repair]], [[tasklist/dt-single-call-grader.tasks|dt-single-call-grader]], [[tasklist/dt-taxonomy-v6.tasks|dt-taxonomy-v6]], [[tasklist/dt-transactional-save.tasks|dt-transactional-save]], [[tasklist/exercise-content-storage.tasks|exercise-content-storage]], [[tasklist/exercise-gen-cost.tasks|exercise-gen-cost]], [[tasklist/fixes-2026-11-16.tasks|fixes-2026-11-16]], [[tasklist/fixes-2026-11-26.tasks|fixes-2026-11-26]], [[tasklist/fixes-2026-12-22.tasks|fixes-2026-12-22]], [[tasklist/grammar-drills.tasks|grammar-drills]], [[tasklist/idiom-trainer.tasks|idiom-trainer]], [[tasklist/ink-and-lacquer.tasks|ink-and-lacquer]], [[tasklist/japanese-grammar-drill.tasks|japanese-grammar-drill]], [[tasklist/jev-entailment-judge.tasks|jev-entailment-judge]], [[tasklist/knowledge-report.tasks|knowledge-report]], [[tasklist/latency.tasks|latency]], [[tasklist/level-test.tasks|level-test]], [[tasklist/lookahead-preteaching.tasks|lookahead-preteaching]], [[tasklist/mobile-redesign.tasks|mobile-redesign]], [[tasklist/new-language-content-packs.tasks|new-language-content-packs]], [[tasklist/particle-drill.tasks|particle-drill]], [[tasklist/planner-surface-fixes.tasks|planner-surface-fixes]], [[tasklist/practice-progress-clarity.tasks|practice-progress-clarity]], [[tasklist/retire-dt-cards.tasks|retire-dt-cards]], [[tasklist/review-2026-11-22.tasks|review-2026-11-22]], [[tasklist/review-2026-12-11.tasks|review-2026-12-11]], [[tasklist/security-hardening.tasks|security-hardening]], [[tasklist/session-budget-settings.tasks|session-budget-settings]], [[tasklist/session-modules.tasks|session-modules]], [[tasklist/shadowing.tasks|shadowing]], [[tasklist/test-sentence-references.tasks|test-sentence-references]], [[tasklist/vocab-placement.tasks|vocab-placement]], [[tasklist/welcome-flow.tasks|welcome-flow]], [[tasklist/vocabulary-aware-test-selection.tasks|vocabulary-aware-test-selection]], [[tasklist/zh-ja-content-seeding.tasks|zh-ja-content-seeding]]
- Plans and runbooks: [[tasklist/content-pipeline-remediation.plan|content-pipeline-remediation.plan]], [[tasklist/exercise-gen-cost.implementation-plan|exercise-gen-cost.implementation-plan]], [[tasklist/grammar-drill-tracking-runbook|grammar-drill-tracking-runbook]], [[tasklist/report-and-placement-apply-runbook|report-and-placement-apply-runbook]], [[tasklist/word-list-import.plan|word-list-import.plan]]

## Scripts
- [[scripts/index]]: every command-line tool
- [[scripts/calibration-and-placement]]: Scripts: Vocabulary calibration and placement
- [[scripts/drills-and-languages]]: Scripts: Drills and new languages
- [[scripts/dual-translation]]: Scripts: Dual Translation
- [[scripts/evaluation]]: Scripts: Evaluation and prompts
- [[scripts/exercises]]: Scripts: Exercises
- [[scripts/operations]]: Scripts: Operations and site assets
- [[scripts/reading-aids-and-zh-text]]: Scripts: Reading aids and Chinese text repair
- [[scripts/tests-and-topics]]: Scripts: Tests and topics
- [[scripts/vocabulary-and-senses]]: Scripts: Vocabulary and senses

## Business
- [[business/business-case]]: LinguaDojo Business Case
- [[business/market-research]]: LinguaDojo Market Research Appendix
- [[business/pricing-plan]]: LinguaDojo Pricing Plan
- [[business/pricing-plan.tech]]: LinguaDojo Pricing Plan — Technical Specification

## Reviews, lessons and mock-ups
- [[lessons/windows-process-and-network-tools]]: Windows Process & Network Tools — netstat, tasklist, taskkill, wmic
- [[reviews/ME-11-iso-migration-remaining]]: ME-11: ISO language codes, remaining patch
- [[reviews/code-review-2026-05-24]]: Code Review — 2026-05-24
- [[reviews/exercise-generation-audit-2026-06-07]]: Exercise Generation Pipeline Audit (2026-06-07)
- [[reviews/learner-walkthrough-hsk7-n2-2026-12-27]]: The app used as an HSK 7 / JLPT N2 learner: bugs, level and algorithm gaps, confusing screens
- [[design/dt-feedback/option-1-focused-correction/SPEC]]: DT Feedback — Option 1: Focused Correction
- [[design/dt-feedback/option-2-guided-self-repair/SPEC]]: DT Feedback — Option 2: Guided Self-Repair (hint ladder, retry before reveal)
- [[design/dt-feedback/option-3-pattern-coach/SPEC]]: DT Feedback — Option 3: Pattern Coach
- `wiki/demos/`: the HTML mock-ups behind the mobile shell, prestudy, practice progress and My vocabulary, and the welcome flow

## Archive

Kept for history. Nothing here describes the app as it is.

- `archive/algorithms/`: [[archive/algorithms/translation-grading-cascade|translation-grading-cascade]], [[archive/algorithms/translation-grading-cascade.tech|translation-grading-cascade.tech]]
- `archive/database/`: [[archive/database/removed-functions|removed-functions]], [[archive/database/rpcs-raw-dump|rpcs-raw-dump]], [[archive/database/schema-removed-tables|schema-removed-tables]]
- `archive/features/`: [[archive/features/conversations|conversations]], [[archive/features/conversations.tech|conversations.tech]], [[archive/features/exercises|exercises]], [[archive/features/exercises.tech|exercises.tech]], [[archive/features/language-packs|language-packs]], [[archive/features/language-packs.tech|language-packs.tech]], [[archive/features/model-arena|model-arena]], [[archive/features/model-arena.tech|model-arena.tech]], [[archive/features/mysteries|mysteries]], [[archive/features/mysteries.tech|mysteries.tech]], [[archive/features/token-economy|token-economy]], [[archive/features/token-economy.tech|token-economy.tech]], [[archive/features/vocab-dojo|vocab-dojo]], [[archive/features/vocab-dojo.tech|vocab-dojo.tech]]
- `archive/log/`: [[archive/log/2026-07|2026-07]], [[archive/log/2026-08|2026-08]], [[archive/log/2026-09|2026-09]], [[archive/log/2026-10|2026-10]], [[archive/log/2026-11|2026-11]]
- `archive/root-files-2026-12/`: [[archive/root-files-2026-12/AUTH_STREAMLINING_SUMMARY|AUTH_STREAMLINING_SUMMARY]], [[archive/root-files-2026-12/AZURE_MIGRATION_GUIDE|AZURE_MIGRATION_GUIDE]], [[archive/root-files-2026-12/Plan1-tasks|Plan1-tasks]], [[archive/root-files-2026-12/Plan5-tasks|Plan5-tasks]], [[archive/root-files-2026-12/README|README]]
- `tasklist/archive/`: [[tasklist/archive/csv-exercise-authoring.tasks|csv-exercise-authoring]], [[tasklist/archive/daily-session-hardening.tasks|daily-session-hardening]], [[tasklist/archive/dt-review-retranslate.tasks|dt-review-retranslate]], [[tasklist/archive/dual-translation.tasks|dual-translation]], [[tasklist/archive/evidence-first-grading.tasks|evidence-first-grading]], [[tasklist/archive/exercise-generation-v2.tasks|exercise-generation-v2]], [[tasklist/archive/jev-tier-assignment.tasks|jev-tier-assignment]], [[tasklist/archive/ladder-judge-layer.tasks|ladder-judge-layer]], [[tasklist/archive/ladder-numeric-keys.tasks|ladder-numeric-keys]], [[tasklist/archive/language-packs.tasks|language-packs]], [[tasklist/archive/master-pre-2026-07-13-audit|master-pre-2026-07-13-audit]], [[tasklist/archive/master-pre-2026-12-22|master-pre-2026-12-22]], [[tasklist/archive/new-word-drill.tasks|new-word-drill]], [[tasklist/archive/practice-extra-rounds.tasks|practice-extra-rounds]], [[tasklist/archive/practice-merger.tasks|practice-merger]], [[tasklist/archive/prestudy-known-words.tasks|prestudy-known-words]], [[tasklist/archive/study-plans.tasks|study-plans]], [[tasklist/archive/test-gen-fail-closed-judging.tasks|test-gen-fail-closed-judging]], [[tasklist/archive/weekly-minutes.tasks|weekly-minutes]], [[tasklist/archive/word-upload-queue.tasks|word-upload-queue]]
