"""The author checklist: which of an author's books are read, owned or missing."""

from matching import match_works, title_keys


def _state(items):
    if any(i["times_finished"] for i in items):
        return "read"
    if any(i["progress"] == "in_progress" for i in items):
        return "reading"
    for status in ("owned", "wishlist"):
        if any(i["status"] == status for i in items):
            return status
    return "missing"


def _cover(items):
    return next((i["cover_data"] or i["cover_url"] for i in items
                 if i["cover_data"] or i["cover_url"]), "")


def _titles(items):
    """Items grouped by title, so a paperback and a hardback count once."""
    groups = {}
    for item in items:
        groups.setdefault(title_keys(item["title"])[0] or item["id"],
                          []).append(item)
    return list(groups.values())


def _sort_name(person):
    words = person["name_key"].split()
    return (words[-1] if words else "", person["name_key"])


def _photo(person):
    return (f"/api/authors/{person['id']}/photo"
            if person["photo_data"] or person["photo_url"] else "")


def summary(person, items, works):
    matched, _ = match_works(works, items)
    counted = [w for w in works if w["counts"] or w["id"] in matched]
    groups = _titles(items)
    finished = [g for g in groups if any(i["times_finished"] for i in g)]
    return {
        "id": person["id"],
        "name": person["name"],
        "birth_year": person["birth_year"],
        "death_year": person["death_year"],
        "photo": _photo(person),
        "fetched": bool(person["works_fetched_at"]),
        "books": len(groups),
        "owned": sum(1 for g in groups
                     if any(i["status"] == "owned" for i in g)),
        "read": len(finished),
        "pages_read": sum(max((i["page_count"] or 0 for i in g), default=0)
                          for g in finished),
        "works": len(counted),
        "works_read": sum(1 for w in counted
                          if _state(matched.get(w["id"], [])) == "read"),
    }


def summaries(shelves):
    return [summary(*shelf) for shelf in
            sorted(shelves, key=lambda s: _sort_name(s[0]))]


def detail(person, items, works):
    """The summary plus every known work, and books that are none of them."""
    matched, unmatched = match_works(works, items)
    rows = []
    for work in works:
        mine = matched.get(work["id"], [])
        cover = _cover(mine) or (
            f"/api/works/{work['id']}/cover" if work["cover_url"] else "")
        rows.append({
            "id": work["id"],
            "title": work["title"],
            "first_year": work["first_year"],
            "counts": bool(work["counts"] or mine),
            "state": _state(mine),
            "owned": any(i["status"] == "owned" for i in mine),
            "item_ids": [i["id"] for i in mine],
            "cover": cover,
        })
    return {
        **summary(person, items, works),
        "checklist": rows,
        "other_books": [{
            "id": i["id"], "title": i["title"], "state": _state([i]),
            "owned": i["status"] == "owned", "cover": _cover([i]),
        } for i in unmatched],
    }
