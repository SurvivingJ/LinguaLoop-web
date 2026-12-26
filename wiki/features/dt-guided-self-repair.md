---
title: DT Guided Self-Repair
type: feature
status: complete
tech_page: ./dt-guided-self-repair.tech.md
last_updated: 2026-12-26
open_questions:
  - "OPEN (owner, proposed 2026-12-04): the low-grade threshold of the lock-in drill (sentence penalty 5: one major or critical error, or five minors) is a default; the share of flagged sentences it catches is unmeasured. Should a low-graded sentence that the learner fixed with the \"what kind\" or clue hint also get the drill? Default: no."
  - "OPEN (owner, proposed 2026-12-04): the drill's time is credited as study time under the existing clamp (300 s for a repair pass); a drill of 9 inputs on up to 3 sentences can exceed it. Raise the clamp or leave it? Default: leave."
  - "OPEN (data, not a decision): drill thresholds (5 copies, gap shares 30/50/70 %, 2 misses per gap, 2 full checks) are design defaults; zh / ja / es drill strings will be unreviewed; not tried with a real IME keyboard."
  - "OPEN (owner): known issues of the re-check (unguarded prompt variant, no injection protection, stricter JSON parsing) are recorded in [[features/dt-guided-self-repair.tech]] section 15; fixing them needs a gold-set re-validation."
  - "OPEN (owner): Everyone or an A/B test? Default in this spec: every learner whose grade comes from the single-call grader gets the guided flow. The A/B test in the design spec (§7) is not built; the existing correction-style arm is still stamped on each submission and applies to the full result screen shown after the flow."
  - "OPEN (owner): Should 'maybe' flags (the grader's own low-confidence errors) be shown as the 'This part may need another look' step? Default: no. The grader withholds them today (DT_SINGLE_CALL_SHOW_LOW_CONFIDENCE=off) because on the gold set every one was a false alarm. The step is fully specified and built, so turning it on is a config change, but it would also count those errors in the score."
  - "OPEN (owner): Daily review (re-translation) has no numeric grade: 'check and grade' is the existing verdict (fixed / still not quite / no issue found). Should a review also show a score for the re-translation? Default: no; repairs never change the score ([[decisions/ADR-076-dt-review-is-a-retranslation]])."
  - "OPEN (owner): Hint templates (the 'what kind' name and the 'clue') are AI-drafted and unreviewed; Chinese and Japanese clue texts exist only for the English-L2 error types. Is it acceptable to ship with them before native review (TASK-938)? Default: ship; a missing template falls back to a general clue, never to model-written text."
  - "OPEN (data, not a decision): every threshold here (3 sentences per pass, 4 checks, 3 practice items a day, the 2/4-day return intervals, the confidence cut-off) is a design default, not a tuned value."
---

# DT Guided Self-Repair

## Purpose
After a learner submits a Dual Translation (DT) passage, the app does not show the correction
straight away. It points out which sentences have a problem and lets the learner fix their own
sentence, with help arriving one step at a time only when asked for. Sentences the learner could
not fix on their own come back later in daily practice, where they fix the same sentence again.
Everything the learner does along the way is recorded for later design and tuning work.

**Status (2026-11-23):** **live since 2026-11-16.** It was built and integration-tested on 2026-11-14 (backend and
frontend run against each other, in a real browser over a local test database); the database migration was applied and the
flag `DT_GUIDED_REPAIR` defaults to on. On 2026-11-23 the database holds 22 repair sessions and 26 repair items. If a session
exists but has no steps (a failed save), the next time the learner opens the result the steps are rebuilt, or the full result is
shown instead of a result with nothing to repair. See [[decisions/ADR-045-dt-guided-self-repair]].

The owner chose this design on 2026-11-14 ("the guided process in mockup two is the way to go").
Design source: [[design/dt-feedback/option-2-guided-self-repair/SPEC]] (Revision 2 governs) and
its `mockup.html`.

## User Story
> "I'm a Chinese speaker learning English. I translate a short passage and press Submit. A panel
> pops up: '2 sentences to fix. The other 2 look fine.' I tap Start. I see the Chinese sentence and
> my own English sentence in an edit box, labelled 'Fix your sentence'. I'm not sure what's wrong,
> so I tap 'Need a hint?' and a word in my sentence gets underlined. I change it and press Check.
> After a second it says 'Fixed — with 1 hint' and moves on by itself. On the second sentence I
> give up and tap 'Show answer': I see what I wrote with the wrong part struck through, the
> correct sentence with the right part marked, and one line explaining why. At the end it says
> what I fixed myself and what was saved to practice. Two days later, when I choose "Review past
> mistakes", I see that second sentence as I wrote it with the wrong part struck through. I press Next
> and see the Chinese sentence with an empty box; I type the English translation myself and press
> Check."

## How It Works

### In the moment (right after Submit)
1. **Submit.** The learner submits as today. The button shows "Checking…" while the grader runs
   (one or two seconds).
2. **It pops up.** A sheet opens over the exercise: full screen on a phone, a centred card on a
   larger screen. It never scrolls; each screen holds one thing to do and one main button.
3. **Result screen.** One of:
   - "No issues found" with a tick, and Done; or
   - a large number and "sentences to fix", one line "The other N look fine.", and Start.
4. **One sentence per screen.** For each flagged sentence (at most 3 that get hints, plus any
   shown directly, at most 4 screens in all), the learner sees the sentence they were asked to
   translate (in their own language, two lines at most), the label "Fix your sentence", and an
   edit box already holding their own sentence. They change the part they think is wrong and
   press Check (or Enter).
5. **Help, one step at a time.** "Need a hint?" gives, in order and each replacing the last:
   - **Where:** the suspect words are underlined inside the edit box ("Look at the underlined
     part.").
   - **What kind:** the name of the kind of problem, in the learner's own language (for example
     "Measure word (量词)").
   - **Clue:** one or two sentences that point at the rule without giving the answer.
   - Then the button says **Show answer**.
   Some kinds of problem skip hints that would not help: meaning problems only get "where"
   before the answer; word-choice problems (a word the learner does not know) get no hints, only
   the answer. If the checker could not pin down where the problem is, the "where" hint is left
   out.
6. **Checking.** Each Check sends only the edited sentence to the checker (about 1–2 s). The
   button shows a spinner; pressing again does nothing. Possible results:
   - **Fixed:** a tick, "Fixed", "On your own" or "With 2 hints"; it moves on by itself after
     about 1.6 s (or with Next; always Next when the learner prefers reduced motion).
   - **No issue found:** the checker finds nothing wrong, but the sentence is worded differently
     from the original. The learner sees their sentence and the original side by side ("No issue
     found. Compare:"). This counts as fixed.
   - **Still not quite:** the box shakes once and the hint slot says "Still not quite. Try again,
     or take a hint." If the checker now points at a different place, the underline moves there.
   - **Same sentence:** if nothing was changed: "That's the same sentence. Change something
     first." No check is made.
   - **Could not check:** "Couldn't check just now — try again." The learner's text is kept. After
     two failures in a row the main button becomes "Show answer", so the learner is never stuck.
   After the fourth "still not quite" the answer is shown automatically.
7. **Mine is fine.** On every fix screen. One tap: "Noted. Compare:" with both sentences. No
   argument, no penalty, and the flag is logged for review of the checker.
8. **The answer screen** shows two blocks, top to bottom: **You wrote** — the sentence exactly as
   the learner first submitted it, with the problem part struck through — and **Answer** — the
   correct sentence with the corrected part underlined and bold — then one line of explanation in
   the learner's language. Next goes on.
9. **Summary.** "All done" and three counts: Fixed yourself, Needed help, Saved to practice.
   Done opens the existing full result screen (scores, the whole comparison, every error with its
   explanation), which is unchanged.
10. **Closing early.** The close button (or Escape) ends the pass at any point and opens the full
    result screen. Sentences not finished are recorded as skipped and saved to practice.

### Later (daily practice)
11. Each saved sentence comes back in the learner's daily session as a short "Fix your
    sentences" block (at most 6 items) and on the Dual Translation page's "Review past mistakes".
    Since 2026-12-02 each item is a **re-translation**, in three screens
    ([[decisions/ADR-076-dt-review-is-a-retranslation]]):
    1. **Your mistake.** "From your translation on Tuesday", then the learner's own sentence exactly
       as they wrote it, the wrong part struck through (a missing word is a small caret where it
       belongs) and only that part, never the whole sentence. Below it the kind of mistake and one
       sentence saying why. Then a **Next** button and a quiet "Mine is fine". Nothing gives the
       answer away: a reason that names the correct words is replaced by a clue.
    2. **Translate it again.** After Next: the sentence in the learner's own language and an
       **empty** box labelled "Your translation". The first hint available is "what kind" (the
       location was the first screen), then the clue, then Show answer; the answer is shown after
       3 failed checks.
    3. **Check** grades what was typed with the same check as the repair pass: *Fixed*, *Still not
       quite* (the part that is still wrong is underlined in the new text), or *No issue found*
       (another good wording: the learner's text is shown beside the answer). Typing the old mistake
       again gets "That's what you wrote before", with no check used.

    A sentence without its own line in the learner's language (only the whole passage is known)
    keeps the earlier screen: the box already holds the learner's sentence and the suspect part is
    underlined.
12. If the learner fixes it with no more help than the underline, it is **resolved** and leaves
    the list. If they needed "what kind" or the clue, it comes back once more after 3 days. If
    they needed the answer, it comes back after 2 days, then 4; after 3 such sittings it is
    retired. Anything still on the list after 30 days expires. "Mine is fine" removes it.

### Lock-in after "Show answer" (proposed 2026-12-04, not built)
Owner: "if you ask to show the answer it should force you to write it out five times, then test you on parts and then full",
with the middle stage "blank out random parts of the sentence for you to fill in"
([[decisions/ADR-079-dt-show-answer-lock-in-drill]]). After the learner reads the answer, the button says **Practise it**
instead of Next, and three stages follow:
1. **Copy it five times.** The answer sentence stays on screen with the changed phrase in bold. The learner types it five
   times, in every language. A copy counts only when it is exact; as soon as it is, the box clears and the count moves on. Paste
   is switched off. A typo marks the first wrong character and does not count.
2. **Fill the gaps.** The answer is hidden; the learner's own-language sentence stays visible. Three rounds; each blanks a
   different random set of words (characters in Japanese): about a third, a half, then most of them, always including part of the
   changed phrase. The learner types what is missing. A gap missed twice is filled in for them; a round that was not clean is
   repeated once with new gaps.
3. **Translate it in full.** The existing re-translation screen: the sentence in the learner's own language and an empty box,
   checked as before (another good wording counts). Two failed checks show the answer once more and end the drill.

It applies after "Show answer" and after the answer is shown automatically because the checks ran out, whatever the severity; and
it applies when the answer is shown without being asked for (a word the learner did not know, or a sentence beyond the first
three) **and the sentence got a low grade**. A sentence is low-graded when its errors add up to at least one "major" problem (a
place where the reader stumbles) or any "critical" one (the meaning breaks), or five "minor" slips together; one or two small slips
do not count. It does not apply after "Mine is fine", "No issue found", a checker failure or an exhausted budget, to a checker
flag it was unsure about, or to a sentence the learner fixed themselves. It is forced in the sense that there is no skip
button; closing the sheet still works, so nobody is trapped. There is no daily limit: it happens every time, whether the
learner is in the repair pass after a submit, in the daily session's "Fix your sentences" block, or in the page's "Review past
mistakes".

**It changes nothing else.** The sentence still counts as "needed the answer": it comes back after 2 days, then 4, exactly as
before, and the score is untouched. Passing the drill does not shorten that (owner: no). Typing the answer back a minute after
reading it shows short-term memory; the return visit is the real test.

## Constraints & Edge Cases
- **Which grades get the flow.** Only grades from the single-call grader (or a passage identical
  to the original, which shows "No issues found"). If the grader fell back to the older flow, or
  the feature switch is off, the learner sees today's result screen directly.
- **Too many problems.** If 5 or more sentences are flagged, or any score is the lowest band, the
  flow is skipped and the full result screen is shown directly; those errors are still saved to
  practice. Repair would be a slog on a passage that was too hard.
- **More than one error in a sentence.** The screen works on the most serious one. The sentence
  counts as fixed when that error is gone and the checker finds no new serious error. The answer
  screen marks every problem in the sentence.
- **Low-confidence flags** (off by default) appear as a question: "This part may need another
  look", with the part underlined from the start, no hints, and two equal buttons, "Mine is fine"
  ("Kept as written") and "Check". They are never counted and never saved to practice.
- **The answer is never on the learner's device before they ask for it.** While the flow is open
  the app does not send the corrected sentence, the comparison or the explanations; the full
  result is available once the flow is finished or closed.
- **Long sentences.** The text in the box steps down in size; past the smallest size the box
  scrolls inside itself, but the screen never does. A long prompt is cut to two lines and opens in
  full on tap.
- **Chinese and Japanese typing.** Pressing Enter to pick a character in the input method never
  submits the sentence.
- **Cost.** A check costs about $0.00006–0.00009 and counts toward the learner's daily DT budget,
  with an extra allowance for repair. When that runs out, Check shows the answer instead.
- **Reloading the page** mid-flow resumes at the first unfinished sentence.

## Business Rules
- Repairs never change the score. Scores come from the first submission only.
- Every episode ends with the original sentence on screen, except when the learner fixed it
  themselves (the full result screen afterwards still shows it).
- Wording: "the checker", "Still not quite", "No issue found" — never "wrong", "correct" or "you
  made a mistake"; no exclamation marks, streaks or red crosses.
- Saved to practice: an error the learner did not fix on their own with at most the "where" hint
  (needed "what kind" or the clue, saw the answer, was shown it directly, or skipped it).
  Not saved: fixed with at most the underline, "Mine is fine", low-confidence flags.
- Hint texts come from reviewed-or-reviewable templates, never from a model at run time, and a
  clue that would contain the answer is replaced by a general clue.
- Recorded (not shown): every hint level reached, every checked revision with its result,
  latency and cost, time between actions, whether the answer was asked for or shown
  automatically, disputes, skips, and the outcome of each sentence. Prompts, raw model replies
  and copies of the passage are not stored.

## Open Questions
See frontmatter. All other choices in this page are design defaults recorded in the tech spec.

## Related Pages
- [[features/dt-guided-self-repair.tech]] — technical specification
- [[tasklist/dt-guided-self-repair.tasks]] — task breakdown
- [[tasklist/archive/dt-review-retranslate.tasks]] — the 2026-12-02 re-translation review (TASK-1307)
- [[decisions/ADR-076-dt-review-is-a-retranslation]] — daily review is a re-translation
- [[decisions/ADR-079-dt-show-answer-lock-in-drill]] — proposed: the forced lock-in drill after Show answer
- [[design/dt-feedback/option-2-guided-self-repair/SPEC]] — the chosen design
- [[features/dual-translation]] · [[features/dual-translation.tech]]
- [[features/dual-translation-remediation.tech]] — the existing error cards (kept alongside)
- [[decisions/ADR-044-dt-single-call-generative-grader]]
- [[evaluations/dt-decision-grading-2026-11-14]]
- [[features/study-plans.tech]] — the daily session queue
- [[decisions/ADR-061-one-transactional-write-per-dt-submission]] — accepted and built: atomic write of grade, errors, session and items
- [[decisions/ADR-062-retire-dt-card-and-select-next-window-in-sql]] — part 1 built: the `dt_card` system kept alongside was retired 2026-12-18; part 2 parked
