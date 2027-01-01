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

# Entries in a bibliography that are other books bound together.
_BUNDLE = re.compile(
    r"\b(complete|collected|omnibus|box(ed)? set|anthology|sampler)\b"
    r"|\b(works|novels) of\b|\bselected (works|novels|writings)\b"
    r"|\b(\d+|two|three|four|five|six|seven) (complete )?novels\b| / ",
    re.IGNORECASE)


class Unreachable(Exception):
    """Neither service answered."""


def _year(value):
    match = re.search(r"\b(1\d{3}|20\d{2})\b", str(value or ""))
    return int(match.group(1)) if match else None


def _pages(value):
    return value if isinstance(value, int) and 0 < value <= 100000 else None


def _same_book(item, title, authors):
    if not set(title_keys(title)) & set(title_keys(item.get("title"))):
        return False
    wanted = {name_key(n) for n in split_names(item.get("creator"))}
    return bool(wanted & {name_key(n) for n in authors or ()})


def book_facts(item, get_json):
    """Page count, genre, publisher and first-published year of a book.

    -> (facts, whether both services answered). Only what a source says about
    this ISBN or, without one, about a book whose title and author both match.
    """
    isbn = item.get("isbn") or ""
    author = (split_names(item.get("creator")) or [""])[0]
    if not isbn and not author:
        return {}, True    # a bare title matches far too much
    facts, answered = {}, 0

    params = {"fields": "title,author_name,first_publish_year,"
                        "number_of_pages_median", "limit": 5}
    if isbn:
        params["q"] = f"isbn:{isbn}"
    else:
        params.update(title=item["title"], author=author)
    data = get_json(f"{OPEN_LIBRARY}/search.json?{urlencode(params)}")
    if data is not None:
        answered += 1
        for doc in data.get("docs") or []:
            if isbn or _same_book(item, doc.get("title"),
                                  doc.get("author_name")):
                facts["first_year"] = _year(doc.get("first_publish_year"))
                facts["page_count"] = _pages(doc.get("number_of_pages_median"))
                break

    query = (f"isbn:{isbn}" if isbn
             else f'intitle:"{item["title"]}" inauthor:"{author}"')
    data = get_json(f"{GOOGLE_BOOKS}?q={quote(query)}&maxResults=5")
    if data is not None:
        answered += 1
        for entry in data.get("items") or []:
            volume = entry.get("volumeInfo") or {}
            if isbn or _same_book(item, volume.get("title"),
                                  volume.get("authors")):
                # Google counts this edition's pages; Open Library's is a
                # median across editions.
                facts["page_count"] = (_pages(volume.get("pageCount"))
                                       or facts.get("page_count"))
                facts["publisher"] = str(volume.get("publisher") or "")[:300]
                facts["genre"] = str(
                    (volume.get("categories") or [""])[0])[:200]
                break

    if not answered:
        raise Unreachable
    return ({name: value for name, value in facts.items() if value},
            answered == 2)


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


def author_works(ol_key, get_json):
    """The author's books, English titles where Open Library has them.

    ``counts`` marks the ones that make up the checklist: bundles and obscure
    entries (a handful of editions against the author's thousands) are listed
    but not counted. James can change any of them.
    """
    params = {
        "author_key": ol_key, "sort": "editions", "limit": 200, "lang": "en",
        "fields": "key,title,first_publish_year,cover_i,edition_count,"
                  "author_key,editions,editions.title,editions.cover_i",
    }
    data = get_json(f"{OPEN_LIBRARY}/search.json?{urlencode(params)}")
    if data is None:
        raise Unreachable
    works = {}
    for doc in data.get("docs") or []:
        # Three or more authors is an anthology they contributed to.
        if not doc.get("title") or len(doc.get("author_key") or []) > 2:
            continue
        edition = ((doc.get("editions") or {}).get("docs") or [{}])[0]
        original = str(doc["title"])[:500]
        title, other = original, str(edition.get("title") or "")[:500]
        # The work keeps its own title unless the English edition's is a
        # different one (a translation).
        if other and title_keys(other)[1] != title_keys(original)[1]:
            title, other = re.sub(r"\s*\([^)]*\)\s*$", "", other), original
        cover = edition.get("cover_i") or doc.get("cover_i")
        work = {
            "title": title,
            "alt_title": other if key(other) != key(title) else "",
            "first_year": _year(doc.get("first_publish_year")),
            "ol_key": str(doc.get("key") or "")[:64],
            "cover_url": f"{OL_COVERS}/b/id/{int(cover)}-M.jpg" if cover else "",
            "edition_count": int(doc.get("edition_count") or 0),
        }
        slot = title_keys(title)[0] or title
        if slot not in works:
            works[slot] = work
        elif work["edition_count"] > works[slot]["edition_count"]:
            work["cover_url"] = work["cover_url"] or works[slot]["cover_url"]
            works[slot] = work
    top = max((w["edition_count"] for w in works.values()
               if not _BUNDLE.search(w["title"])), default=0)
    threshold = max(min(3, top), round(top * 0.03))
    for work in works.values():
        work["counts"] = int(work["edition_count"] >= threshold
                             and not _BUNDLE.search(work["title"]))
    return list(works.values())
