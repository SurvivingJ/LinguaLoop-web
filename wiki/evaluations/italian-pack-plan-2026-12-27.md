---
title: Italian content pack — word lists, topics and exercises up to B2
type: evaluation
status: complete
last_updated: 2026-12-27
---

# Italian content pack — planning round (2026-12-27)

Owner, replying to the same request for French ("plan out a complete French pack … up to a B2 level. Don't build it yet, just get word lists and write the topic list and grammar and conjugation exercises"): "Do this but for Italian".

Files only, in `data/language_packs/it/`; its README lists them. No database write, no paid API, nothing built into `static/`. **No native speaker has read any of it.** Author and checker were separate AI agents.

## Exam: CILS

CILS (Università per Stranieri di Siena) has one certificate per level, so one pack level matches one exam. It is the only one of the four recognised exams found to test grammar on its own at every level ("strutture di comunicazione"), and Siena publishes what each level covers. Five parts: listening, reading, structures, writing, speaking. A1 and A2 give 12 points a part, pass 7 in each; B1 and B2 give 20 a part, pass 11 in each. CELI (Perugia) tests grammar separately only from B2; PLIDA (Dante Alighieri) and Cert.it (Roma Tre) are equally recognised, and preparation for one largely serves the others.

Read for this: Siena's content pages for [A1](https://iicbuenosaires.esteri.it/wp-content/uploads/2025/05/Contenuti-Livello-A1.pdf) to B2 and its [guidelines](https://cla.unipd.it/wp-content/uploads/2025/03/linee_guida_cils_pdf2.pdf), and the CELI rules and PLIDA syllabus.

## Word lists

| Level | Words | Meaning already written | New to the pack | Moved from another level |
|---|---|---|---|---|
| A1 | 950 | 548 | 342 | 320 |
| A2 | 1,035 | 441 | 484 | 437 |
| B1 | 2,667 | 512 | 1,897 | 255 |
| B2 | 2,527 | 49 | 2,408 | 7 |
| Total | 7,179 | 1,550 | 5,131 | 1,019 |

- All 2,050 words of the first Italian list are kept (two of them at C1, outside these tables). 1,030 keep their level and 1,020 move, nearly all down: that list went by frequency alone, which puts taught-early words such as food and clothes too high.
- No list by level is free to use. The *Profilo della lingua italiana* (Spinelli and Parizzi) is a commercial book, the *Nuovo vocabolario di base* (De Mauro) has all rights reserved, the Kelly list is non-commercial and CEFRLex has no Italian. None was used, not even to compare. CILS publishes no word list.
- **Levels are our own judgement.** One pass by theme; then raters levelled 7,500 shuffled words without seeing the first answer. They agreed exactly on 65% and within one level on 99.3%. Where the theme pass said A1 and the second said A2, A1 stands, since those words are taught as sets; at the other borders word frequency decided (1,836 words). 328 words that the second rating put at C1 or above are parked.
- Genders were compared with Morph-it!: 19 differences, all faults of that list; about 190 nouns are not in it and rest on the author alone.

## Topics

275 test topics: 50 A1, 60 A2, 75 B1, 90 B2, written for Italy, not translated from the French list. Each has a category and lens the app already uses, a CILS domain, a text type and five key words. Every key word is in the word lists; 34 of the 1,375 sit above their topic's level. No passage is written.

## Grammar exercises

51 topics, each with a guide: 2,068 exercises (A1 429, A2 597, B1 602, B2 440). 151 are the pilot's three topics, unchanged; 1,917 are new. The plan has 116 batches; 51 are written, one per topic.

- Six checkers solved every new exercise with the answers removed. 25 answers were questioned, nearly always because the exercise was at fault.
- Reading on with the key open they corrected 402 exercises (21%), dropped none, and changed 90 lines in the guides. Most changes replaced a wrong option that was impossible or was also good Italian, or added a correct word order the key had missed. Solving blind shows few of these, so a low flag count is weak evidence.
- 99% of the running words are in the word lists; most of the rest are forms such as *lavoretto* that the altered-nouns topic teaches. In A1 topics 7.6% are above A1.
- Order follows CILS with three exceptions. Relative *che* is A2 there and in our B1 topic. The passato prossimo and the imperative are A1 there; we drill their forms at A1 in the conjugation sets and explain them at A2.

## Conjugation exercises

- `verbs.jsonl`: all simple forms of 1,265 verbs, from `scripts/italian_conjugator.py`, written for the pack. Compared with Morph-it! (about 50,600 forms agree, about 200 differ) and verbecc (46,766 agree, 202 differ). The differences looked at are accepted variants (*credé/credette*) or faults there; the comparison caught and fixed the futures of *condurre* and *svenire* and verbs like *incontrarsi* read as *trarre*.
- 393 written sentences in 36 sets, presente (A1) to condizionale passato, congiuntivo and reading the passato remoto (B2), including mixed sets where no tense is named. A checker answered all of them blind: two questioned, 53 changed.
- 28 form drills over the verb table give about 4,800 single-form questions with no further writing.

## Building it later

1. **Wiring:** the 34 steps in `data/language_packs/it/wiring/tasks.md` (Italian is planned as id 4); the drill page still reads Chinese field names ([[tasklist/new-language-content-packs.tasks|TASK-1273]]); a page for the conjugation sets, the same one the French pack needs.
2. **A1 and A2:** 996 meanings, exercises for 1,985 words, 110 tests with audio, noun-gender table.
3. **B1:** 2,155 meanings, exercises for 2,667 words, 75 tests; verb-and-preposition table.
4. **B2:** 2,478 meanings, exercises for 2,527 words, 90 tests; collocations and false friends.
5. **Later grammar batches** (65 more in the plan) once learners' errors show which topics need them.

Space: the database is 382 MB after the 27 December compaction, against the free plan's 500 MB quota and the project's own stop line at 480 MB. At today's sizes (about 8 KB a word with its exercises, 33 KB a test) all of Italian needs about 66 MB. French needs about the same and the waiting Chinese HSK exercises about 80 MB. Any one of the three fits; no two do.

## Related Pages
- [[features/new-language-content-packs]] · [[features/new-language-content-packs.tech]]
- [[evaluations/italian-pack-pilot-2026-11-28]]
- [[tasklist/new-language-content-packs.tasks]]
