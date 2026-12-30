# What the app needs before Spanish works

Nothing here is done. The full list, with file names and checks for each step, was written for Italian:
[`../../it/wiring/tasks.md`](../../it/wiring/tasks.md). Spanish needs the same steps, without the Italian choice
between *avere* and *essere*. This page says which of them the A1 and A2 content depends on, and what differs.
`services/language_registry.py` already has Spanish (id 5, planned), which covers the maps of codes, names and flags.

## Before anything is loaded

| | Step | Italian list |
|---|---|---|
| 1 | Review `pending_language.sql`, move it to `migrations/`, apply it. It adds the inactive language row, five exercise types and 22 capability rows. It was run twice on an empty local PostgreSQL 16 with stand-in tables, not on the real database. The two voices are from memory: check them against the Azure list | 1 |
| 2 | Take its `prompt_templates` rows for the word meanings and the word finder; the test upload uses them for words the pack does not hold | 9 |
| 3 | A Spanish word processor (`services/vocabulary/processors/`, `_PROCESSOR_CLASSES`, `_NLP_METADATA`) with a spaCy Spanish model in `requirements.txt`. The test upload stops without it. Pronouns joined to a verb (*dímelo*, *levantarse*) have to be cut off first; *al* and *del* are never vocabulary | 3 |

Step 1 is enough for the meanings and the exercise content. The tests need 2 and 3.

## Before learners see it

| | Step | Italian list |
|---|---|---|
| 4 | Spanish rows in `_CAPABILITY_SPEC` and a validation profile (`services/vocabulary_ladder/config.py`), and a Spanish `LanguageProcessor` for exercises | 11, 13 |
| 5 | The judge prompts in Spanish, for the check that comes before exercises are shown | 10 |
| 6 | Typed answers: accents count (*esta* / *está*), but say so in the correction. Sentence tiles split at spaces | 12 |
| 7 | `preposition_selection`: the pack holds 179 of these questions. The generator is not needed, a renderer and a judge are | 26 |
| 8 | `article_match` can use `dictionaries/noun_gender_01.jsonl` (1,021 nouns), `conjugation_form` the verb table | 15, 16, 22, 24 |
| 9 | Level scale for Spanish in `services/tier_classifier.py`; until then the default scale applies | 30 |
| 10 | The grammar page reads Chinese field names (TASK-1273). The 2,160 grammar and 400 conjugation exercises wait for it | 29 |
| 11 | Study plan templates, placement, the language's name on the choice page (`lang_select.name_es`), then `is_active = true` and the status in the registry | 32 to 34 |

## Can wait

False friends, prepositions a verb takes, fixed pairs of words (the two collocation types stay off), word families,
translation exercises. No content was written for these.
