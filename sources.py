"""Where book details come from: OverDrive (the catalog behind Libby), the details files
bookhoard saves next to Libby downloads, and publishers' cover servers."""

import hashlib
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from config import LIBRARIES, SIDECAR_DIRS

API = "https://thunder.api.overdrive.com/v2"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}


def fetch(url, raw=False, timeout=30):
    for attempt in range(3):
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()
            return data if raw else json.loads(data)
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
        except Exception:
            pass
        time.sleep(3 * (attempt + 1))
    return None


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def text_date(text):
    """OverDrive leaves publishDate empty for comics; publishDateText has it ("May 20 2021  6:00PM")."""
    for fmt, words in (("%b %d %Y", 3), ("%m/%d/%Y", 1)):
        try:
            return datetime.strptime(" ".join((text or "").split()[:words]), fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def record(media_id):
    """An OverDrive record, simplified."""
    m = fetch(f"{API}/media/{media_id}")
    if not m:
        return None
    series = m.get("detailedSeries") or {}
    return {
        "overdrive_id": str(m.get("id", media_id)),
        "title": m.get("title", ""), "subtitle": m.get("subtitle") or "",
        "authors": list(dict.fromkeys(c["name"] for c in m.get("creators", [])
                                      if c.get("role") in ("Author", "Other", "Editor"))),
        "series": series.get("seriesName", ""), "reading_order": series.get("readingOrder", ""),
        "publisher": (m.get("publisher") or {}).get("name", ""),
        "pubdate": (m.get("publishDate") or "")[:10] or text_date(m.get("publishDateText")),
        "isbns": [f.get("isbn") for f in m.get("formats", []) if f.get("isbn")],
        "language": ((m.get("languages") or [{}])[0]).get("id", ""),
        "subjects": [s.get("name", "") for s in m.get("subjects", [])],
        "bisac": [b.get("code", "") for b in m.get("bisac", [])],
        "description": m.get("fullDescription") or m.get("description") or "",
    }


def search(query):
    seen, items = set(), []
    for lib in LIBRARIES:
        data = fetch(f"{API}/libraries/{lib}/media?" + urllib.parse.urlencode({"query": query, "perPage": 10})) or {}
        for item in data.get("items", []):
            if item["id"] not in seen and item.get("type", {}).get("id") == "ebook":
                seen.add(item["id"])
                items.append(item)
    return items


def by_isbn(isbn):
    for item in search(isbn):
        r = record(item["id"])
        if r and isbn in r["isbns"]:
            return r
    return None


def volume_of(title):
    m = re.search(r"\b(?:Volume|Vol\.?|Book)\s*(\d+)\b", title or "")
    return str(int(m.group(1))) if m else None


def base_title(title):
    """"Name: Vol. 5: Subtitle" and "Name (2015), Volume 5" both become "Name"."""
    t = re.split(r"[:,]?\s*\b(?:Volume|Vol\.?|Book)\s*\d+", (title or "").split(" (")[0])[0]
    return t.strip(" ,:")


def by_title(title, authors, series_index=None):
    """The OverDrive record with this title, by one of these authors, and the same volume number."""
    volume = volume_of(title) or (str(int(series_index)) if series_index and float(series_index).is_integer()
                                  and series_index > 1 else None)
    base = base_title(title)
    author = next((a for a in authors if a and a != "Unknown"), "")
    surnames = {norm(a.split()[-1]) for a in authors if a and a != "Unknown"}
    for item in search(f"{base} {volume or ''} {author}".strip()):
        t = item.get("title", "")
        if not (norm(base) in norm(t) or norm(t) in norm(base)):
            continue
        r = record(item["id"])
        if not r:
            continue
        if surnames and not any(s in norm(" ".join(r["authors"])) for s in surnames):
            continue  # same title, someone else's book
        if volume and r["reading_order"] != volume and volume_of(r["title"]) != volume:
            continue
        return r
    return None


def sidecars():
    """Book-details files bookhoard saved next to Libby downloads: {overdrive_id: details}."""
    found = {}
    for folder in SIDECAR_DIRS:
        if folder.exists():
            for f in folder.rglob("*.overdrive.json"):
                try:
                    d = json.loads(f.read_text(encoding="utf-8"))
                    found[str(d.get("overdriveId") or d.get("id"))] = d
                except (OSError, ValueError):
                    pass
    return found


def sidecar_for(book, cars):
    """The bookhoard details file that belongs to this book (same ISBN, or same title and author)."""
    for d in cars.values():
        if book["isbn"] and book["isbn"] in (d.get("isbn") or "", *[x for x in d.get("isbns", [])]):
            return d
    for d in cars.values():
        if norm(d.get("title")) == norm(book["title"]) and any(
                norm(a.split()[-1]) in norm(d.get("authors", "")) for a in book["authors"] if a):
            return d
    return None


# ---- covers -----------------------------------------------------------------------------------

MACMILLAN_PLACEHOLDER = "a36bdc7c55e8264afc004200feccc3c0"


def cover_candidates(isbn):
    """Full-size covers publishers serve by ISBN: [(source, jpeg bytes)], biggest first."""
    from PIL import Image
    urls = [("Penguin Random House", f"https://images.penguinrandomhouse.com/cover/tif/{isbn}"),
            ("Macmillan", f"https://mpd-biblio-covers.imgix.net/{isbn}.jpg"),
            ("Pan Macmillan", f"https://ik.imagekit.io/panmac/tr:f-jpg/edition/{isbn}.jpg")]
    found = []
    for source, url in urls:
        data = fetch(url, raw=True, timeout=60)
        if not data or hashlib.md5(data).hexdigest() == MACMILLAN_PLACEHOLDER:
            continue
        try:
            im = Image.open(io.BytesIO(data)).convert("RGB")
        except Exception:
            continue
        out = io.BytesIO()
        im.save(out, "JPEG", quality=92)
        found.append((im.size[0], source, out.getvalue()))
    return [(s, d) for _, s, d in sorted(found, reverse=True)]
