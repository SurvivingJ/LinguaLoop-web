# Library

Personal catalogue of books, films/TV and music (CDs/vinyl) — what you own,
where it lives, who has borrowed it, and when you read, watched or listened to
it. The media files themselves stay where they are (Jellyfin, shelves, CD
rack).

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

- **One item per copy**, for every kind (`book` / `movie` / `tv` / `music`):
  a DVD and a Blu-ray of one film are two items. Each has a format, creator,
  year, first-published year, genre, location, status (owned / wishlist /
  not mine), rating, source, ISBN/barcode/Jellyfin ID, cover and notes. Books
  are keyed by UUID like everything else; ISBN is an attribute (stored
  normalised to ISBN-13).
- **Books:** barcode scan → Google Books + Open Library lookup with edition
  picker; bulk ISBN paste; cover search/picker; spine-colour tower view.
- **Videos:** Jellyfin sync (merge, never replace — see below) plus manual
  entries for discs that can't be ripped (Blu-rays etc.).
- **Music:** CD barcode scan → MusicBrainz lookup with Cover Art Archive
  covers; manual add/edit for everything.
- **Read & watched** shows everything you've finished or are partway through,
  split into yours and not yours. Things you don't own appear only there.
- **Authors** shows one author at a time, picked from a searchable list: their
  photo printed in two inks, how many of their books you have caught, and a
  cover for each. Tap a cover to stamp it read (with undo); a book you don't
  own is added as "not mine". "got it", "want it" and "leave off" sit under the
  ones still out there. An author is looked up on Open Library the first time
  you open them.
- **Lent** is a page of postcards: everything out on loan writes home from
  whoever has it, with the date on the postmark and your remarks as the P.S.
  Turn a card over, or press "bring me home" (with undo). "Send something off"
  lends something, each card can be edited or torn up, what has come back is
  kept as old post, and the address book shows one borrower's cards. The
  messages are a fixed set of lines in `static/js/postcards.js`.
- **Photo batches:** pick books or DVDs, photograph them on your phone, then
  download the batch on your computer as a folder Claude can work through. It
  looks up details and covers; you load the results back and approve each one.
  The app itself calls no AI API.

## What is recorded

| Record | Holds | API |
|---|---|---|
| Log | One reading or viewing. Start and finish dates are both optional and may be just a year; a re-read is another entry. | `POST /api/items/<id>/log`, `PATCH`/`DELETE /api/log/<id>` |
| Loans | Who has something, since when, and when it came back. Only owned things can be lent. | `GET /api/loans?open=1`, `POST /api/items/<id>/loans`, `POST /api/loans/<id>/return`, `PATCH`/`DELETE /api/loans/<id>` (`{"returned": false}` takes a return back) |
| Authors | Every book author, linked from the author field. **Fetch** adds their photo and bibliography from Open Library, for a read / owned / missing checklist. | `GET /api/authors?q=`, `GET /api/authors/<id>`, `POST /api/authors/<id>/fetch`, `GET /api/authors/<id>/photo` or `/portrait` (the two-ink print), `POST /api/works/<id>/add` |
| Bingo | One 4×4 card a month, ticked by dated finishes and loans. | `GET /api/bingo/YYYY-MM` |

`progress` on an item is a summary of its log (in progress / read / watched /
listened). A work the checklist shouldn't count can be dropped with
`PATCH /api/works/<id> {"counts": false}`; a copy whose title doesn't match is
tied to its work with `PATCH /api/items/<id> {"work_id": ...}`.

Adding a book looks up its page count, genre, publisher and first-published
year and fills only what is blank (`POST /api/items/<id>/enrich`). **Fill in
missing details** on the Books tab does the same for older books.

## Upgrading an existing library

The first start of this version converts the database: ownership, progress and
loans move off the item into the log and the loans list. Before changing anything
it copies the database to `library.db.before-upgrade` in `DATA_DIR`. To go
back, stop the app, put that file back as `library.db` (delete `library.db-wal`
and `library.db-shm`) and deploy the previous version.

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
   it holds `library.db` and `photos/` (intake photos). If the host's
   filesystem is ephemeral, the catalogue and photos will vanish on
   redeploy.
5. Install the updated `requirements.txt` (adds Pillow for cover resizing).
6. Run the sync script once with the new env vars (below) and check the
   counts; then download the phone file and open it offline.

## Environment variables

App:

| Variable | Purpose |
|---|---|
| `LIBRARY_PASSWORD` | Login password for UI + API. Unset = open (dev only). |
| `LIBRARY_SYNC_TOKEN` | Bearer token for `/api/videos/sync` + sync-state. |
| `LIBRARY_AGENT_TOKEN` | Bearer token for an agent on the intake API (optional; defaults to the sync token). Batches don't need it. |
| `LIBRARY_SECRET_KEY` | Session cookie signing key (optional). |
| `LIBRARY_COOKIE_SECURE` | `1` to mark the session cookie Secure (HTTPS). |
| `DATA_DIR` | Where `library.db`, `photos/` (and legacy JSON) live. Default `./data`. |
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
- **Never overwrites** format, location, status, notes or rating.
- **Logs what you've played:** a film watched to the end, a series started or
  finished, dated by the sync machine's clock. Each is logged once, so an entry
  you delete stays deleted; add re-watches yourself.
- Titles that vanish from Jellyfin are flagged `not in Jellyfin`, never
  deleted. Manual items are never touched.
- Posters are only re-downloaded when Jellyfin's image tag changes
  (the script checks `/api/videos/sync-state` first).

## Migration from the old JSON files

On first run, if `library.db` is empty and `data/books.json`,
`data/videos.json` or `data/watched.json` exist, they are migrated into
SQLite (books get UUIDs and normalised ISBNs; videos keep Jellyfin IDs and
posters; watched entries merge into owned films by title+year, the rest
become things you've watched but don't own). The JSON files are **left untouched** as a
backup, and a meta flag stops re-migration if you later empty the catalogue.

## Photo batches (books or DVDs)

1. **On your phone**, open the **Intake** tab and pick **All books** or
   **All DVDs**. **Choose photos** takes as many as you like from the photo
   library, so the quickest way is to shoot them all in the camera app first.
   **Take a photo** opens the camera for one at a time (phone browsers allow
   no more). Photos upload one by one and a failed one can be retried. Press
   **Finish batch** when you're done; **Add photos** reopens it.
   - Spines on a shelf work. Front covers give better cover matches, and a
     photo of the back gives the exact ISBN or barcode.
2. **On your computer**, press **Download for Claude** on the batch and unzip
   it. Open the folder in Claude (Claude Code, or a Cowork task with that
   folder) and say: *Follow CLAUDE.md and catalogue this batch.* Claude reads
   the photos, looks each item up, saves covers, and writes `results.zip`.
3. **Press Load results** on the same batch and choose `results.zip`. Review
   shows each suggestion beside its photo and cover, what was looked up rather
   than read, whether the edition is a guess, and whether the cover is the same
   one. Approve, edit or reject; **Approve all** skips likely duplicates.

| | Books | DVDs |
|---|---|---|
| Creator | Author | Director (creator for TV) |
| Date | This edition's publication date | The film's original release |
| Number | ISBN | Barcode, when it can be read or matched |
| Cover | Same as the photo, else another | Same as the photo, else another |

A DVD batch takes any film or TV disc, Blu-ray included. Loading results again
replaces what is still waiting and keeps what you decided. A second download of
a batch has only the photos added since. Formats are in `batches.py`, and the
instructions Claude gets are in `batch_kit/`.

Covers arrive inside `results.zip` and are stored in the database at 300×450
at most. A `cover_url` is accepted only from the hosts in
`COVER_HOST_SUFFIXES`.

## Photo intake by API (CDs and mixed shelves)

1. **Photograph** a shelf/rack and upload under **CDs or a mixed shelf** in the
   **Intake** tab. Add a hint ("CD rack, top shelf")
   and optionally a default kind/location — the agent uses them as context.
   Photos are stored under `DATA_DIR/photos/`, resized to max 2048px, with
   **EXIF (including GPS location) stripped** on upload. Re-uploading the
   same photo is detected by hash and skipped.
   - **HEIC:** iPhone HEIC photos can't be decoded server-side. Phones
     normally convert them when a web page asks for JPEG. If one is refused, set
     Settings → Camera → Formats → **Most Compatible**, or share/export as
     JPEG first.
2. **Run an agent** over the queue: give it `AGENT_INTAKE.md`, the app URL
   and `LIBRARY_AGENT_TOKEN`. It fetches pending photos, identifies every
   book/CD/DVD/Blu-ray it can read, and posts proposals with confidence
   and the exact spine/cover text it saw. It marks every value it looked up
   rather than read, and reports unreadable items instead of guessing. Re-running is safe: still-pending proposals are replaced,
   decided ones are kept.
3. **Review** in the Intake tab: tap a photo to see proposals beside it,
   with confidence badges and "already in library" duplicate warnings.
   Approve, edit-then-approve, or reject each one; **Approve all** takes
   everything except likely duplicates. Approved proposals become normal
   catalogue items (`source: photo-intake`); deleting a photo removes the
   file and its proposals but keeps approved items.

Privacy: photos live only on your server under `DATA_DIR/photos/`, are
served only to a logged-in session or the agent token, and are **not**
included in the standalone phone export. The JSON backup includes intake
metadata/proposals (not photo bytes); `GET /api/intake/export.zip`
downloads photos + a `manifest.json` for backup or offline agent work.

## Backup, restore, phone export

- **Backup** button / `GET /api/backup` — full JSON of every item, the log,
  loans, authors, works and bingo cards, plus intake photo metadata and
  proposals (photo bytes: see export.zip above). Author photos and checklist
  covers are fetched again rather than backed up.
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
fields, standalone export (no external references), proxy allowlist,
MusicBrainz lookup with mocked HTTP, and photo intake (EXIF stripping,
resize, hash dedupe, HEIC/non-image/oversize rejection, session + agent
token auth, proposal re-runs, duplicate flagging, approve/edit/reject/
approve-all, photo deletion keeping approved items, backup + zip export,
standalone export excluding intake). `test_batches.py` covers photo batches
from upload to catalogue, including a run of the folder's own `finish.py`.

## Phone checks after deploying

- Login prompt appears; wrong password rejected; session survives reload.
- Intake tab: pick All books, choose several photos at once (an iPhone should
  hand them over as JPEG), take one with the camera, then press Finish batch.
- Scan a book barcode → edition picker → added; scan it again → "already in
  your library".
- Scan a CD barcode on the Music tab → MusicBrainz candidates → added with
  cover.
- Add a manual Blu-ray on Videos, run the Jellyfin sync, confirm it (and
  its format/location) survives.
- Edit and delete an item from its detail view; delete a no-ISBN book.
- Authors tab: search for an author, wait for their books to arrive, stamp one
  read and undo it.
- Lent tab: send something off, turn its card over, bring it home and undo.
- Download the phone file, turn on aeroplane mode, open it — search, tabs,
  sort and detail view all work offline.
