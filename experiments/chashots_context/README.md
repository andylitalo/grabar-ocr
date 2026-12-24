# Ճաշոց: a passage-aware Claude pass (an offline test)

Can Claude Opus 5.5, shown a page's line images and readings (arm B), and also the Bible
passage the page prints (arm C), lower the letter errors of the Ճաշոց's machine text (arm A)?
The plan, its bars and its decisions: [`docs/backlog/chashots_context_test.md`](../../docs/backlog/chashots_context_test.md).

- `passages.py`: the citations read from the machine text, the book-name table, and the
  verse windows each page prints, from the arak29 1895 cache
  (`church/docs/versification-tools/arak29_raw/`, outside every repo).
- `guard.py`: the $11.00 cap and the ledger kept across runs.
- `run.py`: arms B and C, page by page under the guard. A dry run unless `--execute`.
  B's prompt is its own, not `jv4-all`'s: it shows each line's current reading first, with
  the engines' readings only where they differ, and keeps `jv4-all`'s look-alike-letter
  guidance and the book's conventions.
- `score.py`: the measures, intervals, pairs, overwrites and bars, from the typed lines
  committed in `grabar-ocr-private`.
- `book.py`: what the test reads from the book (readings, groups, committed answers).

Run with `GRABAR_BOOK=chashots`, from the main checkout (its `.env`) for a paid run:

```bash
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run passages     # free
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run correct      # dry run, offline estimate
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run correct --count-tokens  # dry run, counted (free)
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run correct --smoke --execute   # p.102, paid
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run correct --execute           # the 10 pages, paid
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run ledger --open   # spend so far, open reservations
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run ledger --settle <id> --usd <x> --note <why>  # from the Console; --below-reservation to go lower
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.run replay     # rebuild predictions from raw/, free
GRABAR_BOOK=chashots uv run python -m experiments.chashots_context.score --commit <private sha>
```

The ledger is kept at `~/.config/grabar-ocr/context_test/ledger.jsonl`, apart from every
checkout and data root, and a paid run refuses `GRABAR_BOOK_ROOT`. The other outputs go to
`grabar-chashots/runs/context_test/` (gitignored): `passages.jsonl`,
`predictions/ctx-opus-5.5-{b,c}.json` (`replay` writes `*.replayed.json` beside them) and
`raw/`. The scorer's per-line rows go to
`grabar-ocr-private/books/chashots/context_test/<commit[:12]>/`. Only counts and rates
go in this repo.

## Results

None yet: the runner is built, and no request has been sent. The offline dry run on
2026-12-24 projects $3.68 central and $7.94 at most for the 10 pages' first asks (retries
and re-asks extra), under the $11.00 cap.
