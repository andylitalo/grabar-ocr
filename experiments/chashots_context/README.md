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

Run 2026-12-24 at code commit 09307db (Opus 5.5, `claude-opus-5-5`): the smoke page p.102,
then the 10 pilot pages, both arms, 22 requests, no fallback, no failed or open request.
**Spent: $3.20 of the $11.00 cap.** Scored at grabar-ocr-private 18ce167 (the practice keys
of p.101 and p.520 finished and checked): 298 lines (231 consensus, 67 flagged; 2 left out,
a bad crop and an illegible line), 221 of them inside a passage window.

| | letters wrong (lines) | exact wrong (lines) | letter edits |
|---|--:|--:|--:|
| A, the machine text | 4 | 25 | 4 of 7,387 (0.05%; 95% 0.01–0.11%) |
| B, Opus with every reading | 4 | 20 | 4 |
| C, B plus the passage | 4 | 18 | 4 |

- **Letters:** neither arm changes a letter on any scored line: 0 fixed, 0 broken each
  (break rate under 1.0%, one-sided 95%). The 4 letter-wrong lines stay wrong in all three:
  two printed misprints the machine text normalises (a doubled letter the print has), one
  dropped letter, and one ղ-shaped զ read as ղ.
- **Exact lines:** B fixes 5, breaks 0 (sign test p = 0.062); C fixes 7, breaks 0
  (p = 0.016); C over B, 2 and 0 (p = 0.5). The fixes are marks, not letters: `՛՛` after
  an abbreviated Ալէ (4 lines), a `՞` (1), and, in C only, two line-end hyphens.
- **What the arms leave:** about half of A's 25 exact errors are word spaces (tight word pairs
  run together, now keyed by word division; maintainer, 2026-12-24), commas against dots,
  and line-end hyphens; no arm restores them.
- **Copying the reference:** on the 95 lines whose print differs from the 1895 text, C kept
  the print on 94; the one other line B changes the same way, so it is not the reference.
- **Bars** (section 3, fixed before the run): bar 1 fails for both, since an arm must fix
  more letter lines than it breaks and both fix none; bar 2 holds for C (exact p < 0.05,
  no letter broken), not for B; bar 3 holds for both (flag share 0%); bar 4 holds for C.
  **Result: no follow-up** for either arm, by the rule decided before the run.
- On the smoke page (no typed lines; read by eye, not scored), B changed a ղ-shaped զ to
  ղ on two lines, and C caught a printed doubled letter the machine text had normalised:
  the shapes this typeface makes hard are where an arm can help or harm.

The per-line rows are in grabar-ocr-private (`books/chashots/context_test/18ce1672d5fe/`).
