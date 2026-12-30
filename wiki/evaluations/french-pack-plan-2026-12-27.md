---
title: French content pack — word lists, topics and exercises up to B2
type: evaluation
status: complete
last_updated: 2026-12-27
---

# French content pack — planning round (2026-12-27)

Owner: "Now plan out a complete French pack - ensure you get the word lists for cefr (or whichever French proficiency test is best), build the content and tests up to a B2 level. Don't build it yet, just get word lists and write the topic list and grammar and conjugation exercises".

Files only, in `data/language_packs/fr/`; its README lists them. No database write, no paid API, nothing built into `static/`. **No native speaker has read any of it.** Author and checker were separate AI agents.

## Exam: DELF

DELF (tout public) has one diploma per level, A1 to B2, valid for life, so one pack level matches one exam. Each paper has listening, reading, writing and speaking, 25 marks each; a pass is 50 of 100 with at least 5 in every part. TCF and TEF give one score across all levels that lasts two years: useful for immigration and study files, weaker as a course.

## Word lists

| Level | Words | Meaning already written | New to the pack | Moved from another level |
|---|---|---|---|---|
| A1 | 856 | 551 | 289 | 171 |
| A2 | 1,142 | 466 | 644 | 287 |
| B1 | 2,292 | 417 | 1,821 | 248 |
| B2 | 2,235 | 66 | 2,154 | 5 |
| Total | 6,525 | 1,500 | 4,908 | 711 |

- All 1,617 words of the first French list are kept. 906 keep their level and 711 move, mostly down: that list went by frequency alone, which puts taught-early words such as body parts and food too high.
- No official list is free to use. The reference level descriptions (Beacco and others, Didier) are under copyright; FLELex is non-commercial. Neither was used. For size only: the official books hold 827, 615, 1,334 and 2,742 entries ([Pintard and François 2020](https://aclanthology.org/2020.readi-1.13)).
- **Levels are our own judgement.** One pass by theme; then two raters levelled 6,560 shuffled words without seeing the first answer. They agreed exactly on 69% and within one level on 99.2%. Between A1 and A2 the theme rating stands, since those words are taught as sets; at the other borders word frequency decided (1,564 words). 144 words that the raters put at C1 or above are parked. The 67 or so words added afterwards, mostly from the topic list, have one rating.
- Genders were compared with Lexique 3.83: no mismatch.

## Topics

275 test topics: 50 A1, 60 A2, 75 B1, 90 B2. Each has a category and lens the app already uses, a DELF domain, a text type and five key words. No passage is written.

## Grammar exercises

46 topics, each with a guide and 40 to 42 exercises: 1,863 (A1 401, A2 572, B1 607, B2 283). The plan has 127 batches; 46 are written, one per topic.

- Six checkers solved every exercise with the answers removed. 22 answers differed from the key; in 15 the exercise was at fault, the other 7 were the checker's slip.
- Reading on with the key open they corrected 143 exercises, dropped none, and softened about 75 lines in the guides that were stated as absolutes. As one checker noted, most faults were wrong options that are also good French, which solving blind did not reveal: a low flag count is weak evidence.
- 99.3% of the running words in the exercises are in the word lists. In A1 topics 6.8% are above A1, mostly in the harder third of each set.

## Conjugation exercises

- `verbs.jsonl`: all simple forms of 1,197 verbs, from `scripts/french_conjugator.py`, written for the pack. Compared with Lexique (28,990 forms, 24 differences, all accepted variants, errors in the list or impersonal forms) and verbecc (39,921 forms, 82 differences; `breveter` was corrected, the rest are variants or errors there).
- 414 written sentences in 31 sets, présent (A1) to conditionnel passé, subjonctif passé and reading the passé simple (B2), plus three sets where no tense is named. A checker answered all of them blind: no wrong key; three unnatural sentences and nine wrong options that were also right were replaced, and missing accepted answers were added.
- 28 form drills over the verb table give about 4,500 single-form questions with no further writing.

## Building it later

1. **Wiring:** switch French on in the registry (it has a planned entry, id 6) and add its `dim_languages` row; the drill page still reads Chinese field names ([[tasklist/new-language-content-packs.tasks|TASK-1273]]); a page for the conjugation sets (TASK-1390).
2. **A1 and A2:** 981 meanings, exercises for 1,998 words, 110 tests with audio, noun-gender table.
3. **B1:** 1,875 meanings, exercises for 2,292 words, 75 tests; verb-and-preposition table.
4. **B2:** 2,169 meanings, exercises for 2,235 words, 90 tests; collocations and false friends.
5. **Second and third grammar batches** (81 more in the plan) once learners' errors show which topics need them.

Space: the database is 402 MB against the free plan's 500 MB quota, with the project's own stop line at 480 MB. At today's sizes (about 8 KB a word with its exercises, 33 KB a test) all of French needs about 65 MB, and up to 100 MB if old content files are not cleared as it loads. The Chinese HSK exercise pack still waiting for upload is put at about 80 MB. Both do not fit.

## Related Pages
- [[features/new-language-content-packs]] · [[features/new-language-content-packs.tech]]
- [[evaluations/italian-pack-pilot-2026-11-28]]
- [[tasklist/new-language-content-packs.tasks]]
