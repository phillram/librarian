"""librarian: tidy new books in the Calibre library, and check the whole library's health.

    python librarian.py new          look up the books added since last time; write proposals
    python librarian.py apply        apply the accepted proposals from the latest run
    python librarian.py audit        check the whole library and write a report

See README.md.
"""

import argparse
import csv
import hashlib
import json
import re
import sys
import webbrowser
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import catalog
import report
import rules
import sources
from config import GENRES, HERE, RUNS, STATE

EXCEPTIONS = HERE / "exceptions.tsv"

FIELDS = ["id", "book", "field", "current", "proposed", "accept", "why"]
LANGS = {"en": "eng", "es": "spa", "fr": "fra", "de": "deu", "it": "ita", "ja": "jpn", "pt": "por"}


def load_state():
    return json.loads(STATE.read_text()) if STATE.exists() else {"last_id": 0}


def file_hash(book):
    files = sorted(f for f in catalog.book_dir(book).iterdir()
                   if f.suffix.lower() in (".epub", ".pdf", ".cbz", ".cbr", ".azw3", ".mobi"))
    return hashlib.md5(files[0].read_bytes()).hexdigest() if files else None


# ---- new --------------------------------------------------------------------------------------

def propose(book, library, lookups, cars, run_dir):
    """Proposals for one book, and notes for the reviewer."""
    from PIL import Image
    rows, notes = [], []

    def add(field, current, proposed, accept, why):
        rows.append({"id": book["id"], "book": book["title"], "field": field, "current": current,
                     "proposed": proposed, "accept": "yes" if accept else "no", "why": why})

    # Which OverDrive record is this book?
    rec, how = None, ""
    car = sources.sidecar_for(book, cars)
    if car:
        rec, how = sources.record(car.get("overdriveId") or car.get("id")), "bookhoard's download details"
    isbn = book["isbn"] or catalog.epub_isbn(book)
    if not rec and isbn:
        rec, how = sources.by_isbn(isbn), "OverDrive, same ISBN"
    if not rec:
        rec, how = sources.by_title(book["title"], book["authors"], book["index"] if book["series"] else None), \
            "OverDrive, same title and author"
    if not rec:
        notes.append("not found on OverDrive; check by hand")
        rec = {}
    strong = bool(rec) and (how != "OverDrive, same title and author" or
                            rules.norm(sources.base_title(book["title"])) == rules.norm(sources.base_title(rec["title"])))
    if rec and not strong:
        notes.append(f"matched by title only, to \"{rec['title']}\"; proposals from it are not accepted until you check")
    src = f"{how} ({rec.get('title', '')})" if rec else ""

    if rec:
        t = rules.house_title(rec["title"], rec["subtitle"], lookups["titles"])
        if rules.norm(t) != rules.norm(book["title"]):  # (case-only differences are left alone)
            raw = rules.looks_raw(book["title"])
            add("title", book["title"], t, strong and raw,
                f"house style, from {src}" if raw else f"OverDrive calls it this ({src}); current title kept unless you accept")

    authors = book["authors"]
    if rec and rec["authors"] and (not authors or all(rules.looks_like_publisher(a) for a in authors)):
        authors = rec["authors"]
    fixed = [rules.house_author(a, lookups["authors"]) for a in authors]
    if fixed != book["authors"]:
        add("authors", " & ".join(book["authors"]), " & ".join(fixed), True,
            "spaced initials / the library's spelling" if authors is book["authors"] else f"writers, from {src}")

    series = book["series"]
    if not series and rec:
        value = rules.series_value(rec["series"], rec["reading_order"], lookups["series"])
        if value:
            add("series", "", value, strong, f"from {src}")
            series = value.rsplit(" [", 1)[0]

    new_isbn = book["isbn"] or isbn or (rec.get("isbns") or [None])[0]
    if not book["isbn"] and new_isbn:
        add("isbn", "", new_isbn, strong or new_isbn == isbn,
            "from the book file" if new_isbn == isbn else f"from {src}")
    if not book["pubdate"] and rec.get("pubdate"):
        add("pubdate", "", rec["pubdate"], strong, f"from {src}")
    pub = book["publisher"] or rec.get("publisher")
    if pub:
        pub = rules.house_publisher(pub, lookups["publishers"])
        if pub != book["publisher"]:
            add("publisher", book["publisher"] or "", pub, strong or bool(book["publisher"]),
                "the library's spelling" if book["publisher"] else f"from {src}")
    if not book["languages"] and LANGS.get(rec.get("language", "en") or "en"):
        add("language", "", LANGS.get(rec.get("language") or "en"), True, "from OverDrive" if rec else "default")

    if not book["tags"] or any(t not in GENRES for t in book["tags"]):
        genres, why = rules.suggest_genres(rec, dict(book, series=series), library)
        if genres:
            add("tags", ", ".join(book["tags"]), ", ".join(genres), True, why)
        else:
            notes.append("no genre could be suggested; add one in proposals.tsv (field tags)")

    cur = book["comments"] or ""
    shared = [b["id"] for b in library.values() if b["id"] != book["id"] and len(rules.plain(cur)) > 60
              and rules.plain(b["comments"]) == rules.plain(cur)]
    problem = ("missing" if len(rules.plain(cur)) < 60 else "cut off" if rules.is_cut_off(cur) else
               "seller or reprint boilerplate" if rules.is_junk(cur) else
               f"same text as book {shared[0]}" if shared else None)
    new_desc = rules.clean_description(rec.get("description", ""))
    if problem and new_desc and rules.plain(new_desc) != rules.plain(cur) and not rules.is_junk(new_desc):
        kind = "complete text" if problem == "cut off" and rules.completes(cur, new_desc) else "publisher's blurb"
        add("description", rules.plain(cur)[:200], new_desc, strong, f"description {problem}; {kind} from {src}")
    elif problem == "cut off":
        add("description", rules.plain(cur)[:200], rules.trim_cut_off(cur), True,
            "description cut off and no full text found; ended at its last full sentence")
    elif rules.clean_description(cur) != cur:
        add("description", rules.plain(cur)[:200], rules.clean_description(cur), True, "removes the 'sold without DRM' line")
    elif problem:
        notes.append(f"description {problem}, and no replacement found")

    try:
        im = Image.open(catalog.cover_path(book))
        book["_cover_uri"] = str(catalog.cover_path(book))
        trouble = rules.cover_problem(im)
    except OSError:
        im, trouble = None, "no cover"
    if new_isbn:
        for source, data in sources.cover_candidates(new_isbn):
            import io
            cand = Image.open(io.BytesIO(data))
            same = im is not None and rules.same_picture(im, cand)
            if trouble and "small" not in trouble and not same:
                ok, why = True, f"current cover {trouble}; publisher's cover ({source})"
            elif same and im.size[1] < 2100 and cand.size[0] >= im.size[0] * 1.3:  # Calibre keeps up to 2200 high
                ok, why = True, f"same art, sharper ({im.size[0]}x{im.size[1]} -> {cand.size[0]}x{cand.size[1]}, {source})"
            elif not same and trouble:
                ok, why = False, f"current cover {trouble}; {source} has a different design, check it"
            else:
                continue
            path = run_dir / "covers" / f"{book['id']}.jpg"
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            add("cover", f"{im.size[0]}x{im.size[1]}" if im else "none", f"covers/{book['id']}.jpg", ok, why)
            break
        else:
            if trouble:
                notes.append(f"cover {trouble}, and no publisher cover found")
    elif trouble:
        notes.append(f"cover {trouble}")

    # Duplicates of a book already in the library.
    mine = file_hash(book)
    for other in library.values():
        if other["id"] == book["id"] or other["id"] > book["id"] and other["id"] in lookups["batch"]:
            continue
        same_isbn = new_isbn and other["isbn"] == new_isbn
        same_name = rules.norm(other["title"]) == rules.norm(book["title"]) and \
            set(map(rules.norm, other["authors"])) & set(map(rules.norm, book["authors"]))
        if same_isbn or same_name:
            identical = mine and file_hash(other) == mine
            add("remove", "", f"duplicate of {other['id']}", identical,
                f"same file as {other['id']} ({other['title']})" if identical else
                f"same {'ISBN' if same_isbn else 'title and author'} as {other['id']} ({other['title']}); "
                f"set accept to yes to remove this copy")
            notes.append(f"possible duplicate of {other['id']} ({other['title']})")
            break
    return rows, notes


def cmd_new(args):
    books = catalog.load_books()
    state = load_state()
    ids = args.ids or sorted(i for i in books if i > (args.after if args.after is not None else state["last_id"]))
    if not ids:
        print("No new books since the last run.")
        return
    lookups = {
        "authors": {rules.norm(a): a for b in books.values() if b["id"] not in ids for a in b["authors"]},
        "publishers": {rules.norm(b["publisher"]): b["publisher"] for b in books.values() if b["publisher"]},
        "series": {rules.norm(re.sub(r"^The ", "", b["series"])): b["series"] for b in books.values() if b["series"]},
        "titles": [b["title"] for b in books.values()],
        "batch": set(ids),
    }
    run_dir = RUNS / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True)
    cars = sources.sidecars()
    rows, notes = [], {}
    for n, i in enumerate(ids, 1):
        r, nt = propose(books[i], books, lookups, cars, run_dir)
        rows += r
        if nt:
            notes[i] = nt
        print(f"[{n}/{len(ids)}] {i} {books[i]['title']}: {len(r)} changes{' - ' + '; '.join(nt) if nt else ''}",
              flush=True)
    with (run_dir / "proposals.tsv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS, delimiter="\t")
        w.writeheader()
        for r in rows:
            w.writerow({k: str(r[k]).replace("\t", " ").replace("\n", " ") for k in FIELDS})
    (run_dir / "books.json").write_text(json.dumps(ids))
    page = report.review(run_dir, books, rows, notes)
    print(f"\n{len(rows)} proposed changes for {len(ids)} books; {len(notes)} books need a look.\n"
          f"Review: {page}\nEdit:   {run_dir / 'proposals.tsv'}\nThen:   python librarian.py apply")
    if args.open:
        webbrowser.open(page.as_uri())


# ---- apply ------------------------------------------------------------------------------------

def latest_run():
    runs = sorted(p for p in RUNS.glob("*") if (p / "proposals.tsv").exists() and not (p / "applied.txt").exists())
    return runs[-1] if runs else None


def cmd_apply(args):
    run_dir = Path(args.run) if args.run else latest_run()
    if not run_dir:
        sys.exit("No run waiting to be applied. Run `python librarian.py new` first.")
    books = catalog.load_books()
    rows = [r for r in csv.DictReader((run_dir / "proposals.tsv").open(encoding="utf-8-sig"), delimiter="\t")
            if r["accept"].strip().lower() in ("yes", "y")]
    remove, fields, covers = {}, defaultdict(dict), {}
    for r in rows:
        i, f, v = int(r["id"]), r["field"], r["proposed"].strip()
        if i not in books:
            continue
        if f == "remove":
            remove[i] = v
        elif f == "authors":
            fields["authors"][i] = [a.strip() for a in v.split("&") if a.strip()]
        elif f == "series":
            m = re.fullmatch(r"(.*?)\s*\[([\d.]+)\]", v)
            fields["series"][i], fields["series_index"][i] = (m[1], float(m[2])) if m else (v, 1.0)
        elif f == "tags":
            tags = [t.strip() for t in v.split(",") if t.strip()]
            bad = [t for t in tags if t not in GENRES]
            if bad:
                sys.exit(f"Book {i}: {bad} not in the genre list (config.py). Fix proposals.tsv and run again.")
            fields["tags"][i] = tags
        elif f == "language":
            fields["languages"][i] = [v]
        elif f == "description":
            fields["comments"][i] = v or None
        elif f == "cover":
            covers[i] = str((run_dir / v).resolve())  # covers/<id>.jpg inside the run folder
        elif f in ("title", "isbn", "pubdate", "publisher"):
            fields[f][i] = v
    for i in remove:
        for d in fields.values():
            d.pop(i, None)
        covers.pop(i, None)
    print(f"{len(remove)} to remove, {len({i for d in fields.values() for i in d})} books to change, "
          f"{len(covers)} covers.")
    stamp = catalog.apply_changes(books, remove, dict(fields), covers, str(run_dir))
    (run_dir / "applied.txt").write_text(f"applied {stamp}\n")
    ids = json.loads((run_dir / "books.json").read_text())
    state = load_state()
    if ids and max(ids) > state["last_id"]:
        STATE.write_text(json.dumps({"last_id": max(ids)}))
    print(f"Done. Snapshot: snapshots/{stamp}/")


# ---- audit ------------------------------------------------------------------------------------

def cmd_audit(args):
    from PIL import Image
    books = catalog.load_books()
    vals = list(books.values())
    by_isbn, by_desc, by_name = defaultdict(list), defaultdict(list), defaultdict(list)
    for b in vals:
        if b["isbn"]:
            by_isbn[b["isbn"]].append(b)
        if len(rules.plain(b["comments"])) >= 60:
            by_desc[rules.plain(b["comments"])].append(b)
        by_name[(rules.norm(b["title"]), rules.norm((b["authors"] or [""])[0]))].append(b)
    names = defaultdict(set)
    for b in vals:
        for a in b["authors"]:
            names[rules.norm(a)].add(a)
    pubs = defaultdict(set)
    for b in vals:
        if b["publisher"]:
            pubs[rules.norm(rules.house_publisher(b["publisher"], {}))].add(b["publisher"])
    covers = []
    for b in vals:
        try:
            p = rules.cover_problem(Image.open(catalog.cover_path(b)))
        except OSError:
            p = "no cover"
        if p:
            covers.append((b["id"], b["title"], p))
    t = lambda b: b["title"]
    sections = [
        ("Possible duplicates", "Same title and first author.",
         [(b["id"], t(b), f"also {[o['id'] for o in g if o is not b]}") for g in by_name.values() if len(g) > 1 for b in g]),
        ("Shared ISBNs", "Several books with one ISBN: at least one is wrong.",
         [(b["id"], t(b), f"ISBN {k}") for k, g in by_isbn.items() if len(g) > 1 for b in g]),
        ("Shared descriptions", "The same description on several books. Fine for a series blurb; wrong otherwise.",
         [(b["id"], t(b), d[:120]) for d, g in by_desc.items() if len(g) > 1 for b in g]),
        ("Junk descriptions", "Seller or reprint boilerplate instead of a description.",
         [(b["id"], t(b), rules.plain(b["comments"])[:120]) for b in vals if rules.is_junk(b["comments"])]),
        ("Cut-off descriptions", "Libby's ~1000-character short description, ending in '...'.",
         [(b["id"], t(b), rules.plain(b["comments"])[-80:]) for b in vals if rules.is_cut_off(b["comments"])]),
        ("No description", "", [(b["id"], t(b), "") for b in vals if len(rules.plain(b["comments"])) < 60]),
        ("No genre", "", [(b["id"], t(b), ", ".join(b["tags"])) for b in vals
                          if not b["tags"] or any(g not in GENRES for g in b["tags"])]),
        ("No ISBN", "", [(b["id"], t(b), "") for b in vals if not b["isbn"]]),
        ("No publication date", "", [(b["id"], t(b), "") for b in vals if not b["pubdate"]]),
        ("No publisher", "", [(b["id"], t(b), "") for b in vals if not b["publisher"]]),
        ("No language", "", [(b["id"], t(b), "") for b in vals if not b["languages"]]),
        ("Author spelled more than one way", "",
         [(0, " / ".join(sorted(v)), "") for v in names.values() if len(v) > 1]),
        ("Publisher spelled more than one way", "Add the odd ones to PUBLISHER_ALIASES in config.py.",
         [(0, " / ".join(sorted(v)), "") for v in pubs.values() if len(v) > 1]),
        ("Cover problems", "Blank title pages, publisher placeholders, small covers.", covers),
    ]
    from config import HERE
    # Findings already looked at and left as they are (exceptions.tsv: id, check, note).
    known = set()
    if EXCEPTIONS.exists():
        known = {(int(r["id"]), r["check"]) for r in csv.DictReader(EXCEPTIONS.open(encoding="utf-8-sig"), delimiter="\t")}
    skipped = {}
    for n, (heading, explain, items) in enumerate(sections):
        kept = [it for it in items if (it[0], heading) not in known]
        skipped[heading] = len(items) - len(kept)
        sections[n] = (heading, explain + (f" ({skipped[heading]} listed in exceptions.tsv not shown.)"
                                           if skipped[heading] else ""), kept)
    if args.record:
        with EXCEPTIONS.open("a", encoding="utf-8-sig", newline="") as f:
            if f.tell() == 0:
                f.write("id\tcheck\tnote\n")
            for heading, _, items in sections:
                for i, title, _ in items:
                    if i:
                        f.write(f"{i}\t{heading}\t{args.record}: {title}\n")
        print(f"Recorded every current finding in {EXCEPTIONS.name} as reviewed ({args.record}).")
        return
    path = report.audit(HERE / "audit.html", sections)
    print(f"{len(books)} books checked.")
    for heading, _, items in sections:
        print(f"  {len(items):5}  {heading}" + (f"   (+{skipped[heading]} in exceptions.tsv)" if skipped[heading] else ""))
    fixable = sorted({i for h, _, items in sections[:6] for i, *_ in items if i})
    if fixable:
        print(f"\nTo look at the first {min(len(fixable), 50)} of these with fixes proposed:\n"
              f"  python librarian.py new --ids {' '.join(map(str, fixable[:50]))}")
    print(f"Report: {path}")
    if args.open:
        webbrowser.open(path.as_uri())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="look up new books and write proposals")
    n.add_argument("--ids", type=int, nargs="+", help="these books instead of the new ones")
    n.add_argument("--after", type=int, help="books with an id above this one")
    n.add_argument("--open", action="store_true", help="open the review page in the browser")
    a = sub.add_parser("apply", help="apply the latest run's accepted proposals")
    a.add_argument("--run", help="a run folder other than the latest")
    au = sub.add_parser("audit", help="check the whole library")
    au.add_argument("--open", action="store_true", help="open the report in the browser")
    au.add_argument("--record", metavar="NOTE", help="mark every current finding as reviewed (adds them to "
                                                     "exceptions.tsv with this note) so later audits show only new ones")
    args = ap.parse_args()
    {"new": cmd_new, "apply": cmd_apply, "audit": cmd_audit}[args.cmd](args)


if __name__ == "__main__":
    main()
