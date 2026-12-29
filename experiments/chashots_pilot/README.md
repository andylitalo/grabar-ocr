# Ճաշոց Գիրք pilot

Can the Տօնացոյց pipeline read a second book, the Ճաշոց Գիրք (Jerusalem, St. James press,
1967), and what would a book-wide run cost? Ten pages, through every step up to the hosted
labeler. The book has 828 PDF pages, about 810 of them text, in two paginations (part 2
restarts at p.1 on PDF p.427, an engraved opening that prints no number; PDF p.428 prints
2). It is set in two columns in a slanted cursive type, not the Տօնացոյց's upright
Bolorgir.

Nothing here touches this repo's data. The Ճաշոց is a book of the registry
(`books/books.toml`, `chashots`): with `GRABAR_BOOK=chashots` the tools read and write its
data root, its public folder in `grabar-books` beside this repo, `books/chashots/` (page 101
there is the Ճաշոց's PDF page 101; until D3, the private `grabar-chashots`, archived after it),
and its answers in `grabar-ocr-private/books/chashots/` (`docs/backlog/multi_book_repo.md`). Its rules are `books/chashots.py`: its paginations,
and the corrector's prompts `jv3`–`jv5` (v4 and v4-all with the book's own description,
without the Տօնացոյց's tone and weekday codes).

The pilot itself (2026-12-15 → 21) ran in a copy of the code (`setup_root.py`, retired by
multi-book step 3). Its root, `runs/chashots_pilot/root/` in the `grabar-ocr-chashots`
worktree (gitignored, local only), keeps the pilot's own layout and readings for reference.
It changed after the typed lines were scored (the drop-capital lines reopened, #162), and
the answers have since moved onto the book-wide layout, so the numbers below are a record
of then, not something these commands reproduce. The answers as typed are in
`grabar-ocr-private` at 04a07e0.

## Steps

From the main checkout, or a worktree with its gitignored `ml_vision/tessdata` and `.env`
linked in; venvs are the main checkout's (`M=../grabar-ocr`, relative to a worktree). The
pilot runs on a fresh root of its own, never the book's: `grabar-chashots` holds the pinned
baseline, and the correctors there would read the whole book (~$375 for this trio).

```bash
export GRABAR_BOOK=chashots PYTHONPATH=. GRABAR_BOOK_ROOT=$(mktemp -d)
P=13,101,180,260,340,428,520,610,701,790
$M/.venv/bin/python -m data_prep.cut_book_pages --pdf "../resources/Ճաշոց Գիրք.pdf" --pages $P
$M/dev/venv-grabar/bin/python dev/kraken_segment.py --pages $P            # 300-DPI renders + kraken
python3 dev/lineseg_survey/run_kraken.py --pages $P
$M/dev/lineseg_survey/.venv-hyocr/bin/python dev/lineseg_survey/run_hyocr.py --config paddle --pages $P
$M/dev/lineseg_survey/.venv-surya/bin/python dev/lineseg_survey/run_surya.py --pages $P
$M/.venv/bin/python dev/lineseg_survey/ensemble.py --write --pages $P      # paddle-filled
$M/.venv/bin/python experiments/chashots_pilot/accept_layout.py   # no review
$M/.venv/bin/python -m dev.ocr_eval.ceiling export
$M/.venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set book
$M/dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle --set book
$M/.venv/bin/python -m dev.ocr_eval.bookwide estimate
$M/.venv/bin/python -m dev.ocr_eval.correct --set book --model gemini-4 --prompt jv4
$M/.venv/bin/python -m dev.ocr_eval.correct --set book --model opus-5.5 --prompt jv4-all
$M/.venv/bin/python -m dev.ocr_eval.correct --set book --model gpt-6.2 --prompt jv4
$M/.venv/bin/python experiments/chashots_pilot/bible_check.py --arak29 ../docs/versification-tools
```

Typed lines: 150, picked by `sample.py` at random in two strata (100 the trio reads alike,
50 it doesn't), typed blank at `/transcribe?set=ceiling`. The answers stay out of this
public repo, in `books/chashots/` of the private checkout (moved onto the book-wide layout
in multi-book step 3: 143 answers, 141 typed and 2 bad crops, kept their boxes; 2 typed
lines were set aside to be retyped). `sample.py` and the typing screen use them as they
are; `score_typed.py` scores whichever root `GRABAR_BOOK_ROOT` names:

```bash
$M/.venv/bin/python experiments/chashots_pilot/sample.py
$M/.venv/bin/python -m dev.line_review.app --port 8093           # then type
$M/.venv/bin/python experiments/chashots_pilot/score_typed.py
```

The pilot is not checked by drop caps (no `--drop-caps`: it ran before the book had a
drop-cap list), nor by the `՚ի` rule (`bible_check.py` compares letters only).

## Findings (2026-12-15)

Ten pages, 906 lines, no layout review and no typed answers. The rates below come from
engine agreement and from the Bible check, so they are signals, not error rates.

**Line segmentation works unchanged.** `paddle-filled` found 88–94 lines a page (25 filled
from kraken and surya), and the drop capitals were boxed on their own, as in the Տօնացոյց.
Only 2 boxes read as nearly empty, and both are real: a short line (`են։`) and a drop
capital. Overlays of pp.340 and 428 looked right by eye. Not measured: clipped ink and
missed lines, which only a review finds.

**The Calfa engines read the slanted type about as well as the Bolorgir.**

| | Ճաշոց pilot | Տօնացոյց |
|---|---|---|
| engines disagree, lines | 45.1% | 36.6% |
| engines disagree, characters | 2.4% | 2.2% |
| the trio agrees (would skip first review) | 80.0% | 79.5% (11,235 of 14,127) |

The engines' confusions, compared with Gemini's correction, are mostly:
- the `՚` of `՚ի`, dropped (the `՚ի` rule's job);
- spaces dropped;
- `ղ→զ` and `դ→գ`;
- punctuation;
- `ա/տ/ս` and `բ/ք`;
- paddle drops the hyphen at a line's end.

`ղ/զ` and `գ/դ` would go in this book's common-errors list.

**The Bible check.**
- 690 of the 906 lines (76%) matched a passage of the 1895 Bible (arak29).
- Scored on letters and word breaks, the engines are 2.7% (tesseract) and 2.1% (paddle) off
  the Bible. The correctors are 1.05% (Gemini argon), 1.14% (GPT) and 1.25% (Opus).
- The two printings often differ: on 100 lines all five streams agree with each other and
  not with the Bible (`եօթներորդ`, `վաղորդեայն`, `սիովն`). By eye, some of those are errors
  both engines share (`դայ` for `գայ`).
- So the Bible is evidence to route lines by, never an answer key.
- The trio agrees on 548 of the matched lines. 37 of those differ from the Bible but are not
  among the 100. By eye most are one of these, and only a handful could be trio mistakes:
  - matched to a similar wrong passage (Gen 1's refrains);
  - words printed abbreviated (`զօրութբ`);
  - this printing's spelling.

**Cost and time.** The trio cost $4.63 at list prices ($2.61 Gemini, $1.70 Opus, $0.32
GPT), against the $3.72 estimate. That is $0.46 a page, against the Տօնացոյց's $0.30.
Gemini's input was 0.53M tokens, not 0.39M, because this scan's 300-DPI renders are wider
(2,580 px, not 2,190). About 810 text pages come to roughly $375 at list prices, less with
Gemini on batch. Local time for 10 pages: kraken 2.3 min, paddle 5 min, surya 35 s, each
engine 15 s.

**Not measured yet:**
- punctuation, case and `՚ի` (the check compares letters);
- the 24% of lines that are not Scripture (headings, rubrics, small print), where the trio
  agrees on 81.9%;
- missing or clipped lines.

The typed lines below measure the first two.

## Typed lines (2026-12-21)

150 lines typed blank by the maintainer. 7 were marked **Bad crop** (box clips the text,
4.7%: pp.101 twice, 520, 610, 701, 790 twice) and left out, leaving 143 (96 the trio agrees
on, 47 it doesn't). Disagreements with the trio were checked against the page and the 1895
Bible, and the typist corrected the slips they agreed with before scoring. Every score is given twice: **exact**
(the Phase 11 comparison, spaces dropped) and **letters only** (every mark that isn't a
letter or digit dropped: punctuation, the accent marks `՛ ՜ ՞`, the abbreviation mark and
the apostrophe `՚`; case and spelling still count).

| wrong lines | exact | letters only |
|---|---|---|
| the trio's consensus (`+rules`) | 3 of 96, 3.1% (95% upper 7.9%) | **1 of 96, 1.0% (95% upper 4.8%)** |
| the Տօնացոյց's consensus | 3 of 166, 1.8% (95% upper 4.6%) | |
| Gemini argon `+rules`, weighted to the pages | 7.6% | 1.7% |
| Opus 5.5 `v4-all`, weighted | 11.0% | 3.8% |
| GPT 6.2 Sol, weighted | 12.7% | 5.9% |
| tesseract `hye-calfa-n`, weighted | 51.2% | 31.0% |
| paddle `calfa-tiny`, weighted | 39.5% | 22.6% |

- **The consensus's errors are small marks.** Exact: a doubled letter dropped (`մինչչեւ`,
  Jer 1:5, the only letter error), a `՛` dropped (`հաւատա՛`), and the `Ալէ″` mark read as
  one `՛` instead of `՛՛`. The flagged lines show the same: the readers miss `՛` and `՞`
  (`ո՛չ`, `ժամանակի՞`) and raised dots, which no corrector restores.
- **Exact, the consensus is no better than the Տօնացոյց's** (3.1% against 1.8%; the
  intervals overlap). Letters only, 1 error in 96.
- **Gemini is the strongest single reader here**, more clearly than on the Տօնացոյց: 2 letter
  errors in 47 flagged lines, against Opus's 7 and GPT's 12. The `՚ի` rule halves its exact
  errors on flagged lines (25 → 12); it changes nothing for the other two.
- **The Bible check as a detector:** of the 70 typed consensus lines matched to Scripture it
  flags 20, 2 of them wrong; it misses none of the wrong ones. Too few errors to rate it.
- **96 lines bound the consensus error at 4.8%**, not lower. To bound it near 1% takes
  several hundred typed consensus lines, as the Տօնացոյց's audit plan sets out.
- Not measured: missed lines (no box at all), which typing can't find.


## Prompt A/B: jv4 vs jv5 (2026-12-21)

`jv5` = `jv4` + this book's look-alike letters (ղ/զ, դ/գ, ա/տ/ս, բ/ք), doubled letters, and
"transcribe what is printed, even where it differs from the Bible". Gemini only, the same
10 pages, $2.55. **No gain: `jv4` stays.**

| Gemini `+rules`, 143 typed lines | exact wrong (weighted) | letters wrong (weighted) |
|---|---|---|
| `jv4` | 3 + 12 (7.6%) | 1 + 2 (1.7%) |
| `jv5` | 3 + 13 (8.0%) | 1 + 4 (2.5%) |

(consensus + flagged lines.) `jv5` changed the letters of 18 of the 906 lines; on the typed
ones it fixed none and broke 2 (`զօր` → `զոր`, `սփիւռդ` → `սփիւռս`). It did not restore
`մինչչեւ`. The list was drawn from these pages, so even a gain would have been an upper
bound.

**Not the same model.** `gemini-4` asks for `gemini-4-argon`; the `jv4` run (2026-12-15)
was served by argon, the `jv5` run by `gemini-4-carbon` (`served_by` in the replies). The
A/B compares prompt and model together.

## A first pass under $50: Gemini alone, batch, low-res images (2026-12-21)

With the corrector's `--batch` and `--image-res` (PR #161, copied into the pilot root), on
`gemini-4-carbon` (argon's requests are now answered by carbon). Costs at argon's list
price, $4 / $20 per MTok, batch $2 / $10. Carbon's own rate is still to be checked on the
billing page.

| Gemini arm | input / page | 10 pages | book (~815 pages) | letters wrong, weighted | 95% upper (Fay–Feuer) |
|---|---|---|---|---|---|
| argon `jv4`, high, standard | 53.2k | $2.61 | ~$212 | 3 (1.7%) | 5.0% |
| carbon `jv4`, **low**, batch | 15.7k | $0.61 | **~$49** | 3 (1.7%) | 5.0% |
| carbon `jv3`, text only, batch | 3.9k | $0.29 | ~$24 | 5 (2.5%) | 6.1% |

- The low-res run's $0.61 includes one page retried the standard way (p.610, misaligned):
  $0.53 of it was the batch, $0.08 the standard calls.
- **Skip lines where Gemini matches an engine** (low-res arm): 81% of the lines are
  skipped; of the 107 typed lines it skips, 1 is wrong in letters (0.5% weighted, 95% upper
  4.4%). The other 19% go to review.
- 143 typed lines can't bound the rate much below 5%, whatever the true rate is.

## The book run's setup, end to end on the pilot (2026-12-21)

Drop capitals attached by `initials.py` (PR #162; applied to the pilot's verified pages by
reopening them), the drop-cap list from `experiments/drop_caps/sweep.py`, both engines
`--drop-caps`, then `correct.py --model gemini-4-carbon --prompt jv4 --image-res low
--batch --drop-caps --redo`. **$0.50 for the 10 pages, all at batch price (no standard
retry): about $41 for the book's 818 pages** at argon's list price.

- The 5 drop-capital "bad crop" lines now hold their capital, and the engines and Gemini
  read it (`Եւ նստաւ…`, `Իսկ Սօղոս…`, `Յակովբոս…`). They are untyped again; 3 typed
  lines whose box only lost a sliver of a capital kept their text (`restored_from`).
- On the 143 typed lines: 4 wrong in letters, 2.1% weighted (95% upper 5.5%; the earlier
  low-res run got 3: one more `ղ/զ`-type slip, run to run). **Skipping the lines where
  Gemini matches an engine** skips 81.9%, with 1 of the 105 typed skipped lines wrong
  (95% upper 4.4%): under the 5% target. The rest go to review.

## The book-wide run (2026-12-21 → 22)

`setup_root.py --pages 7-824 --code <#162's branch>` → `run_book.sh` (local, free; both
since moved to a checkout and the `grabar-chashots` root, multi-book step 3) →
`correct.py --model gemini-4-carbon --prompt jv4 --image-res low --batch --drop-caps`, in two
stages: PDF 7–106 first, the bill checked, then the rest.

- **Layout, no review:** 818 pages, 72,938 lines (median 90 a page); pp.425, 426, 620 and
  662 are blank. 1,530 drop capitals attached automatically, and 1,716 lines are read from a
  scaled crop. Kraken took 3.1 h, Paddle 8 h (~40 s a page), the rest 1.8 h.
- **Gemini:** every line has a reading. 1,665 calls in all, 0 pages failed; 33 lines have no
  usable Gemini reading after the re-ask and go to review.

| | pages | input tokens | output tokens | cost |
|---|---|---|---|---|
| stage 1 (PDF 7–106) | 100 | 1.66 M | 0.22 M | $5.64 (the bill: $5.64) |
| stage 2 (the rest but p.641) | 714 | 9.94 M | 1.53 M | $35.97 ($1.49 of it re-asks at the standard price) |
| p.641 (standard) | 1 | 11 k | 2 k | $0.08 |
| **the book** | **815** | **11.6 M** | **1.76 M** | **$41.69** |

- **The draft:** `make_draft.py` writes every page's lines in reading order into the
  book's `draft/`: what other agents read while no labeler serves the book. Until D3 it
  was `grabar-chashots/draft/`, the skipped lines plain and the rest flagged ⚑ with the
  engines' readings. Since D3 the book's folder is public, so until its final release the
  draft shows no groups and no engine's reading: no ⚑, no engines' line, and a line whose
  answer fell back to an engine's reading prints `_(no machine reading)_` (R1;
  `--groups` writes the grouped one). On the
  layout as it stands (step 3: 80 running headers no longer read as text; the 38
  decorations below deleted, and since then the 17 sheet signatures, with the groups
  regrouped: `grabar-chashots` 8c091b1): 72,803 lines, 12,365 flagged, 8 not read yet.
- **Decorations boxed as text** (2026-12-22): with no layout review, nobody deleted the
  boxes Paddle drew on ornaments, as the Տօնացոյց's reviewer did. 38 were found, all
  checked by eye on their crops: 30 rules between sections, 4 strips of two engravings
  (p.273, p.475), the strip of a third's border (p.427), 2 rows of a border band (p.567)
  and one fragment. 30 of them skipped review, since Gemini's reading («- -», a dash, or
  nothing) matched an engine's, so the draft printed them as text and the labeler would
  have served them only by chance in the audit. The two searches, on the corrector's
  readings after the run:
  - no letter and no digit in Gemini's reading: 30 lines, all decorations;
  - 1–3 letters (no digit) in a box at least 110 px a letter plus 150 px wide, or 300 px
    tall: 9 lines, 8 decorations and one real line cut through its middle (a bad crop,
    flagged already).

  The boxes were deleted through the review's `delete` op and the pages verified again
  (`grabar-chashots` 964798d), so every other line keeps its id, region and box, and the
  38 ids are retired; `migrate repair` dropped the one sampled line among them (p520.081,
  typed as a bad crop). A decoration Gemini reads as a longer run of letters passes both
  searches: contributors mark it as no text. A new book runs the same two searches once
  its corrector has read it.
- **Routing:** Gemini matches an engine on **60,430 lines (83.0%)**, which are skipped. That
  leaves **12,373 lines for review** (81.1% skipped in part 1, PDF 7–424, and 85.1% in
  part 2, PDF 427–824; median page 85%, lowest p.19 at 28%). These are the groups file's
  figures, `data/freezes/chashots-2026-cycle1.jsonl` at `grabar-chashots` 9e47d4b: 72,803
  lines, on the layout with the headers, decorations and signatures deleted. The first
  count, on the 72,938 lines before those deletions, was slightly higher: 60,537 and
  12,401. The pilot's typed lines put the skipped lines' letter error at 1/105 (95% upper
  4.4%).
- **Two Տօնացոյց settings in the code** tripped the run. Both are listed for the per-book
  hooks (`docs/backlog/multi_book_repo.md`, step 2):
  - `ceiling.EXCLUDED_PAGES = {641}`, the Paschal table, silently left this book's p.641
    (86 ordinary lines) out of the engines and the corrector. It was patched in the book
    root's copy; it is now a book rule (`EXCLUDED_PAGES`, `books/<id>.py`).
  - The page-number op writes PDF − 4: p.824 is labelled 820, and the print says 398.
- **Five batch jobs (~190 pages) waited 2.5 h** until the API project's spending cap was
  raised; they then finished within minutes, at batch price.
