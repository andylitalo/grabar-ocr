# A second book in the hosted labeler: the Ճաշոց

**Status: steps 1–4 done, step 5 under way: the Ճաշոց is loaded on live and open to contributors**
(2026-12-24). Steps 1–3 were built and live by 2026-12-23 (labeler-00040-fmm at ae56e9d;
provisional rules #187). Step 4 (#192, #194, #195, #199) was loaded on 2026-12-24
(16:30–17:45Z) from main 56659b1, with labeler-00045-pzp live, after a dry run on a copy of
live: the Տօնացոյց's rows and export were byte-identical and `check_loaded` gave 0
mismatches. Loaded: 815 pages with the cycle-1 seed; 120 gold lines (`--tasks ceiling`,
28 left to the practice key); practice pages p101 and p520 with 178 keys (p101.030 left
out, illegible; keys in `grabar-ocr-private` 18ce167; 10 poorly printed letters recorded on
p520). On live, `check_loaded` gave 0 mismatches after the load and again after the `book`
table (#204, 2026-12-25). The Ճաշոց has been in the picker since the load; for a
contributor trained on the Տօնացոյց its practice is one page (maintainer, 2026-12-23).
`requeue-provisional` (#196) and #197 are live. Left in step 5: the maintainer corrects
the 8 known-garbage consensus lines by admin reports (listed below).

The second book was built during R0 rather than after it (maintainer, 2026-12-22: "continue through the plan"). The licensing
gate passed (2026-12-23, "Licensing gate", below); the Ճաշոց's data stays private until
step 4 is done (maintainer, 2026-12-23), and no Ճաշոց page reaches a contributor before
step 5.
Decided: **one database with a book key** (maintainer, 2026-12-15).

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

**Built** (2026-12-22, #176) and **live** (2026-12-23): its `init-db` ran on Cloud SQL
after a backup and a dry run on a copy of the live database (below).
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
    row's) are built from it and are the schema's checks (since the book table,
    `book_catalogue.md` decision 3, the check is the shape alone and the region's key to
    `book` checks its prefix);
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
  - `book` is `NOT NULL` everywhere; a failed practice set's alert names the set's book
    and no page. (The book key's deploy left `alert.book` nullable, checked only on an
    alert naming a page, `CHECK (page IS NULL OR book IS NOT NULL)`, for the revision
    before it; the defaults' drop makes it `NOT NULL`, "The defaults".)
  - a region's prefix names its row's book (`region_book_check`; the region's key to the
    book table since `book_catalogue.md` decision 3), and a practice attempt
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
  therefore kept its default `tonatsoyts` in the book key's deploy, and this code names
  the book in every insert anyway. Step 2's own schema change drops the defaults
  (`feat/book-drop-defaults`), deployed only once the revision with the book key is the
  one running, and before the Ճաշոց's first page loads (step 4), when a row naming no
  book would be a guess: `test_a_row_must_name_its_book`, and the revision before is
  refused (`test_the_revision_before_the_book_key_can_no_longer_insert`), its page-less
  alert too: the same change makes `alert.book` `NOT NULL`
  (`test_every_alert_names_its_book`).
- **The dry run** (2026-12-23), on a read-only dump of the live database restored
  locally: no row changed in any of its 29 tables, every row was tagged `tonatsoyts`, every
  constraint validated, a second `init-db` changed nothing, and the export's 196 files
  from the live code before and `main`'s after were identical but for the commit
  `certainty.json` records. A Cloud SQL dump carries a Cloud SQL-only column setting,
  `pg_attver`, that plain Postgres refuses: leave it out to restore a copy locally.

**By its number alone, for now.** These take a page number from a request or the CLI, or
read the whole database, with no book named. Each refuses rather than guess when two books
could be meant; steps 2 and 3 add the book:

- Built in step 3 (section 4, "What step 3 built"): `claims.book_of`, the lookup of a page
  by number alone, is gone. `POST /api/claims` with a `page` and
  `GET /api/admin/pages/{page}/image` take the page's book, and a claim is compared with
  mine by book and page. `GET /api/pages?q=` searches one book and its results carry it.
  (`load-practice --pages` takes `--book` since step 2.)
- Built in step 3 (section 4, "Trust and practice per book"): practice is served by the
  chosen book. `practice.practice_book` is gone; `pages`, `practised`, the status, a
  set's start and its failed sets count on the book named, `load-practice` loads each
  book's pages beside the other's, and `remove-practice PAGE`, `practice-dispute` and
  `trust` take `--book`.
- Built in step 3: what reads as the export does in the app (the accuracy panels, the
  snapshot, the typo queue) reads one book, named or chosen; `export.one_book` and
  `export.TwoBooks` remain for a reader that names none. On the command line, the export
  and `promote-practice` take `--book` since step 2, and `refold` and `load-gold` keep to
  the book named.
- Built in step 3: the next free page (`claims._next_free`) is drawn from the chosen book,
  home's book tile counts it, and the API's pages carry their book. Trust and practice per
  book: section 4.

- **Config and plan per book.** Each book has its own:
  - audit plan (`data/audit/<layout>-cycle1.json`) and `config` keys;
  - release bars and estimates, never pooled with the other book's.

  The Ճաշոց's rates, strata and bound come from its own pilot.

### 2. Loading the Ճաշոց

The labeler reads a **bundle** (`labeler/bundle.py`): one `page_<N>.jsonl` per page.

**Built (2026-12-23):** bundle v4 and `--book`, below ("What step 2 built"); the Ճաշոց's
bundle writer, plan, gold and practice pages, on a dev database ("What step 4 built").

- **Bundle v4:** the header names its `book` and `layout` (`chashots-2026`).
  - `groups.from` names the rule that made the groups (`gemini-engine`, beside today's
    `freeze`).
  - `raw` names the two engines, and the correctors' readings go under the same
    `readings` keys as today. One Gemini reading takes the trio's place.
  - Loading refuses a bundle whose book doesn't match its pages' book.
- **Where the Ճաշոց's data lives.**
  - **Now:** the book-wide run works in a copied root (`setup_root.py`), gitignored, and
    nothing of the Ճաշոց is in a public repo or in the public outputs manifest.
  - **The lasting home**, since 2026-12-28, is the book's folder in the public
    `grabar-books` (`multi_book_repo.md`, option D, D3): `../grabar-books/books/chashots`,
    the registry's root. `grabar-chashots` is archived on GitHub, private; its local clone
    keeps `runs/` and the line groups until the book's final release.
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

**What step 2 built** (2026-12-23):

- **Bundle v4** (`labeler/bundle.py`, its reader; the writer is step 4's): v3's fields
  and the header's `book` and `layout`; `groups` names the rule that made them (`freeze`
  or `gemini-engine`, or `dev`) with its file and the file's sha256, which `config`
  records as the book's groups; `engines` and `raw` name the readings' engines, and a
  line naming another is refused. A v3 bundle names no book and reads as the
  Տօնացոյց's; the Տօնացոյց's bundle stays v3. `load` refuses a page of another book or
  layout than `--book`'s, and a line whose ids name another book or page.
- **`--book`** on `load`, `load-gold`, `load-practice`, `promote-practice`, `refold` and
  `export`, the Տօնացոյց by default:
  - each book's layout is its `layout` in `books/books.toml`, which the dev tools read
    (`layout.LAYOUT_ID`) and the labeler copies (`export.LAYOUTS`, which its container
    needs; `tests/test_book_ids.py` checks they agree; read from the registry itself since
    `book_catalogue.md`, BA-1);
  - its audit seed, groups and plan are its own in `config` (`export.config_key`: the
    Տօնացոյց's keys as they were, another's after its name, `chashots:seed`); a plan for
    another layout is refused at `load` and at `export` (`export.pin_plan`); another
    book's plan, in its data repo, is named with `--plan`;
  - the export reads the book alone: its pages, lines, saves, decisions, plants and
    catch rate, gold, alerts, practice, and the work done before accepting the
    agreement; contributors (`contributors.json`) and their agreement acceptances are
    the database's;
  - the private transcriptions write a book's ids unprefixed, as its own files do:
    `load-gold` and `load-practice` give them its prefix (`grabar_shared.ids.in_book`),
    and refuse a gold, key, verify or worn file holding an id with a prefix already (or
    one no book has); `promote-practice` writes the key unprefixed (`ids.own`). A
    Ճաշոց line is published where its `ch:` id is written, or its bare id in its own
    write-ups (`cli.OWN_PUBLISHED`: the pilot's folder; the registry's `published` since
    `book_catalogue.md`, BA-5); elsewhere a bare id is the Տօնացոյց's;
  - the edition reads an export's ids in its layout's form (`ids.own`), so a Ճաշոց
    export joins its unprefixed layout, and refuses an export of two books.
- **Unchanged for the Տօնացոյց:** its bundle, layout, export files and accuracy
  figures. The export of a database holding the Տօնացոյց is the same files, byte for
  byte, with Ճաշոց pages loaded beside it: worked on, given gold and an alert, with
  plants, a skipped plant and work by a contributor who hasn't accepted the agreement
  (`labeler_app/tests/test_labeler_book_cli.py`).
- **Left as they were:** the app's routes, which serve one book until step 3; the rates
  in `config` (plants, blanks, known answers) and `audit_share`, one per database until
  each book has its own (section 1, "Config and plan per book"). `audit_share` joins
  the per-book keys (`export.BOOK_KEYS`) when the Ճաշոց's plan is written (step 4): the
  plan's round-1 share must equal it.

**What step 4 built** (2026-12-23, #192 and the plan's decisions after it), checked on a
dev database, nothing live:

- **The groups** (`dev/ocr_eval/gemini_engine.py`): a line is consensus when Gemini's
  reading equals a raw engine's, with the book's rules (the header's `rules`), as the
  pilot routed it. Gemini's reading is the book-wide run's raw file, with the rules
  applied as it is read (`ruled`), as the Տօնացոյց's correctors' `+rules` readings are,
  since that text is the prefill. The rules (maintainer, 2026-12-23):
  - the `՚ի` rule, on Gemini's reading;
  - **the abbreviation mark:** the book prints it as two raised strokes, which Gemini and
    Paddle read `"` (a character contributors can't type); it is written `՛՛`, in
    Gemini's reading and in both engines' (`engines_ruled`), so the groups compare, and
    the screen shows, what a contributor would type. It moves no line between groups;
    21 of Gemini's lines carry it, and of the 48 prefills that failed the text check
    (the bundle's seeding report), those 21 pass it now. Stage 0 is unchanged. `"`
    itself stays one contributors can't type, unless they run into it (maintainer,
    2026-12-23).

  Flagged as well:
  - the 8 lines no engine read (their box moved after the run), shown as an empty box;
  - the 47 lines whose answer fell back to the OCR, which would agree by construction.
    The Տօնացոյց's trio sends those to the human pass too (`bookwide`, B5).

  The file that pins them before any *u* is drawn is
  `data/freezes/chashots-2026-cycle1.jsonl` in `grabar-chashots`: 60,430 consensus and
  12,373 flagged, of 72,803 lines on 815 pages. Its header names the raw files' sha256s
  (the corrector's is tracked in the book's outputs manifest) and the rule, so no
  derived, time-stamped file is pinned. `check` derives it again. The draft
  (`make_draft.py`) marks the same lines ⚑ and shows the prefill's text.
- **The bundle** (`labeler_app/seed/build.py` with `GRABAR_BOOK=chashots`, `--groups`,
  `--seed` or `--dev-seed`, `--no-capitals`): v4, the ids prefixed `ch:`, images under
  `chashots/`. Its `--readings` and each `--raw` must be the very file the groups name
  for it. It is refused anywhere but under the book's data root, so it goes to
  `grabar-chashots/runs/labeler_seed/`. The 3 pages with no lines are skipped. Tests pin
  the Տօնացոյց's bundles, byte for byte, to what main writes: the ceiling pages', and
  the live one of 183 pages from the frozen groups (when the run's local copies are
  there).
- **What the Ճաշոց has instead of the Տօնացոյց's cases:**
  - *Decorations:* the 38 deleted before the run aren't in the layout, so they aren't
    lines; their readings in the predictions are never read. **The sheet signatures**
    too (the gathering numbers at the foot of every 8th page, `2*`, `44*`, …; maintainer,
    2026-12-23: decorations, never typed): the 17 the layout had boxed as lines of their
    own were deleted the same way (the review's delete op, the other lines keeping their
    ids). Two printed inside a text line's box (pp.603 and 739) stay; most sheet pages'
    signatures were never boxed.
  - *Bad crops:* contributors mark them as on the Տօնացոյց, and the region is retired
    with a successor. The pilot's bad-crop answers aren't gold (`load-gold` takes `done`
    lines only).
  - *Unread lines:* typed blank in pass A, as a Տօնացոյց line with no reading would be.
- **Config per book:** `audit_share` is one of `export.BOOK_KEYS`
  (`claims.audit_share`). A book's share is written at its first load from its plan's
  round 1, so the two books' rounds move apart. A page loaded without a plan (dev only)
  copies the Տօնացոյց's.
- **The plan's default** is the book's own, `<data root>/data/audit/<layout>-cycle1.json`.
  It is read from the checkout's `books/books.toml` as a file (`cli.plan_default`): the
  container imports nothing new and keeps the Տօնացոյց's `PLAN`. `audit_plan.py` reads
  the chosen book's plan and a v4 bundle's ids. An unread flagged line is in its group's
  size but in no stratum, since an empty box takes no plant.
- **The plan** (`data/audit/chashots-2026-cycle1.json` in `grabar-chashots`) is decided
  (maintainer, 2026-12-23):
  - **the release bar is 0.5%, counted on letters** (`release_bar`, `counted_on:
    "letters"`; `grabar_shared.text.letters`, the pilot's letters-only comparison), with
    the exact text's rate reported beside it. The letters measure keeps letters and
    digits only, so it drops spaces and hyphens with the other marks: **a word divided
    in the wrong place, or a line-end hyphen lost, doesn't count toward the bar**; the
    exact rate counts it. `load` pins the bar in `config` with the plan's other fixed
    inputs (`read_plan`'s `fixed`), so it can't change after *u* is drawn;
  - the Տօնացոյց's round shares (consensus 10/20/35/50/70/100%, flagged
    10/25/50/70/100%) and alphas (0.025 consensus, 0.015 flagged, 0.01 the catch rate,
    0.05 in all);
  - plants at 4% single and 4% multi, the database's one setting (the live rates are
    4% on both already: step 5 changes none); known answers 0.10 and blanks 0.03, kept;
  - n and the freeze, from the groups file;
  - the stage-0 estimates, from the book-wide run on the pilot's 148 typed lines.
    Consensus is 7 of 110 wrong (6.4%, 95% upper 11.6%); letters only, 1 of 110 (0.9%,
    upper 4.2%). Flagged is 6 of 38 (15.8%, upper 28.8%); letters only, 1 of 38 (2.6%,
    upper 11.9%).

  `audit_plan.py`'s report takes its scenarios from the plan's own stage 0 (each
  group's wrong lines left at the point rate and at the upper bound, exact and letters
  only; a flagged line reviewed twice at the projections' 90% catch rate), not the
  Տօնացոյց's A–D, whose report is unchanged.
- **The letters-only estimate:** with a plan whose bar counts letters, the export's
  `certainty.json` adds `letters` (the groups and the book's bound, a line counted wrong
  only when its letters differ from the prefill's, at the letters-only stage-0 rates)
  and `release_bar` (whether that bound passes the bar). The Տօնացոյց's plan has no
  release bar, and its `certainty.json` is unchanged.
  - **Its catch rate counts only the plants that change letters** (maintainer,
    2026-12-23): tone-code, confusable and dropped-letter (`plants.LETTER_TYPES`), not a
    missing full stop (or the retired dropped `՚`); the exact bound keeps every plant.
    On the Ճաշոց's bundle, one draw per line (`plants.draw_shared` on each line's
    options) gives 88% of the single-option lines' plants and 95% of the multi-option
    lines' letter-changing (`plants.LETTER_SHARE`). A type is drawn uniformly among
    those that apply, so letters plants slightly under-weight lines with a full stop;
    accepted, since *c* is already a rate pooled over the types' mix (maintainer,
    2026-12-08). At the 4% plant rate, with 3% of lines typed blank, the first look
    (pass A and the consensus audit's 10%) expects about 136 single and 530 multi
    letters plants, against 154 and 558 in all. With round(0.9 *n*) caught, at the
    catch rate's α per look (0.01 ÷ 11), *c*<sub>L</sub> is 0.79 and 0.85, against
    0.81 and 0.85. The letters bound doesn't lack plants, and no rate changes.
  - **The projection counts the same plants:** for a letters book the plants still to
    come are the plant rate × each stratum's letters share (its own, letters ÷ all,
    once it has 30 plants; `LETTER_SHARE` before), so a future look's *c*<sub>L</sub>
    counts no mark-only plant. The planted share of an audit round stays every plant's.
    Each person's catch rate and the plant-miss alert (`/api/admin/stats`) count every
    plant: they measure contributors.
  - **The accuracy panels count letters too** (`accuracy.counted`): the admin page's and
    the contributors' estimate, bound, catch rate and lines to each bar are the letters
    ones, labelled "counted on letters", with the exact text's figure beside them; the
    projection's fallback is the plan's letters-only stage 0, not the Տօնացոյց's
    scenario A; without a letters-only rate for a group there are no lines to each bar,
    and the panel says why. The Տօնացոյց's panels are unchanged.
- **The part on screen:** the Ճաշոց prints two paginations, each from 1, so its printed
  number is shown with its part ("Page 101 (Part 1, printed 95)"; on the admin page
  "p101 (Part 1, 95)"), from `export.PARTS`, which a test checks against
  `books/chashots.py` (the registry's `parts` since `book_catalogue.md`, BA-10). The Տօնացոյց's screens are unchanged.
- **The audit seed** was drawn after the plan was decided, in
  `grabar-ocr-private/books/chashots/audit/chashots-2026/cycle1/seed.json`, and the
  bundle rebuilt with it (`grabar-chashots/runs/labeler_seed/cycle1`). Every read line
  has its prefill; only the 8 unread lines have none. 16 prefills fail the text check
  (the seeding report: a character outside the allowlist, mostly an ASCII hyphen); they
  are in the bundle with their text, 8 flagged and 8 consensus. The 8 consensus ones
  are known-bad consensus lines, left in the frozen groups; the maintainer corrects them
  through admin reports after the Ճաշոց's load (maintainer, 2026-12-23): `ch:p111.021`,
  `ch:p377.013`, `ch:p388.091`, `ch:p512.005`, `ch:p653.088`, `ch:p694.084`,
  `ch:p787.062` and `ch:p811.063`.
- **Gold:** `load-gold --book chashots --tasks ceiling` (the book has no test set) loads
  120 lines on the 8 pages. A line the book's practice key names isn't gold (`practice`
  in the counts): the typed lines start the key. That is the 28 lines on p.101 and
  p.520. The Տօնացոյց keeps main's order, gold first: a gold line on its practice page
  stays gold and its key leaves the line out (p.560's 2 typed lines, once it is keyed).
- **Practice:** the keys are still being typed (p.101: 38 of 90 lines; p.520: 14 of 89).
  On the dev database, a scratch copy with synthetic `agree` verdicts loads 52 keys and
  leaves out 127 lines; the real keys load once every line is typed and checked.
- **Checked page by page** (`labeler_app/seed/check_loaded.py`): every page with its
  number, size, section titles, priority and image (its render's bytes), and every live
  line with its ids, order, box, group, prefill and its engine, readings and *u* (from
  the audit seed, `--seed`, unless a dev seed), against the layout, the groups file and
  the predictions. On a dev database holding the Տօնացոյց's seed beside it, the real
  bundle and seed: 815 pages and 72,803 lines, no mismatch.
- **A dev walk:**
  - the picker offers both books;
  - a claim of p.236 gave 35 package lines (23 flagged, 12 audit, one plant), all saved
    done;
  - `export --book chashots` wrote 815 pages.
- **Left for step 4:** the images uploaded (`deploy.py images`, from the main checkout,
  with the maintainer's yes) and the practice keys.

### 3. Per-book rules

| | Տօնացոյց | Ճաշոց |
|---|---|---|
| printed page number | the layout's page-number op | the same op; two paginations (part 2 restarts at 1 on PDF p.427, an engraved opening with no number printed; PDF p.824 is printed 398), shown as "Part 2, p.398" |
| group | trio consensus (Phase 11) | Gemini equals an engine |
| capitals | the capital check (E1) | no check yet: drop capitals are in the line crop, so the reading includes them |
| text rules | `grabar_shared.text` fold, `՚ի` rule | the same: the pilot scored with them |
| tone and weekday checks | routing rules | none: not this book's structure |
| release bar | 0.1% (Phase 11) | its own, set when its plan is written |

### 4. Contributors

- **Picking a book:** the screen shows a book picker once a contributor can work on more
  than one book. Until then, nothing changes on screen. The queue, claims, plants and
  known-answer lines are served within the chosen book.
- **Trust and practice are per book** (maintainer, 2026-12-23). Slanted type is its own
  skill, so trust doesn't carry over: a trusted Տօնացոյց labeler starts the Ճաշոց with
  its practice pages. But their practice is shortened: two full pages of a second book
  would sap a trained labeler's motivation. Built (step 3, `labeler.practice`):
  - **Storage.** The Տօնացոյց's trust stays on the contributor's row (`trust`,
    `trust_at`), so the running revision and every Տօնացոյց contributor's state are
    untouched. Another book's is a `book_trust` row (none: `practice`, counted from when
    the contributor joined). `trust_change` names its book. Real work on a book is gated
    by the trust on it: a claim by the book it names (else the chosen one), and a save or
    a report by the book of its claim, whichever book is chosen since (`claims.gate_on`).
    Deciding needs `trained` on the book ("Provisional rules", below). A change on one
    book releases only that book's claim and pick items and stops only its practice.
  - **Practice by the chosen book:** its pages, sets and failed sets, counted from that
    book's `trust_at`. A contributor has one open set per book and one open practice page
    in all: choosing another book waits for the open page.
  - **The short set.** A contributor `trained` on another book takes a first set on this
    one of one page, not two. Passing it makes them `provisional` there, which does real
    pages. Every later set on the book is the full two pages: after a failed short set, a
    failed check, or the maintainer setting `practice` again. A first-time contributor
    does the full set.
  - **The check.** A provisional contributor's first 4 checked plants in real work on the
    book (claims' plants, `caught` not null, since its `trust_at`) decide, at the
    practice set's bar: at least half caught. At 4 with 2 caught or more they are
    `trained` (source `verification`). With fewer, or as soon as 3 misses put the bar out
    of reach, they are back to `practice` on the book: their page of it is released, the
    maintainer is alerted (`provisional check failed`, naming the book), and their next
    set is the full one.
    The check is judged when a claim is done. The admin page's report shows where it
    stands.
  - **Provisional rules** (maintainer, 2026-12-23, all four as recommended;
    built in #187):
    - *Deciding.* Pick items and known-answer items are decided only by admins and
      trusted labelers `trained` on the item's book (`practice.gate_decide`): the next
      item by the chosen book, a decision or an answer by the item's. A provisional
      labeler does real pages but decides nothing, and home offers them no items. So no
      known-answer item counts in a check. An unanswered known-answer item is served only
      while its book is chosen.
    - *A bound on staying provisional.* Once a provisional contributor has finished 6
      pages of the book (`PROVISIONAL_PAGES`) with the check still open, the maintainer
      is alerted once per person and book (`provisional check open`, with the pages,
      checked and caught counts). Nothing changes automatically.
    - *Pages finished while provisional.* A failed check's alert lists them
      (`practice.provisional_pages`: page, printed number and pass). None is requeued
      automatically: the maintainer decides, and `labeler.cli requeue-provisional`
      (`labeler.requeue`; Order of work, step 5) sends back the pages of an alert, or of
      every failed check of a contributor on a book. A dry run unless `--execute`. Each
      page's done claim by the person becomes `requeued`, recorded in `requeue` with the
      alert, the admin who ran it and a note, and the page goes to the front of its
      queue, never given to that person again, served or by number. Nothing is
      deleted. Their saves give no line its text; they leave the public page files and
      stay in the private export (maintainer, 2026-12-23). Their plants stay in their
      own record but leave the book's catch rate. The page's audit lines are drawn
      again from the same audit numbers. The adjudication items opened from their saves
      close. A page someone has built on since (a pass-B claim, a release that locked
      it, a decision or a typo verdict on a line) is refused and listed: its lines are
      corrected through the admin's reports (#164). The rule stays strict, so the
      requeue is run before the person's lines are corrected through reports: a decided
      report refuses the page. A second run changes nothing.
    - *Pass B,* once built: its pages would count toward the 6 and be listed with a failed
      check, as `provisional_pages` takes every done claim of the book, either pass.
      Whether they should is to be decided when pass B is built.
    - *Home* says only that a check is under way on the book, without counts (`/api/me`'s
      `verification` is `{book}`). The admin report keeps the counts and adds the pages
      finished since.
  - **Schema:** `book_trust`; `trust_change.book` and `practice_set.short`, both with
    defaults (`tonatsoyts`, `false`) so the revision before them kept working; the
    trust checks widened in place to take `provisional` and the source `verification`;
    one open set per contributor and book. The provisional rules drop
    `trust_change.book`'s default, as step 2's change dropped the book key's: every
    revision since cc53582, ae56e9d (live) among them, names the book in every trust
    change.
- **Panels:** the admin page and the contributors' accuracy panel filter by book. The
  export writes one directory per layout (`data/corrections/<layout>/`). The Ճաշոց's went
  to `grabar-ocr-private` while its data stayed private (until step 4 was done; maintainer,
  2026-12-23). Since `multi_book_repo.md`'s D3 it goes in the book's root, its folder in
  grabar-books (`data/corrections/chashots-2026/`), and its private export stays in
  `grabar-ocr-private/books/chashots/` (`labeler.cli.check_export_paths`).
- **What step 3 built (2026-12-23), serving by book:**
  - **The chosen book** is server-side, `contributor.book`, set with `POST /api/me/book`
    (`claims.choose`). It is NULL until a contributor chooses, which serves the Տօնացոյց
    while it is loaded (`claims.chosen_book`), so every contributor today is on it with
    no row changed. A request names a book only where it names a page; everything else is
    the chosen book's. A screen that names none, such as one cached from before the
    deploy, works as it did. Choosing another book is refused while the contributor holds a
    page: one page at a time, across books.
  - **The books offered** are those with a page loaded (`claims.served_books`), the
    Տօնացոյց first: the Ճաշոց is never offered before step 4 loads it, and isn't loaded
    live before step 5. Home shows the picker only for two or more (since
    `book_catalogue.md`, BA-6: a "Working on" line and the `#books` catalogue), so the
    Տօնացոյց-only screen is unchanged. `/api/me` gives `book` and `books`, each
    `{id, title}`; the titles are the registry's (`export.TITLES` then; read from the
    registry itself since `book_catalogue.md`, which also gates the books offered by
    their status).
  - **Within the chosen book:** the next free page, home's book tile, the page search,
    the pick screen's items (`adjudicate._mine`) and known-answer draws (`known.draw`).
    A contributor's own counts (pages finished, lines saved, finished pages, checks
    answered) are theirs across books; each finished page carries its book. The
    plant-miss alert's window stays per person across books, as it is about the person.
  - **The panels:** the admin page (`admin.stats`: catch rate, both readings wrong, each
    contributor's numbers on the book, its alerts and plants), the line queue, the typo
    queue, the snapshot and the admin accuracy panel read the book named (`?book=`), else
    the admin's chosen one, and name it on the admin page once two books are served. Each
    book's accuracy view and snapshot is cached apart. The contributors' accuracy panel is
    the chosen book's, its held figures under the book's own `config` key
    (`export.config_key`). A Ճաշոց snapshot's file name carries the book; the Տօնացոյց's
    is as it was.
  - **Schema:** one nullable column, so the running revision works on it unchanged.
- **The agreement** already covers "corrections" without naming a book. A new version
  that names both books asks everyone again (Phase 12, "Accounts and licence"). The gate
  settled on the same CC BY-NC 4.0 terms as the Տօնացոյց, so that new version is all it
  needs.

## Licensing gate

**Passed** (maintainer, 2026-12-23). The Ճաշոց's text is in the public domain, and the
scan may be used: our outputs take the same CC BY-NC 4.0 terms as the Տօնացոյց's (Phase
12), crediting the edition. This isn't legal advice; it records the maintainer's ruling and
what it rests on.

- Contributors seeing the scans distributes them.
- The export and releases publish the text.
- The Տօնացոյց rests on Calfa's CC BY-NC terms (Phase 12). The Ճաշոց rests on the ruling
  below.

The gate was a written note, recorded here, of who holds rights in the edition, plus either
their permission or the reason none is needed:

1. **Read the book for a notice: done (2026-12-22), none found.** The title page (PDF
   p.5) says the book was printed by order of Patriarch Yeghishe of Jerusalem; its imprint
   reads «Ի տպարանի Առաքելական Աթոռոյ Սրբոց Յակովբեանց, Երուսաղէմ, 1967 — ՌՆԺԶ». It
   shows no copyright notice. There is no preface and no colophon:
   - PDF pp.2–4 and 6 are blank, as are 425–426 and 825–828;
   - each part opens straight into its readings under an engraved headpiece (PDF pp.7 and
     427);
   - the last page of text (PDF p.824, printed 398) ends with an engraved tailpiece.

   A handwritten mark in the top corner of PDF p.3 is most likely a library's shelf or
   accession mark (the maintainer has it).
2. **What could be protected: settled (maintainer, 2026-12-23).** The readings are
   ancient. A 1967 edition might still have held rights in what its editors added: the
   selection and order of the readings, the rubrics, and in some countries the typography.
   On a priest's advice, the Ճաշոց is the church's liturgical text, not authored by its
   publishers, so it is in the public domain. The OCR text copies the words, not the
   typography. The engraved head- and tailpieces (step 1) are in the scans contributors
   see, not in the text.
3. **The publisher:** not asked. The Armenian Patriarchate of Jerusalem owns the St. James
   press. A letter would have settled the question for certain, but the maintainer judged
   it unnecessary given step 2 (2026-12-23).
4. **The scan's own terms: settled.** The maintainer has the scanner's permission
   (2026-12-23). As for the Տօնացոյց, the scanner is not named.
5. **Recorded here** (2026-12-23). The release terms are unchanged: CC BY-NC 4.0, crediting
   the edition.

## Order of work (after R0/R1 settle)

1. **Schema:** built (2026-12-22; section 1, "What was built") and live (2026-12-23).
   - the book key, the composite keys and the region-id helper;
   - the migration: the schema file's last section, run by `init-db`, after a snapshot
     of the live database and a dry run on a copy of it;
   - tests that the Տօնացոյց's ids, exports and accuracy figures don't change.
2. **Bundle v4 and the CLI:** built (2026-12-23; section 2, "What step 2 built"):
   `--book` on `load`, `load-gold`, `load-practice`, `promote-practice`, `export` and
   `refold`. The Տօնացոյց's bundle is unchanged, read as v3 with `book = tonatsoyts`.
   Its schema change drops the `book` defaults (section 1, "The defaults"), in its own PR
   (#178), deployed once the book key's revision was the one running. All live
   (2026-12-23).
3. **Serving by book:** the picker, queue, claims, trust, plants and panels: built and
   live (2026-12-23; #182 and #184; labeler-00040-fmm at ae56e9d). Its provisional rules
   (section 4) are built in #187.
4. **The Ճաշոց's bundle writer, plan file, gold and practice pages,** from its data repo
   (`multi_book_repo.md`, steps 1–3, done first);
   images uploaded; loaded on a dev database and checked page by page. **Built and
   checked on a dev database** (2026-12-23, #192; section 2, "What step 4 built"); the
   plan decided, the audit seed drawn and the bundle rebuilt with it (2026-12-23). It
   waits on the image upload and the practice keys. Its data repo
   was written before the registry named each book's layout: its drop-cap list is now
   `data/drop_caps/chashots-2026.jsonl` (renamed 2026-12-23, bytes kept, so its header
   still says `"layout": "review-2026"` and the drop-cap runs' settings ids hold).
5. **Live** (the licensing gate passed 2026-12-23). Before the Ճաշոց opens to
   contributors trained on the Տօնացոյց, a **requeue command** for the pages a failed
   check lists (section 4, "Provisional rules"): **built** (2026-12-23),
   `labeler.cli requeue-provisional`. Its schema change widens the claim's states and
   adds the `requeue` table; it is live once deployed. Run it with `--execute` only once
   the new revision serves all traffic: the one before would resume a requeued claim
   claimed again by number, and serve the page back to its person.

Running costs: the images add a few cents a month to the bucket. Cloud SQL and Cloud Run
don't change.

## Open questions

- **Does Տօնացոյց trust carry over?** Decided (maintainer, 2026-12-23): no, but someone
  trained on one book practises the next on one page, then a check on their first plants
  in real work (section 4, "Trust and practice are per book").

## Considered and not chosen

- **A separate deployment per book:** it doubles the database, accounts and agreements,
  and the maintainer decided on one database (2026-12-15).
- **Offsetting the Ճաշոց's page numbers** (10000 + PDF page) instead of a book key: a
  cheap migration, but the offset would leak into every id, export and screen.
