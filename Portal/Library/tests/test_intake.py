"""Tests for photo intake: upload -> agent proposals -> review -> catalogue.

Run from Portal/Library:  python -m pytest tests/ -q
"""

import io
import json
import os
import sys
import zipfile

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as app_module  # noqa: E402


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


def jpeg_bytes(size=(800, 600), colour=(90, 60, 30), exif=None):
    buf = io.BytesIO()
    img = Image.new("RGB", size, colour)
    if exif is not None:
        img.save(buf, format="JPEG", exif=exif)
    else:
        img.save(buf, format="JPEG")
    return buf.getvalue()


def upload(client, raw=None, filename="shelf.jpg", **form):
    data = {"photos": (io.BytesIO(raw if raw is not None else jpeg_bytes()),
                       filename)}
    data.update(form)
    return client.post("/api/intake/photos", data=data,
                       content_type="multipart/form-data")


def upload_one(client, **kwargs):
    resp = upload(client, **kwargs)
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["photos"][0]


def post_proposals(client, photo_id, proposals, agent_note="done", headers=None):
    return client.post(
        f"/api/intake/photos/{photo_id}/proposals",
        json={"agent_note": agent_note, "proposals": proposals},
        headers=headers or {})


# -- upload -------------------------------------------------------------------


def test_upload_strips_exif_and_resizes(client, tmp_path):
    exif = Image.Exif()
    exif[271] = "TestCamera"          # Make
    exif[315] = "Secret Artist"       # Artist
    raw = jpeg_bytes(size=(3000, 2000), exif=exif.tobytes())
    photo = upload_one(client, raw=raw, hint="CD rack, top shelf",
                       default_kind="music", default_location="CD rack")
    assert photo["status"] == "pending"
    assert photo["hint"] == "CD rack, top shelf"
    assert photo["default_kind"] == "music"
    assert max(photo["width"], photo["height"]) == 2048

    stored = list((tmp_path / "photos").glob("*.jpg"))
    assert len(stored) == 1
    with Image.open(stored[0]) as img:
        assert max(img.size) == 2048
        assert not dict(img.getexif())   # EXIF (incl. GPS) stripped

    listing = client.get("/api/intake/photos").get_json()
    assert listing["counts"]["pending"] == 1
    assert listing["photos"][0]["id"] == photo["id"]


def test_upload_dedupe_by_hash(client):
    raw = jpeg_bytes()
    first = upload_one(client, raw=raw)
    resp = upload(client, raw=raw, filename="same-photo-again.jpg")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["photos"] == []
    assert data["duplicates"][0]["id"] == first["id"]
    assert data["duplicates"][0]["duplicate"] is True
    assert len(client.get("/api/intake/photos").get_json()["photos"]) == 1


def test_upload_rejects_non_image_and_heic(client):
    resp = upload(client, raw=b"not an image at all", filename="notes.txt")
    assert resp.status_code == 400
    assert "Not a readable image" in resp.get_json()["errors"][0]["error"]

    resp = upload(client, raw=b"\x00\x00\x00\x18ftypheic",
                  filename="IMG_0001.HEIC")
    assert resp.status_code == 400
    assert "Most Compatible" in resp.get_json()["errors"][0]["error"]


def test_upload_oversize_and_too_many(client, monkeypatch):
    monkeypatch.setattr(app_module, "MAX_PHOTO_BYTES", 1000)
    resp = upload(client, raw=jpeg_bytes(size=(1200, 900)))
    assert resp.status_code == 400
    assert "15 MB" in resp.get_json()["errors"][0]["error"]

    monkeypatch.setattr(app_module, "MAX_PHOTO_BYTES", 15 * 1024 * 1024)
    files = [(io.BytesIO(jpeg_bytes(colour=(i, i, i))), f"p{i}.jpg")
             for i in range(11)]
    resp = client.post("/api/intake/photos", data={"photos": files},
                       content_type="multipart/form-data")
    assert resp.status_code == 413


def test_upload_multiple_partial_errors(client):
    data = {"photos": [
        (io.BytesIO(jpeg_bytes()), "good.jpg"),
        (io.BytesIO(b"junk"), "bad.jpg"),
    ], "hint": "Shelf 2"}
    resp = client.post("/api/intake/photos", data=data,
                       content_type="multipart/form-data")
    assert resp.status_code == 201
    body = resp.get_json()
    assert len(body["photos"]) == 1
    assert len(body["errors"]) == 1
    assert body["photos"][0]["hint"] == "Shelf 2"


# -- auth ---------------------------------------------------------------------


def test_intake_auth_session_and_agent_token(make_client):
    _, client = make_client(LIBRARY_PASSWORD="hunter2",
                            LIBRARY_AGENT_TOKEN="agent-secret",
                            LIBRARY_SYNC_TOKEN="sync-secret")
    # Nothing is public.
    assert client.post("/api/intake/photos", data={}).status_code == 401
    assert client.get("/api/intake/photos").status_code == 401
    assert client.get("/api/intake/pending").status_code == 401
    assert client.get("/api/intake/export.zip").status_code == 401

    # Agent token works for agent endpoints, not for upload/review.
    agent = {"Authorization": "Bearer agent-secret"}
    assert client.get("/api/intake/pending", headers=agent).status_code == 200
    assert client.post("/api/intake/photos", data={},
                       headers=agent).status_code == 401
    assert client.get("/api/intake/photos", headers=agent).status_code == 401
    assert client.get(
        "/api/intake/pending",
        headers={"Authorization": "Bearer wrong"}).status_code == 401

    # Session works for everything.
    client.post("/login", data={"password": "hunter2"})
    photo = upload_one(client)
    assert client.get(photo["file_url"]).status_code == 200
    assert client.get("/api/intake/pending").status_code == 200

    # Logged out again: photo file needs session OR agent token.
    client.post("/logout")
    assert client.get(photo["file_url"]).status_code == 401
    assert client.get(photo["file_url"], headers=agent).status_code == 200


def test_agent_token_falls_back_to_sync_token(make_client):
    _, client = make_client(LIBRARY_PASSWORD="hunter2",
                            LIBRARY_SYNC_TOKEN="sync-secret")
    assert client.get(
        "/api/intake/pending",
        headers={"Authorization": "Bearer sync-secret"}).status_code == 200


def test_photo_file_no_traversal(client):
    photo = upload_one(client)
    assert client.get(photo["file_url"]).mimetype == "image/jpeg"
    assert client.get("/api/intake/photos/../../etc/file").status_code in (
        404, 308)
    assert client.get("/api/intake/photos/nope/file").status_code == 404


# -- agent proposals ------------------------------------------------------------


def test_pending_manifest_includes_catalogue(client):
    client.post("/api/items", json={
        "kind": "book", "title": "Existing Book", "creator": "Author"})
    photo = upload_one(client, hint="Bookcase")
    manifest = client.get("/api/intake/pending").get_json()
    assert [p["id"] for p in manifest["photos"]] == [photo["id"]]
    assert manifest["photos"][0]["file_url"].endswith("/file")
    assert manifest["catalogue"][0]["title"] == "Existing Book"
    assert manifest["catalogue_truncated"] is False


def test_proposals_defaults_duplicates_and_rerun(client):
    existing = client.post("/api/items", json={
        "kind": "music", "title": "Kind of Blue", "creator": "Miles Davis",
        "format": "CD"}).get_json()
    photo = upload_one(client, hint="CD rack", default_kind="music",
                       default_location="CD rack")
    resp = post_proposals(client, photo["id"], [
        {"title": "Kind of Blue", "creator": "Miles Davis", "format": "CD",
         "confidence": "high", "evidence": "spine: 'MILES DAVIS KIND OF BLUE'"},
        {"title": "Blue Train", "creator": "John Coltrane", "format": "CD",
         "confidence": "medium", "evidence": "spine: 'COLTRANE BLUE TRAIN'"},
    ], agent_note="Two shelves read; bottom glare.")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["photo"]["status"] == "proposed"
    assert body["duplicates_flagged"] == 1
    proposals = {p["title"]: p for p in body["proposals"]}
    assert proposals["Kind of Blue"]["duplicate_of_item_id"] == existing["id"]
    assert proposals["Kind of Blue"]["duplicate_of"]["title"] == "Kind of Blue"
    assert proposals["Blue Train"]["duplicate_of_item_id"] is None
    # Photo defaults applied.
    assert proposals["Blue Train"]["kind"] == "music"
    assert proposals["Blue Train"]["location"] == "CD rack"

    # Approve one, then agent re-runs: pending replaced, approved kept.
    blue_train = proposals["Blue Train"]
    assert client.post(
        f"/api/intake/proposals/{blue_train['id']}/approve",
        json={}).status_code == 201
    resp = post_proposals(client, photo["id"], [
        {"title": "Giant Steps", "creator": "John Coltrane",
         "confidence": "low", "evidence": "partial spine"}])
    titles = {p["title"]: p["status"] for p in resp.get_json()["proposals"]}
    assert titles == {"Blue Train": "approved", "Giant Steps": "pending"}


def test_proposals_validation(client):
    photo = upload_one(client)
    assert post_proposals(client, photo["id"], [
        {"creator": "No Title"}]).status_code == 400
    assert post_proposals(client, photo["id"], [
        {"title": "X", "confidence": "certain"}]).status_code == 400
    assert post_proposals(client, photo["id"], [
        {"title": "X", "surprise": 1}]).status_code == 400
    assert post_proposals(client, photo["id"], [
        {"title": "X", "isbn": "9780140449267"}]).status_code == 400
    assert client.post(f"/api/intake/photos/{photo['id']}/proposals",
                       json={"proposals": "nope"}).status_code == 400
    assert post_proposals(client, "missing-photo", []).status_code == 404


# -- review ---------------------------------------------------------------------


def _photo_with_proposals(client, proposals):
    photo = upload_one(client)
    resp = post_proposals(client, photo["id"], proposals)
    assert resp.status_code == 200
    return photo, resp.get_json()["proposals"]


def test_approve_creates_item_with_edits(client):
    photo, proposals = _photo_with_proposals(client, [
        {"kind": "movie", "title": "Alien", "format": "DVD",
         "confidence": "medium", "evidence": "case: 'ALIEN'"}])
    resp = client.post(
        f"/api/intake/proposals/{proposals[0]['id']}/approve",
        json={"format": "Blu-ray", "location": "Shelf 2", "year": 1979})
    assert resp.status_code == 201
    item = resp.get_json()["item"]
    assert item["format"] == "Blu-ray"        # edit honoured
    assert item["location"] == "Shelf 2"
    assert item["year"] == 1979
    assert item["source"] == "photo-intake"
    assert "intake photo" in item["notes"]
    # Photo done once nothing is pending.
    detail = client.get(f"/api/intake/photos/{photo['id']}").get_json()
    assert detail["photo"]["status"] == "done"
    assert detail["proposals"][0]["status"] == "approved"
    assert detail["proposals"][0]["created_item_id"] == item["id"]
    # Double-approve is a conflict, not a second copy.
    assert client.post(
        f"/api/intake/proposals/{proposals[0]['id']}/approve",
        json={}).status_code == 409


def test_approve_duplicate_409_then_force(client):
    client.post("/api/items", json={
        "kind": "book", "title": "Dune", "creator": "Frank Herbert"})
    _, proposals = _photo_with_proposals(client, [
        {"kind": "book", "title": "Dune", "creator": "Frank Herbert",
         "confidence": "high", "evidence": "spine: 'DUNE HERBERT'"}])
    resp = client.post(
        f"/api/intake/proposals/{proposals[0]['id']}/approve", json={})
    assert resp.status_code == 409
    assert resp.get_json()["duplicate_of"]["title"] == "Dune"
    assert len(client.get("/api/items").get_json()) == 1   # nothing created

    resp = client.post(
        f"/api/intake/proposals/{proposals[0]['id']}/approve",
        json={"force": True})
    assert resp.status_code == 201
    assert len(client.get("/api/items").get_json()) == 2   # second copy


def test_reject_and_approve_all_skips_duplicates(client):
    client.post("/api/items", json={
        "kind": "book", "title": "Dune", "creator": "Frank Herbert"})
    photo, proposals = _photo_with_proposals(client, [
        {"kind": "book", "title": "Dune", "creator": "Frank Herbert"},
        {"kind": "book", "title": "Neuromancer", "creator": "William Gibson"},
        {"kind": "book", "title": "Foundation", "creator": "Isaac Asimov"},
    ])
    by_title = {p["title"]: p for p in proposals}
    resp = client.post(
        f"/api/intake/proposals/{by_title['Foundation']['id']}/reject")
    assert resp.status_code == 200
    assert resp.get_json()["proposal"]["status"] == "rejected"

    result = client.post(
        f"/api/intake/photos/{photo['id']}/approve-all").get_json()
    assert result["approved"] == 1                 # Neuromancer only
    assert result["skipped_duplicates"] == 1       # Dune left pending
    assert result["photo"]["status"] == "proposed"  # Dune still to decide
    titles = [i["title"] for i in client.get("/api/items").get_json()]
    assert sorted(titles) == ["Dune", "Neuromancer"]


def test_delete_photo_keeps_approved_items(client, tmp_path):
    photo, proposals = _photo_with_proposals(client, [
        {"kind": "book", "title": "Kept Book"}])
    client.post(f"/api/intake/proposals/{proposals[0]['id']}/approve",
                json={})
    assert list((tmp_path / "photos").glob("*.jpg"))
    assert client.delete(f"/api/intake/photos/{photo['id']}").status_code == 200
    assert client.get(f"/api/intake/photos/{photo['id']}").status_code == 404
    assert not list((tmp_path / "photos").glob("*.jpg"))
    titles = [i["title"] for i in client.get("/api/items").get_json()]
    assert titles == ["Kept Book"]


# -- backup / export --------------------------------------------------------------


def test_backup_includes_intake_and_zip_export(client):
    photo, proposals = _photo_with_proposals(client, [
        {"kind": "book", "title": "Proposed Book",
         "evidence": "spine: 'PROPOSED BOOK'"}])
    backup = client.get("/api/backup").get_json()
    assert backup["intake"]["photos"][0]["id"] == photo["id"]
    assert backup["intake"]["proposals"][0]["title"] == "Proposed Book"
    assert "stored_filename" in backup["intake"]["photos"][0]

    resp = client.get("/api/intake/export.zip")
    assert resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp.data)) as archive:
        names = archive.namelist()
        assert "manifest.json" in names
        photo_names = [n for n in names if n.startswith("photos/")]
        assert len(photo_names) == 1
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["photos"][0]["id"] == photo["id"]
    assert manifest["photos"][0]["proposals"][0]["title"] == "Proposed Book"


def test_backup_import_restores_intake_metadata(make_client, tmp_path):
    _, client = make_client()
    photo, _ = _photo_with_proposals(client, [
        {"kind": "book", "title": "Proposed Book"}])
    backup = client.get("/api/backup").get_json()

    other = tmp_path / "other"
    other.mkdir()
    _, client2 = make_client(DATA_DIR=str(other))
    result = client2.post("/api/backup/import", json=backup).get_json()
    assert result["intake"] == {"photos": 1, "proposals": 1}
    listing = client2.get("/api/intake/photos").get_json()
    assert listing["photos"][0]["id"] == photo["id"]
    # Metadata restored, bytes are not (zip carries those): file 404s cleanly.
    assert client2.get(photo["file_url"]).status_code == 404


def test_standalone_export_excludes_intake(client):
    client.post("/api/items", json={"kind": "book", "title": "Real Book"})
    _photo_with_proposals(client, [
        {"kind": "book", "title": "Unapproved Proposal Title"}])
    html = client.get("/export/library.html?covers=0").get_data(as_text=True)
    assert "Real Book" in html
    assert "Unapproved Proposal Title" not in html
    assert "intake" not in html.lower()
