---
title: "Scripts: Reading aids and Chinese text repair"
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts: Reading aids and Chinese text repair

Pinyin, furigana and pitch for tests, and the tools for fixing Chinese word splitting in stored tests.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `batch_generate_pinyin.py`

Fills pinyin for Chinese tests that lack it (none did on 2026-12-22). `--resolve-polyphones` asks a model about ambiguous characters.

- **Writes:** `tests.pinyin_payload`
- **Cost:** LLM only with `--resolve-polyphones`
- **Options:** `[--apply] [--dry-run] [--limit LIMIT] [--resolve-polyphones]`

```bash
python scripts/batch_generate_pinyin.py --apply
```

## `batch_generate_furigana.py`

Fills furigana for Japanese tests that lack it (none did on 2026-12-22). `--force` rebuilds.

- **Writes:** `tests.furigana_payload`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--limit LIMIT] [--force]`

```bash
python scripts/batch_generate_furigana.py --apply
```

## `batch_generate_pitch_accent.py`

Fills pitch accent for Japanese tests that lack it (none did on 2026-12-22).

- **Writes:** `tests.pitch_payload`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] [--limit LIMIT]`

```bash
python scripts/batch_generate_pitch_accent.py --apply
```

## `build_zh_pos_overrides.py`

Rebuilds the list of corrected Chinese parts of speech from the dictionary's trusted labels.

- **Writes:** `data/lexicon/zh_pos_overrides.tsv` (written unless `--dry-run`)
- **Cost:** None
- **Options:** `[--dry-run]`

```bash
python scripts/build_zh_pos_overrides.py --dry-run
```

## `retire_zh_fake_words.py`

Run after adding a non-word to `data/lexicon/zh_split_words.txt`, or after changing the grammar-phrase rule (`zh_segmenter.is_grammar_phrase`: 时会, 每一件): takes such words out of stored tests, questions, exercises and placement. Writes a backup first; `--restore` undoes it. `--words` limits the run to the words you just added; without it the run also cleans older words of the list from newer tests. `--list` prints every word with its tests and exercises. Words a learner uploaded or watches are left alone. To keep a word, add it to `data/lexicon/zh_extra_words.txt`.

- **Writes:** `tests`, `test_sentences`, `questions`, exercises, `calibration_anchor_blocklist`
- **Cost:** None
- **Options:** `[--words A,B] [--list] [--apply] [--dry-run] [--restore BACKUP]`

```bash
python scripts/retire_zh_fake_words.py
```

## `regroup_pinyin_fake_words.py`

Follow-up to the above: regroups the tone-game characters of retired words. Readings stay as stored.

- **Writes:** `tests.pinyin_payload`
- **Cost:** None
- **Options:** `[--apply] [--dry-run]`

```bash
python scripts/regroup_pinyin_fake_words.py
```

## `split_unlinked_zh_tokens.py`

Splits unclickable compounds in stored word maps into words we do have. Then run `build_test_sentences.py --resegment --apply`.

- **Writes:** `tests`
- **Cost:** None
- **Options:** `[--apply] [--dry-run]`

```bash
python scripts/split_unlinked_zh_tokens.py
```

## `fix_cjk_transcript_spaces.py`

Removes stray spaces from one Chinese passage and rebuilds everything derived from it.

- **Writes:** `tests`
- **Cost:** None
- **Options:** `[--apply] [--dry-run] slug`

```bash
python scripts/fix_cjk_transcript_spaces.py SLUG
```
