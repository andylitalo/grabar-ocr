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

- **The reader serves what is published, and nothing more:** the machine draft now, each
  release as it comes, never live labeler state. It shows exactly what the published
  export shows, so it carries the exposure the draft already has: a line not yet reviewed
  shows its machine text, which a contributor could compare with a planted prefill or a
  known-answer item, and a released page shows pass A's text to a pass-B reviewer
  (Phase 12, "What is public, and what we trust", and "Download a snapshot", points 1, 2
  and 4). Contributors are trusted not to consult it while
  labeling, as with the draft, and the labeling screen has no link to it. A live view
  would add the corrections the draft lacks, the reason the snapshot is admin-only.
- **Maintainer time is the scarce input.** R0 labeling comes first. The steps that need
  the maintainer's rulings (the abbreviation list, the typo calls) are batched so they
  take one sitting each, and they can wait without blocking the code.

AGENTS.md's gated model says no code for phase N+1 before phase N's gate. This phase
runs **beside** Phase 12, not after it, by the maintainer's yes (D0, 2026-12-16).

## Size of the work (counted on `machine-draft-1`, 2026-12-15)

- **Line-end hyphens:** 3,551 of 14,127 lines end in `֊` (25%). The text rules fold
  every hyphen at a line end after a letter to `֊` (Phase 12, "Text rules"), so the
  transcription can't tell a word broken at the line end from a compound written with a
  hyphen that breaks there: only the compound list can. Each is a join unless the list
  says otherwise. (`ԱՐՔ-ԵՊԻՍԿՈՊՈՍԻ`, p454, is such a compound, but mid-line, with an
  ASCII `-`; step 3 found 14 line-end hyphens whose halves are both words, to rule on.)
- **Words ending in `․`** (a run of Armenian letters followed by `․`): 17,984 tokens of
  1,721 distinct forms. (Split on spaces instead: 23,293 tokens of 1,808 forms, counting
  Arabic numerals such as `1․`, 472 tokens.) Most are not abbreviations to expand: verse
  marks (`վ․`, 1,504), Armenian numerals (`Ա․`, `ԺԲ․`), tone codes (`դձ․`, `ԱԿ․`: `ա`–`դ`
  then `ձ` or `կ`, in either case; 4,270 tokens) and words followed by the middle stop
  (`տէր․`). The ones to expand are titles and words: weekdays (`Բշ․`, `Գշ․`, `Եշ․`),
  `Կիր․`, `Համբ․`, `Ալէ․`, `Սաղ․`, `Մեսե․` (102), scripture books (`Ղուկ․`, `Յովհ․`,
  `Մատթ․`, `Եսայ․`, `Մարկ․`). The forms vary (`Մեսե․`, `Մեսեդ․`, `Մեսեդի․`), and the
  same `․` is also punctuation, so the list is decided by form, and the ambiguous ones
  token by token.
- **Print errors:** `corpus/TYPOS.md`, and the typo marks the labeler collects with the
  maintainer's verdicts (Phase 12, "Typos in the print").
- About 409k characters of line text (423k in the reading text, with the breaks).

## Decisions (maintainer, 2026-12-16)

Each was put with a recommendation first; the maintainer accepted all seven as
recommended. The reviews of this plan (A) and of step 2 (#157; B) raised seven more,
decided the same day, also as recommended:

- **A1. Hosting.** The reader and `/v/` on a second Firebase Hosting site, on a
  subdomain in the same project; the page images in a public GCS bucket behind a CDN
  ("Serving").
- **A2. Public corrections** are triaged by the maintainer, who files the labeler
  reports (D5).
- **A3. The gate's samples** keep their sizes (100 joins and 100 unjoined line ends, 50
  expansions, 100 links), each stated as a 95% upper bound ("Gate"). A sample bounds an
  error rate; it doesn't prove every item right.
- **A4. The reader serves exactly what is published:** the machine draft now, each
  release as it comes.
- **B1. Unit ids** are the sections' region ids (`p456/87affe0d65bb8eb6`), with natural
  keys beside them.
- **B2. An edition records its inputs' hashes and the code commit**, not a build time,
  so the same inputs give the same bytes. The `edition` table below is edited to match
  with step 2 (#157).
- **B3. The reader's file layout** (paths, image sizes, segment tuples) is provisional,
  version 1, until step 4 settles it.

Step 3's design (C) and its build's review were decided the same day:

- **C1. The line-break ը** is dropped only where a ruling gives the reading (`delete`
  segments); `join-candidates` proposes one where the form without it is written whole
  elsewhere. A form stays as printed until ruled.
- **C2. Misread hyphens** (a short word or abbreviation before a line-end `֊`) are ruled
  `keep`: the line end stays as printed, and the build's report lists the lines
  (`joins.kept`) for correction in the labeler. No labeler change.
- **C3. The compound candidates** are ruled in the same sitting as the rest.
- **C4. The Grabar Bible.** A local copy of its chapter pages is an optional input to
  `join-candidates` and `join-sample`, never to a build and never committed; its word
  list's sha256 is recorded in the candidates file and the gate's answers. Nothing is
  fetched for this step; any later scraping asks first and is polite and slow.
- **C5. Paragraph breaks** at 2.5% of the column short, plus the other rules
  ("Normalization"), with a look over 10 seeded pages (not gated).
- **C6. The join gate is stratified** ("Gate"): every unconfirmed join ruled with its
  crop, then the sample drawn from the confirmed ones and from the unjoined line ends.
  The sitting rules every row (all 380 on `machine-draft-1`, no bulk accept): the sheet
  saves only the rows the maintainer touches.
- **C7. Names:** `build --joins`, `join-candidates`, `join-sample`,
  `data/edition/joins.jsonl`, and the gate's answers in `data/edition/checks/`.
- **C8. The schema:** `norm_rule` and `norm_decision` gain `action` (join, compound,
  keep), and `norm_rule.kind` gains `paragraph`.

Step 4's design (E, the reader) was decided on 2026-12-17 and 18, as recommended unless
noted:

- **E1. The reader files are version 2**, the only version: nothing was published, so
  the reader reads no other ("The reader module").
- **E2. Serving** (R1, departing from A1 and D4): the editions' files (`/v/`) and the
  page images are in one public GCS bucket, write-once objects with long cache lifetimes;
  the reader's Hosting site serves only its code, pages and `editions.json`, which names
  the data and image roots, so a CDN can be put in front later without republishing an
  edition. Cloud CDN is not set up now ("Serving").
- **E3. Images:** WebP at quality 75, 1100 px wide and the render's own width, made by
  `edition images` (Pillow joins `edition`'s dependencies). No IIIF tiles before step 8.
- **E4. The element API** ("The reader module"), plain JavaScript with JSDoc types, no
  TypeScript tooling and no npm; tested under Node's own runner and in headless Chrome.
- **E5. Embedding:** any site may frame the iframe page (`frame-ancestors *`, set once);
  inside another site's frame, "Correct this" opens the reader's own page in a new tab.
  Hosting's request logs, with referrers, count the embedding sites; the iframe page has
  an origin-report hook, off unless `editions.json` names an endpoint.
- **E6. The rest:** a local server for two origins (`edition serve`); the scan drawn as
  SVG; a word joined across a column or a page in two stacked views; the labeler's Noto
  Sans Armenian; each line's side of the page from `paragraphs.sides`; a committed
  `reader_web/editions.json`; the reading's hash in a unit file, the lines' only in the
  tables.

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
  set made from the same renders (WebP, two sizes, plus optional static IIIF tiles) in a
  public GCS bucket behind Cloud CDN (A1; "Serving" says why not the labeler's site).
  The scans are public domain and used with the scanner's permission (roadmap §4.6.1).
  The labeler's bucket stays private.
- **D5. Who may send a correction.** Recommended: anyone, with a consent checkbox for
  CC BY-NC 4.0 (as the contributor agreement, #148, gives for labelers), an optional
  email, and App Check or a captcha plus a rate limit; signed-in labelers send it under
  their account. **Where it goes** (A2):
  every correction lands in this phase's queue (`reader_correction`) and the maintainer
  triages it. A transcription error is filed by the maintainer as a labeler **report**
  on the line's current region (Phase 12, "Report a line outside the package"), so it
  goes to a second person and never counts toward the audit; a normalization or
  translation error goes to this phase's rulings. A public correction can't become a
  report by itself: a report needs a signed-in contributor and a claim (`POST
  /api/claims/{claim_id}/reports`; `report.claim` and `report.contributor` are NOT NULL
  in `labeler_app/src/labeler/schema.sql`) and is keyed by region, while a reader names a
  line id in a release that may be old. Sending it straight through later would need, in
  the labeler: an anonymous or public reporter; a map from a line id to the line's current
  region; a check that the text corrected is still the line's text (a stale release); spam
  handling; and the precision of such reports counted apart from contributors'.
- **D6. Where the code and data live.** Recommended: the build in `edition/` (Python, a uv
  workspace member using `grabar_shared`), the client in `reader_web/` (plain ES modules,
  no framework, as `labeler_app/web/`). Human decisions (the lexicon, rulings, the
  sources list) are committed. Each build's generated tables go to GCS with a manifest
  (AGENTS.md, "Data storage"). The readable text, `corpus/book.grabar.reading.md`, is
  written by this phase's build (`python -m edition`, not Phase 12 step 11's `corpus/`
  build from the export) and committed in a data PR; the TEI file goes to GCS with the
  tables and their manifest, and is committed only with the final release. Corrections
  land in the labeler's Cloud SQL database, which costs nothing extra.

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
   whether it was added or changed" the plan asked for, stored as runs instead of 423k
   rows. The client expands it to one entry per character, so a click is one lookup.
5. **Translation**: English segments, each aligned to a span of the reading text (one
   sentence, ending at `։`). Lines follow through the reading text, so the alignment is
   exact at the sentence and approximate at the line ("roughly", as asked).

Invariants, each a test over the whole book, stated over the lines in a reading; every
line left out of one (p.641's table, a line the release has empty) is listed in the
build's report:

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
  on its page (a polygon `SvgSelector` and an `xywh` fragment). Viewers such as Mirador
  can then show our boxes without our code (whether the Companion's scan viewer reads
  IIIF is unverified).
- **ALTO XML v4**, per page: the lines as printed with their polygons, the interchange
  format the roadmap chose for W1 (roadmap, log 2026-09-21). It holds the transcription
  and the layout, not the normalization, which only TEI carries.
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
  from ("as read"), and to the current box too when the two differ. A labeler's bad-crop
  fix moves a line to a new region under the same line id (the export's `successor`):
  the release's `line_text.region_id` names the region its text was read from, and the
  reader boxes that one. This region lineage is the labeler's, apart from Phase 9's
  `superseded_by` (line ids).
- **A new layout of the same source** (a new segmenter) gets new regions and lines; they
  are mapped to the old lines by polygon IoU into `line_lineage` (relation `remap`, with
  the IoU), as `docs/backlog/region_keyed_data.md`, "Later: a new layout model", plans.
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
  shows. Each other source is linked to it in two steps: by unit (structural), then
  within a unit by collating the normalized texts word by word (automatic, marked
  approximate). Unit links are not always one to one: the 1915 editors split feasts an
  earlier printing merged, recast prose as tables and changed letter numerals to Arabic
  ones, so a unit may map to several, or only partly, and such links are marked
  approximate. The collation folds numerals (letter and Arabic) to one form first. A
  click then shows the base source's line, and "also in" each other printing's line,
  with its own scan.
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
  license      text NOT NULL,             -- of the images and the transcription
  license_url  text NOT NULL              -- the licence's text (step 4: every reader view links it)
);

CREATE TABLE page (
  source_id    text REFERENCES source,
  page         int,                       -- the project's page (PDF page for J1915)
  printed      text,                      -- the number printed on it, if any
  volume       text,
  image_path   text NOT NULL,             -- the public image, relative to the image root
  render_w     int NOT NULL, render_h int NOT NULL,
  render_sha256 text,                      -- null until the public images are made (step 4)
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
  kind         text NOT NULL,             -- body | title (the layout's section_heads);
                                          -- others when a layout marks them
  PRIMARY KEY (source_id, layout_id, line_id),
  FOREIGN KEY (source_id, layout_id) REFERENCES layout,
  FOREIGN KEY (source_id, region_id) REFERENCES region
);

CREATE TABLE line_lineage (               -- splits and merges (Phase 9's superseded_by)
  source_id    text,                      -- a line retired with no successor (deleted)
  old_line_id  text, new_line_id text,    -- has no row; the build's report lists it
  relation     text NOT NULL,             -- split | merge | replace (Phase 9's retired
                                          -- map) | remap (a new layout)
  iou          real,                      -- for remap
  PRIMARY KEY (source_id, old_line_id, new_line_id)
);

-- the text of a release ------------------------------------------------------------
CREATE TABLE release (
  source_id    text, release_id text,     -- 'machine-draft-1'
  kind         text NOT NULL,             -- draft | release | final
  layout_id    text NOT NULL,
  exported_at  timestamptz NOT NULL,
  certainty    jsonb,                     -- the export's certainty.json
  sha256       text NOT NULL,             -- of the export's files
  PRIMARY KEY (source_id, release_id)
);

CREATE TABLE line_text (
  source_id    text, release_id text, line_id text,
  region_id    text NOT NULL,             -- the region the text was read from (the
                                          -- export's; differs from the layout's after a
                                          -- bad-crop fix)
  text         text NOT NULL,             -- as printed, by the Phase 12 text rules
  sha256       text NOT NULL,
  status       text NOT NULL,             -- machine | single | verified | resolved; a release
                                          -- with an `invalid` line is refused until resolved
  provenance   text,                      -- what produced the text: the prefill's
                                          -- engine for machine, else 'labeler' (roadmap
                                          -- §4.6.1, rules 2 and 6); null when the input
                                          -- doesn't say (the committed draft book)
  PRIMARY KEY (source_id, release_id, line_id)
);

-- the work's units, shared by every source -----------------------------------------
CREATE TABLE unit (
  unit_id      text PRIMARY KEY,          -- a section's opening region id,
                                          -- 'p456/87affe0d65bb8eb6' (book_structure.md,
                                          -- 2026-11-23); 'vol1' for a volume
  parent_id    text REFERENCES unit,
  kind         text NOT NULL,             -- volume | section | entry
  ord          int NOT NULL,
  title        text,
  key          text                       -- the natural key beside it, when there is one
);

CREATE TABLE unit_line (                  -- which lines of a source make up a unit
  unit_id      text REFERENCES unit,
  source_id    text, line_id text,
  ord          int NOT NULL,
  match        text NOT NULL DEFAULT 'exact',   -- exact | approximate (another printing's
                                                -- unit that maps only partly)
  PRIMARY KEY (unit_id, source_id, line_id)
);

-- normalization: human decisions (committed) and rules ------------------------------
CREATE TABLE norm_rule (                  -- a lexicon entry or a class of edits
  rule_id      text PRIMARY KEY,          -- 'abbr:Մեսե․', 'join:default', 'typo:TYPOS-1'
  kind         text NOT NULL,             -- join | paragraph | expand | correct
  action       text,                      -- join: join | compound | keep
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
  action       text,                      -- join: join | compound | keep
  replacement  text,                      -- null: leave as printed
  decided_by   text, decided_at date, note text
);

-- an edition: the reading text and its segments -------------------------------------
CREATE TABLE edition (
  edition_id   text PRIMARY KEY,          -- 'reading-1'
  base_source  text NOT NULL,
  base_release text NOT NULL,
  layout_id    text NOT NULL,
  lexicon_sha256 text,                    -- the committed decisions it was built from
                                          -- (step 3: data/edition/joins.jsonl)
  inputs       jsonb NOT NULL,            -- sha256 of the release, layout, sections,
                                          -- sources, joins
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

The build writes each table as JSON lines (`edition/README.md`), one row per line, with
two encodings: a segment's spans are pairs, `r: [r_start, r_end]` and `l: [l_start,
l_end]`, and `boundary`/`bbox` are inline lists.

Sizes: about 14.7k layout lines and regions; per edition ~28k segments, a `copy` and a
`break` per line (14,127 and 14,080 on `machine-draft-1`), with ~3.5k `join`s each
replacing a break, and the expansions adding a few thousand more. The committed
decisions are a few hundred rules and a few thousand token rulings at most.

### Normalization: how the text is built

Deterministic code over the release's lines, in reading order (the layout's `ord`,
columns and pages included), with the committed rules and decisions as its only other
input. A model never writes the reading text directly.

1. **Units.** Sections now (`data/sections/sections.csv`, 47 sections); entries when
   `book_structure.md`'s entry enumeration is built. The layout has no running-head or
   page-number lines: Phase 9 folded the running header `-( N )-` into the page-number
   box (2026-10-11), so the page pill in the margin comes from `page.printed`. A line's
   kind is `body`, or `title` where the layout's `section_heads` marks a section's heading
   line; ornaments and other kinds wait until a layout marks them. p.641 (the Paschal
   table) is shown as a table and not normalized.
2. **Joins.** A line ending in `֊` after a letter is joined to the next line's first
   word, the hyphen dropped (`join:default`), unless a ruling in
   `data/edition/joins.jsonl` says otherwise: `compound` keeps the hyphen, `keep` leaves
   the line end as printed (a space), and a `join` may give a reading that drops the
   line-break ը (`delete` segments). A ruling is on a form (every token of it, case
   ignored) or on one line's token, anchored by the quoted words. Candidates for a ruling
   are the joined forms written whole nowhere else, found by looking them up in the book's
   own unbroken words and, optionally, a local copy of the Grabar Bible (C4: an input to
   the candidate sheet only, never to a build). Lines without a hyphen are never joined.
   **Paragraph breaks** (`\n`) come from the line geometry: after a line that stops 2.5%
   or more of its column short, a heading line, a line wider than a column, and before a
   drop capital, a dated entry (after an indented line or one ending in `։`) or a centred
   heading.
3. **Abbreviations.** The lexicon (`norm_rule`, `scope` = form) expands a form wherever
   it stands. Forms that are ambiguous (a word followed by the middle stop; a form that
   expands two ways) need a token decision; until then they stay as printed. A model
   proposes the lexicon from the 1,721 forms with their contexts; the maintainer rules on
   each form, in one sitting. Seed: the vocabularies roadmap W3 describes (tone codes,
   weekdays, scripture books); they are described there, not yet built.
4. **Print errors.** Each `typo` verdict from the labeler's export (`typos.jsonl`) and
   each `corpus/TYPOS.md` entry becomes a `correct` segment, with the verdict as its
   decision. `TYPOS.md`'s entries are anchored by the old page files' lines, so step 7
   maps them to line ids first. Proposals from a model or from Phase 12's check F go to
   the same review, never straight into the text.
5. **Checks** before publishing: the invariants above; every rule and decision used or
   listed as unused; orphans listed.

### The reader module

- **A Web Component**, one ES module with no dependencies (`reader_web/grabar-reader.js`):
  `<grabar-reader unit="p456/87affe0d65bb8eb6" view="normalized|printed"
  translation="off">` and `<grabar-scan line="p458.003">`. Shadow DOM keeps the host's
  styles out; colours and fonts are CSS custom properties, so the Companion can match its
  own look. It emits events (`grabar-word`, `grabar-line`, `grabar-correct`,
  `grabar-error`) so a host with its own scan viewer can use it. An `<iframe>` page
  (`embed.html`) wrapping the same component serves hosts that want no script. The
  attributes, events, properties and parts: `edition/README.md`, "The reader" (E4).
- **The files it reads** (version 2, E1; `edition/README.md`, "What it writes"): an
  index (every page of the layout with its printed number, the units, the rules for the
  hovers, the retired line ids), a file per unit (its lines with their kind and side of
  the page, the reading text and its hash, the segments) and a file per page (its images
  and each line's polygon and unit). A unit file is at most 497 KB (110 KB compressed;
  p.456's section, 2,200 lines); a page file at most 79 KB (p.641's, 582 lines).
- **The text.** "Normalized" shows paragraphs per unit; added characters are lighter,
  corrected words dotted-underlined, and a hover says what changed (`expanded from Մեսե․,
  p458.003`). "As printed" shows the lines as on the page, with page and column marks.
  The page numbers sit in the margin as pills, as in the Companion's readings view.
  The choice is kept in `localStorage`.
- **A click on a word** opens the scan panel: the page image, the line's polygon boxed,
  scrolled so the line sits with a few lines of context above and below (as the labeler's
  context view), with zoom and pan, ← Page → to move through the source, and "Back to
  the text"; Focus and a grey-scan toggle are new here. A joined word boxes both lines (and both pages):
  two stacked views when they are in different columns or on different pages. An
  added character opens the line of the word it was expanded from. With other sources,
  the panel has a tab per printing.
- **Translation**, when there is one: "Beside" puts each English sentence level with its
  Grabar sentence; hovering one highlights the other and its lines.
- **Correct this**: a form with the line image, the text shown, a box for the
  suggestion, which layer it concerns, a note, an optional email and the licence
  checkbox. It posts to the labeler's service (`POST /api/public/corrections`, CORS
  allowed for the reader's hosts) into `reader_correction`, for the maintainer's triage
  (D5). Step 4 built the hook: with `corrections` set, the button fires `grabar-correct`
  with the line ids and the text shown; inside another site's frame it opens the
  reader's own page in a new tab (`index.html?correct=…`), where step 6's form opens (E5).
- **Licence and credit** on every view, as `corpus/LICENSE` requires: CC BY-NC 4.0,
  grabar-ocr, "OCR by Calfa (hye-calfa-n, paddle-calfa-tiny)", and the release's
  estimate (the draft is unreviewed).

### Serving

The text changes only with a release, so the reader is static: per unit,
`/v/<edition>/units/<unit>.json` (the unit id with `/` written `-`: the line text, the
reading text, the segments; a translation later at `/v/<edition>/t/<translation>/`); per
page, `/v/<edition>/pages/<page>.json` (the images, the render's size, and each line's
polygon); and the public images, `<source>/p<page>-<width>.webp`. Version 2 (E1). A whole
section is a few hundred KB. Search over the reading text can run in the browser at this
size. Only corrections need the server.

**Where, as built** (E2, 2026-12-18): the editions' files and the images in one public
GCS bucket, written once and never overwritten, with `Cache-Control: public,
max-age=31536000, immutable` and CORS for any origin (`reader_web/bucket-cors.json`); the
reader's code, pages and `reader_web/editions.json` (the one file that changes: the
current edition and the data and image roots) on a second Hosting site
(`reader_web/firebase.json`). A Hosting deploy replaces the whole site, so a published
edition kept there would have to be put back on every deploy; in the bucket it can't be
lost. The plan as first decided follows.

**Where** (A1): not the labeler's Firebase
Hosting site. That site has one public folder, replaced on every labeler deploy, and
sends `frame-ancestors 'none'` and no CORS headers (`labeler_app/firebase.json`), so
other sites could neither embed nor fetch from it. Instead:

- **A second Hosting site** in the same Firebase project, on its own subdomain (e.g.
  `read.ocr.andylitalo.com`, linked from `ocr.andylitalo.com`): the component, the
  iframe page and `/v/…`. A CDN, no cold start, no database read per view.
- **The images** in a public GCS bucket behind Cloud CDN (D4).
- **Headers:** `Access-Control-Allow-Origin` on the JSON and on the images (the scan
  panel draws the page on a canvas, which needs CORS images or it is tainted); a
  `Content-Security-Policy` on the iframe page whose `frame-ancestors` lists the hosts
  allowed to embed it; long cache lifetimes, since a published edition's paths never
  change.

## Order of work

Each step is a PR (code and data split as AGENTS.md asks). Steps 1–5 can start now.

1. **This plan**, with D0–D6 decided (2026-12-16).
2. **The backbone** (`edition/`): load a release export and the layout into the tables;
   units from sections; reading text = the lines joined with spaces, every segment a
   `copy` or a `break`. The invariants as tests. Built on `machine-draft-1`. Already
   gives click → line → box. **Built** (`edition/`, see its README;
   `uv run python -m edition build`): it reads a labeler export, or the committed draft book
   since the draft's per-page export wasn't kept, and writes the tables, the reader's
   static files and a report into a new folder. An edition records the hashes of its
   inputs and the code commit instead of a build time, so the same inputs give the same
   bytes. On `machine-draft-1`: 14,127 lines in 47 sections, 422,939 characters, 14,127
   `copy` and 14,080 `break` segments; p.641's 582 lines are listed as without text.
   About 18 MB of tables and 7 MB of reader files, so nothing is published yet: the
   tables go to GCS with the first published edition (D6). Found on the way:
   - Line kinds: the layout's `section_heads` marks Vol I's season-heading lines
     (15 lines on 7 pages, e.g. p457.001–002), which become `title`; every other line
     is `body`. A section's title in the index is the text of its first run of heading
     lines, else its first line. (`section_titles` holds Vol II's taregir letters, not
     line ids.)
   - Lineage: each verified file's `retired` map gives a retired line id its
     successors. `review-2026` has three, all deleted outright (`superseded_by: []`:
     p463.042, p474.091, p557.002), which give no `line_lineage` row and are listed in
     the report; a split or merge, when one appears, fills the table.
   - A release's line can sit on another region than the layout's (a labeler's bad-crop
     fix): the build boxes the release's region, read from the region store
     (`data/regions/`), refuses one the store lacks, and lists such lines in the report.
     None on `machine-draft-1`, whose book names no regions.
   - The reader's files (paths, image sizes, the segment tuples) are provisional
     (version 1) until step 4 settles them.
   - A section's reading is one paragraph for now; paragraph breaks (a `break` of
     `\n`) come with step 3, from line geometry (a line that stops well short of its
     column).
3. **Joins.** The join rule, the compound list, and a sample check against the images
   (gate below). **Built** (maintainer's answers C1–C7, 2026-12-16); the gate waits on
   the rulings sitting and the sample. `build --joins` applies the rulings
   (`data/edition/joins.jsonl`, none yet); `join-candidates` writes the sheet to rule
   from, with crops from the local renders and a button that saves the rulings;
   `join-sample --seed N` draws the gate's sample and 10 pages of paragraph breaks to look
   over; `join-gate ANSWERS` redraws that sample and scores the committed answers. On
   `machine-draft-1`: 3,551 joins, 7,134 spaces and 3,395 paragraph breaks; 415,837
   characters. Found on the way:
   - The print adds a ը at a line break that the word doesn't have whole (`ըզ֊տէր` for
     `զտէր`, `գը֊թածին` for `գթածին`). A join keeps it until a ruling gives the reading
     without it (C1): `join-candidates` proposes one where the form less its ը is written
     whole elsewhere (175 line ends).
   - About 15 hyphens end a line on a short word or an abbreviation, not a broken word:
     `Ե֊` before `զայլսն` (×6), `զայլն` or `այն`, `Տե֊` (×3), `մինչե֊` (×2),
     `ե֊Սուրբ`. Joined, they would make a word that isn't one. The sheet lists them as
     their own group (16 lines on the draft, with `Առ֊դրան`, and `Էա֊կից`, probably a
     real break of `էակից`), proposed `keep` (the line end left as printed) so the
     labeler can correct them (C2); the report lists the kept lines.
   - One line end has no word after its hyphen (p484.015 `յարեա֊` before `՚ի մեռելոց`):
     a ruling on it is a token ruling quoting `յարեա֊`.
   - Letters are compared in lower case, not `casefold`, which turns `և` into `եւ` and
     would shift a ruling's deleted letters.
   - The joined forms are confirmed by attestation: 3,000 of the 3,551 are written whole
     elsewhere in the book, 3,171 with the Grabar Bible (a local copy, C4). The rest go
     to the sheet: 175 with a ը reading proposed, 16 misreads, 14 whose halves are both
     words (compound or two words), and 175 rare words and names.
   - Paragraph breaks, by rule: `short` 3,049, `entry` 202, `wide` 61, `heading` 45,
     `title` 22, `initial` 16. Columns are measured per page from the lines (left: the
     10th percentile of the left edges; right: the 75th percentile of the right edges).
     The 3,550 hyphenated lines with a column, all inside paragraphs, stop up to 32 px
     short (3.9%, p473.052, the only one past 2.5%), 99% of them within 14 px (1.7%), so
     2.5% (about 20 px) separates a paragraph's last line from a running one. A dated
     entry also starts a paragraph after a one-line entry that runs to the column's edge
     and ends in `։` (55 in Vol II, e.g. p583 `… Քրիստոսի։` → `23․ Կիր․`). A page of
     fewer than 3 lines (the two-line epigraphs of pp.482, 496, 502, 514, 530) is one
     column as wide as its widest line, so its verse runs on; the 61 other lines without
     a column (headings across both columns, the p.453 title page) break as wide.
   - The schema's `norm_rule` and `norm_decision` gain an `action` (join, compound,
     keep), and `norm_rule` the kind `paragraph`.
4. **The reader**, against step 2–3's files: the component, the scan panel, both views,
   on a local page with local renders; then the public images (D4) and the reader's own
   Hosting site ("Serving"). **Built** (E1–E6, 2026-12-18): `reader_web/`, the reader
   files at version 2, `edition images` and `edition serve` (`edition/README.md`, "The
   reader"); publishing waits on the maintainer (the bucket, its CORS, the uploads,
   `editions.json`'s roots, the Hosting site and its domain). Found on the way:
   - The reader files are 7.4 MB on `machine-draft-1` (1.6 MB compressed), with a page
     file for each of the layout's 191 pages (183 before: pages without a reading line,
     p.641's among them, had none, so ← Page → couldn't reach them). The largest unit
     file is 497 KB, 110 KB compressed.
   - Every one of the draft's 415,837 reading characters resolves, in the reader's own
     JavaScript, to the line the build gives, boxed on its page
     (`edition/tests/test_reader_web.py`): the gate's "Links" check for the code; the
     100-word check against the images stays with the gate.
   - The images (`edition images` on the local renders, not committed or uploaded): 191
     pages, 111.0 MB at both widths. The 1100 px ones are 32.6 MB (median 168 KB, at
     most 258 KB), the full-size ones (2,180–2,200 px wide) 78.4 MB (median 395 KB, at
     most 798 KB).
   - A canvas needs CORS images only to read pixels back, not to draw them; the scan is
     SVG, so the CORS on the images matters for a host's own use of them, and the tests.
   - What a click costs: the opening view shows about a column's width (some 900 render
     px) in a panel some 600 CSS px wide, more pixels than the 1100 px image holds, so
     the first click on a page loads its full-size image (median 395 KB, at most 798 KB),
     once; the 1100 px one (median 168 KB) serves a whole page at its width on a 1x
     screen (a page pill, ← Page →). The reader takes the smallest image with a pixel
     for each screen pixel shown.
   - `editions.json` can repoint the data and the images, but the reader's own pages
     fetch only from origins their CSP allows (`firebase.json`): a new origin goes into
     both, and a test checks it.
   - The page images' `render_sha256` stays null in the `page` table: `edition images`
     records each render's sha256 in its `images.jsonl`, which the build doesn't read yet.
5. **The lexicon**: the model's proposals, the maintainer's rulings in one sitting, the
   `insert`/`delete` segments; the token decisions after.
6. **Corrections**: the public route and the form, writing `reader_correction`; the
   maintainer's triage, filing a transcription error as a labeler report (D5). A labeler
   PR, after R2 if the maintainer prefers fewer changes during R0.
7. **Print errors**, from the typo verdicts in the first release export with human text,
   and `TYPOS.md` (its entries mapped to line ids first).
8. **TEI, ALTO and IIIF exports.**
9. **Entries as units**, when `book_structure.md`'s enumeration is built.
10. **Translation**: per unit, sentence by sentence from the reading text; a paid run,
    costed and approved before it runs; displayed Beside.
11. **A second source**: its scan, layout review, OCR and correction, then the
    collation into `witness_link`.

Each new release rebuilds steps 2, 3, 5 and 7 automatically, with an orphans report.

## Gate

- The invariants hold on the whole book: every reading character resolves to a line;
  the segments reproduce every line's text exactly.
- **Joins** (C6, stratified): every join not confirmed by attestation (380 on
  `machine-draft-1`) is ruled against its crop in the candidate sitting; then a sample
  drawn with seed 20261216, uniform over the 3,171 confirmed joins (100) and over the
  10,529 line ends left unjoined within units (100), is checked against the images: no
  wrong join, and every miss listed. The answers are committed to
  `data/edition/checks/`, headed by the draw's record (seed, inputs, the Bible word
  list's sha256, the pools' sizes), and `join-gate` redraws the sample and scores them;
  it fails while any unconfirmed join is unruled. No wrong join in 100 bounds the
  confirmed joins at 92 wrong (2.9%; exact hypergeometric 95% upper bound), so at most
  2.6% of all 3,551 joins, the ruled ones being checked each; no miss in 100 bounds the
  unjoined line ends at 309 missed (2.9%).
  The line ends within units are 14,127 lines less the 47 that end a reading (p.640's
  section reads its p.640 lines; only p.641 is without text).
- **Expansions:** every applied expansion comes from a ruled form or a token decision;
  none on an ambiguous form without one; a random 50-token sample confirmed against the
  images (roadmap W3's gate). None wrong in 50 bounds the rate at about 5.8% (95% upper
  bound).
- **Links:** 100 random words, split across both volumes and including joined words at
  column and page breaks, each open the right line, boxed. None wrong in 100 bounds the
  rate at about 3% (95% upper bound).
- **What a sample shows** (A3). A sample bounds the error rate; it doesn't prove every
  join, expansion or link right. A wrong one found in a sample changes the rule (or adds
  a decision), and a fresh sample is drawn.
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
- **Public images and bandwidth.** Two sizes, long cache lifetimes on write-once objects,
  and a budget alert (E2: no CDN now). `editions.json` can repoint the data and images
  at a CDN without republishing an edition; signed URLs stay possible if abuse appears.
- **Spam corrections.** Captcha or App Check, rate limits, and the maintainer's triage
  before anything reaches the labeler (D5).

## Out of scope

A modernized spelling view; an apparatus of variants in the reader; editing in the
reader; accounts beyond the labeler's; mobile layouts beyond a readable single column;
serving live labeler state.

## Status edits for the orchestrator's status PR

Owned by the orchestrator (AGENTS.md, "Status has two owners"), once this plan is
accepted: add Phase 13 to AGENTS.md's phase list; add an "edition" track beside
"correct → derive" in `docs/backlog/README.md`'s staged order, and point its entry row's
"dehyphenated entry-level text" here.
