"""Photo batches as files: the folder Claude works through on the desktop, and
the results that come back from it.

Going out, a batch is a zip of one folder::

    library-books-2027-01-01-3f2a91c4/
      CLAUDE.md       what to do (batch_kit/book.md or dvd.md + common.md)
      batch.json      batch id, kind and photo list
      photos/001.jpg  the photos, numbered in the order they were added
      covers/         empty; Claude saves cover images here
      finish.py       checks results.json and packs results.zip

Coming back, James uploads ``results.zip`` (or a bare ``results.json`` when no
cover images were saved). Nothing in it is trusted: entries go through the same
validation as API proposals, covers are re-encoded, and no file is ever
extracted to disk.
"""

import io
import json
import os
import posixpath
import tempfile
import zipfile

KIT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "batch_kit")
KIND_WORDS = {"book": "books", "dvd": "DVDs"}

MAX_ITEMS = 5000
MAX_RESULTS_BYTES = 10 * 1024 * 1024
MAX_COVER_BYTES = 8 * 1024 * 1024


class ValidationError(ValueError):
    """A problem with what was sent, worded for the person who sent it."""


def photo_name(photo):
    return f"{photo['seq']:03d}.jpg"


# -- going out ----------------------------------------------------------------


def _kit_file(name):
    with open(os.path.join(KIT_DIR, name), encoding="utf-8") as fh:
        return fh.read()


def build_folder(batch, photos, photos_dir):
    """-> (folder name, open temporary file holding the zip)."""
    name = (f"library-{KIND_WORDS[batch['kind']].lower()}-"
            f"{batch['created_at'][:10]}-{batch['id'][:8]}")
    brief = (_kit_file(f"{batch['kind']}.md") + "\n"
             + _kit_file("common.md")).replace("{{BATCH_ID}}", batch["id"])
    listed = []
    out = tempfile.TemporaryFile()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for photo in photos:
            path = os.path.join(
                photos_dir, os.path.basename(photo["stored_filename"]))
            if not os.path.isfile(path):
                continue
            # JPEGs don't compress further.
            archive.write(path, f"{name}/photos/{photo_name(photo)}",
                          zipfile.ZIP_STORED)
            listed.append({"file": photo_name(photo),
                           "width": photo["width"], "height": photo["height"]})
        archive.writestr(f"{name}/CLAUDE.md", brief)
        archive.writestr(f"{name}/finish.py", _kit_file("finish.py"))
        archive.writestr(f"{name}/covers/", "")
        archive.writestr(f"{name}/batch.json", json.dumps({
            "batch_id": batch["id"], "kind": batch["kind"],
            "location": batch["location"], "photos": listed}, indent=2))
    out.seek(0)
    return name, out


# -- coming back --------------------------------------------------------------


def _open_results(raw):
    """-> (parsed results.json, function reading a cover file by name)."""
    archive, folder = None, ""
    if raw[:2] == b"PK":
        try:
            archive = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile:
            raise ValidationError("That zip file is damaged")
        # A Mac adds __MACOSX copies, and someone may zip the whole folder.
        names = [n for n in archive.namelist()
                 if posixpath.basename(n) == "results.json"
                 and not n.startswith("__MACOSX/")]
        if not names:
            raise ValidationError("There is no results.json in that zip")
        name = min(names, key=lambda n: n.count("/"))
        folder = posixpath.dirname(name)
        text = _read_member(archive, name, MAX_RESULTS_BYTES)
        if text is None:
            raise ValidationError("results.json is too large or damaged")
    else:
        text = raw[:MAX_RESULTS_BYTES + 1]
        if len(text) > MAX_RESULTS_BYTES:
            raise ValidationError("results.json is too large")
    try:
        data = json.loads(text.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        raise ValidationError("Choose results.zip, or results.json — "
                              "that file isn't readable as either")

    def read_cover(cover_file):
        if archive is None:
            return None
        wanted = posixpath.join(
            folder, posixpath.normpath(cover_file.replace("\\", "/")))
        return _read_member(archive, wanted, MAX_COVER_BYTES)

    return data, read_cover


def _read_member(archive, name, limit):
    """Bytes of one zip member, or None if missing, damaged or over limit."""
    try:
        with archive.open(name) as fh:
            data = fh.read(limit + 1)
    except (KeyError, RuntimeError, NotImplementedError, OSError,
            zipfile.BadZipFile, zipfile.zlib.error):
        return None
    return data if len(data) <= limit else None


def read_results(raw, batch, photos, validate, make_cover):
    """Parse what came back from the desktop.

    Returns {"photos": {photo_id: {"proposals", "note"}}, "problems": [...],
    "photos_without_results": [names]}. One bad entry never blocks the rest: it
    is left out (or loses only its bad ISBN, barcode or cover) and named in
    ``problems``. Only photos the results account for are included, so the
    others stay waiting. ``validate`` and ``make_cover`` are app.py's.
    """
    data, read_cover = _open_results(raw)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValidationError("results.json has no list of items")
    if data.get("batch_id") != batch["id"]:
        raise ValidationError("Those results are for a different batch")
    if len(data["items"]) > MAX_ITEMS:
        raise ValidationError("results.json has too many items")

    by_name = {photo_name(p): p for p in photos}
    found, notes, problems = {}, {}, []

    def photo_for(name):
        return by_name.get(posixpath.basename(str(name or "")))

    for number, entry in enumerate(data["items"], 1):
        if not isinstance(entry, dict):
            problems.append(f"Item {number}: not an object, left out")
            continue
        entry = dict(entry)
        label = str(entry.get("title") or f"Item {number}")[:80]
        photo = photo_for(entry.pop("photo", None))
        if photo is None:
            problems.append(f"{label}: its photo isn't in this batch, left out")
            continue
        also_in = entry.pop("also_in", None)
        cover_file = entry.pop("cover_file", None)
        for alias in ("author", "director"):
            value = entry.pop(alias, None)
            if value and not entry.get("creator"):
                entry["creator"] = value
        entry.setdefault("kind", "book" if batch["kind"] == "book" else "movie")

        cover_data = ""
        if cover_file:
            image = read_cover(str(cover_file))
            cover_data = make_cover(image) if image else ""
            if not cover_data:
                problems.append(f"{label}: couldn't read its cover image")
        proposal, dropped = _validate_dropping(
            entry, photo, batch["kind"], cover_data, validate)
        problems.extend(f"{label}: {problem}" for problem in dropped)
        if proposal is None:
            continue
        found.setdefault(photo["id"], []).append(proposal)
        for other in also_in if isinstance(also_in, list) else []:
            other = photo_for(other)
            if other and other["id"] != photo["id"]:
                notes.setdefault(other["id"], []).append(
                    f"Also shows {label} (photo {photo['seq']})")

    photo_notes = data.get("photo_notes")
    for name, note in (photo_notes.items()
                       if isinstance(photo_notes, dict) else ()):
        photo = photo_for(name)
        if photo and isinstance(note, str) and note.strip():
            notes.setdefault(photo["id"], []).append(note.strip()[:2000])

    accounted = set(found) | set(notes)
    if not accounted:
        raise ValidationError(problems[0] if problems
                              else "results.json has no items in it")
    return {
        "photos": {photo_id: {"proposals": found.get(photo_id, []),
                              "note": "\n".join(notes.get(photo_id, []))}
                   for photo_id in accounted},
        "problems": problems,
        "photos_without_results": [
            photo_name(p) for p in photos
            if p["id"] not in accounted and p["status"] == "pending"],
    }


def _validate_dropping(entry, photo, batch_kind, cover_data, validate):
    """Validate an entry. If it fails only because of an identifier or cover
    address, keep it without that value. -> (proposal or None, problems)."""
    entry, problems = dict(entry), []
    if entry.get("barcode"):
        entry["barcode"] = "".join(
            ch for ch in str(entry["barcode"]) if ch not in " -")
    while True:
        try:
            return validate(entry, photo, batch_kind, cover_data), problems
        except ValidationError as exc:
            message = str(exc)
            field = next((f for f in ("isbn", "barcode", "cover_url")
                          if message.startswith(f) and entry.get(f)), None)
            if field is None:
                return None, problems + [f"{message}, left out"]
            problems.append(f"{message}, so it was left blank")
            entry[field] = ""
