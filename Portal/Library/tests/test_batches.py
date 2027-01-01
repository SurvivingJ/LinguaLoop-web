"""Tests for photo batches: all books or all DVDs -> folder for Claude on the
desktop -> results loaded back -> review -> catalogue with covers.

Run from Portal/Library:  python -m pytest tests/ -q
"""

import io
import json
import os
import sqlite3
import subprocess
import sys
import zipfile

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as app_module  # noqa: E402

ISBN = "9780140449266"


@pytest.fixture()
def make_client(tmp_path):
    def _make(**config):
        config.setdefault("DATA_DIR", str(tmp_path / "data"))
        config.setdefault("TESTING", True)
        return app_module.create_app(config).test_client()
    return _make


@pytest.fixture()
def client(make_client):
    return make_client()


def image_bytes(colour=(90, 60, 30), size=(800, 600), fmt="JPEG"):
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format=fmt)
    return buf.getvalue()


def make_batch(client, kind="book", photos=1, location="Study"):
    resp = client.post("/api/intake/batches",
                       json={"kind": kind, "location": location})
    assert resp.status_code == 201, resp.get_json()
    batch = resp.get_json()
    add_photos(client, batch, photos)
    return batch


def add_photos(client, batch, count, start=0):
    for i in range(start, start + count):
        resp = client.post("/api/intake/photos", data={
            "photos": (io.BytesIO(image_bytes((i * 7 % 255, 90, 30))), "p.jpg"),
            "batch_id": batch["id"],
        }, content_type="multipart/form-data")
        assert resp.status_code == 201, resp.get_json()


def results_zip(batch, items, covers=None, folder="", **extra):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr(folder + "results.json", json.dumps(
            {"batch_id": batch["id"], "items": items, **extra}))
        for name, data in (covers or {}).items():
            archive.writestr(folder + name, data)
    return buf.getvalue()


def load_results(client, batch, raw):
    return client.post(
        f"/api/intake/batches/{batch['id']}/results",
        data={"results": (io.BytesIO(raw), "results.zip")},
        content_type="multipart/form-data")


def review(client, batch):
    return client.get(f"/api/intake/batches/{batch['id']}").get_json()


# -- making a batch -----------------------------------------------------------


def test_batch_needs_books_or_dvds(client):
    for body in ({}, {"kind": ""}, {"kind": "music"}, {"kind": "movie"}, []):
        assert client.post("/api/intake/batches", json=body).status_code == 400
    batch = make_batch(client, "dvd", photos=2)
    assert batch["kind"] == "dvd"
    photos = review(client, batch)["photos"]
    assert [p["seq"] for p in photos] == [1, 2]
    assert {p["default_kind"] for p in photos} == {"movie"}
    assert {p["default_location"] for p in photos} == {"Study"}


def test_photo_numbers_are_never_reused(client):
    batch = make_batch(client, photos=2)
    last = review(client, batch)["photos"][-1]
    client.delete(f"/api/intake/photos/{last['id']}")
    add_photos(client, batch, 1, start=5)
    assert [p["seq"] for p in review(client, batch)["photos"]] == [1, 3]


def test_upload_to_missing_batch_is_refused(client, tmp_path):
    resp = client.post("/api/intake/photos", data={
        "photos": (io.BytesIO(image_bytes()), "p.jpg"), "batch_id": "gone",
    }, content_type="multipart/form-data")
    assert resp.status_code == 404
    assert not list((tmp_path / "data").glob("photos/*"))


# -- the folder for Claude ----------------------------------------------------


@pytest.mark.parametrize("kind,says", [("book", "ISBN-13"),
                                       ("dvd", "digits under the barcode")])
def test_download_is_a_ready_folder(client, kind, says):
    batch = make_batch(client, kind, photos=2)
    resp = client.get(f"/api/intake/batches/{batch['id']}/download")
    assert resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp.data)) as archive:
        names = archive.namelist()
        folder = names[0].split("/")[0]
        assert {n[len(folder) + 1:] for n in names} == {
            "CLAUDE.md", "batch.json", "finish.py", "covers/",
            "photos/001.jpg", "photos/002.jpg"}
        brief = archive.read(f"{folder}/CLAUDE.md").decode()
        listing = json.loads(archive.read(f"{folder}/batch.json"))
        Image.open(io.BytesIO(archive.read(f"{folder}/photos/001.jpg"))).load()
    assert says in brief
    assert batch["id"] in brief and "{{" not in brief
    assert listing["batch_id"] == batch["id"] and listing["kind"] == kind
    assert [p["file"] for p in listing["photos"]] == ["001.jpg", "002.jpg"]


def test_second_download_has_only_new_photos(client):
    batch = make_batch(client, photos=1)
    load_results(client, batch, results_zip(
        batch, [{"photo": "001.jpg", "title": "Done"}]))
    add_photos(client, batch, 1, start=3)
    resp = client.get(f"/api/intake/batches/{batch['id']}/download")
    with zipfile.ZipFile(io.BytesIO(resp.data)) as archive:
        photos = [n for n in archive.namelist() if n.endswith(".jpg")]
    assert [os.path.basename(n) for n in photos] == ["002.jpg"]


def test_empty_batch_has_nothing_to_download(client):
    batch = make_batch(client, photos=0)
    assert client.get(
        f"/api/intake/batches/{batch['id']}/download").status_code == 400


# -- loading results ----------------------------------------------------------


def test_book_results_reach_the_catalogue_with_cover(client):
    batch = make_batch(client, photos=2)
    resp = load_results(client, batch, results_zip(batch, [{
        "photo": "001.jpg", "also_in": ["002.jpg"],
        "title": "The Odyssey", "author": "Homer",
        "published_date": "2003-01-30", "genre": "Epic poetry",
        "isbn": "0-14-044926-4", "format": "Paperback", "confidence": "high",
        "evidence": "front: 'THE ODYSSEY'",
        "looked_up": ["published_date", "isbn", "author"],
        "found_at": "https://openlibrary.org/books/OL1M",
        "edition_match": "guess", "cover_file": "covers/odyssey.png",
        "cover_match": "same",
    }], {"covers/odyssey.png": image_bytes(size=(1200, 1800), fmt="PNG")}))
    assert resp.status_code == 200, resp.get_json()
    summary = resp.get_json()
    assert (summary["loaded"], summary["covers"]) == (1, 1)
    assert summary["problems"] == summary["photos_without_results"] == []
    assert summary["batch"]["to_review"] == 1
    assert summary["batch"]["waiting"] == 0       # 002 is covered by also_in

    data = review(client, batch)
    assert "The Odyssey" in data["photos"][1]["agent_note"]
    proposal = data["proposals"][0]
    assert proposal["kind"] == "book" and proposal["isbn"] == ISBN
    assert proposal["looked_up"] == ["creator", "published_date", "isbn"]
    assert proposal["edition_match"] == "guess"
    assert proposal["cover_match"] == "same"
    assert client.get("/api/items").get_json() == []     # nothing yet

    item = client.post(f"/api/intake/proposals/{proposal['id']}/approve",
                       json={}).get_json()["item"]
    assert (item["creator"], item["year"], item["published_date"]) == (
        "Homer", 2003, "2003-01-30")
    assert item["genre"] == "Epic poetry" and item["location"] == "Study"
    head, encoded = item["cover_data"].split(",")
    assert head == "data:image/jpeg;base64"
    with Image.open(io.BytesIO(app_module.base64.b64decode(encoded))) as img:
        assert img.size == (300, 450)


def test_dvd_results_with_director_and_barcode(client):
    batch = make_batch(client, "dvd")
    resp = load_results(client, batch, results_zip(batch, [
        {"photo": "001.jpg", "title": "Alien", "director": "Ridley Scott",
         "published_date": "1979-05-25", "barcode": "9 321337 012345",
         "format": "DVD", "cover_match": "other",
         "cover_url": "https://upload.wikimedia.org/wikipedia/en/a.jpg"},
        {"photo": "001.jpg", "title": "The Wire: Season 2", "kind": "tv",
         "published_date": "2003-06"},
        {"photo": "001.jpg", "title": "A book", "kind": "book"},
    ]))
    assert resp.get_json()["problems"] == [
        "A book: kind must be movie or tv in this batch, left out"]
    result = client.post(
        f"/api/intake/batches/{batch['id']}/approve-all").get_json()
    assert result == {"approved": 2, "skipped_duplicates": 0}
    items = {i["title"]: i for i in client.get("/api/items").get_json()}
    alien = items["Alien"]
    assert (alien["kind"], alien["creator"], alien["barcode"]) == (
        "movie", "Ridley Scott", "9321337012345")
    assert alien["cover_url"].startswith("https://upload.wikimedia.org/")
    assert (items["The Wire: Season 2"]["kind"],
            items["The Wire: Season 2"]["year"]) == ("tv", 2003)


def test_bad_values_lose_the_value_not_the_item(client):
    batch = make_batch(client, photos=2)
    summary = load_results(client, batch, results_zip(batch, [
        {"photo": "001.jpg", "title": "Bad ISBN", "isbn": "9780140449267"},
        {"photo": "001.jpg", "title": "Odd cover site",
         "cover_url": "https://example.com/c.jpg"},
        {"photo": "001.jpg", "title": "Not a picture",
         "cover_file": "covers/x.jpg"},
        {"photo": "001.jpg", "title": "Missing cover",
         "cover_file": "../../etc/passwd"},
        {"photo": "009.jpg", "title": "Wrong photo"},
        {"photo": "001.jpg", "title": "Bad date", "published_date": "May 1990"},
        "nonsense",
    ], {"covers/x.jpg": b"<html>404</html>"})).get_json()
    assert summary["loaded"] == 4
    assert len(summary["problems"]) == 7
    assert summary["photos_without_results"] == ["002.jpg"]
    by_title = {p["title"]: p for p in review(client, batch)["proposals"]}
    assert set(by_title) == {"Bad ISBN", "Odd cover site", "Not a picture",
                             "Missing cover"}
    assert by_title["Bad ISBN"]["isbn"] == ""
    assert by_title["Odd cover site"]["cover_url"] == ""
    assert by_title["Not a picture"]["cover_data"] == ""


def test_unusable_results_are_refused_and_change_nothing(client):
    batch, other = make_batch(client), make_batch(client, photos=0)
    item = {"photo": "001.jpg", "title": "X"}
    empty_zip = io.BytesIO()
    zipfile.ZipFile(empty_zip, "w").close()
    for raw, says in (
            (b"hello", "results.zip"),
            (b"PK broken", "damaged"),
            (results_zip(other, [item]), "different batch"),
            (results_zip(batch, []), "no items"),
            (results_zip(batch, [{"photo": "001.jpg"}]), "Title is required"),
            (json.dumps({"batch_id": batch["id"]}).encode(), "list of items")):
        resp = load_results(client, batch, raw)
        assert resp.status_code == 400 and says in resp.get_json()["error"]
    assert review(client, batch)["batch"]["waiting"] == 1


def test_plain_json_and_rezipped_folder_both_load(client):
    batch = make_batch(client)
    item = {"photo": "photos/001.jpg", "title": "Plain"}
    raw = json.dumps({"batch_id": batch["id"], "items": [item]}).encode()
    assert load_results(client, batch, raw).get_json()["loaded"] == 1
    # Zipped by hand on a Mac: inside its folder, with a __MACOSX twin.
    raw = results_zip(batch, [{**item, "cover_file": "covers/a.jpg"}],
                      {"covers/a.jpg": image_bytes()}, folder="library-books/")
    buf = io.BytesIO(raw)
    with zipfile.ZipFile(buf, "a") as archive:
        archive.writestr("__MACOSX/results.json", "junk")
    assert load_results(client, batch, buf.getvalue()).get_json()["covers"] == 1


def test_loading_twice_replaces_pending_and_keeps_decisions(client):
    batch = make_batch(client)
    raw = results_zip(batch, [
        {"photo": "001.jpg", "title": "Approved"},
        {"photo": "001.jpg", "title": "Rejected"},
        {"photo": "001.jpg", "title": "Undecided"},
        {"photo": "001.jpg", "title": "吾輩は猫である"},
        {"photo": "001.jpg", "title": "雪国"},
    ])
    load_results(client, batch, raw)
    ids = {p["title"]: p["id"] for p in review(client, batch)["proposals"]}
    for title in ("Approved", "雪国"):
        client.post(f"/api/intake/proposals/{ids[title]}/approve", json={})
    client.post(f"/api/intake/proposals/{ids['Rejected']}/reject")
    summary = load_results(client, batch, raw).get_json()
    assert (summary["loaded"], summary["already_decided"]) == (2, 3)
    assert sorted((p["title"], p["status"])
                  for p in review(client, batch)["proposals"]) == sorted([
                      ("Approved", "approved"), ("Rejected", "rejected"),
                      ("Undecided", "pending"), ("雪国", "approved"),
                      ("吾輩は猫である", "pending")])


def test_edit_at_review_changes_date_and_drops_cover(client):
    batch = make_batch(client)
    load_results(client, batch, results_zip(batch, [
        {"photo": "001.jpg", "title": "X", "published_date": "1990-09-01",
         "cover_file": "covers/a.jpg", "cover_match": "other"},
    ], {"covers/a.jpg": image_bytes()}))
    proposal = review(client, batch)["proposals"][0]
    item = client.post(
        f"/api/intake/proposals/{proposal['id']}/approve",
        json={"published_date": "1991", "use_cover": False},
    ).get_json()["item"]
    assert (item["year"], item["published_date"]) == (1991, "")
    assert item["cover_data"] == item["cover_url"] == ""


def test_delete_batch_removes_photos_keeps_items(client, tmp_path):
    batch, kept = make_batch(client, photos=2), make_batch(client, photos=0)
    add_photos(client, kept, 1, start=9)
    load_results(client, batch, results_zip(
        batch, [{"photo": "001.jpg", "title": "Kept"}]))
    client.post(f"/api/intake/batches/{batch['id']}/approve-all")
    assert client.delete(f"/api/intake/batches/{batch['id']}").status_code == 200
    assert client.get(f"/api/intake/batches/{batch['id']}").status_code == 404
    assert len(list((tmp_path / "data" / "photos").glob("*"))) == 1
    assert [i["title"] for i in client.get("/api/items").get_json()] == ["Kept"]


# -- finish.py, as Claude runs it ---------------------------------------------


def test_finish_checks_then_packs_what_the_app_loads(client, tmp_path):
    batch = make_batch(client, photos=2)
    archive = zipfile.ZipFile(io.BytesIO(client.get(
        f"/api/intake/batches/{batch['id']}/download").data))
    archive.extractall(tmp_path)
    folder = tmp_path / archive.namelist()[0].split("/")[0]

    def finish():
        return subprocess.run([sys.executable, str(folder / "finish.py")],
                              capture_output=True, text=True, timeout=30)

    assert "not here yet" in finish().stderr
    item = {"photo": "001.jpg", "title": "X", "isbn": "9780140449267",
            "cover_file": "covers/x.jpg", "colour": "red", "genre": ["a"]}
    results = {"batch_id": batch["id"], "items": [item]}
    (folder / "results.json").write_text(json.dumps(results))
    run = finish()
    assert run.returncode == 1 and not (folder / "results.zip").exists()
    for says in ("check digit", "covers/x.jpg does not exist", "'colour'",
                 "genre must be text", "cover_match must say",
                 "002.jpg: no entry"):
        assert says in run.stdout

    del item["colour"], item["genre"]
    item.update(isbn=ISBN, cover_match="same")
    results["photo_notes"] = {"002.jpg": "Blurred, please retake"}
    (folder / "covers" / "x.jpg").write_bytes(image_bytes())
    (folder / "results.json").write_text(json.dumps(results))
    run = finish()
    assert run.returncode == 0, run.stdout + run.stderr
    assert "1 items from 2 photos" in run.stdout
    summary = load_results(
        client, batch, (folder / "results.zip").read_bytes()).get_json()
    assert (summary["loaded"], summary["covers"]) == (1, 1)
    assert summary["photos_without_results"] == summary["problems"] == []


# -- access, upgrades and neighbours ------------------------------------------


def test_batch_access(make_client):
    client = make_client(LIBRARY_PASSWORD="pw", LIBRARY_AGENT_TOKEN="agent")
    client.post("/login", data={"password": "pw"})
    batch = make_batch(client)
    client.post("/logout")
    url = f"/api/intake/batches/{batch['id']}"
    agent = {"Authorization": "Bearer agent"}
    assert client.get(url + "/download").status_code == 401
    assert client.post(url + "/results", data=b"{}").status_code == 401
    # An agent may fetch the folder and hand in results, nothing more.
    assert client.get(url + "/download", headers=agent).status_code == 200
    raw = json.dumps({"batch_id": batch["id"], "items": [
        {"photo": "001.jpg", "title": "X"}]})
    assert client.post(url + "/results", data=raw,
                       headers=agent).get_json()["loaded"] == 1
    assert client.post(url + "/approve-all", headers=agent).status_code == 401
    assert client.delete(url, headers=agent).status_code == 401


def test_old_database_is_upgraded_in_place(tmp_path, make_client):
    make_client()
    conn = sqlite3.connect(tmp_path / "data" / "library.db")
    conn.execute("DROP INDEX idx_intake_photos_batch")
    conn.execute("DROP TABLE intake_batches")
    for table, columns in app_module.storage._ADDED_COLUMNS.items():
        for column in columns:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    conn.execute("INSERT INTO items (id, title, year, created_at, updated_at) "
                 "VALUES ('a', 'Old book', 1999, '', '')")
    conn.execute("INSERT INTO intake_photos (id, stored_filename, created_at) "
                 "VALUES ('p', 'x.jpg', '')")
    conn.commit()
    conn.close()
    client = make_client()
    item = client.get("/api/items/a").get_json()
    assert (item["title"], item["year"], item["published_date"]) == (
        "Old book", 1999, "")
    make_batch(client)
    photos = client.get("/api/intake/photos").get_json()["photos"]
    assert {p["id"]: p["batch_id"] for p in photos}["p"] == ""


def test_backup_round_trip_and_old_backup(client, make_client, tmp_path):
    batch = make_batch(client)
    load_results(client, batch, results_zip(batch, [
        {"photo": "001.jpg", "title": "X", "looked_up": ["isbn"],
         "cover_file": "covers/a.jpg", "cover_match": "same"},
    ], {"covers/a.jpg": image_bytes()}))
    backup = client.get("/api/backup").get_json()
    fresh = make_client(DATA_DIR=str(tmp_path / "fresh"))
    assert fresh.post("/api/backup/import", json=backup).status_code == 200
    assert review(fresh, batch) == review(client, batch)

    # A backup from before batches has none of the new columns.
    intake = backup["intake"]
    del intake["batches"]
    for row in intake["photos"]:
        del row["batch_id"], row["seq"]
    for row in intake["proposals"]:
        for column in app_module.storage._ADDED_COLUMNS["intake_proposals"]:
            del row[column]
    older = make_client(DATA_DIR=str(tmp_path / "older"))
    resp = older.post("/api/backup/import", json=backup)
    assert resp.get_json()["intake"] == {"photos": 1, "proposals": 1}


def test_editing_an_item_keeps_its_stored_cover(client):
    cover = "data:image/jpeg;base64," + app_module.base64.b64encode(
        image_bytes()).decode()
    item = client.post("/api/items", json={
        "title": "X", "cover_data": cover, "spine_color": "#112233",
        "published_date": "1990-09-01"}).get_json()
    url = f"/api/items/{item['id']}"
    # The edit form sends every field, cover_url included.
    saved = client.patch(url, json={"genre": "New", "cover_url": "",
                                    "published_date": "1990-09-01"}).get_json()
    assert saved["cover_data"] == cover and saved["spine_color"] == "#112233"
    assert saved["published_date"] == "1990-09-01"
    saved = client.patch(url, json={"year": 1985}).get_json()
    assert (saved["year"], saved["published_date"]) == (1985, "")
    saved = client.patch(url, json={
        "cover_url": "https://covers.openlibrary.org/b/id/1-L.jpg"}).get_json()
    assert saved["cover_data"] == saved["spine_color"] == ""


@pytest.mark.parametrize("value,stored,year", [
    ("1965", "", 1965), ("1965-08", "1965-08", 1965),
    ("1965-08-01", "1965-08-01", 1965), ("", "", None)])
def test_published_date(client, value, stored, year):
    item = client.post("/api/items", json={
        "title": "X", "published_date": value}).get_json()
    assert (item["published_date"], item["year"]) == (stored, year)


@pytest.mark.parametrize("value", ["1965-13", "1965-02-30", "August 1965", "65"])
def test_published_date_rejects(client, value):
    assert client.post("/api/items", json={
        "title": "X", "published_date": value}).status_code == 400
