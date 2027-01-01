# Catalogue a batch of book photos

This folder holds photos of books James owns. **Every item here is a book.**
Work through all of them and write `results.json`, with a cover image for each
book you can find one for. James loads the results into his Library app and
approves each book there.

## What to find for each book

| Field | What goes in it |
|---|---|
| `title` | The title, with the subtitle after a colon if it has one |
| `author` | All main authors, separated by commas. For an edited collection, the editor |
| `published_date` | When **this edition** was published: `YYYY-MM-DD`, `YYYY-MM` or `YYYY`, as precise as your source is |
| `genre` | One or two plain words, such as `Science fiction`, `History`, `Cookbook` |
| `isbn` | ISBN-13 (or ISBN-10) of this edition |
| `format` | `Paperback` or `Hardback`, if you can tell |
| `page_count` | Pages in this edition, as a number |
| `publisher` | Publisher of this edition |
| `first_year` | The year the work was **first** published, in any edition, as a number |

**Which edition.** One book can have dozens of ISBNs. Look for the edition in
the photo, in this order:

1. An ISBN you can read in the photo (back cover or copyright page). Use it.
2. An edition whose cover, publisher and format match the photo.
3. If you can't tell, the most common edition in that format and language.

Set `edition_match` to `"same"` for 1 and 2, and to `"guess"` for 3. The date
must belong to the same edition as the ISBN; the book's first publication goes
in `first_year`. A page count must belong to that edition too, so leave it out
when `edition_match` is a guess and no source states it.

Keep the language of the book in the photo: a Japanese edition gets its
Japanese title and its own ISBN, not the English edition's.

**Where to look.** Open Library and Google Books are good first stops, then the
publisher, WorldCat or a bookshop. Useful addresses, if you can fetch them:

- `https://openlibrary.org/search.json?title=...&author=...`
- `https://openlibrary.org/isbn/<ISBN>.json`
- `https://covers.openlibrary.org/b/isbn/<ISBN>-L.jpg?default=false`
- `https://www.googleapis.com/books/v1/volumes?q=isbn:<ISBN>`
