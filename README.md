# librarian

Keeps a Calibre library tidy. It looks up newly added books and proposes their
missing or messy details, you check the proposals, and it applies the ones you accept. It also
checks the whole library for problems whenever you like.

It fills in, for each new book:

- **title** in the library's style (`Harbor: Vol. 11`, `Star Girl (2011): Vol. 3: Shelter`), without
  marketing subtitles like "A Novel"
- **authors**: spaced initials (`R. L. Stevenson`), the library's spelling of names it already has,
  and real writers where the import put a publisher or "Unknown"
- **series** and number, **ISBN**, **publication date**, **publisher** (in the library's spelling)
  and **language**
- **genres**: 1 to 3 from the fixed list in `config.py`, matching the rest of the series when the
  library already has it
- **description**: the full one, where Libby's is cut off at about 1000 characters, missing, seller
  junk ("BRAND NEW, Exactly same ISBN…") or another book's
- **cover**: the publisher's full-size cover when it is the same art and sharper, or when the
  current one is a blank title page or a placeholder
- **duplicates** of books already in the library

Details come from OverDrive (the catalog behind Libby), the details files bookhoard saves next to
each Libby download, and publishers' cover servers. Nothing changes in Calibre until you run
`apply`.

## Setup

You need Python 3 with Pillow (`pip install -r requirements.txt`) and Calibre installed.

The defaults are in `config.py`: the library, Calibre, the folder removed duplicates are copied to,
the folders searched for bookhoard's details files, and the library catalogs to search. To change
one, make a `config_local.py` next to it:

```python
from pathlib import Path

LIBRARY = Path(r"D:\Calibre Library")
LIBRARIES = ["nypl", "lapl"]   # the name before .overdrive.com
```

## Adding books

1. Add the books in Calibre as usual, then **close Calibre**.
2. Look them up:

   ```
   python librarian.py new
   ```

   This finds the books added since the last time, and writes `review.html` in the run's folder:
   each book's current details beside the proposed ones, with covers side by side. Anything that
   needs a look is marked with ⚠. Add `--open` to open it in the browser straight away.
3. To change a proposal, open `proposals.tsv` in the run's folder (it opens in Excel). Set
   `accept` to `no` to skip a row, or edit the `proposed` value. Rows that need your judgement start
   out as `no`: a title change on a book whose title already looks finished, a cover in a different
   design, a possible duplicate that isn't the exact same file, and anything matched by title alone.
4. Apply:

   ```
   python librarian.py apply
   ```

To redo particular books, or older ones: `python librarian.py new --ids 101 102`.

## Checking the library

```
python librarian.py audit
```

Writes `audit.html` (`--open` opens it): possible duplicates, books sharing an ISBN or a description, cut-off, junk or
missing descriptions, missing genres, ISBNs, dates, publishers and languages, names or publishers
spelled two ways, and cover problems. It ends with a `new --ids …` line that proposes fixes for the
description and duplicate problems.

Some findings are fine as they are: a series that shares one blurb, a description that really ends
in "...", a book with no ISBN anywhere. List them in `exceptions.tsv` (book id, the check's heading,
a note) and later audits leave them out. `python librarian.py audit --record "note"` adds every
current finding at once, once you've looked through them.

## Undoing

Before every `apply`, `snapshots/<time>/` gets a copy of Calibre's `metadata.db` and of each cover
being replaced, and `journal.jsonl` gets each change's old and new value. Removed books are copied
(and the copy checked) to the holding folder in `config.py` before they leave Calibre.

To undo an apply completely, close Calibre and copy `snapshots/<time>/metadata.db` over
the `metadata.db` in your library folder. To put one cover back, copy `snapshots/<time>/cover-<id>.jpg` over
`cover.jpg` in that book's folder. Keep `snapshots/` and `journal.jsonl`: they are the only record of
what changed.

## Files

| File | What it is |
|---|---|
| `librarian.py` | the commands |
| `config.py` | default paths, the genre list, publisher spellings, series names to ignore |
| `config_local.py` | your own settings, if you make one |
| `runs/<time>/` | each `new`: `proposals.tsv`, `review.html`, proposed covers |
| `state.json` | the highest book id already looked up, so `new` knows what's new |
| `exceptions.tsv` | audit findings you've accepted |
| `snapshots/`, `journal.jsonl` | the undo record; never delete |
| `tests/` | checks of the house-style rules: `python tests/test_rules.py` |
