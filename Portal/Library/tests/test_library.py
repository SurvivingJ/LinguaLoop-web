"""Tests for the unified Portal/Library app.

Run from Portal/Library:  python -m pytest tests/ -q
Uses a temp data dir per test; external HTTP is mocked.
"""

import io
import json
import os
import sys

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as app_module  # noqa: E402
from isbn_utils import normalize_isbn  # noqa: E402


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


def add_item(client, **fields):
    payload = {"kind": "book", "title": "A Book"}
    payload.update(fields)
    resp = client.post("/api/items", json=payload)
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


# -- ISBN -----------------------------------------------------------------


@pytest.mark.parametrize("raw,expected", [
    ("9780140449266", "9780140449266"),
    ("978-0-14-044926-6", "9780140449266"),
    ("0140449264", "9780140449266"),          # ISBN-10 -> 13
    ("0-8044-2957-X", "9780804429573"),       # X check digit
    ("9780140449267", None),                  # bad checksum
    ("12345", None),
    ("", None),
    (None, None),
])
def test_normalize_isbn(raw, expected):
    assert normalize_isbn(raw) == expected


# -- CRUD -------------------------------------------------------------------


def test_crud_all_kinds(client):
    for kind in ("book", "movie", "tv", "music"):
        item = add_item(client, kind=kind, title=f"Title {kind}",
                        creator="Someone", year=2001, format="CD")
        assert item["kind"] == kind
        fetched = client.get(f"/api/items/{item['id']}").get_json()
        assert fetched["title"] == f"Title {kind}"
    items = client.get("/api/items").get_json()
    assert len(items) == 4
    books = client.get("/api/items?kind=book").get_json()
    assert len(books) == 1 and books[0]["author"] == "Someone"


def test_no_isbn_book_edit_and_delete(client):
    book = add_item(client, title="No ISBN Book", isbn="")
    resp = client.patch(f"/api/items/{book['id']}",
                        json={"location": "Shelf 2", "status": "wishlist"})
    assert resp.status_code == 200
    assert resp.get_json()["location"] == "Shelf 2"
    assert client.delete(f"/api/items/{book['id']}").status_code == 200
    assert client.get(f"/api/items/{book['id']}").status_code == 404


def test_isbn_normalised_and_deduped(client):
    book = add_item(client, isbn="0-14-044926-4")
    assert book["isbn"] == "9780140449266"
    resp = client.post("/api/items", json={
        "kind": "book", "title": "Dupe", "isbn": "9780140449266"})
    assert resp.status_code == 409


def test_manual_video_fields(client):
    film = add_item(client, kind="movie", title="Unrippable", format="Blu-ray",
                    location="Shelf 2", status="owned", genre="Drama",
                    notes="Region B")
    assert film["format"] == "Blu-ray"
    videos = client.get("/api/videos").get_json()
    assert [v["title"] for v in videos] == ["Unrippable"]


@pytest.mark.parametrize("payload", [
    {"kind": "book"},                                            # no title
    {"kind": "spaceship", "title": "X"},                         # bad kind
    {"kind": "book", "title": "X", "status": "borrowed"},        # bad status
    {"kind": "book", "title": "X", "year": "banana"},            # bad year
    {"kind": "book", "title": "X", "rating": 9},                 # bad rating
    {"kind": "book", "title": "X", "isbn": "9780140449267"},     # bad ISBN
    {"kind": "book", "title": "X", "cover_url": "javascript:alert(1)"},
    {"kind": "book", "title": "X", "surprise_field": 1},         # unknown
    {"kind": "book", "title": "x" * 501},                        # too long
    {"kind": "music", "title": "X", "barcode": "abc"},           # bad barcode
    {"kind": "book", "title": "X", "cover_data": "data:text/html;base64,AAAA"},
])
def test_validation_rejects_junk(client, payload):
    assert client.post("/api/items", json=payload).status_code == 400


def test_cover_search_limit_parsing(client):
    assert client.get("/api/cover-search?title=x&limit=banana").status_code == 400


# -- auth -------------------------------------------------------------------


def test_auth_off_by_default(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/items").status_code == 200


def test_password_auth(make_client):
    _, client = make_client(LIBRARY_PASSWORD="hunter2",
                            LIBRARY_SYNC_TOKEN="sync-secret")
    assert client.get("/health").status_code == 200
    resp = client.get("/")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]
    assert client.get("/api/items").status_code == 401
    assert client.get("/export/library.html").status_code == 401
    assert client.post("/login", data={"password": "wrong"}).status_code == 401
    resp = client.post("/login", data={"password": "hunter2"})
    assert resp.status_code == 302
    assert client.get("/api/items").status_code == 200


def test_sync_token_auth(make_client):
    _, client = make_client(LIBRARY_PASSWORD="hunter2",
                            LIBRARY_SYNC_TOKEN="sync-secret")
    payload = [{"kind": "movie", "title": "Film", "jellyfin_id": "jf1"}]
    assert client.post("/api/videos/sync", json=payload).status_code == 401
    assert client.post(
        "/api/videos/sync", json=payload,
        headers={"Authorization": "Bearer wrong"}).status_code == 401
    resp = client.post(
        "/api/videos/sync", json=payload,
        headers={"Authorization": "Bearer sync-secret"})
    assert resp.status_code == 200
    assert client.get(
        "/api/videos/sync-state",
        headers={"Authorization": "Bearer sync-secret"}).status_code == 200


# -- legacy migration ---------------------------------------------------------


def test_legacy_migration_with_watched_merge(tmp_path, make_client):
    (tmp_path / "books.json").write_text(json.dumps([
        {"title": "Legacy Book", "author": "An Author", "year": "1969",
         "isbn": "0-14-044926-4", "cover_url": "https://covers.openlibrary.org/b/id/1-L.jpg",
         "publisher": "Penguin", "page_count": 300},
        {"title": "No ISBN Legacy", "author": "Someone"},
    ]))
    (tmp_path / "videos.json").write_text(json.dumps([
        {"title": "Synced Film", "year": 1995, "jellyfin_id": "jf1",
         "type": "Movie", "cover_base64": "data:image/jpeg;base64,AAAA"},
        {"title": "Synced Show", "year": 2020, "jellyfin_id": "jf2",
         "type": "Series", "cover_base64": ""},
    ]))
    (tmp_path / "watched.json").write_text(json.dumps([
        {"id": "w1", "title": "synced film!", "year": "1995", "type": "Movie",
         "added_at": "2026-01-02T10:00:00+00:00"},
        {"id": "w2", "title": "Watched Elsewhere", "year": 2010,
         "type": "Movie", "added_at": "2026-02-03T10:00:00+00:00"},
    ]))
    _, client = make_client()
    items = client.get("/api/items").get_json()
    assert len(items) == 5  # 2 books + 2 videos + 1 unmatched watched
    by_title = {i["title"]: i for i in items}
    assert by_title["Legacy Book"]["isbn"] == "9780140449266"
    assert by_title["Legacy Book"]["creator"] == "An Author"
    film = by_title["Synced Film"]
    assert film["progress"] == "watched"
    assert film["finished_on"] == "2026-01-02"
    assert film["cover_data"].startswith("data:image/jpeg")
    elsewhere = by_title["Watched Elsewhere"]
    assert elsewhere["status"] == "not_owned"
    assert elsewhere["progress"] == "watched"
    # Legacy files untouched; a second app instance doesn't re-migrate.
    assert (tmp_path / "books.json").exists()
    _, client2 = make_client()
    assert len(client2.get("/api/items").get_json()) == 5


# -- Jellyfin sync --------------------------------------------------------------


def sync_payload(**overrides):
    entry = {"kind": "movie", "title": "Film", "creator": "Director",
             "year": 1995, "genre": "Drama", "jellyfin_id": "jf1",
             "image_tag": "tag1",
             "cover_base64": "data:image/jpeg;base64,AAAA"}
    entry.update(overrides)
    return [entry]


def test_sync_upsert_preserves_user_fields(client):
    assert client.post("/api/videos/sync", json=sync_payload()).get_json() == {
        "added": 1, "updated": 0, "missing": 0, "synced": 1, "logged": 0}
    film = client.get("/api/videos").get_json()[0]
    client.patch(f"/api/items/{film['id']}", json={
        "format": "Blu-ray", "location": "Shelf 2", "status": "wishlist",
        "notes": "mine", "progress": "watched", "rating": 4.5})
    # Re-sync with a new title and NO poster (unchanged): user fields and
    # the existing poster must survive.
    result = client.post("/api/videos/sync", json=sync_payload(
        title="Film (renamed)", cover_base64="")).get_json()
    assert result["updated"] == 1
    film = client.get("/api/videos").get_json()[0]
    assert film["title"] == "Film (renamed)"
    assert film["format"] == "Blu-ray"
    assert film["location"] == "Shelf 2"
    assert film["status"] == "wishlist"
    assert film["notes"] == "mine"
    assert film["progress"] == "watched"
    assert film["rating"] == 4.5
    assert film["cover_data"] == "data:image/jpeg;base64,AAAA"
    state = client.get("/api/videos/sync-state").get_json()
    assert state["jf1"] == {"image_tag": "tag1", "has_cover": True}


def test_sync_flags_missing_and_keeps_manual(client):
    manual = add_item(client, kind="movie", title="Manual Blu-ray",
                      format="Blu-ray")
    client.post("/api/videos/sync", json=sync_payload())
    result = client.post("/api/videos/sync", json=[]).get_json()
    assert result["missing"] == 1
    videos = {v["title"]: v for v in client.get("/api/videos").get_json()}
    assert videos["Film"]["jellyfin_present"] == 0      # flagged, not deleted
    assert videos["Manual Blu-ray"]["jellyfin_present"] is None
    assert client.get(f"/api/items/{manual['id']}").status_code == 200


def test_sync_rejects_bad_entries(client):
    assert client.post("/api/videos/sync", json={"nope": 1}).status_code == 400
    assert client.post("/api/videos/sync", json=[
        {"kind": "movie", "title": "No ID"}]).status_code == 400


# -- standalone export ------------------------------------------------------------


def _png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (40, 60), (120, 40, 40)).save(buf, format="PNG")
    return buf.getvalue()


class FakeResponse:
    def __init__(self, content=b"", json_data=None, content_type="image/png"):
        self.content = content
        self._json = json_data
        self.headers = {"Content-Type": content_type}

    def raise_for_status(self):
        pass

    def json(self):
        return self._json

    def iter_content(self, size):
        yield self.content


def test_export_standalone(client, monkeypatch):
    add_item(client, kind="book", title="Exported Book", creator="Author",
             cover_url="https://covers.openlibrary.org/b/id/1-L.jpg")
    add_item(client, kind="music", title="Exported Album", creator="Band",
             format="CD")
    monkeypatch.setattr(
        app_module.http_requests, "get",
        lambda url, **kw: FakeResponse(content=_png_bytes()))
    resp = client.get("/export/library.html")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Exported Book" in html and "Exported Album" in html
    assert "data:image/jpeg;base64," in html          # cover inlined
    assert "http://" not in html and "https://" not in html
    assert "covers.openlibrary.org" not in html       # no remote refs
    # Cover got cached in the store for next time.
    book = client.get("/api/items?kind=book").get_json()[0]
    assert book["cover_data"].startswith("data:image/jpeg")

    resp = client.get("/export/library.html?covers=0")
    html = resp.get_data(as_text=True)
    assert "data:image" not in html
    assert "Exported Book" in html


def test_export_escapes_script_breakout(client):
    add_item(client, title="</script><script>alert(1)</script>")
    html = client.get("/export/library.html?covers=0").get_data(as_text=True)
    assert "</script><script>alert(1)" not in html
    assert "<\\/script>" in html


# -- backup / restore ---------------------------------------------------------------


def test_backup_round_trip(make_client, tmp_path):
    _, client = make_client()
    add_item(client, title="Backup Book", location="Shelf 1")
    backup = client.get("/api/backup").get_json()
    assert backup["version"] == 2 and len(backup["items"]) == 1

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    _, client2 = make_client(DATA_DIR=str(other_dir))
    result = client2.post("/api/backup/import", json=backup).get_json()
    assert result["imported"] == 1
    items = client2.get("/api/items").get_json()
    assert items[0]["title"] == "Backup Book"
    assert items[0]["location"] == "Shelf 1"
    # Replace mode wipes first.
    result = client2.post("/api/backup/import?mode=replace",
                          json={"items": []}).get_json()
    assert result["imported"] == 0
    assert client2.get("/api/items").get_json() == []
    assert client2.post("/api/backup/import?mode=sideways",
                        json=backup).status_code == 400


# -- image proxy ----------------------------------------------------------------------


def test_proxy_allowlist(client, monkeypatch):
    assert client.get(
        "/api/proxy-image?url=https://evil.example.com/x.jpg").status_code == 400
    assert client.get(
        "/api/proxy-image?url=http://covers.openlibrary.org/x.jpg").status_code == 400
    monkeypatch.setattr(
        app_module.http_requests, "get",
        lambda url, **kw: FakeResponse(content=_png_bytes()))
    resp = client.get(
        "/api/proxy-image?url=https://covers.openlibrary.org/b/id/1-L.jpg")
    assert resp.status_code == 200
    assert resp.data == _png_bytes()


# -- music lookup -----------------------------------------------------------------------


def test_music_lookup_mocked(client, monkeypatch):
    def fake_get(url, **kwargs):
        assert "musicbrainz.org" in url
        assert "barcode" in url
        return FakeResponse(json_data={"releases": [{
            "id": "mbid-1",
            "title": "Kind of Blue",
            "date": "1959-08-17",
            "artist-credit": [{"name": "Miles Davis",
                               "artist": {"name": "Miles Davis"}}],
        }]}, content_type="application/json")

    monkeypatch.setattr(app_module.http_requests, "get", fake_get)
    resp = client.get("/api/music/lookup?barcode=5099749544927")
    assert resp.status_code == 200
    candidates = resp.get_json()["candidates"]
    assert candidates[0]["title"] == "Kind of Blue"
    assert candidates[0]["creator"] == "Miles Davis"
    assert candidates[0]["year"] == 1959
    assert candidates[0]["cover_url"].endswith("/release/mbid-1/front-250")
    assert client.get("/api/music/lookup?barcode=abc").status_code == 400
