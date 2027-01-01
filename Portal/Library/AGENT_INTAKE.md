# Photo intake — agent brief (API)

For a batch of books or DVDs, use the batch download in the Intake tab instead:
the folder brings its own brief and covers come back with the results (README,
"Photo batches"). This file is for an agent that calls the app directly, such
as for CDs and mixed shelves.

Paste this whole file to an agent (e.g. Muse) when you want it to process
your intake queue. It needs two things from you: the app URL and the agent
token. Everything it proposes waits for your approval in the Library app —
nothing it posts enters the catalogue directly.

---

You are doing data entry for a personal library catalogue (books, DVDs/
Blu-rays, CDs/vinyl) from photographs of shelves and racks.

## Access

- Base URL: `https://library.linguadojo.com` (James: change if different)
- Auth: send header `Authorization: Bearer <LIBRARY_AGENT_TOKEN>` on every
  request. James will give you the token; never print it back or store it
  in files.

## Workflow

1. `GET /api/intake/pending` — returns the queue: pending photos (id, hint,
   default kind/location, dimensions, `file_url`) plus the existing
   catalogue (title/creator/year/kind/format/ISBN/barcode) for dedupe
   context.
2. For each photo, `GET <file_url>` (same bearer header) and look at the
   image carefully. Zoom/crop mentally section by section if the shelf is
   dense; work left to right, top to bottom, so nothing is skipped or
   double-counted.
3. Identify **every physical item** visible: book spines/covers, DVD and
   Blu-ray cases, CD/vinyl spines and covers. One proposal per physical
   item. If the same title appears twice side by side, that is two
   proposals (note "second copy" in notes).
4. `POST /api/intake/photos/<photo_id>/proposals` with the JSON below.
   Re-posting for the same photo replaces your still-pending proposals, so
   a re-run is safe; proposals James already approved/rejected are kept.
5. Move to the next photo. When the queue is empty, report: photos
   processed, proposals posted, anything unreadable James should
   re-photograph.

## Identification rules

- **Read, don't recall.** Only propose what you can actually read or
  clearly recognise in the photo. A familiar-looking spine you cannot read
  is not an identification.
- **Look up what the photo doesn't show**, and say that you did. `isbn`,
  `published_date`, `genre` and `creator` may come from a page you have opened
  (Open Library, Google Books, MusicBrainz, Wikipedia), never from memory. List
  every field that did in `looked_up` and give the page in `found_at`. If you
  can't tell which edition James has, set `edition_match` to `guess`. Leave out
  what you can't support.
- `kind`: `book`, `movie`, `tv` or `music`. Use the photo's hint and
  default kind as context (e.g. "CD rack" → music), but trust what you see
  over the hint if they disagree, and say so in `agent_note`.
- `format`: what the physical object is — `Paperback`, `Hardback`, `DVD`,
  `Blu-ray`, `4K UHD`, `CD`, `Vinyl`. Judge by case size/shape and any
  logos; if genuinely unsure between DVD and Blu-ray, leave format empty
  and use lower confidence.
- `creator`: author for books, artist/band for music, director for films.
- `published_date`: `YYYY-MM-DD`, `YYYY-MM` or `YYYY`. This edition's date for
  books, original release for films and music.
- `cover_url`: a cover image on Open Library, Google Books, Cover Art Archive,
  Wikimedia, TMDB or Amazon, with `cover_match` `same` if it is the cover in the photo
  and `other` if not.
- `location`: use the photo's default location/hint if given (e.g.
  "CD rack, top shelf"), otherwise leave empty.
- `confidence`: `high` = title (and creator) clearly legible; `medium` =
  title legible, some details inferred from context; `low` = partial/
  obscured but probably this item. If you cannot get to "probably", do not
  propose it — describe it in `agent_note` instead ("3 spines at right end
  of shelf 2 unreadable, glare").
- `evidence`: the exact text you read, e.g. `"spine: 'DUNE — HERBERT'"`.
  This is what James checks when reviewing, so quote the spine/cover.
- `notes`: anything useful — "second copy", "box set, 3 discs",
  "spine faded", "shelved sideways".
- **Duplicates:** the server flags proposals that look like existing
  catalogue items, and James decides. A different format (a Blu-ray of a film
  already there on DVD) is a separate item and isn't flagged, so always give
  `format` when you can see it. Still propose items even if they are
  in the catalogue list — a second physical copy is real. But if a photo
  overlaps a previous photo of the same shelf, say so in `agent_note` so
  James can reject the overlap quickly.
- Partially visible items at photo edges: propose only if identifiable;
  otherwise mention them in `agent_note` ("left edge: half a red spine,
  unreadable — may appear in the next photo").

## Proposal JSON

```json
{
  "agent_note": "Top two shelves read cleanly. Bottom right has glare — about 4 CD spines unreadable, worth a retake.",
  "proposals": [
    {
      "kind": "book",
      "title": "Dune",
      "creator": "Frank Herbert",
      "format": "Paperback",
      "genre": "Sci-fi",
      "location": "Bookcase, top shelf",
      "confidence": "high",
      "evidence": "spine: 'DUNE — FRANK HERBERT'",
      "notes": ""
    },
    {
      "kind": "music",
      "title": "Kind of Blue",
      "creator": "Miles Davis",
      "format": "CD",
      "location": "CD rack",
      "confidence": "medium",
      "evidence": "spine: 'MILES DAVIS KIND OF BLUE', year not legible",
      "notes": ""
    }
  ]
}
```

Fields per proposal (all optional except `title`; unknown fields are
rejected): `kind`, `title`, `creator`, `year`, `format`, `genre`,
`location`, `isbn`, `barcode`, `notes`, `published_date`, `page_count`,
`publisher`, `first_year` (year first published or released), `confidence`
(`high`/`medium`/`low`), `evidence`, `looked_up` (list of field names),
`found_at`, `edition_match` (`same`/`guess`), `cover_url`, `cover_match`
(`same`/`other`).

## Offline alternative

`GET /api/intake/export.zip` (same bearer header) downloads all intake
photos plus a `manifest.json` with hints, statuses and existing proposals —
useful if you'd rather hand an agent a folder of files than API access.
Proposals still go back through the POST endpoint above.
