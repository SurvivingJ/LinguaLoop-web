---
title: "ADR-073: Dual Translation opens on a choice, and review can continue past what is due"
status: accepted
date: 2026-12-01
---

# ADR-073: Dual Translation opens on a choice, and review can continue past what is due

## Context
The owner's queued sentences (the dt_repair practice items) only appeared in the daily session, three per
sitting, so 13 items sat due while about 4 new ones arrived a day ([[decisions/ADR-072-dt-retry-wrong-never-bypass-never-reserve-skipped]]).
The Dual Translation page itself went straight to a new passage.

## Decision
1. The daily batch rises from 3 to 6 (`DT_REPAIR_DAILY_ITEMS`).
2. `/dual-translation` opens on two choice cards: "Translate something new", or "Review past mistakes" (count pill). After a review batch: keep
   reviewing past mistakes, or do new translations. Details in [[features/dt-guided-self-repair.tech]] §16.
3. "Keep reviewing" continues past what is due: queued items not due yet are pulled forward, never one
   practised in the last 12 hours. The first review click uses the due items only (ahead when none is due).
4. Closing the practice sheet on a sentence is not a skip: the item stays queued. Only the explicit "Skip
   this sentence" retires it (this narrows ADR-072, which retired on any daily skip).

## Consequences
- A learner can clear the whole queue in one sitting, batch by batch; the 20-hour wait and due dates stop
  limiting an explicit request to review, but still shape the first batch.
- Pulling an item forward moves its due date to today; if it is answered wrongly it comes back on the normal
  failed-sitting schedule (2, then 4 days) from then.
- No migration, no change to `dt_next_inputs`. One new read-only endpoint.

## Alternatives Considered
- **Only raise the cap:** leaves the queue invisible from the page the learner uses.
- **Review never goes past due:** the "keep reviewing" button would almost always be empty after one batch.
- **Pass a client flag to `open`:** the sheet would need to forward it; pulling the dates forward on the server
  keeps the sheet unchanged.
