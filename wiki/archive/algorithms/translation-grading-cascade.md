---
title: Translation Grading Cascade
type: algorithm
status: deprecated
tech_page: ./translation-grading-cascade.tech.md
last_updated: 2026-11-23
open_questions: []
---

# Translation Grading Cascade

> **Status note 2026-11-23:** since 2026-11-14 the live DT grader is the single-call grader ([[decisions/ADR-044-dt-single-call-generative-grader]], `Config.DT_SINGLE_CALL_GRADER` default true). Tier 0 still runs first. The v2 flow (`DT_FRAMEWORK_V2` default true) now grades only when the single call is switched off, fails (primary and fallback model), or the loaded taxonomy does not match its hardcoded type list; v1 is the rollback path behind that. Production currently runs two free models in the single-call slot ([[evaluations/dt-free-grader-goldset-2026-11-23]]). See [[features/dual-translation.tech]] for the current flow.

> **Superseded (2026-07-19):** the v2 Evidence-First flow ([[algorithms/evidence-first-grading]])
> is now the LIVE default (`Config.DT_FRAMEWORK_V2` defaults ON since TASK-632; harness pass filed
> in [[evaluations/dt-grading-v2-2026-07-19]]). The v1 tier1/tier2 body described here remains in
> `grader_cascade.py` solely as the `DT_FRAMEWORK_V2=false` rollback path; Tier 0 and the
> decode/repair/explanation machinery below are shared by both flows and remain current.

## Purpose
Grade a learner's L2 reproduction against an existing gold L2 reference as cheaply as possible
without sacrificing quality on the dimensions that matter most (accuracy, understandability).

## How It Works
Grading runs as a ladder where each rung is more expensive than the last, and most submissions
never leave the first, free rung:

1. **Free deterministic pass.** The system normalises both texts and computes a word-level diff
   (the same engine the Dictation feature already uses). If the reproduction matches the gold
   exactly or near-exactly, it gets full marks with zero AI cost. A cheap similarity check and a
   result cache catch repeats and tiny variations for free too.
2. **Cheap model pass.** Only reproductions that genuinely differ go to a low-cost model, which
   tags grammatical/lexical (accuracy) errors where the gold makes the answer near-certain.
3. **Mid model pass.** The fuzzy, human-divergent judgements — understandability, fidelity and
   register, and the deliberately low-stakes naturalness — only run when they weren't settled
   earlier or the cheap pass was unsure.
4. **Expensive model — off by default.** Reserved for rare disputed cases and one-off
   calibration content; never in the normal per-submission path.

The single biggest saving is **prompt caching**: the rubric, the per-age-tier band descriptors,
the calibration examples and the per-language instructions are identical on every submission, so
they are cached once and only the learner's text is billed fresh.

## Constraints & Edge Cases
- We use **OpenRouter**, which has no batch-discount tier — so "batching" means moving work
  off the live path (nightly), and the real savings come from the free pass + prompt caching.
- If the daily budget is exceeded, grading **degrades** to the free + cheap passes rather than
  failing the learner.
- Explanations of *why* each error is an error are generated **eagerly** (not lazily), because
  that explanation is the core learning payload — see [[decisions/ADR-015-eager-error-explanations]].

## Related Pages
- [[archive/algorithms/translation-grading-cascade.tech]] — tiers, slugs, caching, budget guardrails
- [[features/dual-translation]] — the feature this powers
- [[features/dictation]] — source of the reused diff engine
