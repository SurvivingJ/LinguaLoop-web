---
title: "ADR-077: The dual-translation grader is not sent sentences that exactly match the reference"
status: deprecated
date: 2026-12-02
---

# ADR-077: The dual-translation grader is not sent sentences that exactly match the reference

> **WITHDRAWN 2026-12-02, before it shipped.** It was built, tested and put in the pull request, then taken out again on the
> owner's instruction ("Just leave the perfect sentences in there then") after the preview showed the saving is about nothing:
> -0.1 % to 2.2 % of a request (estimated tokens), and none for short Chinese or Japanese sentences, because the note that
> names the omitted sentences costs as much as they do. The grader is exactly as it was: every sentence is sent, an identical
> one as `S<n> SAME: …`. Nothing below is in the code. It stays as the record of what was tried and why it was not kept.
> If this is revisited, the two options left open were: skip only when the omitted sentences are longer than the note, or a
> terser note (neither measured).

## Context
The single-call grader ([[decisions/ADR-044-dt-single-call-generative-grader]]) is sent every sentence pair of a
passage. A learner sentence identical to its reference was already shown once as `S<n> SAME: …` instead of twice,
but it was still sent. The owner, 2026-12-02: *"add in a per-sentence check when grading dual translation. If the
sentence exactly matches the model translation, then we don't need to send that sentence to the grader. This will
help improve speed and reduce cost."* (The whole-passage case was already free: Tier 0 resolves an identical
passage before any model call.)

## Decision
1. A pair whose learner sentence and reference sentence are equal after `strip()` is **not sent**
   (`single_call_prompts.omitted_indices`). **There is no switch** (the owner asked for none, 2026-12-02): it is how
   the message is built; undoing it means reverting the commit.
2. The other sentences **keep their numbers** (`S2`, `S4`, …), so the model's `sentence` values and every index
   downstream (`pairs`, `sentence_index`, the repair items) are unchanged. One short line names what was left out:
   `Not shown (identical to REF, so correct and natural): S1, S3.` It keeps the gaps from being read as missing
   sentences and tells the model to count them as natural for the two whole-text judgments.
3. An entry the model places inside an omitted sentence anyway (it names a number it was never shown, or quotes
   text that only occurs there) is dropped and counted (`omitted_sentence_errors_dropped`). A sentence equal to its
   reference cannot hold an error.
4. If every pair is identical nothing is left out (Tier 0 resolves that passage first, so this only guards against
   an empty request).
5. The system prompt, type list, schema and request parameters are untouched, so `PROMPT_VERSION` stays. The
   prompt **variant** gets the suffix `_skipsame` on the grades it applied to (`v2_skipsame`, `v2_mit_skipsame`,
   `v2_skipsame_guard`), and the trace records `sentence_pairs.sent` / `skipped_same`.
6. The repair re-check builds its message with the same function, so a revision of several sentences is treated the
   same way and its recorded variant says so; a one-sentence revision is unaffected (an exact match is resolved
   before the call, with no model call).

## Consequences
- Fewer input tokens per request: the text of each omitted sentence (once, since `SAME` already showed it once),
  minus the one-line note. **The saving is small.** The request is dominated by the system prompt, which is
  identical on every call (6.6k characters for English, 7.0k Chinese, 7.4k Japanese, before the band descriptors)
  and is the cached prefix. Measured on a four-sentence English passage with one wrong sentence (a sample, not a
  gold-set figure): the per-submission message fell from 415 to 360 characters and the whole request from 6,972 to
  6,917 (-0.8 %). Output tokens, the call itself and its latency floor are unchanged. The only free passage is an
  all-correct one, and Tier 0 already made that free. Anything larger would have to come from the fixed per-call
  cost, not from which sentences are listed.
- The model can no longer flag an error in a sentence the learner wrote exactly right (that was always spurious).
- Naturalness and range are judged from the sentences that were shown, with the omitted ones counted as perfect;
  their evidence quote can only come from a shown sentence.
- **Not re-measured.** The gold-set numbers of ADR-044 were taken with `SAME` lines present. The change only
  removes text from the per-submission message, but until the gold set is run through the `_skipsame` arm the
  naturalness / range bands of passages with omitted sentences are unvalidated. With no switch, the way back is to
  revert the change.
- **Short sentences gain nothing.** The note line costs about as much as one very short sentence, so on the preview's
  examples the request got 0.8 % and 2.2 % smaller for English, 0.2 % smaller for Chinese and 0.1 % *bigger* for
  Japanese (estimated tokens). The owner reviewed this and kept the note as it is (not shortened, and not made
  conditional on a net saving). Two options remain if it matters: skip only when the omitted sentences are longer
  than the note, or word the note more tersely (not re-measured).

## Alternatives Considered
- **Keep sending `SAME` lines.** What it did before; costs the tokens this removes.
- **Renumber the shown sentences 1..k.** Rejected: every consumer of `sentence` would need a map back to `pairs`.
- **Skip near-identical sentences (punctuation, width, kana).** Rejected for now: the owner said "exactly", and a
  fold would hide small real differences (the existing Tier 0 fold is for the whole passage).
