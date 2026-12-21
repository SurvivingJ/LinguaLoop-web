"""SQLite storage for the Library app.

One ``items`` table holds every kind (book / movie / tv / music). On first
run, if the database is empty and legacy JSON files (books.json, videos.json,
watched.json) exist in the data directory, they are migrated in and left
untouched on disk as a backup. A meta flag prevents re-migration if the
catalogue is later emptied on purpose.
"""

import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

from isbn_utils import normalize_isbn

KINDS = ("book", "movie", "tv", "music")
STATUSES = ("owned", "wishlist", "loaned")
PROGRESS_VALUES = ("", "in_progress", "read", "watched", "listened")
SOURCES = ("manual", "jellyfin", "import")

ITEM_FIELDS = (
    "id", "kind", "format", "title", "creator", "year", "genre", "location",
    "status", "is_owned", "progress", "progress_date", "rating", "source",
    "isbn", "barcode", "jellyfin_id", "external_ids", "cover_url",
    "cover_data", "spine_color", "publisher", "page_count", "overview",
    "runtime_minutes", "notes", "jellyfin_present", "image_tag",
    "created_at", "updated_at",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'book',
    format TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    creator TEXT NOT NULL DEFAULT '',
    year INTEGER,
    genre TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'owned',
    is_owned INTEGER NOT NULL DEFAULT 1,
    progress TEXT NOT NULL DEFAULT '',
    progress_date TEXT NOT NULL DEFAULT '',
    rating REAL,
    source TEXT NOT NULL DEFAULT 'manual',
    isbn TEXT NOT NULL DEFAULT '',
    barcode TEXT NOT NULL DEFAULT '',
    jellyfin_id TEXT NOT NULL DEFAULT '',
    external_ids TEXT NOT NULL DEFAULT '{}',
    cover_url TEXT NOT NULL DEFAULT '',
    cover_data TEXT NOT NULL DEFAULT '',
    spine_color TEXT NOT NULL DEFAULT '',
    publisher TEXT NOT NULL DEFAULT '',
    page_count INTEGER,
    overview TEXT NOT NULL DEFAULT '',
    runtime_minutes INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    jellyfin_present INTEGER,
    image_tag TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_kind ON items(kind);
CREATE INDEX IF NOT EXISTS idx_items_isbn ON items(isbn);
CREATE INDEX IF NOT EXISTS idx_items_barcode ON items(barcode);
CREATE INDEX IF NOT EXISTS idx_items_jellyfin ON items(jellyfin_id);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def default_item(**overrides):
    item = {
        "id": str(uuid.uuid4()),
        "kind": "book",
        "format": "",
        "title": "",
        "creator": "",
        "year": None,
        "genre": "",
        "location": "",
        "status": "owned",
        "is_owned": 1,
        "progress": "",
        "progress_date": "",
        "rating": None,
        "source": "manual",
        "isbn": "",
        "barcode": "",
        "jellyfin_id": "",
        "external_ids": {},
        "cover_url": "",
        "cover_data": "",
        "spine_color": "",
        "publisher": "",
        "page_count": None,
        "overview": "",
        "runtime_minutes": None,
        "notes": "",
        "jellyfin_present": None,
        "image_tag": "",
        "created_at": _now(),
        "updated_at": _now(),
    }
    item.update(overrides)
    return item


def _row_to_item(row):
    item = dict(row)
    try:
        item["external_ids"] = json.loads(item.get("external_ids") or "{}")
    except (ValueError, TypeError):
        item["external_ids"] = {}
    # Backwards-compatible aliases for older clients/scripts.
    item["author"] = item["creator"]
    item["cover_base64"] = item["cover_data"]
    item["type"] = {"movie": "Movie", "tv": "Series"}.get(item["kind"], item["kind"])
    return item


class LibraryStore:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.db_path = os.path.join(data_dir, "library.db")
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
        self._maybe_migrate_legacy()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    # -- generic CRUD ---------------------------------------------------

    def list_items(self, kind=None):
        with self._connect() as conn:
            if kind:
                rows = conn.execute(
                    "SELECT * FROM items WHERE kind=? "
                    "ORDER BY lower(title), year", (kind,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM items ORDER BY lower(title), year").fetchall()
        return [_row_to_item(r) for r in rows]

    def get_item(self, item_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        return _row_to_item(row) if row else None

    def find_by_isbn(self, isbn):
        if not isbn:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM items WHERE isbn=? LIMIT 1", (isbn,)).fetchone()
        return _row_to_item(row) if row else None

    def create_item(self, fields):
        item = default_item(**{k: v for k, v in fields.items()
                               if k in ITEM_FIELDS})
        with _lock, self._connect() as conn:
            self._insert(conn, item)
            conn.commit()
        return self.get_item(item["id"])

    def update_item(self, item_id, fields):
        updates = {k: v for k, v in fields.items()
                   if k in ITEM_FIELDS and k not in ("id", "created_at")}
        if not updates:
            return self.get_item(item_id)
        updates["updated_at"] = _now()
        if isinstance(updates.get("external_ids"), dict):
            updates["external_ids"] = json.dumps(updates["external_ids"])
        assignments = ", ".join(f"{k}=?" for k in updates)
        with _lock, self._connect() as conn:
            cur = conn.execute(
                f"UPDATE items SET {assignments} WHERE id=?",
                (*updates.values(), item_id))
            conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_item(item_id)

    def delete_item(self, item_id):
        with _lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM items WHERE id=?", (item_id,))
            conn.commit()
            return cur.rowcount > 0

    def _insert(self, conn, item):
        values = []
        for field in ITEM_FIELDS:
            value = item.get(field)
            if field == "external_ids" and isinstance(value, dict):
                value = json.dumps(value)
            values.append(value)
        placeholders = ", ".join("?" for _ in ITEM_FIELDS)
        conn.execute(
            f"INSERT INTO items ({', '.join(ITEM_FIELDS)}) VALUES ({placeholders})",
            values)

    # -- Jellyfin sync (merge, never replace) ---------------------------

    def sync_state(self):
        """jellyfin_id -> {image_tag, has_cover}, for poster-skip checks."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT jellyfin_id, image_tag, cover_data FROM items "
                "WHERE jellyfin_id != ''").fetchall()
        return {
            r["jellyfin_id"]: {
                "image_tag": r["image_tag"] or "",
                "has_cover": bool(r["cover_data"]),
            }
            for r in rows
        }

    def sync_jellyfin(self, incoming):
        """Upsert Jellyfin items by jellyfin_id.

        Jellyfin-owned facts (title/creator/year/genre/overview/runtime/
        provider IDs/poster) are refreshed; user-owned fields (format,
        location, status, notes, progress, rating, ownership) are never
        overwritten. Titles missing from this sync are flagged
        jellyfin_present=0, never deleted. Manual items are untouched.
        """
        added = updated = 0
        seen = set()
        with _lock, self._connect() as conn:
            for entry in incoming:
                jellyfin_id = entry.get("jellyfin_id") or ""
                if not jellyfin_id:
                    continue
                seen.add(jellyfin_id)
                row = conn.execute(
                    "SELECT * FROM items WHERE jellyfin_id=? LIMIT 1",
                    (jellyfin_id,)).fetchone()
                if row is None:
                    item = default_item(
                        kind=entry.get("kind") or "movie",
                        format="Jellyfin",
                        title=entry.get("title") or "Untitled",
                        creator=entry.get("creator") or "",
                        year=entry.get("year"),
                        genre=entry.get("genre") or "",
                        source="jellyfin",
                        jellyfin_id=jellyfin_id,
                        external_ids=entry.get("external_ids") or {},
                        cover_data=entry.get("cover_data") or "",
                        overview=entry.get("overview") or "",
                        runtime_minutes=entry.get("runtime_minutes"),
                        jellyfin_present=1,
                        image_tag=entry.get("image_tag") or "",
                    )
                    self._insert(conn, item)
                    added += 1
                else:
                    existing = _row_to_item(row)
                    merged_ids = dict(existing["external_ids"])
                    merged_ids.update(entry.get("external_ids") or {})
                    updates = {
                        "kind": entry.get("kind") or existing["kind"],
                        "title": entry.get("title") or existing["title"],
                        "creator": entry.get("creator") or existing["creator"],
                        "year": entry.get("year") if entry.get("year") is not None
                                else existing["year"],
                        "genre": entry.get("genre") or existing["genre"],
                        "overview": entry.get("overview") or existing["overview"],
                        "runtime_minutes": entry.get("runtime_minutes")
                            if entry.get("runtime_minutes") is not None
                            else existing["runtime_minutes"],
                        "external_ids": json.dumps(merged_ids),
                        "jellyfin_present": 1,
                        "image_tag": entry.get("image_tag") or existing["image_tag"],
                        "updated_at": _now(),
                    }
                    # Only replace the poster when the script sent a new one;
                    # an empty cover means "unchanged, keep what you have".
                    if entry.get("cover_data"):
                        updates["cover_data"] = entry["cover_data"]
                    assignments = ", ".join(f"{k}=?" for k in updates)
                    conn.execute(
                        f"UPDATE items SET {assignments} WHERE id=?",
                        (*updates.values(), existing["id"]))
                    updated += 1

            missing = 0
            rows = conn.execute(
                "SELECT id, jellyfin_id FROM items WHERE source='jellyfin'"
            ).fetchall()
            for row in rows:
                if row["jellyfin_id"] not in seen:
                    conn.execute(
                        "UPDATE items SET jellyfin_present=0, updated_at=? "
                        "WHERE id=?", (_now(), row["id"]))
                    missing += 1
            conn.commit()
        return {"added": added, "updated": updated, "missing": missing,
                "synced": added + updated}

    # -- backup / restore -------------------------------------------------

    def export_backup(self):
        items = []
        for item in self.list_items():
            items.append({k: item.get(k) for k in ITEM_FIELDS})
        return {
            "version": 1,
            "exported_at": _now(),
            "items": items,
        }

    def import_backup(self, items, mode="merge"):
        """Import validated item dicts. mode='replace' wipes first."""
        imported = skipped = 0
        with _lock, self._connect() as conn:
            if mode == "replace":
                conn.execute("DELETE FROM items")
            for fields in items:
                item_id = fields.get("id") or ""
                try:
                    uuid.UUID(str(item_id))
                except (ValueError, TypeError, AttributeError):
                    item_id = str(uuid.uuid4())
                exists = conn.execute(
                    "SELECT 1 FROM items WHERE id=?", (item_id,)).fetchone()
                item = default_item(
                    **{k: v for k, v in fields.items() if k in ITEM_FIELDS})
                item["id"] = item_id
                if exists and mode != "replace":
                    updates = {k: item[k] for k in ITEM_FIELDS
                               if k not in ("id", "created_at")}
                    if isinstance(updates.get("external_ids"), dict):
                        updates["external_ids"] = json.dumps(updates["external_ids"])
                    assignments = ", ".join(f"{k}=?" for k in updates)
                    conn.execute(
                        f"UPDATE items SET {assignments} WHERE id=?",
                        (*updates.values(), item_id))
                elif exists:
                    skipped += 1
                    continue
                else:
                    self._insert(conn, item)
                imported += 1
            conn.commit()
        return {"imported": imported, "skipped": skipped, "mode": mode}

    # -- legacy JSON migration --------------------------------------------

    def _maybe_migrate_legacy(self):
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) AS c FROM items").fetchone()["c"]
            done = conn.execute(
                "SELECT value FROM meta WHERE key='legacy_migrated'").fetchone()
        if count or done:
            return
        books = self._read_legacy("books.json")
        videos = self._read_legacy("videos.json")
        watched = self._read_legacy("watched.json")
        if books is None and videos is None and watched is None:
            return

        items = []
        for book in books or []:
            if not isinstance(book, dict) or not book.get("title"):
                continue
            items.append(default_item(
                kind="book",
                title=str(book["title"]),
                creator=str(book.get("author") or ""),
                year=_coerce_year(book.get("year")),
                isbn=normalize_isbn(book.get("isbn")) or "",
                cover_url=str(book.get("cover_url") or ""),
                spine_color=str(book.get("spine_color") or ""),
                publisher=str(book.get("publisher") or ""),
                page_count=_coerce_int(book.get("page_count")),
                source="manual",
                created_at=str(book.get("added_at") or _now()),
            ))
        for video in videos or []:
            if not isinstance(video, dict) or not video.get("title"):
                continue
            jellyfin_id = str(video.get("jellyfin_id") or "")
            items.append(default_item(
                kind="tv" if str(video.get("type", "")).lower() in
                     ("series", "tv", "tv show") else "movie",
                format="Jellyfin" if jellyfin_id else "",
                title=str(video["title"]),
                year=_coerce_year(video.get("year")),
                source="jellyfin" if jellyfin_id else "manual",
                jellyfin_id=jellyfin_id,
                cover_data=str(video.get("cover_base64") or ""),
                jellyfin_present=1 if jellyfin_id else None,
            ))

        # Watched: merge into an owned movie/tv by normalised title + year;
        # anything unmatched becomes a progress-only record (not owned).
        by_key = {}
        for item in items:
            if item["kind"] in ("movie", "tv"):
                by_key.setdefault(_match_key(item["title"], item["year"]), item)
        for entry in watched or []:
            if not isinstance(entry, dict) or not entry.get("title"):
                continue
            year = _coerce_year(entry.get("year"))
            match = by_key.get(_match_key(str(entry["title"]), year))
            added = str(entry.get("added_at") or "")
            if match is not None:
                match["progress"] = "watched"
                match["progress_date"] = added[:10]
                if not match["cover_url"] and entry.get("cover_url"):
                    match["cover_url"] = str(entry["cover_url"])
            else:
                kind = "tv" if str(entry.get("type", "")).lower() in (
                    "tv show", "mini-series", "anime", "series", "tv") else "movie"
                items.append(default_item(
                    kind=kind,
                    title=str(entry["title"]),
                    year=year,
                    is_owned=0,
                    progress="watched",
                    progress_date=added[:10],
                    cover_url=str(entry.get("cover_url") or ""),
                    source="import",
                    created_at=added or _now(),
                ))

        with _lock, self._connect() as conn:
            for item in items:
                self._insert(conn, item)
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES "
                "('legacy_migrated', ?)", (_now(),))
            conn.commit()

    def _read_legacy(self, filename):
        path = os.path.join(self.data_dir, filename)
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []


def _coerce_year(value):
    try:
        year = int(str(value).strip()[:4])
    except (TypeError, ValueError):
        return None
    return year if 1000 <= year <= 2100 else None


def _coerce_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _match_key(title, year):
    normalised = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return (normalised, year)
