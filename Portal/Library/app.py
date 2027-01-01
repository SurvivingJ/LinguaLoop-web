"""Library — personal catalogue of books, films/TV and music.

Hosted Flask manager (phone barcode scanning needs HTTPS) with a SQLite
store and a standalone library.html export for offline browsing.

Auth (deploy-safe): if LIBRARY_PASSWORD is set, the UI and API require a
session login; if LIBRARY_SYNC_TOKEN is set, the Jellyfin sync endpoints
accept it as a bearer token (a logged-in session also works). Photo-intake
agent endpoints accept LIBRARY_AGENT_TOKEN (falling back to the sync token)
or a session. If none are set the app runs open for local development —
set them before deploying.

Photo intake: James uploads shelf/rack photos; an agent he runs later
fetches pending photos, posts structured proposals, and James approves /
edits / rejects them in the UI. The app itself calls no LLM/vision API.
What happens to things afterwards (read, watched, lent, the author checklists
and the monthly bingo card) is routed in tracking.py.

Photos usually come in batches that are all books or all DVDs: a batch
downloads as a folder Claude can work through on the desktop, and its results
load back here (batches.py, batch_kit/). See AGENT_INTAKE.md for the brief for
an agent that uses the API instead.
"""

import base64
import hashlib
import hmac
import io
import json
import os
import re
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlparse

import requests as http_requests
from flask import (Flask, Response, jsonify, redirect, render_template,
                   request, send_file, session, url_for)

import batches
import storage
import tracking
from export import build_library_html
from isbn_utils import normalize_isbn
from matching import normalise_format
from tracking import check_order, clean_date

USER_AGENT = "LinguaDojoLibrary/2.0 (personal catalogue)"

# Hosts the image proxy / cover inliner may fetch from.
COVER_HOST_SUFFIXES = (
    "covers.openlibrary.org",
    "books.google.com",
    "books.googleusercontent.com",
    "googleusercontent.com",
    "coverartarchive.org",
    "archive.org",
    # Film and TV posters
    "upload.wikimedia.org",
    "image.tmdb.org",
    "m.media-amazon.com",
)
MAX_PROXY_BYTES = 5 * 1024 * 1024
MAX_COVER_DATA_CHARS = 3_000_000

_STRING_CAPS = {
    "format": 100, "title": 500, "creator": 500, "genre": 200,
    "location": 200, "barcode": 32, "jellyfin_id": 128,
    "cover_url": 2000, "spine_color": 64, "publisher": 300,
    "overview": 5000, "notes": 5000, "image_tag": 256, "work_id": 64,
}
_ALIASES = {"author": "creator", "cover_base64": "cover_data",
            "provider_ids": "external_ids"}
COVER_SIZE = (300, 450)          # covers kept from a batch's results
_WRITABLE = set(_STRING_CAPS) | {
    "kind", "year", "first_year", "status", "progress", "rating", "source",
    "isbn", "external_ids", "cover_data", "page_count", "runtime_minutes",
    "jellyfin_present", "published_date", "started_on", "finished_on",
}
# Sent back by clients that post what they were given; worked out, never stored
# from input.
_DERIVED = ("type", "added_at", "created_at", "updated_at", "enriched_at",
            "jellyfin_seen", "original_year", "times_finished", "loan_id",
            "lent_to", "lent_on", "log", "loans")


ValidationError = batches.ValidationError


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


def _validate_published_date(value):
    """-> (date, year). The date is kept only when it says more than the year
    (YYYY-MM or YYYY-MM-DD), and the year always agrees with it."""
    value = str(value or "").strip()
    if not value:
        return "", None
    match = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", value)
    try:
        year, month, day = (int(part or 1) for part in match.groups())
        datetime(year, month, day)
    except (AttributeError, ValueError):
        raise ValidationError(
            "published_date must be YYYY, YYYY-MM or YYYY-MM-DD")
    return ("" if len(value) == 4 else value,
            _validate_int("year", year, 1000, 2100))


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
    for derived in _DERIVED:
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

    if "format" in cleaned:
        cleaned["format"] = normalise_format(cleaned["format"])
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
    for field in ("started_on", "finished_on"):
        if field in data:
            cleaned[field] = clean_date(field, data[field])
    check_order(cleaned.get("started_on", ""), cleaned.get("finished_on", ""),
                "Finishing")

    if "first_year" in data:
        cleaned["first_year"] = _validate_int(
            "first_year", data["first_year"], 1000, 2100)
    if "year" in data:
        cleaned["year"] = _validate_int("year", data["year"], 1000, 2100)
    if "published_date" in data:
        date, year = _validate_published_date(data["published_date"])
        cleaned["published_date"] = date
        if year:
            cleaned["year"] = year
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
            raise ValidationError(
                "status must be owned, wishlist or not_owned")
        cleaned["status"] = data["status"]
    if "progress" in data:
        if data["progress"] not in storage.PROGRESS_VALUES:
            raise ValidationError("progress is not a recognised value")
        cleaned["progress"] = data["progress"]
    if "source" in data:
        if data["source"] not in storage.SOURCES:
            raise ValidationError("source is not a recognised value")
        cleaned["source"] = data["source"]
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


def _validate_watch(watch):
    """What the sync script says Jellyfin has played."""
    if not isinstance(watch, dict):
        raise ValidationError("watch must be an object")
    finished = bool(watch.get("finished"))
    return {
        "finished": finished,
        "started_on": clean_date("started_on", watch.get("started_on")),
        "finished_on": clean_date("finished_on", watch.get("finished_on"))
        if finished else "",
    }


def _backup_records(data):
    """The log, loans, authors, works and cards in a version 2 backup, typed
    so a damaged file is refused rather than half stored."""

    def text(row, field, cap=2000, required=False):
        value = row.get(field)
        value = "" if value is None else value
        if not isinstance(value, str) or len(value) > cap \
                or (required and not value):
            raise ValidationError(f"Backup {field} is not valid")
        return value

    def number(row, field):
        return _validate_int(field, row.get(field), 0, 10_000_000)

    def rows(name):
        found = data.get(name) or []
        if not isinstance(found, list) or len(found) > 200_000 \
                or not all(isinstance(r, dict) for r in found):
            raise ValidationError(f"Backup {name} is not a list of records")
        return found

    def stamped(row):
        return {f: text(row, f, 64) for f in ("created_at", "updated_at")}

    records = {
        "log": [{
            "id": text(r, "id", 64, True),
            "item_id": text(r, "item_id", 64, True),
            "started_on": clean_date("started_on", r.get("started_on")),
            "finished": 1 if r.get("finished") else 0,
            "finished_on": clean_date("finished_on", r.get("finished_on")),
            "source": text(r, "source", 32) or "manual", **stamped(r),
        } for r in rows("log")],
        "loans": [{
            "id": text(r, "id", 64, True),
            "item_id": text(r, "item_id", 64, True),
            "borrower": text(r, "borrower", 200),
            "lent_on": clean_date("lent_on", r.get("lent_on")),
            "returned": 1 if r.get("returned") else 0,
            "returned_on": clean_date("returned_on", r.get("returned_on")),
            "notes": text(r, "notes", 1000), **stamped(r),
        } for r in rows("loans")],
        "people": [{
            "id": text(r, "id", 64, True),
            "name_key": text(r, "name_key", 600, True),
            "ol_key": text(r, "ol_key", 64),
            "birth_year": number(r, "birth_year"),
            "death_year": number(r, "death_year"),
            "photo_url": text(r, "photo_url"),
            "works_fetched_at": text(r, "works_fetched_at", 64),
        } for r in rows("people")],
        "works": [{
            "id": text(r, "id", 64, True),
            "person_id": text(r, "person_id", 64, True),
            "title": text(r, "title", 500, True),
            "alt_title": text(r, "alt_title", 500),
            "first_year": number(r, "first_year"),
            "ol_key": text(r, "ol_key", 64),
            "cover_url": text(r, "cover_url"),
            "edition_count": number(r, "edition_count") or 0,
            "counts": 1 if r.get("counts") else 0,
            "created_at": text(r, "created_at", 64),
        } for r in rows("works")],
        "bingo": [],
    }
    for card in rows("bingo"):
        squares = card.get("squares")
        if not isinstance(squares, list) or not all(
                isinstance(q, dict) and isinstance(q.get("rule"), str)
                and isinstance(q.get("label"), str) for q in squares):
            raise ValidationError("Backup bingo card is not valid")
        records["bingo"].append(
            {"month": text(card, "month", 7, True), "squares": squares})
    return records


def _add_upgraded_records(records, item_id, log_entry, loan):
    """Ids come from the item's, so loading one backup twice adds nothing."""
    now = datetime.now(timezone.utc).isoformat()
    stamps = {"created_at": now, "updated_at": now}
    if log_entry:
        records["log"].append({
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, item_id + "/log")),
            "item_id": item_id, "source": "migrated",
            "started_on": _day_or_blank(log_entry["started_on"]),
            "finished": 1 if log_entry["finished"] else 0,
            "finished_on": _day_or_blank(log_entry["finished_on"]), **stamps})
    if loan:
        records["loans"].append({
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, item_id + "/loan")),
            "item_id": item_id, "borrower": "", "lent_on": "",
            "returned": 0, "returned_on": "", "notes": "", **stamps})


def _day_or_blank(value):
    try:
        return clean_date("date", value)
    except ValidationError:
        return ""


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


def _cover_data_uri(image_bytes, size=(200, 300)):
    """Resize cover bytes to a small JPEG data URI (best-effort)."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(image_bytes))
        img.thumbnail(size)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(
            buf.getvalue()).decode("ascii")
    except Exception:
        return ""


# -- photo intake -------------------------------------------------------------
#
# Upload -> queue -> agent proposals -> James reviews -> catalogue items.
# The app never calls an LLM/vision API; the "agent" is external (see
# AGENT_INTAKE.md) and authenticates with LIBRARY_AGENT_TOKEN.

MAX_PHOTO_BYTES = 15 * 1024 * 1024
MAX_PHOTOS_PER_REQUEST = 10
MAX_PHOTO_DIMENSION = 2048
MAX_PROPOSALS_PER_PHOTO = 500
PROPOSAL_FIELDS = ("kind", "title", "creator", "year", "format", "genre",
                   "location", "isbn", "barcode", "notes", "published_date",
                   "page_count", "publisher", "first_year")
_PROPOSAL_NUMBERS = ("year", "page_count", "first_year")
CONFIDENCE_VALUES = ("high", "medium", "low")
# What an agent adds to a proposal so James can judge it: which values it
# looked up rather than read off the photo, where, and whether the edition and
# the cover are the ones in the photo ("same") or only a likely one.
LOOKED_UP_FIELDS = ("title", "creator", "year", "published_date", "genre",
                    "isbn", "barcode", "format", "page_count", "publisher",
                    "first_year")
MATCH_VALUES = {"edition_match": ("same", "guess", ""),
                "cover_match": ("same", "other", "")}
AGENT_FIELDS = ("confidence", "evidence", "looked_up", "found_at",
                "cover_url", "edition_match", "cover_match")

_HEIC_ERROR = (
    "HEIC photo — the server can't decode it. On iPhone, set "
    "Settings → Camera → Formats → Most Compatible, or share/export the "
    "photo as JPEG, then upload again.")


def _process_photo_bytes(raw, original_filename, content_type):
    """Validate + normalise an uploaded photo.

    Returns (jpeg_bytes, width, height). Raises ValidationError with a
    user-facing message. Re-encoding strips EXIF (including GPS) and
    auto-orients; the long edge is capped so shelf photos stay legible
    for an agent without storing 12 MP originals.
    """
    name = (original_filename or "").lower()
    if name.endswith((".heic", ".heif")) or content_type in (
            "image/heic", "image/heif"):
        raise ValidationError(_HEIC_ERROR)
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise ValidationError("Pillow is not installed on the server")
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception:
        # A HEIC file with a .jpg name lands here too; mention both.
        raise ValidationError(
            "Not a readable image. If this is an iPhone HEIC photo, set "
            "Settings → Camera → Formats → Most Compatible, or share it "
            "as JPEG, then upload again.")
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        background = Image.new("RGB", img.size, (255, 255, 255))
        img = img.convert("RGBA")
        background.paste(img, mask=img.split()[-1])
        img = background
    else:
        img = img.convert("RGB")
    img.thumbnail((MAX_PHOTO_DIMENSION, MAX_PHOTO_DIMENSION))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue(), img.width, img.height


def _validate_proposal(entry, photo, batch_kind=None, cover_data=""):
    """Whitelist one agent proposal; apply the photo's defaults."""
    if not isinstance(entry, dict):
        raise ValidationError("Each proposal must be an object")
    unknown = set(entry) - set(PROPOSAL_FIELDS) - set(AGENT_FIELDS)
    if unknown:
        raise ValidationError(
            f"Unknown proposal field(s): {', '.join(sorted(unknown))}")
    payload = {k: entry[k] for k in PROPOSAL_FIELDS if k in entry}
    if not payload.get("kind") and photo.get("default_kind"):
        payload["kind"] = photo["default_kind"]
    if not payload.get("location") and photo.get("default_location"):
        payload["location"] = photo["default_location"]
    cleaned = validate_item_payload(payload)
    cleaned.pop("id", None)
    allowed = storage.BATCH_KINDS.get(batch_kind)
    if allowed and cleaned["kind"] not in allowed:
        raise ValidationError(
            f"kind must be {' or '.join(allowed)} in this batch")
    confidence = str(entry.get("confidence") or "medium").lower()
    if confidence not in CONFIDENCE_VALUES:
        raise ValidationError("confidence must be high, medium or low")
    text = {}
    for field in ("evidence", "found_at", "cover_url"):
        value = entry.get(field) or ""
        if not isinstance(value, str) or len(value) > 1000:
            raise ValidationError(f"{field} must be a short string")
        text[field] = value.strip()
    if text["cover_url"] and not cover_host_allowed(text["cover_url"]):
        raise ValidationError("cover_url is not on an allowed cover site")
    for field, values in MATCH_VALUES.items():
        text[field] = str(entry.get(field) or "").lower()
        if text[field] not in values:
            raise ValidationError(f"{field} must be {' or '.join(values[:2])}")
    looked_up = entry.get("looked_up") or []
    if not isinstance(looked_up, list):
        raise ValidationError("looked_up must be a list of field names")
    looked_up = {"creator" if name in ("author", "director") else name
                 for name in looked_up if isinstance(name, str)}
    return {**{k: cleaned.get(k, None if k in _PROPOSAL_NUMBERS else "")
               for k in PROPOSAL_FIELDS},
            **text, "confidence": confidence, "cover_data": cover_data,
            "looked_up": [f for f in LOOKED_UP_FIELDS if f in looked_up]}


def _photo_public(photo):
    """Photo dict safe to return (no server filesystem details)."""
    public = {k: photo.get(k) for k in (
        "id", "original_filename", "mime", "bytes", "width", "height",
        "hint", "default_kind", "default_location", "status", "agent_note",
        "batch_id", "seq", "created_at", "processed_at", "proposal_counts",
        "proposal_total")}
    public["file_url"] = f"/api/intake/photos/{photo['id']}/file"
    return public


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
    agent_token = config.get(
        "LIBRARY_AGENT_TOKEN",
        os.environ.get("LIBRARY_AGENT_TOKEN", "")) or sync_token
    secret = config.get("LIBRARY_SECRET_KEY",
                        os.environ.get("LIBRARY_SECRET_KEY", ""))
    if not secret:
        # Deterministic fallback so sessions survive restarts; set
        # LIBRARY_SECRET_KEY explicitly in production.
        secret = hashlib.sha256(
            f"library:{password}:{sync_token}".encode()).hexdigest()
    app.config.update(
        SECRET_KEY=secret,
        MAX_CONTENT_LENGTH=128 * 1024 * 1024,  # multi-photo intake uploads
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get(
            "LIBRARY_COOKIE_SECURE", "").lower() in ("1", "true"),
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        LIBRARY_PASSWORD=password,
        LIBRARY_SYNC_TOKEN=sync_token,
        LIBRARY_AGENT_TOKEN=agent_token,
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

    def bearer_ok(token=None):
        token = sync_token if token is None else token
        if not token:
            return False
        header = request.headers.get("Authorization", "")
        return hmac.compare_digest(header, f"Bearer {token}")

    @app.before_request
    def require_auth():
        if request.endpoint in ("health", "login", "static"):
            return None
        # Sync endpoints accept the bearer token instead of a session.
        if request.endpoint in ("sync_videos", "sync_state"):
            if bearer_ok() or logged_in() or (not sync_token and not password):
                return None
            return jsonify({"error": "Authentication required"}), 401
        # Photo-intake agent endpoints accept the agent token (falling back
        # to the sync token) or a logged-in session. Photo files are never
        # public: they need one of the two.
        if request.endpoint in ("intake_pending", "intake_post_proposals",
                                "intake_photo_file", "intake_export_zip",
                                "intake_batch_download",
                                "intake_batch_results"):
            if (bearer_ok(agent_token) or logged_in()
                    or (not agent_token and not password)):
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
        existing = store.get_item(item_id)
        if existing is None:
            return jsonify({"error": "Item not found"}), 404
        # A new year makes an older full date wrong.
        if ("year" in fields and "published_date" not in fields
                and existing["published_date"][:4] != str(fields["year"])):
            fields["published_date"] = ""
        # Changing the cover invalidates the stored image and the extracted
        # spine colour. The edit form sends cover_url on every save, so an
        # unchanged one must leave both alone.
        if ("cover_url" in fields and "spine_color" not in fields
                and fields["cover_url"] != existing["cover_url"]):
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
                  if i["kind"] in ("movie", "tv")
                  and i["status"] != "not_owned"]
        return jsonify(videos)

    @app.route("/api/watched", methods=["GET"])
    def get_watched():
        return jsonify([i for i in store.list_items()
                        if i["kind"] in ("movie", "tv")
                        and i["times_finished"]])

    @app.route("/api/watched", methods=["POST"])
    def add_watched():
        data = request.get_json(silent=True)
        if isinstance(data, dict):
            kind = "tv" if str(data.get("type", "")).lower() in (
                "tv show", "mini-series", "anime", "series", "tv") else "movie"
            data = {k: v for k, v in data.items() if k != "type"}
            data.update({"kind": kind, "progress": "watched",
                         "status": "not_owned"})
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
            watch = entry.pop("watch", None)
            try:
                fields = validate_item_payload(entry)
                if watch is not None:
                    fields["watch"] = _validate_watch(watch)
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
        records = _backup_records(data if isinstance(data, dict) else {})
        has_log = isinstance(data, dict) and "log" in data
        validated = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                return jsonify({"error": "Backup items must be objects"}), 400
            entry = dict(entry)
            # A version 1 backup (or a hand-made list) keeps ownership,
            # progress and loans on the item; move them into records.
            status, log_entry, loan = storage.upgrade_record(entry)
            old_shape = not has_log or "is_owned" in entry
            entry.pop("is_owned", None)
            entry.pop("progress_date", None)
            entry["status"] = status
            try:
                fields = validate_item_payload(entry, partial=True)
            except ValidationError as exc:
                return jsonify({"error": f"Invalid item in backup: {exc}"}), 400
            if not fields.get("title"):
                return jsonify({"error": "Backup item missing title"}), 400
            # Preserve bookkeeping fields the validator treats as derived.
            for stamp in ("created_at", "updated_at", "enriched_at",
                          "jellyfin_seen"):
                if isinstance(entry.get(stamp), str):
                    fields[stamp] = entry[stamp][:64]
            try:
                item_id = str(uuid.UUID(str(fields.get("id"))))
            except ValueError:
                item_id = str(uuid.uuid4())
            fields["id"] = item_id
            if old_shape:
                _add_upgraded_records(records, item_id, log_entry, loan)
            validated.append(fields)
        result = store.import_backup(validated, records, mode=mode)
        if isinstance(data, dict) and isinstance(data.get("intake"), dict):
            result["intake"] = store.import_intake(data["intake"], mode=mode)
        return jsonify(result)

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

    # -- photo intake ---------------------------------------------------------
    # Upload/review are session-authenticated (the global before_request);
    # agent endpoints + photo files accept the agent token (see require_auth).

    @app.route("/api/intake/photos", methods=["POST"])
    def intake_upload():
        files = []
        for field in ("photos", "photo", "file"):
            files.extend(f for f in request.files.getlist(field) if f.filename)
        if not files:
            return jsonify({"error": "No photo files in upload"}), 400
        if len(files) > MAX_PHOTOS_PER_REQUEST:
            return jsonify({
                "error": f"Too many photos: max {MAX_PHOTOS_PER_REQUEST} "
                         "per upload"}), 413
        hint = (request.form.get("hint") or "").strip()[:500]
        default_kind = (request.form.get("default_kind") or "").strip().lower()
        if default_kind and default_kind not in storage.KINDS:
            return jsonify({"error": "default_kind is not a recognised kind"}), 400
        default_location = (request.form.get("default_location") or "").strip()[:200]
        batch_id = (request.form.get("batch_id") or "").strip()
        if batch_id:
            batch = store.get_batch(batch_id)
            if batch is None:
                return jsonify({"error": "Batch not found"}), 404
            default_kind = storage.BATCH_KINDS[batch["kind"]][0]
            default_location = batch["location"]

        created, duplicates, errors = [], [], []
        for upload in files:
            raw = upload.read(MAX_PHOTO_BYTES + 1)
            if len(raw) > MAX_PHOTO_BYTES:
                errors.append({"filename": upload.filename,
                               "error": "Photo is larger than 15 MB"})
                continue
            sha256 = hashlib.sha256(raw).hexdigest()
            existing = store.find_photo_by_sha256(sha256)
            if existing is not None:
                duplicates.append({**_photo_public(existing),
                                   "duplicate": True})
                continue
            try:
                jpeg, width, height = _process_photo_bytes(
                    raw, upload.filename, upload.content_type or "")
            except ValidationError as exc:
                errors.append({"filename": upload.filename,
                               "error": str(exc)})
                continue
            stored_filename = f"{uuid.uuid4()}.jpg"
            path = os.path.join(store.photos_dir, stored_filename)
            tmp_path = path + ".tmp"
            with open(tmp_path, "wb") as fh:
                fh.write(jpeg)
            os.replace(tmp_path, path)
            photo = store.create_intake_photo({
                "stored_filename": stored_filename,
                "original_filename": os.path.basename(upload.filename)[:255],
                "mime": "image/jpeg",
                "bytes": len(jpeg),
                "width": width,
                "height": height,
                "sha256": sha256,
                "hint": hint,
                "default_kind": default_kind,
                "default_location": default_location,
                "batch_id": batch_id,
            })
            if photo is None:       # the batch was deleted meanwhile
                os.unlink(path)
                return jsonify({"error": "Batch not found"}), 404
            created.append(_photo_public(photo))
        status = 201 if created else (200 if duplicates else 400)
        return jsonify({"photos": created, "duplicates": duplicates,
                        "errors": errors}), status

    @app.route("/api/intake/photos", methods=["GET"])
    def intake_list_photos():
        status = request.args.get("status")
        if status and status not in ("pending", "proposed", "done"):
            return jsonify({"error": "Unknown status"}), 400
        return jsonify({
            "photos": [_photo_public(p)
                       for p in store.list_intake_photos(status)],
            "batches": store.list_batches(),
            "counts": store.intake_counts(),
        })

    @app.route("/api/intake/photos/<photo_id>", methods=["GET"])
    def intake_get_photo(photo_id):
        photo = store.get_intake_photo(photo_id)
        if photo is None:
            return jsonify({"error": "Photo not found"}), 404
        return jsonify({
            "photo": _photo_public(photo),
            "proposals": store.list_proposals(photo_id=photo_id),
        })

    @app.route("/api/intake/photos/<photo_id>/file", methods=["GET"])
    def intake_photo_file(photo_id):
        photo = store.get_intake_photo(photo_id)
        if photo is None:
            return jsonify({"error": "Photo not found"}), 404
        # Stored filenames are server-generated UUIDs; basename + containment
        # check anyway so a tampered DB row can't escape the photos dir.
        filename = os.path.basename(photo["stored_filename"])
        path = os.path.join(store.photos_dir, filename)
        if os.path.dirname(os.path.abspath(path)) != os.path.abspath(
                store.photos_dir) or not os.path.isfile(path):
            return jsonify({"error": "Photo file missing"}), 404
        with open(path, "rb") as fh:
            data = fh.read()
        return Response(data, mimetype="image/jpeg", headers={
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": f'inline; filename="{filename}"',
        })

    @app.route("/api/intake/photos/<photo_id>", methods=["DELETE"])
    def intake_delete_photo(photo_id):
        photo = store.delete_intake_photo(photo_id)
        if photo is None:
            return jsonify({"error": "Photo not found"}), 404
        _remove_photo_file(photo)
        return jsonify({"deleted": photo_id})

    def _remove_photo_file(photo):
        try:
            os.unlink(os.path.join(
                store.photos_dir, os.path.basename(photo["stored_filename"])))
        except OSError:
            pass

    # -- photo batches: all books or all DVDs ---------------------------------
    # Photograph -> download the batch folder -> Claude on the desktop fills
    # in results -> load them back -> review. batches.py has both file formats.

    @app.route("/api/intake/batches", methods=["POST"])
    def intake_create_batch():
        data = request.get_json(silent=True)
        kind = data.get("kind") if isinstance(data, dict) else None
        if kind not in storage.BATCH_KINDS:
            return jsonify({"error": "Pick books or DVDs for this batch"}), 400
        location = str(data.get("location") or "").strip()[:200]
        return jsonify(store.create_batch(kind, location)), 201

    @app.route("/api/intake/batches/<batch_id>", methods=["GET"])
    def intake_get_batch(batch_id):
        batch = store.get_batch(batch_id)
        if batch is None:
            return jsonify({"error": "Batch not found"}), 404
        return jsonify({
            "batch": batch,
            "photos": [_photo_public(p)
                       for p in store.list_batch_photos(batch_id)],
            "proposals": store.list_proposals(batch_id=batch_id),
        })

    @app.route("/api/intake/batches/<batch_id>", methods=["DELETE"])
    def intake_delete_batch(batch_id):
        photos = store.delete_batch(batch_id)
        if photos is None:
            return jsonify({"error": "Batch not found"}), 404
        for photo in photos:
            _remove_photo_file(photo)
        return jsonify({"deleted": batch_id, "photos": len(photos)})

    @app.route("/api/intake/batches/<batch_id>/download", methods=["GET"])
    def intake_batch_download(batch_id):
        batch = store.get_batch(batch_id)
        if batch is None:
            return jsonify({"error": "Batch not found"}), 404
        photos = store.list_batch_photos(batch_id)
        # Photos added to a batch that has been through Claude once: send only
        # the new ones, unless there are none.
        photos = [p for p in photos if p["status"] == "pending"] or photos
        if not photos:
            return jsonify({"error": "This batch has no photos yet"}), 400
        name, archive = batches.build_folder(batch, photos, store.photos_dir)
        return send_file(archive, mimetype="application/zip",
                         as_attachment=True, download_name=f"{name}.zip")

    @app.route("/api/intake/batches/<batch_id>/results", methods=["POST"])
    def intake_batch_results(batch_id):
        batch = store.get_batch(batch_id)
        if batch is None:
            return jsonify({"error": "Batch not found"}), 404
        upload = request.files.get("results")
        raw = upload.read() if upload else request.get_data()
        try:
            results = batches.read_results(
                raw, batch, store.list_batch_photos(batch_id),
                validate=_validate_proposal,
                make_cover=lambda data: _cover_data_uri(data, COVER_SIZE))
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        loaded = covers = duplicates = already_decided = 0
        for photo_id, found in results["photos"].items():
            fresh = store.without_decided(photo_id, found["proposals"])
            already_decided += len(found["proposals"]) - len(fresh)
            saved = store.replace_pending_proposals(
                photo_id, fresh, agent_note=found["note"])["proposals"]
            loaded += len(saved)
            covers += sum(1 for p in saved if p["cover_data"] or p["cover_url"])
            duplicates += sum(1 for p in saved if p["duplicate_of_item_id"])
        return jsonify({
            "loaded": loaded, "covers": covers,
            "duplicates_flagged": duplicates,
            "already_decided": already_decided,
            "problems": results["problems"],
            "photos_without_results": results["photos_without_results"],
            "batch": store.get_batch(batch_id),
        })

    @app.route("/api/intake/batches/<batch_id>/approve-all", methods=["POST"])
    def intake_approve_batch(batch_id):
        if store.get_batch(batch_id) is None:
            return jsonify({"error": "Batch not found"}), 404
        return jsonify(store.approve_all_proposals(batch_id=batch_id))

    @app.route("/api/intake/pending", methods=["GET"])
    def intake_pending():
        """Agent manifest: pending photos + catalogue context for dedupe."""
        photos = store.list_intake_photos(status="pending")
        catalogue = [{
            "id": item["id"], "kind": item["kind"], "title": item["title"],
            "creator": item["creator"], "year": item["year"],
            "format": item["format"], "isbn": item["isbn"],
            "barcode": item["barcode"],
        } for item in store.list_items()]
        cap = 2000
        return jsonify({
            "photos": [_photo_public(p) for p in photos],
            "catalogue": catalogue[:cap],
            "catalogue_total": len(catalogue),
            "catalogue_truncated": len(catalogue) > cap,
            "counts": store.intake_counts(),
            "instructions": "See AGENT_INTAKE.md in Portal/Library. Fetch "
                            "each photo from its file_url with the same "
                            "bearer token, then POST proposals to "
                            "/api/intake/photos/<id>/proposals.",
        })

    @app.route("/api/intake/photos/<photo_id>/proposals", methods=["POST"])
    def intake_post_proposals(photo_id):
        photo = store.get_intake_photo(photo_id)
        if photo is None:
            return jsonify({"error": "Photo not found"}), 404
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(
                data.get("proposals"), list):
            return jsonify(
                {"error": "Expected {agent_note, proposals: [...]}"}), 400
        if len(data["proposals"]) > MAX_PROPOSALS_PER_PHOTO:
            return jsonify({"error": "Too many proposals for one photo"}), 413
        agent_note = data.get("agent_note") or ""
        if not isinstance(agent_note, str) or len(agent_note) > 5000:
            return jsonify({"error": "agent_note must be a short string"}), 400
        try:
            batch = store.get_batch(photo["batch_id"]) or {}
            proposals = [_validate_proposal(entry, photo, batch.get("kind"))
                         for entry in data["proposals"]]
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        result = store.replace_pending_proposals(
            photo_id, proposals, agent_note=agent_note.strip())
        return jsonify({
            "photo": _photo_public(result["photo"]),
            "proposals": store.list_proposals(photo_id=photo_id),
            "duplicates_flagged": sum(
                1 for p in result["proposals"] if p["duplicate_of_item_id"]),
        })

    @app.route("/api/intake/proposals", methods=["GET"])
    def intake_list_proposals():
        status = request.args.get("status")
        if status and status not in ("pending", "approved", "rejected"):
            return jsonify({"error": "Unknown status"}), 400
        return jsonify(store.list_proposals(
            photo_id=request.args.get("photo_id") or None, status=status))

    @app.route("/api/intake/proposals/<proposal_id>/approve",
               methods=["POST"])
    def intake_approve_proposal(proposal_id):
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({"error": "Expected a JSON object"}), 400
        force = bool(data.pop("force", False))
        use_cover = bool(data.pop("use_cover", True))
        unknown = set(data) - set(PROPOSAL_FIELDS)
        if unknown:
            return jsonify({
                "error": f"Unknown field(s): {', '.join(sorted(unknown))}"}), 400
        try:
            edited = validate_item_payload(data, partial=True) if data else {}
        except ValidationError as exc:
            return jsonify({"error": str(exc)}), 400
        edited.pop("id", None)
        # A bare year in an edit replaces the full date, not only the year.
        if "year" in edited:
            edited.setdefault("published_date", "")
        if not use_cover:
            edited.update(cover_url="", cover_data="")
        outcome, payload = store.approve_proposal(
            proposal_id, edited=edited, force=force)
        if outcome == "not_found":
            return jsonify({"error": "Proposal not found"}), 404
        if outcome == "duplicate":
            return jsonify({
                "error": "This looks like an item already in your library",
                "duplicate_of": payload,
            }), 409
        if outcome == "already":
            return jsonify({"error": "Proposal already approved",
                            "proposal": payload}), 409
        return jsonify({"item": payload}), 201

    @app.route("/api/intake/proposals/<proposal_id>/reject",
               methods=["POST"])
    def intake_reject_proposal(proposal_id):
        proposal = store.reject_proposal(proposal_id)
        if proposal is None:
            return jsonify({"error": "Proposal not found"}), 404
        return jsonify({"proposal": proposal})

    @app.route("/api/intake/photos/<photo_id>/approve-all",
               methods=["POST"])
    def intake_approve_all(photo_id):
        if store.get_intake_photo(photo_id) is None:
            return jsonify({"error": "Photo not found"}), 404
        result = store.approve_all_proposals(photo_id=photo_id)
        result["photo"] = _photo_public(store.get_intake_photo(photo_id))
        return jsonify(result)

    @app.route("/api/intake/export.zip", methods=["GET"])
    def intake_export_zip():
        """Photos + manifest for backup or offline agent processing."""
        intake = store.intake_backup()
        proposals_by_photo = {}
        for proposal in intake["proposals"]:
            proposal.pop("cover_data", None)    # the backup JSON has it
            proposals_by_photo.setdefault(
                proposal["photo_id"], []).append(proposal)
        manifest = {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "photos": [],
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            for photo in intake["photos"]:
                filename = os.path.basename(photo["stored_filename"])
                path = os.path.join(store.photos_dir, filename)
                entry = {k: photo.get(k) for k in (
                    "id", "original_filename", "mime", "bytes", "width",
                    "height", "sha256", "hint", "default_kind",
                    "default_location", "batch_id", "seq", "status",
                    "agent_note", "created_at", "processed_at")}
                entry["file"] = f"photos/{filename}"
                entry["proposals"] = proposals_by_photo.get(photo["id"], [])
                if os.path.isfile(path):
                    archive.write(path, entry["file"])
                else:
                    entry["missing_file"] = True
                manifest["photos"].append(entry)
            archive.writestr("manifest.json",
                             json.dumps(manifest, indent=2))
        return Response(buf.getvalue(), mimetype="application/zip", headers={
            "Content-Disposition": "attachment; filename=intake-export.zip"})

    tracking.register(app, store, get_json=_get_json,
                      fetch_image=_fetch_cover_bytes,
                      make_data_uri=_cover_data_uri)

    return app


# -- external lookups ---------------------------------------------------------


def _get_json(url):
    try:
        resp = http_requests.get(url, timeout=8,
                                 headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return None
    return data if isinstance(data, dict) else None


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
