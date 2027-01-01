"""Library bingo: a card of reading and watching dares, one card a month.

Squares tick themselves from the log and the lending ledger, so there is
nothing to fill in. One finished thing fills one square, and the card is
arranged to fill as many as it can. Only finishes with a date count: a reading
with no dates can't belong to a month.
"""

import random
from datetime import date

from matching import key, name_key, split_names, title_keys


def _day(value):
    """A full date, or None. "2027-01" is not enough to count days from."""
    try:
        return date.fromisoformat(value) if len(value or "") >= 10 else None
    except ValueError:
        return None


def _work(item):
    """A DVD and a Blu-ray of one film are one thing watched."""
    group = "book" if item["kind"] == "book" else item["kind"]
    return (group, title_keys(item["title"])[0],
            None if item["kind"] == "book" else item["year"])


def _authors(item):
    return {name_key(n) for n in split_names(item["creator"])}


def _by_same_author(item, earlier):
    mine = _authors(item)
    return any(mine & _authors(other) for other, _ in earlier
               if other["kind"] == "book" and _work(other) != _work(item))


def _book(test):
    return lambda item, entry, earlier: item["kind"] == "book" and bool(
        test(item, entry, earlier))


def _film(test):
    return lambda item, entry, earlier: item["kind"] == "movie" and bool(
        test(item, entry, earlier))


def _older_than(item, year):
    return item["original_year"] is not None and item["original_year"] < year


def _sat_a_year(item, entry, earlier):
    finished, added = _day(entry["finished_on"]), _day(item["created_at"][:10])
    return (item["status"] == "owned" and finished and added
            and (finished - added).days > 365)


def _within_a_week(item, entry, earlier):
    start, end = _day(entry["started_on"]), _day(entry["finished_on"])
    return bool(start and end and 0 <= (end - start).days <= 7)


def _new_genre(item, entry, earlier):
    genre = key(item["genre"])
    return bool(genre) and all(key(o["genre"]) != genre for o, _ in earlier)


def _recent(item, entry, earlier):
    year = item["original_year"]
    return year is not None and year >= int(entry["finished_on"][:4]) - 2


_ANY, _BOOKS, _FILMS = None, {"book"}, {"movie"}

# id: (label, the kinds the library needs for it, test(item, entry, earlier))
RULES = {
    "book": ("A book", _BOOKS, _book(lambda *a: True)),
    "long_book": ("A book over 400 pages", _BOOKS,
                  _book(lambda i, e, x: (i["page_count"] or 0) > 400)),
    "short_book": ("A book under 200 pages", _BOOKS,
                   _book(lambda i, e, x: 0 < (i["page_count"] or 0) < 200)),
    "old": ("Something first out before 1970", _ANY,
            lambda i, e, x: _older_than(i, 1970)),
    "ancient": ("A book from before 1900", _BOOKS,
                _book(lambda i, e, x: _older_than(i, 1900))),
    "recent": ("Something from the last three years", _ANY, _recent),
    "new_author": ("An author you haven't read", _BOOKS,
                   _book(lambda i, e, x: _authors(i)
                         and not _by_same_author(i, x))),
    "same_author": ("Another by an author you have read", _BOOKS,
                    _book(lambda i, e, x: _by_same_author(i, x))),
    "dusty": ("Something that has waited over a year", _ANY, _sat_a_year),
    "borrowed": ("Something you don't own", _ANY,
                 lambda i, e, x: i["status"] == "not_owned"),
    "film": ("A film", _FILMS, _film(lambda *a: True)),
    "old_film": ("A film made before 1990", _FILMS,
                 _film(lambda i, e, x: _older_than(i, 1990))),
    "short_film": ("A film under 100 minutes", _FILMS,
                   _film(lambda i, e, x: 0 < (i["runtime_minutes"] or 0) < 100)),
    "long_film": ("A film over 2½ hours", _FILMS,
                  _film(lambda i, e, x: (i["runtime_minutes"] or 0) > 150)),
    "tv": ("A whole series or season", {"tv"},
           lambda i, e, x: i["kind"] == "tv"),
    "disc": ("Something off your disc shelf", {"movie", "tv"},
             lambda i, e, x: i["format"] in ("DVD", "Blu-ray", "4K UHD")),
    "music": ("A whole album", {"music"},
              lambda i, e, x: i["kind"] == "music"),
    "loved": ("Something you rate 4½ or more", _ANY,
              lambda i, e, x: (i["rating"] or 0) >= 4.5),
    "panned": ("Something you rate 2½ or less", _ANY,
               lambda i, e, x: i["rating"] is not None and i["rating"] <= 2.5),
    "again": ("Something for the second time", _ANY,
              lambda i, e, x: any(_work(o) == _work(i) for o, _ in x)),
    "fast": ("Start and finish inside a week", _ANY, _within_a_week),
    "new_genre": ("A genre that's new to you", _ANY, _new_genre),
    "one_word": ("A one-word title", _ANY,
                 lambda i, e, x: len(title_keys(i["title"])[0].split()) == 1),
    "letter": ("A title starting with “{}”", _ANY, None),
}
# Ticked by the ledger rather than by finishing something.
LEDGER_RULES = {
    "lend": ("Lend something to someone", "lent_on"),
    "back": ("Get a lent thing back", "returned_on"),
}


def deal(month, items):
    """-> the squares of a new card: 4×4, or 3×3 for a narrow library."""
    kinds = {i["kind"] for i in items} or {"book"}
    pool = [rule for rule, (_, needs, _) in RULES.items()
            if needs is None or needs & kinds] + list(LEDGER_RULES)
    rng = random.Random(month)
    size = 4 if len(pool) >= 16 else 3
    letters = sorted({title_keys(i["title"])[0][:1] for i in items} - {""})
    squares = []
    for rule in rng.sample(pool, size * size):
        label = (RULES.get(rule) or LEDGER_RULES[rule])[0]
        square = {"rule": rule, "label": label}
        if rule == "letter":
            square["arg"] = rng.choice(letters or ["s"])
            square["label"] = label.format(square["arg"].upper())
        squares.append(square)
    return squares


def _passes(square, candidate):
    item, entry, earlier = candidate
    if square["rule"] == "letter":
        return title_keys(item["title"])[0].startswith(square["arg"])
    rule = RULES.get(square["rule"])
    return bool(rule and rule[2](item, entry, earlier))


def evaluate(month, squares, items, log, loans):
    """The card with its ticks for ``month`` (YYYY-MM)."""
    by_id = {i["id"]: i for i in items}
    finished = sorted(
        ((by_id[e["item_id"]], e) for e in log
         if e["finished"] and e["item_id"] in by_id),
        key=lambda pair: (pair[1]["finished_on"], pair[1]["created_at"]))
    candidates, seen = [], set()
    for index, (item, entry) in enumerate(finished):
        if not entry["finished_on"].startswith(month):
            continue
        if _work(item) not in seen:
            seen.add(_work(item))
            candidates.append((item, entry, finished[:index]))

    # Fill the most squares: when a finish has no free square, see whether the
    # one holding a square it fits can move to another.
    holder = {}

    def place(c, tried):
        for s, square in enumerate(squares):
            if s in tried or not _passes(square, candidates[c]):
                continue
            tried.add(s)
            if s not in holder or place(holder[s], tried):
                holder[s] = c
                return True
        return False

    for c in range(len(candidates)):
        place(c, set())

    ticked = []
    for s, square in enumerate(squares):
        row = {"rule": square["rule"], "label": square["label"],
               "done": False, "item_id": "", "title": "", "date": ""}
        if square["rule"] in LEDGER_RULES:
            field = LEDGER_RULES[square["rule"]][1]
            loan = next((l for l in loans
                         if (l[field] or "").startswith(month)), None)
            if loan and loan["item_id"] in by_id:
                row.update(done=True, item_id=loan["item_id"],
                           title=by_id[loan["item_id"]]["title"],
                           date=loan[field])
        elif s in holder:
            item, entry, _ = candidates[holder[s]]
            row.update(done=True, item_id=item["id"], title=item["title"],
                       date=entry["finished_on"])
        ticked.append(row)

    size = round(len(ticked) ** 0.5)
    rows = [[r * size + c for c in range(size)] for r in range(size)]
    lines = rows + [list(column) for column in zip(*rows)] + [
        [rows[i][i] for i in range(size)],
        [rows[i][size - 1 - i] for i in range(size)]]
    return {
        "month": month, "size": size, "squares": ticked,
        "filled": sum(1 for row in ticked if row["done"]),
        "lines": sum(1 for line in lines
                     if all(ticked[i]["done"] for i in line)),
    }
