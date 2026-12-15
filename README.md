# Grabar OCR

Digitizing a Classical Armenian (Grabar) liturgical book, the **Տօնացոյց** (Tōnatsʻoytsʻ,
pp.453–643, two volumes, Bolorgir type), from page scans into a line-by-line, citable text
with an English translation. Everything runs locally on a Mac, with paid LLM calls for
correction and translation.

## The book and its date

The scan is one bound volume of 646 pages. Its title page (scan p.5) reads *Ժամակարգութիւն
Հայաստանեայց Սուրբ Եկեղեցւոյ, յորում պարունակին Սաղմոս Դաւթի, Ժամագիրք Ատենի եւ
Տօնացոյց*: "the Order of Hours of the Holy Armenian Church, containing the Psalms of
David, the Ateni Book of Hours and the Tōnacʻoycʻ". Page numbers here are scan pages, the
numbers this project uses throughout.

| Scan pages | Part | Digitized here? |
|---|---|---|
| 1–6 | Cover and half-title (modern), the volume's title page (p.5), dedication (p.6) | no |
| 7–178 | **Psalter** (Սաղմոսարան; title page *Գիրք Սաղմոսաց Դաւթի*, p.7) | no |
| 179–452 | **Ժամագիրք Ատենի** (Book of Hours), "the order of the common prayer and the hours of the Holy Armenian Church" (title page, p.179) | no |
| 453–643 | **Տօնացոյց**, two volumes and a colophon | **yes** |
| 644–646 | blank | no |

The Տօնացոյց is the Church's calendar and directory of services
([`corpus/STRUCTURE.md`](corpus/STRUCTURE.md) has the full index):

- **Volume I (pp.453–551)** holds the feasts of the year, grouped by season into canons:
  Theophany and Nativity, Resurrection, Pentecost, Ascension, Transfiguration, Assumption
  and the Exaltation of the Cross. For each feast it gives the rubrics (how the service is
  done), the hymns, and the readings: psalm, prophet, apostle, Gospel, alleluia, litany
  and prayer.
- **Volume II (pp.553–641)** is the calendar. A short preface comes first. Then there is
  one section for each of the 36 year-types (*taregir*, by the date of Easter), giving
  each day's weekday, tone, Sunday number and saint or feast. It has no readings: its
  entries refer back to Volume I.
- **p.641** is the 532-year Great Paschal table: each year's *taregir* and epact.
- **pp.642–643** are the colophon of the 1915 printing.

**1915 is the date of this printing, not of the text.** This is the fourth Jerusalem
printing (St James press, August 1915). What is known:

- **The text is Catholicos Simeon I of Yerevan's arrangement**, printed at Etchmiadzin
  in 1774–75 and binding from 1777 (Ormanian, *Azgapatum* vol. 2, §§2124–2128). The 1915
  colophon (pp.642–643) says what has been in use "since the days of Lord Simēon of
  Yerevan" was kept unchanged.
- **The 1915 editors changed the form, not the order.** They changed spelling, rubrics,
  numerals and the form of reading references; set Volume II's tables as prose; and split
  merged saints' feasts. That is the colophon's own list; the editors are not named.
- **An earlier Jerusalem printing is dated 1868** (Simeon's arrangement, 2 vols). It is
  not known which number it is.
- **The tradition Simeon reworked is older.** The book attributes it to Sahak Partʻew,
  Giwt, Yovhannēs Mandakuni and Nersēs Šnorhali. How much of the 1915 text goes back
  before 1774 is open.

Sources, quotes and the open questions:
[`docs/backlog/edition_date.md`](docs/backlog/edition_date.md).

## Where things stand (2026-11-25)

**1. A first corpus has shipped.** [`corpus/`](corpus/README.md) holds all 191 pages
(184 with text, 7 blank) as Grabar plus English, page by page and line by line. It was made
by the local [`pipeline/`](pipeline/README.md): projection line slicing → Tesseract
(Calfa's `hye-calfa-n`) → Gemini 3.1 Pro minimal-edit correction → Gemini 3.5 Flash
translation. It is a draft. Its lines are not yet stable or citable, and the known defects
are in [`corpus/ERRATA.md`](corpus/ERRATA.md).

**2. Now: rebuilding it on verified lines.** The order is set in
[`docs/backlog/README.md`](docs/backlog/README.md): verified lines → OCR → correction →
entries that [`armenian-lectionary`](https://github.com/andylitalo/armenian-lectionary)
can cite.

| phase | what | status |
|---|---|---|
| [8](docs/phase_8_line_segmentation_survey.md) | line-segmentation survey | done: the `paddle-filled` baseline |
| [9](docs/phase_9_line_segmentation_review.md) | human review of every line box | review done, gate passed 2026-11-23; "After the gate" done: steps 1–3 (#30: retyped lines, engines re-run) and step 4 (strata recomputed, report committed, 2026-11-30) |
| [10](docs/phase_10_ocr_test_set.md) | blank-typed OCR test set | built; deferred, Phase 11 chose on the ceiling sample instead |
| [11](docs/phase_11_ocr_comparison.md) | OCR engine + corrector choice | decided: `hye-calfa-n` + `paddle-calfa-tiny` → Gemini 3.1 Pro **v4** → `՚ի` rule, **96.3%** of 163 typed lines error-free ([report](reports/phase11_ceiling.md)); a corrector comparison for a consensus first pass is planned in PR #29 |
| [12](docs/phase_12_hosted_labeler.md) | hosted labeler at `ocr.andylitalo.com` | planned, not built; the infrastructure smoke test passed |

Next, in order:

1. Mark the Vol I season headings (Phase 9's "After the gate" steps are done).
2. Move the data to region keys ([`docs/backlog/region_keyed_data.md`](docs/backlog/region_keyed_data.md)).
   This moves the typed answers to a private repo, and the book-wide run's outputs go to
   GCS rather than git.
3. Run the chosen OCR and correction over the whole book.
4. Contributors correct it in the hosted labeler. The target is 99.9% of lines correct.
5. Build sections, entries and dates ([`docs/backlog/book_structure.md`](docs/backlog/book_structure.md)).

Phases 0–7 (TrOCR and Tesseract fine-tuning, LLM post-correction, column detection, vision
correction) were tested on other pages of this same 1915 volume: the Psalter, the
*Ժամագիրք Ատենի*, and partly the Տօնացոյց itself (e.g. the frozen set's pp.499, 543 and
559, and Phase 6's column work). Their docs are in `docs/` and their results are in
`reports/`.

## How the work is run

The work is split into **gated phases**. Each phase has a doc in `docs/phase_*.md` with a
measurable gate, and the next phase starts only after the gate passes and the findings are
written down. Read the current phase doc before changing code. [`AGENTS.md`](AGENTS.md) has
the conventions, including the data-storage rules: what goes in git, separate code and data
PRs, and diff-friendly formats.

## Repository layout

```
corpus/          the shipped book: per-page md + per-line json + manifest, and hand-kept
                 STRUCTURE / GLOSSARY / ERRATA / TYPOS docs (corpus/README.md)
pipeline/        the pipeline that made corpus/: crop → slice → ocr → correct → translate,
                 with swappable stages (pipeline/README.md)
dev/
  line_review/     Phase 9 review UI: fix and verify line boxes, mint stable line ids,
                   type transcriptions, `migrate repair`
  lineseg_survey/  Phase 8 segmenter runners and scoring
  ocr_eval/        Phase 10–11 engine runners, ceiling sample, LLM corrector, scoring
  kraken_review/   the older review UI that line_review grew from
data/            committed ground truth and small outputs: column boxes, blank markers,
                 survey reviews, verified lines, transcriptions, OCR predictions
                 (data/README.md). PDFs, renders and crops are gitignored.
data_prep/       PDF → page renders → columns → line crops (Phases 0–6)
labeling_ui/     FastAPI app for drawing regions and labeling lines (the "human" crop path)
ml_vision/       TrOCR / Tesseract fine-tuning and LLM-correction scripts (Phases 1–5)
docs/            phase plans and findings, backlog/, labeler/ (contributor agreement, privacy note)
reports/         committed scores and result write-ups
tests/           pytest suite
```

## Setup

Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev                       # base env (.venv): pipeline, review UIs, LLM clients
uv run pytest                             # runs tests/

# heavy ML env (torch, transformers, Tesseract runners), only for OCR and training
uv venv .venv_ml --python 3.11 && uv pip install --python .venv_ml ".[ml]"
```

Some engines have their own environments: `dev/lineseg_survey/.venv-hyocr` (Paddle,
`hye-open-ocr`), `dev/lineseg_survey/.venv-surya` and `dev/ocr_eval/.venv-mlx`. See the
READMEs in `dev/lineseg_survey/` and `dev/ocr_eval/`. API keys (`GEMINI_API_KEY`,
`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) go in a gitignored `.env`.

The answers (typed transcriptions) are in the private repo `grabar-ocr-private`: clone it
beside this one (`../grabar-ocr-private`), or set `GRABAR_OCR_PRIVATE` to a checkout of it.
Without it the tools that read answers refuse to run, and the tests on the answer files
skip.

Source PDFs, page renders and crops are not in git. Tests that need them are skipped
when they're missing.

## Common commands

```bash
uv run python -m dev.line_review.app            # Phase 9 review UI, http://127.0.0.1:8092
uv run python -m dev.line_review.migrate repair # after re-verifying: move picks off reshaped lines, set their typed text aside
uv run python -m dev.ocr_eval.score             # re-score the Phase 11 engines and correctors
.venv/bin/python -m pipeline.cli --pages 486    # run the original pipeline on a page
.venv/bin/python -m pipeline.promote --range 453-643   # rebuild corpus/ from the pipeline runs
```

## License

- **Code:** Apache License 2.0 — see [`LICENSE`](LICENSE).
- **`corpus/`** (the digitized text, corrections and translation): **CC BY-NC 4.0** — see
  [`corpus/LICENSE`](corpus/LICENSE). The OCR was produced with Calfa's models
  (`hye-calfa-n`, and from Phase 11 also `paddle-calfa-tiny` and `hye-open-ocr` line
  layout), all CC BY-NC 4.0; credit Calfa when reusing it. `corpus/LICENSE` lists every
  model in the chain.
- **Committed engine outputs** (`data/ocr_predictions/`): **CC BY-NC 4.0**, same terms
  as the corpus — see the `LICENSE` in that directory. The transcriptions, kept in the
  private repo `grabar-ocr-private`, are under the same terms.
- Short OCR excerpts quoted as evidence in `docs/` and `reports/` are under the same
  terms as the corpus.
