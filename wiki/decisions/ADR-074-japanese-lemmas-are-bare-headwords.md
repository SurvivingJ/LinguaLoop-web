---
title: "ADR-074: Japanese lemmas are bare headwords — no annotations, spaces, numbers or single letters"
status: accepted
date: 2026-12-01
---

# ADR-074: Japanese lemmas are bare headwords — no annotations, spaces, numbers or single letters

> **2026-12-26:** the lemma is no longer shown as stored. Screens show its usual spelling, する for 為る: [[decisions/ADR-092-japanese-usual-spelling-on-screen]]. What is stored did not change.

## Context
A learner saw `引く-他動詞` on a flashcard. The front of a card is `dim_vocabulary.lemma` (read through
`dim_word_senses` in `routes/flashcards.py`; nothing is stored per card), so any junk in a lemma is shown
as-is. Auditing the Japanese vocabulary found four families of lemma that are not headwords:

1. **UniDic annotations** — `引く-他動詞`, `そう-様態`, `オウシュウ-外国`. UniDic labels homographs with a
   `-annotation`. `_orth_lemma` already refused the ASCII loanword form (`ノブ-knob`), but for a kana-only
   surface it prefers a kanji-bearing `lemma`, and the annotation's own kanji (他動詞) satisfied that test.
2. **Space-joined "phrases"** — 90 lemmas such as `為る ます た`, `作る れる ます`. The phrase-detection
   prompt asks the model for an expression; for Japanese it echoed the space-joined lemma list instead.
   `word_resolver` also space-joined multi-token user input. Created in one run on 2026-06-15/16, plus one on
   2026-11-27. Only 2 were real compounds.
3. **Bare numbers and single Latin letters** — 25 entries (`1`, `2026`, `８`, `B`, `T`), 12 with generated
   exercises; `T` (a fragment of `Tシャツ`) reached a learner's flashcards.
4. **English tokenizer debris** — `-` and `narrative**—remain`.

## Decision
1. A Japanese lemma is the bare headword. `_strip_lemma_annotation` removes a UniDic `-annotation` before the
   kana-only/kanji preference runs. Existing entries were cleaned in the database
   (`migrations/ja_spaced_lemma_cleanup.sql`, `ja_oushuu_lemma_rename.sql`,
   `ja_hiku_merge_and_calibration_orphans.sql`, `junk_lemma_cleanup_numbers_letters_en.sql`).
2. Unspaced languages (`NLPMetadata.needs_segmentation`: ja, zh) never get a phrase with whitespace:
   `drop_spaced_phrases` discards it in the pipeline, and `word_resolver` keeps the typed text for multi-token
   input. The database enforces it for Japanese with `chk_ja_lemma_no_spaces`.
3. Bare numbers and single Latin letters are not content words in the Japanese processor
   (`_is_content_lemma`). Acronyms (`AI`) and number-plus-counter (`10年`) are kept.
4. Entries that duplicated a real word were **merged, not renamed**: `uq_vocab_lemma` is `UNIQUE (language_id,
   lemma)` and `uq_sense_def_level` forbids moving senses across vocab rows, so `引く-他動詞` → `引く` was done
   sense by sense (each old sense onto the `引く` sense with the same language, level and rank), moving
   flashcard, knowledge, quiz-result, test, question and calibration references and dropping the duplicate
   exercises and assets. `そう-様態` was a different word (the "looks like" auxiliary) and was deleted, not merged.

## Consequences
- Cards, calibration and exercises can no longer show a UniDic label or a space-joined fragment as a word.
- Japanese phrases are rarer: detection now only keeps unspaced expressions. A genuine compound the model
  returns with spaces is dropped rather than repaired.
- `chk_ja_lemma_no_spaces` makes an insert fail loudly if a new code path joins tokens with spaces.
- A hyphen-annotation check was *not* added: `引く-他動詞`-style lemmas are stopped in code, and a database
  constraint would turn any miss into an insert error. Revisit if one slips through again.
- Cleanup deleted learner data on the junk entries, with the owner's approval: one never-reviewed `T`
  flashcard, its ladder and 2 knowledge rows, and 9 calibration responses anchored on digits (7 unanswered, 2
  correct). Calibration history that only pointed at deleted distractor words was left as is until the later
  orphan-row cleanup.

## Alternatives Considered
- **Strip the suffix only when rendering a card.** Rejected: the same lemma feeds calibration, exercises and
  test linking, so the junk would persist and duplicate real words.
- **Rename the entries in place.** Impossible where the clean lemma already existed (`引く`, `そう`).
- **Repair space-joined phrases by deleting the spaces.** Rejected for all but `生物 多様 性` →
  `生物多様性`: the rest were dictionary-form fragments (`為る ます た`) whose joined text is not a word.
