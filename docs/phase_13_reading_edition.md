# Phase 13 — the reading edition: a normalized text linked to the scans

**Status:** decided 2026-12-16 (D0–D6 as recommended, maintainer); step 2 built (`edition/`) · **Created:** 2026-12-15 · **Owner:** maintainer
**Depends on:** the line ids and layout of Phase 9 (`data/verified_lines/`, the region
store); a text export of Phase 12 (the machine draft `machine-draft-1` now, each release
later). It does **not** depend on Phase 12's gate: every build is remade from the latest
export, so the work can start on the machine draft and follow the releases.
**Feeds:** a public reader at `ocr.andylitalo.com` and an embeddable module other sites
can use (e.g. the ACHRCT Companion); a TEI export for scholars; later, the English
translation, and further printings of the Տօնացոյց as additional sources.

## Goal

A scholar reads the Տօնացոյց as continuous text, with words whole again, abbreviations
expanded and the print's errors corrected. Any word can be clicked to show the line of
the scan it was read from, boxed, with the page around it. Characters the edition added
or changed are marked and link to the printed word they came from. The text can be shown
as printed (line by line) or normalized, and later with an English translation beside
it. A button sends us a correction.

Until now the plan stopped at the citable corpus. Roadmap W1 says the original scan lines
must stay reachable from every entry, and that "the UI itself is out of scope"
(`docs/backlog/citable_corpus_roadmap.md`, rulings on §5). This phase is that UI, plus the
normalization it needs. It takes over the "dehyphenated entry-level text" of the backlog's
entry item (`docs/backlog/README.md`).

## What can start now, and why it is safe

The machine draft is public (`corpus/book.grabar.draft.md`, 14,127 lines). Line ids are
permanent (Phase 9, "Stable line ids"). So everything below is built against **line ids
and a release's line text**, and rebuilt by code when a new release comes out. Nothing
here touches the labeler's hot paths. Two rules keep this phase from interfering with
Phase 12:

- **The reader serves exports only** (the draft, then releases), never live labeler
  state. A live view of corrected text would show the plants and the known-answer checks'
  answers, the same reason the snapshot is admin-only (Phase 12, "Download a snapshot").
- **Maintainer time is the scarce input.** R0 labeling comes first. The steps that need
  the maintainer's rulings (the abbreviation list, the typo calls) are batched so they
  take one sitting each, and they can wait without blocking the code.

AGENTS.md's gated model says no code for phase N+1 before phase N's gate. This phase
runs **beside** Phase 12, not after it, by the maintainer's yes (D0, 2026-12-16).

## Size of the work (counted on `machine-draft-1`, 2026-12-15)

- **Line-end hyphens:** 3,551 of 14,127 lines end in `֊` (25%). Each is a join, unless
  the hyphen belongs to a compound that is written with one (`ԱՐՔ-ԵՊԻՍԿՈՊՈՍԻ`, p454).
- **Words ending in `․`:** 16,913 tokens of 1,269 distinct forms. Most are not
  abbreviations to expand: verse marks (`վ․`, 1,499), Armenian numerals (`Ա․`, `ԺԲ․`),
  tone codes (`դձ․`, `ԱԿ․`; 4,268 tokens) and words followed by the middle stop
  (`տէր․`). The ones to expand are titles and words: weekdays (`Բշ․`, `Գշ․`, `Եշ․`),
  `Կիր․`, `Համբ․`, `Ալէ․`, `Սաղ․`, `Մեսե․` (102), scripture books (`Ղուկ․`, `Յովհ․`,
  `Մատթ․`, `Եսայ․`, `Մարկ․`). The forms vary (`Մեսե․`, `Մեսեդ․`, `Մեսեդի․`), and the
  same `․` is also punctuation, so the list is decided by form, and the ambiguous ones
  token by token.
- **Print errors:** `corpus/TYPOS.md`, and the typo marks the labeler collects with the
  maintainer's verdicts (Phase 12, "Typos in the print").
- About 409k characters of line text.

## Decisions (maintainer, 2026-12-16)

Each was put with a recommendation first; the maintainer accepted all seven as
recommended.

- **D0. Run beside Phase 12.** Recommended: yes, steps 1–5 now, on the machine draft.
- **D1. What "normalized" means.** Recommended: an editorial reading text in **the print's
  own classical orthography**: words joined across lines, abbreviations expanded, print
  errors corrected. Not a modernized or reformed spelling (that could be a third view
  later), and punctuation left as printed.
- **D2. Which abbreviations to expand.** Recommended: expand titles, weekdays, hymn and
  service words (`Մեսե․`, `Ալէ․`, `Համբ․`, `Կիր․`) and scripture books. Leave Armenian
  numerals, verse marks and tone codes as printed, with a gloss on hover (`ԺԲ․` = 12;
  `դձ․` = its tone), since they are notation and their expansion would be longer than
  the text around them.
- **D3. Print errors and grammar.** Recommended: correct only what the maintainer rules a
  typo (the labeler's `typo` verdicts and `TYPOS.md`). A model may *propose* grammar
  errors, but none is applied without a ruling. "Fluent but wrong" is the main risk to a
  citable text (roadmap, "Risks").
- **D4. Public page images.** The labeler's images are private, behind signed URLs for
  signed-in users. A public reader needs public images. Recommended: a separate public
  set made from the same renders (WebP, two sizes, plus optional static IIIF tiles) on
  Firebase Hosting or a public bucket behind its CDN. The scans are public domain and
  used with the scanner's permission (roadmap §4.6.1). The labeler's bucket stays
  private.
- **D5. Who may send a correction.** Recommended: anyone, with a consent checkbox for
  CC BY-NC 4.0 (as the contributor agreement, #148, gives for labelers), an optional
  email, and App Check or a captcha plus a rate limit; signed-in labelers send it under
  their account. A correction to the transcription becomes a labeler **report** (the
  route and table exist: Phase 12, "Report a line outside the package"): the line becomes
  `flagged` and goes to a second person, and it never counts toward the audit.
  Corrections to the normalization or the translation go to this phase's review queue.
- **D6. Where the code and data live.** Recommended: the build in `edition/` (Python, a uv
  workspace member using `grabar_shared`), the client in `reader_web/` (plain ES modules,
  no framework, as `labeler_app/web/`). Human decisions (the lexicon, rulings, the
  sources list) are committed. Each build's generated tables go to GCS with a manifest
  (AGENTS.md, "Data storage"), and the readable products (`corpus/book.grabar.reading.md`,
  the TEI file) are committed in a data PR. Corrections land in the labeler's Cloud SQL
  database, which costs nothing extra.

## The design

### Layers, and how they link

```
reading text (an edition)  ──segments──▶  line text (a release of one source)
        │                                        │ line id, character offset
   translation segments                          ▼
                                      layout line ──▶ region (polygon) ──▶ page image
                                      (line id)       (region id, append-only)  (render size)
```

1. **Page images**, per source: page number, printed number, the render's size and
   sha256.
2. **Layout**: line id → region → polygon, in a named layout (`review-2026`). Exists.
3. **Line text**: each line's text in a release, as printed (diplomatic). Characters are
   addressed as *(source, release, line id, offset)*.
4. **Reading text**: one string per unit (a section now, an entry once entries exist),
   cut into **segments**. A segment maps a span of the reading text to a span of one
   line's text with an operation:

   | op | reading span | line span | example |
   |---|---|---|---|
   | `copy` | the same characters | the characters | most text |
   | `break` | a space (or a newline between blocks) | empty, at the end of the line it ends | the break between two lines |
   | `join` | empty | the line-end `֊` | `սաղ֊` + `մոս` → `սաղմոս` |
   | `insert` | the added characters | the abbreviated word (the anchor) | `Մեսե․` → `Մեսե` + **`դի`** |
   | `delete` | empty | the dropped characters | the `․` of `Մեսե․` |
   | `correct` | the intended reading | the printed word | a typo the maintainer ruled |

   A `join` replaces the `break` it stands in for, so a joined word has no space. Each
   segment carries its rule or decision and a status (`auto`,
   `reviewed`, `disputed`). This is the "each character marked with page and line, and
   whether it was added or changed" the plan asked for, stored as runs instead of 409k
   rows. The client expands it to one entry per character, so a click is one lookup.
5. **Translation**: English segments, each aligned to a span of the reading text (one
   sentence, ending at `։`). Lines follow through the reading text, so the alignment is
   exact at the sentence and approximate at the line ("roughly", as asked).

Invariants, each a test over the whole book:

- Every character of the reading text resolves to at least one (line, offset).
- Applying the segments backwards (drop `insert` and `break`, undo `correct`, restore
  `delete` and `join`) reproduces every line's text exactly, in reading order. So the
  normalized text can never lose a character of the print.
- A word whose characters come from two lines (a join) resolves to both, and the viewer
  boxes both, across a column or page break.

### Why standoff, and where XML, IIIF and HTML come in

The canonical form is **standoff**: the line text plus segments pointing into it by
offset, as tables. Not inline markup, because the hierarchies overlap: a word crosses a
line, a column and a page; an entry crosses pages; a second printing has other pages and
lines altogether. An XML or HTML document can hold only one tree, and every other
hierarchy has to be broken up to fit in it. Offsets can hold any number. It also keeps
committed data as one record per line, as AGENTS.md asks.

The standard formats are made **from** these tables:

- **TEI P5 XML**, the export scholars expect: `<facsimile>` with a `<zone>` per line;
  `<pb/>`, `<cb/>` and `<lb/>` as milestones whose `@facs` points at the zones; a joined
  word as `սաղ<pc force="weak">֊</pc><lb break="no" facs="#p458.003"/>մոս`; expansions as
  `<choice><abbr>Մեսե․</abbr><expan>Մեսե<ex>դի</ex></expan></choice>`; typos as
  `<choice><sic>…</sic><corr>…</corr></choice>`; other printings as `<app>`/`<rdg wit>`.
  TEI's milestones are its own answer to the overlap problem, so the export loses nothing.
- **IIIF**: a Presentation 3 manifest per source with each line as a W3C Web Annotation
  on its page (a polygon `SvgSelector` and an `xywh` fragment). Viewers such as Mirador,
  and the Companion's own scan viewer, can then show our boxes without our code.
- **HTML** is generated in the browser, never stored: a `<span>` per word with its
  index, and the segments in memory for the lookup.

### Robust to changes in the boxes

- **The text never holds coordinates.** A reading character points to (line id,
  offset); the line id points to a region through the layout; the region holds the
  polygon. A re-verified box changes one row of the layout and nothing in the text
  layers.
- **Line ids are permanent** (Phase 9): a reshaped line keeps its id; a split or merge
  retires the old id with `superseded_by`. A `line_lineage` table carries that, and a
  link to a retired id is followed to its successors (all of them are boxed).
- **The region store is append-only**, so a release resolves to the boxes it was read
  from ("as read"), and to the current box too when the two differ.
- **Coordinates are in render pixels with the render's size recorded** (the layout already
  records `render.width` and `height`). If the renders are remade at another resolution,
  the boxes are scaled, as `region_keyed_data.md` already requires for the hash.
- **Text changes between releases are re-anchored, never guessed.** The segments are
  rebuilt by code. The human decisions (a per-token expansion, a ruled typo, a join
  overridden) are stored with the line id, the word index and the quoted words, as the
  labeler anchors typo marks; on a rebuild they re-anchor by difflib over the words. One
  whose words are gone goes to an orphans list for review, never applied elsewhere.
- **Citations don't move.** Each build is served from its own path
  (`/v/<edition id>/…`), and each line and unit carries the sha256 of its text, so a
  citation of a line in one release still resolves later, and a changed text is
  detectable.

### More than one source

The book we have is one printing: the fourth Jerusalem printing, 1915, of Simeon of
Yerevan's arrangement (`docs/backlog/edition_date.md`). Earlier
printings (Etchmiadzin 1774–75, Jerusalem 1868) have other pages and other line breaks,
and the 1915 editors changed spelling, numerals and reference forms. The design keeps
them apart and links them through the work, not through pages:

- **A source** (a witness) is a printing and its scan. Pages, images, layouts, line ids,
  line text and releases all belong to a source. Line ids get a source prefix
  (`J1915:p458.003`); a bare `p458.003` stays valid as `J1915`'s, so nothing published
  breaks.
- **The units are the work's**, not a source's: volume → section → entry, with the
  natural keys of `docs/backlog/book_structure.md`. Each source maps its own lines to the
  units.
- **An edition has one base source** (the copy text), whose reading text the reader
  shows. Each other source is linked to it in two steps: by unit (structural, exact),
  then within a unit by collating the normalized texts word by word (automatic, marked
  approximate). A click then shows the base source's line, and "also in" each other
  printing's line, with its own scan.
- Where the sources differ, the collation gives the variants (TEI `<app>`). An apparatus
  in the reader is out of scope for now; the table is there for it.

Adding a source is mostly work this project has done once already: a scan, a layout
review (Phase 9's tools), OCR and correction (Phases 11–12). Only the collation step is
new.

### Schema

Relational, written for Postgres (it loads into SQLite too). Built and published per
edition; the reader reads static files made from it (below). Corrections live in the
labeler's database.

```sql
-- sources and their scans ------------------------------------------------------------
CREATE TABLE source (
  source_id    text PRIMARY KEY,          -- 'J1915'
  title        text NOT NULL,             -- the printing as cited
  place        text, printed_year int, printing text,   -- 'Jerusalem', 1915, '4th'
  scan_note    text,                      -- provenance, permission (no private names)
  license      text NOT NULL              -- of the images and the transcription
);

CREATE TABLE page (
  source_id    text REFERENCES source,
  page         int,                       -- the project's page (PDF page for J1915)
  printed      text,                      -- the number printed on it, if any
  volume       text,
  image_path   text NOT NULL,             -- the public image, relative to the image root
  render_w     int NOT NULL, render_h int NOT NULL,
  render_sha256 text NOT NULL,
  PRIMARY KEY (source_id, page)
);

-- layout: line id -> region -> polygon ---------------------------------------------
CREATE TABLE layout (
  source_id    text REFERENCES source,
  layout_id    text,                      -- 'review-2026'
  sha256       text NOT NULL,             -- of the layout files read
  PRIMARY KEY (source_id, layout_id)
);

CREATE TABLE region (                     -- append-only, as data/regions/
  source_id    text,
  region_id    text,                      -- 'p458/c54f054092dd8e2a'
  page         int NOT NULL,
  boundary     jsonb NOT NULL,            -- [[x, y], ...] in render pixels
  bbox         int[4] NOT NULL,
  PRIMARY KEY (source_id, region_id),
  FOREIGN KEY (source_id, page) REFERENCES page
);

CREATE TABLE layout_line (
  source_id    text, layout_id text,
  line_id      text,                      -- 'p458.003', permanent
  region_id    text NOT NULL,
  page         int NOT NULL,
  ord          int NOT NULL,              -- reading order on the page
  kind         text NOT NULL,             -- body | title | running_head | page_number | ornament
  PRIMARY KEY (source_id, layout_id, line_id),
  FOREIGN KEY (source_id, layout_id) REFERENCES layout,
  FOREIGN KEY (source_id, region_id) REFERENCES region
);

CREATE TABLE line_lineage (               -- splits and merges (Phase 9's superseded_by)
  source_id    text,
  old_line_id  text, new_line_id text,
  relation     text NOT NULL,             -- split | merge
  PRIMARY KEY (source_id, old_line_id, new_line_id)
);

-- the text of a release ------------------------------------------------------------
CREATE TABLE release (
  source_id    text, release_id text,     -- 'machine-draft-1'
  kind         text NOT NULL,             -- draft | release
  layout_id    text NOT NULL,
  exported_at  timestamptz NOT NULL,
  certainty    jsonb,                     -- the export's certainty.json
  sha256       text NOT NULL,             -- of the export's files
  PRIMARY KEY (source_id, release_id)
);

CREATE TABLE line_text (
  source_id    text, release_id text, line_id text,
  text         text NOT NULL,             -- as printed, by the Phase 12 text rules
  sha256       text NOT NULL,
  status       text NOT NULL,             -- machine | single | verified | resolved
  PRIMARY KEY (source_id, release_id, line_id)
);

-- the work's units, shared by every source -----------------------------------------
CREATE TABLE unit (
  unit_id      text PRIMARY KEY,          -- 'vol1/s02', later an entry's natural key
  parent_id    text REFERENCES unit,
  kind         text NOT NULL,             -- volume | section | entry
  ord          int NOT NULL,
  title        text
);

CREATE TABLE unit_line (                  -- which lines of a source make up a unit
  unit_id      text REFERENCES unit,
  source_id    text, line_id text,
  ord          int NOT NULL,
  PRIMARY KEY (unit_id, source_id, line_id)
);

-- normalization: human decisions (committed) and rules ------------------------------
CREATE TABLE norm_rule (                  -- a lexicon entry or a class of edits
  rule_id      text PRIMARY KEY,          -- 'abbr:Մեսե․', 'join:default', 'typo:TYPOS-1'
  kind         text NOT NULL,             -- join | expand | correct
  pattern      text, replacement text,
  scope        text NOT NULL,             -- form (every token) | token (per decision)
  decided_by   text, decided_at date, note text
);

CREATE TABLE norm_decision (              -- one token's ruling, anchored by words
  decision_id  text PRIMARY KEY,
  source_id    text, line_id text,
  word         int NOT NULL, count int NOT NULL,
  quoted       text NOT NULL,             -- the words as printed, to re-anchor
  rule_id      text REFERENCES norm_rule,
  replacement  text,                      -- null: leave as printed
  decided_by   text, decided_at date, note text
);

-- an edition: the reading text and its segments -------------------------------------
CREATE TABLE edition (
  edition_id   text PRIMARY KEY,          -- 'reading-1'
  base_source  text NOT NULL,
  base_release text NOT NULL,
  lexicon_sha256 text NOT NULL,           -- the committed decisions it was built from
  inputs       jsonb NOT NULL,            -- sha256 of the release, layout, sections, sources
  code_commit  text,                      -- '-dirty' when the checkout had changes
  FOREIGN KEY (base_source, base_release) REFERENCES release
);

CREATE TABLE reading (
  edition_id   text REFERENCES edition,
  unit_id      text REFERENCES unit,
  text         text NOT NULL,
  sha256       text NOT NULL,
  PRIMARY KEY (edition_id, unit_id)
);

CREATE TABLE segment (
  edition_id   text, unit_id text, seq int,
  r_start      int NOT NULL, r_end int NOT NULL,   -- span of reading.text (empty for join, delete)
  op           text NOT NULL,             -- copy | break | join | insert | delete | correct
  source_id    text NOT NULL, line_id text NOT NULL,
  l_start      int NOT NULL, l_end int NOT NULL,   -- span of line_text.text (the anchor for insert)
  rule_id      text, decision_id text,
  status       text NOT NULL,             -- auto | reviewed | disputed
  PRIMARY KEY (edition_id, unit_id, seq),
  FOREIGN KEY (edition_id, unit_id) REFERENCES reading
);

CREATE TABLE witness_link (               -- another source's line for a span of the reading
  edition_id   text, unit_id text,
  r_start      int, r_end int,
  source_id    text, line_id text,
  l_start      int, l_end int,
  method       text NOT NULL,             -- unit | collation
  score        real,
  PRIMARY KEY (edition_id, unit_id, r_start, source_id, line_id)
);

-- translation ------------------------------------------------------------------------
CREATE TABLE translation (
  translation_id text PRIMARY KEY,
  edition_id   text REFERENCES edition,
  lang         text NOT NULL,             -- 'en'
  made_by      text NOT NULL,             -- the model and prompt version, or a translator
  license      text NOT NULL,
  built_at     timestamptz NOT NULL
);

CREATE TABLE translation_segment (
  translation_id text REFERENCES translation,
  unit_id      text, seq int,
  text         text NOT NULL,
  r_start      int NOT NULL, r_end int NOT NULL,   -- the reading text it translates
  alignment    text NOT NULL,             -- sentence | rough
  PRIMARY KEY (translation_id, unit_id, seq)
);

-- corrections from readers (in the labeler's database) ------------------------------
CREATE TABLE reader_correction (
  id           bigserial PRIMARY KEY,
  created_at   timestamptz NOT NULL DEFAULT now(),
  layer        text NOT NULL,             -- transcription | normalization | translation | box
  edition_id   text, unit_id text, r_start int, r_end int,
  source_id    text NOT NULL, release_id text NOT NULL, line_id text NOT NULL,
  shown_text   text NOT NULL,             -- what the reader saw
  suggested    text NOT NULL,
  note         text,
  contributor  text,                      -- a signed-in labeler, else null
  email        text,                      -- optional; private, never exported
  consent      boolean NOT NULL,          -- CC BY-NC 4.0
  origin       text,                      -- the embedding site
  status       text NOT NULL DEFAULT 'new',   -- new | reported | accepted | rejected
  report_id    bigint                     -- the labeler report it became, if any
);
```

Sizes: about 14k lines, 15k regions, ~40–60k segments per edition (one `copy` per line
plus ~3.5k joins plus the expansions). The committed decisions are a few hundred rules
and a few thousand token rulings at most.

### Normalization: how the text is built

Deterministic code over the release's lines, in reading order (the layout's `ord`,
columns and pages included), with the committed rules and decisions as its only other
input. A model never writes the reading text directly.

1. **Units.** Sections now (`data/sections/sections.csv`, 47 sections); entries when
   `book_structure.md`'s entry enumeration is built. Running heads, page numbers and
   ornaments stay in the "as printed" view only. p.641 (the Paschal table) is shown as a
   table and not normalized.
2. **Joins.** A line ending in `֊` after a letter is joined to the next body line's first
   word, the hyphen dropped, unless the joined form is on the compound list or a
   decision says otherwise. Candidate compounds are found by looking the joined form and
   the hyphenated form up in the corpus and the Grabar Bible texts (as F does). Lines
   without a hyphen are never joined.
3. **Abbreviations.** The lexicon (`norm_rule`, `scope` = form) expands a form wherever
   it stands. Forms that are ambiguous (a word followed by the middle stop; a form that
   expands two ways) need a token decision; until then they stay as printed. A model
   proposes the lexicon from the 1,269 forms with their contexts; the maintainer rules on
   each form, in one sitting. Seed: the roadmap's W3 tables (tone codes, weekdays,
   scripture books).
4. **Print errors.** Each `typo` verdict from the labeler's export (`typos.jsonl`) and
   each `corpus/TYPOS.md` entry becomes a `correct` segment, with the verdict as its
   decision. Proposals from a model or from F's checks go to the same review, never
   straight into the text.
5. **Checks** before publishing: the invariants above; every rule and decision used or
   listed as unused; orphans listed.

### The reader module

- **A Web Component**, one ES module with no dependencies: `<grabar-reader
  unit="vol1/s02" view="normalized|printed" translation="beside|off">` and
  `<grabar-scan line="p458.003">`. Shadow DOM keeps the host's styles out; colours and
  fonts are CSS custom properties, so the Companion can match its own look. It emits
  events (`grabar-word`, `grabar-line`) so a host with its own scan viewer can use it.
  An `<iframe>` page wrapping the same component serves hosts that want no script.
- **The text.** "Normalized" shows paragraphs per unit; added characters are lighter,
  corrected words dotted-underlined, and a hover says what changed (`expanded from Մեսե․,
  p458.003`). "As printed" shows the lines as on the page, with page and column marks.
  The page numbers sit in the margin as pills, as in the Companion's readings view.
  The choice is kept in `localStorage`.
- **A click on a word** opens the scan panel: the page image, the line's polygon boxed,
  scrolled so the line sits with a few lines of context above and below (as the labeler's
  context view), with zoom, pan, Focus, a grey-scan toggle, ← Page → to move through the
  source, and "Back to the text". A joined word boxes both lines (and both pages). An
  added character opens the line of the word it was expanded from. With other sources,
  the panel has a tab per printing.
- **Translation**, when there is one: "Beside" puts each English sentence level with its
  Grabar sentence; hovering one highlights the other and its lines.
- **Correct this**: a form with the line image, the text shown, a box for the
  suggestion, which layer it concerns, a note, an optional email and the licence
  checkbox. It posts to the labeler's service (`POST /api/public/corrections`, CORS
  allowed for the reader's hosts).
- **Licence and credit** on every view, as `corpus/LICENSE` requires: CC BY-NC 4.0,
  grabar-ocr, "OCR by Calfa (hye-calfa-n, paddle-calfa-tiny)", and the release's
  estimate (the draft is unreviewed).

### Serving

The text changes only with a release, so the reader is static: per unit,
`/v/<edition>/units/<unit>.json` (the line text, the reading text, the segments, the
translation); per page, `/v/<source>/pages/<page>.json` (the image path, size, and each
line's polygon); and the public images. All on Firebase Hosting, which already serves
`ocr.andylitalo.com`: a CDN, no cold start, no database read per view. A whole section
is a few hundred KB. Search over the reading text can run in the browser at this size.
Only corrections need the server.

## Order of work

Each step is a PR (code and data split as AGENTS.md asks). Steps 1–5 can start now.

1. **This plan**, with D0–D6 decided (2026-12-16).
2. **The backbone** (`edition/`): load a release export and the layout into the tables;
   units from sections; reading text = the lines joined with spaces, every segment a
   `copy` or a `break`. The invariants as tests. Built on `machine-draft-1`. Already
   gives click → line → box. **Built** (`edition/`, see its README;
   `python -m edition build`): it reads a labeler export, or the committed draft book
   since the draft's per-page export wasn't kept, and writes the tables, the reader's
   static files and a report into a new folder. An edition records the hashes of its
   inputs and the code commit instead of a build time, so the same inputs give the same
   bytes. On `machine-draft-1`: 14,127 lines in 47 sections, 422,939 characters, 14,127
   `copy` and 14,080 `break` segments; p.641's 582 lines are listed as without text.
   About 17 MB of tables and 7 MB of reader files, so nothing is published yet: the
   tables go to GCS with the first published edition (D6). Found on the way:
   - The layout marks no line kinds (running heads, titles): every `layout_line` is
     `body` until the layout records them; `section_titles` holds Vol II's taregir
     letters, not line ids.
   - `review-2026`'s files record no splits or merges (`superseded_by` is in the review
     files), so `line_lineage` is empty until a layout records them.
   - A section's reading is one paragraph for now; paragraph breaks (a `break` of
     `\n`) come with step 3, from line geometry (a line that stops well short of its
     column).
3. **Joins.** The join rule, the compound list, and a sample check against the images
   (gate below).
4. **The reader**, against step 2–3's files: the component, the scan panel, both views,
   on a local page with local renders; then the public images (after D4) and
   `ocr.andylitalo.com/read/`.
5. **The lexicon**: the model's proposals, the maintainer's rulings in one sitting, the
   `insert`/`delete` segments; the token decisions after.
6. **Corrections**: the public route and the form, writing `reader_correction` and
   reports. A labeler PR, after R2 if the maintainer prefers fewer changes during R0.
7. **Print errors**, from the typo verdicts in the first release export with human text,
   and `TYPOS.md`.
8. **TEI and IIIF exports.**
9. **Entries as units**, when `book_structure.md`'s enumeration is built.
10. **Translation**: per unit, sentence by sentence from the reading text; a paid run,
    costed and approved before it runs; displayed Beside.
11. **A second source**: its scan, layout review, OCR and correction, then the
    collation into `witness_link`.

Each new release rebuilds steps 2–7 automatically, with an orphans report.

## Gate

- The invariants hold on the whole book: every reading character resolves to a line;
  the segments reproduce every line's text exactly.
- **Joins:** on a random sample of 100 joins and 100 line ends left unjoined, checked
  against the images, no wrong join, and every miss listed.
- **Expansions:** every applied expansion comes from a ruled form or a token decision;
  none on an ambiguous form without one; a random 50-token sample confirmed against the
  images (roadmap W3's gate).
- **Links:** 100 random words, split across both volumes and including joined words at
  column and page breaks, each open the right line, boxed.
- **Rebuild:** a rebuild on a later release keeps every decision or lists it as an
  orphan.
- **Embedding:** the component works on a test page from another origin, and a
  correction sent from there arrives.

## Risks

- **Wrong joins and expansions look right.** Mitigated by the round-trip invariant (the
  print is always one click away), the sample checks, and "leave as printed" as the
  default for anything ambiguous.
- **Maintainer time.** The rulings compete with R0 labeling. Batched; the code doesn't
  wait on them.
- **Public images and bandwidth.** Two sizes, CDN caching, and a budget alert; signed
  URLs stay possible if abuse appears.
- **Spam corrections.** Captcha or App Check, rate limits, and the report path, which
  never trusts one person's edit.

## Out of scope

A modernized spelling view; an apparatus of variants in the reader; editing in the
reader; accounts beyond the labeler's; mobile layouts beyond a readable single column;
serving live labeler state.

## Status edits for the orchestrator's status PR

Owned by the orchestrator (AGENTS.md, "Status has two owners"), once this plan is
accepted: add Phase 13 to AGENTS.md's phase list; add an "edition" track beside
"correct → derive" in `docs/backlog/README.md`'s staged order, and point its entry row's
"dehyphenated entry-level text" here.
