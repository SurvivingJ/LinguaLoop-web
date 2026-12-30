---
title: Korean content pack — word lists, topics and exercises up to B2
type: evaluation
status: complete
last_updated: 2026-12-27
---

# Korean content pack — planning round (2026-12-27)

Owner: "Then build plans for German, Spanish, Korean", the same scope as French ("get word lists and write the topic list and grammar and conjugation exercises", "Don't build it yet").

Files only, in `data/language_packs/ko/`; its README lists them. No database write, no paid API, nothing built into `static/`. **No native speaker has read any of it.** Author and checkers were separate AI agents.

## Exam: TOPIK

TOPIK is the Korean government's own exam, and the one Korean universities and visa rules refer to. The exam office's [table of 28 December 2023](https://www.topik.com.tw/upload/newsDoc/202401081118175oVO.pdf) sets its six levels against the CEFR: 1 = A1, 2 = A2, 3 = B1, 4 = B2, 5 = C1, 6 = C2. So one pack level is one TOPIK level.

- **Two papers.** TOPIK I covers levels 1 and 2 (listening, reading). TOPIK II covers 3 to 6 (listening, writing, reading). One paper gives one of its levels by score: 80 and 140 of 200; 120, 150, 190 and 230 of 300. The computer version has its own scores.
- **No grammar section.** Grammar is tested inside reading and writing, so the drills serve those parts. Speaking is a separate exam, held only in Korea.
- **A reform is coming.** In September 2026 the ministry announced a framework for June 2027, a pilot in 2028 and a new exam in 2029. Nothing published changes the levels. Check again before writing mock papers; words and grammar are safe.

## Word lists

| Level | Words | Official size | From Chinese characters |
|---|---|---|---|
| A1 | 735 | 735 | 286 |
| A2 | 1,100 | 1,100 | 535 |
| B1 | 1,655 | 1,655 | 893 |
| B2 | 2,200 | 2,200 | 1,559 |
| Total | 5,690 | 5,690 | 3,273 |

- **Base:** the 2003 learner list of the National Institute of Korean Language, free for commercial use with credit. Rare, dated and duplicate entries were left out and modern words added (앱, 배달, 층간 소음). 4,185 words come from it, 1,505 do not.
- **Sizes** are those the 2017 national curriculum publishes for each level. Its lists may not be used commercially and were not.
- **Levels are our own judgement.** The author rated each word; four raters then levelled the shuffled words without seeing that. They agreed exactly on 49% and within one level on 97%. The first pass was about half a level too hard; the bands of the 2003 list and word frequency settled the differences.
- 688 words are parked for a later C1 list. 34 words were added after the second rating and have one rating only.
- A last reader went through all 5,690 rows: 42 corrections, 39 taken.

## Topics

275 test topics: 50 A1, 60 A2, 75 B1, 90 B2, written for Korea. Each has a category and lens the app already uses, a domain, a text type and five key words. Every key word is in the word lists; 169 of the 1,375 sit one level above their topic. No passage is written.

## Hangul course

21 short lessons with 173 exercises: letters (8 lessons), sounds that change where syllables meet (국물 is said 궁물), typing, the two number systems and word spacing. The other packs have nothing like it. A learner cannot start A1 without the first lessons.

## Grammar exercises

55 topics, each with a guide: 2,204 exercises (A1 521, A2 602, B1 641, B2 440). The plan has 119 batches; 55 are written, one per topic.

- Seven checkers solved every exercise with the answers removed. 32 answers were questioned; 26 times the exercise was at fault. In three topics (comparison, concession, describing-nouns) a file mix-up showed the key before the answers were saved, so those three are less strictly blind.
- Reading on with the key open they corrected 510 exercises (23%), dropped none, and changed 98 lines in the guides. Most changes added a correct word order the key had missed or replaced a wrong option that no learner would write.
- The 494 exercises whose sentence, options or accepted orders had changed were then solved blind again by two more agents: one answer differed (the checker's slip) and seven small changes followed.
- 99% of the running words are in the word lists. In A1 topics 8% are above A1.

## Conjugation exercises

- `verbs.jsonl`: up to 29 forms of 1,479 verbs and adjectives from `scripts/korean_conjugator.py`, written for the pack. The forms were compared with the Kiwi analyser; every difference is a shortened form (놔요 for 놓아요) or a form Kiwi builds wrongly (드시세요 for 드세요).
- 408 written sentences in 34 sets, from 가요 (A1) to the plain written style of a TOPIK essay (B2). A checker answered all of them blind: none questioned, 36 changed.
- 34 form drills over the verb table give about 920 single-form questions with no further writing.

## What Korean needs from the code

| Need | Today | Change |
|---|---|---|
| Register the language | `services/language_registry.py` knows two scripts, `cjk` and `latin` | a third, `hangul`: spaced like Latin, needs its own font and keyboard help |
| Fonts | the page fonts have no Hangul, so each phone shows its own | add Noto Sans KR and Noto Serif KR; load them for Korean only |
| Finding words in a text | `services/vocabulary/processors` has Chinese, English, Japanese | a Korean processor on Kiwi: split particles and endings off, look up the dictionary form |
| Text checks | the script tests in `services/question_audit.py` and `services/vocabulary/lexicon.py` miss Hangul; `services/shadowing.py` counts Korean with Chinese and Japanese | give each a Hangul branch |
| Spaces inside words | Chinese and Japanese drop phrases with spaces | keep them: Korean has them (층간 소음) |
| Typed answers | `static/js/exercise-renderers.js` compares the raw text | normalise to NFC, forgive a missing space and point it out |
| Typed drill answers | `typedToOption` in `static/js/grammar/check.js` splits a typed answer at every space; 85 right options hold one (`온 지`) | compare the whole answer first, as German needs too |
| Tiles | tiles are joined with spaces, which suits whole groups (저는, 학교에) | nothing for reviewed drills; the word-order exercise must accept every order with the verb last |
| Grammar drill page | reads Chinese field names | [[tasklist/new-language-content-packs.tasks|TASK-1273]], shared with every pack |
| Conjugation page | none | the page the French and Italian packs need; here the learner picks a form, not a person |
| Hangul course page | none | new: lesson text, options, sound, a letter-tile builder |
| Counters and particles | trainers exist for Japanese | reuse with `dictionaries/counters_01.jsonl` and the particle topics |
| Seals and root garden | accept Chinese characters only | take a Hangul syllable, or show the character a word is built from |

Korean is planned as language id 8 (4 Italian, 5 Spanish, 6 French, 7 German).

## Building it later

1. **Wiring:** the table above, plus prompts and capability rows. This is more code than any other pack.
2. **Hangul course, A1 and A2:** 1,835 meanings, their exercises, 110 tests with audio, recordings for the Hangul lessons.
3. **B1:** 1,655 meanings and their exercises, 75 tests; word pairs (사진을 찍다) and passive and causative pairs.
4. **B2:** 2,200 meanings and their exercises, 90 tests; word families by Chinese character; essay practice.
5. **Later grammar batches** (64 more in the plan) once learners' errors show which topics need them.

Space: the database is 382 MB; the project stops at 480 and the free plan ends at 500. At today's sizes (about 8 KB a word with its exercises, 33 KB a test) all of Korean needs about 54 MB, and A1 with A2 about 18 MB. French and Italian need about 65 MB each and the waiting Chinese HSK exercises about 80 MB. Any one fits; no two do.

## Related Pages
- [[features/new-language-content-packs]] · [[features/new-language-content-packs.tech]]
- [[evaluations/italian-pack-plan-2026-12-27]]
- [[features/language-registry]]
- [[tasklist/new-language-content-packs.tasks]]
