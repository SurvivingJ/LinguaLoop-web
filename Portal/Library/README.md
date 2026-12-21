# Library

Personal catalogue of books, films/TV and music (CDs/vinyl) — what you own,
where it lives, and whether you've read/watched/listened to it. The media
files themselves stay where they are (Jellyfin, shelves, CD rack).

Hosted Flask app (phone barcode scanning needs HTTPS) with a SQLite store,
plus a standalone `library.html` export for offline browsing on the phone.

## Architecture

```
Phone browser ──► Flask app (this folder) ──► data/library.db (SQLite)
                       ▲                            ▲
Jellyfin sync script ──┘ (bearer token)             │ legacy JSON migrated
                                                    │ on first run
Export button ──► library.html (one read-only file, covers inlined)
```

- **One item model** for every kind (`book` / `movie` / `tv` / `music`):
  format, creator, year, genre, location, status (owned/wishlist/loaned),
  progress (read/watched/listened + date + rating), source
  (manual/jellyfin/import), ISBN/barcode/Jellyfin ID/provider IDs, cover,
  notes. Books are keyed by UUID like everything else; ISBN is an attribute
  (stored normalised to ISBN-13).
- **Books:** barcode scan → Google Books + Open Library lookup with edition
  picker; bulk ISBN paste; cover search/picker; spine-colour tower view.
- **Videos:** Jellyfin sync (merge, never replace — see below) plus manual
  entries for discs that can't be ripped (Blu-rays etc.).
- **Music:** CD barcode scan → MusicBrainz lookup with Cover Art Archive
  covers; manual add/edit for everything.
- **Watched** is a view over items marked watched, owned or not — no more
  duplicate silo.

## Deployment checklist (do these BEFORE deploying this version)

1. **Rotate the old Jellyfin API key.** A key was previously hardcoded in
   `scripts/jellyfin_sync.py` and committed to git. Revoke it in Jellyfin
   (Dashboard → API Keys), create a fresh one, and put the new key only in
   the sync script's environment. Removing it from the code does not remove
   it from git history — rotation is what makes the old value useless.
2. **Set `LIBRARY_PASSWORD`** (UI + API login) and **`LIBRARY_SYNC_TOKEN`**
   (bearer token for the sync script) in the app's environment. If they are
   unset the app runs open — that is for local development only.
3. Optionally set `LIBRARY_SECRET_KEY` (session signing; otherwise derived
   from the password/token) and `LIBRARY_COOKIE_SECURE=1` behind HTTPS.
4. Make sure `DATA_DIR` (default `./data`) is on **persistent storage** —
   it holds `library.db`. If the host's filesystem is ephemeral, the
   catalogue will vanish on redeploy.
5. Install the updated `requirements.txt` (adds Pillow for cover resizing).
6. Run the sync script once with the new env vars (below) and check the
   counts; then download the phone file and open it offline.

## Environment variables

App:

| Variable | Purpose |
|---|---|
| `LIBRARY_PASSWORD` | Login password for UI + API. Unset = open (dev only). |
| `LIBRARY_SYNC_TOKEN` | Bearer token for `/api/videos/sync` + sync-state. |
| `LIBRARY_SECRET_KEY` | Session cookie signing key (optional). |
| `LIBRARY_COOKIE_SECURE` | `1` to mark the session cookie Secure (HTTPS). |
| `DATA_DIR` | Where `library.db` (and legacy JSON) live. Default `./data`. |
| `PORT` | Listen port (default 5000). |

Sync script (`scripts/jellyfin_sync.py`, run wherever Jellyfin is reachable):

| Variable | Purpose |
|---|---|
| `JELLYFIN_API_KEY` | **Required.** Jellyfin Dashboard → API Keys. |
| `JELLYFIN_USER_ID` | **Required.** Your Jellyfin user ID. |
| `JELLYFIN_HOST` | Default `http://localhost:8096`. |
| `LIBRARY_URL` | Default `https://library.linguadojo.com`. |
| `LIBRARY_SYNC_TOKEN` | Must match the app's token once auth is on. |

```sh
JELLYFIN_API_KEY=... JELLYFIN_USER_ID=... LIBRARY_SYNC_TOKEN=... \
  python scripts/jellyfin_sync.py
```

## Jellyfin sync rules

- Upserts by Jellyfin ID; refreshes title/director/year/genre/overview/
  runtime/provider IDs/poster.
- **Never overwrites** format, location, status, notes, progress or rating —
  set a synced film's format to `Blu-ray` and it stays that way.
- Titles that vanish from Jellyfin are flagged `not in Jellyfin`, never
  deleted. Manual items are never touched.
- Posters are only re-downloaded when Jellyfin's image tag changes
  (the script checks `/api/videos/sync-state` first).

## Migration from the old JSON files

On first run, if `library.db` is empty and `data/books.json`,
`data/videos.json` or `data/watched.json` exist, they are migrated into
SQLite (books get UUIDs and normalised ISBNs; videos keep Jellyfin IDs and
posters; watched entries merge into owned films by title+year, the rest
become progress-only records). The JSON files are **left untouched** as a
backup, and a meta flag stops re-migration if you later empty the catalogue.

## Backup, restore, phone export

- **Backup** button / `GET /api/backup` — full JSON of every item.
- Restore: `POST /api/backup/import` (merge by ID) or
  `?mode=replace` to wipe and restore. Auth required.
- **Phone file** button / `GET /export/library.html` — one standalone,
  read-only HTML file with embedded data and inlined cover thumbnails
  (fetched/resized/cached best-effort at export time). No network needed to
  open it. Add `?covers=0` for a much smaller text-only file.
  Re-download it after catalogue updates to refresh the phone copy.

## Run locally

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
LIBRARY_PASSWORD=dev LIBRARY_SYNC_TOKEN=dev python app.py
# http://127.0.0.1:5000
```

## Tests

```sh
pip install pytest
python -m pytest tests/ -q
```

Covers auth on/off, CRUD for all kinds (including no-ISBN books),
validation, legacy migration with watched merge, sync preserving user
fields, standalone export (no external references), proxy allowlist, and
MusicBrainz lookup with mocked HTTP.

## Phone checks after deploying

- Login prompt appears; wrong password rejected; session survives reload.
- Scan a book barcode → edition picker → added; scan it again → "already in
  your library".
- Scan a CD barcode on the Music tab → MusicBrainz candidates → added with
  cover.
- Add a manual Blu-ray on Videos, run the Jellyfin sync, confirm it (and
  its format/location) survives.
- Edit and delete an item from its detail view; delete a no-ISBN book.
- Download the phone file, turn on aeroplane mode, open it — search, tabs,
  sort and detail view all work offline.
