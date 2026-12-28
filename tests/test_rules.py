"""Checks of the house-style and description rules against typical cases.

    python -m pytest tests      (or: python tests/test_rules.py)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import rules  # noqa: E402

LIBRARY_TITLES = ["Harbor: Vol. 10", "Star Girl (2011): Vol. 1: First Light", "Night Fox (2011): Vol. 1: The Long Road"]


def t(title, sub=""):
    return rules.house_title(title, sub, LIBRARY_TITLES)


def test_volume_style():
    assert t("Lantern: Lost Boy, Volume  5") == "Lantern: Lost Boy: Vol. 5"
    assert t("Harbor (2012), Volume 11") == "Harbor: Vol. 11"                      # library has no "Harbor (2012):"
    assert t("Star Girl (2011), Volume 3", "Shelter") == "Star Girl (2011): Vol. 3: Shelter"
    assert t("Star Girl (2005), Book 1", "The Girl of Glass") == "Star Girl: Book 1: The Girl of Glass"
    assert t("Sea Monster Library Collection, Volume 4") == "Sea Monster Library Collection: Vol. 4"


def test_marketing_subtitles_dropped():
    assert t("Low Tide", "A Novel") == "Low Tide"
    assert t("Schooled", "A Memoir") == "Schooled"
    assert t("Lost Road to the Sea", "The Collected Stories") == "Lost Road to the Sea"
    assert t("Wide Water", "Star Wars Legends") == "Wide Water"
    assert t("Night of 1000 Lamps (2012)") == "Night of 1000 Lamps"
    assert t("Winter’s Edge") == "Winter's Edge"


def test_raw_titles():
    assert rules.looks_raw("Star Girl (2011), Volume 3")
    assert rules.looks_raw("Star Wars")
    assert rules.looks_raw("Harbor The Early Years - Trail Of Lamps")
    assert not rules.looks_raw("Harbor Patrol: 12th")
    assert not rules.looks_raw("Harbor: Vol. 11")


def test_authors():
    lib = {rules.norm("María José Example"): "María José Example"}
    assert rules.house_author("R.L. Stevenson", {}) == "R. L. Stevenson"
    assert rules.house_author("A.B. Example", {}) == "A. B. Example"
    assert rules.house_author("Maria Jose Example", lib) == "María José Example"
    assert rules.looks_like_publisher("Example Design Work, LLC")
    assert rules.looks_like_publisher("Unknown")
    assert not rules.looks_like_publisher("Jane Example")


def test_descriptions():
    cut = "<p>" + "word " * 190 + "and then the dome came down and...</p>"
    assert rules.is_cut_off(cut)
    full = cut.replace("came down and...", "came down and nothing was ever the same again.")
    assert rules.completes(cut, full)
    assert rules.trim_cut_off("<p>One sentence. Two R. L. Stevenson wrote it. Three is cut and...</p>").endswith("wrote it.</p>")
    assert rules.is_junk("BRAND NEW, Exactly same ISBN as listed, Please double check ISBN carefully before ordering.")
    assert rules.clean_description("<p>Blurb.</p><p>At the Publisher's request, this title is being sold without "
                                   "Digital Rights Management Software (DRM) applied.</p>") == "<p>Blurb.</p>"


def test_series():
    lib = {rules.norm("Harbor: The Early Years"): "Harbor: The Early Years"}
    assert rules.series_value("Harbor: The Early Years", "7", lib) == "Harbor: The Early Years [7]"
    assert rules.series_value("Star Wars", "3", lib) is None          # franchise, not a series
    assert rules.series_value("Harbor (2012)", "60-66", lib) is None    # issue range, not a number
    assert rules.series_value("Sea Monster Library Collection", "4", lib) == "Sea Monster Library Collection [4]"


def test_series_genres():
    # Four novels tagged Fantasy, plus a short-story collection.
    lib = {i: {"id": i, "series": "The Lamp Road", "authors": ["Jane Example"], "tags": ["Fantasy"]}
           for i in (1, 2, 3, 4)}
    lib[5] = {"id": 5, "series": "The Lamp Road", "authors": ["Jane Example"],
                 "tags": ["Fantasy", "Short Stories"]}
    book = {"id": 6, "series": "The Lamp Road", "authors": ["Jane Example"]}
    assert rules.suggest_genres(None, book, lib)[0] == ["Fantasy"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
