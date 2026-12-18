# `edition/` — the reading edition

The build behind Phase 13 (`docs/phase_13_reading_edition.md`): a release's line text
turned into a reading text per unit, cut into segments that tie every character to the
line of the scan it came from. A uv workspace member and a main dependency of the
repository, so a plain `uv run` finds it. The build is stdlib only; Pillow makes the
reader's page images (`images`). The reader that shows the text is `reader_web/` ("The
reader" below).

## Build

From the repository root, into a new folder (a build never writes into a used one):

```bash
# the committed machine draft
uv run python -m edition build OUT --edition reading-0 \
  --draft-book corpus/book.grabar.draft.md \
  --certainty corpus/book.grabar.draft.certainty.json

# a labeler export (labeler.cli export OUT --private DIR ...)
uv run python -m edition build OUT --edition reading-1 --export EXPORT_DIR
```

The layout (`data/verified_lines/`), the region store (`data/regions/`), the sections
(`data/sections/sections.csv`), the sources (`data/edition/sources.json`) and the join
rulings (`data/edition/joins.jsonl`) default to their committed paths. A line a release
reads from another region than the layout's (a labeler's bad-crop fix) is boxed on the
release's region, from the region store. The build stops on any broken invariant. On
`machine-draft-1` it reads 14,127 lines in 47 sections (415,837 characters: 3,551 joins,
7,134 spaces, 3,395 paragraph breaks) and lists p.641's 582 lines as without text.

## Joins and paragraph breaks (step 3)

A line ending in `֊` after a letter joins the next line's first word, unless a ruling in
`data/edition/joins.jsonl` says `compound` (keep the hyphen) or `keep` (leave the line
end as printed), or gives the joined word's reading without the line-break ը. A
paragraph ends after a line that stops 2.5% of its column short, and at headings, wide
lines, drop capitals and dated entries (`paragraphs.py`). Two review pages, written into a
new folder and opened from disk:

```bash
# the line-end hyphens to rule on: candidates.html (crops; "Download rulings") and .jsonl
uv run python -m edition join-candidates OUT --draft-book … --certainty … \
  --renders dev/kraken_review/data [--vocab-dir BIBLE_PAGES]

# the gate's sample: index.html ("Download answers"), sample.json, paragraphs.html
uv run python -m edition join-sample OUT --seed 20261216 --draft-book … --certainty … \
  --renders dev/kraken_review/data [--vocab-dir BIBLE_PAGES]

# the gate's result from the committed answers: redraws the sample their header names
uv run python -m edition join-gate data/edition/checks/ANSWERS.jsonl --draft-book … \
  --certainty … [--vocab-dir BIBLE_PAGES]
```

The sheet saves only the rows the maintainer touches, and warns when rows on the same
form disagree. The answers file opens with the draw's record (seed, inputs, the Bible
word list's sha256, the pools' sizes); `join-gate` exits 1 unless every item is answered
and none is wrong or unsure, and prints each pool's exact 95% upper bound.

`--vocab-dir` adds a local copy of the Grabar Bible's chapter pages (`t<Book>_<n>.htm`) to
the words that confirm a join; it is read by the join commands only, never by a build,
and its word list's sha256 is recorded in what they write.
The rulings downloaded from the sheet are added to `data/edition/joins.jsonl` (a header
line, then one ruling per line: `id`, `scope` form or token, `quoted` as `word֊word`,
`action`, `decided_by`, `decided_at`, and for a token its `line`; optional `reading` and
`note`). A token ruling may quote `word֊` when the next line opens with no letter.

## What it writes

- `OUT/tables/<table>.jsonl`: the schema's tables (the phase doc, "Schema"): a header
  line, then one compact JSON object per row. A segment's spans are written as pairs,
  `r: [r_start, r_end]` and `l: [l_start, l_end]`. About 18 MB.
- `OUT/reader/v/<edition>/`: the reader's static files, version 2 (step 4; the reader
  refuses any other). No file names a host: `reader_web/editions.json` gives the roots.
  - `index.json`: the edition record, the source (licence and its URL, credit), the
    release and its estimate, `pages` (every page of the layout, `[page, printed,
    volume]`), the units, `rules` (`{rule_id: {kind, action, note}}`, for the hovers),
    `retired` (a retired line id and its successors) and `translations` (none yet; a
    translation will add `t/<translation>/units/<unit>.json`, step 10).
  - `units/<unit>.json` (the unit id with `/` written `-`): `lines`, each `[id, page,
    text as printed, kind, side]` (kind `body` or `title`; side `l`, `r`, `w` or `s`:
    left or right column, across both, a one-column page), `text` (the reading) and its
    `sha256`, `segments`, each `[r_start, r_end, op, line index, l_start, l_end]` plus
    `rule, decision, status` when it has any, and `decisions` (those its segments name).
  - `pages/<page>.json`, one for every page of the layout (191 on `review-2026`, p.641's
    included): `width` and `height` (the render's), `images` (`[[width, height, path],
    …]`, smallest first, the path under the image root) and `lines` (`{id: {bbox,
    boundary, unit}}`; `unit` null for a line no reading holds).

  About 7.4 MB on `machine-draft-1` (1.6 MB compressed).
- `OUT/report.json`: counts by op, the lines left out, the lines boxed on the release's
  region, the layout's lines retired with no successor, the joins (actions, rulings
  applied, unused and orphaned, the lines ruled `keep` for the labeler to correct,
  hyphens at a unit's end) and the paragraph breaks by rule.

The bundle is staged beside `OUT` and renamed into place, so a failed build leaves
nothing.

## Modules

| module | what |
|---|---|
| `sources` | the printings (`data/edition/sources.json`) and the default one |
| `layout` | a layout's pages and lines in book order, their kinds and retired ids, from the verified-line files; the region store |
| `release` | a release's line text, region and provenance, from a labeler export or the committed draft book |
| `units` | volumes and sections; every layout line in exactly one section |
| `segments` | the reading text and its segments from a unit's lines and boundaries; `check` (the invariants), `resolve` |
| `joins` | the join rulings, a unit's join plan, and the candidates' groups |
| `paragraphs` | columns measured per page, and the paragraph rules |
| `review`, `sheets` | the candidate sheet, the gate's sample and the paragraph overlays |
| `build` | puts them together and checks every reading |
| `bundle` | writes the tables, the reader files and the report |
| `images` | the reader's public page images (`images`) |
| `serve` | the reader on this machine (`serve`) |

## The reader (step 4)

`reader_web/` (plain ES modules, no framework, no build step, no npm; JSDoc types):

| file | what |
|---|---|
| `grabar-reader.js` | the module: `<grabar-reader>` and `<grabar-scan>`, and the pure functions they use (exported, tested under Node) |
| `index.html`, `reader.js` | the reader's own page: `?edition=ID&view=printed#TARGET`, TARGET a unit id, its natural key or a line id; none, the contents |
| `embed.html`, `embed.js` | the iframe page: its query gives the element's attributes (`embed.html?line=p458.003`) |
| `editions.json` | the one file that changes after publishing: `current`, the editions, and the roots `data` and `images` (relative to it, or absolute: hosting can move without republishing an edition), `embed_report` (null: off) |
| `firebase.json` | the reader's Hosting site: headers; `frame-ancestors *` is set once |
| `bucket-cors.json` | the public bucket's CORS: any origin may GET |
| `fonts/` | Noto Sans Armenian (OFL), the labeler's copy |
| `dev/` | the local host page and the browser check (`serve` only, never deployed) |
| `tests/` | `node --test` |

**`<grabar-reader>`** attributes: `edition` (default: `editions.json`'s `current`),
`unit` (a unit id or natural key), `line` (scrolls to a line and marks it; with no `unit`,
its page file names the unit; a retired id follows to its successors), `view`
(`normalized` or `printed`; without it, the reader's last choice in `localStorage`,
else normalized), `translation` (reserved: `off`), `scan` (`panel`, the default, or
`none` for a host with its own viewer), `corrections` (absent: no "Correct this";
`event`: the button fires `grabar-correct`; a URL: step 6's form). No `unit` and no
`line`: the contents.

**`<grabar-scan>`** attributes: `line` (one id, or several, space-separated), `edition`,
`context` (lines above and below in the opening view, default 3), `focus` and `grey`
(booleans).

**Events** (bubbling, composed):

- `grabar-word`, cancelable: `{edition, source, release, unit, view, text, r, lines:
  [{id, page, l}]}` (`r` only in the normalized view). Cancelled, the reader opens no
  scan.
- `grabar-line`: `{edition, source, release, unit, lines: [{id, page, printed, bbox,
  boundary, width, height, images: [[w, h, url]]}]}`, after each word chosen.
- `grabar-correct`: `{edition, source, release, unit, view, r, text, lines: [{id, page,
  text}], endpoint}`. Inside another site's frame the reader's own page also opens in a
  new tab (`index.html?correct=…`), where step 6's form will open, never a form in the
  frame.
- `grabar-error`: `{message}`.

**Styling:** the CSS custom properties `--grabar-font`, `--grabar-font-size`,
`--grabar-line-height`, `--grabar-fg`, `--grabar-bg`, `--grabar-muted` (added
characters, the credit), `--grabar-mark` (a corrected word's underline),
`--grabar-accent`, `--grabar-pill-bg`, `--grabar-pill-fg`, `--grabar-panel-bg`,
`--grabar-box` (the line's outline), `--grabar-scan-filter` (a filter on the scan, e.g.
for a dark page), `--grabar-scan-height` and `--grabar-sticky-top`; the parts `text`,
`pill`, `scan`, `toolbar` and `credit`. The bundled font is added to the document's fonts
for Armenian letters only, since a shadow root can't declare one.

**What it does.** Normalized: a paragraph per block, headings centred, the page numbers
in the margin as pills (the printed number, else the PDF page in brackets), added
characters lighter, corrected words dotted-underlined, and a hover on any changed word
(`joined across the line end: p457.006 + p457.007`). As printed: line by line, a pill and
a rule at each page, a mark where the second column starts. A click on a word opens the
scan beside the text (over it below 900 px): the page with the word's lines outlined,
fitted with 3 lines of context in the line's column; a word joined across a column or a
page gets two views, stacked. ⌘/ctrl + wheel, a pinch or ± zoom, a drag pans, Fit goes
back to the line, ← Page → moves through every page of the source, Focus dims all but the
lines, Grey greys the scan; the reader keeps Focus and Grey. The scan is SVG (the image
and the polygons in render pixels), with the smallest image that has a pixel for each
screen pixel shown: a word's opening view (about a column, in a panel some 600 px wide)
needs the full-size one (median 395 KB on the draft), loaded once per page; a whole page
at its width on a 1x screen takes the 1100 px one (median 168 KB). Every view carries the credit: the source, the release's
estimate, the credit line, the licence with its link, the edition.

**The interface** is the elements: the attributes, events, CSS properties and parts
above. The functions `grabar-reader.js` exports are internal (`@internal`): helpers for
the elements and the tests, liable to change.

**Keyboard and focus.** The text is one tab stop, the chosen word: the arrow keys move
between words, Home and End to the first and last, Enter or Space open the scan and move the
focus to its Back button. The page pills and the unit links are buttons. Closing the scan
puts the focus back on the word.

**Embedding.** A host page loads `https://<reader site>/grabar-reader.js` as a module
and writes the element; its CSP must allow the reader site in `script-src` and
`font-src`, and the bucket in `connect-src` and `img-src`. Or it frames `embed.html`;
any site may (maintainer, 2026-12-18, R5). Keep `grabar-reader.js` and `embed.html` at
these paths: Hosting's request logs, with their referrers, are how embedding sites are
counted.

**Locally**, from the repository root:

```bash
uv run python -m edition build OUT --edition reading-0 --draft-book corpus/book.grabar.draft.md \
  --certainty corpus/book.grabar.draft.certainty.json
uv run python -m edition serve OUT --renders dev/kraken_review/data   # [--images IMG]
```

`http://127.0.0.1:8095/` is the reader, `…/embed.html?unit=…` the iframe page, and
`http://127.0.0.1:8096/` a page on another origin that embeds both. It serves
`reader_web/` with `firebase.json`'s headers, and `/v/` and `/images/` as the bucket
would; the renders stand in for the WebP images.

**The page images:** `uv run python -m edition images IMG --renders dev/kraken_review/data
[--pages 453-460]` writes `IMG/<source>/p<page>-<width>.webp` (1100 px and the render's
width, quality 75) and `IMG/images.jsonl` (each page's render sha256 and each file's size
and sha256). It refuses a render whose size isn't the layout's.

**Publishing** (the maintainer's and the master's, from the main checkout; maintainer,
2026-12-18, R1): the images and each edition's `reader/v/<edition>/` go to the public
bucket as write-once objects with `Cache-Control: public, max-age=31536000, immutable`,
the bucket gets `bucket-cors.json`; `editions.json`'s `data` and `images` are set to the
bucket's URLs, `current` to the edition and `editions` lists it (the reader opens only a
listed edition); then `reader_web/` is deployed as the second Hosting site. Any absolute
origin `editions.json` names (`data`, `images`, `embed_report`) must also be in
`firebase.json`'s CSP (`connect-src`, `img-src`), or the reader's own pages can't fetch
from it; `test_reader_web.py` checks this. The bucket's host,
`https://storage.googleapis.com`, is there already.

## Tests

`uv run --extra dev pytest edition/tests`. `test_edition_book.py` builds the whole book
from the committed draft (the build refuses a reading that breaks the invariants).
`test_reader_web.py` runs `reader_web/tests/` under Node, then the same JavaScript over
every character of the whole book's bundle (each must resolve to the line the build
gives, boxed on its page), checks the local server's headers and the images, and opens
the component from another origin in headless Chrome. Without Node or Chrome those tests
skip.
