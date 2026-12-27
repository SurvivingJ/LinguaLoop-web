# Old exercise content versions removed on 27 December 2026

`old_versions_2026-12-27.zip` holds 11,013 files that were in the private Storage bucket `exercise-content` and that no `exercises` row pointed
at: the versions that later edits replaced (traditional-script copies, audio links, answer choices, translation language, a few sentences). The
owner asked for this copy before they were deleted.

Paths inside the zip are the bucket paths, `{zh|ja|en}/{sense_id}.v{version}.json`, each in the ADR-049 format. Every exercise in them also
exists in a newer version. To get old wording back, read the file, copy the content you want, and write it as a new version with
`store.write_sense`; do not upload an old file over a current one.

The zip uses LZMA compression: `python -m zipfile -e old_versions_2026-12-27.zip out/`, or 7-Zip. Some built-in unzip tools cannot open it.
