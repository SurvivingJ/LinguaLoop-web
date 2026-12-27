---
title: German content pack — word lists, topics and exercises up to B2
type: evaluation
status: complete
last_updated: 2026-12-27
---

# German content pack — planning round (2026-12-27)

Owner: "Then build plans for German, Spanish, Korean", same scope as the French request ("plan out a complete French pack … up to a B2 level. Don't build it yet, just get word lists and write the topic list and grammar and conjugation exercises").

Files only, in `data/language_packs/de/`; its README lists them. No database write, no paid API, nothing built into `static/`. **No native speaker has read any of it.** Author and checkers were separate AI agents.

## Exam: Goethe-Zertifikat

One certificate per level, A1 to C2, offered in Australia and worldwide, so one pack level matches one exam. A1 and A2 are one paper each with 60 of 100 to pass. B1 and B2 have four modules (reading, listening, writing, speaking), each passed at 60 of 100 and taken or repeated singly. Goethe has no separate grammar part; telc does (Sprachbausteine), and ÖSD shares the B1 exam's word list, so the same pack prepares for both. TestDaF covers B2 to C1 for university entry only.

Read for this: the [Goethe exam pages](https://www.goethe.de/ins/au/en/spr/prf.html), its rules for running the B2 exam and the telc B2 description of aims.

## Word lists

| Level | Words | Nouns | Verbs |
|---|---|---|---|
| A1 | 920 | 447 | 155 |
| A2 | 1,247 | 661 | 251 |
| B1 | 2,405 | 1,353 | 500 |
| B2 | 1,941 | 1,062 | 372 |
| Total | 6,513 | 3,523 | 1,278 |

- All of them are new to the project; none has a meaning written. Nouns carry gender and plural, verbs their separable prefix (367) or reflexive use (58).
- No list by level may be used. The Goethe B1 list (about 2,400 units, with ÖSD) and the telc B2 book are copyright, no Goethe B2 list was found, and DAFlex and GerVLPro state no licence. None was used, not even to compare.
- **Levels are our own judgement.** One pass by theme; then raters levelled the shuffled words without seeing the first answer. They agreed exactly on 69% of 6,713 and within one level on 99.5%. Where the theme pass said A1 and the second said A2, A1 stands, since those words are taught as sets (201 words); at the other borders word frequency decided (1,590). 235 words that came out at C1 are parked; 35 words added late have one rating only.
- Genders and plurals were compared with two open noun lists.

## Topics

275 test topics: 50 A1, 60 A2, 75 B1, 90 B2, written for Germany, not translated from the other packs. Each has a category and lens the app already uses, a Goethe domain, a text type and five key words. Every key word is in the word lists; 8 of the 1,375 sit above their topic's level. No passage is written.

## Grammar exercises

57 topics, each with a guide: 2,283 exercises (A1 441, A2 683, B1 760, B2 399). The plan has 125 batches; 57 are written, one per topic.

- Eight checkers solved every exercise with the answers removed. 25 answers were questioned, nearly always because the exercise was at fault.
- Reading on with the key open they corrected 426 exercises (19%), dropped none, and changed 105 lines in the guides. Most changes added a correct word order the key had missed, or replaced a wrong option that was not a real German form or was also good German.
- The 207 exercises whose sentence or options had changed, with 58 conjugation sentences, were then solved blind again by two more agents: none questioned, 14 improved.
- 98.4% of the running words are in the word lists; most of the rest are names. In A1 topics 5.7% are above A1.

## Conjugation exercises

- `verbs.jsonl`: all simple forms of 1,276 verbs, from `scripts/german_conjugator.py`, written for the pack. 1,306 verbs and their prefixed forms were compared with german-verbs-dict; 21 differ, all looked at: old spellings, accepted doubles (*wandte/wendete*) or wrong prefix splits in the reference. 19 are not in the reference and rest on the rules alone.
- 316 written sentences in 25 sets, Präsens (A1) to Konjunktiv I, Konjunktiv II of the past and the passive with a modal verb (B2), including two mixed sets where no tense is named. In 146 the answer has two parts (*stehe | auf*, *sind | gefahren*). A checker answered all of them blind: six questioned, all the key's fault; 58 changed.
- 24 form drills over the verb table give about 2,700 single-form questions with no further writing.

## Can the app hold German?

The pack format can, after one change made here (`text.exact_options`, so capitals and ß count). The app cannot yet. "Shared" means French, Italian and Spanish need it too.

| German feature | In the pack | What must change in the app |
|---|---|---|
| Gender and plural | on every noun, and in the `noun_gender` table | two new exercise types, der/die/das and plural; show both on the word card |
| Four cases, adjective endings | grammar topics with options and a reason | nothing beyond the drill page (shared: it reads Chinese field names, [[tasklist/new-language-content-packs.tasks|TASK-1273]]) |
| Answers of several words (*an den*, *mit dem*) | 314 drill items have them | `typedToOption` in `static/js/grammar/check.js` splits a typed answer at every space, so these would be marked wrong. Split only at the blank (shared) |
| Capital nouns, Sie/sie, ß | options may differ only in these (31 items) | typed answers are compared in lower case: `static/js/exercise-renderers.js`, `cloze_typed.py`. Tell the learner about the capital instead of ignoring it |
| Umlauts | written throughout | dictation strips accents (`services/dictation/tokenizer.py`), so *schon* and *schön*, *drucken* and *drücken* count as one word: 12 such pairs in the list. Keep ä ö ü, accept ae oe ue ss as a typing aid, offer the four keys |
| Separable verbs | two blanks, answered in two parts; the verb table joins the parts | a German word processor (spaCy `de_core_news_sm`) that puts *rufe … an* back to *anrufen* before looking a word up, and blanks both parts |
| Word order | `alts` lists every accepted order (303 items) | the drill page already accepts `alts`; the word-ladder sentence puzzle needs the same list |
| Compounds | one topic; the common ones are in the list | look up the last part when the whole word is unknown; it also gives the gender |
| Conjugation sets | sentences, verb table, drills | a page for them (shared, planned with the French pack); today's conjugation page is Japanese only |
| Language id 7 | in the profile | a row in `services/language_registry.py`, the browser copy, `dim_languages`, voices and prompts (shared) |

## Building it later

1. **Wiring:** the table above. The parts marked shared are done once for all four European languages.
2. **A1 and A2:** 2,167 meanings, exercises for the same words, 110 tests with audio.
3. **B1:** 2,405 meanings with exercises, 75 tests; verb-and-preposition table (about 400).
4. **B2:** 1,941 meanings with exercises, 90 tests; verb-and-noun pairs and false friends.
5. **Later grammar batches** (68 more in the plan) once learners' errors show which topics need them. 19% corrected is over the 15% the project set for scaling up, so tighten the author's brief on wrong options and word orders first.

Each meaning, exercise set and test is written by one agent and checked by another that has not seen the key, as here.

Space: the database is 382 MB, against the free plan's 500 MB quota and the project's own stop line at 480 MB. At today's sizes (about 8 KB a word with its exercises, 33 KB a test) all of German needs about 61 MB; A1 and A2 alone about 21 MB. French and Italian need about 65 MB each, Spanish about 71 and the waiting Chinese HSK exercises about 80. Any one of them fits; no two do. A1 and A2 of all four European languages come to about 80 MB, which would bring the database to about 462.

## Related Pages
- [[features/new-language-content-packs]] · [[features/new-language-content-packs.tech]]
- [[evaluations/italian-pack-plan-2026-12-27]]
- [[tasklist/new-language-content-packs.tasks]]
