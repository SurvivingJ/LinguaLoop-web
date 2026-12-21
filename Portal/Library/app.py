"""Library — personal catalogue of books, films/TV and music.

Hosted Flask manager (phone barcode scanning needs HTTPS) with a SQLite
store and a standalone library.html export for offline browsing.

Auth (deploy-safe): if LIBRARY_PASSWORD is set, the UI and API require a
session login; if LIBRARY_SYNC_TOKEN is set, the Jellyfin sync endpoints
accept it as a bearer token (a logged-in session also works). If neither is
set the app runs open for local development — set both before deploying.
"""

import base64
import hashlib
import hmac
import io
import os
import re
from datetime import timedelta
from urllib.parse import quote, urlparse

import requests as http_requests
from flask import (Flask, Response, jsonify, redirect, render_template,
                   request, session, url_for)

import storage
from export import build_library_html
from isbn_utils import normalize_isbn

USER_AGENT = "LinguaDojoLibrary/2.0 (personal catalogue)"

# Hosts the image proxy / cover inliner may fetch from.
COVER_HOST_SUFFIXES = (
    "covers.openlibrary.org",
    "books.google.com",
    "books.googleusercontent.com",
    "googleusercontent.com",
    "coverartarchive.org",
    "archive.org",
)
MAX_PROXY_BYTES = 5 * 1024 * 1024
MAX_COVER_DATA_CHARS = 3_000_000

_STRING_CAPS = {
    "format": 100, "title": 500, "creator": 500, "genre": 200,
    "location": 200, "progress_date": 32, "barcode": 32, "jellyfin_id": 128,
    "cover_url": 2000, "spine_color": 64, "publisher": 300,
    "overview": 5000, "notes": 5000, "image_tag": 256,
}
_ALIASES = {"author": "creator", "cover_base64": "cover_data",
            "provider_ids": "external_ids"}
_WRITABLE = set(_STRING_CAPS) | {
    "kind", "year", "status", "is_owned", "progress", "rating", "source",
    "isbn", "external_ids", "cover_data", "page_count", "runtime_minutes",
    "jellyfin_present",
}


class ValidationError(ValueError):
    pass


def _validate_string(field, value):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    value = value.strip()
    if len(value) > _STRING_CAPS[field]:
        raise ValidationError(f"{field} is too long")
    return value


def _validate_int(field, value, lo, hi):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be a number")
    try:
        number = int(str(value).strip()[:10])
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a number")
    if not lo <= number <= hi:
        raise ValidationError(f"{field} is out of range")
    return number


def validate_item_payload(data, partial=False):
    """Whitelist + type-check an item payload. Returns cleaned fields."""
    if not isinstance(data, dict):
        raise ValidationError("Expected a JSON object")
    data = dict(data)
    for alias, canonical in _ALIASES.items():
        if alias in data and canonical not in data:
            data[canonical] = data.pop(alias)
        else:
            data.pop(alias, None)
    # Legacy clients send these; they are derived, never stored from input.
    for derived in ("type", "added_at", "created_at", "updated_at"):
        data.pop(derived, None)

    unknown = set(data) - _WRITABLE - {"id"}
    if unknown:
        raise ValidationError(f"Unknown field(s): {', '.join(sorted(unknown))}")

    cleaned = {}
    if "id" in data:
        cleaned["id"] = data["id"]

    if "kind" in data or not partial:
        kind = str(data.get("kind") or "book").lower()
        if kind in ("series", "tv show"):
            kind = "tv"
        if kind == "movie" or kind in storage.KINDS:
            cleaned["kind"] = kind
        else:
            raise ValidationError("kind must be book, movie, tv or music")
    if "title" in data or not partial:
        title = _validate_string("title", data.get("title"))
        if not title:
            raise ValidationError("Title is required")
        cleaned["title"] = title
    for field in _STRING_CAPS:
        if field == "title":
            continue
        if field in data:
            cleaned[field] = _validate_string(field, data[field])

    if cleaned.get("cover_url"):
        parsed = urlparse(cleaned["cover_url"])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValidationError("cover_url must be an http(s) URL")
    if cleaned.get("spine_color") and not re.fullmatch(
            r"#[0-9a-fA-F]{6}|hsl\(\d{1,3},\s*\d{1,3}%,\s*\d{1,3}%\)",
            cleaned["spine_color"]):
        raise ValidationError("spine_color must be a hex or hsl colour")
    if cleaned.get("barcode") and not re.fullmatch(r"\d{8,14}", cleaned["barcode"]):
        raise ValidationError("barcode must be 8-14 digits")
    if cleaned.get("progress_date") and not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", cleaned["progress_date"]):
        raise ValidationError("progress_date must be YYYY-MM-DD")

    if "year" in data:
        cleaned["year"] = _validate_int("year", data["year"], 1000, 2100)
    if "page_count" in data:
        cleaned["page_count"] = _validate_int(
            "page_count", data["page_count"], 1, 100000)
    if "runtime_minutes" in data:
        cleaned["runtime_minutes"] = _validate_int(
            "runtime_minutes", data["runtime_minutes"], 1, 100000)
    if "rating" in data:
        value = data["rating"]
        if value is None or value == "":
            cleaned["rating"] = None
        else:
            try:
                rating = float(value)
            except (TypeError, ValueError):
                raise ValidationError("rating must be a number")
            if not 0 <= rating <= 5:
                raise ValidationError("rating must be between 0 and 5")
            cleaned["rating"] = rating
    if "status" in data:
        if data["status"] not in storage.STATUSES:
            raise ValidationError("status must be owned, wishlist or loaned")
        cleaned["status"] = data["status"]
    if "progress" in data:
        if data["progress"] not in storage.PROGRESS_VALUES:
            raise ValidationError("progress is not a recognised value")
        cleaned["progress"] = data["progress"]
    if "source" in data:
        if data["source"] not in storage.SOURCES:
            raise ValidationError("source is not a recognised value")
        cleaned["source"] = data["source"]
    if "is_owned" in data:
        cleaned["is_owned"] = 1 if data["is_owned"] in (1, True, "1") else 0
    if "jellyfin_present" in data:
        value = data["jellyfin_present"]
        cleaned["jellyfin_present"] = None if value is None else (1 if value else 0)
    if "isbn" in data:
        raw = data["isbn"]
        if raw in (None, ""):
            cleaned["isbn"] = ""
        else:
            normalised = normalize_isbn(raw)
            if normalised is None:
                raise ValidationError("isbn is not a valid ISBN")
            cleaned["isbn"] = normalised
    if "cover_data" in data:
        value = data["cover_data"] or ""
        if not isinstance(value, str) or len(value) > MAX_COVER_DATA_CHARS:
            raise ValidationError("cover_data is too large")
        if value and not re.match(
                r"data:image/(jpeg|png|webp|gif);base64,[A-Za-z0-9+/=]+$", value):
            raise ValidationError("cover_data must be a base64 image data URI")
        cleaned["cover_data"] = value
    if "external_ids" in data:
        value = data["external_ids"] or {}
        if not isinstance(value, dict) or len(value) > 20:
            raise ValidationError("external_ids must be a small object")
        cleaned_ids = {}
        for key, val in value.items():
            if not isinstance(key, str) or len(key) > 64:
                raise ValidationError("external_ids keys must be short strings")
            cleaned_ids[key] = str(val)[:256]
        cleaned["external_ids"] = cleaned_ids
    return cleaned


def cover_host_allowed(url):
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return any(host == suffix or host.endswith("." + suffix)
               for suffix in COVER_HOST_SUFFIXES)


def _fetch_cover_bytes(url):
    """Download a cover from an allowlisted host, capped. None on failure.

    Redirects are followed manually so every hop is re-checked against the
    allowlist (Cover Art Archive legitimately redirects to archive.org).
    """
    try:
        for _ in range(4):
            if not cover_host_allowed(url):
                return None
            resp = http_requests.get(
                url, timeout=8, stream=True, allow_redirects=False,
                headers={"User-Agent": USER_AGENT})
            if getattr(resp, "status_code", 200) in (301, 302, 303, 307, 308):
                url = resp.headers.get("Location", "")
                continue
            resp.raise_for_status()
            content_type = resp.headers.get("Content-Type", "")
            if not content_type.startswith("image/"):
                return None
            chunks, total = [], 0
            for chunk in resp.iter_content(65536):
                total += len(chunk)
                if total > MAX_PROXY_BYTES:
                    return None
                chunks.append(chunk)
            return b"".join(chunks)
        return None
    except Exception:
        return None


def _sniff_image_type(image_bytes):
    if image_bytes.startswith(b"\x89PNG"):
        return "image/png"
    if image_bytes.startswith(b"GIF8"):
        return "image/gif"
    if image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def _cover_data_uri(image_bytes):
    """Resize cover bytes to a small JPEG data URI (best-effort)."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(image_bytes))
        img.thumbnail((200, 300))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(
            buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def create_app(config=None):
    app = Flask(__name__)
    config = config or {}
    data_dir = config.get(
        "DATA_DIR",
        os.environ.get("DATA_DIR",
                       os.path.join(os.path.dirname(__file__), "data")))
    password = config.get("LIBRARY_PASSWORD",
                          os.environ.get("LIBRARY_PASSWORD", ""))
    sync_token = config.get("LIBRARY_SYNC_TOKEN",
                            os.environ.get("LIBRARY_SYNC_TOKEN", ""))
    secret = config.get("LIBRARY_SECRET_KEY",
                        os.environ.get("LIBRARY_SECRET_KEY", ""))
    if not secret:
        # Deterministic fallback so sessions survive restarts; set
        # LIBRARY_SECRET_KEY explicitly in production.
        secret = hashlib.sha256(
            f"library:{password}:{sync_token}".encode()).hexdigest()
    app.config.update(
        SECRET_KEY=secret,
        MAX_CONTENT_LENGTH=32 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get(
            "LIBRARY_COOKIE_SECURE", "").lower() in ("1", "true"),
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        LIBRARY_PASSWORD=password,
        LIBRARY_SYNC_TOKEN=sync_token,
        TESTING=bool(config.get("TESTING")),
    )
    store = storage.LibraryStore(data_dir)
    app.config["STORE"] = store
    if not password and not app.config["TESTING"]:
        app.logger.warning(
            "LIBRARY_PASSWORD is not set — the library is OPEN. "
            "Set LIBRARY_PASSWORD and LIBRARY_SYNC_TOKEN before deploying.")

    # -- auth -------------------------------------------------------------

    def logged_in():
        return bool(session.get("library_auth"))

    def bearer_ok():
        if not sync_token:
            return False
        header = request.headers.get("Authorization", "")
        return hmac.compare_digest(header, f"Bearer {sync_token}")

    @app.before_request
    def require_auth():
        if request.endpoint in ("health", "login", "static"):
            return None
        # Sync endpoints accept the bearer token instead of a session.
        if request.endpoint in ("sync_videos", "sync_state"):
            if bearer_ok() or logged_in() or (not sync_token and not password):
                return None
            return jsonify({"error": "Authentication required"}), 401
        if not password or logged_in():
            return None
        if request.path.startswith("/api/") or request.path.startswith("/export"):
            return jsonify({"error": "Authentication required"}), 401
        return redirect(url_for("login", next=request.path))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not password:
            return redirect(url_for("index"))
        error = ""
        if request.method == "POST":
            supplied = request.form.get("password", "")
            if hmac.compare_digest(supplied, password):
                session["library_auth"] = True
                session.permanent = True
                nxt = request.args.get("next") or "/"
                if not nxt.startswith("/") or nxt.startswith("//"):
                    nxt = "/"
                return redirect(nxt)
            error = "Wrong password."
        return render_template("login.html", error=error), (401 if error else 200)

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/")
    def index():
        return render_template("index.html", auth_enabled=bool(password))

    @app.route("/health")
    def health():
        return {"status": "healthy"}

    # -- items API ----------------------------------------------------------

    @app.route("/api/items", methods=["GET"])
    def list_items():
        kind = request.args.get("kind")
        if kind and kind not in storage.KINDS:
            return jsonify({"error": "Unknown kind"}), 400
        return jsonify(store.list_items(kind))

    @app.route("/api/items", methods=["POST"])
    def create_item():
        try:
            fields = validate_item_payload(request.get_json(silent=True))
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        fields.pop("id", None)
        if fields.get("isbn") and store.find_by_isbn(fields["isbn"]):
            return jsonify({"error": "Book with this ISBN already exists"}), 409
        return jsonify(store.create_item(fields)), 201

    @app.route("/api/items/<item_id>", methods=["GET"])
    def get_item(item_id):
        item = store.get_item(item_id)
        if item is None:
            return jsonify({"error": "Item not found"}), 404
        return jsonify(item)

    @app.route("/api/items/<item_id>", methods=["PATCH"])
    def update_item(item_id):
        try:
            fields = validate_item_payload(
                request.get_json(silent=True), partial=True)
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        fields.pop("id", None)
        # Changing the cover invalidates the extracted spine colour unless
        # the caller also supplied a fresh one.
        if "cover_url" in fields and "spine_color" not in fields:
            fields["spine_color"] = ""
            fields["cover_data"] = ""
        item = store.update_item(item_id, fields)
        if item is None:
            return jsonify({"error": "Item not found"}), 404
        return jsonify(item)

    @app.route("/api/items/<item_id>", methods=["DELETE"])
    def delete_item(item_id):
        if not store.delete_item(item_id):
            return jsonify({"error": "Item not found"}), 404
        return jsonify({"deleted": item_id})

    # -- legacy-shaped endpoints (kept working on the unified store) -------

    @app.route("/api/books", methods=["GET"])
    def get_books():
        return jsonify(store.list_items("book"))

    @app.route("/api/books", methods=["POST"])
    def add_book():
        data = request.get_json(silent=True)
        if isinstance(data, dict):
            data = {**data, "kind": "book"}
        try:
            fields = validate_item_payload(data)
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        fields.pop("id", None)
        if fields.get("isbn") and store.find_by_isbn(fields["isbn"]):
            return jsonify({"error": "Book with this ISBN already exists"}), 409
        return jsonify(store.create_item(fields)), 201

    def _book_by_isbn_or_id(identifier):
        normalised = normalize_isbn(identifier)
        if normalised:
            found = store.find_by_isbn(normalised)
            if found:
                return found
        return store.get_item(identifier)

    @app.route("/api/books/<identifier>/color", methods=["PATCH"])
    def update_book_color(identifier):
        data = request.get_json(silent=True) or {}
        try:
            fields = validate_item_payload(
                {"spine_color": data.get("spine_color", "")}, partial=True)
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        if not fields.get("spine_color"):
            return jsonify({"error": "spine_color is required"}), 400
        book = _book_by_isbn_or_id(identifier)
        if book is None:
            return jsonify({"error": "Book not found"}), 404
        store.update_item(book["id"], fields)
        return jsonify({"id": book["id"], "spine_color": fields["spine_color"]})

    @app.route("/api/books/<identifier>/cover", methods=["PATCH"])
    def update_book_cover(identifier):
        data = request.get_json(silent=True) or {}
        try:
            fields = validate_item_payload(
                {"cover_url": data.get("cover_url", "")}, partial=True)
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        if not fields.get("cover_url"):
            return jsonify({"error": "cover_url is required"}), 400
        book = _book_by_isbn_or_id(identifier)
        if book is None:
            return jsonify({"error": "Book not found"}), 404
        fields["spine_color"] = ""
        fields["cover_data"] = ""
        store.update_item(book["id"], fields)
        return jsonify({"id": book["id"], "cover_url": fields["cover_url"]})

    @app.route("/api/books/<identifier>", methods=["DELETE"])
    def delete_book(identifier):
        book = _book_by_isbn_or_id(identifier)
        if book is None:
            return jsonify({"error": "Book not found"}), 404
        store.delete_item(book["id"])
        return jsonify({"deleted": book["id"]})

    @app.route("/api/books/export")
    def export_books():
        resp = jsonify(store.list_items("book"))
        resp.headers["Content-Disposition"] = "attachment; filename=books.json"
        return resp

    @app.route("/api/videos", methods=["GET"])
    def get_videos():
        videos = [i for i in store.list_items()
                  if i["kind"] in ("movie", "tv") and i["is_owned"]]
        return jsonify(videos)

    @app.route("/api/watched", methods=["GET"])
    def get_watched():
        return jsonify([i for i in store.list_items()
                        if i["progress"] == "watched"])

    @app.route("/api/watched", methods=["POST"])
    def add_watched():
        data = request.get_json(silent=True)
        if isinstance(data, dict):
            kind = "tv" if str(data.get("type", "")).lower() in (
                "tv show", "mini-series", "anime", "series", "tv") else "movie"
            data = {k: v for k, v in data.items() if k != "type"}
            data.update({"kind": kind, "progress": "watched", "is_owned": 0})
        try:
            fields = validate_item_payload(data)
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        fields.pop("id", None)
        return jsonify(store.create_item(fields)), 201

    @app.route("/api/watched/<item_id>", methods=["DELETE"])
    def delete_watched(item_id):
        if not store.delete_item(item_id):
            return jsonify({"error": "Item not found"}), 404
        return jsonify({"deleted": item_id})

    # -- Jellyfin sync -------------------------------------------------------

    @app.route("/api/videos/sync-state", methods=["GET"])
    def sync_state():
        return jsonify(store.sync_state())

    @app.route("/api/videos/sync", methods=["POST"])
    def sync_videos():
        data = request.get_json(silent=True)
        if not isinstance(data, list):
            return jsonify({"error": "Expected a JSON array"}), 400
        if len(data) > 20000:
            return jsonify({"error": "Sync payload too large"}), 413
        incoming = []
        for entry in data:
            if not isinstance(entry, dict):
                return jsonify({"error": "Sync entries must be objects"}), 400
            entry = dict(entry)
            kind = str(entry.pop("kind", "") or "").lower()
            if kind not in ("movie", "tv"):
                kind = "tv" if str(entry.get("type", "")).lower() in (
                    "series", "tv") else "movie"
            entry["kind"] = kind
            entry["source"] = "jellyfin"
            try:
                fields = validate_item_payload(entry)
            except ValidationError as exc:
                return jsonify({"error": str(exc)}), 400
            if not fields.get("jellyfin_id"):
                return jsonify(
                    {"error": "Sync entries need a jellyfin_id"}), 400
            incoming.append(fields)
        return jsonify(store.sync_jellyfin(incoming))

    # -- cover search / music lookup -----------------------------------------

    @app.route("/api/cover-search")
    def cover_search():
        title = (request.args.get("title") or "").strip()[:200]
        author = (request.args.get("author") or "").strip()[:200]
        kind = (request.args.get("kind") or "book").strip().lower()
        try:
            limit = int(request.args.get("limit") or 10)
        except ValueError:
            return jsonify({"error": "limit must be a number"}), 400
        limit = max(1, min(limit, 40))
        if not title and not author:
            return jsonify({"error": "title or author is required"}), 400
        if kind == "music":
            return jsonify({"covers": _musicbrainz_covers(title, author, limit)})
        g_covers = _google_books_covers(title, author, limit=limit * 2)
        ol_covers = _openlibrary_covers(title, author, limit=limit * 2)
        merged = []
        for pair in zip(g_covers, ol_covers):
            merged.extend(pair)
        merged.extend(g_covers[len(ol_covers):])
        merged.extend(ol_covers[len(g_covers):])
        seen, out = set(), []
        for cover in merged:
            if cover["url"] in seen:
                continue
            seen.add(cover["url"])
            out.append(cover)
            if len(out) >= limit:
                break
        return jsonify({"covers": out})

    @app.route("/api/music/lookup")
    def music_lookup():
        barcode = (request.args.get("barcode") or "").strip()
        if not re.fullmatch(r"\d{8,14}", barcode):
            return jsonify({"error": "barcode must be 8-14 digits"}), 400
        candidates = _musicbrainz_barcode_lookup(barcode)
        return jsonify({"barcode": barcode, "candidates": candidates})

    # -- image proxy (allowlisted cover hosts only) ---------------------------

    @app.route("/api/proxy-image")
    def proxy_image():
        url = request.args.get("url", "")
        if not cover_host_allowed(url):
            return jsonify({"error": "Image host not allowed"}), 400
        image_bytes = _fetch_cover_bytes(url)
        if image_bytes is None:
            return jsonify({"error": "Failed to fetch image"}), 502
        return Response(image_bytes,
                        content_type=_sniff_image_type(image_bytes))

    # -- backup / restore / standalone export ---------------------------------

    @app.route("/api/backup")
    def backup():
        resp = jsonify(store.export_backup())
        resp.headers["Content-Disposition"] = (
            "attachment; filename=library-backup.json")
        return resp

    @app.route("/api/backup/import", methods=["POST"])
    def backup_import():
        data = request.get_json(silent=True)
        mode = request.args.get("mode", "merge")
        if mode not in ("merge", "replace"):
            return jsonify({"error": "mode must be merge or replace"}), 400
        raw_items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(raw_items, list):
            return jsonify({"error": "Expected a backup object or item list"}), 400
        if len(raw_items) > 50000:
            return jsonify({"error": "Backup too large"}), 413
        validated = []
        for entry in raw_items:
            try:
                fields = validate_item_payload(entry, partial=True)
            except ValidationError as exc:
                return jsonify({"error": f"Invalid item in backup: {exc}"}), 400
            if not fields.get("title"):
                return jsonify({"error": "Backup item missing title"}), 400
            # Preserve bookkeeping fields the validator treats as derived.
            for stamp in ("created_at", "updated_at"):
                if isinstance(entry, dict) and isinstance(entry.get(stamp), str):
                    fields[stamp] = entry[stamp][:64]
            validated.append(fields)
        return jsonify(store.import_backup(validated, mode=mode))

    @app.route("/export/library.html")
    def export_library_html():
        include_covers = request.args.get("covers", "1") not in ("0", "false")
        items = store.list_items()
        if include_covers:
            for item in items:
                if item["cover_data"] or not item["cover_url"]:
                    continue
                # Best-effort: fetch + resize + cache in cover_data so the
                # next export is fast and the file works offline.
                image_bytes = _fetch_cover_bytes(item["cover_url"])
                if image_bytes:
                    data_uri = _cover_data_uri(image_bytes)
                    if data_uri:
                        item["cover_data"] = data_uri
                        store.update_item(item["id"], {"cover_data": data_uri})
        html = build_library_html(items, include_covers=include_covers)
        return Response(html, mimetype="text/html", headers={
            "Content-Disposition": "attachment; filename=library.html"})

    return app


# -- external lookups ---------------------------------------------------------


def _google_books_covers(title, author, limit=20):
    parts = []
    if title:
        parts.append(f'intitle:"{title}"')
    if author:
        parts.append(f'inauthor:"{author}"')
    if not parts:
        return []
    url = ("https://www.googleapis.com/books/v1/volumes?q="
           + quote(" ".join(parts))
           + f"&maxResults={min(limit, 40)}&printType=books")
    try:
        resp = http_requests.get(url, timeout=8,
                                 headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        items = (resp.json() or {}).get("items") or []
    except Exception:
        return []
    covers = []
    for entry in items:
        volume = entry.get("volumeInfo", {}) or {}
        links = volume.get("imageLinks") or {}
        thumb = (links.get("extraLarge") or links.get("large")
                 or links.get("medium") or links.get("thumbnail")
                 or links.get("smallThumbnail") or "")
        if not thumb:
            continue
        thumb = thumb.replace("http:", "https:").replace("&edge=curl", "")
        covers.append({
            "url": thumb,
            "title": volume.get("title", ""),
            "author": ", ".join(volume.get("authors") or []),
            "source": "google",
        })
    return covers


def _openlibrary_covers(title, author, limit=20):
    if not (title or author):
        return []
    params = []
    if title:
        params.append(f"title={quote(title)}")
    if author:
        params.append(f"author={quote(author)}")
    params.append(f"limit={min(limit, 40)}")
    url = "https://openlibrary.org/search.json?" + "&".join(params)
    try:
        resp = http_requests.get(url, timeout=8,
                                 headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        docs = (resp.json() or {}).get("docs") or []
    except Exception:
        return []
    covers = []
    for doc in docs:
        cover_id = doc.get("cover_i")
        if not cover_id:
            continue
        covers.append({
            "url": f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg",
            "title": doc.get("title", ""),
            "author": ", ".join(doc.get("author_name") or []),
            "source": "openlibrary",
        })
    return covers


def _musicbrainz_releases(query, limit=10):
    url = ("https://musicbrainz.org/ws/2/release/?query="
           + quote(query) + f"&fmt=json&limit={max(1, min(limit, 25))}")
    try:
        resp = http_requests.get(url, timeout=10,
                                 headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        return (resp.json() or {}).get("releases") or []
    except Exception:
        return []


def _release_candidate(release, barcode=""):
    artists = []
    for credit in release.get("artist-credit") or []:
        if isinstance(credit, dict):
            artist = credit.get("artist") or {}
            name = credit.get("name") or artist.get("name") or ""
            if name:
                artists.append(name)
    date = str(release.get("date") or "")
    year = int(date[:4]) if date[:4].isdigit() else None
    mbid = release.get("id") or ""
    return {
        "kind": "music",
        "title": release.get("title") or "",
        "creator": ", ".join(artists),
        "year": year,
        "barcode": barcode or str(release.get("barcode") or ""),
        "format": "CD",
        "cover_url": (f"https://coverartarchive.org/release/{mbid}/front-250"
                      if mbid else ""),
        "external_ids": {"musicbrainz_release": mbid} if mbid else {},
        "source": "musicbrainz",
    }


def _musicbrainz_barcode_lookup(barcode):
    releases = _musicbrainz_releases(f"barcode:{barcode}", limit=10)
    return [_release_candidate(r, barcode) for r in releases if r.get("title")]


def _musicbrainz_covers(title, artist, limit=10):
    parts = []
    if title:
        parts.append(f'release:"{title}"')
    if artist:
        parts.append(f'artist:"{artist}"')
    if not parts:
        return []
    covers = []
    for release in _musicbrainz_releases(" AND ".join(parts), limit=limit):
        candidate = _release_candidate(release)
        if candidate["cover_url"]:
            covers.append({
                "url": candidate["cover_url"],
                "title": candidate["title"],
                "author": candidate["creator"],
                "source": "musicbrainz",
            })
    return covers


app = create_app()

if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=debug, host="0.0.0.0", port=port)
