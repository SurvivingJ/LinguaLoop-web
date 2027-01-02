"""Tests for what happens to things: the log, lending, things not owned,
separate discs, authors, filling in details and bingo.

Run from Portal/Library:  python -m pytest tests/ -q
External HTTP is mocked.
"""

import io
import json
import os
import sqlite3
import sys
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as app_module  # noqa: E402
import lookup  # noqa: E402
import matching  # noqa: E402


@pytest.fixture()
def make_client(tmp_path):
    def _make(**config):
        config.setdefault("DATA_DIR", str(tmp_path))
        config.setdefault("TESTING", True)
        flask_app = app_module.create_app(config)
        return flask_app, flask_app.test_client()
    return _make


@pytest.fixture()
def client(make_client):
    return make_client()[1]


def add(client, **fields):
    payload = {"kind": "book", "title": "A Book"}
    payload.update(fields)
    resp = client.post("/api/items", json=payload)
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def get(client, item):
    return client.get(f"/api/items/{item['id']}").get_json()


# -- names, titles, formats ---------------------------------------------------


def test_names_split_and_agree():
    assert matching.split_names("Neil Gaiman & Terry Pratchett") == [
        "Neil Gaiman", "Terry Pratchett"]
    assert matching.split_names("Martin Luther King, Jr.; bell hooks") == [
        "Martin Luther King, Jr.", "bell hooks"]
    assert matching.split_names("Kernighan and Ritchie") == [
        "Kernighan and Ritchie"]
    assert (matching.name_key("J. R. R. Tolkien")
            == matching.name_key("JRR Tolkien"))
    assert matching.name_key("Émile Zola") == matching.name_key("Emile Zola")
    assert matching.key("が") != matching.key("か")
    assert matching.normalise_format("bluray") == "Blu-ray"


# -- the log -------------------------------------------------------------------


def test_dates_are_optional_and_rereads_stack(client):
    book = add(client)
    assert book["progress"] == "" and book["times_finished"] == 0

    resp = client.post(f"/api/items/{book['id']}/log", json={})
    assert resp.status_code == 201
    assert resp.get_json()["progress"] == "in_progress"
    entry = resp.get_json()["log"][0]
    assert entry["started_on"] == "" and entry["finished_on"] == ""

    # Finished, date unknown.
    book = client.patch(f"/api/log/{entry['id']}",
                        json={"finished": True}).get_json()
    assert book["progress"] == "read" and book["times_finished"] == 1
    assert book["finished_on"] == ""

    # Read again, this time with both dates, one of them only a year.
    book = client.post(f"/api/items/{book['id']}/log", json={
        "started_on": "2026", "finished_on": "2026-03-04"}).get_json()
    assert book["times_finished"] == 2
    assert (book["started_on"], book["finished_on"]) == ("2026", "2026-03-04")

    newest = book["log"][0]["id"]
    book = client.delete(f"/api/log/{newest}").get_json()
    assert book["times_finished"] == 1


def test_log_rejects_bad_dates(client):
    book = add(client)
    for body in ({"finished_on": "yesterday"}, {"started_on": "2026-13-01"},
                 {"started_on": "2026-05-02", "finished_on": "2026-05-01"},
                 {"surprise": 1}):
        resp = client.post(f"/api/items/{book['id']}/log", json=body)
        assert resp.status_code == 400, body
    assert client.post("/api/items/nope/log", json={}).status_code == 404
    assert get(client, book)["log"] == []


def test_item_arrives_with_its_history(client):
    film = add(client, kind="movie", title="Seen", progress="watched",
               finished_on="2025-12-31")
    assert film["progress"] == "watched"
    assert film["finished_on"] == "2025-12-31"
    on_the_go = add(client, title="Now", started_on="2026-01-02")
    assert on_the_go["progress"] == "in_progress"


def test_progress_patch_writes_the_log_and_keeps_history(client):
    book = add(client)
    url = f"/api/items/{book['id']}"
    assert client.patch(url, json={"progress": "in_progress"}).get_json()[
        "progress"] == "in_progress"
    assert client.patch(url, json={"progress": "read"}).get_json()[
        "times_finished"] == 1
    # "Not started" drops a reading in progress, never a finished one.
    assert client.patch(url, json={"progress": ""}).get_json()[
        "times_finished"] == 1


# -- not owned -----------------------------------------------------------------


def test_things_not_owned(client):
    add(client, kind="movie", title="Mine")
    theirs = add(client, kind="movie", title="At the cinema",
                 status="not_owned", progress="watched")
    videos = [v["title"] for v in client.get("/api/videos").get_json()]
    assert videos == ["Mine"]
    watched = client.get("/api/watched").get_json()
    assert [w["title"] for w in watched] == ["At the cinema"]
    resp = client.post(f"/api/items/{theirs['id']}/loans",
                       json={"borrower": "Sam"})
    assert resp.status_code == 400


# -- the ledger --------------------------------------------------------------


def test_lend_and_get_back(client):
    book = add(client, title="Dune")
    url = f"/api/items/{book['id']}/loans"
    assert client.post(url, json={}).status_code == 400      # to whom?
    book = client.post(url, json={"borrower": "Sam"}).get_json()
    assert book["lent_to"] == "Sam" and book["lent_on"] == ""
    assert book["status"] == "owned"
    assert client.post(url, json={"borrower": "Kim"}).status_code == 409
    ledger = client.get("/api/loans?open=1").get_json()
    assert [(l["title"], l["borrower"]) for l in ledger] == [("Dune", "Sam")]

    book = client.post(f"/api/loans/{book['loan_id']}/return",
                       json={"returned_on": "2026-06-01"}).get_json()
    assert book["lent_to"] == ""
    assert book["loans"][0]["returned_on"] == "2026-06-01"
    assert client.get("/api/loans?open=1").get_json() == []
    assert len(client.get("/api/loans").get_json()) == 1

    assert client.delete(f"/api/items/{book['id']}").status_code == 200
    assert client.get("/api/loans").get_json() == []


def test_a_return_can_be_taken_back(client):
    book = add(client, title="Dune")
    url = f"/api/items/{book['id']}/loans"
    first = client.post(url, json={"borrower": "Sam"}).get_json()["loan_id"]
    client.post(f"/api/loans/{first}/return",
                json={"returned_on": "2026-06-01"})
    item = client.patch(f"/api/loans/{first}",
                        json={"returned": False}).get_json()
    assert item["lent_to"] == "Sam"
    assert item["loans"][0]["returned_on"] == ""

    # Not once it has gone out again: one copy, one borrower.
    client.post(f"/api/loans/{first}/return", json={})
    client.post(url, json={"borrower": "Kim"})
    resp = client.patch(f"/api/loans/{first}", json={"returned": False})
    assert resp.status_code == 409
    assert client.get(f"/api/items/{book['id']}").get_json()["lent_to"] == "Kim"


# -- one entry per disc ------------------------------------------------------


def _png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (40, 60), (20, 90, 40)).save(buf, format="PNG")
    return buf.getvalue()


def _propose(client, proposals):
    photo = client.post(
        "/api/intake/photos",
        data={"photos": (io.BytesIO(_png_bytes()), "shelf.png")},
        content_type="multipart/form-data").get_json()["photos"][0]
    resp = client.post(f"/api/intake/photos/{photo['id']}/proposals",
                       json={"proposals": proposals})
    assert resp.status_code == 200, resp.get_json()
    return {(p["title"], p["format"]): p for p in resp.get_json()["proposals"]}


def test_dvd_and_blu_ray_are_separate(client):
    add(client, kind="movie", title="Alien", format="DVD", year=1979)
    add(client, kind="movie", title="The Thing", format="Blu-ray", year=1951)
    found = _propose(client, [
        {"kind": "movie", "title": "Alien", "format": "blu ray", "year": 1979},
        {"kind": "movie", "title": "Alien", "format": "DVD", "year": 1979},
        {"kind": "movie", "title": "The Thing", "format": "Blu-ray",
         "year": 1982},
    ])
    assert not found[("Alien", "Blu-ray")]["duplicate_of_item_id"]
    assert found[("Alien", "DVD")]["duplicate_of_item_id"]
    assert not found[("The Thing", "Blu-ray")]["duplicate_of_item_id"]  # remake


def test_other_scripts_are_not_duplicates_of_each_other(client):
    add(client, title="こころ", creator="夏目漱石")
    found = _propose(client, [
        {"kind": "book", "title": "坊っちゃん", "creator": "夏目漱石"},
        {"kind": "book", "title": "こころ", "creator": "夏目漱石"},
    ])
    assert not found[("坊っちゃん", "")]["duplicate_of_item_id"]
    assert found[("こころ", "")]["duplicate_of_item_id"]


def test_page_count_survives_approval(client):
    found = _propose(client, [{
        "kind": "book", "title": "Emma", "creator": "Jane Austen",
        "page_count": 474, "publisher": "Penguin", "first_year": 1815}])
    proposal = found[("Emma", "")]
    item = client.post(
        f"/api/intake/proposals/{proposal['id']}/approve").get_json()["item"]
    assert (item["page_count"], item["publisher"], item["first_year"]) == (
        474, "Penguin", 1815)
    assert item["original_year"] == 1815


def test_batch_finish_script_takes_the_new_fields():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "batch_kit"))
    import finish
    item = {"photo": "001.jpg", "title": "Emma", "page_count": 474,
            "publisher": "Penguin", "first_year": 1815}
    assert finish.check_item(item, ["001.jpg"], "book") == []
    assert finish.check_item({**item, "page_count": "lots"}, ["001.jpg"],
                             "book")


# -- watched without typing -------------------------------------------------


def _sync(client, watch, jellyfin_id="jf1", kind="movie"):
    entry = {"kind": kind, "title": "Played", "jellyfin_id": jellyfin_id}
    if watch:
        entry["watch"] = watch
    resp = client.post("/api/videos/sync", json=[entry])
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["logged"], client.get("/api/items").get_json()[0]


def test_jellyfin_plays_are_logged_once(client):
    watch = {"finished": True, "finished_on": "2026-04-05"}
    logged, film = _sync(client, watch)
    assert logged == 1 and film["progress"] == "watched"
    assert film["finished_on"] == "2026-04-05"
    # A replay moves Jellyfin's date; nothing new is logged.
    logged, film = _sync(client, {"finished": True,
                                  "finished_on": "2026-09-09"})
    assert logged == 0 and film["times_finished"] == 1
    # Deleted by James: it stays deleted.
    entry = get(client, film)["log"][0]
    client.delete(f"/api/log/{entry['id']}")
    logged, film = _sync(client, watch)
    assert logged == 0 and film["times_finished"] == 0


def test_jellyfin_series_started_then_finished(client):
    logged, show = _sync(client, {"finished": False,
                                  "started_on": "2026-02-01"}, kind="tv")
    assert logged == 1 and show["progress"] == "in_progress"
    logged, show = _sync(client, {"finished": True, "started_on": "2026-02-01",
                                  "finished_on": "2026-03-01"}, kind="tv")
    assert logged == 1 and show["progress"] == "watched"
    assert len(get(client, show)["log"]) == 1


def test_sync_script_reads_what_was_played(monkeypatch):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "scripts"))
    import jellyfin_sync as script
    assert script.local_day("2026-04-05T12:00:00.0000000Z") == "2026-04-05"
    assert script.local_day(None) == ""
    assert script.watch_state({"Type": "Movie", "UserData": {}}, {}) is None
    series = {"Type": "Series", "Id": "s1", "UserData": {"Played": False}}
    assert script.watch_state(series, {}) is None
    assert script.watch_state(series, {"s1": ["2026-03-02", "2026-03-01"]}) \
        == {"finished": False, "started_on": "2026-03-01"}


def test_sync_rejects_a_bad_watch(client):
    resp = client.post("/api/videos/sync", json=[
        {"kind": "movie", "title": "X", "jellyfin_id": "jf",
         "watch": {"finished": True, "finished_on": "soon"}}])
    assert resp.status_code == 400


# -- filling in details ------------------------------------------------------


class FakeResponse:
    def __init__(self, json_data=None, content=b"", content_type="image/png"):
        self._json = json_data
        self.content = content
        self.headers = {"Content-Type": content_type}

    def raise_for_status(self):
        pass

    def json(self):
        return self._json

    def iter_content(self, size):
        yield self.content


def _open_library(url, **kwargs):
    parsed = urlparse(url)
    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    if parsed.hostname == "covers.openlibrary.org":
        return FakeResponse(content=_png_bytes())
    if parsed.hostname == "www.googleapis.com":
        return FakeResponse({"items": [{"volumeInfo": {
            "pageCount": 512, "publisher": "Penguin",
            "categories": ["Fiction"]}}]})
    if parsed.path == "/search/authors.json":
        return FakeResponse({"docs": [
            {"key": "OL999A", "name": "Jane Austen", "work_count": 1},
            {"key": "OL21594A", "name": "Jane Austen", "work_count": 900}]})
    if parsed.path == "/authors/OL21594A.json":
        return FakeResponse({"birth_date": "16 December 1775",
                             "death_date": "18 July 1817", "photos": [-1, 77]})
    if "author_key" in query:
        def doc(n, title, year, editions, cover=1, edition_title=None):
            return {"key": f"/works/OL{n}W", "title": title,
                    "first_publish_year": year, "cover_i": cover,
                    "edition_count": editions, "author_key": ["OL21594A"],
                    "editions": {"docs": [{"title": edition_title or title}]}}
        return FakeResponse({"docs": [
            doc(1, "Pride and Prejudice", 1813, 4000),
            doc(2, "Emma", 1815, 2500),
            doc(3, "Persuasion", 1817, 1800, cover=None),
            doc(4, "The Complete Novels", 1900, 500),
            doc(5, "A scrap", 1900, 4),
        ]})
    return FakeResponse({"docs": [{
        "first_publish_year": 1813, "number_of_pages_median": 400,
        "author_key": ["OL21594A"], "author_name": ["Jane Austen"]}]})


def test_enrich_fills_only_blanks(client, monkeypatch):
    monkeypatch.setattr(app_module.http_requests, "get", _open_library)
    book = add(client, title="Pride and Prejudice", creator="Jane Austen",
               isbn="9780141439518", publisher="Vintage")
    body = client.post(f"/api/items/{book['id']}/enrich").get_json()
    assert body["filled"] == ["first_year", "genre", "page_count"]
    assert body["item"]["page_count"] == 512
    assert body["item"]["publisher"] == "Vintage"
    assert body["item"]["first_year"] == 1813
    assert body["item"]["enriched_at"]
    # A new title makes the lookup stale.
    item = client.patch(f"/api/items/{book['id']}",
                        json={"title": "Emma"}).get_json()
    assert item["enriched_at"] == ""


def test_enrich_offline_records_nothing(client, monkeypatch):
    def down(url, **kwargs):
        raise OSError("offline")
    monkeypatch.setattr(app_module.http_requests, "get", down)
    book = add(client, creator="Jane Austen")
    assert client.post(f"/api/items/{book['id']}/enrich").status_code == 502
    assert get(client, book)["enriched_at"] == ""


def test_enrich_wont_guess_from_a_title_alone():
    assert lookup.book_facts({"title": "Home"}, lambda url: 1 / 0) == ({}, True)


def test_enrich_retries_when_one_service_was_down(client, monkeypatch):
    def only_google(url, **kwargs):
        if "googleapis" not in url:
            raise OSError("down")
        return _open_library(url)
    monkeypatch.setattr(app_module.http_requests, "get", only_google)
    book = add(client, creator="Jane Austen")
    body = client.post(f"/api/items/{book['id']}/enrich").get_json()
    assert "publisher" not in body["filled"]     # the title didn't match
    assert body["item"]["enriched_at"] == ""


# -- authors -------------------------------------------------------------------


def test_author_checklist(client, monkeypatch):
    monkeypatch.setattr(app_module.http_requests, "get", _open_library)
    add(client, title="Emma", creator="Jane Austen", format="Paperback",
        progress="read", page_count=474)
    add(client, title="Emma", creator="Jane Austen", format="Hardback")
    add(client, title="Pride & Prejudice (Penguin Classics)",
        creator="Jane Austen", isbn="9780141439518")
    add(client, kind="movie", title="Emma", creator="Autumn de Wilde")

    people = client.get("/api/authors").get_json()
    assert [p["name"] for p in people] == ["Jane Austen"]   # books only
    austen = people[0]
    assert (austen["books"], austen["read"], austen["fetched"]) == (2, 1, False)
    assert austen["pages_read"] == 474
    assert client.get("/api/authors?q=aust").get_json()
    assert client.get("/api/authors?q=woolf").get_json() == []

    resp = client.post(f"/api/authors/{austen['id']}/fetch")
    assert resp.status_code == 200, resp.get_json()
    author = resp.get_json()
    assert (author["birth_year"], author["death_year"]) == (1775, 1817)
    rows = {w["title"]: w for w in author["checklist"]}
    assert rows["Emma"]["state"] == "read" and len(rows["Emma"]["item_ids"]) == 2
    assert rows["Persuasion"]["state"] == "missing"
    assert rows["Persuasion"]["cover"] == ""
    assert not rows["The Complete Novels"]["counts"]        # a bundle
    assert not rows["A scrap"]["counts"]                    # barely published
    # "&" for "and" is a different title to us: tie it by hand.
    odd = author["other_books"][0]
    client.patch(f"/api/items/{odd['id']}", json={
        "work_id": rows["Pride and Prejudice"]["id"]})
    author = client.get(f"/api/authors/{austen['id']}").get_json()
    assert author["other_books"] == []
    assert (author["works"], author["works_read"]) == (3, 1)

    # Photo and covers are fetched once, then served from the library.
    assert client.get(author["photo"]).mimetype == "image/jpeg"
    cover = rows["Pride and Prejudice"]["cover"]
    assert cover.startswith("/api/works/")
    assert client.get(cover).mimetype == "image/jpeg"
    monkeypatch.setattr(app_module.http_requests, "get", None)
    assert client.get(author["photo"]).status_code == 200
    assert client.get(cover).status_code == 200

    # Taking a work off the list survives a refresh.
    monkeypatch.setattr(app_module.http_requests, "get", _open_library)
    persuasion = rows["Persuasion"]["id"]
    assert client.patch(f"/api/works/{persuasion}",
                        json={"counts": False}).status_code == 200
    author = client.post(f"/api/authors/{austen['id']}/fetch").get_json()
    again = {w["title"]: w for w in author["checklist"]}["Persuasion"]
    assert again["id"] == persuasion and not again["counts"]


def _austen(client, monkeypatch):
    """An owned Emma, and Austen's list and photo fetched."""
    monkeypatch.setattr(app_module.http_requests, "get", _open_library)
    add(client, title="Emma", creator="Jane Austen")
    person = client.get("/api/authors").get_json()[0]
    author = client.post(f"/api/authors/{person['id']}/fetch").get_json()
    return author, {w["title"]: w for w in author["checklist"]}


def test_author_portrait_is_a_print(client, monkeypatch):
    author, _ = _austen(client, monkeypatch)
    resp = client.get(f"/api/authors/{author['id']}/portrait")
    assert resp.mimetype == "image/jpeg"
    assert Image.open(io.BytesIO(resp.data)).size == (600, 750)
    add(client, title="Solaris", creator="Nobody Pictured")
    other = [p for p in client.get("/api/authors").get_json()
             if p["name"] == "Nobody Pictured"][0]
    assert client.get(f"/api/authors/{other['id']}/portrait").status_code == 404


def test_adding_a_book_from_the_authors_list(client, monkeypatch):
    author, rows = _austen(client, monkeypatch)
    url = f"/api/works/{rows['Persuasion']['id']}/add"
    resp = client.post(url, json={"status": "not_owned", "finished": True})
    assert resp.status_code == 201, resp.get_json()
    item = resp.get_json()
    assert (item["title"], item["creator"], item["status"]) == (
        "Persuasion", "Jane Austen", "not_owned")
    assert item["times_finished"] == 1
    assert item["work_id"] == rows["Persuasion"]["id"]
    author = client.get(f"/api/authors/{author['id']}").get_json()
    row = {w["title"]: w for w in author["checklist"]}["Persuasion"]
    assert (row["state"], row["item_ids"]) == ("read", [item["id"]])

    assert client.post(url, json={"status": "owned"}).status_code == 409
    assert client.post(url, json={"status": "borrowed"}).status_code == 400
    assert client.post("/api/works/nope/add",
                       json={"status": "owned"}).status_code == 404


def test_authors_follow_the_author_field(client):
    book = add(client, creator="Jane Austin")
    client.patch(f"/api/items/{book['id']}", json={"creator": "Jane Austen"})
    assert [p["name"] for p in client.get("/api/authors").get_json()] == [
        "Jane Austen"]
    client.delete(f"/api/items/{book['id']}")
    assert client.get("/api/authors").get_json() == []


def test_bibliography_as_open_library_really_sends_it():
    """Shapes seen live: translators listed as co-authors, translations under
    their original title, foreign editions filed as separate works."""
    def doc(title, editions, reads=0, authors=("OL1A",), language=("eng",),
            edition=None):
        return {"key": f"/works/{title}", "title": title, "edition_count": editions,
                "readinglog_count": reads, "author_key": list(authors),
                "language": list(language), "first_publish_year": 1914,
                "editions": {"docs": [edition or {"title": title,
                                                  "language": list(language)}]}}
    docs = [
        doc("Kokoro", 85, 174, authors=("OL1A", "OL2A", "OL3A", "OL4A")),
        doc("Sorekara", 5, edition={"title": "And then", "language": ["eng"]}),
        doc("Mrs. Dalloway", 400, edition={
            "title": "Mrs. Dalloway. Harbrace Modern Classics",
            "language": ["eng"]}),
        doc("Il cuore delle cose", 9, 40, language=("ita",)),
        doc("A School Reader", 5, 22, authors=("OL9A", "OL1A", "OL8A")),
        doc("1984 (adaptation)", 4, 500),
        doc("A pamphlet", 1),
    ]
    works = {w["title"]: w for w in lookup.author_works(
        "OL1A", lambda url: {"docs": docs}, born=1910)}
    assert set(works) == {"Kokoro", "And then", "Mrs. Dalloway",
                          "Il cuore delle cose", "1984", "A pamphlet"}
    assert works["And then"]["alt_title"] == "Sorekara"
    assert works["Mrs. Dalloway"]["alt_title"] == ""
    assert [t for t, w in works.items() if w["counts"]] == [
        "Kokoro", "And then", "Mrs. Dalloway"]
    assert works["Kokoro"]["first_year"] is None      # before they were born


def test_book_facts_when_the_author_is_stored_in_another_script():
    def get_json(url):
        if "search.json" in url:
            return {"docs": [{"title": "Kokoro", "author_name": ["夏目漱石"],
                              "first_publish_year": 1914,
                              "number_of_pages_median": 280,
                              "subject": ["Japan", "Fiction"]}]}
        return None                              # Google refuses
    facts, looked_up = lookup.book_facts(
        {"title": "Kokoro", "creator": "Natsume Soseki"}, get_json)
    assert facts == {"first_year": 1914, "page_count": 280, "genre": "Fiction"}
    assert looked_up


# -- bingo ---------------------------------------------------------------------


def test_bingo_card_ticks_itself(client):
    long_book = add(client, title="Middlemarch", creator="George Eliot",
                    page_count=880, first_year=1871, genre="Classic")
    add(client, kind="movie", title="Alien", year=1979, format="DVD",
        runtime_minutes=117)
    first = client.get("/api/bingo/2026-05").get_json()
    assert first["size"] == 4 and len(first["squares"]) == 16
    assert first["filled"] == 0

    client.post(f"/api/items/{long_book['id']}/log",
                json={"finished_on": "2026-05-20"})
    client.post(f"/api/items/{long_book['id']}/loans",
                json={"borrower": "Sam", "lent_on": "2026-05-21"})
    card = client.get("/api/bingo/2026-05").get_json()
    # The same squares as before; one finish fills at most one of them.
    assert [s["rule"] for s in card["squares"]] == [
        s["rule"] for s in first["squares"]]
    ledger = {"lend", "back"}
    finished = [s for s in card["squares"]
                if s["done"] and s["rule"] not in ledger]
    assert len(finished) == 1 and finished[0]["title"] == "Middlemarch"
    assert all(s["done"] for s in card["squares"] if s["rule"] == "lend")
    # Another month sees none of it.
    assert client.get("/api/bingo/2026-06").get_json()["filled"] == 0
    assert client.get("/api/bingo/may").status_code == 400


def test_bingo_fills_as_many_squares_as_it_can():
    import bingo
    squares = [{"rule": "book", "label": ""}, {"rule": "long_book", "label": ""},
               {"rule": "lend", "label": ""}, {"rule": "back", "label": ""}]
    items, log = [], []
    for n, pages in enumerate((900, 100)):
        items.append({"id": str(n), "kind": "book", "title": f"T{n}",
                      "year": None, "page_count": pages})
        log.append({"item_id": str(n), "finished": 1, "created_at": str(n),
                    "finished_on": f"2026-05-0{n + 1}", "started_on": ""})
    # The long book is finished first and fits both; it must take the square
    # only it can fill.
    card = bingo.evaluate("2026-05", squares, items, log, [])
    assert [s["title"] for s in card["squares"][:2]] == ["T1", "T0"]
    assert card["filled"] == 2 and card["lines"] == 1


# -- upgrading and restoring -------------------------------------------------

_OLD_ITEMS = """
CREATE TABLE items (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'book',
    format TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
    creator TEXT NOT NULL DEFAULT '', year INTEGER,
    genre TEXT NOT NULL DEFAULT '', location TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'owned',
    is_owned INTEGER NOT NULL DEFAULT 1,
    progress TEXT NOT NULL DEFAULT '',
    progress_date TEXT NOT NULL DEFAULT '', rating REAL,
    source TEXT NOT NULL DEFAULT 'manual', isbn TEXT NOT NULL DEFAULT '',
    barcode TEXT NOT NULL DEFAULT '', jellyfin_id TEXT NOT NULL DEFAULT '',
    external_ids TEXT NOT NULL DEFAULT '{}',
    cover_url TEXT NOT NULL DEFAULT '', cover_data TEXT NOT NULL DEFAULT '',
    spine_color TEXT NOT NULL DEFAULT '', publisher TEXT NOT NULL DEFAULT '',
    page_count INTEGER, overview TEXT NOT NULL DEFAULT '',
    runtime_minutes INTEGER, notes TEXT NOT NULL DEFAULT '',
    jellyfin_present INTEGER, image_tag TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
)
"""


def _old_database(path):
    conn = sqlite3.connect(path)
    conn.execute(_OLD_ITEMS)
    rows = [
        # title, status, is_owned, progress, progress_date
        ("Lent", "loaned", 1, "", ""),
        ("Seen elsewhere", "owned", 0, "watched", "2026-01-02"),
        ("Reading", "owned", 1, "in_progress", ""),
        ("Wanted", "wishlist", 1, "", ""),
    ]
    for n, (title, status, owned, progress, day) in enumerate(rows):
        conn.execute(
            "INSERT INTO items (id, title, creator, kind, status, is_owned, "
            "progress, progress_date, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (f"00000000-0000-0000-0000-00000000000{n}", title,
             "Jane Austen", "book", status, owned, progress, day,
             "2025-01-01", "2025-01-01"))
    conn.commit()
    conn.close()


def test_old_database_is_backed_up_and_converted(tmp_path, make_client):
    _old_database(tmp_path / "library.db")
    _, client = make_client()
    items = {i["title"]: i for i in client.get("/api/items").get_json()}
    assert len(items) == 4
    assert items["Lent"]["status"] == "owned"
    assert items["Lent"]["lent_to"] == "someone"
    assert items["Seen elsewhere"]["status"] == "not_owned"
    assert items["Seen elsewhere"]["finished_on"] == "2026-01-02"
    assert items["Reading"]["progress"] == "in_progress"
    assert items["Wanted"]["status"] == "wishlist"
    assert [p["books"] for p in client.get("/api/authors").get_json()] == [4]

    new = sqlite3.connect(tmp_path / "library.db")
    columns = {r[1] for r in new.execute("PRAGMA table_info(items)")}
    assert "is_owned" not in columns and "progress_date" not in columns
    new.close()
    kept = sqlite3.connect(tmp_path / "library.db.before-upgrade")
    assert kept.execute("SELECT COUNT(*) FROM items WHERE status='loaned'"
                        ).fetchone()[0] == 1
    kept.close()
    # Opening it again changes nothing.
    _, again = make_client()
    assert len(again.get("/api/loans").get_json()) == 1


def test_backup_carries_history(make_client, tmp_path):
    _, client = make_client()
    book = add(client, title="Emma", creator="Jane Austen",
               finished_on="2026-02-02")
    client.post(f"/api/items/{book['id']}/loans", json={"borrower": "Sam"})
    client.get("/api/bingo/2026-02")
    backup = client.get("/api/backup").get_json()
    assert backup["version"] == 2

    other = tmp_path / "other"
    other.mkdir()
    _, restored = make_client(DATA_DIR=str(other))
    for _attempt in range(2):           # twice adds nothing
        resp = restored.post("/api/backup/import", json=backup)
        assert resp.status_code == 200, resp.get_json()
    item = get(restored, book)
    assert item["finished_on"] == "2026-02-02" and item["lent_to"] == "Sam"
    assert len(item["log"]) == 1 and len(item["loans"]) == 1
    assert restored.get("/api/bingo/2026-02").get_json()["squares"] \
        == client.get("/api/bingo/2026-02").get_json()["squares"]

    damaged = json.loads(json.dumps(backup))
    damaged["log"][0]["finished_on"] = ["nonsense"]
    assert restored.post("/api/backup/import",
                         json=damaged).status_code == 400


def test_version_1_backup_still_loads(client):
    backup = {"version": 1, "items": [{
        "id": "11111111-1111-1111-1111-111111111111", "kind": "movie",
        "title": "Old", "status": "loaned", "is_owned": 1,
        "progress": "watched", "progress_date": "2025-05-05"}]}
    for _attempt in range(2):
        assert client.post("/api/backup/import",
                           json=backup).status_code == 200
    item = client.get(
        "/api/items/11111111-1111-1111-1111-111111111111").get_json()
    assert item["status"] == "owned" and item["lent_to"] == "someone"
    assert item["finished_on"] == "2025-05-05"
    assert len(item["log"]) == 1 and len(item["loans"]) == 1
