# Many books: where the code, the data and the answers live

**Status: option C decided, not scheduled** (maintainer, 2026-12-21): a code repo plus
one data repo per book. This is the
foundation `second_book.md` builds on. grabar-ocr was built for one book, the Տօնացոյց.
This design lets it run any Grabar PDF without copying its code.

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

1. **Each book has its own licence and its own visibility.**
   - The Տօնացոյց is CC BY-NC 4.0, on Calfa's terms. The Ճաշոց's licensing gate passed
     (2026-12-23; second_book.md): its text is in the public domain, and its outputs take
     the same CC BY-NC 4.0 terms. Its data stays private until step 4 of second_book.md is
     done (maintainer, 2026-12-23).
   - A public repo can't hold a private book. Once a commit is pushed to a public repo,
     taking it back means rewriting history, and copies made in the meantime stay out.
2. **Code and data change at different rates and for different reasons.** Code changes in
   many small PRs. A book's data changes when someone reviews it or a run is published.
   Keeping them in one history makes every data PR a code-repo PR, and every clone carries
   every book.
3. **What a book's data needs from the code is already pinned.** The outputs manifest
   records the code commit that wrote each object, and a data PR names the code SHA it was
   rebuilt from. That makes a separate data repo cheap: the link between the two exists
   already.

## Options

| | A. Status quo: copy the code per book | B. One repo, `books/<id>/` folders | **C. Code repo + one data repo per book (recommended)** |
|---|---|---|---|
| code copies | one per book, drifting | none | none |
| a private book | only outside git | impossible in this public repo | its own private repo, made public when cleared |
| licence per book | – | mixed in one repo | one `LICENSE` per data repo |
| a format change | copied by hand | one PR | a code PR with the migration, then a data PR per book (the code/data split we already use) |
| tests that read data | – | always present | skip when the book's repo isn't cloned, as tests on the answers do today |
| clone size | – | every book | code plus the books you work on |

B would be the simple choice if every book were public under one licence. The Ճաշոց
alone rules it out, at least until its gate passes. Moving a book's data out of a public
repo later is the one-way door here. Starting each book in its own repo keeps every
choice open.

## The design (option C)

### Repos

```text
grabar-ocr/                    # code, public, Apache-2.0
├── books/                     # code only, never data
│   ├── __init__.py            # the registry's reader: Book, current(), root(), CODE_ROOT
│   ├── books.toml             # the registry: one entry per book
│   ├── tonatsoyts.py          # its rules: page numbers (PDF − 4), the Paschal table, drop-cap kinds
│   └── chashots.py            # its rules: two paginations
└── dev/ labeler_app/ …        # book-agnostic tools

grabar-tonatsoyts/             # data, public, CC BY-NC 4.0 (stage 4; until then: grabar-ocr itself)
├── BOOK.toml                  # id, the code commit last written from
├── data/  corpus/  reports/   # the layout today's tools write under the repo root
└── LICENSE

grabar-chashots/               # data, PRIVATE until second_book.md's step 4 is done
└── (same layout)

grabar-ocr-private/            # answers for every book, private always
└── books/<id>/transcriptions/ labeler/ audit/

gs://grabar-ocr-outputs/<id>/… # machine outputs; the manifest lives in each data repo
```

- **The registry** (`books/books.toml`) holds each book's id, title and data root. A
  book's other facts are added when a step first reads them: the PDF's sha256, its
  layout id, its id prefix (`ch`; none for the Տօնացոյց), its licence.
- **Choosing a book:** `GRABAR_BOOK=chashots`, or `--book chashots`, finds the data repo
  beside this one (`../grabar-chashots`), or wherever `GRABAR_BOOK_ROOT` points.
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
  `book: tonatsoyts`.
- **The labeler** reads each book's bundle from that book's repo, and exports into it
  (`corrections/<layout>/`). Its database is shared, keyed by book (`second_book.md`).
- **Line ids are unique across books:** the Տօնացոյց keeps `p520.013`, and other books
  carry their prefix (`ch:p101.035`). `armenian-lectionary` cites line ids, never paths,
  so moving a book's files never breaks a citation.

### Format changes across repos

These follow the rules AGENTS.md already has:

1. A code PR changes a format and adds its migration command. Its readers accept both
   versions while the books catch up.
2. A data PR in each book's repo runs the migration, naming the code SHA. `BOOK.toml`'s
   code commit moves forward.
3. A code PR drops the old version once every book is migrated.

CI on the code repo runs the data-reading tests against the public book repos it can
clone; private books are checked locally.

## Order of work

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
4. **Later, optional: the Տօնացոյց's data moves to `grabar-tonatsoyts`.**
   - Until then, the Տօնացոյց is the one book whose root is the code repo: a known
     asymmetry, harmless while every book uses the registry.
   - The move is worth making when a third book arrives, or when code-only clones and
     CI matter. Its history stays in grabar-ocr either way (public already).

Steps 1–3 are the "data-root refactor" `second_book.md` waits on. Step 1 is the largest,
but mechanical. Step 2 needs care in `page_number.py`, `sections.py`, `ensemble.py`, the
drop-cap sweep and the routing rules.

## Considered and not chosen

- **One data repo for every book:** it would put a private book beside public ones, the
  same problem as B.
- **Git submodules for the book repos:** submodules pin a commit in the code repo, which
  inverts the dependency (data depends on code, not the other way round), and they're
  easy to leave stale. A registry plus a sibling clone, as `grabar-ocr-private` already
  works, is simpler.
- **DVC or Git LFS for book data:** the layout and data are small JSON text that needs
  reviewable diffs. The large outputs already have the GCS manifest (AGENTS.md, "Data
  storage").
