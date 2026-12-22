---
title: "ADR-086: A study plan is required before there is a daily session"
status: accepted
date: 2026-12-22
---

# ADR-086: A study plan is required before there is a daily session

## Context
Two code paths built the daily load: `build_daily_session` for learners with a study plan, and a simpler
`_compute_daily_load` for everyone else and for any failure of the first. The second kept drifting from the
first and hid failures: a plan learner whose build broke silently got a different, smaller day.

## Decision
The owner asked to remove the old daily load and make the learner commit to a plan.
`build_daily_session` is the only builder. With no `user_study_plans` row for the language,
`get_or_create_daily_load` raises `StudyPlanRequired`, answered as `409 STUDY_PLAN_REQUIRED`:

- `/session` (daily and practice) opens `/study-plan?language_id=L&next=session|practice`;
- `/tests` shows "Choose a study plan" where today's tests would be;
- choosing a template returns the learner to the page that sent them.

No plan is applied for the learner. Browsing and taking single tests stays open without a plan.

## Consequences
- A day that cannot be built is now a visible error with a retry, not a quiet substitute.
- Learners without a plan see the plan picker on their next visit; their history and ratings are untouched.
- Every language needs rows in `dim_study_plan_templates` (checked 2026-12-22: zh, en and ja have three each).

## Alternatives Considered
- Apply the default template automatically: rejected, the learner should choose.
- Keep the old load as a backup for build failures: rejected, one path only.
