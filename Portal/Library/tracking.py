"""Routes for what happens to things: read, watched, lent, and by whom written.

Registered on the app by create_app, so the global login check covers them.
Dates are the client's: the server doesn't know what day it is where James is.
"""

import base64
import functools
import re
from datetime import datetime, timezone

from flask import Response, jsonify, request

import authors
import bingo
import lookup
import riso
import storage
from batches import ValidationError
from matching import key

_DATE = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")


def clean_date(field, value):
    """'' or YYYY, YYYY-MM, YYYY-MM-DD: every date here is optional, and often
    only the year is remembered."""
    value = str(value or "").strip()
    if not value:
        return ""
    match = _DATE.fullmatch(value)
    try:
        year, month, day = (int(part or 1) for part in match.groups())
        datetime(year, month, day)
    except (AttributeError, ValueError):
        raise ValidationError(f"{field} must be YYYY, YYYY-MM or YYYY-MM-DD")
    if not 1900 <= year <= 2100:
        raise ValidationError(f"{field} is out of range")
    return value


def check_order(start, end, what):
    shared = min(len(start), len(end))
    if shared and end[:shared] < start[:shared]:
        raise ValidationError(f"{what} can't be before it started")


def _body(*allowed):
    data = request.get_json(silent=True)
    if data is None and not request.get_data():
        data = {}
    if not isinstance(data, dict):
        raise ValidationError("Expected a JSON object")
    unknown = set(data) - set(allowed)
    if unknown:
        raise ValidationError(f"Unknown field(s): {', '.join(sorted(unknown))}")
    return data


def _text(data, field, cap):
    value = data.get(field) or ""
    if not isinstance(value, str) or len(value.strip()) > cap:
        raise ValidationError(f"{field} must be a short string")
    return value.strip()


def _log_fields(data):
    fields = {f: clean_date(f, data[f])
              for f in ("started_on", "finished_on") if f in data}
    if "finished" in data:
        fields["finished"] = bool(data["finished"])
    return fields


def _error(message, status):
    return jsonify({"error": message}), status


_CACHE = {"Cache-Control": "private, max-age=86400"}


def _image(data_uri):
    header, _, encoded = data_uri.partition(",")
    return Response(base64.b64decode(encoded),
                    mimetype=header[5:].split(";")[0], headers=_CACHE)


# Printing a portrait takes a moment, so the last few are kept.
@functools.lru_cache(maxsize=32)
def _print(data_uri):
    return riso.print_portrait(base64.b64decode(data_uri.partition(",")[2]))


def register(app, store, get_json, fetch_image, make_data_uri):
    """get_json(url) -> dict or None; fetch_image(url) -> bytes or None, from
    allowed cover hosts only; make_data_uri(bytes, size) -> str."""

    @app.errorhandler(ValidationError)
    def invalid(exc):
        return _error(str(exc), 400)

    # -- the log ------------------------------------------------------------

    @app.route("/api/items/<item_id>/log", methods=["POST"])
    def add_log(item_id):
        """No dates and finished=false means "I'm on this now"."""
        entry = _log_fields(_body("started_on", "finished_on", "finished"))
        check_order(entry.get("started_on", ""),
                    entry.get("finished_on", ""), "Finishing")
        if store.add_log(item_id, entry) is None:
            return _error("Item not found", 404)
        return jsonify(store.get_item(item_id)), 201

    @app.route("/api/log/<log_id>", methods=["PATCH"])
    def update_log(log_id):
        fields = _log_fields(_body("started_on", "finished_on", "finished"))
        entry = store.get_log(log_id)
        if entry is None:
            return _error("Log entry not found", 404)
        merged = {**entry, **fields}
        check_order(merged["started_on"], merged["finished_on"], "Finishing")
        store.update_log(log_id, fields)
        return jsonify(store.get_item(entry["item_id"]))

    @app.route("/api/log/<log_id>", methods=["DELETE"])
    def delete_log(log_id):
        entry = store.get_log(log_id)
        if entry is None or not store.delete_log(log_id):
            return _error("Log entry not found", 404)
        return jsonify(store.get_item(entry["item_id"]))

    # -- the lending ledger ---------------------------------------------------

    @app.route("/api/loans", methods=["GET"])
    def list_loans():
        return jsonify(store.list_loans(
            open_only=request.args.get("open") in ("1", "true")))

    @app.route("/api/items/<item_id>/loans", methods=["POST"])
    def lend(item_id):
        data = _body("borrower", "lent_on", "notes")
        borrower = _text(data, "borrower", 200)
        if not borrower:
            raise ValidationError("Who is it going to?")
        outcome, loan = store.lend(item_id, {
            "borrower": borrower, "notes": _text(data, "notes", 1000),
            "lent_on": clean_date("lent_on", data.get("lent_on"))})
        if outcome == "not_found":
            return _error("Item not found", 404)
        if outcome == "not_yours":
            return _error("Only something you own can be lent", 400)
        if outcome == "already":
            return _error(f"Already out with "
                          f"{loan['borrower'] or 'someone'}", 409)
        return jsonify(store.get_item(item_id)), 201

    def _change_loan(loan_id, fields):
        loan = store.get_loan(loan_id)
        if loan is None:
            return _error("Loan not found", 404)
        merged = {**loan, **fields}
        check_order(merged["lent_on"], merged["returned_on"], "Returning")
        if store.update_loan(loan_id, fields) == "already":
            return _error("It has since gone out again", 409)
        return jsonify(store.get_item(loan["item_id"]))

    @app.route("/api/loans/<loan_id>/return", methods=["POST"])
    def return_loan(loan_id):
        data = _body("returned_on")
        return _change_loan(loan_id, {
            "returned": True,
            "returned_on": clean_date("returned_on", data.get("returned_on"))})

    @app.route("/api/loans/<loan_id>", methods=["PATCH"])
    def update_loan(loan_id):
        data = _body("borrower", "lent_on", "returned_on", "returned", "notes")
        fields = {f: clean_date(f, data[f])
                  for f in ("lent_on", "returned_on") if f in data}
        if "returned" in data:
            # Still out after all: there is no day it came back.
            fields["returned"] = bool(data["returned"])
            if not fields["returned"]:
                fields["returned_on"] = ""
        for field, cap in (("borrower", 200), ("notes", 1000)):
            if field in data:
                fields[field] = _text(data, field, cap)
        return _change_loan(loan_id, fields)

    @app.route("/api/loans/<loan_id>", methods=["DELETE"])
    def delete_loan(loan_id):
        if not store.delete_loan(loan_id):
            return _error("Loan not found", 404)
        return jsonify({"deleted": loan_id})

    # -- filling in what a book is --------------------------------------------

    @app.route("/api/items/<item_id>/enrich", methods=["POST"])
    def enrich(item_id):
        """Fill a book's blank page count, genre, publisher and first-published
        year. Nothing already there is touched. The book counts as looked up
        once Open Library has answered."""
        item = store.get_item(item_id)
        if item is None:
            return _error("Item not found", 404)
        if item["kind"] != "book":
            return jsonify({"item": item, "filled": []})
        try:
            facts, complete = lookup.book_facts(item, get_json)
        except lookup.Unreachable:
            return _error("Couldn't reach Open Library or Google Books", 502)
        updates = {name: value for name, value in facts.items()
                   if not item[name]}
        filled = sorted(updates)
        if complete:
            updates["enriched_at"] = datetime.now(timezone.utc).isoformat()
        return jsonify({"item": store.update_item(item_id, updates),
                        "filled": filled})

    # -- authors -----------------------------------------------------------

    def _author(person_id):
        shelves = store.author_shelves(person_id)
        return authors.detail(*shelves[0]) if shelves else None

    @app.route("/api/authors", methods=["GET"])
    def list_authors():
        wanted = key(request.args.get("q", ""))
        return jsonify([a for a in authors.summaries(store.author_shelves())
                        if wanted in key(a["name"])])

    @app.route("/api/authors/<person_id>", methods=["GET"])
    def get_author(person_id):
        author = _author(person_id)
        return jsonify(author) if author else _error("Author not found", 404)

    @app.route("/api/authors/<person_id>/fetch", methods=["POST"])
    def fetch_author(person_id):
        """Get (or refresh) their photo and bibliography from Open Library."""
        shelves = store.author_shelves(person_id)
        if not shelves:
            return _error("Author not found", 404)
        person, items, _ = shelves[0]
        try:
            ol_key = person["ol_key"] or lookup.find_author(
                person["name"], [i["isbn"] for i in items if i["isbn"]],
                get_json)
            if not ol_key:
                return _error(
                    f"Open Library has no author called {person['name']}", 404)
            details = lookup.author_details(ol_key, get_json)
            works = lookup.author_works(ol_key, get_json,
                                        born=details["birth_year"])
        except lookup.Unreachable:
            return _error("Couldn't reach Open Library", 502)
        if details["photo_url"] != person["photo_url"]:
            details["photo_data"] = ""
        store.save_author(person_id, details, works)
        return jsonify(_author(person_id))

    def _photo(person):
        """Their photo as a data URI, fetched and kept the first time."""
        data_uri = person["photo_data"]
        if not data_uri and person["photo_url"]:
            raw = fetch_image(person["photo_url"])
            data_uri = make_data_uri(raw, (600, 800)) if raw else ""
            if data_uri:
                store.cache_person_photo(person["id"], data_uri)
        return data_uri

    @app.route("/api/authors/<person_id>/photo", methods=["GET"])
    def author_photo(person_id):
        person = store.get_person(person_id)
        if person is None:
            return _error("Author not found", 404)
        data_uri = _photo(person)
        return _image(data_uri) if data_uri else _error("No photo", 404)

    @app.route("/api/authors/<person_id>/portrait", methods=["GET"])
    def author_portrait(person_id):
        """The photo as a two-colour print."""
        person = store.get_person(person_id)
        if person is None:
            return _error("Author not found", 404)
        data_uri = _photo(person)
        printed = _print(data_uri) if data_uri else None
        if not printed:
            return _error("No photo", 404)
        return Response(printed, mimetype="image/jpeg", headers=_CACHE)

    @app.route("/api/works/<work_id>/cover", methods=["GET"])
    def work_cover(work_id):
        work = store.get_work(work_id)
        if work is None:
            return _error("Work not found", 404)
        data_uri = work["cover_data"]
        if not data_uri and work["cover_url"]:
            raw = fetch_image(work["cover_url"])
            data_uri = make_data_uri(raw, (300, 450)) if raw else ""
            if data_uri:
                store.cache_work_cover(work_id, data_uri)
        return _image(data_uri) if data_uri else _error("No cover", 404)

    @app.route("/api/works/<work_id>/add", methods=["POST"])
    def add_work(work_id):
        """Put a book from an author's list into the library: one James owns,
        wants, or has read without owning."""
        data = _body("status", "finished")
        status = data.get("status")
        if status not in storage.STATUSES:
            raise ValidationError("status must be owned, wishlist or not_owned")
        work = store.get_work(work_id)
        author = work and _author(work["person_id"])
        if not author:
            return _error("Work not found", 404)
        if any(r["item_ids"] for r in author["checklist"]
               if r["id"] == work_id):
            return _error("That one is already on your shelves", 409)
        # work_id ties the book to this entry, whatever titles look alike.
        return jsonify(store.create_item({
            "kind": "book", "title": work["title"], "creator": author["name"],
            "first_year": work["first_year"], "cover_url": work["cover_url"],
            "status": status, "work_id": work_id,
            "progress": "read" if data.get("finished") else ""})), 201

    @app.route("/api/works/<work_id>", methods=["PATCH"])
    def update_work(work_id):
        """Whether a work is part of the author's checklist."""
        data = _body("counts")
        if "counts" not in data:
            raise ValidationError("counts is required")
        if not store.set_work_counts(work_id, data["counts"]):
            return _error("Work not found", 404)
        return jsonify({"id": work_id, "counts": bool(data["counts"])})

    # -- bingo -----------------------------------------------------------------

    @app.route("/api/bingo/<month>", methods=["GET"])
    def bingo_card(month):
        """The month's card, dealt the first time it is asked for."""
        if not re.fullmatch(r"(19|20)\d\d-(0[1-9]|1[0-2])", month):
            return _error("The month must be YYYY-MM", 400)
        items = store.list_items()
        squares = store.get_bingo_card(month)
        if squares is None:
            squares = bingo.deal(month, items)
            if items:       # an empty library's card isn't worth keeping
                squares = store.save_bingo_card(month, squares)
        return jsonify(bingo.evaluate(
            month, squares, items, store.list_log(), store.list_loans()))
