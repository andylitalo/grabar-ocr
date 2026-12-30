# Many books: where the code, the data and the answers live

**Status: option D decided, not scheduled** (maintainer, 2026-12-25): three repos however
many books: `grabar-ocr` for code, `grabar-books` for the public books, and
`grabar-ocr-private`. It supersedes option C, a data repo per book (maintainer,
2026-12-21), whose steps 1–3 are built. Its details, MR-1 to MR-9 and R1, were decided the
same day ("Decisions of 2026-12-25"). This is the foundation `second_book.md` builds on.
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
| human-made layout and data: column boxes, verified lines, regions, sections, the line-seg survey's baseline and reviews | `data/` in this repo | ~29.5 MB | public |
| machine outputs: engine and corrector readings | GCS + `data/ocr_outputs/` manifest; older ones in `data/ocr_predictions/` (37 MB) | 37 MB in git, the rest in GCS | public text |
| answers: typed lines, gold, practice keys, the audit seed | `grabar-ocr-private` | <1 MB | private always, but for the practice keys, public from the first release |
| the deliverable: `corpus/`, the corrections export | this repo | 12 MB | public, CC BY-NC 4.0 |

The Ճաշոց has 818 pages, 4.3 times as many. Its layout and data are 131 MB as committed
(`grabar-chashots` 8c091b1), about what the Տօնացոյց's density predicts (127 MB), before
it has a corpus, and its history grows with every re-verify. Git handles that size fine.
**Size isn't what decides this** ("Clone size", below, for many books).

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

grabar-books/                  # data, public (MR-1)
├── LICENSE  README.md  .gitignore
├── .githooks/pre-push         # runs the guard (below)
├── .github/workflows/         # the same check after a push, a backstop (MR-8)
└── books/<id>/                # one folder per book, ready and cleared
    ├── BOOK.toml              # id, the code commit last written from
    ├── LICENSE                # CC BY-NC 4.0, the same bytes as the top-level one
    ├── data/  corpus/  reports/  outputs.jsonl   # the layout today's tools write under a root
    └── README.md

grabar-ocr-private/            # private always
├── transcriptions/  audit/  … # the Տօնացոյց's answers, at the root
└── books/<id>/                # every other book's: exists today for the Ճաշոց
    ├── transcriptions/  audit/  …                 # its answers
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
7. **The Ճաշոց goes straight from `grabar-chashots` to `grabar-books`** at D3, after D1
   and D2, and `grabar-chashots` is then archived, private (MR-2). This replaced the
   first answer, a stop in `grabar-ocr-private/books/chashots/` while it was prepared:
   the book was ready already.

### Where each book's root is

The registry's `root`, relative to the code checkout (so a worktree beside it finds the
same siblings):

| a book that is | its `root` | today |
|---|---|---|
| the Տօնացոյց (decision 6) | `.` | `tonatsoyts` |
| public | `../grabar-books/books/<id>` | the Ճաշոց, from D3 (MR-2) |
| being prepared, private | `../grabar-ocr-private/books/<id>/release` (MR-5) | none; the Ճաշոց is at `../grabar-chashots` until D3 |
| research | `runs/<name>/root`, gitignored | `zhamagirk`, `runs/zhamagirk_survey/root` |

Where the root is says whether a book's data may be public (MR-6): only a root in
grabar-books is. `GRABAR_BOOK_ROOT` still points the chosen book anywhere else on one
machine; the guard reads the registry, never that variable. Answers stay where they are,
whatever the book's root: the Տօնացոյց's at the private checkout's root, every other
book's in its `books/<id>/`.

- **The registry** (`books/books.toml`) holds, for each book: `title`, `title_en`,
  `description`, `prefix`, `root`, `layout`, `status`, `language`, `script`, `pages`,
  `edition`, `scan`, `licence`, and optionally `parts`, `published` and `keywords`
  (`book_catalogue.md`, "What a registry entry says"). Other facts, such as the PDF's
  sha256, are added when a step first reads them.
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
- **Answers:** one private repo, a folder per book (the Տօնացոյց's at its root). Answers
  never become public, with one exception: practice keys are public from the first
  release, as their page's final text (Phase 12, maintainer, 2026-12-07). So splitting
  answers by book gains nothing. `tr.transcriptions_dir()` takes the book.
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

A push to `grabar-books` publishes: every branch there is public, and GitHub shows a
pushed one at once, before any review. So the check runs before the push, and the
registry is its one source.

**The rule** (MR-7). `python -m books.public_check` exits non-zero, naming each failure.
It checks a tree: a staged copy, for `publish.py`; for the hook and the Action, every
commit in each pushed ref's range, each commit's tree as committed. So a gitignored file,
never committed, is never read, and a file added then deleted inside the range is still
caught. Each commit's message, and each pushed annotated tag's, gets rule 5's and rule 8's
content checks, and a pushed ref that isn't a commit or a tag of one is refused (maintainer, 2026-12-25).
The hook and `publish.py` refuse to run when `grabar-ocr-private` isn't cloned beside them,
whole (not sparse), with no uncommitted change outside its `audit/` folders (maintainer, 2026-12-25). The hook also
refuses when the code checkout's `books/` isn't `origin/main`'s, committed and unchanged.
The Action has no private clone, and no deploy key gives it one: it runs in
its own stated mode, `--no-private`, which skips rule 7 and runs rules 1–6 and 8. Rule 5's
content checks still catch a seed or a private export there. A tree fails when:

1. its top level holds anything but `LICENSE`, `README.md`, `.gitignore`,
   `.gitattributes`, `.githooks/`, `.github/` (MR-8's Action) and `books/`;
2. `books/<id>/` names a book the registry doesn't have;
3. that book's registry `root` isn't `../grabar-books/books/<id>` (MR-6), its
   `licence.state` isn't `cleared`, its `licence.terms` isn't `CC BY-NC 4.0`, or its
   `status` is `research`;
4. the folder lacks a `BOOK.toml` whose `id` is `<id>`, or a `LICENSE` with the top-level
   one's bytes;
5. a file is an answer, by its place or by its content:
   - a folder named `transcriptions`, `stale`, `context_test` or `labeler` anywhere, or
     `books/<id>/audit/` (the seed's place in the private repo; `data/audit/`, the audit
     plan, public for the Տօնացոյց today, is allowed);
   - a file named as one of the private export's (`export.PRIVATE_FILES`: `gold.jsonl`,
     `plants.jsonl`, `practice_keys.jsonl`, `contributors.json`, …);
   - a JSON or JSONL header whose `format` is the private export's
     (`export.PRIVATE_FORMAT`), the audit seed's (`grabar_shared.audit.SEED_FORMAT`, which
     `bookwide` writes) or a labeler snapshot's (`"grabar-ocr snapshot"`,
     `labeler/snapshot.py`, which carries the practice keys). A file is read for its
     header whatever its extension, a BOM stripped: the document, or its first element if
     it is an array, else its first line that parses (maintainer, 2026-12-25);
6. a file is an image, a PDF or binary (`.png .jpg .jpeg .tif .tiff .webp .pdf .gz .zip
   .npy .pt`, or bytes that aren't UTF-8), a symlink or a submodule (maintainer, 2026-12-25), or over 10 MB
   (decision 5; the largest committed data file of either book is 3.4 MB);
7. a file has the bytes of any non-empty file in the private clone outside its `audit/`
   folders (those are hashed by no one and never opened): an answer copied under another
   name. It is matched by sha256 on disk, and by blob id against every blob the private
   history holds (`git rev-list --objects --all`, which reads no blob) (maintainer, 2026-12-25). Empty files are
   skipped (the private repo tracks an empty `.lock`), and so is the publishing book's own
   `release/`, which is what is being published;
8. the book has no final release, or the file is in no book's folder (`.github/`,
   `.githooks/`, the top-level README), and the file would show line groups or engines'
   readings (R1):
   - a JSON or JSONL file in the groups' format (`"grabar-ocr gemini-engine groups"`,
     `dev/ocr_eval/gemini_engine.py`; the Ճաշոց's `data/freezes/`), with a
     `labeler-seed` header (a bundle, `labeler/bundle.py`), or an outputs page (`"grabar-ocr
     outputs page"`, `dev/ocr_eval/outputs.py`: one engine's readings of a page);
   - a predictions file, `{"engine": …, "lines": {region: text}}` (`dev/ocr_eval/common.py`;
     the Տօնացոյց's `data/ocr_predictions/`);
   - any JSON or JSONL record with a per-line `group` key (`seeding_report.jsonl`
     included);
   - a reading beside a line's box: in a JSON or JSONL record, at any depth, an object
     with a `boundary`, `baseline`, `bbox` or `polygon` key and, in it or under it, a
     non-empty string under a key `text` (case aside, escaped or not), whatever the file's
     name or shape (the `paddle-filled` baseline's pages, whose `text` is hyocr-paddle's
     reading; maintainer, 2026-12-27, D3-5 below). Every UTF-8 file is parsed for it, as
     JSON or line by line as JSONL; a TSV, plain text or JSON that doesn't parse is beyond
     a content check (rule 6 refuses what isn't UTF-8 or is over 10 MB);
   - a file holding the draft's flag mark `⚑`, or its engines' line (`↳ tess: …`).

   **A final release is read from the labeler's
   release kind,** which exists already: `export.py --final` records a `release` of kind
   `final`, and each page file of the public export carries it in its header
   (`release.kind`). A book has one when its folder's tree holds its public export,
   `data/corrections/<layout>/`, with that kind. The registry has no release field, and
   this rule adds none.

   A commit's or a tag's message belongs to no book, so a `⚑` or an engines' line
   (`↳ x:`) in one is refused even after a final release. This fails safe (maintainer, 2026-12-25), so
   D3's commit that adds the groups and the flags leaves those glyphs out of its message.

Rules 2 and 3 read only the registry; 1 and 4–8 read the tree. The hook reads rule 3's
registry from the code repo's `origin/main` (`git show origin/main:books/books.toml`), not
from a working tree, so an uncommitted edit to a root can't pass rule 3.

Beside it, `tests/test_books.py` checks the registry with no clone needed: a root under
`../grabar-books/` has a cleared licence and isn't `research`; a `research` root is under
`runs/` (decision 4); a root under `../grabar-ocr-private/` is a book's `release/` (MR-5).
Until D3, the Ճաշոց's `../grabar-chashots` is allowed as a transitional root, the one root
of its kind.

It runs in four places:

- **`.githooks/pre-push` in grabar-books, the gate,** part of MR-7. Each clone sets
  `core.hooksPath`. It runs the check from the sibling `../grabar-ocr` on every commit
  being pushed, and refuses the push when the code checkout or the private clone isn't
  there;
- **`books/publish.py`,** the copy into the public repo. It checks rules 2 and 3 first,
  before it copies anything. Then it copies the book into a staged scratch copy, leaving
  out what rule 8 refuses, runs the tree rules on it, and writes into the grabar-books
  checkout only if they pass;
- the code repo's suite, on a sibling `grabar-books` when there is one;
- a GitHub Action in grabar-books, as a backstop for a clone without the hook (MR-8), in
  `--no-private` mode. It runs after the push, so it can't be the gate.

Only the maintainer pushes to grabar-books. The subagent guard
(`.claude/hooks/subagent_guard.py`) refuses a worker's push to any grabar-books ref, any
`git push --no-verify`, and writes to grabar-books' main checkout.

### Clone size

Like for like, from the committed trees (`git ls-files` sizes) and `grabar-chashots` at
8c091b1:

- the Տօնացոյց, 191 pages: about 29.5 MB of layout and data, the line-seg survey
  included, plus a 12.1 MB corpus: about 0.22 MB a page;
- the Ճաշոց, 818 pages: 131 MB checked out before it has a corpus (the `paddle-filled`
  baseline and its reviews 70 MB, verified lines 36 MB, regions 16 MB, the draft 7 MB) and
  22 MB of packed history: about 0.16 MB a page checked out and 27 KB a page packed.

So a 500-page book with its corpus is about 110 MB checked out, and about 14 MB packed at
the Ճաշոց's rate. Thirty of them come to about 3.3 GB checked out and about 0.4 GB packed,
growing with each re-verify and corpus. GitHub's guidance is about the repository, the
packed size: ideally under 1 GB, under 5 GB strongly recommended. Thirty books start well
inside it, but the checkout is too much to clone for one book. The remedy is a partial,
sparse clone:

```sh
git clone --filter=blob:none --sparse <grabar-books url> grabar-books
git -C grabar-books sparse-checkout set books/chashots
```

Other books' files are never fetched, and their tests skip (below). Only a format change
across every book needs a full checkout. If the packed repo nears 5 GB, splitting it by
group of books is the exit: nothing depends on one repo beyond the registry's roots.

### Research books, images and runs

- **A research book** (decision 4) has a scratch root under `runs/`. Nothing of it is
  committed but its experiment's folder in the code repo (the Ժամագիրք's survey,
  `experiments/zhamagirk_class_survey/`). Its outputs don't go to GCS for now (MR-4).
- **Page images, renders, crops and `runs/`** (decision 5) stay out of every repo.
  Renders and crops are remade from the PDF (`data_prep/cut_book_pages.py`). Engine
  outputs are in `gs://grabar-ocr-outputs` under `<id>/`, with their manifest in the
  book's folder. The labeler's page images are in its own bucket with no manifest:
  `deploy.py images` uploads a bundle's images create-only and checks their md5s against
  the bucket. A manifest per book for page images, crops and kept runs, and a home for the
  PDF, are D7. Both buckets are private; the manifests are public text. grabar-books'
  `.gitignore` carries `grabar-chashots`' patterns under `books/*/`, and rule 6 refuses
  what slips past it.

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
skips into failures for every book but a `research` one, whose scratch root may never
have been made, for the run before a data PR (MR-9). The code repo has no CI, so that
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

### Three repos (option D): D1–D3 done

D1 merged 2026-12-26 (#211, 88b6c4b; its follow-up #212, ceec24f). D2 done 2026-12-27:
`github.com/andylitalo/grabar-books`, public, its first commit 7df19a8, with a ruleset on
`main` refusing force pushes and deletion. D3 done 2026-12-28: #213 (80d36ca), then
grabar-books 65b2d6f (the `.gitignore` line) and bd27266 (the Ճաշոց, 3,280 files, 816 left
out), pushed through the hook, the Action passing; `grabar-chashots` archived. D4's first
bullet, the `release/` roots in `tests/test_books.py`, came with D1. Next: D4 when a book
needs it; D5 not now; D6 and D7 later.

Each step is a PR unless it says otherwise. **D1 is the one that matters:** nothing goes to
grabar-books before its check does.

- **D1. The guard and the copy (code PR, grabar-ocr).**
  - `books/public_check.py`, rules 1–8 ("The guard"), and the registry checks in
    `tests/test_books.py`;
  - `books/publish.py <id>`: checks the registry rules (2 and 3), copies the tracked
    files of a book's root into a staged copy with its `BOOK.toml` and `LICENSE`, leaving
    out what rule 8 refuses, runs the tree rules on it, and only then writes `books/<id>/`
    into a grabar-books checkout. A dry run by default; it never commits or pushes;
  - `needs_book(id)` and `GRABAR_REQUIRE_BOOKS` (MR-9), with the Ճաշոց test's skip moved
    to it;
  - the subagent guard's grabar-books lines: no worker push to any of its refs, no
    `--no-verify`.

  Done when a test for each rule refuses a scratch checkout built to break it, the check
  passes on a scratch copy of the Ճաշոց's tracked files, and the suite passes unchanged.

  **Built** (2026-12-25, #211, merged 2026-12-26 as 88b6c4b):
  - `books/public_check.py` checks a staged directory, `--range` or `--pre-push`;
    `--no-private` is the Action's mode. `books/pre-push` is the hook D2 copies to
    `.githooks/pre-push`.
  - `books/publish.py` writes `BOOK.toml` as `id` and `code_commit`.
  - `@pytest.mark.needs_book(id)` is a marker in `tests/conftest.py`.
  - The subagent guard refuses a worker's push to grabar-books, `git push --no-verify` and
    `core.hooksPath`. A push's target comes from `cd`, `-C`, `--git-dir` and `GIT_DIR`, and
    is judged by the target repo's folder and remotes. The follow-up (GUARD-FOLLOWUP, built
    2026-12-26) adds file-tool writes (Edit, Write, MultiEdit, NotebookEdit) into a
    grabar-books repo, judged the same way through symlinks and `..`, and a
    `books.publish --write` whose `--to` isn't a `mktemp -d` folder in the system temp dir or
    the session scratchpad. Bash text naming grabar-books' `.git/` or `.githooks/`, and a
    `git config` write in it, are refused as a tripwire on its gate. It also closes #211's
    review bypasses: a leading `(` or `{`, `pushd`, `sh -c` and `eval` (checked as commands
    of their own), and git aliases, inline `-c alias.<sub>=…` and configured ones. Three
    alias forms are refused outright: an inline shell alias, an alias set by
    `--config-env`, and one set through `GIT_CONFIG_*`. A push that changes its URL by
    `-c`, or follows a `git remote add`/`set-url` to a grabar-books URL in the same
    command, is refused. So is a push with a `$(…)`, backtick or `$VAR` among its
    arguments, which fails closed on `git push origin "$BRANCH"` and `git push -u origin
    "$(git branch --show-current)"`: push `HEAD` (`git push -u origin HEAD`) or a branch
    name typed out. `git config --edit` is refused. Bash is read twice, and refused if
    either reading refuses: the 88b6c4b checks run unchanged on their own split, and a
    second reading (outside quotes, comments and `$'…'` read, a lone `&`, heredoc bodies
    checked as commands) only adds refusals, so nothing 88b6c4b refused passes. That
    includes any git command naming `core.hooksPath` (a commit message, `git grep`, `git
    log -S` too), refused as before: commit messages and PR bodies that mention it, or
    heredoc ones that read like a command, go through `-F` and `--body-file`. Known gaps:
    `core.hooksPath` through `include.path` or a `GIT_CONFIG_GLOBAL` file; a pager or
    editor, which runs any command (`-c core.pager=…`, `GIT_EDITOR`); Bash writes into a
    grabar-books checkout (`cp`, `>`) outside its `.git/` and `.githooks/`, which the
    pre-push hook gates; `cd -`, `cd $VAR`, the `env -i`/`nice`/`xargs`/`timeout`
    wrappers, and a symlink made in the same command as a `books.publish --to`.
  - **On the Ճաշոց** (`grabar-chashots` 8c091b1): its 4,094 tracked files go to a scratch
    grabar-books, its root moved there as D3 will. The copy passes with the private
    clone. Rule 8 leaves out 816 files: 814 draft pages (a `⚑` and the engines' line on
    each), `data/freezes/`, and its `README.md`, which describes `⚑`. So D3's rewrite of
    the README and the draft is needed, or both stay out.
- **D2. The repo (the maintainer; no PR).** grabar-books, public (MR-1), with one commit:
  `LICENSE` (the CC BY-NC 4.0 legal code), `README.md`, `.gitignore`, `.gitattributes`,
  `.githooks/pre-push` and the Action under `.github/` (MR-8), and no book. Its history
  starts fresh, one copy commit per book (MR-3).
- **D3. The Ճաշոց published, straight from `grabar-chashots` (MR-2).** In this order:
  1. a grabar-ocr code PR, which is the decision to publish, since rule 3 reads the root
     (MR-6; this order decided by the maintainer, 2026-12-25):
     - the registry's root becomes `../grabar-books/books/chashots`, and the transitional
       root is dropped from `tests/test_books.py`;
     - the labeler's Ճաշոց export moves from the private repo to the book's root;
     - `cli.published_line_ids` also scans the book's folder in grabar-books, so an answer
       published there stops being gold;
     - `experiments/chashots_pilot/make_draft.py` writes the draft without its flags
       (R1): no `⚑`, and no engines' line under a flagged line, which would show the same
       groups.

     From its merge until step 2 lands, the Ճաշոց's tests skip and its tools need
     `GRABAR_BOOK_ROOT=../grabar-chashots`. That window is closed in one sitting: merge
     this PR, then run `publish.py` and the push straight away, with no `export` in
     between. A deploy carries the registry, as for any change.

     **Built** (2026-12-27, #213, merged 2026-12-28 as 80d36ca):
     - the Ճաշոց's root is `../grabar-books/books/chashots`, and `../grabar-chashots` is no
       kind of root in `tests/test_books.py`;
     - `published_line_ids` reads a book's folder in grabar-books (`cli.public_folder`), all
       of it but `data/`, `draft/`, `corpus/` and the local `runs/` and `dev/`
       (`cli.NOT_ANSWERS`: each prints every line's id beside its box or its machine or
       reviewed text, as the Տօնացոյց's `data/` and `corpus/` aren't read). `load-gold`
       refuses when that folder isn't there, since what it publishes can't be told;
     - `export`'s Ճաշոց public export goes in its root (`data/corrections/chashots-2026/`),
       and `cli.check_export_paths` refuses any book's private export or credits list
       anywhere in grabar-books (beside the checkout, or beside the main checkout of a
       nested worktree);
     - `make_draft.py` writes no `⚑` and no engines' line by default, and no engine's
       reading at all: a line whose corrector answer fell back to an engine's reading
       prints `_(no machine reading)_` in place of its text (maintainer, 2026-12-27, P-2
       b), as each of the 8 lines no engine read yet prints `_(not read yet: …)_`; every
       other line's text is unchanged. `--groups` writes the grouped draft, for the final
       release, the fallback lines flagged with their text;
     - rule 8 refuses a reading beside a line's box, in any shape (D3-5, below).

     **Follow-up F9** (2026-12-29, #216): JSON nested past `MAX_DEPTH` (100 levels; the
     deepest committed file is 5 in grabar-books, 7 in grabar-ocr), which stopped the check
     with a `RecursionError`, is refused by name under rule 6, so no reading hides below it.
     So is JSON Python reads only in part (F10): an integer over its digit limit, or an
     object with a duplicate key, whose earlier value `json` would drop.

     **Decided** (maintainer, 2026-12-27, after #213's review; all as recommended):
     - *D3-1.* Gold reads the book's folder but for `NOT_ANSWERS`, as built.
     - *D3-2.* The three fail-safe changes stay: `load-gold` refuses without the folder,
       the draft shows no groups unless `--groups`, and `check_export_paths`.
     - *D3-3.* The run's gitignored inputs (`runs/`, `data/pages/`, `dev/`, the other
       segmenters, 2.7 GB) stay in `../grabar-chashots`. Its two costs: the context test's
       paid run stays blocked until D7, since it refuses `GRABAR_BOOK_ROOT` and the
       registered root lacks its inputs; and every tool that reads those inputs (the
       predictions for `make_draft.py`, the bundle and renders for `seed/build.py` and
       `check_loaded.py`, the review app's renders) runs with
       `GRABAR_BOOK_ROOT=../grabar-chashots`, so the archived repo's local clone is kept.
       They stay put because `runs/` holds the seed bundles, which carry the groups, and
       the context test's `context_test/`. The hazard with it: the archive's layout goes
       stale. Layout edits go only to the book's folder in grabar-books; before a tool runs
       with `GRABAR_BOOK_ROOT=../grabar-chashots`, the archive's `data/verified_lines/` is
       checked equal to grabar-books'; and the review app is never run against the archive.
     - *D3-4.* The groups file (`data/freezes/`) stays only in the archived
       `grabar-chashots` until the final release.
     - *D3-5.* The `paddle-filled` baseline's pages carry each line's hyocr-paddle reading
       (`text`; of the 70,125 read lines drawn from one baseline line with a
       reading, 49,255 equal `paddle-calfa-tiny`'s): with the
       draft's Gemini text they recover 48,035 of the 60,430 consensus lines at 96.5%
       precision, which R1 forbids. So rule 8 refuses them, by content, until the final
       release, and `books.publish` leaves them out. Stripping `text` instead would change
       every baseline's bytes, and with them the 818 pins of `baseline_sha256.json`, the
       reviews and `verified_lines`. The cost: before the final release, a clone of
       grabar-books can't re-derive the layout (the review app, `rewrite_verified`, the
       reproduce check, `accept_layout`); the layout itself, the ids, the regions, the
       draft and the labeler's seed don't read the baseline.

     On a scratch clone of `grabar-chashots` 8c091b1, the draft rewritten by `make_draft.py`
     changes 814 of its 818 pages (12,373 lines lose their flag, 12,365 engines' lines go;
     47 fallback lines on 39 pages, all of which printed a text, print
     `_(no machine reading)_`, and every other line of the 818 pages is byte for byte the
     flag-free draft's),
     and `books.publish chashots` (a dry run, the branch's registry), of the root's 4,094
     tracked files, leaves out 817: the 815 baseline pages with readings (818 but the 3
     that have none: pp.426, 620 and 662), `data/freezes/` and the README, which D3.2
     rewrites. Before the draft's rewrite and the new carrier it left out 816.

     In the window, with the root not there yet: `needs_book("chashots")` tests skip;
     the pipeline's tools see an empty book (`layout.pages()` is empty, `make_draft.py`
     refuses) unless `GRABAR_BOOK_ROOT=../grabar-chashots`; `load-gold --book chashots`
     refuses; `export` and `load` refuse, naming the default plan that isn't there (`--plan`
     names it); the context test's paid run refuses, as it refuses `GRABAR_BOOK_ROOT`.
  2. the grabar-books copy commit (MR-3): `books/publish.py chashots` from
     `grabar-chashots`' head. Its README is rewritten without the private notice and
     without its description of `⚑` and of the engines' line, and its draft is
     rewritten without flags. It leaves out `data/freezes/` (R1) until the
     book's final release. The commit message names that head and the code SHA. The
     maintainer pushes it, through the hook. Added by D3-5, the maintainer's too, in this
     order:
     1. a grabar-books `.gitignore` commit adding
        `/books/chashots/data/lineseg_survey/paddle-filled/pages/` after the
        `!/books/*/data/lineseg_survey/paddle-filled/` line: the Ճաշոց's alone, so the
        Տօնացոյց at D6 and later books aren't ignored without anyone deciding it. The
        book's final release removes the line;
     2. `publish.py --write` and the copy commit;
     3. the local copy of those pages from `../grabar-chashots` into the book's folder,
        ignored there, so the layout tools work on this machine. The `.gitignore` line
        comes first: untracked, the pages would fail `publish --write`'s clean-folder
        check on any later publish.

  `grabar-chashots` is then archived on GitHub, private, its history untouched. The line
  groups and the flags join the book's folder with its final release, in a commit of
  their own.

  **Done** (2026-12-28). `grabar-chashots` at f0194f0 (the draft without flags and with the
  47 fallback lines blank, P-2 b; the README rewritten for the public), pushed, then
  archived on GitHub, private. grabar-books 65b2d6f, the `.gitignore` line; bd27266, the
  copy commit: of 4,094 tracked files, 816 left out (the 815 baseline pages with
  readings, `data/freezes/`). The new `.gitignore` line also matched the 3 baseline pages
  with no lines (pp.426, 620, 662), which the copy publishes, so they were added by name
  (`git add -f`); tracked, they stay tracked. The 818 pages are copied locally, ignored.
  The registered root resolves (818 `verified_lines` pages), and the `needs_book` tests
  pass with `GRABAR_REQUIRE_BOOKS=1`. The local `grabar-chashots` clone stays, as the home
  of `runs/` and the freezes file (D3-3 b, D3-4).
- **D4. Preparing a book privately (code PR, and a private-repo PR): what later books use
  while they are prepared.** The Ճաշոց skips it (MR-2); no book needs it today. Nothing in
  the labeler changes: a book can be loaded and labeled from a private root, and its
  export stays private, as the Ճաշոց's did (MR-6). It needs:
  - roots under `../grabar-ocr-private/books/<id>/release` accepted by
    `tests/test_books.py` for any book but a `research` one (MR-5);
  - `books/publish.py` taking a `release/` root as its source; the book is published by
    D3's two steps, its root moved first;
  - a worker's worktree of the private repo sparse, checking out `books/<id>/release`
    only, and the subagent guard's audit patterns (`AUDIT_TEXT`, `subagent_guard.py`
    l.50, which name `grabar-ocr-private` itself) extended to the private repo's worktrees;
  - the private repo's `.gitignore` for renders and runs under `books/*/release/`.
- **D5. Research outputs in GCS: not now (MR-4).** Revisited when a research book's paid
  run needs keeping.
- **D6. Later: the Տօնացոյց to `grabar-books/books/tonatsoyts/`** (decision 6), when there
  is a reason, such as code-only clones or CI. Its hash-pinned files move byte for byte,
  and `baseline_sha256.json` and the reproduce tests follow the root. Its history stays in
  grabar-ocr, public already.
- **D7. A per-book manifest for page images, crops and kept runs (code PR, then a data PR
  per data repo),** as `outputs.jsonl` is for engine outputs, with the objects under
  `<id>/` in GCS. It also says where the book's PDF lives. Proposed, for the maintainer at
  D7: the manifest's fields are path, sha256, size and the code commit that made it; the
  PDF goes in a private bucket under `<id>/`, with its sha256 in the registry. Today the PDF is only on the
  maintainer's machine, named by the registry's `scan.pdf`.

AGENTS.md ("Repository Layout", "Data storage") names the three repos once D3 lands: the
orchestrator's status PR after D3. `second_book.md`'s "Where the Ճաշոց's data lives" still
names a private `grabar-chashots` as the lasting home. The orchestrator's next status PR
fixes it.

## Decisions of 2026-12-25

All decided by the maintainer on 2026-12-25, after the plan was written:

- **MR-1. The public repo is `grabar-books`** (not `grabar-ocr-books`): it holds the books'
  text for readers and for `armenian-lectionary`, not OCR machinery.
- **MR-2. The Ճաշոց goes public straight from `grabar-chashots`, at D3, after D1–D2,** and
  `grabar-chashots` is then archived, private. Its readiness, as `second_book.md` set it,
  was step 4 done (maintainer, 2026-12-23): the book was loaded on live on 2026-12-24, and
  the registry has it `live` with its licence `cleared`. A stop in the private repo would
  guard nothing, and its private history stays private in the archive (decision 1). This
  replaced decision 7's first route.
- **MR-3. grabar-books' history starts fresh,** one copy commit per book, not seeded from
  `grabar-chashots`' history, which has the private notice and pre-ruling states.
- **MR-4. No GCS for research roots, for now:** a free research run can be run again.
  When a research book's paid run needs keeping, the question comes back.
- **MR-5. A book's data sits in `grabar-ocr-private/books/<id>/release/` while it is
  prepared,** a folder holding only what will be published, not beside `transcriptions/`
  and `audit/`. The publish copies one folder whole, and a tool searching the root never
  reaches the audit seed.
- **MR-6. Where a book may be public comes from its root, not its status.** First
  decided as a registry status, `preparing`; **reversed** (maintainer, 2026-12-25, after
  the review): `status` is the labeler's serving axis, and a book can be labeled while its
  data is private, so the two don't line up. A root in grabar-books is public, and any
  other root isn't. A root alone isn't ambiguous, so no registry field is added. Moving the
  root to grabar-books is the code PR that decides a publish, and it comes before the
  copy (D3), with D3's two safeguards: the window closed in one sitting, and the hook
  reading the registry from `origin/main` (that order decided by the maintainer,
  2026-12-25).
- **MR-7. The guard's rule, rules 1–8** ("The guard"), as written and then strengthened by
  the review: answers refused by content as well as by path, every pushed commit checked,
  and `.gitattributes` and `.github/` allowed. The pre-push hook is part of it.
- **R1. The Ճաշոց's line groups wait for its final release** (maintainer, 2026-12-25):
  D3 leaves out `data/freezes/` and the draft's `⚑` flags, and rule 8 refuses, for a book
  with no final release, whatever would show its groups. No engine readings of a book go
  public before its final release either: anyone holding both engines' readings could
  recompute the groups with the public `gemini_engine` code. Before its final release, the
  draft is published without `⚑` and without the engines' line (maintainer, 2026-12-25).
- **MR-8. A GitHub Action in grabar-books as a backstop,** free on a public repo. It
  catches a clone without the hook, after the push.
- **MR-9. `GRABAR_REQUIRE_BOOKS=1`** fails, instead of skipping, the tests of a book that
  isn't there. With no CI, a data PR needs one run known to have seen every book.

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
