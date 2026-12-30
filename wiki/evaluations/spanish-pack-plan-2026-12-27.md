---
title: Spanish content pack — word lists, topics and exercises up to B2
type: evaluation
status: complete
last_updated: 2026-12-27
---

# Spanish content pack — planning round (2026-12-27)

Owner, after the French and Italian plans: "Then build plans for German, Spanish, Korean". Same scope as French: "a complete … pack … up to a B2 level. Don't build it yet, just get word lists and write the topic list and grammar and conjugation exercises".

Files only, in `data/language_packs/es/`; its README lists them. No database write, no paid API, nothing built into `static/`. **No native speaker has read any of it.** Author and checkers were separate AI agents.

## Exam: DELE

DELE (Instituto Cervantes, for Spain's education ministry) has one diploma per level, so one pack level matches one exam, and it does not expire. Four parts: reading, listening, writing, speaking. At B1 each gives 25 points; a pass needs 30 of 50 in each of two pairs. There is no grammar paper, but a B1 reading task is a pure grammar gap-fill.

SIELE is the alternative: one computer exam that places a learner from A1 to C1, valid five years. It tests the same four skills on the same levels, so this pack serves both.

Read for this: the [DELE page](https://cervantes.org/es/examenes/dele), the [B1 guide](https://agenda.cervantes.es/sites/default/files/guia_examen_dele_b1_1.pdf) and a [comparison of the two exams](https://www.uam.es/uam/media/doc/1606854294233/diferencias-examenes-ic-dele-siele.pdf).

## Word lists

| Level | Words | Meaning already written | New to the pack | Moved from another level |
|---|---|---|---|---|
| A1 | 807 | 506 | 300 | 217 |
| A2 | 1,264 | 452 | 800 | 329 |
| B1 | 3,013 | 484 | 2,515 | 247 |
| B2 | 2,681 | 53 | 2,626 | 2 |
| Total | 7,765 | 1,495 | 6,241 | 795 |

- The first Spanish list had 2,190 rows, but 661 of them were candidates marked as dropped, so it held 1,529 usable words. All are kept, five of them at C1, outside these tables. 729 keep their level and 800 move, nearly all down: that list went by frequency alone.
- No list by level is free to use. The Instituto Cervantes reserves all rights in its *Plan curricular*, Davies' *Frequency Dictionary* is a commercial book and ELELex is non-commercial. None was used, not even to compare. We found no free word list from DELE or SIELE.
- **Levels are our own judgement.** One pass by theme; then five raters levelled the shuffled words without seeing the first answer. They agreed exactly on 69% of 8,089 and within one level on 99.2%. Where the theme pass said A1 and the second said A2, A1 stands, since those words are taught as sets; at the other borders word frequency decided (1,954 words). 338 words that the second rating put at C1 or above are parked. 14 words added later for the topics have one rating only.
- Genders were compared with a Wiktionary extract: one real error (*asma*), fixed.

## Topics

275 test topics: 50 A1, 60 A2, 75 B1, 90 B2, set across Spain and Latin America and written for them, not translated from the other packs. Each has a category and lens the app already uses, a DELE domain, a text type and five key words. Every key word is in the word lists; 12 of the 1,375 sit above their topic's level. No passage is written.

## Grammar exercises

54 topics, each with a guide and 40 exercises: 2,160 in all (A1 480, A2 600, B1 680, B2 400). The plan has 138 batches; 54 are written, one per topic.

- Seven checkers solved every exercise with the answers removed. 42 answers were questioned; in 35 the exercise was at fault.
- Reading on with the key open they corrected 610 exercises (28%), dropped none, and changed 108 lines in the guides. About 240 of these only add a correct word order the key had missed. Most others replace a wrong option that was impossible Spanish, or that is good Spanish somewhere in the Spanish-speaking world. Italian needed 21%.
- The 364 exercises whose sentence or options had changed were then solved blind again by two more agents: one questioned, two corrected.
- 99.9% of the running words are in the word lists. In A1 topics 4.8% are above A1.
- The content is neutral Spanish with vosotros taught. Usage that is standard only in part of Latin America is never marked wrong, except in the topic on *he comido* and *comí*, which follows Spain and says so.

## Conjugation exercises

- `verbs.jsonl`: all simple forms of 1,370 verbs, from `scripts/spanish_conjugator.py`, written for the pack. Compared with two other conjugators: conjugate-esp (59,458 forms agree, one differs, both accepted) and verbecc (about 53,500 agree, 31 differ). The 31 are the 2010 spelling reform, accepted variants or faults there. The comparison caught and fixed six of our verbs, among them *rehacer* and *inscribir*.
- 400 written sentences in 37 sets, presente (A1) to the compound subjunctive (B2), including mixed sets where no tense is named. A checker answered all of them blind: one questioned, 18 changed.
- 30 form drills over the verb table give about 5,900 single-form questions with no further writing.

## Building it later

1. **Wiring:** Spanish is planned as language id 5. The drill page still reads Chinese field names ([[tasklist/new-language-content-packs.tasks|TASK-1273]]); a page for the conjugation sets, the same one French and Italian need. The step list Italian has in `wiring/` is not written for Spanish.
2. **A1 and A2:** 1,113 meanings, exercises for 2,071 words, 110 tests with audio, noun-gender table.
3. **B1:** 2,529 meanings, exercises for 3,013 words, 75 tests; verb-and-preposition table.
4. **B2:** 2,628 meanings, exercises for 2,681 words, 90 tests; collocations and false friends.
5. **Later grammar batches** (84 more in the plan) once learners' errors show which topics need them. 28% corrected is over the 15% the project set for scaling up, so tighten the author's brief on wrong options first.

Space: the database is 382 MB, against the free plan's 500 MB quota and the project's own stop line at 480 MB. At today's sizes (about 8 KB a word with its exercises, 33 KB a test) all of Spanish needs about 71 MB; A1 and A2 alone about 20 MB. French and Italian need about 65 MB each and the waiting Chinese HSK exercises about 80 MB. Any one of them fits; no two do.

## Related Pages
- [[features/new-language-content-packs]] · [[features/new-language-content-packs.tech]]
- [[evaluations/italian-pack-plan-2026-12-27]]
- [[tasklist/new-language-content-packs.tasks]]
