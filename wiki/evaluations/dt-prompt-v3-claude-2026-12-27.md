---
title: "Translation grader, prompt v3: does showing the learner's prompt help?"
type: evaluation
status: complete
last_updated: 2026-12-27
open_questions:
  - "OPEN: openai/gpt-6-luna, the live model, has not been measured on v3 or v4."
---

# Translation grader, prompt v3: does showing the learner's prompt help?

## Question
Prompt v3 ([[decisions/ADR-091-grader-sees-the-prompt]]) shows the grader the text the learner translated from. Is it better than
v2, and does it do harm elsewhere?

## Method
- **Model:** Claude through `claude -p` (Haiku; the paired cases also with Sonnet), at the owner's wish instead of OpenRouter.
  The live model is `openai/gpt-6-luna`. So this compares the **instructions and our code**, not the live model. Temperature
  and token limit cannot be set in `claude -p`; thinking was off.
- **Old against new:** v2 is the code of the commit before ADR-091, v3 the current code. Both ran through their own production
  path with the prompt, severity rule and decoding of the live model.
- **Data:** the 90 gold items; the 53 heavily reworded items (152 correct reworded sentences), run twice; and new **paired
  cases** (49 pairs). In a pair the learner's text is the same and only the prompt text differs: in the `real` half the learner
  left out or added something, in the `blind` half the prompt never said it, or did say it.
- **Prompt texts:** the gold set has none. Claude Opus wrote one for each of the 27 references, and the pairs. A second call that did not
  know how a case was made read each one; 5 of 54 pairs did not come out as built and were left out. No person checked them.

## Results

| Paired cases, answers marked wrong | v2, Haiku | v3, Haiku | v3, Sonnet | wanted |
|---|---|---|---|---|
| Learner left out what the prompt never said | 25/25 | **0/25** | 0/25 | 0 |
| Learner left out what the prompt says | 25/25 | 25/25 | 25/25 | all |
| Learner added what the prompt does say | 19/24 | **0/24** | 0/24 | 0 |
| Learner added what nobody said | 20/24 | **12/24** | 13/24 | all |

| | v2 | v3 |
|---|---|---|
| Gold: precision / recall | .99 / .82 | .99 / .84 |
| Gold: correct items flagged | 0/30 | 0/30 |
| Gold: overall band exact | 83/86 | 85/86 |
| Reworded: precision, run 1 / run 2 | .85 / .82 | .73 / .72 |
| Reworded: recall, run 1 / run 2 | .82 / .82 | .80 / .82 |
| Reworded: correct sentences flagged, run 1 / run 2 | 6 / 6 of 152 | 12 / 12 of 152 |

## Findings
1. **The aim is met.** Nobody is marked wrong any more for what their prompt did not say, and real omissions are still found.
2. **Our own check loses half of the real additions.** The model reported all 24. The code drops an addition when its
   `source_quote` is found in the prompt, and in about half of the cases both models quote the words *next to* the
   addition ("put it away carefully" for the added 在衣柜里). The check gains nothing here: with the prompt in view neither
   model reported a single one of the 24 additions that the prompt does say. In the reworded set it dropped 10 entries in
   two runs; 8 had `low` confidence and are withheld anyway.
3. **Free rewording is flagged more often**, 12 against 6 of 152 sentences in both runs, nearly all `minor` ("相当 is
   weaker than very"). The numbers are small, but it repeated. The likely cause is that the model now compares each word with the prompt.

## Follow-up the same day: prompt v4
The owner agreed to both fixes. The code now checks omissions only. The prompt says to use the learner's text for the meaning
and not to match it word by word, and asks for an empty `source_quote` for additions. The wording was written after reading the false flags
in the heavily reworded set, so the 60 **moderately** reworded items (93 correct reworded sentences), not looked at before,
are the fairer test. It was the first wording tried.

| Haiku | v2 | v3 | v4 |
|---|---|---|---|
| Left out what the prompt never said, marked wrong | 25/25 | 0/25 | **0/25** |
| Left out what the prompt says, found | 25/25 | 25/25 | **25/25** |
| Added what the prompt does say, marked wrong | 19/24 | 0/24 | **0/24** |
| Added what nobody said, found | 20/24 | 12/24 | **22/24** (2 withheld as low confidence) |
| Gold: precision / recall; correct items flagged | .99 / .82; 0/30 | .99 / .84; 0/30 | **.99 / .85; 0/30** |
| Heavily reworded, correct sentences flagged of 152, two runs | 6, 6 | 12, 12 | **6, 6** |
| Moderately reworded, the same of 93, two runs | 4, 6 | 13, 12 | **8, 7** |
| Moderately reworded: recall, two runs | .84, .88 | .86, .88 | **.86, .86** |

v4 is better than v3 everywhere and loses no recall. On the moderately reworded items it may still flag one or two sentences more than v2;
that is within what two runs of the same prompt differ by.

## Limitations
Seeded errors and synthetic texts, no real submissions. One run on gold and on the pairs; v4 on the pairs with Haiku only. Results for the live model may differ,
above all how it fills `source_quote`.

## Raw data
`data/eval/dt_prompt_v3_2026-12-27/`: `build_items.py`, `run.py`, `analyse.py`, `pairs.json`, `built.json` and one JSON line per graded
item. Reproduce v2 with a checkout of `4654ec3f~1`, v3 with `4654ec3f`.

## Related Pages
- [[decisions/ADR-091-grader-sees-the-prompt]] · [[decisions/ADR-044-dt-single-call-generative-grader]]
- [[evaluations/dt-free-grader-goldset-2026-11-23]] · [[features/dual-translation.tech]]
