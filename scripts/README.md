# Scripts

What each script does, when to use it and how to run it: [`wiki/scripts/index.md`](../wiki/scripts/index.md).

- Scripts use the **live** database.
- A bare run is a dry run and `--apply` writes. The generation runners are the main exception: they write unless you pass `--dry-run`.
- `python scripts/<name>.py --help` lists the options.
- This folder is not deployed, so the app must not import from it.
- A new script needs an entry in the wiki; `tests/test_scripts_documented.py` checks.
