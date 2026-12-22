# `edition/` — the reading edition

The build behind Phase 13 (`docs/phase_13_reading_edition.md`): a release's line text
turned into a reading text per unit, cut into segments that tie every character to the
line of the scan it came from. A uv workspace member, stdlib only, and a main dependency
of the repository, so a plain `uv run` finds it.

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
- `OUT/reader/v/<edition>/`: the reader's static files: `index.json`,
  `units/<unit>.json` (a section's lines as printed, its reading text and segments) and
  `pages/<page>.json` (a page's image path, render size, and each line's box and
  polygon). About 7 MB. Provisional (version 1): step 4 settles the paths, the image
  sizes and the segment tuples.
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

## Tests

`uv run --extra dev pytest edition/tests`. `test_edition_book.py` builds the whole book
from the committed draft (the build refuses a reading that breaks the invariants).
