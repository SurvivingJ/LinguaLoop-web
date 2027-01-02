"""SQLite storage for the Library app.

``items`` holds every kind (book / movie / tv / music), one row per physical
copy: a DVD and a Blu-ray of one film are two items. Around it:

  log          readings and viewings; both dates are optional
  loans        who has what, and what has come back
  people       the authors of the books, linked through item_people
  works        an author's bibliography, for the "read them all" checklist
  bingo_cards  one card per month

A database from before the log and the ledger is copied to
library.db.before-upgrade and converted when it is opened. On first run, if the
database is empty and legacy JSON files (books.json, videos.json,
watched.json) exist in the data directory, they are migrated in and left
untouched on disk. A meta flag prevents re-migration if the catalogue is later
emptied on purpose.
"""

import json
import os
import sqlite3
import threading
import uuid
from collections import Counter
from datetime import datetime, timezone

from isbn_utils import normalize_isbn
from matching import (different_copy, key, name_key, normalise_format,
                      split_names)

KINDS = ("book", "movie", "tv", "music")
STATUSES = ("owned", "wishlist", "not_owned")
PROGRESS_VALUES = ("", "in_progress", "read", "watched", "listened")
FINISHED_WORD = {"book": "read", "movie": "watched", "tv": "watched",
                 "music": "listened"}
SOURCES = ("manual", "jellyfin", "import", "photo-intake")

# A photo batch is all one thing. What each batch kind allows its entries to
# be; the first is the default. A DVD batch covers any film or TV disc.
BATCH_KINDS = {"book": ("book",), "dvd": ("movie", "tv")}

ITEM_FIELDS = (
    "id", "kind", "format", "title", "creator", "year", "first_year", "genre",
    "location", "status", "progress", "rating", "source", "isbn", "barcode",
    "jellyfin_id", "external_ids", "cover_url", "cover_data", "spine_color",
    "publisher", "page_count", "overview", "runtime_minutes", "notes",
    "jellyfin_present", "image_tag", "published_date", "work_id",
    "enriched_at", "jellyfin_seen", "created_at", "updated_at",
)
LOG_FIELDS = ("id", "item_id", "started_on", "finished", "finished_on",
              "source", "created_at", "updated_at")
LOAN_FIELDS = ("id", "item_id", "borrower", "lent_on", "returned",
               "returned_on", "notes", "created_at", "updated_at")
PERSON_FIELDS = ("id", "name", "name_key", "ol_key", "birth_year",
                 "death_year", "photo_url", "photo_data", "works_fetched_at",
                 "created_at")
WORK_FIELDS = ("id", "person_id", "title", "alt_title", "first_year",
               "ol_key", "cover_url", "cover_data", "edition_count", "counts",
               "created_at")

_ITEMS_TABLE = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'book',
    format TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    creator TEXT NOT NULL DEFAULT '',
    year INTEGER,
    first_year INTEGER,
    genre TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'owned',
    progress TEXT NOT NULL DEFAULT '',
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
    work_id TEXT NOT NULL DEFAULT '',
    enriched_at TEXT NOT NULL DEFAULT '',
    jellyfin_seen TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

_ITEM_INDEXES = tuple(
    f"CREATE INDEX IF NOT EXISTS idx_items_{name} ON items({column})"
    for name, column in (("kind", "kind"), ("isbn", "isbn"),
                         ("barcode", "barcode"), ("jellyfin", "jellyfin_id")))

_SCHEMA = _ITEMS_TABLE + ";\n" + ";\n".join(_ITEM_INDEXES) + """;
CREATE TABLE IF NOT EXISTS log (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    started_on TEXT NOT NULL DEFAULT '',
    finished INTEGER NOT NULL DEFAULT 0,
    finished_on TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_log_item ON log(item_id);
CREATE TABLE IF NOT EXISTS loans (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    borrower TEXT NOT NULL DEFAULT '',
    lent_on TEXT NOT NULL DEFAULT '',
    returned INTEGER NOT NULL DEFAULT 0,
    returned_on TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_loans_item ON loans(item_id);
CREATE TABLE IF NOT EXISTS people (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    ol_key TEXT NOT NULL DEFAULT '',
    birth_year INTEGER,
    death_year INTEGER,
    photo_url TEXT NOT NULL DEFAULT '',
    photo_data TEXT NOT NULL DEFAULT '',
    works_fetched_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS item_people (
    item_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (item_id, person_id)
);
CREATE INDEX IF NOT EXISTS idx_item_people_person ON item_people(person_id);
CREATE TABLE IF NOT EXISTS works (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    title TEXT NOT NULL,
    alt_title TEXT NOT NULL DEFAULT '',
    first_year INTEGER,
    ol_key TEXT NOT NULL DEFAULT '',
    cover_url TEXT NOT NULL DEFAULT '',
    cover_data TEXT NOT NULL DEFAULT '',
    edition_count INTEGER NOT NULL DEFAULT 0,
    counts INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_works_person ON works(person_id);
CREATE TABLE IF NOT EXISTS bingo_cards (
    month TEXT PRIMARY KEY,
    squares TEXT NOT NULL,
    created_at TEXT NOT NULL
);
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
    page_count INTEGER,
    publisher TEXT NOT NULL DEFAULT '',
    first_year INTEGER,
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
    "items": {
        "published_date": "TEXT NOT NULL DEFAULT ''",
        "first_year": "INTEGER",
        "work_id": "TEXT NOT NULL DEFAULT ''",
        "enriched_at": "TEXT NOT NULL DEFAULT ''",
        "jellyfin_seen": "TEXT NOT NULL DEFAULT ''",
    },
    "intake_photos": {
        "batch_id": "TEXT NOT NULL DEFAULT ''",
        "seq": "INTEGER NOT NULL DEFAULT 0",
    },
    "intake_proposals": {
        **{column: "TEXT NOT NULL DEFAULT ''" for column in (
            "published_date", "cover_url", "cover_data", "cover_match",
            "edition_match", "looked_up", "found_at", "publisher")},
        "page_count": "INTEGER",
        "first_year": "INTEGER",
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
        "first_year": None,
        "genre": "",
        "location": "",
        "status": "owned",
        "progress": "",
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
        "work_id": "",
        "enriched_at": "",
        "jellyfin_seen": "",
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
    # When the thing was first out, for putting the shelves in century order.
    # A book's ``year`` is this edition's, so only first_year will do.
    item["original_year"] = item["first_year"] or (
        None if item["kind"] == "book" else item["year"])
    return item


def upgrade_record(old):
    """Read an item saved before there was a log and a ledger.

    -> (status, log entry or None, loan or None). Used on an old database, on
    legacy JSON and on a version 1 backup.
    """
    status = old.get("status") or "owned"
    loan = None
    if status == "loaned":
        status, loan = "owned", {"borrower": ""}
    elif status == "owned" and old.get("is_owned") in (0, False, "0"):
        status = "not_owned"
    entry = None
    progress = old.get("progress") or ""
    if progress:
        date = str(old.get("progress_date") or "")
        finished = progress != "in_progress"
        entry = {"finished": finished,
                 "started_on": "" if finished else date,
                 "finished_on": date if finished else ""}
    return status, entry, loan


def _first_entry(fields):
    """The log entry a new item arrives with, if it says anything about one."""
    progress = fields.get("progress") or ""
    started = fields.get("started_on") or ""
    finished_on = fields.get("finished_on") or ""
    if not (progress or started or finished_on):
        return None
    finished = bool(finished_on) or progress not in ("", "in_progress")
    return {"finished": finished, "started_on": started,
            "finished_on": finished_on}


def _entry_order(entry):
    return (entry["finished_on"] or entry["started_on"], entry["created_at"])


class LibraryStore:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.db_path = os.path.join(data_dir, "library.db")
        with self._connect() as conn:
            old = "is_owned" in self._columns(conn, "items")
            if old:
                self._back_up(conn)
            conn.executescript(_SCHEMA)
            self._add_missing_columns(conn)
            if old:
                self._upgrade_items(conn)
        self._maybe_migrate_legacy()

    @staticmethod
    def _columns(conn, table):
        return {row["name"] for row in
                conn.execute(f"PRAGMA table_info({table})")}

    def _back_up(self, conn):
        target = self.db_path + ".before-upgrade"
        if os.path.exists(target):
            return
        copy = sqlite3.connect(target + ".tmp")
        try:
            conn.backup(copy)
        finally:
            copy.close()
        os.replace(target + ".tmp", target)

    def _upgrade_items(self, conn):
        """Move ownership, progress and loans off the item, all or nothing."""
        conn.execute("BEGIN IMMEDIATE")
        rows = [dict(r) for r in conn.execute("SELECT * FROM items")]
        for row in rows:
            status, entry, loan = upgrade_record(row)
            conn.execute("UPDATE items SET status=? WHERE id=?",
                         (status, row["id"]))
            if entry:
                self._add_log(conn, row["id"], entry, source="migrated")
            if loan:
                self._add_loan(conn, row["id"], loan)
            self._refresh_progress(conn, row["id"], touch=False)
        columns = ", ".join(ITEM_FIELDS)
        conn.execute(_ITEMS_TABLE.replace(
            "CREATE TABLE IF NOT EXISTS items", "CREATE TABLE items_upgraded"))
        conn.execute(f"INSERT INTO items_upgraded ({columns}) "
                     f"SELECT {columns} FROM items")
        conn.execute("DROP TABLE items")
        conn.execute("ALTER TABLE items_upgraded RENAME TO items")
        for statement in _ITEM_INDEXES:
            conn.execute(statement)
        for row in rows:
            self._link_people(conn, row["id"], row["kind"], row["creator"])
        conn.commit()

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

    def _decorate(self, conn, items, item_id=None):
        """Add what the log and the ledger know. One item also gets both in
        full."""
        where, params = ("WHERE item_id=?", (item_id,)) if item_id else ("", ())
        history = {}
        for row in conn.execute(f"SELECT * FROM log {where}", params):
            history.setdefault(row["item_id"], []).append(dict(row))
        loans = {}
        for row in conn.execute(f"SELECT * FROM loans {where} "
                                "ORDER BY lent_on, created_at", params):
            loans.setdefault(row["item_id"], []).append(dict(row))
        for item in items:
            entries = sorted(history.get(item["id"], []), key=_entry_order)
            finished = [e for e in entries if e["finished"]]
            unfinished = [e for e in entries if not e["finished"]]
            current = (unfinished or finished or [None])[-1]
            item["started_on"] = current["started_on"] if current else ""
            item["finished_on"] = finished[-1]["finished_on"] if finished else ""
            item["times_finished"] = len(finished)
            loan = next((l for l in loans.get(item["id"], [])
                         if not l["returned"]), None)
            item["loan_id"] = loan["id"] if loan else ""
            item["lent_to"] = (loan["borrower"] or "someone") if loan else ""
            item["lent_on"] = loan["lent_on"] if loan else ""
            if item_id:
                item["log"] = entries[::-1]
                item["loans"] = loans.get(item["id"], [])[::-1]
        return items

    def list_items(self, kind=None):
        with self._connect() as conn:
            if kind:
                rows = conn.execute(
                    "SELECT * FROM items WHERE kind=? "
                    "ORDER BY lower(title), year", (kind,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM items ORDER BY lower(title), year").fetchall()
            return self._decorate(conn, [_row_to_item(r) for r in rows])

    def get_item(self, item_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            if row is None:
                return None
            return self._decorate(conn, [_row_to_item(row)], item_id)[0]

    def find_by_isbn(self, isbn):
        if not isbn:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM items WHERE isbn=? LIMIT 1", (isbn,)).fetchone()
        return _row_to_item(row) if row else None

    def create_item(self, fields):
        item = default_item(**{k: v for k, v in fields.items()
                               if k in ITEM_FIELDS and k != "progress"})
        entry = _first_entry(fields)
        with _lock, self._connect() as conn:
            self._insert(conn, item)
            if entry:
                self._add_log(conn, item["id"], entry)
                self._refresh_progress(conn, item["id"])
            conn.commit()
        return self.get_item(item["id"])

    def update_item(self, item_id, fields):
        updates = {k: v for k, v in fields.items() if k in ITEM_FIELDS
                   and k not in ("id", "created_at", "progress")}
        progress = fields.get("progress")
        if not updates and progress is None:
            return self.get_item(item_id)
        with _lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM items WHERE id=?",
                               (item_id,)).fetchone()
            if row is None:
                return None
            # What was looked up belonged to the old title, author or ISBN.
            if any(k in updates and updates[k] != row[k]
                   for k in ("title", "creator", "isbn")):
                updates.setdefault("enriched_at", "")
            updates["updated_at"] = _now()
            if isinstance(updates.get("external_ids"), dict):
                updates["external_ids"] = json.dumps(updates["external_ids"])
            assignments = ", ".join(f"{k}=?" for k in updates)
            conn.execute(f"UPDATE items SET {assignments} WHERE id=?",
                         (*updates.values(), item_id))
            if progress is not None:
                self._apply_progress(conn, item_id, progress)
            if progress is not None or "kind" in updates:
                self._refresh_progress(conn, item_id)
            if "kind" in updates or "creator" in updates:
                self._link_people(
                    conn, item_id, updates.get("kind", row["kind"]),
                    updates.get("creator", row["creator"]))
            conn.commit()
        return self.get_item(item_id)

    def delete_item(self, item_id):
        with _lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM items WHERE id=?", (item_id,))
            for table in ("log", "loans", "item_people"):
                conn.execute(f"DELETE FROM {table} WHERE item_id=?", (item_id,))
            self._prune_people(conn)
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
        self._link_people(conn, item["id"], item["kind"], item["creator"])

    @staticmethod
    def _insert_row(conn, table, fields, row, verb="INSERT"):
        conn.execute(
            f"{verb} INTO {table} ({', '.join(fields)}) "
            f"VALUES ({', '.join('?' for _ in fields)})",
            [row[f] for f in fields])

    # -- the log: readings and viewings ------------------------------------

    def _add_log(self, conn, item_id, entry, source="manual"):
        now = _now()
        row = {"id": str(uuid.uuid4()), "item_id": item_id,
               "started_on": entry.get("started_on") or "",
               "finished": 1 if entry.get("finished")
                           or entry.get("finished_on") else 0,
               "finished_on": entry.get("finished_on") or "",
               "source": source, "created_at": now, "updated_at": now}
        self._insert_row(conn, "log", LOG_FIELDS, row)
        return row["id"]

    def _refresh_progress(self, conn, item_id, touch=True):
        """items.progress is a summary of the log, kept for lists and search."""
        row = conn.execute("SELECT kind FROM items WHERE id=?",
                           (item_id,)).fetchone()
        if row is None:
            return
        states = {r["finished"] for r in conn.execute(
            "SELECT finished FROM log WHERE item_id=?", (item_id,))}
        progress = ("in_progress" if 0 in states else
                    FINISHED_WORD.get(row["kind"], "read") if states else "")
        conn.execute("UPDATE items SET progress=? WHERE id=?",
                     (progress, item_id))
        if touch:
            conn.execute("UPDATE items SET updated_at=? WHERE id=?",
                         (_now(), item_id))

    def _apply_progress(self, conn, item_id, progress):
        """Turn "it is now read / in progress / not started" into the log.
        Finished readings are history and are never dropped this way."""
        entries = conn.execute("SELECT id, finished FROM log WHERE item_id=?",
                               (item_id,)).fetchall()
        unfinished = [e["id"] for e in entries if not e["finished"]]
        if not progress:
            conn.execute("DELETE FROM log WHERE item_id=? AND finished=0",
                         (item_id,))
        elif progress == "in_progress":
            if not unfinished:
                self._add_log(conn, item_id, {})
        elif unfinished:
            conn.execute("UPDATE log SET finished=1, updated_at=? WHERE id=?",
                         (_now(), unfinished[0]))
        elif not entries:
            self._add_log(conn, item_id, {"finished": True})

    def get_log(self, log_id):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM log WHERE id=?",
                               (log_id,)).fetchone()
        return dict(row) if row else None

    def list_log(self):
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM log ORDER BY created_at")]

    def add_log(self, item_id, entry):
        with _lock, self._connect() as conn:
            if conn.execute("SELECT 1 FROM items WHERE id=?",
                            (item_id,)).fetchone() is None:
                return None
            log_id = self._add_log(conn, item_id, entry)
            self._refresh_progress(conn, item_id)
            conn.commit()
        return self.get_log(log_id)

    def update_log(self, log_id, fields):
        """fields: started_on, finished_on, finished."""
        with _lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM log WHERE id=?",
                               (log_id,)).fetchone()
            if row is None:
                return None
            entry = {**dict(row), **fields, "updated_at": _now()}
            if fields.get("finished_on"):
                entry["finished"] = 1
            entry["finished"] = 1 if entry["finished"] else 0
            if not entry["finished"]:
                entry["finished_on"] = ""
            self._insert_row(conn, "log", LOG_FIELDS, entry,
                             "INSERT OR REPLACE")
            self._refresh_progress(conn, row["item_id"])
            conn.commit()
        return self.get_log(log_id)

    def delete_log(self, log_id):
        with _lock, self._connect() as conn:
            row = conn.execute("SELECT item_id FROM log WHERE id=?",
                               (log_id,)).fetchone()
            if row is None:
                return False
            conn.execute("DELETE FROM log WHERE id=?", (log_id,))
            self._refresh_progress(conn, row["item_id"])
            conn.commit()
            return True

    # -- the lending ledger ------------------------------------------------

    def _add_loan(self, conn, item_id, loan):
        now = _now()
        row = {"id": str(uuid.uuid4()), "item_id": item_id,
               "borrower": loan.get("borrower") or "",
               "lent_on": loan.get("lent_on") or "", "returned": 0,
               "returned_on": "", "notes": loan.get("notes") or "",
               "created_at": now, "updated_at": now}
        self._insert_row(conn, "loans", LOAN_FIELDS, row)
        return row["id"]

    def lend(self, item_id, loan):
        """-> (outcome, loan): 'lent', 'not_found', 'not_yours' (only things
        James owns can go out) or 'already' (it is still out)."""
        with _lock, self._connect() as conn:
            item = conn.execute("SELECT status FROM items WHERE id=?",
                                (item_id,)).fetchone()
            if item is None:
                return "not_found", None
            if item["status"] != "owned":
                return "not_yours", None
            out = conn.execute(
                "SELECT * FROM loans WHERE item_id=? AND returned=0",
                (item_id,)).fetchone()
            if out is not None:
                return "already", dict(out)
            loan_id = self._add_loan(conn, item_id, loan)
            conn.commit()
        return "lent", self.get_loan(loan_id)

    def get_loan(self, loan_id):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM loans WHERE id=?",
                               (loan_id,)).fetchone()
        return dict(row) if row else None

    def update_loan(self, loan_id, fields):
        """-> the loan, None if there isn't one, or 'already' when it can't be
        out again because another loan of the item is open."""
        with _lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM loans WHERE id=?",
                               (loan_id,)).fetchone()
            if row is None:
                return None
            loan = {**dict(row), **fields, "updated_at": _now()}
            if fields.get("returned_on"):
                loan["returned"] = 1
            loan["returned"] = 1 if loan["returned"] else 0
            if row["returned"] and not loan["returned"] and conn.execute(
                    "SELECT 1 FROM loans WHERE item_id=? AND returned=0",
                    (loan["item_id"],)).fetchone():
                return "already"
            self._insert_row(conn, "loans", LOAN_FIELDS, loan,
                             "INSERT OR REPLACE")
            conn.commit()
        return self.get_loan(loan_id)

    def delete_loan(self, loan_id):
        with _lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM loans WHERE id=?", (loan_id,))
            conn.commit()
            return cur.rowcount > 0

    def list_loans(self, open_only=False):
        """The ledger: what is out first (longest out at the top), then what
        has come back."""
        where = "WHERE l.returned=0" if open_only else ""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT l.*, i.title, i.creator, i.kind, i.format, i.cover_url "
                f"FROM loans l JOIN items i ON i.id=l.item_id {where} "
                "ORDER BY l.returned, CASE WHEN l.returned THEN '' "
                "ELSE l.lent_on END, l.returned_on DESC, l.created_at"
            ).fetchall()
        return [dict(r) for r in rows]

    # -- authors and their works -------------------------------------------

    def _link_people(self, conn, item_id, kind, creator):
        """Keep the authors of a book in step with its author field."""
        conn.execute("DELETE FROM item_people WHERE item_id=?", (item_id,))
        if kind == "book":
            for position, name in enumerate(split_names(creator)):
                row = conn.execute("SELECT id FROM people WHERE name_key=?",
                                   (name_key(name),)).fetchone()
                person_id = row["id"] if row else str(uuid.uuid4())
                if row is None:
                    self._add_person(conn, person_id, name)
                conn.execute(
                    "INSERT OR IGNORE INTO item_people "
                    "(item_id, person_id, position) VALUES (?, ?, ?)",
                    (item_id, person_id, position))
        self._prune_people(conn)

    def _add_person(self, conn, person_id, name):
        person = {field: "" for field in PERSON_FIELDS}
        person.update(id=person_id, name=name, name_key=name_key(name),
                      birth_year=None, death_year=None, created_at=_now())
        self._insert_row(conn, "people", PERSON_FIELDS, person)

    @staticmethod
    def _prune_people(conn):
        """Forget authors with no books, unless their works were fetched."""
        conn.execute("DELETE FROM people WHERE works_fetched_at='' AND id "
                     "NOT IN (SELECT person_id FROM item_people)")

    def get_person(self, person_id):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM people WHERE id=?",
                               (person_id,)).fetchone()
        return dict(row) if row else None

    def author_shelves(self, person_id=None):
        """-> [(person, their items, their works)] for authors with a book
        here. Works come without cover bytes."""
        items = {item["id"]: item for item in self.list_items("book")}
        where, params = ("WHERE person_id=?", (person_id,)) if person_id \
            else ("", ())
        columns = ", ".join(f for f in WORK_FIELDS if f != "cover_data")
        with self._connect() as conn:
            links, works = {}, {}
            for row in conn.execute(
                    f"SELECT * FROM item_people {where}", params):
                if row["item_id"] in items:
                    links.setdefault(row["person_id"], []).append(
                        items[row["item_id"]])
            for row in conn.execute(
                    f"SELECT {columns} FROM works {where} "
                    "ORDER BY first_year IS NULL, first_year, title", params):
                works.setdefault(row["person_id"], []).append(dict(row))
            people = [dict(r) for r in conn.execute(
                "SELECT * FROM people ORDER BY name_key")]
        return [(p, links[p["id"]], works.get(p["id"], []))
                for p in people if p["id"] in links]

    def save_author(self, person_id, details, works):
        """Store what was fetched about an author. A work already listed keeps
        its id and whether James counts it."""
        with _lock, self._connect() as conn:
            fields = {k: details[k] for k in (
                "ol_key", "birth_year", "death_year", "photo_url",
                "photo_data") if k in details}
            fields["works_fetched_at"] = _now()
            assignments = ", ".join(f"{k}=?" for k in fields)
            conn.execute(f"UPDATE people SET {assignments} WHERE id=?",
                         (*fields.values(), person_id))
            old = {r["ol_key"]: dict(r) for r in conn.execute(
                "SELECT * FROM works WHERE person_id=?", (person_id,))}
            conn.execute("DELETE FROM works WHERE person_id=?", (person_id,))
            for work in works:
                before = old.get(work["ol_key"])
                row = {"id": str(uuid.uuid4()), "person_id": person_id,
                       "cover_data": "", "created_at": _now(), **work}
                if before:
                    row.update(id=before["id"], counts=before["counts"],
                               created_at=before["created_at"])
                    if before["cover_url"] == row["cover_url"]:
                        row["cover_data"] = before["cover_data"]
                self._insert_row(conn, "works", WORK_FIELDS, row,
                                 "INSERT OR REPLACE")
            conn.commit()

    def get_work(self, work_id):
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM works WHERE id=?",
                               (work_id,)).fetchone()
        return dict(row) if row else None

    def _set_one(self, table, column, row_id, value):
        with _lock, self._connect() as conn:
            cur = conn.execute(f"UPDATE {table} SET {column}=? WHERE id=?",
                               (value, row_id))
            conn.commit()
            return cur.rowcount > 0

    def set_work_counts(self, work_id, counts):
        return self._set_one("works", "counts", work_id, 1 if counts else 0)

    def cache_work_cover(self, work_id, data_uri):
        self._set_one("works", "cover_data", work_id, data_uri)

    def cache_person_photo(self, person_id, data_uri):
        self._set_one("people", "photo_data", person_id, data_uri)

    # -- bingo ---------------------------------------------------------------

    def get_bingo_card(self, month):
        with self._connect() as conn:
            row = conn.execute("SELECT squares FROM bingo_cards WHERE month=?",
                               (month,)).fetchone()
        return json.loads(row["squares"]) if row else None

    def save_bingo_card(self, month, squares):
        """The first card dealt for a month is the card for that month."""
        with _lock, self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO bingo_cards (month, squares, "
                "created_at) VALUES (?, ?, ?)",
                (month, json.dumps(squares), _now()))
            conn.commit()
        return self.get_bingo_card(month)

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
        location, status, notes, rating) are never overwritten. Titles missing
        from this sync are flagged jellyfin_present=0, never deleted. Manual
        items are untouched. What Jellyfin has played is written to the log.
        """
        added = updated = logged = 0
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
                    item_id = item["id"]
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
                    item_id = existing["id"]
                    updated += 1
                if entry.get("watch"):
                    logged += self._record_watch(conn, item_id, entry["watch"])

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
                "synced": added + updated, "logged": logged}

    def _record_watch(self, conn, item_id, watch):
        """Log what Jellyfin played, once. jellyfin_seen remembers what has
        been logged, so an entry James deletes stays deleted. Re-watches are
        logged by hand: Jellyfin's last-played date moves on any replay."""
        seen = conn.execute("SELECT jellyfin_seen FROM items WHERE id=?",
                            (item_id,)).fetchone()["jellyfin_seen"]
        state = "finished" if watch.get("finished") else "started"
        if seen in ("finished", state):
            return 0
        conn.execute("UPDATE items SET jellyfin_seen=? WHERE id=?",
                     (state, item_id))
        entries = conn.execute("SELECT id, finished FROM log WHERE item_id=?",
                               (item_id,)).fetchall()
        unfinished = [e["id"] for e in entries if not e["finished"]]
        if state == "finished" and unfinished:
            conn.execute(
                "UPDATE log SET finished=1, finished_on=?, updated_at=? "
                "WHERE id=?",
                (watch.get("finished_on") or "", _now(), unfinished[0]))
        elif not entries:
            self._add_log(conn, item_id, watch, source="jellyfin")
        else:
            return 0
        self._refresh_progress(conn, item_id)
        return 1

    # -- backup / restore -------------------------------------------------

    def export_backup(self):
        """Everything James entered. Author photos and work covers are caches
        of public images and are fetched again when wanted."""
        items = []
        for item in self.list_items():
            items.append({k: item.get(k) for k in ITEM_FIELDS})
        with self._connect() as conn:
            def rows(table, drop=()):
                return [{k: r[k] for k in r.keys() if k not in drop} for r in
                        conn.execute(f"SELECT * FROM {table} ORDER BY created_at")]
            records = {
                "log": rows("log"),
                "loans": rows("loans"),
                "people": rows("people", drop=("photo_data",)),
                "works": rows("works", drop=("cover_data",)),
                "bingo": [{"month": r["month"],
                           "squares": json.loads(r["squares"])} for r in
                          conn.execute("SELECT * FROM bingo_cards")],
            }
        return {
            "version": 2,
            "exported_at": _now(),
            "items": items,
            **records,
            # Intake metadata + proposals (photo bytes travel separately
            # via GET /api/intake/export.zip).
            "intake": self.intake_backup(),
        }

    def import_backup(self, items, records, mode="merge"):
        """Import validated items and their records. mode='replace' wipes
        first. The caller gives every item an id, so records can point at it.
        """
        imported = skipped = 0
        with _lock, self._connect() as conn:
            if mode == "replace":
                for table in ("items", "log", "loans", "item_people",
                              "people", "works", "bingo_cards"):
                    conn.execute(f"DELETE FROM {table}")
            touched = set()
            for fields in items:
                item_id = fields["id"]
                exists = conn.execute(
                    "SELECT 1 FROM items WHERE id=?", (item_id,)).fetchone()
                item = default_item(**{k: v for k, v in fields.items()
                                       if k in ITEM_FIELDS and k != "progress"})
                if exists and mode != "replace":
                    updates = {k: item[k] for k in ITEM_FIELDS
                               if k not in ("id", "created_at", "progress")}
                    if isinstance(updates.get("external_ids"), dict):
                        updates["external_ids"] = json.dumps(updates["external_ids"])
                    assignments = ", ".join(f"{k}=?" for k in updates)
                    conn.execute(
                        f"UPDATE items SET {assignments} WHERE id=?",
                        (*updates.values(), item_id))
                    self._link_people(conn, item_id, item["kind"],
                                      item["creator"])
                elif exists:
                    skipped += 1
                    continue
                else:
                    self._insert(conn, item)
                touched.add(item_id)
                imported += 1

            for table, columns in (("log", LOG_FIELDS), ("loans", LOAN_FIELDS)):
                for row in records.get(table, ()):
                    if row["item_id"] in touched:
                        self._insert_row(conn, table, columns, row,
                                         "INSERT OR REPLACE")
            # Authors were just rebuilt from the items; give them back what
            # had been fetched.
            person_ids = {}
            for person in records.get("people", ()):
                row = conn.execute("SELECT id FROM people WHERE name_key=?",
                                   (person["name_key"],)).fetchone()
                if row is None:
                    continue
                person_ids[person["id"]] = row["id"]
                conn.execute(
                    "UPDATE people SET ol_key=?, birth_year=?, death_year=?, "
                    "photo_url=?, works_fetched_at=? WHERE id=?",
                    (person["ol_key"], person["birth_year"],
                     person["death_year"], person["photo_url"],
                     person["works_fetched_at"], row["id"]))
            for work in records.get("works", ()):
                if work["person_id"] in person_ids:
                    self._insert_row(
                        conn, "works", WORK_FIELDS,
                        {**work, "person_id": person_ids[work["person_id"]],
                         "cover_data": ""}, "INSERT OR REPLACE")
            for card in records.get("bingo", ()):
                conn.execute(
                    "INSERT OR REPLACE INTO bingo_cards (month, squares, "
                    "created_at) VALUES (?, ?, ?)",
                    (card["month"], json.dumps(card["squares"]), _now()))
            for item_id in touched:
                self._refresh_progress(conn, item_id, touch=False)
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
        decided = [_proposal_key(p) for p in self.list_proposals(photo_id)
                   if p["status"] != "pending"]
        exact = Counter(decided)
        loose = Counter(k[:2] for k in decided)
        left = []
        # The same format first, so an approved DVD doesn't hide the Blu-ray.
        for proposal in proposals:
            k = _proposal_key(proposal)
            if exact[k] and loose[k[:2]]:
                exact[k] -= 1
                loose[k[:2]] -= 1
            else:
                left.append(proposal)
        # Then any format: James may have corrected it when he approved.
        fresh = []
        for proposal in left:
            k = _proposal_key(proposal)[:2]
            if loose[k]:
                loose[k] -= 1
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
        title_key = key(proposal.get("title"))
        creator_key = name_key(proposal.get("creator"))
        if not title_key:
            return None
        rows = conn.execute(
            "SELECT id, kind, title, creator, format, year FROM items "
            "WHERE kind=?", (proposal.get("kind") or "book",)).fetchall()
        for row in rows:
            if key(row["title"]) != title_key:
                continue
            existing_creator = name_key(row["creator"])
            if (creator_key and existing_creator
                    and creator_key != existing_creator):
                continue
            if not different_copy(dict(proposal), dict(row)):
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
                    "page_count": proposal.get("page_count"),
                    "publisher": proposal.get("publisher") or "",
                    "first_year": proposal.get("first_year"),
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
                page_count=merged.get("page_count"),
                publisher=merged.get("publisher") or "",
                first_year=merged.get("first_year"),
                notes=notes,
            )
            self._insert(conn, item)
            now = _now()
            conn.execute(
                "UPDATE intake_proposals SET status='approved', "
                "created_item_id=?, duplicate_of_item_id=?, kind=?, title=?, "
                "creator=?, year=?, format=?, genre=?, location=?, isbn=?, "
                "barcode=?, published_date=?, notes=?, page_count=?, "
                "publisher=?, first_year=?, updated_at=? "
                "WHERE id=?",
                (item["id"], duplicate_id if force else None,
                 item["kind"], item["title"], item["creator"], item["year"],
                 item["format"], item["genre"], item["location"],
                 item["isbn"], item["barcode"], item["published_date"],
                 merged.get("notes") or "", item["page_count"],
                 item["publisher"], item["first_year"], now, proposal_id))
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
            "genre", "location", "isbn", "barcode", "notes", "page_count",
            "publisher", "first_year", "confidence",
            "evidence", "status", "created_item_id", "duplicate_of_item_id",
            "published_date", "cover_url", "cover_data", "cover_match",
            "edition_match", "looked_up", "found_at",
            "created_at", "updated_at")
        # A backup made before a column existed has no value for it.
        defaults = {column: 0 if column == "seq" else
                    None if definition == "INTEGER" else ""
                    for table in ("intake_photos", "intake_proposals")
                    for column, definition in _ADDED_COLUMNS[table].items()}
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
        history = {}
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

        # Watched: merge into an owned movie/tv by title + year; anything
        # unmatched is something James has seen but does not own.
        by_key = {}
        for item in items:
            if item["kind"] in ("movie", "tv"):
                by_key.setdefault((key(item["title"]), item["year"]), item)
        for entry in watched or []:
            if not isinstance(entry, dict) or not entry.get("title"):
                continue
            year = _coerce_year(entry.get("year"))
            match = by_key.get((key(entry["title"]), year))
            added = str(entry.get("added_at") or "")
            if match is None:
                kind = "tv" if str(entry.get("type", "")).lower() in (
                    "tv show", "mini-series", "anime", "series", "tv") else "movie"
                match = default_item(
                    kind=kind,
                    title=str(entry["title"]),
                    year=year,
                    status="not_owned",
                    cover_url=str(entry.get("cover_url") or ""),
                    source="import",
                    created_at=added or _now(),
                )
                items.append(match)
            elif not match["cover_url"] and entry.get("cover_url"):
                match["cover_url"] = str(entry["cover_url"])
            history[match["id"]] = {"finished": True,
                                    "finished_on": _coerce_day(added)}

        with _lock, self._connect() as conn:
            for item in items:
                self._insert(conn, item)
                if item["id"] in history:
                    self._add_log(conn, item["id"], history[item["id"]],
                                  source="migrated")
                    self._refresh_progress(conn, item["id"], touch=False)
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


def _coerce_day(value):
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return ""


def _proposal_key(proposal):
    return (key(proposal.get("title")), name_key(proposal.get("creator")),
            normalise_format(proposal.get("format")))
