"""When two strings mean the same author, book or disc.

Pure functions, shared by storage (duplicates, linking authors) and the author
checklist (which of an author's works are already here).
"""

import re
import unicodedata

_ARTICLES = ("the ", "a ", "an ")
_NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "phd", "md"}
_SUBTITLE = re.compile(r"\s*(?::|\(|\[| - | – | — )")

_FORMATS = {
    "dvd": "DVD", "blu ray": "Blu-ray", "bluray": "Blu-ray",
    "blu ray disc": "Blu-ray", "4k": "4K UHD", "uhd": "4K UHD",
    "4k uhd": "4K UHD", "4k ultra hd": "4K UHD", "4k blu ray": "4K UHD",
    "ultra hd blu ray": "4K UHD", "paperback": "Paperback",
    "softcover": "Paperback", "hardback": "Hardback",
    "hardcover": "Hardback", "ebook": "Ebook", "e book": "Ebook", "cd": "CD",
    "vinyl": "Vinyl", "lp": "Vinyl", "jellyfin": "Jellyfin",
}


def key(text):
    """The words of a string, ignoring case, punctuation and Latin accents.

    Letters of every script survive, so two Japanese titles never both reduce
    to nothing. Only the Latin combining marks are dropped: removing all of
    them would turn が into か.
    """
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    plain = "".join(c for c in decomposed if not "\u0300" <= c <= "\u036f")
    folded = unicodedata.normalize("NFC", plain).casefold()
    return " ".join(re.sub(r"[\W_]+", " ", folded).split())


def name_key(name):
    """key() with runs of initials joined: J. R. R., J.R.R. and JRR agree."""
    words, initials = [], ""
    for word in key(name).split():
        if len(word) == 1 and word.isascii():
            initials += word
            continue
        if initials:
            words.append(initials)
            initials = ""
        words.append(word)
    if initials:
        words.append(initials)
    return " ".join(words)


def split_names(creator):
    """The people in an author field: "A, B; C" and "Jo Smith & Al Jones"."""
    names = []
    for chunk in re.split(r"[;,、]", creator or ""):
        chunk = re.sub(r"\s*\([^)]*\)\s*$", "", chunk).strip()
        if not chunk:
            continue
        if names and chunk.rstrip(".").casefold() in _NAME_SUFFIXES:
            names[-1] += f", {chunk}"
            continue
        pair = re.split(r"\s+(?:&|and)\s+", chunk)
        if len(pair) > 1 and all(len(part.split()) >= 2 for part in pair):
            names.extend(part.strip() for part in pair)
        else:
            names.append(chunk)
    seen, unique = set(), []
    for name in names:
        if name_key(name) and name_key(name) not in seen:
            seen.add(name_key(name))
            unique.append(name)
    return unique


def _without_article(text):
    for article in _ARTICLES:
        if text.startswith(article):
            return text[len(article):]
    return text


def title_keys(title):
    """-> (the whole title, the title without its subtitle or bracketed note)."""
    full = _without_article(key(title))
    main = _SUBTITLE.split(str(title or ""), maxsplit=1)[0]
    return full, _without_article(key(main)) or full


def normalise_format(value):
    """One spelling per format, so "bluray" and "Blu-ray" are one shelf."""
    value = str(value or "").strip()
    return _FORMATS.get(key(value), value)


def different_copy(one, other):
    """True when two entries with the same title and creator are separate
    things on the shelf: a DVD and a Blu-ray, or a film and its remake."""
    first = normalise_format(one.get("format"))
    second = normalise_format(other.get("format"))
    if first and second and first != second:
        return True
    if one.get("kind") in ("movie", "tv"):
        years = one.get("year"), other.get("year")
        if all(years) and abs(years[0] - years[1]) > 1:
            return True
    return False


def match_works(works, items):
    """Which of an author's works each item is.

    -> ({work id: [items]}, [items that are none of them]). An item James has
    tied to a work by hand (work_id) wins over its title.
    """
    by_full, by_main = {}, {}
    ids = {work["id"] for work in works}
    for work in works:
        for title in (work["title"], work.get("alt_title") or ""):
            if not title:
                continue
            full, main = title_keys(title)
            by_full.setdefault(full, work["id"])
            by_main.setdefault(main, set()).add(work["id"])

    def only(candidates):
        return next(iter(candidates)) if candidates and len(candidates) == 1 \
            else None

    matched, unmatched = {}, []
    for item in items:
        target = item.get("work_id") if item.get("work_id") in ids else None
        if target is None:
            full, main = title_keys(item["title"])
            target = (by_full.get(full) or only(by_main.get(full))
                      or by_full.get(main) or only(by_main.get(main)))
        if target is None:
            unmatched.append(item)
        else:
            matched.setdefault(target, []).append(item)
    return matched, unmatched
