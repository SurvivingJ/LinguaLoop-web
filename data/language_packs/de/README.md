# German pack, A1 to B2

Planned on 27 December 2026; combined on 30 December with a second German pack that had been merged first (pull request 159: 3,000 meanings, its own word list and 150 grammar exercises). Follows the Goethe-Zertifikat. Nothing here is in the database; the app serves none of it. No native speaker has read it.

| Folder | What it holds |
|---|---|
| `wordlists/` | `A1.tsv` to `B2.tsv`: the word lists to read or edit (6,982 words). `parked_C1.tsv`: 264 words judged too hard for B2, or vulgar |
| `lexicon/` | the same words in the form the pack tool reads, nouns with gender and plural; `level_evidence` says how each level was settled. 28 rows at C1 are there because they have a meaning. `candidates.tsv` and the `drop` rows (files 13 and 14) come from the second pack: words it had looked at and left out |
| `senses/` | `final.json`: 3,000 meanings (German, short and full; English; example; pronunciation; forms). `write_*` show how they were written and checked |
| `fat_seed/` | two trial exercise documents, *machen* and *Zeit* |
| `topics/` | 275 test topics; no passage is written yet |
| `grammar/` | `plan.json` (59 topics), `guides/`, `reviewed/` (2,433 checked exercises, 150 of them from the second pack). `batches/`, `blind/` and `verdicts/` show how they were checked |
| `conjugation/` | `verbs.jsonl` (every form of 1,319 verbs), `sentences.jsonl` (316 exercises), `plan.json` (which verbs and tenses come at which level) |
| `dictionaries/` | gender and plural of 3,734 nouns, and the verb table |
| `profile.json` | what is special about German and what each part of the app must do with it |

`wordlists/` is written from `lexicon/`; change a level in both or regenerate.

## Checks

```
python scripts/language_pack.py validate-lexicon de
python scripts/language_pack.py validate-dict de noun_gender
python scripts/language_pack.py validate-batch de data/language_packs/de/grammar/reviewed/<slug>-01.jsonl --min-items 38
python scripts/german_conjugator.py --check
python -m pytest --noconftest tests/test_language_pack_script.py tests/test_german_conjugator.py
```

`build de --check` lists all 59 topics as not built. That is on purpose, until the owner says to build.

## German in these files

- **Capitals and ß are part of the answer.** `text.exact_options` in the profile makes the pack tool treat `Sie` and `sie`, `Buch` and `buch`, `ß` and `ss` as different options. Do not compare answers in lower case.
- **Separable verbs** are written `an+rufen` for `german_conjugator.py`, because `übersetzen` and `umfahren` exist with and without a separable prefix. The word list has `anrufen` with `separable_prefix: an`. A sentence item has two blanks and an answer in two parts: `stehe | auf`.
- **Word order:** `alts` lists the other correct orders of an order item. The first tile starts in lower case unless it is a noun, a name or formal Sie.
- `verbs.jsonl` lists persons in the order ich, du, er, wir, ihr, sie; `-` means the form does not exist. Auxiliary `both` means haben or sein depending on use (ich bin gefahren, ich habe das Auto gefahren).
- `sentences.jsonl`: `tense_shown: false` marks the mixed sets, where the learner works out the tense. `accept` holds other correct answers. `form_drills` in `plan.json` name verbs and a tense; their answers come from `verbs.jsonl`.
- Eight sentences appear in two topics each; `build` keeps the first.

## Meanings

| Level | Words | With a meaning | Still to write |
|---|---|---|---|
| A1 | 930 | 681 | 249 |
| A2 | 1,287 | 727 | 560 |
| B1 | 2,616 | 1,153 | 1,463 |
| B2 | 2,149 | 408 | 1,741 |
| Total | 6,982 | 2,969 | 4,013 |

`sense-batches de` cuts the words that are left into the next batches. The other 31 of the 3,000 meanings: 28 belong to words kept at C1, and 3 are a second text for a word that has one (*dürfen* and *mögen* filed as `auxiliary`, and *erster* beside *erste*), so skip one of each pair when loading.

To look at again before loading, because the meaning written is not the one the level rests on or is too thin:

- another meaning than the word list has: *Leiter* (leader; the list means ladder), *Stock* (stick; storey), *verlaufen* (proceed; get lost), *eingehen* (arrive; respond to), *berufen* (appoint; cite), *dran* (someone's turn; on it).
- wrong or incomplete English: *zurecht* ("cope" is *zurechtkommen*), *zustande* (only with *kommen* or *bringen*), *hierbei* ("hereby" is *hiermit*), *desto* ("the" alone), *Hamburger* (the food is missing), *Springer* (say it is the chess piece), *Bord*, *wonach*.

## How the two packs were put together

- **Levels:** this pack's levels stand. The second list had been rated once, and gave 1,349 of the 2,946 shared words the same level.
- **New words:** 487 words of the second list that this one lacked were rated again without sight of their level; where the two ratings differed by one, word frequency decided. 469 are in the lists, 18 are kept at C1, six of those because they are vulgar. 11 more were rated C1 and had no meaning, so they are only in `parked_C1.tsv`.
- **Part of speech:** 35 words took the label their meaning was written with (*ja* as adverb, *tatsächlich* as adverb).
- **Cross-check:** both packs had written gender, plural and verb forms on their own. Of 1,424 nouns and 436 verbs in both, 35 differ, all accepted variants or, for *Leiter*, two different words.
- **Grammar:** the second pack's present-tense exercises are `present-tense-forms-02`; its two other topics stand on their own. Its plan of 39 topics is replaced by this one, which covers them, and its profile by this one, which took over the pronunciation rules (the 3,000 pronunciations follow them) and two exercise types.

## Sources and licences

No German word list by level that we found may be used in a paid app. The Goethe B1 list is copyright of the Goethe-Institut and ÖSD, the telc B2 book is protected, and DAFlex and GerVLPro state no licence. None was copied or used to set a level.

- The word lists, topics, exercises and verb forms were written for this pack.
- `zipf` values come from [wordfreq](https://github.com/rspeer/wordfreq) 3.1 by Robyn Speer; its data is CC BY-SA 4.0. If the app shows or ships these numbers, credit wordfreq.
- [german-nouns](https://pypi.org/project/german-nouns/) and the npm packages [german-words-dict](https://www.npmjs.com/package/german-words-dict) and [german-verbs-dict](https://www.npmjs.com/package/german-verbs-dict) (all CC BY-SA 4.0) were used only to check genders, plurals and verb forms. None of their data is stored here.
