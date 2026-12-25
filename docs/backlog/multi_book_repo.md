# Many books: where the code, the data and the answers live

**Status: option D decided (maintainer, 2026-12-25), not scheduled:** three repos however
many books, a code repo, one public repo of books and the private repo. It supersedes option
C, a data repo per book (maintainer, 2026-12-21), whose steps 1–3 are built. The open
questions are MR-1 to MR-9, below. This is the foundation `second_book.md` builds on.
grabar-ocr was built for one book, the Տօնացոյց. This design lets it run any Grabar PDF
without copying its code.

## Where things stand

- **48 modules find their data from their own location** (`Path(__file__).resolve().parents[N]`,
  then `/ "data"`). The repo root *is* the book. The Ճաշոց pilot works around that by
  copying the code into a gitignored root for each book (`setup_root.py`). Every copy
  drifts from `main`, and a fix has to be copied in by hand: #162's drop capitals were.
- **Տօնացոյց facts are written into the code:**
  - the page range 453–643, and the printed number as PDF page − 4;
  - Vol I and Vol II sections, and the Paschal table (p.641);
  - the drop-cap `kinds.txt`, and the tone and weekday routing rules.
- **Data comes in four kinds,** and they differ in size, visibility and licence:

| kind | Տօնացոյց today | size (191 pages) | visibility |
|---|---|---|---|
| human-made layout and data: column boxes, verified lines, regions, sections, survey reviews | `data/` in this repo | ~13 MB | public |
| machine outputs: engine and corrector readings | GCS + `data/ocr_outputs/` manifest; older ones in `data/ocr_predictions/` (37 MB) | 37 MB in git, the rest in GCS | public text |
| answers: typed lines, gold, practice keys, the audit seed | `grabar-ocr-private` | <1 MB | private always |
| the deliverable: `corpus/`, the corrections export | this repo | 12 MB | public, CC BY-NC 4.0 |

The Ճաշոց has 818 pages, 4.3 times as many. At the same density, its layout and data are
roughly 55 MB, its corpus roughly 50 MB, and its history grows with every re-verify. Git
handles that size fine. **Size isn't what decides this.**

## What decides it

1. **A book can't be public before it is cleared and ready.**
   - The Տօնացոյց is CC BY-NC 4.0, on Calfa's terms. The Ճաշոց's licensing gate passed
     (2026-12-23; second_book.md): its text is in the public domain, and its outputs take
     the same CC BY-NC 4.0 terms. Its data stays private until step 4 of second_book.md is
     done (maintainer, 2026-12-23).
   - Once a commit is pushed to a public repo, taking it back means rewriting history,
     and copies made in the meantime stay out. So a public repo must refuse a book that
     isn't cleared before the push, not after it.
   - **Since 2026-12-25 (maintainer):** no book is private for good, and every book takes
     one licence, CC BY-NC 4.0 (Calfa's engine terms), so the source text must allow it:
     in practice, public-domain books. Privacy is a stage a book passes through, not a
     property it keeps.
2. **Code and data change at different rates and for different reasons.** Code changes in
   many small PRs. A book's data changes when someone reviews it or a run is published.
   Keeping them in one history makes every data PR a code-repo PR, and every clone carries
   every book.
3. **What a book's data needs from the code is already pinned.** The outputs manifest
   records the code commit that wrote each object, and a data PR names the code SHA it was
   rebuilt from. That makes a separate data repo cheap: the link between the two exists
   already.

## Options

| | A. Status quo: copy the code per book | B. One repo, `books/<id>/` folders | C. Code repo + one data repo per book (superseded 2026-12-25) | **D. Three repos: code, public books, private (decided 2026-12-25)** |
|---|---|---|---|---|
| code copies | one per book, drifting | none | none | none |
| a book not yet cleared | only outside git | impossible in this public repo | its own private repo, made public when cleared | prepared in `grabar-ocr-private`, copied to the public repo in one commit when ready |
| licence | – | mixed in one repo | one `LICENSE` per data repo | one for every book, CC BY-NC 4.0; a `LICENSE` in each book's folder |
| a format change | copied by hand | one PR | a code PR with the migration, then a data PR per book | a code PR with the migration, then one data PR per data repo |
| tests that read data | – | always present | skip when the book's repo isn't cloned | skip when the book's folder isn't there |
| clone size | – | every book, with the code | code plus the books you work on | every public book; a sparse checkout takes the ones you work on |
| per new book | – | a folder | a repo, its licence, its clone, its own data PRs | a folder |

C answered a book that wasn't cleared with a repo of its own, private until it was. Two
decisions of 2026-12-25 take that reason away: no book stays private for good, and every
book takes the same licence. A book still being prepared waits in `grabar-ocr-private`,
which is private already. With dozens of books expected, C's repo per book is overhead
that buys nothing: a repo to create, a licence, a clone and a data PR per format change,
each multiplied by the books. What still holds from C:

- code and data in separate repos ("What decides it", 2 and 3), which is why D isn't B;
- the registry, the book rules, the outputs manifest and the code SHA a data PR names;
- no submodules, no LFS ("Considered and not chosen").

The one-way door is still a push to a public repo. D's answer is a check that refuses
a book folder the registry hasn't cleared ("The guard", below), run before the push.

## The design (option D)

### Repos

Three, however many books (maintainer, 2026-12-25):

```text
grabar-ocr/                    # code, public, Apache-2.0
├── books/                     # code only, never data (the Տօնացոյց's data aside, below)
│   ├── __init__.py            # the registry's reader: Book, current(), root(), CODE_ROOT
│   ├── books.toml             # the registry: one entry per book
│   ├── tonatsoyts.py          # its rules: page numbers (PDF − 4), the Paschal table, drop-cap kinds
│   └── chashots.py            # its rules: two paginations
├── data/  corpus/  reports/   # the Տօնացոյց's data, here for now (decision 6, below)
└── dev/ labeler_app/ …        # book-agnostic tools

grabar-books/                  # data, public; working name (MR-1)
├── LICENSE  README.md  .gitignore
├── .githooks/pre-push         # runs the guard (below)
└── books/<id>/                # one folder per book, ready and cleared
    ├── BOOK.toml              # id, the code commit last written from
    ├── LICENSE                # CC BY-NC 4.0, the same bytes as the top-level one
    ├── data/  corpus/  reports/  outputs.jsonl   # the layout today's tools write under a root
    └── README.md

grabar-ocr-private/            # private always
└── books/<id>/                # exists today for the Ճաշոց's answers
    ├── transcriptions/  audit/  …                 # answers, for every book, never published
    └── release/               # a book's data while it is prepared (MR-5), copied out when ready

gs://grabar-ocr-outputs/<id>/… # machine outputs; the manifest lives with the book's data
```

The decisions behind it (maintainer, 2026-12-25):

1. **Three repos:** `grabar-ocr` for code, public; one public data repo, a folder per
   book with its human-made layout and data, its deliverable text and its `LICENSE`;
   `grabar-ocr-private` for every book's answers, and for the data of a book still being
   prepared. When that book is ready, its data is copied to the public repo in one commit,
   and its private history stays private.
2. **No book is private permanently.**
3. **One licence for every book,** CC BY-NC 4.0 (Calfa's engine terms). A book's source
   text must allow it: in practice, public-domain books.
4. **A research book gets no git home:** a scratch `runs/` root, plus GCS if it must last.
   Today that is the Ժամագիրք, root `runs/zhamagirk_survey/root` (#207).
5. **Page images, crops and run folders never go in git:** GCS under a per-book prefix
   with a manifest, as engine outputs already are.
6. **The Տօնացոյց stays in the code repo for now.** It holds hash-pinned frozen data
   (AGENTS.md, "Data storage"); moving it waits for a reason.
7. **The Ճաշոց moves** from `grabar-chashots` into `grabar-ocr-private/books/chashots/`
   while it is prepared, then to the public repo. Its timing is open (MR-2).

### Where each book's root is

The registry's `root`, relative to the code checkout (so a worktree beside it finds the
same siblings):

| a book that is | its `root` | today |
|---|---|---|
| the Տօնացոյց (decision 6) | `.` | `tonatsoyts` |
| public | `../grabar-books/books/<id>` | the Ճաշոց, once moved (MR-2) |
| being prepared | `../grabar-ocr-private/books/<id>/release` (MR-5) | none; the Ճաշոց is at `../grabar-chashots` until it moves |
| research | `runs/<name>/root`, gitignored | `zhamagirk`, `runs/zhamagirk_survey/root` |

`GRABAR_BOOK_ROOT` still points the chosen book anywhere else. Answers stay where they
are, `books/<id>/` of the private checkout, whatever the book's root.

- **The registry** (`books/books.toml`) holds each book's id, title and data root. A
  book's other facts are added when a step first reads them: the PDF's sha256, its
  layout id, its id prefix (`ch`; none for the Տօնացոյց), its licence.
- **Choosing a book:** `GRABAR_BOOK=chashots`, or `--book chashots`, finds its root from
  the registry (the table above), or wherever `GRABAR_BOOK_ROOT` points.
  - `books.root()` replaces the `parents[N]` anchors of the modules the book pipeline
    runs (step 1, below).
  - Without a book set, the default is the Տօնացոյց, so nothing changes for today's
    commands and tests.
- **Book-specific code stays in the code repo, as rules** in `books/<id>.py`, found by
  the book's id (step 2):
  - every book defines every rule the shared code asks (`books.RULES`), with no
    defaults: a missing rule fails at import, never with a wrong value;
  - a book's pagination is Python in its module, not data in the registry (a book's
    parts, their names and ranges, are registry data since the book catalogue, so the
    labeler's image can read them: `book_catalogue.md`, decision 5);
  - today's rules are the printed page number, the pages the OCR leaves out, and the
    drop-cap kinds;
  - sections and structure, the Paschal table's text, and the consistency and routing
    checks become rules when a second book needs its own version. Until then they stay
    Տօնացոյց modules that no other book runs.
- **Answers:** one private repo, one folder per book. Answers never become public, so
  splitting them by book gains nothing. `tr.transcriptions_dir()` takes the book.
- **Machine outputs:** under a book prefix in the same bucket. The Տօնացոյց's existing
  objects keep their names (objects are never moved). Its manifest entries gain
  `book: tonatsoyts`. A book's manifest lives with its data (`books/<id>/outputs.jsonl`).
- **The labeler** reads each book's bundle from that book's root, and exports into it
  (`corrections/<layout>/`). A book being prepared has a private root, so its export stays
  private, as the Ճաշոց's does today. Its database is shared, keyed by book
  (`second_book.md`).
- **Line ids are unique across books:** the Տօնացոյց keeps `p520.013`, and other books
  carry their prefix (`ch:p101.035`). `armenian-lectionary` cites line ids, never paths,
  so moving a book's files never breaks a citation.

### The guard

A push to `grabar-books` publishes: GitHub shows a pushed branch at once, before any
review. So the check runs before the push, and the registry is its one source.

**The rule** (proposed, MR-7). `python -m books.public_check <grabar-books checkout>` exits
non-zero, naming each failure, when:

1. the top level holds anything but `LICENSE`, `README.md`, `.gitignore`, `.githooks/` and
   `books/`;
2. `books/<id>/` names a book the registry doesn't have;
3. that book's entry has a `licence.state` other than `cleared`, `licence.terms` other
   than `CC BY-NC 4.0`, or a `status` other than `loaded` or `live` (a `research` book is
   refused, and so is one being prepared, MR-6);
4. the folder lacks a `BOOK.toml` whose `id` is `<id>`, or a `LICENSE` with the top-level
   one's bytes;
5. a path in it is an answer's place: a folder named `transcriptions`, `stale` or
   `context_test` anywhere, or `books/<id>/audit/` (the seed's place in the private repo;
   `data/audit/`, the audit plan, public for the Տօնացոյց today, is allowed);
6. a file is an image, a PDF or binary (`.png .jpg .jpeg .tif .tiff .webp .pdf .gz .zip
   .npy .pt`, or bytes that aren't UTF-8), or over 10 MB (decision 5; the largest committed
   data file of either book is 3.4 MB);
7. with `grabar-ocr-private` cloned, a file has the sha256 of a file in its
   `transcriptions/` or `books/*/transcriptions/`: an answer copied under another name.

Beside it, `tests/test_books.py` checks the registry with no clone needed: a root under
`../grabar-books/` meets rule 3; a `research` root is under `runs/` (decision 4); a root
under `../grabar-ocr-private/` is a book's `release/` (MR-5).

It runs in four places:

- `.githooks/pre-push` in grabar-books (each clone sets `core.hooksPath`). It runs the
  check from the sibling `../grabar-ocr`, and refuses the push if that isn't there. This
  is the gate;
- `books/publish.py`, the copy into the public repo, before it writes anything;
- the code repo's suite, on a sibling `grabar-books` when there is one;
- optionally a GitHub Action in grabar-books, as a backstop for a clone without the hook
  (MR-8). It runs after the push, so it can't be the gate.

The subagent guard (`.claude/hooks/subagent_guard.py`) also refuses a worker's push to
grabar-books' `main` and writes to its main checkout, as it does for grabar-ocr.

### Clone size

From this doc's numbers and `grabar-chashots` as committed (8c091b1):

- the Տօնացոյց, 191 pages: about 13 MB of layout and data and 12 MB of corpus, about
  0.13 MB a page;
- the Ճաշոց, 818 pages: 131 MB checked out before it has a corpus (the `paddle-filled`
  baseline and its reviews 70 MB, verified lines 36 MB, regions 16 MB, the draft 7 MB) and
  22 MB of packed history, about 0.16 MB a page checked out and 27 KB a page packed.

So a 500-page book is roughly 80 MB checked out and 15 MB packed, growing with each
re-verify. Thirty of them come to about 2.4 GB checked out and half a gigabyte of history,
inside GitHub's guidance (ideally under 1 GB, under 5 GB strongly recommended), but too
much to clone for one book. The remedy is a partial, sparse clone:

```sh
git clone --filter=blob:none --sparse <grabar-books url> grabar-books
git -C grabar-books sparse-checkout set books/chashots
```

Other books' files are never fetched, and their tests skip (below). Only a format change
across every book needs a full checkout. If the repo nears 5 GB, splitting it by group of
books is the exit: nothing depends on one repo beyond the registry's roots.

### Research books, images and runs

- **A research book** (decision 4) has a scratch root under `runs/`. Nothing of it is
  committed but its experiment's folder in the code repo (the Ժամագիրք's survey,
  `experiments/zhamagirk_class_survey/`). Whether its paid outputs go to GCS is MR-4.
- **Page images, renders, crops and `runs/`** (decision 5) stay out of every repo.
  Renders and crops are remade from the PDF (`data_prep/cut_book_pages.py`). What must
  last or be shared goes to GCS under `<id>/`: engine outputs in `gs://grabar-ocr-outputs`,
  the labeler's images in its bucket, each with its manifest in the book's folder. Both
  buckets are private; the manifests are public text. grabar-books' `.gitignore` carries
  `grabar-chashots`' patterns under `books/*/`, and rule 6 refuses what slips past it.

### Format changes across repos

These follow the rules AGENTS.md already has:

1. A code PR changes a format and adds its migration command. Its readers accept both
   versions while the books catch up.
2. One data PR per data repo runs the migration, naming the code SHA:
   - **grabar-books:** every public book the format touches, in one PR, reviewed by spot
     checks in each book. Each `BOOK.toml`'s code commit moves forward;
   - **grabar-ocr-private:** the books being prepared, and the answers if the format
     reaches them;
   - **grabar-ocr:** the Տօնացոյց's data, stacked on the code PR, as today.
3. A code PR drops the old version once every book is migrated.

The migration runs from a full checkout of grabar-books, in its own worktree.

### Tests that read book data

Today two kinds skip: tests on the answers, when `tr.PRIVATE_ROOT` is missing, and the
Ճաշոց's baseline test, when its root is (`tests/test_line_review_page_number.py`). One
helper replaces the per-test checks: `needs_book(id)` in `tests/conftest.py` skips with
"`<id>`'s data isn't here (`<root>`)" when the book's root doesn't exist. That covers no
grabar-books clone, a sparse checkout without the book, a book being prepared without the
private clone, and a research root not made yet. `GRABAR_REQUIRE_BOOKS=1` turns those
skips into failures, for the run before a data PR (MR-9). The code repo has no CI, so that
local run is the one that sees every book.

## Order of work

Steps 1–3 were built under option C and hold under D; step 4 is replaced by D1–D6.

1. **The registry and `books.root()`, Տօնացոյց only.** Its data root is this repo, so no
   file moves. The test that matters: the full suite and `test_verified_lines_reproduce`
   pass unchanged.
   - **Built** (2026-12-22). `books/` (stdlib only) holds the registry and its reader.
     It isn't `grabar_shared/books.py`: the engine venvs import the checkout through
     `PYTHONPATH`, and there `grabar_shared` is an empty namespace folder. A book is
     chosen with `GRABAR_BOOK`; the `--book` flag isn't built.
   - **What changed:** the modules the book pipeline runs take their data root from the
     chosen book. (The pipeline's script, `experiments/chashots_pilot/run_book.sh`, is on
     PR #155.) They are:
     - `dev/kraken_segment.py` and `dev/kraken_review/storage.py`, whose renders now sit
       under the book root;
     - `dev/lineseg_survey/common.py`;
     - `dev/line_review/layout.py`, `storage.py` and `transcribe.py`;
     - `dev/ocr_eval/common.py`;
     - `experiments/drop_caps/run.py` and `sweep.py`.
   - **From `CODE_ROOT`:** code-side paths:
     - tessdata and `ml_vision/scripts` (`run_hyocr`, `run_tesseract`, `run_trocr`);
     - `.env`;
     - the git commit an output records;
     - the sibling `armenian-lectionary` (`sections.py`).
   - **Answers:** another book's are in `books/<id>/` of the private checkout,
     `GRABAR_OCR_PRIVATE` naming another checkout of it. The registry has only an id, a
     title and a root. A book's other facts come with the step that reads them.
   - **Two guards, from what stopped the Ճաշոց run:**
     - The drop-cap sweep reads `kinds.txt` for the Տօնացոյց only. This is a book-id branch
       in generic code; step 2's drop-cap-kinds hook replaces it.
     - The sweep skips its closing engine comparison when a book has no committed
       readings.
   - **Left on the Տօնացոյց,** each with its own path anchors. No new book runs through
     them:
     - `pipeline/`, `data_prep/`, `ml_vision/scripts/` and `labeling_ui/`, which made the
       first corpus;
     - `experiments/drop_caps/gemini_capitals.py`, `experiments/v4_json/` and
       `experiments/gemini_budget_sweep.py`;
     - `labeler_app`'s checkout anchors (`cli.REPO`, `accuracy.REPO`, `config.AUDIT_PLANS`,
       `config.TEXTS`), whose books come with `second_book.md`.
   - **`tests/test_books.py`:**
     - imports every pipeline module under a moved root, with only the engine libraries
       stubbed, and checks each derived path;
     - checks that no code path is built from a book root.
   - **Before step 3 moves answers** into `books/<id>/`, the subagent guard
     (`.claude/hooks/subagent_guard.py`) must also refuse `books/*/audit/`. Done
     2026-12-22: each book's `audit/` is refused like the root's, by path whether it
     exists yet or not, by name in a command (quoted or not) or a Glob with a wildcard
     book id, and through copies or recursive searches of `books/` or a book's folder;
     the book's other answers stay readable.
2. **The hooks.** The Տօնացոյց's specifics move into `books/tonatsoyts.py`, again with no
   output changing.
   - **Built** (2026-12-22), for what the book pipeline asks under any book. Each
     `books/<id>.py` defines the same rules (`books.RULES`), and `books.rules()` returns
     the chosen book's. It refuses a module that lacks one; there are no silent defaults.
     The rules:
     - `printed_page(pdf)`: the number the page prints;
     - `EXCLUDED_PAGES`: the pages the OCR leaves out;
     - `DROP_CAP_KINDS`: the drop-cap sweep's hand-sorted file, or None;
     - `corrector_prompts(base)`: the corrector's prompts for this book alone (step 3);
     - `PRACTICE_PAGES`: the pages whose practice keys are typed blank (the transcribe
       page's `practice` task);
     - `volume(pdf)`: the volume or part a page is in, which names the transcribe page's
       body strata (the Տօնացոյց's `vol1`/`vol2`, as its test set stores them; the
       Ճաշոց's `part1`/`part2`).
   - **What they replace:** `storage.PRINTED_OFFSET`, both `EXCLUDED_PAGES = {641}`, and
     step 1's book-id branch in the sweep. A test refuses a book-id branch anywhere in
     `dev/` or `experiments/`.
   - **The Ճաշոց's pagination,** read from its running headers (PDF 8, 9, 13, 101,
     428–431, 500 and 824; the review checked 150, 250, 350, 423, 424, 550, 650, 750
     and 823):
     - part 1 is PDF 7–424, printed 1–418 (PDF − 6);
     - PDF 425–426 are blank;
     - part 2 is PDF 427–824, printed 1–398 (PDF − 426).

     The book-wide run's layout recorded PDF − 4 (p.824 as 820). Step 3 rewrites those
     values when it moves the layout into `grabar-chashots`, and as part of that checks
     `page_number.detect`'s thresholds (set on Տօնացոյց renders about 2,190 px wide) on the
     Ճաշոց's 2,546 px renders. Done in step 3: the detector missed 80 numbered pages,
     whose lines were minted again (below).
   - **Left as Տօնացոյց modules** that no other book runs:
     - Vol I/II sections (`sections.py`, `section_heads.py`);
     - the Paschal table's text (`paschal_table.py`);
     - the routing rules' tones and weekdays (`routing.py`).

     Each becomes a rule when a second book needs its own version. Until then the review
     app's Vol I marks (`storage.VOL_I_PAGES`, pp.453–551) also apply to any book's pages
     with those numbers.
   - **`DROP_CAP_KINDS`** points at `experiments/drop_caps/kinds.txt` in the code repo:
     hand-made line ids. It moves with the Տօնացոյց's data at step 4.
3. **`grabar-chashots` (private).**
   - The book-wide run's layout moves from the copied root into it (one layout per book,
     below).
   - Its answers go to `grabar-ocr-private/books/chashots/`.
   - `setup_root.py` and the root copies are retired. From then on every fix on `main`
     reaches both books.
   - **Data done** (2026-12-22):
     - `grabar-chashots` is the Ճաշոց's root: the `paddle-filled` baseline (818 pages,
       hash-pinned), its reviews, the layout and the draft are committed; renders, page
       PDFs, crops and `runs/` stay local.
     - One layout per book (maintainer): the book-wide run's. The pilot's layout stays in
       its experiment root, unmoved.
     - The layout was re-derived with `GRABAR_BOOK=chashots`, every review started fresh
       and accepted unchanged: `experiments/chashots_pilot/accept_layout.py` (PR #155), run
       with this PR's code (the fixed detector reproduces it). `grabar-chashots` 806ac5b
       holds the baseline, 662c064 the re-derived layout and draft:
       - each page's number is now its pagination's;
       - 80 pages whose running header the page-number detector missed now mark it (79
         Paddle boxes 381–449 px wide, against 380; p.139 59 px high, against 60). Its
         limits for Paddle boxes, which are also checked by their reading, are widened;
         kraken fills keep theirs. No Տօնացոյց page's detection changes. The 80 pages'
         lines were minted again from 001 (maintainer: nothing cites a Ճաշոց id yet);
       - 738 pages are unchanged but for the number's value;
       - on 8 of the 80, one more line's polygon moved by about 1 px² or less (the unclip
         step rounds differently without the header line), so it has a new region with no
         reading yet.
     - The pilot's answers are in `grabar-ocr-private/books/chashots/` (04a07e0 as typed,
       f5679e7 moved, c1746fe rewritten through the tools). 143 answers (141 typed, 2 bad
       crops) keep their regions. 2 typed lines sit on boxes the book run drew a few px²
       differently; they are set aside in `stale/`, with their picks moved to the book's
       line, to be retyped.
       The repair tool isn't used across two layouts: it follows a line by its id, and the
       same id can name a different line in another layout.
   - **What `setup_root.py` did besides copying the code** now has a home on `main`:
     - **a book's corrector prompts** are a rule, `corrector_prompts` in `books/<id>.py`
       (maintainer, 2026-12-22). `correct.py` adds the chosen book's to its own and
       refuses one that redefines a shared version. The Ճաշոց's `jv3`–`jv5` moved there
       byte for byte: a test pins the sha256 its run sent, so the run's settings still
       match. The Տօնացոյց's prompts (v2–v5, `v4-all`, `image-only`) stay `correct.py`'s
       own, as its data stays in this repo until step 4;
     - **cutting the PDF into pages:** `data_prep/cut_book_pages.py` writes
       `data/pages/<N>.pdf` under the chosen book's root.
   - **Retired** (PR #155): `setup_root.py` and its prompts patch are gone, and the pilot's
     scripts run from a checkout with `GRABAR_BOOK=chashots` (a worktree links in the main
     checkout's gitignored `ml_vision/tessdata` and `.env`, as the copy used to). It
     brings to `main` the tools the Ճաշոց's committed layout and draft were made with:
     `accept_layout.py`, and `make_draft.py`, whose copy in `grabar-chashots` a commit there
     removes once #155 merges. `run_book.sh` refuses a root that already has its baseline.
4. **Superseded (2026-12-25): the Տօնացոյց's own data repo, `grabar-tonatsoyts`.** Under
   D it would be a folder in grabar-books, and it stays in the code repo for now
   (decision 6; D6).

Steps 1–3 are the "data-root refactor" `second_book.md` waits on. Step 1 is the largest,
but mechanical. Step 2 needs care in `page_number.py`, `sections.py`, `ensemble.py`, the
drop-cap sweep and the routing rules.

### Three repos (option D): not started

Each step is a PR unless it says otherwise. **D1 is the one that matters:** nothing goes to
grabar-books before its check does.

- **D1. The guard and the copy (code PR, grabar-ocr).**
  - `books/public_check.py`, rules 1–7 ("The guard"), and the registry checks in
    `tests/test_books.py`;
  - `books/publish.py <id>`: copies the tracked files of a book's root into
    `books/<id>/` of a grabar-books checkout, writes its `BOOK.toml` and `LICENSE`, runs
    the check, and stops. A dry run by default; it never commits or pushes;
  - `needs_book(id)` and `GRABAR_REQUIRE_BOOKS` (MR-9), with the Ճաշոց test's skip moved
    to it;
  - the subagent guard's grabar-books lines.

  Done when a test for each rule refuses a scratch checkout built to break it, the check
  passes on a scratch copy of the Ճաշոց's tracked files, and the suite passes unchanged.
- **D2. The repo (the maintainer; no PR).** grabar-books, public (MR-1), with one commit:
  `LICENSE` (the CC BY-NC 4.0 legal code), `README.md`, `.gitignore` and
  `.githooks/pre-push`, and no book. Its history starts fresh (MR-3).
- **D3. The Ճաշոց published (MR-2).** Two PRs, in this order:
  1. a grabar-books data PR: `books/publish.py chashots` from `grabar-chashots`' head,
     its README rewritten without the private notice. The body names that commit and the
     code SHA. The master pushes it, through the hook;
  2. a grabar-ocr code PR once that merges: the registry's root becomes
     `../grabar-books/books/chashots`, and the labeler's Ճաշոց export moves from the
     private repo to the book's root. A deploy carries the registry, as for any change.

  `grabar-chashots` is then archived on GitHub, private, its history untouched.
- **D4. Preparing a book privately (code PR, and a private-repo PR), when the next book
  needs it.** Roots under `books/<id>/release/` (MR-5), the `preparing` status (MR-6), and
  the private repo's `.gitignore` for renders and runs under them. No book needs it today.
- **D5. Research outputs in GCS (MR-4),** only if wanted.
- **D6. Later: the Տօնացոյց to `grabar-books/books/tonatsoyts/`** (decision 6), when there
  is a reason, such as code-only clones or CI. Its hash-pinned files move byte for byte,
  and `baseline_sha256.json` and the reproduce tests follow the root. Its history stays in
  grabar-ocr, public already.

AGENTS.md ("Repository Layout", "Data storage") names the three repos once D3 lands: the
orchestrator's status PR after D3.

## Open decisions

- **MR-1. The public repo's name.** a) `grabar-books`; b) `grabar-ocr-books`, which sorts
  beside the other two. Recommend a): it holds the books' text for readers and for
  `armenian-lectionary`, not OCR machinery.
- **MR-2. When the Ճաշոց goes public, and by which route.** Decision 7 has it wait in
  `grabar-ocr-private/books/chashots/` while it is prepared. Its readiness, as
  `second_book.md` set it, was step 4 done (maintainer, 2026-12-23), and step 4 is done:
  the book was loaded on live on 2026-12-24, and the registry has it `live` and its
  licence `cleared`. a) Publish it straight
  from `grabar-chashots` at D3, right after D1–D2, skipping the private stop;
  b) move it to the private repo first, then publish when the maintainer rules. Recommend
  a): its private stop would guard nothing, since the book is ready now. Its private history
  stays private in the archived `grabar-chashots`, as decision 1 asks.
- **MR-3. Whether grabar-books' history starts fresh.** a) Fresh: each book arrives in its
  one copy commit; b) seeded from `grabar-chashots`' history. Recommend a): that history
  has the private notice and pre-ruling states, and decision 1 keeps private history
  private.
- **MR-4. GCS for research roots.** a) Not now: a research run that is free can be run
  again; b) yes, for paid outputs that must last, under `<id>/` in
  `gs://grabar-ocr-outputs`, the manifest in `grabar-ocr-private/books/<id>/` (a research
  book has no public home, and the Ժամագիրք's licence is pending). Recommend a) until a
  research book's paid run needs keeping, then b).
- **MR-5. Where a book's data sits while it is prepared.** a) In
  `grabar-ocr-private/books/<id>/release/`, a folder holding only what will be published;
  b) in `books/<id>/` itself, beside `transcriptions/` and `audit/`. Recommend a): the
  publish copies one folder whole, and a tool searching the book's root never reaches the
  audit seed.
- **MR-6. A registry status for a book being prepared.** Decision 4 ties `research` to no
  git home, and `loaded` means the labeler has its pages. a) Add `preparing`: a private
  root, the pipeline only, served to no one, as `research` is; b) a book goes straight from
  `research` to `loaded` before it gets a git home. Recommend a): it names the stage the
  guard refuses, and the labeler treats it as it treats `research`.
- **MR-7. The guard's rule,** rules 1–7 as written ("The guard"). It is a gate condition,
  so it is the maintainer's. Recommend: as written, with "ready" meaning a cleared licence
  and `loaded` or `live`.
- **MR-8. A GitHub Action in grabar-books as a backstop.** a) Yes, free on a public repo,
  catching a clone without the hook (after the push); b) no, the hook alone. Recommend
  a), since it costs nothing and reports what the hook missed.
- **MR-9. `GRABAR_REQUIRE_BOOKS`,** a new environment switch that fails, not skips, the
  tests of a book that isn't there. Recommend yes: with no CI, a data PR needs one run
  that is known to have seen every book.

## Considered and not chosen

- **C, one data repo per book** (decided 2026-12-21, superseded 2026-12-25): with no book
  private for good and one licence for all, a repo per book is overhead for dozens of
  books ("Options").
- **One data repo for every book** was set aside under C because it would put a private
  book beside public ones. Decisions 1 and 2 answer that: a book is private only while it
  is prepared, and that happens in the private repo. It is D's `grabar-books`.
- **Git submodules for the book repos:** submodules pin a commit in the code repo, which
  inverts the dependency (data depends on code, not the other way round), and they're
  easy to leave stale. A registry plus a sibling clone, as `grabar-ocr-private` already
  works, is simpler.
- **DVC or Git LFS for book data:** the layout and data are small JSON text that needs
  reviewable diffs. The large outputs already have the GCS manifest (AGENTS.md, "Data
  storage").
