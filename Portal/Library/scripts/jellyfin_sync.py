#!/usr/bin/env python3
"""Sync Jellyfin movies/series into the Library app (merge, not replace).

Required env vars:
    JELLYFIN_API_KEY   - create in Jellyfin: Dashboard -> API Keys
    JELLYFIN_USER_ID   - your Jellyfin user ID
Optional env vars:
    JELLYFIN_HOST      - Jellyfin URL (default: http://localhost:8096)
    LIBRARY_URL        - Library app URL (default: https://library.linguadojo.com)
    LIBRARY_SYNC_TOKEN - bearer token matching the Library app's
                         LIBRARY_SYNC_TOKEN (required once auth is on)

The server upserts by Jellyfin ID and preserves your format / location /
status / notes / rating. Posters are only re-downloaded when Jellyfin's
image tag changes (checked against /api/videos/sync-state).

What Jellyfin has played goes into the watching log: a film watched to the end,
a series started or finished, dated by this machine's clock. Each is logged
once; re-watches you add yourself in the app.
"""

import base64
import io
import os
import re
import sys
from datetime import datetime, timezone

import requests
from PIL import Image

JELLYFIN_HOST = os.environ.get("JELLYFIN_HOST", "http://localhost:8096").rstrip("/")
JELLYFIN_API_KEY = os.environ.get("JELLYFIN_API_KEY", "")
JELLYFIN_USER_ID = os.environ.get("JELLYFIN_USER_ID", "")
LIBRARY_URL = os.environ.get("LIBRARY_URL", "https://library.linguadojo.com").rstrip("/")
LIBRARY_SYNC_TOKEN = os.environ.get("LIBRARY_SYNC_TOKEN", "")


def _jellyfin_headers():
    # Header auth, not ?api_key=, so the key stays out of URLs and logs.
    return {"X-Emby-Token": JELLYFIN_API_KEY, "Accept": "application/json"}


def _library_headers():
    headers = {"Content-Type": "application/json"}
    if LIBRARY_SYNC_TOKEN:
        headers["Authorization"] = f"Bearer {LIBRARY_SYNC_TOKEN}"
    return headers


def fetch_jellyfin_library():
    """Fetch all movies and series from Jellyfin with catalogue metadata."""
    resp = requests.get(
        f"{JELLYFIN_HOST}/Users/{JELLYFIN_USER_ID}/Items",
        params={
            "IncludeItemTypes": "Movie,Series",
            "Recursive": "true",
            "Fields": "ProductionYear,Overview,Genres,People,ProviderIds,"
                      "RunTimeTicks,ImageTags",
        },
        headers=_jellyfin_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    items = resp.json().get("Items", [])
    print(f"Fetched {len(items)} items from Jellyfin")
    return items


def fetch_played_episodes():
    """-> {series id: [local dates its played episodes were last played]}."""
    resp = requests.get(
        f"{JELLYFIN_HOST}/Users/{JELLYFIN_USER_ID}/Items",
        params={"IncludeItemTypes": "Episode", "Recursive": "true",
                "Filters": "IsPlayed", "EnableImages": "false"},
        headers=_jellyfin_headers(),
        timeout=60,
    )
    resp.raise_for_status()
    played = {}
    for episode in resp.json().get("Items", []):
        day = local_day((episode.get("UserData") or {}).get("LastPlayedDate"))
        played.setdefault(episode.get("SeriesId"), []).append(day)
    return played


def local_day(stamp):
    """Jellyfin's UTC timestamp as the date it was here, or ''."""
    match = re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", str(stamp or ""))
    if not match:
        return ""
    moment = datetime.fromisoformat(match.group(0)).replace(tzinfo=timezone.utc)
    return moment.astimezone().strftime("%Y-%m-%d")


def watch_state(item, episodes):
    """What to log for one film or series, or None if it hasn't been watched."""
    user = item.get("UserData") or {}
    if item.get("Type") != "Series":
        if not user.get("Played"):
            return None
        return {"finished": True,
                "finished_on": local_day(user.get("LastPlayedDate"))}
    days = sorted(d for d in episodes.get(item.get("Id"), []) if d)
    if user.get("Played"):
        return {"finished": True, "started_on": days[0] if days else "",
                "finished_on": days[-1] if days else ""}
    if item.get("Id") in episodes:
        return {"finished": False, "started_on": days[0] if days else ""}
    return None


def fetch_sync_state():
    """Ask the Library app which posters it already has (by image tag)."""
    try:
        resp = requests.get(
            f"{LIBRARY_URL}/api/videos/sync-state",
            headers=_library_headers(),
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json() or {}
    except Exception as exc:
        print(f"Could not fetch sync state ({exc}); downloading all posters.")
        return {}


def get_cover_base64(item_id):
    """Download a Jellyfin poster and return it as a base64 data URI."""
    try:
        resp = requests.get(
            f"{JELLYFIN_HOST}/Items/{item_id}/Images/Primary",
            params={"maxWidth": 200, "quality": 80},
            headers=_jellyfin_headers(),
            timeout=15,
        )
        resp.raise_for_status()
        img = Image.open(io.BytesIO(resp.content))
        img.thumbnail((200, 300))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=70)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"
    except Exception:
        return ""


def _image_tag(item):
    tags = item.get("ImageTags") or {}
    return tags.get("Primary") or item.get("PrimaryImageTag") or ""


def format_video_data(raw_items, sync_state, episodes):
    """Shape Jellyfin items for /api/videos/sync, skipping known posters."""
    clean = []
    total = len(raw_items)
    for i, item in enumerate(raw_items, 1):
        title = item.get("Name", "Unknown")
        jellyfin_id = item.get("Id", "")
        image_tag = _image_tag(item)
        known = sync_state.get(jellyfin_id) or {}
        poster_unchanged = bool(
            image_tag and known.get("image_tag") == image_tag
            and known.get("has_cover"))
        directors = [p["Name"] for p in item.get("People", [])
                     if p.get("Type") == "Director" and p.get("Name")][:2]
        runtime_ticks = item.get("RunTimeTicks")
        print(f"Processing {i}/{total}: {title}"
              + (" (poster unchanged)" if poster_unchanged else ""))
        entry = {
            "kind": "tv" if item.get("Type") == "Series" else "movie",
            "title": title,
            "creator": ", ".join(directors),
            "year": item.get("ProductionYear"),
            "genre": ", ".join((item.get("Genres") or [])[:4]),
            "overview": (item.get("Overview") or "")[:5000],
            "runtime_minutes": (int(runtime_ticks // 600_000_000)
                                if runtime_ticks else None),
            "jellyfin_id": jellyfin_id,
            "external_ids": {
                str(k).lower(): str(v)
                for k, v in (item.get("ProviderIds") or {}).items() if v
            },
            "image_tag": image_tag,
            # Empty means "keep the poster you have" on the server.
            "cover_base64": "" if poster_unchanged
                            else get_cover_base64(jellyfin_id),
        }
        watch = watch_state(item, episodes)
        if watch:
            entry["watch"] = watch
        clean.append(entry)
    return clean


def push_to_cloud(clean_data):
    resp = requests.post(
        f"{LIBRARY_URL}/api/videos/sync",
        json=clean_data,
        headers=_library_headers(),
        timeout=120,
    )
    if resp.ok:
        result = resp.json()
        print(f"Sync complete: {result.get('added', '?')} added, "
              f"{result.get('updated', '?')} updated, "
              f"{result.get('missing', '?')} no longer in Jellyfin (kept), "
              f"{result.get('logged', '?')} added to the watching log.")
    else:
        print(f"Sync failed: {resp.status_code} — {resp.text}")
        sys.exit(1)


def main():
    missing = [name for name, value in (
        ("JELLYFIN_API_KEY", JELLYFIN_API_KEY),
        ("JELLYFIN_USER_ID", JELLYFIN_USER_ID),
    ) if not value]
    if missing:
        print("Missing required environment variable(s): "
              + ", ".join(missing))
        print("Create an API key in Jellyfin (Dashboard -> API Keys), then:")
        print("  JELLYFIN_API_KEY=... JELLYFIN_USER_ID=... "
              "python scripts/jellyfin_sync.py")
        sys.exit(2)
    raw = fetch_jellyfin_library()
    episodes = fetch_played_episodes()
    sync_state = fetch_sync_state()
    clean = format_video_data(raw, sync_state, episodes)
    push_to_cloud(clean)
    print("Done!")


if __name__ == "__main__":
    main()
