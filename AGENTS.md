# Grabar OCR — Project Guide for Coding Agents

## Project Goal
Digitize the Classical Armenian (Grabar) **Տօնացոյց**, pp.453–643 (Bolorgir type, two
volumes), from page scans into a line-by-line, citable text with an English translation.
Every line keeps a stable id and its place on the page, so `armenian-lectionary` can cite
entries by reference.

## Architecture in One Paragraph
Everything runs locally on a Mac; LLM correction and translation are paid API calls. The
first corpus (`corpus/`) was made by `pipeline/`: projection line slicing → Tesseract
(`hye-calfa-n`) → Gemini correction → Gemini translation. The rebuild starts from
human-verified line boxes (`dev/line_review/`, `data/verified_lines/`), reads them with
the Calfa engines (`hye-calfa-n`, `paddle-calfa-tiny`) and corrects them with a consensus
of LLM correctors (one per maker; `dev/ocr_eval/`): the first human pass skips the lines
they all agree on. The book-wide run's outputs live in GCS (`gs://grabar-ocr-outputs`,
tracked by `data/ocr_outputs/`), and contributors will correct them in a hosted labeler
(`labeler_app/`, `docs/phase_12_hosted_labeler.md`).

## Gated-Phase Development Model
All implementation is guided by phase documents in `docs/` (version-controlled — shared planning + findings). Each phase has a measurable **gate condition**. We do not write code for Phase N+1 until Phase N's gate is passed and its findings are recorded in the phase doc.

This matters because early phases test assumptions (e.g., "does off-the-shelf TrOCR work at all on Bolorgir?"). If an assumption fails, the next phase changes — often significantly. Building ahead of validation wastes effort and obscures where the real problem is.

**Current phase docs** (all phases: `docs/phase_*.md`; the staged order: `docs/backlog/README.md`):
- `docs/phase_9_line_segmentation_review.md` — **review done, gate passed 2026-11-23**; "After the gate" done (steps 1–3 #30, step 4 the strata recomputed 2026-11-30); Vol I season headings marked (#44, 2026-11-30); region-keyed migration steps 1–5 on `main` 2026-12-03 (#51, #59, #52 with step 4b and step 5; answers in `grabar-ocr-private`), step 6 done (#75, 2026-12-03; `docs/backlog/region_keyed_data.md`, "Where the migration stands")
- `docs/phase_11_ocr_comparison.md` — **decided 2026-12-02**: the first pass skips lines a consensus of correctors agrees on (one per maker, `՚ի` rule): the trio argon + Opus 5.5 `v4-all` + GPT 6.2 Sol. On 208 typed ceiling lines it skips 94.1% (baseline 62.3%), residual 0.95% of the book (95% upper 3.2%); the 99.9% screen fails. The GPT check (B) kept the trio over the pair (GPT right, pair wrong on 17 of 157); argon beat 3.1 Pro 5 to 10 wrong; the image-only veto isn't adopted; a word-initial `ըղ` rule is a candidate. **Book-wide run done 2026-12-04** (code `0e1c116`, published to `gs://grabar-ocr-outputs`; manifest, settings and the `cycle1` freeze in #90): 183 pages, 14,127 lines, 11 streams; the trio agrees on 13,358 (94.6%); consensus 11,235 (79.5%), flagged 2,892 (20.5%); 3 fallback lines, all flagged. Spend $55.82 (estimate $58.24). The audit numbers are recorded (#93, "Fixed at the book-wide run"): groups after `load` 11,210 / 2,917, plants 4% on both strata, every bound at the lowest *c*<sub>L</sub> over all strata, α 0.025 consensus / 0.015 flagged / 0.01 for *c*; plan file `data/audit/review-2026-cycle1.json`. The capital check is built (drop-cap step 4, #94): 120 typed, 279 agreed, 45 flagged of 444 drop-cap lines. Next: the follow-up that adds `dev/ocr_eval/audit_plan.py` (reproduces the numbers, checks the plan file) and the flagged group's stage-0 estimate, before the machine draft is published; then Phase 12
- `docs/phase_10_ocr_test_set.md` — built 2026-10-04 (12 lines typed), not scheduled: Phase 11 chose on the ceiling sample instead. The layout review it waited for is done; the 300-line set would check that choice on the display and drop-cap strata, which the ceiling sample under-covers
- `docs/phase_8_line_segmentation_survey.md` — done: the `paddle-filled` line baseline
- `docs/phase_12_hosted_labeler.md` — **building** (`labeler_app/`): contributors correct the book-wide OCR at `ocr.andylitalo.com`, uncertain lines first with a random audit of the rest ("Progressive review"). A–C (#79, #83, #85), D1 (#88), D2 (#89), E1 (#94: the capital field, the per-stratum bound) and E2 (#95: the release export, the release lock, public ids and credit, `certainty.json`) merged; D3 deferred. Before R0 ("Order of work", steps 3 and 5): the seed and `load` from the frozen book-wide run, the machine draft's export as a data PR of its own, the deploy, and step 3, the moves (`dev/line_review` → `layout_app/`, `labeling_ui/` retired)

**Workflow:** read the current phase doc before touching any code. Update the doc with findings before moving on.

## Repository Layout
```
corpus/             Productionized deliverable: the digitized + translated book,
                    per-page md + per-line json + manifest (committed). Built from the
                    blessed runs by `python -m pipeline.promote` (see corpus/README.md).
pipeline/           The pipeline that made corpus/: modular crop→slice→ocr→correct→
                    translate orchestrator (see pipeline/README.md). Outputs to
                    runs/<config-slug>/ (gitignored scratch).
dev/line_review/    Phase 9 review UI: fix and verify line boxes, mint line ids, transcribe,
                    `migrate repair`
dev/lineseg_survey/ Phase 8 segmenter runners and scoring
dev/ocr_eval/       Phase 10–11 engine runners, ceiling sample, LLM corrector, scoring
dev/kraken_review/  The older review UI that dev/line_review grew from
labeler_app/        Phase 12 hosted labeler: FastAPI, psycopg 3 and plain SQL, a uv workspace
                    member with its own dependencies (see labeler_app/README.md)
grabar_shared/      Stdlib-only package the labeler, the layout tools and the scoring share:
                    the Phase 12 text rules, the audit draw, stats
data_prep/          Pre-processing: PDF → pages → column crops → line crops
ml_vision/          TrOCR / Tesseract fine-tuning, evaluation, LLM-correction scripts
labeling_ui/        FastAPI app for human region-labeling / ground-truth (the crop=human path)
docs/               Phase planning docs + recorded findings (version-controlled)
data/               Data, apart from code: committed ground truth and outputs (column boxes,
                    blank markers, line-seg survey + reviews in data/lineseg_survey/, verified
                    lines, transcriptions, OCR predictions); PDFs, renders and crops stay ignored
reports/            Committed scores and result write-ups
tests/              pytest suite (`uv run pytest`)
```

## Key Conventions
- Python 3.11+; type-annotate all function signatures; `pathlib.Path` over `os.path`
- Secrets (API keys) go in a gitignored `.env` — never in code or git
- GPU device selection via `CUDA_VISIBLE_DEVICES` env var — no hardcoded device indices
- All training runs log to Weights & Biases; evaluation reports CER via `jiwer`
- **Scratch: make a new directory, don't wipe one.** Every `rm -rf` stops for the
  maintainer's approval. For each scratch run, make a fresh directory inside the Scratchpad
  directory your environment section names: `mktemp -d <that dir>/<name>.XXXX` prints its
  path. Shell variables don't carry between your commands, so use that printed path
  literally afterwards, e.g. `cp -R ../grabar-ocr-private <printed path>/priv`. To start
  over, make another one. Leave old ones in place: the scratchpad is cleaned up on its own.
- **Venvs.** To change the project `.venv`'s Python, run `uv sync --python 3.11`: uv
  replaces the venv itself. The engine venvs (`.venv_ml`, `dev/lineseg_survey/.venv-hyocr`)
  stay in the main checkout: a worker returns a change to them as a decision.

## Parallel work and stacked PRs
Several sessions work at once, usually dispatched by `/grabar-orchestrate`. These rules keep
their branches from colliding:

- **The Stack section is the landing order.** When PRs stack, the bottom PR's description
  has a `## Stack` section: each PR, its base, the order they land in, and each merge
  method. Every PR stacked on it links there. Land in that order. To land differently,
  raise it as a decision for the maintainer, who alone changes the section.
- **Branches others build on move forward by merge.** Before rewriting a branch, run
  `gh pr list --base <branch>`. When any PR is stacked on it, merge its base into it and
  push normally. Rebase and `--force-with-lease` only a branch nothing is built on. Generated
  data is regenerated only when a scratch rebuild on the new base differs from what's
  committed.
- **Status has two owners.** A PR updates its own step's status in the docs: its subsection,
  or its existing bullet in a pick-up note. Everything else in the docs that says what stands and
  what's next (shared pick-up notes, "Next" lists, the staged order, this file's phase list
  and frozen paths, and any new bullet in a shared note) belongs to the orchestrator, which
  edits it in one status PR after a round's merges.
- **Frozen paths.** While a format change is in progress, its files are frozen on `main`: a
  PR into `main` adds no reader or writer of them, and reviewers grep for both. The
  orchestrator lists them here before the change is dispatched and clears them after it
  merges. Frozen now:
  none.
- **Every hand-off names its owner.** "Another session will…" names the PR or the
  orchestrator task that will do it.
- **State comes from git and GitHub.** Before acting on what a memory, another session or a
  relayed message says about a PR or branch (open, merged, closed, whose), check it with
  `gh pr view` and `git fetch`.

## Data storage
**Rule of thumb:** if a person wrote it, or it's small and stable, it goes in git. If a script
made it and it's big or will be remade, it goes outside git with a manifest.

- **In git:** ground truth and curated data: transcriptions, column boxes, blank markers,
  verified lines, survey reviews. Also small derived outputs that are expensive or can't be
  remade, such as nondeterministic, paid Gemini runs on the test set (`data/ocr_predictions/`,
  ~9 MB). Summary scores go in `reports/`.
- **Never in git:** PDFs, page renders, column and line crops (already ignored in
  `.gitignore`).
- **Machine-written files that are committed** get a `linguist-generated` entry in
  `.gitattributes`, so PR diffs stay reviewable. Add a pattern whenever a new committed
  output directory appears.
- **Separate PRs for code and data.** When a change produces large machine-written data
  (more than ~1,000 lines or ~1 MB of files marked `linguist-generated`), split it in two:
  1. **Code PR**, targeting `main`: the scripts, tests, docs and reports (summary scores),
     plus any small hand-made data. This is the PR that gets a real review.
  2. **Data PR**, stacked on the code PR: only the regenerated outputs. Its description
     says how to rebuild them: the exact command, and the code commit (SHA) it was run
     from. Review it for spot checks and size, not line by line.

  Merge the code PR first. Then retarget the data PR to `main` **before** deleting the
  code branch, because deleting the base branch closes the stacked PR. If the data is
  small, or a code change and its outputs only make sense together (for example a test
  fixture), one PR is fine.
- **Committed machine-written data is diff-friendly text.** Write one record per line: a
  short header, then one compact JSON object per line, or nested lists such as polygons
  written inline instead of one number per line. Never gzip or commit binary formats: git
  can't store compact deltas between versions of them, and nobody can review them.
  - **Frozen, hash-pinned data keeps its exact bytes.** That includes the `paddle-filled`
    baseline (`baseline_sha256.json`) and the frozen Phase 4 sets. Don't reformat or
    regenerate them, even for a format-only change. The rule applies to new outputs, and
    to rewrites a reproduce test checks (e.g. `data/verified_lines/` via
    `rewrite_verified.py` and `test_verified_lines_reproduce`).
  - **Format changes only.** Rounding coordinates or dropping fields that can be
    recomputed changes the data itself. Do that only when designing a new format, after
    checking that nothing downstream reads those fields.
- **The book-wide OCR run (after the Phase 9 layout review).** Its outputs, the full book
  times every engine and prompt version, go in the GCS bucket `grabar-ocr-outputs`, tracked
  by a committed manifest (`data/ocr_outputs/`, written by `dev/ocr_eval/outputs.py`: path,
  sha256, layout, settings id, date, code commit), **not** committed to git. Rewriting
  large files on every iteration is what bloats history, and removing them later means
  rewriting history. Objects are never overwritten or deleted; a re-run supersedes.
  Publish from the main checkout only, never from a worktree, and commit the manifest in a
  data PR. Design: `docs/backlog/region_keyed_data.md`, "Book-wide outputs: GCS and a
  manifest".
- **Answers live in a private repo.** This repo is public, and the hosted labeler
  (`docs/phase_12_hosted_labeler.md`) reuses typed lines as hidden gold. The transcriptions
  (ceiling, test set, `stale/`, sample picks, pick lists), and later the gold lines and
  practice keys, are in `grabar-ocr-private`, cloned beside this repo
  (`../grabar-ocr-private`, or set `GRABAR_OCR_PRIVATE`); `tr.TRANSCRIPTIONS_DIR` is its
  `transcriptions/`; tools that read it go through `tr.transcriptions_dir()`, which refuses
  when the checkout is missing. Tests that read the answers skip when it is absent. Never commit answer files
  to this repo (`.gitignore` excludes `data/transcriptions/`).
