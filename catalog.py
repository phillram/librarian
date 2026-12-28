"""Reading the Calibre library, and writing changes to it through Calibre's own library API."""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from config import CALIBRE, HOLDING, JOURNAL, LIBRARY, SNAPSHOTS


def calibre_running():
    out = subprocess.run(["tasklist"], capture_output=True, text=True).stdout.lower()
    return "calibre.exe" in out


def load_books():
    """Every book in the library: {id: {title, authors, series, index, isbn, ...}}."""
    db = sqlite3.connect(f"file:{LIBRARY / 'metadata.db'}?mode=ro", uri=True)
    books = {}
    for i, title, path, pubdate, idx, added in db.execute(
            "select id, title, path, pubdate, series_index, timestamp from books"):
        books[i] = {"id": i, "title": title, "path": path, "pubdate": (pubdate or "")[:10],
                    "index": idx, "added": added, "authors": [], "series": None, "isbn": None,
                    "publisher": None, "languages": [], "tags": [], "comments": None, "formats": []}
    q = {
        "authors": "select l.book, a.name from books_authors_link l join authors a on a.id = l.author order by l.id",
        "series": "select l.book, s.name from books_series_link l join series s on s.id = l.series",
        "isbn": "select book, val from identifiers where type = 'isbn'",
        "publisher": "select l.book, p.name from books_publishers_link l join publishers p on p.id = l.publisher",
        "languages": "select l.book, g.lang_code from books_languages_link l join languages g on g.id = l.lang_code",
        "tags": "select l.book, t.name from books_tags_link l join tags t on t.id = l.tag",
        "comments": "select book, text from comments",
        "formats": "select book, format from data",
    }
    for field, sql in q.items():
        for i, v in db.execute(sql):
            if i not in books:
                continue
            if isinstance(books[i][field], list):
                books[i][field].append(v)
            else:
                books[i][field] = v
    db.close()
    for b in books.values():
        if b["isbn"]:
            b["isbn"] = re.sub(r"[^0-9Xx]", "", b["isbn"])
        if b["pubdate"].startswith("0101"):
            b["pubdate"] = ""
    return books


def book_dir(book):
    return LIBRARY / book["path"]


def cover_path(book):
    return book_dir(book) / "cover.jpg"


def epub_isbn(book):
    """The ISBN in the book file's own metadata, if it is an EPUB that has one."""
    for f in book_dir(book).glob("*.epub"):
        try:
            with zipfile.ZipFile(f) as z:
                for n in z.namelist():
                    if n.endswith(".opf"):
                        for v in re.findall(r"<dc:identifier[^>]*>([^<]*)", z.read(n).decode("utf-8", "replace")):
                            d = re.sub(r"\D", "", v)
                            if len(d) == 13 and d[:3] in ("978", "979"):
                                return d
        except (zipfile.BadZipFile, OSError):
            pass
    return None


# Runs inside calibre-debug, which gives it Calibre's library API.
CALIBRE_SCRIPT = r"""
import json, sys
from datetime import datetime, timezone
from calibre.library import db
p = json.load(open(sys.argv[-1], encoding='utf-8'))
api = db(p['library']).new_api
if p['remove']:
    api.remove_books(set(p['remove']), permanent=True)
f = p['fields']
if 'pubdate' in f:  # a text date on the 1st of a month gets moved to the 2nd by Calibre
    f['pubdate'] = {i: datetime(*map(int, v.split('-')), tzinfo=timezone.utc) for i, v in f['pubdate'].items()}
for field in ('title', 'authors', 'series', 'series_index', 'pubdate', 'publisher', 'languages', 'tags', 'comments'):
    vals = {int(i): v for i, v in f.get(field, {}).items()}
    if vals:
        api.set_field(field, vals)
for i, isbn in f.get('isbn', {}).items():
    ids = api.field_for('identifiers', int(i))
    ids['isbn'] = isbn
    api.set_field('identifiers', {int(i): ids})
for i, path in p['covers'].items():
    api.set_cover({int(i): open(path, 'rb').read()})
touched = {int(i) for v in f.values() for i in v} - set(p['remove'])
if touched:
    api.set_field('author_sort', {i: api.author_sort_from_authors(api.field_for('authors', i)) for i in touched})
unused = [t for t, n in api.get_usage_count_by_id('tags').items() if n == 0]
if unused:
    api.remove_items('tags', set(unused))
api.dump_metadata(touched or None)
print('ok', len(p['remove']), 'removed,', len(touched), 'changed,', len(p['covers']), 'covers')
"""


def apply_changes(books, remove, fields, covers, note):
    """Write changes to Calibre. remove: {id: reason}; fields: {field: {id: value}}; covers: {id: path}.
    Snapshots metadata.db and the covers being replaced, copies removed books to HOLDING (checked),
    and logs everything to journal.jsonl first."""
    if calibre_running():
        sys.exit("Calibre is running. Close it first.")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    snap = SNAPSHOTS / stamp
    snap.mkdir(parents=True)
    shutil.copy2(LIBRARY / "metadata.db", snap / "metadata.db")
    for i in covers:
        if cover_path(books[i]).exists():
            shutil.copy2(cover_path(books[i]), snap / f"cover-{i}.jpg")
    for i in remove:
        src, dst = book_dir(books[i]), HOLDING / books[i]["path"]
        shutil.copytree(src, dst, dirs_exist_ok=True)
        for f in src.rglob("*"):
            if f.is_file() and (dst / f.relative_to(src)).read_bytes() != f.read_bytes():
                sys.exit(f"Copy check failed for {f}; nothing changed in Calibre.")
    with JOURNAL.open("a", encoding="utf-8") as log:
        for i, why in remove.items():
            log.write(json.dumps({"time": stamp, "id": i, "removed": books[i]["title"], "reason": why,
                                  "copied_to": str(HOLDING / books[i]["path"])}, ensure_ascii=False) + "\n")
        for field, vals in fields.items():
            for i, new in vals.items():
                old = books[i].get({"comments": "comments"}.get(field, field))
                log.write(json.dumps({"time": stamp, "id": i, "field": field, "old": old, "new": new},
                                     ensure_ascii=False, default=str) + "\n")
        for i, path in covers.items():
            log.write(json.dumps({"time": stamp, "id": i, "cover": path, "old_cover": str(snap / f"cover-{i}.jpg")},
                                 ensure_ascii=False) + "\n")
        log.write(json.dumps({"time": stamp, "applied": note}) + "\n")
    payload = {"library": str(LIBRARY), "remove": list(remove), "covers": covers,
               "fields": {k: {str(i): v for i, v in d.items()} for k, d in fields.items()}}
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "apply.py").write_text(CALIBRE_SCRIPT, encoding="utf-8")
        (Path(tmp) / "payload.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        out = subprocess.run([str(CALIBRE / "calibre-debug.exe"), "-e", str(Path(tmp) / "apply.py"),
                              str(Path(tmp) / "payload.json")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(out.stdout.strip() or out.stderr.strip()[-2000:])
    if out.returncode:
        sys.exit(f"Calibre reported an error; the library is as it was in snapshots/{stamp}/metadata.db")
    return stamp
