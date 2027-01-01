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
from collections import Counter
from datetime import datetime, timezone

from isbn_utils import normalize_isbn

KINDS = ("book", "movie", "tv", "music")
STATUSES = ("owned", "wishlist", "loaned")
PROGRESS_VALUES = ("", "in_progress", "read", "watched", "listened")
SOURCES = ("manual", "jellyfin", "import", "photo-intake")

# A photo batch is all one thing. What each batch kind allows its entries to
# be; the first is the default. A DVD batch covers any film or TV disc.
BATCH_KINDS = {"book": ("book",), "dvd": ("movie", "tv")}

ITEM_FIELDS = (
    "id", "kind", "format", "title", "creator", "year", "genre", "location",
    "status", "is_owned", "progress", "progress_date", "rating", "source",
    "isbn", "barcode", "jellyfin_id", "external_ids", "cover_url",
    "cover_data", "spine_color", "publisher", "page_count", "overview",
    "runtime_minutes", "notes", "jellyfin_present", "image_tag",
    "published_date", "created_at", "updated_at",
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
    published_date TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_kind ON items(kind);
CREATE INDEX IF NOT EXISTS idx_items_isbn ON items(isbn);
CREATE INDEX IF NOT EXISTS idx_items_barcode ON items(barcode);
CREATE INDEX IF NOT EXISTS idx_items_jellyfin ON items(jellyfin_id);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS intake_batches (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    next_seq INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intake_photos (
    id TEXT PRIMARY KEY,
    stored_filename TEXT NOT NULL,
    original_filename TEXT NOT NULL DEFAULT '',
    mime TEXT NOT NULL DEFAULT 'image/jpeg',
    bytes INTEGER NOT NULL DEFAULT 0,
    width INTEGER,
    height INTEGER,
    sha256 TEXT NOT NULL DEFAULT '',
    hint TEXT NOT NULL DEFAULT '',
    default_kind TEXT NOT NULL DEFAULT '',
    default_location TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    agent_note TEXT NOT NULL DEFAULT '',
    batch_id TEXT NOT NULL DEFAULT '',
    seq INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    processed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_intake_photos_sha ON intake_photos(sha256);
CREATE INDEX IF NOT EXISTS idx_intake_photos_status ON intake_photos(status);
CREATE TABLE IF NOT EXISTS intake_proposals (
    id TEXT PRIMARY KEY,
    photo_id TEXT NOT NULL REFERENCES intake_photos(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'book',
    title TEXT NOT NULL,
    creator TEXT NOT NULL DEFAULT '',
    year INTEGER,
    format TEXT NOT NULL DEFAULT '',
    genre TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    isbn TEXT NOT NULL DEFAULT '',
    barcode TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    confidence TEXT NOT NULL DEFAULT 'medium',
    evidence TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_item_id TEXT,
    duplicate_of_item_id TEXT,
    published_date TEXT NOT NULL DEFAULT '',
    cover_url TEXT NOT NULL DEFAULT '',
    cover_data TEXT NOT NULL DEFAULT '',
    cover_match TEXT NOT NULL DEFAULT '',
    edition_match TEXT NOT NULL DEFAULT '',
    looked_up TEXT NOT NULL DEFAULT '',
    found_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_intake_proposals_photo
    ON intake_proposals(photo_id, status);
"""

# Columns added after the first release. CREATE TABLE IF NOT EXISTS leaves an
# existing table alone, so a database made before them gets them here.
_ADDED_COLUMNS = {
    "items": {"published_date": "TEXT NOT NULL DEFAULT ''"},
    "intake_photos": {
        "batch_id": "TEXT NOT NULL DEFAULT ''",
        "seq": "INTEGER NOT NULL DEFAULT 0",
    },
    "intake_proposals": {
        column: "TEXT NOT NULL DEFAULT ''" for column in (
            "published_date", "cover_url", "cover_data", "cover_match",
            "edition_match", "looked_up", "found_at")
    },
}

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
        "published_date": "",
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
            self._add_missing_columns(conn)
        self._maybe_migrate_legacy()

    @staticmethod
    def _add_missing_columns(conn):
        for table, columns in _ADDED_COLUMNS.items():
            present = {row["name"] for row in
                       conn.execute(f"PRAGMA table_info({table})")}
            for column, definition in columns.items():
                if column not in present:
                    conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_intake_photos_batch "
                     "ON intake_photos(batch_id, seq)")
        conn.commit()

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
            # Intake metadata + proposals (photo bytes travel separately
            # via GET /api/intake/export.zip).
            "intake": self.intake_backup(),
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

    # -- photo intake -------------------------------------------------------
    #
    # James photographs shelves/racks; photos queue here until an agent
    # posts structured proposals for what it can see. Proposals only become
    # catalogue items when James approves them in the UI. Photo files live
    # under DATA_DIR/photos/ (EXIF already stripped by the upload handler);
    # the DB holds metadata + proposals only.

    @property
    def photos_dir(self):
        path = os.path.join(self.data_dir, "photos")
        os.makedirs(path, exist_ok=True)
        return path

    def _photo_row(self, conn, photo_id):
        row = conn.execute(
            "SELECT * FROM intake_photos WHERE id=?", (photo_id,)).fetchone()
        return dict(row) if row else None

    def _with_proposal_counts(self, conn, photo):
        rows = conn.execute(
            "SELECT status, COUNT(*) AS c FROM intake_proposals "
            "WHERE photo_id=? GROUP BY status", (photo["id"],)).fetchall()
        counts = {"pending": 0, "approved": 0, "rejected": 0}
        for row in rows:
            counts[row["status"]] = row["c"]
        photo["proposal_counts"] = counts
        photo["proposal_total"] = sum(counts.values())
        return photo

    def create_intake_photo(self, fields):
        photo = {
            "id": str(uuid.uuid4()),
            "stored_filename": "",
            "original_filename": "",
            "mime": "image/jpeg",
            "bytes": 0,
            "width": None,
            "height": None,
            "sha256": "",
            "hint": "",
            "default_kind": "",
            "default_location": "",
            "status": "pending",
            "agent_note": "",
            "batch_id": "",
            "seq": 0,
            "created_at": _now(),
            "processed_at": None,
        }
        photo.update({k: v for k, v in fields.items() if k in photo})
        columns = list(photo)
        with _lock, self._connect() as conn:
            if photo["batch_id"]:
                # Numbers come from a counter on the batch and are never
                # reused, so results for a deleted photo 012 can't land on a
                # newer one.
                batch = conn.execute(
                    "SELECT next_seq FROM intake_batches WHERE id=?",
                    (photo["batch_id"],)).fetchone()
                if batch is None:
                    return None
                photo["seq"] = batch["next_seq"]
                conn.execute(
                    "UPDATE intake_batches SET next_seq=next_seq+1 WHERE id=?",
                    (photo["batch_id"],))
            conn.execute(
                f"INSERT INTO intake_photos ({', '.join(columns)}) "
                f"VALUES ({', '.join('?' for _ in columns)})",
                [photo[c] for c in columns])
            conn.commit()
            return self._with_proposal_counts(conn, photo)

    def find_photo_by_sha256(self, sha256):
        if not sha256:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM intake_photos WHERE sha256=? LIMIT 1",
                (sha256,)).fetchone()
            if row is None:
                return None
            return self._with_proposal_counts(conn, dict(row))

    def get_intake_photo(self, photo_id):
        with self._connect() as conn:
            photo = self._photo_row(conn, photo_id)
            if photo is None:
                return None
            return self._with_proposal_counts(conn, photo)

    def list_intake_photos(self, status=None):
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM intake_photos WHERE status=? "
                    "ORDER BY created_at", (status,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM intake_photos ORDER BY created_at DESC"
                ).fetchall()
            return [self._with_proposal_counts(conn, dict(r)) for r in rows]

    # -- photo batches ------------------------------------------------------

    def create_batch(self, kind, location=""):
        batch = {"id": str(uuid.uuid4()), "kind": kind, "location": location,
                 "created_at": _now()}
        with _lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO intake_batches (id, kind, location, created_at) "
                "VALUES (:id, :kind, :location, :created_at)", batch)
            conn.commit()
        return self.get_batch(batch["id"])

    def _with_batch_counts(self, conn, row):
        batch = dict(row)
        batch.pop("next_seq", None)
        photos = {r["status"]: r["c"] for r in conn.execute(
            "SELECT status, COUNT(*) AS c FROM intake_photos "
            "WHERE batch_id=? GROUP BY status", (batch["id"],))}
        proposals = {r["status"]: r["c"] for r in conn.execute(
            "SELECT p.status, COUNT(*) AS c FROM intake_proposals p "
            "JOIN intake_photos ph ON ph.id=p.photo_id "
            "WHERE ph.batch_id=? GROUP BY p.status", (batch["id"],))}
        batch["photo_count"] = sum(photos.values())
        batch["waiting"] = photos.get("pending", 0)
        batch["to_review"] = proposals.get("pending", 0)
        batch["approved"] = proposals.get("approved", 0)
        return batch

    def get_batch(self, batch_id):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM intake_batches WHERE id=?",
                               (batch_id,)).fetchone()
            return self._with_batch_counts(conn, row) if row else None

    def list_batches(self):
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM intake_batches "
                                "ORDER BY created_at DESC").fetchall()
            return [self._with_batch_counts(conn, r) for r in rows]

    def list_batch_photos(self, batch_id):
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM intake_photos WHERE batch_id=? "
                                "ORDER BY seq", (batch_id,)).fetchall()
            return [self._with_proposal_counts(conn, dict(r)) for r in rows]

    def delete_batch(self, batch_id):
        """Delete a batch with its photos and proposals; returns the photos
        (for file clean-up) or None. Approved items stay in the catalogue."""
        with _lock, self._connect() as conn:
            if conn.execute("SELECT 1 FROM intake_batches WHERE id=?",
                            (batch_id,)).fetchone() is None:
                return None
            photos = [dict(r) for r in conn.execute(
                "SELECT * FROM intake_photos WHERE batch_id=?", (batch_id,))]
            conn.execute(
                "DELETE FROM intake_proposals WHERE photo_id IN "
                "(SELECT id FROM intake_photos WHERE batch_id=?)", (batch_id,))
            conn.execute("DELETE FROM intake_photos WHERE batch_id=?",
                         (batch_id,))
            conn.execute("DELETE FROM intake_batches WHERE id=?", (batch_id,))
            conn.commit()
            return photos

    def without_decided(self, photo_id, proposals):
        """Drop proposals James has already approved or rejected on this
        photo, one for one, so loading results twice doesn't ask him again."""
        decided = Counter(
            _title_creator_key(p) for p in self.list_proposals(photo_id)
            if p["status"] != "pending")
        fresh = []
        for proposal in proposals:
            key = _title_creator_key(proposal)
            if decided[key]:
                decided[key] -= 1
            else:
                fresh.append(proposal)
        return fresh

    def intake_counts(self):
        with self._connect() as conn:
            photos = conn.execute(
                "SELECT status, COUNT(*) AS c FROM intake_photos "
                "GROUP BY status").fetchall()
            pending = conn.execute(
                "SELECT COUNT(*) AS c FROM intake_proposals "
                "WHERE status='pending'").fetchone()["c"]
        counts = {"pending": 0, "proposed": 0, "done": 0}
        for row in photos:
            counts[row["status"]] = row["c"]
        counts["pending_proposals"] = pending
        counts["total_photos"] = sum(
            counts[k] for k in ("pending", "proposed", "done"))
        return counts

    def delete_intake_photo(self, photo_id):
        """Delete photo + its proposals. Approved items stay in catalogue."""
        with _lock, self._connect() as conn:
            photo = self._photo_row(conn, photo_id)
            if photo is None:
                return None
            conn.execute(
                "DELETE FROM intake_proposals WHERE photo_id=?", (photo_id,))
            conn.execute("DELETE FROM intake_photos WHERE id=?", (photo_id,))
            conn.commit()
            return photo

    def _refresh_photo_status(self, conn, photo_id):
        photo = self._photo_row(conn, photo_id)
        if photo is None:
            return None
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM intake_proposals "
            "WHERE photo_id=? AND status='pending'", (photo_id,)).fetchone()["c"]
        if pending:
            status = "proposed"
        elif photo["processed_at"]:
            status = "done"
        else:
            status = "pending"
        conn.execute(
            "UPDATE intake_photos SET status=? WHERE id=?", (status, photo_id))
        photo["status"] = status
        return self._with_proposal_counts(conn, photo)

    def _find_duplicate(self, conn, proposal):
        """Likely-duplicate catalogue item for a proposal, or None."""
        if proposal.get("isbn"):
            row = conn.execute(
                "SELECT id FROM items WHERE isbn=? LIMIT 1",
                (proposal["isbn"],)).fetchone()
            if row:
                return row["id"]
        if proposal.get("barcode"):
            row = conn.execute(
                "SELECT id FROM items WHERE barcode=? LIMIT 1",
                (proposal["barcode"],)).fetchone()
            if row:
                return row["id"]
        title_key = _match_key(proposal.get("title") or "", None)[0]
        creator_key = _match_key(proposal.get("creator") or "", None)[0]
        if not title_key:
            return None
        rows = conn.execute(
            "SELECT id, kind, title, creator FROM items WHERE kind=?",
            (proposal.get("kind") or "book",)).fetchall()
        for row in rows:
            if _match_key(row["title"], None)[0] != title_key:
                continue
            existing_creator = _match_key(row["creator"], None)[0]
            if (not creator_key or not existing_creator
                    or creator_key == existing_creator):
                return row["id"]
        return None

    def replace_pending_proposals(self, photo_id, proposals, agent_note=""):
        """Agent (re-)run: swap still-pending proposals, keep decided ones."""
        with _lock, self._connect() as conn:
            if self._photo_row(conn, photo_id) is None:
                return None
            conn.execute(
                "DELETE FROM intake_proposals "
                "WHERE photo_id=? AND status='pending'", (photo_id,))
            now = _now()
            inserted = []
            for proposal in proposals:
                row = {
                    "id": str(uuid.uuid4()),
                    "photo_id": photo_id,
                    "kind": proposal.get("kind") or "book",
                    "title": proposal.get("title") or "",
                    "creator": proposal.get("creator") or "",
                    "year": proposal.get("year"),
                    "format": proposal.get("format") or "",
                    "genre": proposal.get("genre") or "",
                    "location": proposal.get("location") or "",
                    "isbn": proposal.get("isbn") or "",
                    "barcode": proposal.get("barcode") or "",
                    "notes": proposal.get("notes") or "",
                    "confidence": proposal.get("confidence") or "medium",
                    "evidence": proposal.get("evidence") or "",
                    "status": "pending",
                    "created_item_id": None,
                    "duplicate_of_item_id": self._find_duplicate(conn, proposal),
                    "published_date": proposal.get("published_date") or "",
                    "cover_url": proposal.get("cover_url") or "",
                    "cover_data": proposal.get("cover_data") or "",
                    "cover_match": proposal.get("cover_match") or "",
                    "edition_match": proposal.get("edition_match") or "",
                    "looked_up": ",".join(proposal.get("looked_up") or ()),
                    "found_at": proposal.get("found_at") or "",
                    "created_at": now,
                    "updated_at": now,
                }
                columns = list(row)
                conn.execute(
                    f"INSERT INTO intake_proposals ({', '.join(columns)}) "
                    f"VALUES ({', '.join('?' for _ in columns)})",
                    [row[c] for c in columns])
                inserted.append(row)
            conn.execute(
                "UPDATE intake_photos SET agent_note=?, processed_at=? "
                "WHERE id=?", (agent_note or "", now, photo_id))
            photo = self._refresh_photo_status(conn, photo_id)
            conn.commit()
            return {"photo": photo, "proposals": inserted}

    def list_proposals(self, photo_id=None, status=None, batch_id=None):
        query = "SELECT * FROM intake_proposals"
        clauses, params = [], []
        if photo_id:
            clauses.append("photo_id=?")
            params.append(photo_id)
        if batch_id:
            clauses.append("photo_id IN "
                           "(SELECT id FROM intake_photos WHERE batch_id=?)")
            params.append(batch_id)
        if status:
            clauses.append("status=?")
            params.append(status)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at, title"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            proposals = []
            for row in rows:
                proposal = dict(row)
                proposal["looked_up"] = [
                    f for f in proposal["looked_up"].split(",") if f]
                if proposal["duplicate_of_item_id"]:
                    item = conn.execute(
                        "SELECT id, kind, title, creator, year, format, "
                        "location FROM items WHERE id=?",
                        (proposal["duplicate_of_item_id"],)).fetchone()
                    proposal["duplicate_of"] = dict(item) if item else None
                else:
                    proposal["duplicate_of"] = None
                proposals.append(proposal)
            return proposals

    def get_proposal(self, proposal_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM intake_proposals WHERE id=?",
                (proposal_id,)).fetchone()
        return dict(row) if row else None

    def approve_proposal(self, proposal_id, edited=None, force=False):
        """Approve one proposal -> catalogue item.

        Returns (outcome, payload): outcome is 'approved', 'duplicate'
        (payload = existing item, nothing created), 'already' (payload =
        proposal, previously approved) or 'not_found'.
        """
        edited = edited or {}
        with _lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM intake_proposals WHERE id=?",
                (proposal_id,)).fetchone()
            if row is None:
                return "not_found", None
            proposal = dict(row)
            if proposal["status"] == "approved":
                return "already", proposal
            merged = {**proposal, **edited}
            duplicate_id = proposal["duplicate_of_item_id"]
            # Re-check duplicates at approval time (catalogue may have
            # changed since the agent ran), unless James forces it.
            if not force:
                duplicate_id = self._find_duplicate(conn, merged) or duplicate_id
                if duplicate_id:
                    item = conn.execute(
                        "SELECT * FROM items WHERE id=?",
                        (duplicate_id,)).fetchone()
                    if item is not None:
                        conn.execute(
                            "UPDATE intake_proposals "
                            "SET duplicate_of_item_id=?, updated_at=? "
                            "WHERE id=?", (duplicate_id, _now(), proposal_id))
                        conn.commit()
                        return "duplicate", _row_to_item(item)
            photo = self._photo_row(conn, proposal["photo_id"]) or {}
            notes = (merged.get("notes") or "").strip()
            photo_ref = "Added from intake photo"
            if photo.get("hint"):
                photo_ref += f" ({photo['hint']})"
            notes = f"{notes}\n{photo_ref}".strip() if notes else photo_ref
            item = default_item(
                kind=merged.get("kind") or "book",
                format=merged.get("format") or "",
                title=merged.get("title") or "",
                creator=merged.get("creator") or "",
                year=merged.get("year"),
                genre=merged.get("genre") or "",
                location=merged.get("location") or "",
                source="photo-intake",
                isbn=merged.get("isbn") or "",
                barcode=merged.get("barcode") or "",
                published_date=merged.get("published_date") or "",
                cover_url=merged.get("cover_url") or "",
                cover_data=merged.get("cover_data") or "",
                notes=notes,
            )
            self._insert(conn, item)
            now = _now()
            conn.execute(
                "UPDATE intake_proposals SET status='approved', "
                "created_item_id=?, duplicate_of_item_id=?, kind=?, title=?, "
                "creator=?, year=?, format=?, genre=?, location=?, isbn=?, "
                "barcode=?, published_date=?, notes=?, updated_at=? "
                "WHERE id=?",
                (item["id"], duplicate_id if force else None,
                 item["kind"], item["title"], item["creator"], item["year"],
                 item["format"], item["genre"], item["location"],
                 item["isbn"], item["barcode"], item["published_date"],
                 merged.get("notes") or "",
                 now, proposal_id))
            self._refresh_photo_status(conn, proposal["photo_id"])
            conn.commit()
            return "approved", self.get_item(item["id"])

    def reject_proposal(self, proposal_id):
        with _lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM intake_proposals WHERE id=?",
                (proposal_id,)).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE intake_proposals SET status='rejected', updated_at=? "
                "WHERE id=?", (_now(), proposal_id))
            self._refresh_photo_status(conn, row["photo_id"])
            conn.commit()
            return self.get_proposal(proposal_id)

    def approve_all_proposals(self, photo_id=None, batch_id=None):
        """Approve the pending non-duplicate proposals of a photo or batch."""
        approved = skipped_duplicates = 0
        for proposal in self.list_proposals(
                photo_id=photo_id, batch_id=batch_id, status="pending"):
            if proposal["duplicate_of_item_id"]:
                skipped_duplicates += 1
                continue
            outcome, _ = self.approve_proposal(proposal["id"])
            if outcome == "approved":
                approved += 1
            elif outcome == "duplicate":
                skipped_duplicates += 1
        return {"approved": approved,
                "skipped_duplicates": skipped_duplicates}

    def intake_backup(self):
        with self._connect() as conn:
            photos = [dict(r) for r in conn.execute(
                "SELECT * FROM intake_photos ORDER BY created_at").fetchall()]
            proposals = [dict(r) for r in conn.execute(
                "SELECT * FROM intake_proposals ORDER BY created_at").fetchall()]
            batches = [dict(r) for r in conn.execute(
                "SELECT * FROM intake_batches ORDER BY created_at").fetchall()]
        return {"photos": photos, "proposals": proposals, "batches": batches}

    def import_intake(self, intake, mode="merge"):
        """Restore intake metadata/proposals from a backup (not photo bytes;
        use the export.zip manifest + files for those)."""
        if not isinstance(intake, dict):
            return {"photos": 0, "proposals": 0}
        photo_fields = (
            "id", "stored_filename", "original_filename", "mime", "bytes",
            "width", "height", "sha256", "hint", "default_kind",
            "default_location", "status", "agent_note", "batch_id", "seq",
            "created_at", "processed_at")
        proposal_fields = (
            "id", "photo_id", "kind", "title", "creator", "year", "format",
            "genre", "location", "isbn", "barcode", "notes", "confidence",
            "evidence", "status", "created_item_id", "duplicate_of_item_id",
            "published_date", "cover_url", "cover_data", "cover_match",
            "edition_match", "looked_up", "found_at",
            "created_at", "updated_at")
        # A backup made before a column existed has no value for it.
        defaults = {column: 0 if column == "seq" else ""
                    for table in ("intake_photos", "intake_proposals")
                    for column in _ADDED_COLUMNS[table]}
        imported_photos = imported_proposals = 0
        with _lock, self._connect() as conn:
            if mode == "replace":
                conn.execute("DELETE FROM intake_proposals")
                conn.execute("DELETE FROM intake_photos")
                conn.execute("DELETE FROM intake_batches")
            for entry in intake.get("batches") or []:
                if (not isinstance(entry, dict) or not entry.get("id")
                        or entry.get("kind") not in BATCH_KINDS):
                    continue
                conn.execute(
                    "INSERT OR IGNORE INTO intake_batches "
                    "(id, kind, location, next_seq, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (entry["id"], entry["kind"], entry.get("location") or "",
                     entry.get("next_seq") or 1,
                     entry.get("created_at") or _now()))
            for entry in intake.get("photos") or []:
                if not isinstance(entry, dict) or not entry.get("id"):
                    continue
                if conn.execute(
                        "SELECT 1 FROM intake_photos WHERE id=?",
                        (entry["id"],)).fetchone():
                    continue
                values = [entry.get(f, defaults.get(f)) for f in photo_fields]
                conn.execute(
                    f"INSERT INTO intake_photos ({', '.join(photo_fields)}) "
                    f"VALUES ({', '.join('?' for _ in photo_fields)})", values)
                imported_photos += 1
            for entry in intake.get("proposals") or []:
                if not isinstance(entry, dict) or not entry.get("id"):
                    continue
                if conn.execute(
                        "SELECT 1 FROM intake_proposals WHERE id=?",
                        (entry["id"],)).fetchone():
                    continue
                if not conn.execute(
                        "SELECT 1 FROM intake_photos WHERE id=?",
                        (entry.get("photo_id"),)).fetchone():
                    continue
                values = [entry.get(f, defaults.get(f))
                          for f in proposal_fields]
                conn.execute(
                    f"INSERT INTO intake_proposals "
                    f"({', '.join(proposal_fields)}) "
                    f"VALUES ({', '.join('?' for _ in proposal_fields)})",
                    values)
                imported_proposals += 1
            conn.commit()
        return {"photos": imported_photos, "proposals": imported_proposals}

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


def _title_creator_key(proposal):
    # Keeps letters of every script, unlike _match_key: two Japanese titles
    # must not both reduce to an empty key.
    return tuple(re.sub(r"[\W_]+", " ", proposal.get(field) or "")
                 .strip().casefold() for field in ("title", "creator"))
