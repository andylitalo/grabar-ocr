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

Today one book is assumed everywhere:

- `page.page` is the integer PDF page and the primary key;
- `claim`, `alert`, `practice_page` and `practice_attempt` reference it;
- `region.region` must match `^p[0-9]+/[0-9a-f]{16}$`.

Both books have a PDF page 101.

- **`page` gets `book text NOT NULL`, and its key becomes `(book, page)`.** The four
  tables that reference a page gain `book` and a composite foreign key. The migration
  backfills `tonatsoyts` on the live database, in one transaction, after a snapshot
  (Phase 12, "Download a snapshot").
- **Region and line ids: the Տօնացոյց keeps its own; a new book's carry a prefix.**
  - The Տօնացոյց's `p520/…` and `p520.013` are already exported, and `armenian-lectionary`
    will cite them, so they never change.
  - A Ճաշոց region is `ch:p101/<hash>`, and its line id is `ch:p101.035`. The `CHECK`
    becomes `^([a-z]+:)?p[0-9]+/[0-9a-f]{16}$`.
  - Every place that parses a region or line id goes through one helper that returns
    `(book, page, …)`. A test fails if the old regex is still used anywhere else.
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

1. **Schema:**
   - the book key, the composite keys and the region-id helper;
   - a migration script for the live database, with a dry run on a snapshot;
   - tests that the Տօնացոյց's ids, exports and accuracy figures don't change.
2. **Bundle v4 and the CLI:** `--book` on `load`, `load-gold`, `load-practice`, `export`,
   `refold` and the accuracy commands. The Տօնացոյց's bundle is unchanged, read as v3
   with `book = tonatsoyts`.
3. **Serving by book:** the picker, queue, claims, trust, plants and panels.
4. **The Ճաշոց's bundle writer, plan file, gold and practice pages,** from its data repo
   (`multi_book_repo.md`, steps 1–3, done first);
   images uploaded; loaded on a dev database and checked page by page.
5. **Live, after the licensing gate.**

Running costs: the images add a few cents a month to the bucket. Cloud SQL and Cloud Run
don't change.

## Open questions

- **Prefix spelling:** `ch:` or a longer `chashots:`. The prefix shows in every exported
  line id, so it is chosen once.
- **Does Տօնացոյց trust carry over?** The recommendation is no (practice per book), but a
  shorter practice set for trusted labelers is an option.

## Considered and not chosen

- **A separate deployment per book:** it doubles the database, accounts and agreements,
  and the maintainer decided on one database (2026-12-15).
- **Offsetting the Ճաշոց's page numbers** (10000 + PDF page) instead of a book key: a
  cheap migration, but the offset would leak into every id, export and screen.
