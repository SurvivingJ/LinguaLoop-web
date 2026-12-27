---
title: "ADR-091: The Dual Translation grader sees the prompt the learner translated"
status: accepted
date: 2026-12-26
---

# ADR-091: The Dual Translation grader sees the prompt the learner translated

## Context
A learner translates the text shown in their own language. Until now the grader was sent only the reference (REF)
and the learner's text (LRN), so anything the reference adds counted as missing from the answer. A live case: the
prompt says "The dentist said …", the reference 牙医叔叔说, and 牙医说 was marked as an omission. A hand review of the
60 stored errors on 2026-12-26 found four of this kind: 叔叔, 都会, and 彼は and 彼らは, which the prompt does say
("he", "they") and which were marked as additions.

## Decision
1. The user prompt carries one more line, `SRC:`, the whole passage in the learner's language, exactly as the page
   showed it. The re-check of one sentence in practice sends the sentence the learner was given (or the whole passage when
   there is no sentence prompt).
2. The system prompt says that the learner never saw REF: REF is one good translation of SRC, and what only REF
   contains is not an error (prompt `dt-single-call/v3-source/2026-12-26`).
3. The model names its evidence, and code checks it for omissions. Each error has a `source_quote`: the words of SRC it
   concerns. An **omission** whose quote is empty or not in SRC is dropped, and the number is stored in
   `grader_trace.single_call.dropped.outside_source`. No other error type is checked this way. (Until 2026-12-27 an **addition**
   whose quote is in SRC was dropped too. That lost 12 of 24 real additions, because the model quotes neighbouring words.)
4. When the prompt text cannot be read, the line says it is not available, the model judges against REF and nothing is
   dropped by rule 3.

## Consequences
- Still reference-first ([[decisions/ADR-088-reference-first-grading]]): Tier 0, the alignment and the corrections use
  REF as before. The prompt text only decides what counts as missing or extra.
- Prompt v4 (`dt-single-call/v4-rewording/2026-12-27`, 2026-12-27) adds that SRC is for the meaning and must not be matched word by word:
  v3 flagged about twice as many correct rewordings as v2.
- **Measured 2026-12-27 with Claude, not with the live model** ([[evaluations/dt-prompt-v3-claude-2026-12-27]]): v4 marks nothing
  that the prompt explains, keeps the real omissions and additions, and flags correct rewordings about as often as v2.
- A model that gives a wrong quote for a real omission loses that error. This is the side we prefer: a missed error
  costs less than a penalty for words the learner was never shown.
- Stored errors are not re-graded. Whether an old error is of this kind needs the meaning compared, which code cannot do;
  the one still in a practice queue is corrected by `migrations/dt_repair_prompt_blind_items.sql`.

## Alternatives Considered
- **Prompt text only, no check in code.** Rejected: the rule would then rest on the model alone.
- **A second model call that checks each omission.** Rejected: more cost and waiting for each submission.
- **Rewrite the references so they say no more than the prompt.** Rejected: the reference is the original text the learner reads.

## Related Pages
- [[features/dual-translation.tech]] · [[decisions/ADR-044-dt-single-call-generative-grader]]
- [[features/dt-guided-self-repair.tech]] §6
