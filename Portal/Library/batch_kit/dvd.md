# Catalogue a batch of DVD photos

This folder holds photos of discs James owns: DVDs, Blu-rays and 4K discs of
films and TV. **Every item here is a film or a TV disc.** Work through all of
them and write `results.json`, with a cover image for each one you can find one
for. James loads the results into his Library app and approves each one there.

## What to find for each disc

| Field | What goes in it |
|---|---|
| `kind` | `movie`, or `tv` for a series, season or miniseries |
| `title` | The film's title. For TV, include the season: `The Wire: Season 2` |
| `director` | The director. For TV, the creator |
| `published_date` | The film's **original release date**, or the season's first air date: `YYYY-MM-DD`, `YYYY-MM` or `YYYY` |
| `genre` | One or two plain words, such as `Thriller`, `Animated comedy` |
| `barcode` | The digits under the barcode on the back (DVDs have these in place of an ISBN) |
| `format` | `DVD`, `Blu-ray` or `4K UHD`, from the logo or case |

**One entry per disc.** James keeps a DVD and a Blu-ray of the same film as two
separate things, so make two entries, and always give `format` when the logo or
case shows it. A two-disc edition of one release is still one entry.

**Barcode.** Fill it in when you can read it in the photo. If you can't, look
it up only when a page shows the same release, with the same cover. Otherwise
leave it out: one film has many releases and a wrong barcode is worse than none.

**Which release.** Set `edition_match` to `"same"` when the barcode, cover or
wording on the case ties it to one release, and to `"guess"` when you only know
which film it is. Put anything that marks the release in `notes`, such as
"Criterion Collection", "Director's cut" or "2-disc set". Remakes share titles,
so check the cast or year on the case before you choose.

A box set is one item. List the films in it in `notes`.

**Where to look.** Wikipedia and IMDb for the film. For the disc and its cover,
try Blu-ray.com, DVD Compare, TMDB, Amazon, JB Hi-Fi or eBay listings. James is in
Australia, so an Australian (Region 4) release is the likeliest match.
