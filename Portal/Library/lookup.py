"""What the public book databases know: Open Library and Google Books.

Every function takes ``get_json(url) -> dict or None`` so the app owns the HTTP
(and tests can stand in for it). None means the service couldn't be reached,
which is not the same as finding nothing: that raises Unreachable, so nothing
is recorded as looked up when it wasn't.
"""

import re
from urllib.parse import quote, urlencode

from matching import key, name_key, split_names, title_keys

OPEN_LIBRARY = "https://openlibrary.org"
OL_COVERS = "https://covers.openlibrary.org"
GOOGLE_BOOKS = "https://www.googleapis.com/books/v1/volumes"

# Entries in a bibliography that are other books bound together, or somebody
# else's version of one.
_BUNDLE = re.compile(
    r"\b(complete|collected|omnibus|box(ed)? set|anthology|sampler)\b"
    r"|\b(works|novels) of\b|\bselected (works|novels|writings)\b"
    r"|\b(\d+|two|three|four|five|six|seven) (complete )?novels\b| / "
    r"|\b(adapt(ed|ation)|abridged|study guide|graphic novel)\b",
    re.IGNORECASE)
# Edition clutter on an otherwise ordinary title.
_CLUTTER = re.compile(
    r"\s*\([^)]*\)|\s*=\s*$|\s+(annotated|tie[- ]in)\b"
    r"|\.\s+[\w' ]{0,30}\bclassics?\b.*$", re.IGNORECASE)
_SMALL_WORDS = {"a", "an", "and", "in", "of", "on", "the", "to"}
# First match wins, so the narrow ones come first.
_GENRES = [(genre, re.compile(pattern)) for genre, pattern in (
    ("Science fiction", r"science fiction|dystopia"),
    ("Fantasy", r"\bfantasy\b"),
    ("Horror", r"\bhorror\b|ghost stories"),
    ("Mystery", r"\bdetective\b|\bmystery\b"),
    ("Thriller", r"\bthrillers?\b|spy stories|\bsuspense\b"),
    ("Historical fiction", r"historical fiction"),
    ("Romance", r"\bromance\b|love stories"),
    ("Children's", r"juvenile|children's (fiction|stories)"),
    ("Poetry", r"\bpoetry\b|\bpoems\b"),
    ("Fiction", r"\bfiction\b"),
    ("Plays", r"\bdrama\b|\bplays\b"),
    ("Biography", r"biography|memoirs|personal narratives"),
    ("History", r"\bhistory\b"),
    ("Philosophy", r"\bphilosophy\b"),
)]


class Unreachable(Exception):
    """Neither service answered."""


def _year(value):
    match = re.search(r"\b(1\d{3}|20\d{2})\b", str(value or ""))
    return int(match.group(1)) if match else None


def _pages(value):
    return value if isinstance(value, int) and 0 < value <= 100000 else None


def _latin(text):
    return bool(re.search(r"[A-Za-z]", str(text or "")))


def _same_book(item, title, authors):
    if not set(title_keys(title)) & set(title_keys(item.get("title"))):
        return False
    wanted = {name_key(n) for n in split_names(item.get("creator"))}
    authors = list(authors or ())
    if wanted & {name_key(n) for n in authors}:
        return True
    # Both services were already asked for this author. A name they hold in
    # another script (夏目漱石) can't be compared with the one James typed.
    return bool(authors) and _latin(authors[0]) != _latin(item.get("creator"))


def _genre(subjects):
    text = " | ".join(str(s) for s in subjects or ()).casefold()
    return next((g for g, pattern in _GENRES if pattern.search(text)), "")


def book_facts(item, get_json):
    """Page count, genre, publisher and first-published year of a book.

    -> (facts, whether Open Library answered). Only what a source says about
    this ISBN or, without one, about a book whose title and author both match.
    Google Books is a bonus: it often refuses requests made without an API key.
    """
    isbn = item.get("isbn") or ""
    author = (split_names(item.get("creator")) or [""])[0]
    if not isbn and not author:
        return {}, True    # a bare title matches far too much
    facts, from_open_library, from_google = {}, False, False

    params = {"fields": "title,author_name,first_publish_year,"
                        "number_of_pages_median,subject", "limit": 5}
    if isbn:
        params["q"] = f"isbn:{isbn}"
    else:
        params.update(title=item["title"], author=author)
    data = get_json(f"{OPEN_LIBRARY}/search.json?{urlencode(params)}")
    if data is not None:
        from_open_library = True
        for doc in data.get("docs") or []:
            if isbn or _same_book(item, doc.get("title"),
                                  doc.get("author_name")):
                facts["first_year"] = _year(doc.get("first_publish_year"))
                facts["page_count"] = _pages(doc.get("number_of_pages_median"))
                facts["genre"] = _genre(doc.get("subject"))
                break
    if isbn and from_open_library:
        # The record of this very edition: better than a median across all.
        edition = get_json(f"{OPEN_LIBRARY}/isbn/{isbn}.json") or {}
        facts["page_count"] = (_pages(edition.get("number_of_pages"))
                               or facts.get("page_count"))
        facts["publisher"] = str((edition.get("publishers") or [""])[0])[:300]

    query = (f"isbn:{isbn}" if isbn
             else f'intitle:"{item["title"]}" inauthor:"{author}"')
    data = get_json(f"{GOOGLE_BOOKS}?q={quote(query)}&maxResults=5")
    if data is not None:
        from_google = True
        for entry in data.get("items") or []:
            volume = entry.get("volumeInfo") or {}
            if isbn or _same_book(item, volume.get("title"),
                                  volume.get("authors")):
                facts["page_count"] = (_pages(volume.get("pageCount"))
                                       or facts.get("page_count"))
                facts["publisher"] = (facts.get("publisher")
                                      or str(volume.get("publisher") or "")[:300])
                facts["genre"] = facts.get("genre") or str(
                    (volume.get("categories") or [""])[0])[:200]
                break

    if not (from_open_library or from_google):
        raise Unreachable
    return ({name: value for name, value in facts.items() if value},
            from_open_library)


def _author_key(value):
    match = re.search(r"OL\d+A", str(value or ""))
    return match.group(0) if match else ""


def find_author(name, isbns, get_json):
    """-> Open Library author key, or ''. One of James's ISBNs picks the right
    person among namesakes; the name search is the fallback."""
    wanted = name_key(name)
    for isbn in isbns[:3]:
        params = {"q": f"isbn:{isbn}", "fields": "author_key,author_name",
                  "limit": 1}
        data = get_json(f"{OPEN_LIBRARY}/search.json?{urlencode(params)}")
        for doc in (data or {}).get("docs") or []:
            for found, found_name in zip(doc.get("author_key") or [],
                                         doc.get("author_name") or []):
                if name_key(found_name) == wanted:
                    return _author_key(found)
    data = get_json(f"{OPEN_LIBRARY}/search/authors.json?"
                    + urlencode({"q": name, "limit": 10}))
    if data is None:
        raise Unreachable
    matches = [
        doc for doc in data.get("docs") or []
        if wanted in {name_key(n) for n in
                      [doc.get("name"), *(doc.get("alternate_names") or [])]}]
    if not matches:
        return ""
    return _author_key(
        max(matches, key=lambda d: d.get("work_count") or 0).get("key"))


def author_details(ol_key, get_json):
    data = get_json(f"{OPEN_LIBRARY}/authors/{ol_key}.json")
    if data is None:
        raise Unreachable
    photos = [p for p in data.get("photos") or []
              if isinstance(p, int) and p > 0]
    return {
        "ol_key": ol_key,
        "birth_year": _year(data.get("birth_date")),
        "death_year": _year(data.get("death_date")),
        "photo_url": f"{OL_COVERS}/a/id/{photos[0]}-L.jpg" if photos else "",
    }


def _tidy(title):
    title = str(title or "")[:500]
    return _CLUTTER.sub("", title).strip().rstrip(".") or title


def _words(title):
    return set(key(title).split()) - _SMALL_WORDS


def author_works(ol_key, get_json, born=None):
    """The author's books, English titles where Open Library has them.

    ``counts`` marks the ones that make up the checklist: in English, not a
    bundle, and read or reprinted often enough to be one of "their books" (a
    share of the author's most popular). James can change any of them.
    """
    params = {
        "author_key": ol_key, "sort": "editions", "limit": 200, "lang": "en",
        "fields": "key,title,first_publish_year,cover_i,edition_count,"
                  "readinglog_count,language,author_key,editions,"
                  "editions.title,editions.cover_i,editions.language",
    }
    data = get_json(f"{OPEN_LIBRARY}/search.json?{urlencode(params)}")
    if data is None:
        raise Unreachable
    works = {}
    for doc in data.get("docs") or []:
        authors = doc.get("author_key") or []
        # Translators are listed as co-authors, so the first name decides;
        # further down a long list means an anthology they are only in.
        if not doc.get("title") or (ol_key not in authors[:1]
                                    and len(authors) > 2):
            continue
        edition = ((doc.get("editions") or {}).get("docs") or [{}])[0]
        title, other = _tidy(doc["title"]), _tidy(edition.get("title"))
        # Use the English edition's title when it is a translation, which is
        # when the two share no words; otherwise the work keeps its own.
        if ("eng" in (edition.get("language") or [])
                and other and not _words(other) & _words(title)):
            title, other = other, title
        year = _year(doc.get("first_publish_year"))
        if year and born and year < born + 10:
            year = None    # a slip in their data
        cover = edition.get("cover_i") or doc.get("cover_i")
        work = {
            "title": title,
            "alt_title": other if (other and key(other) != key(title)
                                   and not _BUNDLE.search(other)) else "",
            "first_year": year,
            "ol_key": str(doc.get("key") or "")[:64],
            "cover_url": f"{OL_COVERS}/b/id/{int(cover)}-M.jpg" if cover else "",
            "edition_count": int(doc.get("edition_count") or 0),
            "score": int(doc.get("edition_count") or 0)
                     + int(doc.get("readinglog_count") or 0),
            "english": "eng" in (doc.get("language") or []),
            "bundle": bool(_BUNDLE.search(str(doc["title"]))),
        }
        slot = title_keys(title)[0] or title
        held = works.get(slot)
        if held is None:
            works[slot] = work
            continue
        best, rest = sorted((held, work), key=lambda w: -w["score"])
        best["cover_url"] = best["cover_url"] or rest["cover_url"]
        best["alt_title"] = best["alt_title"] or rest["alt_title"]
        best["english"] = best["english"] or rest["english"]
        best["first_year"] = min(
            filter(None, (best["first_year"], rest["first_year"])),
            default=None)
        works[slot] = best
    any_english = any(w["english"] for w in works.values())
    for work in works.values():
        work["wanted"] = (not work["bundle"]
                          and (work["english"] or not any_english))
    top = max((w["score"] for w in works.values() if w["wanted"]), default=0)
    threshold = max(min(3, top), round(top * 0.01))
    for work in works.values():
        work["counts"] = int(work["wanted"] and work["score"] >= threshold)
        for extra in ("score", "english", "bundle", "wanted"):
            del work[extra]
    return list(works.values())
