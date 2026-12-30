---
title: "Scripts: Drills and new languages"
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts: Drills and new languages

Grammar, particle and idiom content kept as files in the repo, and what is needed to add a study language. Nothing here touches the database. The swarm scripts use the Claude Code login, not a paid API.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `grammar_drills.py`

Checks, compares and builds the Chinese grammar drills: `validate`, `validate-guide`, `strip`, `compare`, `build`, `stats`, `clean`.

- **Writes:** `static/data/` with `build`
- **Cost:** None
- **Options:** `{validate,validate-guide,strip,compare,build,stats,clean} ...`

```bash
python scripts/grammar_drills.py stats
```

## `grammar_drills_swarm.py`

Writes and blind-reviews Chinese grammar items: `plan`, `check-words`, `build-words`, `run`.

- **Writes:** `data/grammar_drills/`
- **Cost:** Claude subscription
- **Options:** `{plan,check-words,build-words,run} ...`

```bash
python scripts/grammar_drills_swarm.py plan
```

## `grammar_drill_catalog.py`

The list of Japanese grammar skills; edit it here, then write the catalog.

- **Writes:** `data/particle_drill/ja-grammar/catalog.json`
- **Cost:** None
- **Options:** `[--apply]`

```bash
python scripts/grammar_drill_catalog.py --apply
```

## `grammar_drill_validate.py`

Checks the Japanese grammar content.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--summary] [--expand PACK_FILE] [--root ROOT] [paths ...]`

```bash
python scripts/grammar_drill_validate.py --summary
```

## `particle_drill_catalog.py`

The list of Japanese particle skills; edit it here, then write the catalog.

- **Writes:** `data/particle_drill/ja/catalog.json`
- **Cost:** None
- **Options:** `[--apply]`

```bash
python scripts/particle_drill_catalog.py --apply
```

## `particle_drill_swarm.py`

Writes and reviews particle content; `plan --topup` lists only what is under target.

- **Writes:** `data/particle_drill/`
- **Cost:** Claude subscription
- **Options:** `{plan,run} ...`

```bash
python scripts/particle_drill_swarm.py plan
```

## `particle_drill_validate.py`

Checks the particle content. Exits 1 on any error.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--summary] [--expand PACK_FILE] [--root ROOT] [paths ...]`

```bash
python scripts/particle_drill_validate.py --summary
```

## `particle_drill_kanji.py`

Rewrites compound particles written in kana (にたいして) as kanji with furigana. Run on new content, before the build.

- **Writes:** `data/particle_drill/`
- **Cost:** None
- **Options:** `[--apply] [--root ROOT]`

```bash
python scripts/particle_drill_kanji.py
```

## `particle_drill_build.py`

Last step: checks everything and writes the manifest the app reads.

- **Writes:** `data/particle_drill/ja/manifest.json`
- **Cost:** None
- **Options:** `[--apply] [--root ROOT]`

```bash
python scripts/particle_drill_build.py --apply
```

## `idiom_trainer.py`

Checks and builds the idiom trainer: `validate`, `stats`, `build`.

- **Writes:** `static/data/idioms/`
- **Cost:** None
- **Options:** `{validate,build,stats} ...`

```bash
python scripts/idiom_trainer.py build --check
```

## `idiom_trainer_swarm.py`

Writes and reviews idiom lists and cards.

- **Writes:** `data/idioms/`
- **Cost:** Claude subscription
- **Options:** `{plan,run} ...`

```bash
python scripts/idiom_trainer_swarm.py plan
```

## `german_conjugator.py`

Gives every simple form of a German verb by rule, with its participle, haben or sein, and the place of a separable prefix (write `an+rufen`, `"sich freuen"`). The German pack's verb table comes from it. `--check` recomputes the stored table and checks the shape of the conjugation sentences; exits 1 on a difference.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--check | verb ...]`

```bash
python scripts/german_conjugator.py --check
```

## `italian_conjugator.py`

Gives every simple form of an Italian verb by rule. The Italian pack's verb table comes from it. `--check` recomputes the stored table and checks the shape of the conjugation sentences; exits 1 on a difference.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--check | verb ...]`

```bash
python scripts/italian_conjugator.py --check
```

## `korean_conjugator.py`

Gives 29 forms of a Korean verb or adjective by rule. The Korean pack's verb table comes from it. `--check` recomputes the stored table and checks the conjugation sentences and the plan; exits 1 on a difference.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--check | word ... [--pos verb|adjective ...] [--form FORM]]`

```bash
python scripts/korean_conjugator.py --check
```

## `language_pack.py`

The checking half of the new-language-swarm skill: start, check, merge and build a language's content pack. `lexicon-candidates` needs `wordfreq`, and uses `simplemma` if it is installed.

- **Writes:** `data/language_packs/<lang>/`
- **Cost:** None
- **Options:** `{init,validate-profile,lexicon-candidates,validate-lexicon,validate-senses,merge-senses,sense-batches,fatseed-worklist,validate-dict,validate-plan,validate-guide,validate-batch,strip,compare,validate-fatseed,build,status} ...`

```bash
python scripts/language_pack.py status it
```

## `french_conjugator.py`

Gives every simple form of a French verb by rule. The French pack's verb table comes from it. `--check` recomputes the stored table and checks the shape of the conjugation sentences; exits 1 on a difference.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--check | verb ...]`

```bash
python scripts/french_conjugator.py --check
```

## `check_language.py`

Lists what a language still needs before it can go live. Exits 1 if a required item is missing, which is expected for a planned language.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[code]`

```bash
python scripts/check_language.py it
```

## `build_language_registry_js.py`

Rewrites the browser's copy of the language list. Run after editing `services/language_registry.py`.

- **Writes:** `static/js/language-registry.js`
- **Cost:** None
- **Options:** `[--check]`

```bash
python scripts/build_language_registry_js.py --check
```

## `spanish_conjugator.py`

Gives every simple form of a Spanish verb by rule, and joins pronouns to an order, gerund or infinitive with the right accent. The Spanish pack's verb table comes from it. `--check` recomputes the stored table and checks the shape of the conjugation sentences; exits 1 on a difference.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--check | verb ...]`

```bash
python scripts/spanish_conjugator.py --check
```
