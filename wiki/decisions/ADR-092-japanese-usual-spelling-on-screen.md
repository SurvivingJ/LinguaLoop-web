---
title: "ADR-092: Japanese words are shown in their usual spelling; the stored headword stays"
status: accepted
date: 2026-12-26
---

# ADR-092: Japanese words are shown in their usual spelling; the stored headword stays

## Context
`dim_vocabulary.lemma` is a word's identity. For Japanese it is UniDic's kanji headword, also when the text
had kana, because kana alone cannot tell homophones apart (`_orth_lemma` in
`services/vocabulary/processors/japanese.py`, [[decisions/ADR-074-japanese-lemmas-are-bare-headwords]]). Every
screen showed that headword, so learners met 為る, 有る and 迚も for する, ある and とても.

## Decision
1. The stored lemma does not change. Every place that shows a lemma passes it through
   `services/vocabulary/usual_spelling.py` `shown(lemma, language_id)`; exercises go through
   `show_in_exercises`, which also drops the kanji/reading items of a word not written in that kanji.
2. The table is data, `data/lexicon/ja_usual_spelling.tsv`, built by `scripts/build_ja_usual_spelling.py` from
   JMdict and wordfreq. A headword is shown in kana when JMdict marks its first meaning "usually written using
   kana alone" and the kana is at least as frequent as the kanji; or in the same word's fuller spelling
   (見付ける as 見つける) when that is ten times as frequent. One kana form goes to one dictionary entry, the
   others keep their kanji (要る stays 要る beside 居る as いる).
3. An answer in either spelling is right: the new-word drill, typed blanks and translation targets.
4. The word check shows the usual spelling when it asks the meaning. Its reading question keeps the kanji.
   Words shown in kana get no reading question at all: `dim_vocabulary.usually_kana` marks them,
   and every word whose headword is kana (テレビ)
   (`migrations/vocab_usually_kana.sql`, applied 2026-12-27; owner's choice of a field over a list in the function). New words get
   it from `usual_spelling.vocab_fields`.

On 2026-12-26 the table has 5,490 headwords; 279 are in our vocabulary (232 shown in kana, 47 in another
kanji spelling). All 279 were read; two were wrong because our stored reading is wrong (略, 熟す) and are left out.

## Consequences
- Matching, links and stored rows are untouched; the rule can be changed by rebuilding one file.
- New code that shows a Japanese lemma must call `shown`. Stored exercise text that names the headword inside
  a sentence or an explanation is not rewritten.
- About 49 words exist twice, as a kanji entry and a kana entry (為る and する). They now look alike; merging them
  is separate work.
- 伯母さん is shown as おばさん and loses the elder/younger difference its kanji carries.

## Alternatives Considered
- **Rename the lemmas.** Impossible for the words that also have a kana entry (`UNIQUE (language_id, lemma)`),
  and the next text would create 為る again.
- **Trust JMdict's tag alone.** It marks words that are mostly written in kanji today; the frequency check is
  what keeps those.
- **A hand list.** The three reported words were three of 279.
