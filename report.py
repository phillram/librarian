"""Dark-mode HTML pages: the review page for a run, and the library audit."""

import html
from pathlib import Path

STYLE = """
body { background:#16181c; color:#d8dadf; font:14px/1.45 system-ui, sans-serif; margin:24px; }
h1 { font-size:20px; } h2 { font-size:16px; margin-top:28px; border-bottom:1px solid #333; padding-bottom:4px; }
.book { display:flex; gap:16px; background:#1f2228; border:1px solid #2c3038; border-radius:8px;
        padding:12px; margin:12px 0; }
.covers img { height:180px; border-radius:4px; margin-right:6px; background:#000; }
.covers div { font-size:11px; color:#8a8f99; }
table { border-collapse:collapse; width:100%; } td, th { text-align:left; vertical-align:top; padding:3px 8px;
        border-bottom:1px solid #2a2d33; } th { color:#8a8f99; font-weight:normal; }
.yes { color:#7fd18b; } .no { color:#e8b45a; } .why { color:#8a8f99; font-size:12px; }
.old { color:#9a9ea7; } .flag { color:#e8b45a; } code { color:#9ecbff; }
"""


def esc(s, limit=400):
    s = "" if s is None else str(s)
    return html.escape(s if len(s) <= limit else s[:limit] + "…")


def page(title, body):
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{esc(title)}</title>"
            f"<style>{STYLE}</style></head><body><h1>{esc(title)}</h1>{body}</body></html>")


def review(run_dir: Path, books, rows, notes):
    """rows: the proposals; notes: {id: [flag, ...]}. Covers are linked relative to the run folder."""
    parts = [f"<p>Change what you want in <code>proposals.tsv</code> (set <code>accept</code> to "
             f"<code>no</code> to skip a row), then run <code>python librarian.py apply</code>.</p>"]
    by_book = {}
    for r in rows:
        by_book.setdefault(int(r["id"]), []).append(r)
    for i in sorted(set(by_book) | set(notes)):
        b = books[i]
        cover_rows = [r for r in by_book.get(i, []) if r["field"] == "cover"]
        imgs = f"<div><img src='{Path(b['_cover_uri']).as_uri() if b.get('_cover_uri') else ''}'><div>now</div></div>"
        if cover_rows:
            imgs += f"<div><img src='{esc(cover_rows[0]['proposed'])}'><div>proposed</div></div>"
        flags = "".join(f"<div class='flag'>⚠ {esc(n)}</div>" for n in notes.get(i, []))
        trs = "".join(
            f"<tr><td>{esc(r['field'])}</td><td class='old'>{esc(r['current'], 200)}</td>"
            f"<td>{esc(r['proposed'], 600)}</td><td class='{esc(r['accept'])}'>{esc(r['accept'])}</td>"
            f"<td class='why'>{esc(r['why'])}</td></tr>"
            for r in by_book.get(i, []) if r["field"] != "cover") or "<tr><td colspan=5>nothing to change</td></tr>"
        parts.append(f"<div class='book'><div class='covers' style='display:flex'>{imgs}</div><div style='flex:1'>"
                     f"<b>{i} · {esc(b['title'])}</b> <span class='old'>by {esc(' & '.join(b['authors']))}</span>"
                     f"{flags}<table><tr><th>field</th><th>now</th><th>proposed</th><th>accept</th><th>why</th></tr>"
                     f"{trs}</table></div></div>")
    path = run_dir / "review.html"
    path.write_text(page(f"Review: {len(set(by_book) | set(notes))} books", "".join(parts)), encoding="utf-8")
    return path


def audit(path: Path, sections):
    """sections: [(heading, explanation, [(book id, title, detail), ...])]."""
    parts = []
    for heading, explain, items in sections:
        parts.append(f"<h2>{esc(heading)} ({len(items)})</h2><p class='why'>{esc(explain)}</p>")
        if items:
            parts.append("<table>" + "".join(f"<tr><td>{i}</td><td>{esc(t)}</td><td class='why'>{esc(d, 300)}</td></tr>"
                                             for i, t, d in items) + "</table>")
    path.write_text(page("Library audit", "".join(parts)), encoding="utf-8")
    return path
