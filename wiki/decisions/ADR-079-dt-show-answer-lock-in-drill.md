---
title: "ADR-079: Show answer is followed by a forced lock-in drill (copy ×5, random gaps, full)"
status: proposed
date: 2026-12-04
---

# ADR-079: Show answer is followed by a forced lock-in drill (copy ×5, random gaps, full)

Status: **proposed** (owner idea and answers, 2026-12-04). **Built in the repository on 2026-12-04 (TASK-1317–1326); the migration was applied to the live database on 2026-12-05 (TASK-1328); the code is not deployed until the pull request is merged.** Specification:
[[features/dt-guided-self-repair.tech]] §18. Prose: [[features/dt-guided-self-repair]].

## Context
In the guided repair sheet ([[decisions/ADR-045-dt-guided-self-repair]], [[decisions/ADR-076-dt-review-is-a-retranslation]]) the
answer screen ends with **Next**. A learner who taps "Show answer" reads the corrected sentence once and moves on, so the
answer is seen but not produced. Owner, 2026-12-04: *"Dual translation, if you ask to show the answer it should force you to
write it out five times, then test you on parts and then full."* and, after the first refinement, *"the stage two needs to
blank out random parts of the sentence for you to fill in."*

## Decision
1. **When.** The learner must complete a **lock-in drill** before Next, in the repair pass and in daily practice, when the answer
   is shown and either (a) they tapped "Show answer" (`asked`) or the checks ran out (`auto_cap`), any severity; or (b)
   the answer was shown without being asked for (`direct`) and the sentence is **low-graded**: its penalty, the sum of the
   rubric's severity weights (minor 1, major 5, critical 25) over its confident errors, is at least **5** (one major or critical
   error, or five minors). Owner, 2026-12-04: "it should fire when a user gets a low grade on a sentence too". Not forced after
   `grader_failed`, `budget`, "Mine is fine", "No issue found", for `unsure` steps, or when the learner repaired the sentence
   themselves.
2. **Phase 1 — copy ×5.** The answer sentence is typed five times, in every language, with the sentence in view and the
   changed phrase marked. Only exact copies count (Tier 0 normalisation); paste and drop are blocked; an exact copy advances
   by itself.
3. **Phase 2 — random gaps.** The answer is hidden; the learner's own-language sentence stays visible. Three rounds; each
   round blanks a different random set of the answer's words (characters for Japanese) at 30 %, 50 % and 70 %, always
   including at least one word of the changed phrase. The learner types each gap. Random choice is seeded per item and
   sitting, so a reload shows the same gaps.
4. **Phase 3 — full.** The existing re-translation screen: own-language sentence, empty box, the existing re-check. Without
   a sentence-level own-language prompt, the sentence is typed from memory with the answer hidden (exact match).
5. **No effect on scheduling or score.** The item stays `answer_shown`; the 2-day / 4-day returns and retirement
   ([[features/dt-guided-self-repair.tech]] §7.3) are unchanged, and passing phase 3 does **not** soften them (owner, 2026-12-04:
   "No"). The score is never touched.
6. **Forced, but never a trap.** No skip control; × / Escape still close the sheet (logged as abandoned). A gap missed twice is
   filled in; a missed round repeats once; a failed phase 3 twice shows the answer once more and ends the drill.
7. **No cap.** Every time it applies (decision 1) the drill is forced, on every surface: the repair pass right after a submit, the
   daily session's "Fix your sentences" block and the Dual Translation page's "Review past mistakes" (owner, 2026-12-04: it applies
   "whenever" the learner asks for the answer, in a session or on the page). An earlier draft capped forced drills per day; the cap
   was my guess about effort, not the owner's request, and is removed.
8. **Cost.** Phases 1 and 2 are string comparisons with no model call. Phase 3 is the existing re-check, capped at 2 checks
   per drill, counted in the daily re-check allowance.
9. **One logged row.** One `dt_repair_event` of the new kind `drill_finished` per drill, detail in `result_detail`. This needs
   an additive migration widening the `kind` CHECK (written, not applied, until the owner says).

## Consequences
- A bad passage can mean several drills at once: up to 3 hinted steps plus every low-graded sentence shown directly. Nothing
  limits it (decision 7).
- The threshold (penalty 5) is a design default; the share of flagged sentences it catches has not been measured.
- The learner produces the answer from copy, then from partial cues, then from meaning, in the same minute it was shown.
- A drill is about 9 inputs per sentence (5 copies, 3 gap rounds, 1 full): up to 27 in a pass, up to 54 in a full daily block of 6 (nothing limits it). Chinese and Japanese typing through an IME is slower; the owner chose five copies for every language anyway.
- The answer is already on the device after the reveal, so the leak checks ([[features/dt-guided-self-repair.tech]] §13) are
  unchanged; the drill adds no new pre-reveal data.
- Passing the drill is not evidence of learning (it is a same-minute result); the next-day re-translation stays the real test.
- Study time: the pass credit is clamped at 300 s ([[features/dt-guided-self-repair.tech]] §7.5); a long drill can exceed it.
  Left unchanged by default (open question on the prose page).

## Alternatives Considered
- **Before / changed phrase / after as the three "parts".** The first refinement; replaced by random gaps on the owner's request.
- **Fewer copies for Chinese and Japanese.** Offered (IME cost; [[design/dt-feedback/option-1-focused-correction/SPEC]] dropped
  retyping for that reason); the owner chose five everywhere.
- **Letting a passed full test shorten the schedule.** Rejected by the owner.
- **A cap on forced drills per day or per block (3, then 5).** Rejected: the owner wants the drill whenever the answer is asked for.
- **Grading the copies and gaps with the model.** Rejected: exact text is known, so a string comparison is free and exact.
- **A skip button.** Rejected: the owner asked for the drill to be forced; × remains for accessibility and the no-dead-end rule.

## Related Pages
- [[features/dt-guided-self-repair]] · [[features/dt-guided-self-repair.tech]]
- [[decisions/ADR-045-dt-guided-self-repair]] · [[decisions/ADR-076-dt-review-is-a-retranslation]]
