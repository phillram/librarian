"""Settings for librarian. To change any of them, set the same name in config_local.py, which stays
on your PC."""

from pathlib import Path

LIBRARY = Path.home() / "Calibre Library"                    # the Calibre library
CALIBRE = Path(r"C:\Program Files\Calibre2")                 # where Calibre is installed
# Removed duplicates are copied here (and the copy checked) before they leave Calibre.
HOLDING = Path.home() / "Documents" / "Removed from Calibre"
# Folders searched for the book-details files bookhoard saves next to each Libby download.
SIDECAR_DIRS = [Path.home() / "Downloads"]
# OverDrive library catalogs to search. No one library carries everything, so list a few.
LIBRARIES = ["nypl", "lapl"]

HERE = Path(__file__).parent
RUNS = HERE / "runs"            # one folder per `new` run: proposals.tsv, review.html, covers
SNAPSHOTS = HERE / "snapshots"  # metadata.db before each apply, and the covers it replaced
JOURNAL = HERE / "journal.jsonl"
STATE = HERE / "state.json"     # the highest book id already processed

# The fixed genre list; every book gets 1-3 of these as its Calibre tags.
GENRES = [
    "Science Fiction", "Fantasy", "Horror", "Mystery", "Thriller", "Romance", "Erotica",
    "Historical Fiction", "Literary Fiction", "Classics", "Humor", "Adventure",
    "Short Stories", "Poetry", "Drama", "Comics & Graphic Novels", "Manga",
    "Young Adult", "Children's", "Nonfiction", "Biography & Memoir", "History",
    "Science", "Politics", "Psychology", "Religion & Mythology", "Cooking",
    "Art & Design", "Video Games",
]

# Publisher names as the library spells them. Any other spelling of these is changed to them.
PUBLISHER_ALIASES = {
    "Idea and Design Work, LLC": "IDW Publishing", "Idea & Design Works": "IDW Publishing",
    "Kodansha USA Publishing LLC": "Kodansha Comics", "Kodansha USA": "Kodansha Comics",
    "Marvel Worldwide, Inc.": "Marvel", "Marvel Entertainment": "Marvel",
    "DC": "DC Comics", "Image": "Image Comics", "ImageComics": "Image Comics",
    "Dark Horse": "Dark Horse Comics", "Harper Collins": "HarperCollins",
    "HarperCollins Publishers": "HarperCollins", "HarperCollins e-books": "HarperCollins",
    "VIZ Media LLC": "VIZ Media", "VIZMedia": "VIZ Media", "Simon and Schuster": "Simon & Schuster",
    "Scholastic": "Scholastic Inc.", "Scholastic Incorporated": "Scholastic Inc.",
    "Scholastic, Incorporated": "Scholastic Inc.", "Pan Macmillan UK": "Pan Macmillan",
}

# OverDrive series names that are franchises or publisher lines, not a reading order.
NOT_SERIES = {"Star Wars", "Marvel", "DC Comics", "Penguin Classics", "Vintage Classics"}

# Your own settings, if you have any.
try:
    from config_local import *  # noqa: F401,F403
except ModuleNotFoundError:
    pass
