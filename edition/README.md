# `edition/` — the reading edition

The build behind Phase 13 (`docs/phase_13_reading_edition.md`): a release's line text
turned into a reading text per unit, cut into segments that tie every character to the
line of the scan it came from. A uv workspace member, stdlib only.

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

The layout (`data/verified_lines/`), the sections (`data/sections/sections.csv`) and the
sources (`data/edition/sources.json`) default to their committed paths. The build stops
on any broken invariant. On `machine-draft-1` it reads 14,127 lines in 47 sections
(422,939 characters) and lists p.641's 582 lines as without text.

## What it writes

- `OUT/tables/<table>.jsonl`: the schema's tables (the phase doc, "Schema"): a header
  line, then one compact JSON object per row. About 17 MB.
- `OUT/reader/v/<edition>/`: the reader's static files: `index.json`,
  `units/<unit>.json` (a section's lines as printed, its reading text and segments) and
  `pages/<page>.json` (a page's image path, render size, and each line's box and
  polygon). About 7 MB.
- `OUT/report.json`: counts by op, and the lines left out.

## Modules

| module | what |
|---|---|
| `sources` | the printings (`data/edition/sources.json`); bare line ids are the default source's |
| `layout` | a layout's pages and lines, in book order, from the verified-line files |
| `release` | a release's line text, from a labeler export or the committed draft book |
| `units` | volumes and sections; every layout line in exactly one section |
| `segments` | the reading text and its segments; `check` (the invariants), `resolve` |
| `build` | puts them together and checks every reading |
| `bundle` | writes the tables, the reader files and the report |

## Tests

`uv run pytest edition/tests`. `test_edition_book.py` builds the whole book from the
committed draft and checks the invariants on every reading.
