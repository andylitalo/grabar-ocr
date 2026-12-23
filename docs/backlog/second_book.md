# A second book in the hosted labeler: the Ճաշոց

**Status: designed, not scheduled** (maintainer, 2026-12-21). Blocked on R0/R1 settling
(Phase 12) and on the Ճաշոց's licensing ("Licensing gate", below). Decided already: **one
database with a book key**, built after R0/R1 settle (maintainer, 2026-12-15).

The book: *Ճաշոց Գիրք*, St. James press, Jerusalem, 1967. It has 828 PDF pages in slanted
type, and the text runs on PDF pp.7–824. Its pilot and the book-wide run are in
`experiments/chashots_pilot/` (PR #155): drop capitals are attached automatically (#162),
it has no layout review (the decorations the layout boxed as text were found from the
readings and deleted: the pilot's README, "Decorations boxed as text"), and Gemini carbon
(`jv4`, low-res images, batch) corrects the two Calfa engines. **A line skips review when Gemini's reading equals an engine's**:

- that skips about 82% of the lines;
- 1 of the 105 typed skipped lines is wrong in letters, 95% upper bound 4.4%.

The labeler gets the rest, about 18% of the book. The pilot found about 94 lines a page,
so that is **roughly 14,000 lines**, as many as the whole Տօնացոյց section, plus the
audit. It is a second R-cycle of contributor time, not a side queue.

## What has to change

### 1. A book key in the database

**Built** (2026-12-22), but for the dry run on a snapshot of the live database (below).
Before it, one book was assumed everywhere:

- `page.page` was the integer PDF page and the primary key;
- `claim`, `alert`, `practice_page` and `practice_attempt` referenced it;
- `region.region` had to match `^p[0-9]+/[0-9a-f]{16}$`.

Both books have a PDF page 101.

- **`page` gets `book text NOT NULL`, and its key becomes `(book, page)`.** The four
  tables that reference a page gain `book` and a composite foreign key. The migration
  backfills `tonatsoyts` on the live database, in one transaction, after a snapshot
  (Phase 12, "Download a snapshot").
- **Region and line ids: the Տօնացոյց keeps its own; a new book's carry a prefix.**
  - The Տօնացոյց's `p520/…` and `p520.013` are already exported, and `armenian-lectionary`
    will cite them, so they never change.
  - A Ճաշոց region is `ch:p101/<hash>`, and its line id is `ch:p101.035`: the prefix is
    `ch:` (maintainer, 2026-12-22). The `CHECK` becomes `^((ch):)?p[1-9][0-9]*/[0-9a-f]{16}$`,
    built from the helper's table of prefixes, and a second one ties the prefix to the
    row's `book`.
  - Every place that parses a region or line id goes through one helper that returns
    `(book, page, …)`. A test fails if the old regex is still used anywhere else.
- **Where the prefix shows** (maintainer, 2026-12-22): only where books mix, that is
  the labeler's database, its bundles, its exports and their readers. Inside each book's
  own data repo and in the `dev/` tools, which always run in one book's root
  (`GRABAR_BOOK`), ids stay unprefixed, so `dev/` parses them as before.

**What was built** (2026-12-22):

- **The helper,** `grabar_shared/src/grabar_shared/ids.py`, stdlib only (the labeler's
  container has `grabar_shared`, not the repo's `books/`):
  - `parse_region` and `parse_line` read an id, with or without its prefix, as `(book,
    page, geometry)` and `(book, page, n)`; `region_id` and `line_id` write one. They
    read only what the writers write (a page from 1 with no leading zero, a line number
    of three digits or more), so parse then write gives the id back;
  - `find_line_ids` finds line ids in prose (the published ids gold leaves out). After a
    word and a colon that is no book's prefix (a label, a source: `J1915:p458.003`) it
    reads the id bare, as the Տօնացոյց's: its caller keeps published answers out of the
    hidden gold, so one id too many costs a gold line at most, one too few would hide a
    published answer;
  - its table maps a prefix to its book, `""` to `tonatsoyts` and `ch` to `chashots`;
    `REGION_SQL` (a known prefix or none) and `REGION_BOOK_SQL` (the prefix's book is the
    row's) are built from it and are the schema's checks;
  - `labeler_app/src`, `grabar_shared/src` and `edition/src` parse ids only through it.
    `tests/test_book_ids.py` checks the table against `books/books.toml` and the schema's
    checks against the helper's, and refuses in those trees the patterns the helper
    replaced and these forms: a `p` and a digit or digit class in a regex, a region's 16
    hex digits, a split or partition on `/` or `.` of a name like `region`, `line_id`,
    `lid` or `rid`, a slice up to its `/` or `.`, and `removeprefix` of `p` or a prefix.
    A parse it can't see (an id passed under another name, then split) is left to
    review. (`edition` now depends on `grabar-shared`.)
- **The schema** (`labeler_app/src/labeler/schema.sql`, its last section, "the book key"):
  - `book text` on `page`, `region`, `claim`, `alert`, `practice_page`, `practice_key`,
    `practice_attempt`, `release` (the book of `pages`) and `practice_set` (the same);
  - `page` and `practice_page` keyed by `(book, page)`, and composite foreign keys from
    `region`, `claim`, `alert` and `practice_page` to `page`, and from `practice_key` and
    `practice_attempt` to `practice_page`;
  - `book` is `NOT NULL` everywhere but on `alert`, where an alert names its book when it
    names a page (`CHECK (page IS NULL OR book IS NOT NULL)`). A failed practice set's
    alert names the set's book and no page;
  - a region's prefix names its row's book (`region_book_check`), and a practice attempt
    is of its set's book (`(set_id, book)` references `practice_set (id, book)`);
  - the indexes by page include the book: `claim_one_per_book_page_pass` and
    `region_book_page` replace `claim_one_per_page_pass` and `region_page`.
- **The migration** is that section, in the file's idempotent style, so `init-db` runs it,
  in one transaction (the file is one simple query), with `lock_timeout` 5 s: an `ALTER`
  that can't get its lock in that time fails the whole application, which changes
  nothing, rather than queueing behind live claims and stalling the app behind it:
  - each `book` column arrives with the default `tonatsoyts`, which tags the rows already
    there (every row so far is the Տօնացոյց's, page-less alerts included);
  - the single-column foreign keys are dropped, a `DO` block swaps a primary key only
    while its columns aren't `(book, page)`, and another adds each composite foreign key
    only where it is missing;
  - a check is replaced only when its definition, as Postgres prints it, differs from
    the one wanted, so a second application scans no table under its lock;
  - applying it twice changes nothing, rows or catalog, and an empty database gets the
    same keys as a migrated one (`labeler_app/tests/test_labeler_book_key.py`, on main's
    schema, `labeler_app/tests/data/schema_8efeac8.sql`, holding work in every table that names a
    page).
- **The code:** every insert into those tables names its book, and every join between
  them on a page also matches its book. `load` takes a page's book from its bundle header
  (`labeler.bundle.book`: `header.get("book", "tonatsoyts")`, as every v3 bundle is the
  Տօնացոյց's), and refuses a line whose region or line id names another book or page.
- **Unchanged for the Տօնացոյց:** its ids, its bundles, the export's files and the
  accuracy figures. The existing export, accuracy, snapshot and practice tests pass with
  their assertions as they were; their fixtures only name the book in the rows they
  insert. The ids gold leaves out are the same set on the Տօնացոյց's pages as on `main`
  (165), checked with each tree's own `published_line_ids`.
- **The defaults.** `init-db` runs before the new revision is deployed, so for a while
  the revision before the book key runs on the migrated database, and its inserts (a
  claim, an alert, a practice set and attempt, a release) name no book. Each `book`
  therefore keeps its default `tonatsoyts` (`test_the_running_revisions_inserts_still_work`
  runs main's inserts on the migrated schema), and this code names the book in every
  insert anyway. Step 2 drops the defaults, once the revision with the book key is the
  one running; at the latest they go before the Ճաշոց's first page loads (step 4), when a
  row naming no book would be a guess.
- **Left for the maintainer:** the dry run of the migration on a snapshot of the live
  database (Phase 12, "Download a snapshot"), before `init-db` runs on Cloud SQL.

**By its number alone, for now.** These take a page number from a request or the CLI, or
read the whole database, with no book named. Each refuses rather than guess when two books
could be meant; steps 2 and 3 add the book:

- `claims.book_of`, the one lookup of a page by number alone, refuses a number two books
  hold (409). It serves `POST /api/claims` with a `page` (which also compares the number
  with my active claim's), `GET /api/admin/pages/{page}/image` and `load-practice
  --pages`. Step 3 has the request name the book.
- `GET /api/pages?q=` (`claims.search_pages`) searches every book, and answers page
  numbers without their book. Step 3.
- Practice (`labeler.practice`) is served from the one book that has practice pages
  (`practice.practice_book`), and refuses practice pages of two books: `pages`,
  `practised`, the status and a set's start, and `remove-practice PAGE`. Step 3 serves it
  by the chosen book, with trust per book (section 4).
- The export, and what reads as it does (the accuracy panels, the snapshot, the typo
  queue and `promote-practice`), read a database holding one book (`export.one_book`) and
  refuse one holding two (`export.TwoBooks`: an `ExportError` on the command line, a 409
  in the app). Step 2's `--book` (and step 3's panels) choose one.
- `refold` compares the bundle with every loaded page, and `load-gold` takes the private
  transcriptions' region ids as they are (the Տօնացոյց's). Step 2.
- Serving by book is step 3: the next free page (`claims._next_free`) is drawn from every
  book, home's book tile counts every book, a contributor has one open practice set and
  one trust across books, and the API's pages carry no book.

- **Config and plan per book.** Each book has its own:
  - audit plan (`data/audit/<layout>-cycle1.json`) and `config` keys;
  - release bars and estimates, never pooled with the other book's.

  The Ճաշոց's rates, strata and bound come from its own pilot.

### 2. Loading the Ճաշոց

The labeler reads a **bundle** (`labeler/bundle.py`): one `page_<N>.jsonl` per page.

- **Bundle v4:** the header names its `book` and `layout` (`chashots-2026`).
  - `groups.from` names the rule that made the groups (`gemini-engine`, beside today's
    `freeze`).
  - `raw` names the two engines, and the correctors' readings go under the same
    `readings` keys as today. One Gemini reading takes the trio's place.
  - Loading refuses a bundle whose book doesn't match its pages' book.
- **Where the Ճաշոց's data lives.**
  - **Now:** the book-wide run works in a copied root (`setup_root.py`), gitignored, and
    nothing of the Ճաշոց is in a public repo or in the public outputs manifest.
  - **The lasting home** is the per-book data repo of `multi_book_repo.md`: a private
    `grabar-chashots`, beside this repo, with the code run against it via `--book
    chashots`, not copied. Its steps 1–3 come before step 4 of the order of work below.
- **Images** go in the same private bucket, under `chashots/`, so object names can't
  collide.
- **Gold and practice:** the pilot's typed lines (148 on 10 pages, in `grabar-ocr-private`)
  seed the gold lines. Two of those pages are the practice pages, kept out of the served
  pages as on the Տօնացոյց: p.101 from part 1 and p.520 from part 2, one page per part,
  as the Տօնացոյց's pair has one per volume (maintainer, 2026-12-22). They are
  `PRACTICE_PAGES` in `books/chashots.py`, so the transcribe page's `practice` task serves
  their 179 lines.
  The pilot's 28 typed lines on them start their keys (maintainer, 2026-12-22); the other
  151 are typed blank, then every key line is checked against its image before loading, as
  the Տօնացոյց's were. That leaves 120 gold lines on the other 8 pages.

### 3. Per-book rules

| | Տօնացոյց | Ճաշոց |
|---|---|---|
| printed page number | the layout's page-number op | the same op; two paginations (part 2 restarts at 1 on PDF p.428; PDF p.824 is printed 398), shown as "Part 2, p.398" |
| group | trio consensus (Phase 11) | Gemini equals an engine |
| capitals | the capital check (E1) | no check yet: drop capitals are in the line crop, so the reading includes them |
| text rules | `grabar_shared.text` fold, `՚ի` rule | the same: the pilot scored with them |
| tone and weekday checks | routing rules | none: not this book's structure |
| release bar | 0.1% (Phase 11) | its own, set when its plan is written |

### 4. Contributors

- **Picking a book:** the screen shows a book picker once a contributor can work on more
  than one book. Until then, nothing changes on screen. The queue, claims, plants and
  known-answer lines are served within the chosen book.
- **Trust and practice are per book.** Slanted type is its own skill, so a trusted
  Տօնացոյց labeler starts the Ճաշոց with its practice pages. The trust row gains `book`.
- **Panels:** the admin page and the contributors' accuracy panel filter by book. The
  export writes one directory per layout (`data/corrections/<layout>/`). The Ճաշոց's goes
  to `grabar-ocr-private` until the licensing gate passes.
- **The agreement** already covers "corrections" without naming a book. A new version
  that names both books asks everyone again (Phase 12, "Accounts and licence"). Only if
  the gate settles on a licence other than CC BY-NC 4.0 does it need more than that.

## Licensing gate

**No Ճաշոց page reaches a contributor until this passes.**

**Working assumption** (maintainer, 2026-12-21): the licence can be obtained, since the
text is ancient, and the maintainer is contacting the publisher. The work up to step 4
goes ahead on that assumption. Step 5, going live, still waits for the recorded note.

- Contributors seeing the scans distributes them.
- The export and releases publish the text.
- The Տօնացոյց rests on Calfa's CC BY-NC terms (Phase 12). The Ճաշոց has no such grant
  yet.

The gate is a written note, recorded here, of who holds rights in the edition, plus either
their permission or the reason none is needed. This isn't legal advice. To get there:

1. **Read the book for a notice: done (2026-12-22), none found.** The title page (PDF
   p.5) says the book was printed by order of Patriarch Yeghishe of Jerusalem; its imprint
   reads «Ի տպարանի Առաքելական Աթոռոյ Սրբոց Յակովբեանց, Երուսաղէմ, 1967 — ՌՆԺԶ». It
   shows no copyright notice. There is no preface and no colophon:
   - PDF pp.2–4 and 6 are blank, as are 425–426 and 825–828;
   - each part opens straight into its readings under an engraved headpiece (PDF pp.7 and
     427);
   - the last page of text (PDF p.824, printed 398) ends with an engraved tailpiece.

   A handwritten mark in the top corner of PDF p.3, most likely a library's shelf or
   accession mark, is a lead for step 4 (the maintainer has it).
2. **Separate what could be protected.** The readings are ancient, and their text is in
   the public domain. A 1967 edition may still hold rights in what its editors added: the
   selection and order of the readings, the rubrics, prefaces and notes, and in some
   countries the typography. The OCR text copies the words, not the typography. The
   engraved head- and tailpieces (step 1) are in the scans contributors see, not in the
   text.
3. **Ask the publisher.** The Armenian Patriarchate of Jerusalem, which owns the St. James
   press, is the rights holder for the edition, and a letter settles the question for
   certain. Ask for permission to put the scans in front of invited volunteers and to
   publish the corrected text under CC BY-NC 4.0, crediting the edition.
4. **Settle the scan's own terms:** whose copy was scanned (the mark on PDF p.3, step 1,
   may name its library), and whether the scan came with conditions.
5. **Record the answer here,** and adjust the release terms if the Patriarchate asks for
   something narrower, such as no publication of the images.

## Order of work (after R0/R1 settle)

1. **Schema:** built (2026-12-22; section 1, "What was built"), but for the dry run.
   - the book key, the composite keys and the region-id helper;
   - the migration: the schema file's last section, run by `init-db`, after a snapshot
     of the live database and a dry run on a copy of it;
   - tests that the Տօնացոյց's ids, exports and accuracy figures don't change.
2. **Bundle v4 and the CLI:** `--book` on `load`, `load-gold`, `load-practice`, `export`,
   `refold` and the accuracy commands. The Տօնացոյց's bundle is unchanged, read as v3
   with `book = tonatsoyts`. Its schema change drops the `book` defaults (section 1, "The
   defaults"), deployed only once the book key's revision is the one running.
3. **Serving by book:** the picker, queue, claims, trust, plants and panels.
4. **The Ճաշոց's bundle writer, plan file, gold and practice pages,** from its data repo
   (`multi_book_repo.md`, steps 1–3, done first);
   images uploaded; loaded on a dev database and checked page by page.
5. **Live, after the licensing gate.**

Running costs: the images add a few cents a month to the bucket. Cloud SQL and Cloud Run
don't change.

## Open questions

- **Does Տօնացոյց trust carry over?** The recommendation is no (practice per book), but a
  shorter practice set for trusted labelers is an option.

## Considered and not chosen

- **A separate deployment per book:** it doubles the database, accounts and agreements,
  and the maintainer decided on one database (2026-12-15).
- **Offsetting the Ճաշոց's page numbers** (10000 + PDF page) instead of a book key: a
  cheap migration, but the offset would leak into every id, export and screen.
