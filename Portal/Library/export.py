"""Standalone library.html export.

Produces ONE read-only HTML file: embedded item JSON + inline CSS/JS.
No scanner, no writes, no CDN, no external requests. Covers are inlined as
base64 data URIs by the caller (see app.py); cover_url is never exported,
so the file works fully offline.
"""

import json
from datetime import datetime

_EXPORT_FIELDS = (
    "id", "kind", "format", "title", "creator", "year", "genre", "location",
    "status", "progress", "started_on", "finished_on", "times_finished",
    "lent_to", "lent_on", "original_year", "rating", "isbn",
    "barcode", "publisher", "page_count", "overview", "runtime_minutes",
    "notes", "jellyfin_present", "spine_color", "published_date",
)

_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>My Library</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         background: #0a0a0a; color: #e0e0e0; min-height: 100vh;
         padding: env(safe-area-inset-top) 0 calc(32px + env(safe-area-inset-bottom)); }
  header { text-align: center; padding: 20px 16px 4px; }
  header h1 { font-size: 1.5rem; color: #fff; }
  .sub { color: #888; font-size: .85rem; margin-top: 2px; }
  .search-bar { position: sticky; top: 0; z-index: 10; background: #0a0a0a;
                padding: 10px 16px 8px; border-bottom: 1px solid #222;
                display: flex; gap: 8px; }
  .search-bar input { flex: 1; height: 44px; background: #141414;
    border: 1px solid #222; border-radius: 12px; padding: 0 16px;
    color: #e0e0e0; font-size: 1rem; outline: none; min-width: 0; }
  .search-bar select { background: #141414; color: #e0e0e0; border: 1px solid #222;
    border-radius: 12px; padding: 0 8px; font-size: .9rem; }
  .tab-bar { display: flex; border-bottom: 1px solid #222; padding: 0 8px; }
  .tab { flex: 1; height: 44px; background: none; border: none;
         border-bottom: 2px solid transparent; color: #888; font-size: .92rem;
         font-family: inherit; cursor: pointer; }
  .tab.active { color: #7c8aff; border-bottom-color: #7c8aff; }
  .tab-count { font-size: .72rem; opacity: .7; }
  .card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
               gap: 12px; padding: 12px; }
  @media (min-width: 600px) {
    .card-grid { grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 16px; padding: 16px; }
  }
  @media (min-width: 900px) { .card-grid { max-width: 900px; margin: 0 auto; } }
  .card { background: #141414; border: 1px solid #222; border-radius: 12px;
          overflow: hidden; cursor: pointer; text-align: left; color: inherit;
          font: inherit; padding: 0; width: 100%; }
  .card-cover { width: 100%; aspect-ratio: 2/3; object-fit: cover; display: block; background: #1c1c1c; }
  .card-placeholder { width: 100%; aspect-ratio: 2/3; display: flex; align-items: center;
    justify-content: center; font-size: 2rem; font-weight: 700; color: #555; background: #1a1a1a; }
  .card-info { padding: 10px; }
  .card-title { font-weight: 600; font-size: .92rem; line-height: 1.3; }
  .card-subtitle { color: #999; font-size: .8rem; margin-top: 2px; }
  .badges { margin-top: 6px; display: flex; gap: 4px; flex-wrap: wrap; }
  .badge { font-size: .68rem; border: 1px solid #333; border-radius: 999px; padding: 2px 7px; color: #bbb; }
  .badge.warn { color: #e0a458; border-color: #e0a458; }
  .empty { text-align: center; color: #888; padding: 48px 16px; }
  .detail { position: fixed; inset: 0; background: rgba(0,0,0,.82); display: none;
            align-items: center; justify-content: center; z-index: 20; padding: 16px; }
  .detail.open { display: flex; }
  .detail-box { background: #161616; border: 1px solid #2a2a2a; border-radius: 16px;
    max-width: 480px; width: 100%; max-height: 90vh; overflow-y: auto; padding: 18px; }
  .detail-box img { width: 150px; border-radius: 10px; display: block; margin: 0 auto 12px; }
  .detail-title { font-size: 1.2rem; font-weight: 650; color: #fff; text-align: center; }
  .detail-creator { color: #aaa; text-align: center; margin: 4px 0 10px; }
  .detail-row { display: flex; justify-content: space-between; gap: 16px;
    padding: 6px 0; border-top: 1px solid #242424; font-size: .9rem; }
  .detail-row b { color: #888; font-weight: 500; }
  .detail-notes { white-space: pre-wrap; font-size: .9rem; padding-top: 10px; color: #ccc; }
  .detail-close { width: 100%; margin-top: 14px; height: 44px; border: none;
    border-radius: 12px; background: #7c8aff; color: #fff; font-size: 1rem; cursor: pointer; }
</style>
</head>
<body>
<header><h1>My Library</h1><div class="sub" id="stats"></div></header>
<div class="search-bar">
  <input type="search" id="q" placeholder="Search your library..." autocomplete="off">
  <select id="sort">
    <option value="title">Title</option>
    <option value="creator">Creator</option>
    <option value="year">Year</option>
    <option value="rating">Rating</option>
  </select>
</div>
<nav class="tab-bar" id="tabs"></nav>
<main><div class="card-grid" id="grid"></div><div class="empty" id="empty" style="display:none"></div></main>
<div class="detail" id="detail"><div class="detail-box" id="detail-box"></div></div>
<script>
const ITEMS = __DATA_JSON__;
const GENERATED = "__GENERATED__";
// Things you don't own only ever show in the last tab.
const mine = i => i.status !== "not_owned";
const TABS = [
  ["books", "Books", i => mine(i) && i.kind === "book"],
  ["videos", "Videos", i => mine(i) && (i.kind === "movie" || i.kind === "tv")],
  ["music", "Music", i => mine(i) && i.kind === "music"],
  ["done", "Read & watched", i => i.times_finished > 0 || i.progress === "in_progress"],
];
const STATUS_WORDS = { owned: "owned", wishlist: "wishlist", not_owned: "not mine" };
const word = s => STATUS_WORDS[s] || s;
let activeTab = "books";
const esc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const counts = {};
TABS.forEach(([key, , fn]) => counts[key] = ITEMS.filter(fn).length);
document.getElementById("stats").textContent =
  ITEMS.length + " items · updated " + GENERATED;
const tabsEl = document.getElementById("tabs");
TABS.forEach(([key, label]) => {
  const b = document.createElement("button");
  b.className = "tab" + (key === activeTab ? " active" : "");
  b.innerHTML = esc(label) + ' <span class="tab-count">(' + counts[key] + ")</span>";
  b.onclick = () => {
    activeTab = key;
    [...tabsEl.children].forEach(c => c.classList.toggle("active", c === b));
    render();
  };
  tabsEl.appendChild(b);
});
function badges(i) {
  const out = [];
  if (i.format) out.push('<span class="badge">' + esc(i.format) + "</span>");
  if (i.location) out.push('<span class="badge">' + esc(i.location) + "</span>");
  if (i.status && i.status !== "owned")
    out.push('<span class="badge warn">' + esc(word(i.status)) + "</span>");
  if (i.lent_to)
    out.push('<span class="badge warn">lent to ' + esc(i.lent_to) + "</span>");
  if (i.progress)
    out.push('<span class="badge">' + esc(i.progress.replace("_", " ")) + "</span>");
  if (i.jellyfin_present === 0)
    out.push('<span class="badge warn">not in Jellyfin</span>');
  return out.length ? '<div class="badges">' + out.join("") + "</div>" : "";
}
function render() {
  const q = document.getElementById("q").value.trim().toLowerCase();
  const sort = document.getElementById("sort").value;
  const fn = TABS.find(t => t[0] === activeTab)[2];
  let rows = ITEMS.filter(fn).filter(i => !q ||
    [i.title, i.creator, i.genre, i.format, i.location, i.isbn, i.barcode,
     i.publisher, i.notes, i.year].join(" ").toLowerCase().includes(q));
  rows.sort((a, b) => {
    if (sort === "year") return (a.year || 9999) - (b.year || 9999) || a.title.localeCompare(b.title);
    if (sort === "rating") return (b.rating || 0) - (a.rating || 0) || a.title.localeCompare(b.title);
    if (sort === "creator") return String(a.creator || a.title).localeCompare(String(b.creator || b.title));
    return a.title.localeCompare(b.title);
  });
  const grid = document.getElementById("grid");
  const empty = document.getElementById("empty");
  empty.style.display = rows.length ? "none" : "block";
  empty.textContent = q ? "Nothing matches your search." : "Nothing here yet.";
  grid.innerHTML = rows.map(i => {
    const cover = i.cover
      ? '<img class="card-cover" loading="lazy" alt="" src="' + i.cover + '">'
      : '<div class="card-placeholder">' + esc((i.title || "?")[0].toUpperCase()) + "</div>";
    return '<button class="card" data-id="' + esc(i.id) + '">' + cover +
      '<div class="card-info"><div class="card-title">' + esc(i.title) + "</div>" +
      '<div class="card-subtitle">' + esc([i.creator, i.year].filter(Boolean).join(" · ")) + "</div>" +
      badges(i) + "</div></button>";
  }).join("");
  grid.querySelectorAll(".card").forEach(card => {
    card.onclick = () => showDetail(ITEMS.find(i => i.id === card.dataset.id));
  });
}
function row(label, value) {
  return value ? '<div class="detail-row"><b>' + esc(label) + "</b><span>" + esc(value) + "</span></div>" : "";
}
function showDetail(i) {
  if (!i) return;
  const box = document.getElementById("detail-box");
  box.innerHTML =
    (i.cover ? '<img alt="" src="' + i.cover + '">' : "") +
    '<div class="detail-title">' + esc(i.title) + "</div>" +
    '<div class="detail-creator">' + esc(i.creator || "") + "</div>" +
    row("Year", i.published_date || i.year) + row("Format", i.format) + row("Genre", i.genre) +
    row("Location", i.location) + row("Status", word(i.status)) +
    row("Lent to", i.lent_to ? i.lent_to + (i.lent_on ? " since " + i.lent_on : "") : "") +
    row("Progress", i.progress ? i.progress.replace("_", " ") : "") +
    row("Started", i.started_on) + row("Finished", i.finished_on) +
    row("Rating", i.rating ? i.rating + " / 5" : "") +
    row("Publisher", i.publisher) +
    row("Pages", i.page_count) +
    row("Runtime", i.runtime_minutes ? i.runtime_minutes + " min" : "") +
    row("ISBN", i.isbn) + row("Barcode", i.barcode) +
    (i.overview ? '<div class="detail-notes">' + esc(i.overview) + "</div>" : "") +
    (i.notes ? '<div class="detail-notes">' + esc(i.notes) + "</div>" : "") +
    '<button class="detail-close" id="detail-close">Close</button>';
  document.getElementById("detail").classList.add("open");
  document.getElementById("detail-close").onclick = closeDetail;
}
function closeDetail() { document.getElementById("detail").classList.remove("open"); }
document.getElementById("detail").addEventListener("click", e => {
  if (e.target.id === "detail") closeDetail();
});
document.getElementById("q").addEventListener("input", render);
document.getElementById("sort").addEventListener("change", render);
render();
</script>
</body>
</html>
"""


def build_library_html(items, include_covers=True, generated=None):
    """Render the standalone file from item dicts (storage shape)."""
    public = []
    for item in items:
        entry = {field: item.get(field) for field in _EXPORT_FIELDS}
        cover = item.get("cover_data") or ""
        # Only inline data URIs; a remote cover_url would break offline use.
        entry["cover"] = cover if (include_covers
                                   and cover.startswith("data:image/")) else ""
        public.append(entry)
    data = json.dumps(public, ensure_ascii=False)
    # Keep embedded JSON from breaking out of the <script> element.
    data = (data.replace("</", "<\\/")
                .replace("<!--", "<\\!--")
                .replace("\u2028", "\\u2028")
                .replace("\u2029", "\\u2029"))
    stamp = generated or datetime.now().strftime("%d %b %Y")
    return _TEMPLATE.replace("__DATA_JSON__", data).replace("__GENERATED__", stamp)
