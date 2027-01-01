"""Check results.json and pack results.zip for the Library app.

Run it in the batch folder:  python finish.py
It needs only Python 3, uses no network, and changes nothing but results.zip.
"""

import datetime
import json
import os
import re
import sys
import zipfile

FOLDER = os.path.dirname(os.path.abspath(__file__))
FIELDS = {
    "photo", "also_in", "kind", "title", "author", "director", "creator",
    "published_date", "year", "genre", "isbn", "barcode", "format", "location",
    "notes", "confidence", "evidence", "looked_up", "found_at",
    "edition_match", "cover_file", "cover_url", "cover_match",
    "page_count", "publisher", "first_year",
}
NUMBERS = {"page_count": (1, 100000), "first_year": (1000, 2100)}
CHOICES = {
    "confidence": ("high", "medium", "low"),
    "edition_match": ("same", "guess"),
    "cover_match": ("same", "other"),
}
TEXT = ("title", "author", "director", "creator", "genre", "format",
        "location", "notes", "evidence", "found_at", "cover_url", "publisher")
KINDS = {"book": ("book",), "dvd": ("movie", "tv")}


def load(name):
    with open(os.path.join(FOLDER, name), encoding="utf-8-sig") as fh:
        return json.load(fh)


def isbn_ok(raw):
    s = re.sub(r"[\s-]", "", str(raw)).upper()
    if re.fullmatch(r"\d{13}", s):
        return sum(int(c) * (3 if i % 2 else 1)
                   for i, c in enumerate(s)) % 10 == 0
    if re.fullmatch(r"\d{9}[\dX]", s):
        return sum((10 - i) * (10 if c == "X" else int(c))
                   for i, c in enumerate(s)) % 11 == 0
    return False


def date_ok(raw):
    match = re.fullmatch(r"(\d{4})(?:-(\d\d)(?:-(\d\d))?)?", str(raw))
    try:
        datetime.date(*(int(part or 1) for part in match.groups()))
        return True
    except (AttributeError, ValueError):
        return False


def image_ok(path):
    with open(path, "rb") as fh:
        head = fh.read(12)
    return (head.startswith((b"\xff\xd8", b"\x89PNG"))
            or (head[:4] == b"RIFF" and head[8:] == b"WEBP"))


def check_item(item, photos, kind):
    """-> list of problems with one entry."""
    if not isinstance(item, dict):
        return ["is not an object"]
    problems = []
    if not str(item.get("title") or "").strip():
        problems.append("has no title")
    problems += [f"{field} must be text" for field in TEXT
                 if item.get(field) and not isinstance(item[field], str)]
    if item.get("photo") not in photos:
        problems.append(f"photo {item.get('photo')!r} is not in photos/")
    also_in = item.get("also_in") or []
    if not isinstance(also_in, list):
        problems.append("also_in must be a list")
    else:
        problems += [f"also_in {name!r} is not in photos/"
                     for name in also_in if name not in photos]
    problems += [f"unknown field {name!r}" for name in sorted(set(item) - FIELDS)]
    if item.get("kind") and item["kind"] not in KINDS[kind]:
        problems.append(f"kind must be {' or '.join(KINDS[kind])}")
    for field, (low, high) in NUMBERS.items():
        value = item.get(field)
        if value not in (None, "") and not (
                str(value).isdigit() and low <= int(value) <= high):
            problems.append(f"{field} must be a whole number, "
                            f"{low} to {high}")
    if item.get("isbn") and not isbn_ok(item["isbn"]):
        problems.append(f"ISBN {item['isbn']} fails its check digit")
    if item.get("barcode") and not re.fullmatch(
            r"\d{8,14}", re.sub(r"[\s-]", "", str(item["barcode"]))):
        problems.append("barcode must be 8 to 14 digits")
    if item.get("published_date") and not date_ok(item["published_date"]):
        problems.append("published_date must be YYYY, YYYY-MM or YYYY-MM-DD")
    for field, allowed in CHOICES.items():
        if item.get(field) and item[field] not in allowed:
            problems.append(f"{field} must be {', '.join(allowed)}")
    if not isinstance(item.get("looked_up") or [], list):
        problems.append("looked_up must be a list")
    cover = item.get("cover_file")
    if cover:
        path = os.path.normpath(os.path.join(FOLDER, str(cover)))
        if os.path.dirname(path) != os.path.join(FOLDER, "covers"):
            problems.append("cover_file must be a file in covers/")
        elif not os.path.isfile(path):
            problems.append(f"{cover} does not exist")
        elif os.path.getsize(path) > 8 * 1024 * 1024:
            problems.append(f"{cover} is over 8 MB")
        elif not image_ok(path):
            problems.append(f"{cover} is not a JPEG, PNG or WebP picture")
    if (cover or item.get("cover_url")) and not item.get("cover_match"):
        problems.append('cover_match must say "same" or "other"')
    return problems


def main():
    batch = load("batch.json")
    photos = [p["file"] for p in batch["photos"]]
    try:
        results = load("results.json")
    except FileNotFoundError:
        sys.exit("results.json is not here yet.")
    except ValueError as exc:
        sys.exit(f"results.json is not valid JSON: {exc}")
    if not isinstance(results, dict) or not isinstance(
            results.get("items"), list):
        sys.exit('results.json needs "batch_id" and a list of "items".')

    problems = []
    if results.get("batch_id") != batch["batch_id"]:
        problems.append(f"batch_id must be {batch['batch_id']}")
    items = results["items"]
    for number, item in enumerate(items, 1):
        name = item.get("title") if isinstance(item, dict) else ""
        problems += [f"Item {number} ({name or 'untitled'}): {problem}"
                     for problem in check_item(item, photos, batch["kind"])]
    notes = results.get("photo_notes") or {}
    if not isinstance(notes, dict):
        problems.append("photo_notes must be an object of photo name to text")
        notes = {}
    good = [i for i in items if isinstance(i, dict)]
    covered = {str(i.get("photo")) for i in good} | set(notes)
    for item in good:
        if isinstance(item.get("also_in"), list):
            covered |= {str(name) for name in item["also_in"]}
    problems += [f"{photo}: no entry and no photo_notes line"
                 for photo in photos if photo not in covered]

    if problems:
        print(f"{len(problems)} to fix:")
        print("\n".join(f"- {problem}" for problem in problems))
        sys.exit(1)

    target = os.path.join(FOLDER, "results.zip")
    with zipfile.ZipFile(target + ".tmp", "w", zipfile.ZIP_DEFLATED) as out:
        out.write(os.path.join(FOLDER, "results.json"), "results.json")
        for cover in sorted({os.path.normpath(i["cover_file"])
                             for i in items if i.get("cover_file")}):
            out.write(os.path.join(FOLDER, cover), cover.replace(os.sep, "/"))
    os.replace(target + ".tmp", target)

    with_cover = [i for i in items if i.get("cover_file") or i.get("cover_url")]
    same = sum(1 for i in with_cover if i["cover_match"] == "same")
    guesses = sum(1 for i in items if i.get("edition_match") == "guess")
    print(f"results.zip is ready: {len(items)} items from {len(photos)} photos.")
    print(f"Covers: {same} the same as the photo, {len(with_cover) - same} "
          f"another cover, {len(items) - len(with_cover)} without one.")
    print(f"Editions that are a guess: {guesses}.")


if __name__ == "__main__":
    main()
