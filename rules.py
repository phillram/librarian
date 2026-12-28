"""The library's house style and the checks: titles, authors, publishers, genres, descriptions,
covers."""

import html
import re
import unicodedata
from collections import Counter

from config import GENRES, NOT_SERIES, PUBLISHER_ALIASES


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def plain(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


# ---- titles ----------------------------------------------------------------------------------

# Subtitles that are marketing or labels, not part of the title.
JUNK_SUBTITLE = re.compile(r"\b(a novel|novel|novella|memoir|stories|tales|legends?|original|a .* story|edition|"
                           r"series|episode|book \w+|star wars|volume|vol\.|collection|anthology|thriller|"
                           r"mystery|romance|guide)\b", re.I)


def looks_raw(title):
    """A title straight from the import, not yet in house style."""
    return bool(re.search(r",\s*(Volume|Book)\s*\d|\bVolume\s+\d|\(\d{4}\)|\s-\s|^(Star Wars|Unknown)$|"
                          r":\s*A Novel$", title or ""))


def house_title(od_title, od_subtitle, library_titles):
    """OverDrive's title in the library's style: "Name: Vol. N[: Subtitle]", straight apostrophes,
    no ": A Novel". A "(2011)" year stays only if the library already uses it for that name."""
    t = (od_title or "").replace("’", "'").replace("‘", "'").strip()
    t = re.sub(r":\s*A Novel$", "", t, flags=re.I)
    m = re.match(r"^(?P<name>.+?)(?P<year>\s*\(\d{4}\))?,?\s+(?P<kind>Volume|Vol\.?|Book)\s+(?P<num>\d+)\s*$", t)
    if m:
        name, kind = m["name"].strip(" ,:"), ("Book" if m["kind"] == "Book" else "Vol.")
        if m["year"] and any(lt.startswith(f"{name}{m['year']}:") for lt in library_titles):
            name += m["year"]
        t = f"{name}: {kind} {int(m['num'])}"
    else:
        year = re.search(r"\s*\(\d{4}\)$", t)
        if year and not any(lt.startswith(t + ":") or lt == t for lt in library_titles):
            t = t[:year.start()]
    t = re.sub(r"\s+-\s+", ": ", t)  # "Series Name - Book Name"
    sub = (od_subtitle or "").replace("’", "'").strip()
    if sub and not JUNK_SUBTITLE.search(sub) and norm(sub) not in norm(t):
        t = f"{t}: {sub}"
    return t


# ---- authors and publishers --------------------------------------------------------------------

def house_author(name, library_authors):
    """Spaced initials (R. L. Stevenson) and the library's own spelling of a name it already has."""
    n = re.sub(r"\b([A-Z])\.(?=[A-Z])", r"\1. ", (name or "").strip())
    n = re.sub(r"\s+", " ", n)
    return library_authors.get(norm(n), n)


def looks_like_publisher(name):
    return bool(re.search(r"\b(LLC|Inc\.?|Ltd|Publishing|Press|Comics|Books|Work)\b", name or "")) or \
        (name or "").strip() in ("Unknown", "")


def house_publisher(name, library_publishers):
    name = PUBLISHER_ALIASES.get(name, name)
    return library_publishers.get(norm(name), name)


# ---- series ----------------------------------------------------------------------------------

def series_value(od_series, reading_order, library_series):
    """ "Series [n]" from OverDrive's series and reading order, using the library's spelling of a
    series it already has; None if it isn't a real numbered series."""
    if not od_series or od_series in NOT_SERIES or not re.fullmatch(r"\d+(\.\d+)?", reading_order or ""):
        return None
    name = library_series.get(norm(re.sub(r"^The ", "", od_series)), od_series)
    name = re.sub(r"\s*\(\d{4}\)$", "", name) if name == od_series and name not in library_series.values() else name
    return f"{name} [{float(reading_order):g}]"


# ---- genres ----------------------------------------------------------------------------------

SUBJECT_GENRES = {
    "Science Fiction": "Science Fiction", "Fantasy": "Fantasy", "Horror": "Horror", "Mystery": "Mystery",
    "Thriller": "Thriller", "Suspense": "Thriller", "Romance": "Romance", "Erotic Literature": "Erotica",
    "Historical Fiction": "Historical Fiction", "Literature": "Literary Fiction",
    "Classic Literature": "Classics", "Humor (Fiction)": "Humor", "Humor (Nonfiction)": "Humor",
    "Action & Adventure": "Adventure", "Short Stories": "Short Stories", "Poetry": "Poetry",
    "Drama": "Drama", "Comic and Graphic Books": "Comics & Graphic Novels",
    "Young Adult Fiction": "Young Adult", "Young Adult Literature": "Young Adult", "Young Adult Nonfiction": "Young Adult",
    "Juvenile Fiction": "Children's", "Juvenile Literature": "Children's", "Juvenile Nonfiction": "Children's",
    "Biography & Autobiography": "Biography & Memoir", "History": "History", "Science": "Science",
    "Politics": "Politics", "Psychology": "Psychology", "Religion & Spirituality": "Religion & Mythology",
    "Mythology": "Religion & Mythology", "Cooking & Food": "Cooking", "Art": "Art & Design",
    "Games": "Video Games",
}
NONFICTION_SUBJECTS = {"Nonfiction", "Biography & Autobiography", "History", "Science", "Politics",
                       "Psychology", "Cooking & Food", "Essays", "Technology", "Self-Improvement"}


def suggest_genres(record, book, library):
    """1-3 genres: the ones this book's series (or author) already has in the library, else
    OverDrive's subjects and BISAC codes mapped onto the fixed list."""
    if book["series"]:
        others = [b for b in library.values() if b["series"] == book["series"] and b["id"] != book["id"]]
        same = Counter(g for b in others for g in b["tags"] if g in GENRES)
        # Only genres most of the series shares: one short-story collection shouldn't make every
        # novel "Short Stories".
        common = [g for g, n in same.most_common() if n * 2 > len(others)] or [same.most_common(1)[0][0]] \
            if same else []
        if common:
            return common[:3], "same as the rest of the series"
    found = []
    bisac = " ".join(record.get("bisac", [])) if record else ""
    if "CGN004050" in bisac:
        found.append("Manga")
    elif "CGN" in bisac or "Comic and Graphic Books" in (record or {}).get("subjects", []):
        found.append("Comics & Graphic Novels")
    for s in (record or {}).get("subjects", []):
        g = SUBJECT_GENRES.get(s)
        if g and g not in found and not (g == "Literary Fiction" and len(found) >= 1):
            found.append(g)
    if not found and record and NONFICTION_SUBJECTS & set(record.get("subjects", [])):
        found.append("Nonfiction")
    if not found and book["authors"]:
        by_author = Counter(g for b in library.values() if b["id"] != book["id"] and
                            set(b["authors"]) & set(book["authors"]) for g in b["tags"] if g in GENRES)
        if by_author:
            return [g for g, _ in by_author.most_common(2)], "same as this author's other books"
    return found[:3], "from OverDrive's subjects"


# ---- descriptions ----------------------------------------------------------------------------

DRM = (r"At the Publisher(?:&#39;|'|’)s request, this title is being sold without Digital Rights "
       r"Management(?: Software \(DRM\) applied\.|\.\.\.)")
DRM_LINE = re.compile(rf"<p>\s*{DRM}\s*</p>|(?:<br\s*/?>)?\s*{DRM}\s*", re.I)
JUNK = re.compile(r"BRAND NEW,|same ISBN as listed|ISBN carefully|We have not used OCR|Optical Character Recognition|"
                  r"This book was converted from its physical edition|reproduced from the original artifact|"
                  r"selected by scholars as being culturally important")  # case matters: "a brand new day" is fine


def clean_description(text):
    return DRM_LINE.sub("", text or "").strip()


def is_cut_off(text):
    return 900 <= len(text or "") <= 1000 and plain(text).endswith(("...", ". . .", "…"))


def is_junk(text):
    return bool(JUNK.search(plain(text)))


def cut_off_ending(text):
    body = re.sub(r"(<[^>]*>|\s)*$", "", text)
    body = re.sub(r"(\.\s?){3}$|…$", "", body)
    body = re.sub(r"<[^>]*$", "", body)
    return norm(plain(body))[-60:]


def completes(old, new):
    """New is old's cut-off text carried on: it contains old's ending and goes on past it."""
    k, tail = norm(plain(new)), cut_off_ending(old)
    pos = k.find(tail)
    return bool(tail) and pos >= 0 and len(k) - (pos + len(tail)) > 5


def trim_cut_off(text):
    """A cut-off description ended at its last complete sentence, with open tags closed."""
    body = re.sub(r"(<[^>]*>|\s)*$", "", text)
    body = re.sub(r"(\.\s?){3}$|…$", "", body)
    body = re.sub(r"<[^>]*$", "", body)
    ends = [m for m in re.finditer(r"[.!?][\"”’)]*(?=\s|<|$)", body)
            if not re.search(r"\.\s?$|(?:^|[\s>(.])[A-Z]$", body[:m.start()])
            and not body[m.end():].lstrip().startswith(".")]
    if not ends:
        return text
    body = body[:ends[-1].end()]
    open_tags = []
    for closing, name in re.findall(r"<(/?)(p|b|i|em|strong)\b[^>]*>", body, re.I):
        if closing and open_tags and open_tags[-1] == name.lower():
            open_tags.pop()
        elif not closing:
            open_tags.append(name.lower())
    return body + "".join(f"</{t}>" for t in reversed(open_tags))


# ---- covers ----------------------------------------------------------------------------------

def same_picture(a, b):
    """True if two images show the same cover art (sizes can differ)."""
    from PIL import ImageChops, ImageStat
    small = [im.convert("L").resize((32, 48)) for im in (a, b)]
    return ImageStat.Stat(ImageChops.difference(*small)).mean[0] < 18


def cover_problem(image):
    """Why a cover isn't a real cover, or None. An imported title page is
    under 4% ink (real white-background covers are 5-12%), and Penguin Random House's placeholder
    is ~98% its two blues (real covers reach about 94%)."""
    def pixels(im):
        return list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
    grey = pixels(image.convert("L").resize((120, 180)))
    if sum(1 for v in grey if v < 200) / len(grey) < 0.045:
        return "looks like a blank title page"
    small = image.convert("RGB").resize((60, 90))
    px = pixels(small)
    if sum(1 for r, g, b in px if b > 140 and r < 140 and 90 < g < 235 and b - r > 60) / len(px) >= 0.96:
        return "looks like the publisher's placeholder"
    if image.size[0] < 400:
        return f"small ({image.size[0]}x{image.size[1]})"
    return None
