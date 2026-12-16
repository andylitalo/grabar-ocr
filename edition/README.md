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
(`data/sections/sections.csv`) and the sources (`data/edition/sources.json`) default to
their committed paths. A line a release reads from another region than the layout's (a
labeler's bad-crop fix) is boxed on the release's region, from the region store. The build stops
on any broken invariant. On `machine-draft-1` it reads 14,127 lines in 47 sections
(422,939 characters) and lists p.641's 582 lines as without text.

## What it writes

- `OUT/tables/<table>.jsonl`: the schema's tables (the phase doc, "Schema"): a header
  line, then one compact JSON object per row. A segment's spans are written as pairs,
  `r: [r_start, r_end]` and `l: [l_start, l_end]`. About 17 MB.
- `OUT/reader/v/<edition>/`: the reader's static files: `index.json`,
  `units/<unit>.json` (a section's lines as printed, its reading text and segments) and
  `pages/<page>.json` (a page's image path, render size, and each line's box and
  polygon). About 7 MB. Provisional (version 1): step 4 settles the paths, the image
  sizes and the segment tuples.
- `OUT/report.json`: counts by op, the lines left out, the lines boxed on the release's
  region, and the layout's lines retired with no successor.

The bundle is staged beside `OUT` and renamed into place, so a failed build leaves
nothing.

## Modules

| module | what |
|---|---|
| `sources` | the printings (`data/edition/sources.json`) and the default one |
| `layout` | a layout's pages and lines in book order, their kinds and retired ids, from the verified-line files; the region store |
| `release` | a release's line text, region and provenance, from a labeler export or the committed draft book |
| `units` | volumes and sections; every layout line in exactly one section |
| `segments` | the reading text and its segments; `check` (the invariants), `resolve` |
| `build` | puts them together and checks every reading |
| `bundle` | writes the tables, the reader files and the report |

## Tests

`uv run --extra dev pytest edition/tests`. `test_edition_book.py` builds the whole book
from the committed draft (the build refuses a reading that breaks the invariants).
