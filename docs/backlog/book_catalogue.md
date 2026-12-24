# Many books in the labeler: the registry as the one source, and a book catalogue

**Status: decided 2026-12-24** (maintainer: BA-1 to BA-10 as recommended, and BA-11, a
book not served, as recommended). Built in four PRs beside this plan, PR1 merged as #203
(below, "Order of work").

The maintainer, 2026-12-24: "make sure the labeler app is architected to easily add new
books and make it simple to search and paginate through the books on the UI when we one
day have dozens of books, along with a brief description of each book and its metadata.
Ensure this first, then register the Ժամագիրք."

**The goal:** adding a book takes one entry in `books/books.toml`, plus `books/<id>.py`
when the book needs its own rules (`multi_book_repo.md`). Adding a book needs no change to
the labeler's code and no schema migration.

## Where things stand

Two books are in the labeler (`second_book.md`): the Տօնացոյց and the Ճաշոց. The
Ճաշոց session's live load, 2026-12-24 (815 pages, 72,803 regions, `check_loaded` 0
mismatches, reported by the Ճաշոց session, 2026-12-24; to be recorded in
`second_book.md` by the orchestrator's status PR), put it beside the Տօնացոյց's 183 pages
and 14,127 regions. A third book, the Ժամագիրք Ատենի, is bound in the same volume as the
Տօնացոյց (scan pp.179–452) and is to be registered next (maintainer, 2026-12-24: a
separate book). Registering it as things stand would mean editing these by hand:

| where | what it lists | from the registry? |
|---|---|---|
| `grabar_shared/src/grabar_shared/ids.py` | `BOOKS`, prefix → book; `REGION_SQL`, `REGION_BOOK_SQL` from it | PR1: from the registry; PR2: the generic shape, `REGION_BOOK_SQL` replaced by the key |
| `labeler_app/src/labeler/schema.sql` | `region`'s checks name `ch` and `chashots` (the table's own and the migration's) | no book at all: a generic check and a `book` table (decision 3) |
| `labeler_app/src/labeler/export.py` | `LAYOUTS`, `TITLES`, `PARTS` | yes |
| `labeler_app/src/labeler/cli.py` | `LAYOUT(S)` (the `--book` choices), `OWN_PUBLISHED`, `plan_default` reading `books.toml` by hand | yes |
| `labeler_app/src/labeler/claims.py` | `served_books`: every book with a page loaded | yes: its `status`, with its pages |
| `labeler_app/src/labeler/app.py`, `admin.py` | titles and parts from `export` | yes |
| `labeler_app/src/labeler/bundle.py` | a bundle's book among `ids.PREFIXES` | yes, through `ids` |
| `labeler_app/deploy/Dockerfile`, `deploy.py` | the image has no `books.toml`, hence the copies above | the registry ships in the image (decision 1) |
| `labeler_app/web/` | home's book picker, buttons for two or more books | the catalogue (decision 6) |
| tests | `test_book_ids.py` compares the copies above with the registry | they check the registry itself (decision 7) |

These stay as they are, because they are about the Տօնացոյց as the first book, not a
list of books:

- the unprefixed ids;
- its trust on the contributor's row, and `book_trust.book <> 'tonatsoyts'`;
- v3 bundles;
- every `DEFAULT_BOOK` default.

Three things are already generic: config keys (`<book>:<key>`, so the Ճաշոց's
`chashots:seed`, `chashots:audit_plan`, `chashots:audit_share` and `chashots:groups_from`
are kept exactly as they are), the page images' names (`<book>/page_<N>/render.png`), and
the bundle builder and `check_loaded` (`books.current()`).

## The decisions (maintainer, 2026-12-24, all as recommended)

### 1. The registry ships in the labeler's image (BA-1)

`books/books.toml` stays where it is. A new stdlib module, `grabar_shared.catalogue`, reads
it for the labeler and `ids`. It finds the file from `GRABAR_BOOKS_REGISTRY`
when that is set, and otherwise from the checkout: `grabar_shared` is installed editable
there. The deploy's build folder takes `books/books.toml`, and the Dockerfile copies it to
`/books/books.toml` and sets the variable.

`books/__init__.py` keeps its own reader, for the pipeline's fields (root, layout, rules),
because the engine venvs don't have `grabar_shared`. A test checks the two readers agree.

Not chosen: moving the file into `grabar_shared` as package data. It would be robust in
the image, but the file people edit would leave the place every doc points to.

### 2. The registry is the app's one source of status and metadata (BA-2)

The app reads status and metadata from the registry in its image. Making a book live is
therefore a reviewed PR and a routine deploy, with its history in git. A new book goes
**register (PR) → deploy → load**: until the deploy, the running revision doesn't know the
book's prefix and serves none of its pages.

Not chosen: copying the registry into the database with a sync command (two sources the
app would read), and status in the database alone (no history).

### 3. No book is named in the schema: a `book` table (BA-3)

- **The table:** `book (id text PRIMARY KEY CHECK (id ~ '^[a-z][a-z0-9_]*$'), prefix text
  NOT NULL UNIQUE CHECK (prefix ~ '^[a-z]*$'), added_at)`, with `UNIQUE (id, prefix)`. Its rows come from the registry,
  never from the schema's text. `init-db` (`db.apply_schema`) adds them in its one
  transaction, between the table and the keys that need it, as a parameterized insert:
  no registry value is formatted into SQL. `load` adds its book's the same way. The insert
  is idempotent, and it refuses a book whose prefix differs from the row's, since a prefix
  never changes once ids carry it. A book that leaves the registry keeps its row.
  `catalogue.load()` refuses a book id that doesn't match `^[a-z][a-z0-9_]*$`, as the
  table's check does.
- **Region ids:** a stored generated column,
  `region.prefix = coalesce(substring(region from '^([a-z]+):'), '')`, and a foreign key
  `(book, prefix) → book (id, prefix)`. The region's checks become the shape alone,
  `^([a-z]+:)?p[1-9][0-9]*/[0-9a-f]{16}$`, in the table and in the migration. A region
  whose prefix isn't its row's book's, or no book's, is refused by the key.
- **Every book column:** a foreign key to `book (id)` on `page`, `book_trust`,
  `contributor.book`, `trust_change`, `release`, `practice_set` and `alert`. The tables
  keyed by `(book, page)` already reach `book` through `page`.
- **A new book** is then one `book` row, which `load` writes. It needs no DDL.
- **The fallback** is a `BEFORE INSERT OR UPDATE` trigger instead of the generated column.
  Take it if the dry run (decision 4) takes more than 5 s to apply the schema on the
  local copy (maintainer, 2026-12-24): live's Cloud SQL tier is slower than a fresh local
  copy, so the bound is well under what live could bear. The PR0 review measured 0.5 s on
  88k narrow synthetic rows with no jsonb columns, and the PR2 review 1.6 s on 87k rows as
  wide as live's; the dry run's time on the copy is the one that counts.

The revision before runs on the new schema unchanged. It reads `region`'s columns by
name (its one `SELECT *`, `typo_review.py`'s, takes an extra column), it inserts into
`region` naming its columns, and every book it names has a row.

### 4. The migration (BA-4)

It is the only change to the live schema, and it is PR2's. Its `init-db` is run by the
orchestrator, with the maintainer's yes, in this order:

1. A fresh copy of the live database, taken after the Ճաշոց's load (the load finished
   2026-12-24; the copy is taken when the dry run is run).
2. `init-db` on the copy, timed. Then check:
   - the constraints as Postgres prints them;
   - every table's row count unchanged;
   - the `book` rows exactly `(tonatsoyts, '')` and `(chashots, 'ch')`;
   - the `config` keys unchanged;
   - `check_loaded` passing for the Ճաշոց. For the Տօնացոյց, whose groups
     `check_loaded` can't read (it reads only the Ճաշոց's rule), the per-table row
     digests (every row of every table, over the columns it had before) and the byte
     comparison of each book's export stand in for it: they show the migration changed no
     data (maintainer, 2026-12-24);
   - a dry-run export of each book byte-identical before and after.

   PR2 carries these as a script.
3. An on-demand Cloud SQL backup.
4. `init-db` on the live database.
5. Deploy.

No data is rewritten. The generated column is computed from each region id; it doesn't
change it.

### 5. What a registry entry says (BA-5)

A committed format change to `books/books.toml`:

| field | what | read by |
|---|---|---|
| `title` | the title as printed, in Armenian (`Ճաշոց Գիրք`: the place and year moved out) | catalogue, screen, admin, practice sheet |
| `title_en` | its title in English: a rendering, with the transliteration after it (`Calendar of Feasts (Tonatsuyts)`; maintainer, 2026-12-24) | catalogue, search |
| `description` | English, at most 300 characters | catalogue, search |
| `prefix` | its ids' prefix: lowercase letters, unique, never changed once ids carry it; `""` only for the Տօնացոյց | `ids`, the `book` table |
| `root`, `layout` | as before | `books/`, cli, export |
| `status` | `research` (`load` refuses it; no one is served its pages; admins see it greyed out in the catalogue), `loaded` (admins only), `live` (contributors) | claims, cli, catalogue |
| `language`, `script` | e.g. Classical Armenian (Grabar); Bolorgir | catalogue, search |
| `pages` | `[first, last]`: the PDF pages its text runs on | catalogue |
| `edition` | `{place, press, year}` (`press` optional) | catalogue, search |
| `scan` | `{pdf}`: the PDF's file name. The scanner is never named (`second_book.md`) | catalogue (admins) |
| `licence` | `{state, terms, basis}`: `pending`, `cleared` or `refused`; `basis` cites where it was decided | catalogue (admins), the check below |
| `parts` | optional, `[[first, last, "Part 1"], …]`: the paginations, replacing `export.PARTS` | screen, admin |
| `published` | optional: folders of this repo where the book's answers were published with unprefixed ids, replacing `OWN_PUBLISHED`. Gold leaves them out | `load-gold` |
| `keywords` | optional: search aliases (`Chashots`, `lectionary`) | search |

`catalogue.load()` refuses:

- a book id that doesn't match `^[a-z][a-z0-9_]*$`;
- a missing or unknown field;
- a malformed or repeated prefix;
- any other book with the empty prefix;
- a status off the list;
- `live` without `licence.state = "cleared"`;
- parts that are out of order, overlap, or fall outside `pages`.

Both books in the labeler today are `live` and `cleared`:

- **The Ճաշոց:** `second_book.md`, "Licensing gate", passed 2026-12-23.
- **The Տօնացոյց:** its printed text is in the public domain, and its digitization takes
  Calfa's CC BY-NC terms (`corpus/README.md`, "License"; Phase 12, "Accounts and
  licence").

Books' parts become registry data, a departure from `multi_book_repo.md` ("a book's
pagination is Python in its module"; BA-10). The pagination itself stays in
`books/<id>.py`. The registry gives the labeler only the parts' names and ranges, which
its image can read. A test checks `printed_page` across each part: every page of it is
numbered, from 1 on its first, and the pages just outside it are `None`.

### 6. The catalogue (BA-6)

- **Where:** a `#books` view of the labeling screen, reached from a **Books** link in the
  shared top bar (the UX redesign, #188). The current book's title sits beside the link.
  Home loses the row of buttons: one line says "Working on: ‹title› · Change book ›".
  With one book to show, home is as it is today, with no link and no catalogue.
- **`GET /api/books`:** every book the person may see, with the registry's fields and
  their numbers on it: pages loaded, pages finished in pass A, and their trust on the
  book. `/api/me` keeps `book` and `books` for screens cached from before.
- **Search and paging on the client:** a case-folded substring match (Armenian folds too)
  on the titles, description, edition, language, script and keywords. Results are paged
  with `chrome.js`'s `Pager`, 12 cards to a page, in the registry's order. Paging moves
  to the server only past about 200 books.
- **A card:** the Armenian title, the English title, the edition line and the description.
  Under them, chips for the PDF pages, the parts and the script, a progress bar, and my
  trust on the book. Its button reads "Work on this book" or "Current". Admins also see
  the status and an Admin view link.
- **Who sees what:**
  - contributors see the `live` books with a page loaded;
  - admins see every book, `loaded` ones marked as admins-only, `research` ones greyed out
    with no button.

  Choosing a book stays `POST /api/me/book`. A book in the database that the registry
  doesn't name is served to no one; admins see it marked "unregistered", with a warning
  (BA-11).

```text
┌ Labeling  Books · Տօնացոյց  Admin ─────────────────── Andy ▾ ┐
│ Books                                                       │
│ [ search titles, descriptions, editions …   ]   1–12 of 30 ‹ › │
│ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐          │
│ │ Տօնացոյց      │ │ Ճաշոց Գիրք    │ │ Ժամագիրք      │          │
│ │ Calendar of   │ │ Lectionary    │ │ Book of Hours │          │
│ │ Jerusalem 1915│ │ Jerusalem 1967│ │ Jerusalem 1915│          │
│ │ description … │ │ description … │ │ description … │          │
│ │ pp.453–643 ·  │ │ pp.7–824 · 2  │ │ research      │          │
│ │ ▓▓▓▓░░ 61%    │ │ parts ▓░░ 4%  │ │ (admins only) │          │
│ │ [ Current ]   │ │ [Work on this]│ │               │          │
│ └──────────────┘ └──────────────┘ └──────────────┘          │
└─────────────────────────────────────────────────────────────┘
```

### 7. The tests (BA-7)

- The registry's tests check the registry itself: prefixes unique and well formed, the
  Տօնացոյց's empty, and the two readers in agreement. `export` and `cli` keep no table of
  books for a test to compare.
- The schema's test checks the generic shape and the `(book, prefix)` key as Postgres
  prints them, and that `labeler_app/src/labeler/schema.sql` names no book but the
  Տօնացոյց (the book key's old defaults): the book rows come from the registry.
- The labeler's tests add a third book, a fixture registry with `GRABAR_BOOKS_REGISTRY`.
  Nothing should be per book by accident: the third book is served when `live` and hidden
  when `loaded` or `research`, its regions are checked by the key, and it shows in the
  catalogue.
- A test pins that the Տօնացոյց and the Ճաշոց, both served today, stay served.

### 8. A book in the database but not served (BA-11)

Decided by the maintainer, 2026-12-24, as recommended:

- **What is served:** a book is served to contributors only if it is `live` in the
  registry and has pages loaded. Admins are also served `loaded` books (decision 5).
- **A book the registry doesn't name** is served to no one, admins included. The admin
  view marks it "unregistered", with a warning (PR1), and so does PR3's catalogue.
- **A book that drops out of `live`:** no new pages or practice sets on it are handed out.
  A page someone already holds can still be saved and submitted until its hold lapses, so
  no typing is lost. An open practice set pauses rather than fails: its finished pages and
  their results are kept.
- **The practice page open when its book left `live`** is paused, kept as it was
  (maintainer, 2026-12-24; PRACTICE-PAUSE, stacked on PR2):
  - it pauses when its contributor chooses, or starts practice on, another book. Until
    then it stays open and can be finished, as a held page can. A paused page takes no
    saves, and it doesn't count against `practice_attempt_one_active`, so its contributor
    can practise or label on another book;
  - it is the same try: its lines, plants and saves are kept, and it counts toward the
    set's verdict only once it is finished;
  - while the book is away, home says the practice on it is paused and the page is kept.
    Once it is served again, home says "Choose ‹title› to pick it up", and the book's
    practice card offers "Pick up page N where you left it"; that button resumes it, and
    choosing the book alone doesn't;
  - at most one paused page per contributor and book (a partial unique index), so several
    across books;
  - a trust change, a ruling that reopens the set, or the set's verdict stops it, as each
    stops an open page now. It has no expiry: if the book never comes back, it waits.
- Tests pin each of these: the serving rules in PR1, the paused page in PRACTICE-PAUSE
  (#206).

## Order of work (BA-8; all squash merges)

| PR | branch | base | what | live step |
|---|---|---|---|---|
| PR1, #203 (merged 55d9688) | `feat/book-catalogue` | `main` | `grabar_shared.catalogue`; the registry's fields for both books; `ids` from the registry; export, cli, claims, app and admin read it; the status gate and BA-11's serving rules; the registry in the image | a routine deploy |
| PR0, #202 | `docs/book-catalogue` | `main` | this plan | none |
| PR2, #204 | `feat/book-table` | `main` | the `book` table, the generated column and the keys; `apply_schema` and `load` write the books; the dry-run script | decision 4, with the maintainer's yes |
| PRACTICE-PAUSE, #206 | `feat/practice-pause` | `feat/book-table`, retargeted to `main` after #204 merges | BA-11's paused practice page: the `paused` attempt state and its index, the home line, "Pick up page N" | rides PR2's live step: one dry run, one backup, one `init-db` |
| PR3, #205 | `feat/book-catalogue-ui` | `main` | `GET /api/books`, the `#books` view, the top bar's link, home's line | a routine deploy |

They land in the order of #202's Stack section, and no book leaves `live` until
PRACTICE-PAUSE is deployed. A stacked PR is retargeted to `main` before its base branch is
deleted. Registering the Ժամագիրք comes after them (ZH-REG): one registry entry (id
`zhamagirk`, prefix `zh`: maintainer, 2026-12-24), `status = "research"`, and
`books/zhamagirk.py`.

## Considered and not chosen

- **A per-book CHECK rendered from `ids` at `init-db`:** no hand edit, but still a DDL
  change per book, and a scan of `region` under its lock each time.
- **Only a generic shape check, with the prefix's book checked by the app:** the smallest
  migration, but the database would no longer refuse a region of the wrong book.
- **A `part` per page in the bundle and the `page` table:** a bundle format change and a
  schema change for what is a display name.
- **Paging on the server:** not needed for dozens of books (about 25 KB for 50); reopened
  past about 200.
