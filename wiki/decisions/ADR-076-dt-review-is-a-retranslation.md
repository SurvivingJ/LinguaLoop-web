---
title: "ADR-076: Reviewing past mistakes is a re-translation"
status: accepted
date: 2026-12-02
---

# ADR-076: Reviewing past mistakes is a re-translation

**Amended 2026-12-26 (Decision 1.1).** The mistake screen now also says why: the kind of mistake and one sentence. A
sentence struck through with no reason was reported as unusable. The aim is unchanged: the reason never contains the
correct words. The stored explanation is shown only when it names none of them; otherwise the learner gets the clue
text for that kind of mistake. A mark that would cover the whole sentence is not shown, and a mark covers only the
words that differ from the correction.

## Context
"Review past mistakes" on `/dual-translation` ([[decisions/ADR-073-dt-entry-choice-and-review-ahead]]) and the
daily session's "Fix your sentences" block both ran the repair sheet in `daily` mode: an edit box **pre-filled with
the learner's own mistaken sentence**, the flagged part already underlined, and a hint ladder behind "Need a
hint?". Editing a sentence that is in front of you trains spotting the slip; it does not train producing the
sentence again, which is what a later translation asks for.

The owner, 2026-12-02: *"Reviewing my past mistakes needs to do the following: show me my mistake; then when I
click next it shows me the English and a box for me to type my translation; then check and grade."*

## Decision
1. A daily-practice step is worked as a **re-translation** (`flow: "retranslate"` on the step). Three screens per
   sentence, in this order:
   1. **Your mistake.** "From your translation on {day}", the learner's own sentence as it was flagged, the wrong
      part struck through (a missing word is a caret where it belongs), **Next**, and a quiet "Mine is fine".
      It shows nothing that gives the answer away: no corrected sentence, no explanation, no name for the kind of
      mistake.
   2. **Translate it again.** On Next: the sentence in the learner's own language (the sentence-level L1 reference),
      an **empty** box, **Check**, and the existing hint ladder from "what kind" on (the location was screen 1).
   3. **Check** is the existing sentence re-check ("check and grade"): fixed, still not quite (the new spot is
      underlined in the new text), or no issue found with the answer beside the learner's own wording. A sentence
      equal to the reference after Tier 0 normalisation is fixed with no model call.
2. A step with no sentence-level L1 prompt (only the whole-passage fallback, which does not say which sentence to
   translate) keeps the pre-filled "fix your sentence" screen (`flow: "edit"`), which is also what the repair pass
   right after a submit uses. **There is no switch** (the owner asked for none, 2026-12-02); the fallback is a
   property of the data, not a setting.
3. A "direct" step (a word the learner did not know, no hints) is practised like the others, with "Show answer" as
   its only help; it used to be shown as an answer at once.
4. Queue rules, check caps, the daily check allowance and the sitting schedule are unchanged ([[features/dt-guided-self-repair.tech]] §7).
   The score is not touched and no number is shown: "grade" is the existing fixed / still / no-issue verdict.

## Consequences
- The learner has to produce the sentence from their own language, so a fix is recall, not proofreading.
- The server sends `learner_marks` (where the flagged parts sit in the learner's sentence) on daily steps only; it
  never sends the correction before it is asked for (nor, until the 2026-12-26 amendment, a reason). The browser-side leak checks cover
  the new screens ([[features/dt-guided-self-repair.tech]] §17).
- Typing the old mistake again from memory is answered "That's what you wrote before" with no model call and no
  check used.
- A fresh translation can contain a different serious error than the one being reviewed; that counts as "still not
  quite" (the re-check already treats a new serious error that way).

## Alternatives Considered
- **Show the corrected sentence on the first screen.** Rejected: the second screen would be copying.
- **Keep the pre-filled box and only add a "your mistake" screen before it.** Rejected: the box would still hold
  the mistake, so the learner edits rather than translates.
- **A separate review page.** Rejected: the daily block and the page's review already share one sheet; two flows
  would drift.
