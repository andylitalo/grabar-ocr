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

## Where things stand (2026-12-22)

**1. Read the machine draft.** [`corpus/book.grabar.draft.md`](corpus/book.grabar.draft.md)
is the current machine text: the whole book's Grabar in one file (183 pages, 14,127 lines),
each line with a stable id for citing (`p<page>.<line>`), made for people and for their LLM
agents. Two Calfa OCR engines read every human-verified line, and three LLM correctors
(Gemini, Claude, GPT) reconcile their readings. No person has reviewed it yet: about 3.4% of
its lines are wrong, a point estimate from a small typed sample (95% upper bounds: 4.6% of
the lines the three correctors agree on, 20.5% of the rest). It has no English yet, and no
p.641 (the Great Paschal table).

**2. The first corpus.** [`corpus/`](corpus/README.md) also holds the older text: all 191
pages (184 with text, 7 blank) as Grabar plus English, page by page and line by line, made
by the local [`pipeline/`](pipeline/README.md) (projection line slicing → Tesseract → Gemini
correction → Gemini translation). Its lines are not stable or citable, the machine draft is
expected to be more accurate, and its known defects are in
[`corpus/ERRATA.md`](corpus/ERRATA.md). It stays until `corpus/` is rebuilt from the
reviewed text.

**3. Now: people correct the draft.** Contributors correct it in a hosted labeler at
`ocr.andylitalo.com`, the uncertain lines first, with a hidden random audit of the rest. A
release is published each time the book's 95% upper bound on wrong lines passes a bar:
1%, 0.5%, then 0.1%. The order of work is in
[`docs/backlog/README.md`](docs/backlog/README.md); it ends in entries that
[`armenian-lectionary`](https://github.com/andylitalo/armenian-lectionary) can cite.

| phase | what | status |
|---|---|---|
| [8](docs/phase_8_line_segmentation_survey.md) | line-segmentation survey | done: the `paddle-filled` baseline |
| [9](docs/phase_9_line_segmentation_review.md) | human review of every line box | done: gate passed 2026-11-23; stable line ids, sections and region keys by 2026-12-03 |
| [10](docs/phase_10_ocr_test_set.md) | blank-typed OCR test set | built; not scheduled, Phase 11 chose on the ceiling sample instead |
| [11](docs/phase_11_ocr_comparison.md) | OCR engine + corrector choice | decided: `hye-calfa-n` + `paddle-calfa-tiny`, then three LLM correctors; the first human pass skips the lines they all agree on ([ceiling report](reports/phase11_ceiling.md)). Book-wide run done 2026-12-04 |
| [12](docs/phase_12_hosted_labeler.md) | hosted labeler at `ocr.andylitalo.com` | deployed 2026-12-05; the first review round (R0) under way; machine draft published 2026-12-15; practice sets of a Volume I and a Volume II page, four pages live |
| [13](docs/phase_13_reading_edition.md) | reading edition: a normalized text linked to the scans | decided 2026-12-16; the backbone and the joins built (`edition/`); the reader under way |

Next, in order:

1. R0 goes on, then invites to more contributors (R2).
2. Pass A: contributors review the flagged lines, with the hidden audit of the agreed
   lines, which gives the first bound on those.
3. Rebuild `corpus/` from the labeler's release, with p.641.
4. Further review rounds, with a release at each bar passed.
5. Beside these, the reading edition (Phase 13): the reader, then the join rulings and
   their sample check, rebuilt from each release.
6. Build entries and dates ([`docs/backlog/book_structure.md`](docs/backlog/book_structure.md)).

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
corpus/          the shipped book: the machine draft (book.grabar.draft.md), per-page md +
                 per-line json + manifest, and hand-kept STRUCTURE / GLOSSARY / ERRATA /
                 TYPOS docs (corpus/README.md)
pipeline/        the pipeline that made corpus/: crop → slice → ocr → correct → translate,
                 with swappable stages (pipeline/README.md); draft_book writes the machine
                 draft from the labeler's export
dev/
  line_review/     Phase 9 review UI: fix and verify line boxes, mint stable line ids,
                   type transcriptions, `migrate repair`
  lineseg_survey/  Phase 8 segmenter runners and scoring
  ocr_eval/        Phase 10–11 engine runners, ceiling sample, LLM corrector, scoring
  kraken_review/   the older review UI that line_review grew from
labeler_app/     Phase 12 hosted labeler: FastAPI and Postgres (labeler_app/README.md)
grabar_shared/   stdlib-only package the labeler, the layout tools and the scoring share
edition/         Phase 13 reading edition: the normalized text and its links to lines and
                 boxes, built from a labeler export (edition/README.md)
data/            committed ground truth and small outputs: column boxes, blank markers,
                 survey reviews, verified lines, sections, OCR predictions, and the
                 manifest of the book-wide run's outputs in GCS (data/README.md). PDFs,
                 renders and crops are gitignored; the typed answers are private (Setup).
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
- **`corpus/`** (the digitized text, corrections and translation, the machine draft
  included): **CC BY-NC 4.0** — see [`corpus/LICENSE`](corpus/LICENSE). The OCR was
  produced with Calfa's models (`hye-calfa-n`, and from Phase 11 also `paddle-calfa-tiny`
  and `hye-open-ocr` line layout), all CC BY-NC 4.0; credit Calfa when reusing it.
  `corpus/LICENSE` lists every model in the chain, the draft's three correctors included
  (part C).
- **Committed engine outputs** (`data/ocr_predictions/`): **CC BY-NC 4.0**, same terms
  as the corpus — see the `LICENSE` in that directory. The transcriptions, kept in the
  private repo `grabar-ocr-private`, are under the same terms.
- Short OCR excerpts quoted as evidence in `docs/` and `reports/` are under the same
  terms as the corpus.
