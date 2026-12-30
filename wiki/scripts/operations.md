---
title: "Scripts: Operations and site assets"
type: overview
status: complete
last_updated: 2026-12-22
---

# Scripts: Operations and site assets

Housekeeping, the test account, and generated site files.

Rules that apply to every script (dry runs, language codes, settings) are in [[scripts/index]]. For what an option does, run the script with `--help`.

## `archive_llm_calls.py`

Moves old rows of the model-call log to Storage. The app does this weekly by itself; use the script for a different cutoff. Rows go only with `--apply --delete`, after the upload has been verified.

- **Writes:** Storage; deletes from `llm_calls`
- **Cost:** None
- **Options:** `[--before BEFORE] [--apply] [--delete]`

```bash
python scripts/archive_llm_calls.py --before 2026-12-01
```

## `mint_test_token.py`

Prints a login token for the test account. Treat the output as a password.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--json]`

```bash
python scripts/mint_test_token.py
```

## `reset_test_user.py`

Deletes the test account's activity, keeping its set-up. Refuses if `TEST_USER_ID` does not match.

- **Writes:** Deletes the test user's rows
- **Cost:** None
- **Options:** `[--apply] [--dry-run]`

```bash
python scripts/reset_test_user.py
```

## `build_theme_tokens.py`

Writes the theme colours into the stylesheet and checks contrast.

- **Writes:** `static/css/styles.css`
- **Cost:** None
- **Options:** `[--check]`

```bash
python scripts/build_theme_tokens.py --check
```

## `check_contrast.py`

Measures every text/background and control/page colour pair the shared components use, in every theme. Run after changing a `.ld-*` colour; a test runs it.

- **Writes:** Nothing
- **Cost:** None
- **Options:** `[--table]`

```bash
python scripts/check_contrast.py
```

## `build_app_icons.py`

Draws the install icons. Needs Pillow and a Shippori Mincho Bold font file; neither is in the repo.

- **Writes:** `static/icons/`
- **Cost:** None
- **Options:** `font [out]`

```bash
python scripts/build_app_icons.py ShipporiMincho-Bold.ttf
```

## `provider_arg.py`

Shared `--provider` option (OpenRouter, Claude subscription, Ollama). Not run by itself.


## `_common.py`

Shared start-up: settings, logging, database client, paging past the 1,000-row limit, and the `--apply` / `--dry-run` options. Start new scripts from it.

