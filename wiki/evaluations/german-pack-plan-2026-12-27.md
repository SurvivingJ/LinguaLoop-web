---
title: German content pack — word lists, topics and exercises up to B2
type: evaluation
status: complete
last_updated: 2026-12-30
---

# German content pack — planning round (2026-12-27)

Owner: "Then build plans for German, Spanish, Korean", same scope as the French request ("plan out a complete French pack … up to a B2 level. Don't build it yet, just get word lists and write the topic list and grammar and conjugation exercises").

Files only, in `data/language_packs/de/`; its README lists them. No database write, no paid API, nothing built into `static/`. **No native speaker has read any of it.** Author and checkers were separate AI agents.

**Combined on 30 December.** Pull request 159 had put another German pack in the same folder: 3,000 meanings, a word list levelled once, and 150 grammar exercises. Both are now one pack. All 3,000 meanings are kept, this plan's levels stand, and 469 words were added; the pack's README has the details. The numbers below are for the combined pack.

## Exam: Goethe-Zertifikat

One certificate per level, A1 to C2, offered in Australia and worldwide, so one pack level matches one exam. A1 and A2 are one paper each with 60 of 100 to pass. B1 and B2 have four modules (reading, listening, writing, speaking), each passed at 60 of 100 and taken or repeated singly. Goethe has no separate grammar part; telc does (Sprachbausteine), and ÖSD shares the B1 exam's word list, so the same pack prepares for both. TestDaF covers B2 to C1 for university entry only.

Read for this: the [Goethe exam pages](https://www.goethe.de/ins/au/en/spr/prf.html), its rules for running the B2 exam and the telc B2 description of aims.

## Word lists

| Level | Words | Nouns | Verbs | Meaning already written | Still to write |
|---|---|---|---|---|---|
| A1 | 930 | 449 | 155 | 681 | 249 |
| A2 | 1,287 | 678 | 254 | 727 | 560 |
| B1 | 2,616 | 1,479 | 517 | 1,153 | 1,463 |
| B2 | 2,149 | 1,190 | 391 | 408 | 1,741 |
| Total | 6,982 | 3,796 | 1,317 | 2,969 | 4,013 |

- Nouns carry gender and plural, verbs their separable prefix (379) or reflexive use (59).
- No list by level may be used. The Goethe B1 list (about 2,400 units, with ÖSD) and the telc B2 book are copyright, no Goethe B2 list was found, and DAFlex and GerVLPro state no licence. None was used, not even to compare.
- **Levels are our own judgement.** One pass by theme; then raters levelled the shuffled words without seeing the first answer. They agreed exactly on 69% of 6,713 and within one level on 99.5%. Where the theme pass said A1 and the second said A2, A1 stands, since those words are taught as sets (201 words); at the other borders word frequency decided (1,590). 235 words that came out at C1 are parked; 35 words added late have one rating only. The words from the second pack were rated a second time the same way.
- Genders and plurals were compared with two open noun lists, and with the second pack, which had written its own: of 1,424 nouns and 436 verbs in both, 35 differ, all accepted variants or a different word (*der Leiter*, *die Leiter*).

## Topics

275 test topics: 50 A1, 60 A2, 75 B1, 90 B2, written for Germany, not translated from the other packs. Each has a category and lens the app already uses, a Goethe domain, a text type and five key words. Every key word is in the word lists; 8 of the 1,375 sit above their topic's level. No passage is written.

## Grammar exercises

59 topics, each with a guide: 2,433 exercises (A1 591, A2 683, B1 760, B2 399). The plan has 129 batches; 60 are written. 150 exercises and two of the topics come from the second pack, which had them checked blind by its own reviewers (31 corrected); the rest of this list is about the 2,283 written here.

- Eight checkers solved every exercise with the answers removed. 25 answers were questioned, nearly always because the exercise was at fault.
- Reading on with the key open they corrected 426 exercises (19%), dropped none, and changed 105 lines in the guides. Most changes added a correct word order the key had missed, or replaced a wrong option that was not a real German form or was also good German.
- The 207 exercises whose sentence or options had changed, with 58 conjugation sentences, were then solved blind again by two more agents: none questioned, 14 improved.
- 98.4% of the running words are in the word lists; most of the rest are names. In A1 topics 6% are above A1.

## Conjugation exercises

- `verbs.jsonl`: all simple forms of 1,319 verbs, from `scripts/german_conjugator.py`, written for the pack. For the first list, 1,306 verbs and their prefixed forms were compared with german-verbs-dict; 21 differ, all looked at: old spellings, accepted doubles (*wandte/wendete*) or wrong prefix splits in the reference. 19 are not in the reference and rest on the rules alone.
- 316 written sentences in 25 sets, Präsens (A1) to Konjunktiv I, Konjunktiv II of the past and the passive with a modal verb (B2), including two mixed sets where no tense is named. In 146 the answer has two parts (*stehe | auf*, *sind | gefahren*). A checker answered all of them blind: six questioned, all the key's fault; 58 changed.
- 24 form drills over the verb table give about 2,700 single-form questions with no further writing.

## Can the app hold German?

The pack format can, after one change made here (`text.exact_options`, so capitals and ß count). The app cannot yet. "Shared" means French, Italian and Spanish need it too.

| German feature | In the pack | What must change in the app |
|---|---|---|
| Gender and plural | on every noun, and in the `noun_gender` table | two new exercise types, der/die/das and plural; show both on the word card |
| Four cases, adjective endings | grammar topics with options and a reason | nothing beyond the drill page (shared: it reads Chinese field names, [[tasklist/new-language-content-packs.tasks|TASK-1273]]) |
| Answers of several words (*an den*, *mit dem*) | 313 drill items have them | `typedToOption` in `static/js/grammar/check.js` splits a typed answer at every space, so these would be marked wrong. Split only at the blank (shared) |
| Capital nouns, Sie/sie, ß | options may differ only in these (31 items) | typed answers are compared in lower case: `static/js/exercise-renderers.js`, `cloze_typed.py`. Tell the learner about the capital instead of ignoring it |
| Umlauts | written throughout | dictation strips accents (`services/dictation/tokenizer.py`), so *schon* and *schön*, *drucken* and *drücken* count as one word: 12 such pairs in the list. Keep ä ö ü, accept ae oe ue ss as a typing aid, offer the four keys |
| Separable verbs | two blanks, answered in two parts; the verb table joins the parts | a German word processor (spaCy `de_core_news_sm`) that puts *rufe … an* back to *anrufen* before looking a word up, and blanks both parts |
| Word order | `alts` lists every accepted order (314 items) | the drill page already accepts `alts`; the word-ladder sentence puzzle needs the same list |
| Compounds | one topic; the common ones are in the list | look up the last part when the whole word is unknown; it also gives the gender |
| Conjugation sets | sentences, verb table, drills | a page for them (shared, planned with the French pack); today's conjugation page is Japanese only |
| Language id 7 | in the profile | the registry has it as planned; still to do: `dim_languages`, voices and prompts, then active (shared) |

## Building it later

1. **Wiring:** the table above. The parts marked shared are done once for all four European languages.
2. **A1 and A2:** 809 meanings, exercises for 2,217 words, 110 tests with audio.
3. **B1:** 1,463 meanings, exercises for 2,616 words, 75 tests; verb-and-preposition table (about 400).
4. **B2:** 1,741 meanings, exercises for 2,149 words, 90 tests; verb-and-noun pairs and false friends.
5. **Later grammar batches** (69 more in the plan) once learners' errors show which topics need them. 19% corrected is over the 15% the project set for scaling up, so tighten the author's brief on wrong options and word orders first.

Each meaning, exercise set and test is written by one agent and checked by another that has not seen the key, as here.

Space: the database was 383 MB on 30 December, against the free plan's 500 MB quota and the project's own stop line at 480 MB. At about 8 KB a word with its exercises and 33 KB a test all of German needs about 65 MB; A1 and A2 alone about 21 MB. Spanish A1 and A2, the first to be written, is now put at 25 to 40 MB instead of 20 ([[evaluations/spanish-a1-a2-content-2026-12-30]]), so German may need up to twice as much: measure after the first hundred words. French and Italian were planned at about 65 MB each, Spanish at 71, the waiting Chinese HSK exercises at 80. No two of them fit.

## Related Pages
- [[features/new-language-content-packs]] · [[features/new-language-content-packs.tech]]
- [[evaluations/italian-pack-plan-2026-12-27]]
- [[tasklist/new-language-content-packs.tasks]]
