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
- `docs/phase_9_line_segmentation_review.md` — **review done, gate passed 2026-11-23**; "After the gate" done (steps 1–3 #30, step 4 the strata recomputed 2026-11-30); Vol I season headings marked (#44, 2026-11-30); region-keyed migration steps 1–5 on `main` 2026-12-03 (#51, #59, #52 with step 4b and step 5; answers in `grabar-ocr-private`), step 6 done (#75, 2026-12-03; `docs/backlog/region_keyed_data.md`, "Where the migration stands"); p.641's text from the closed form plus 22 typed lines (#113, #117), merged into `corpus/` when it is rebuilt from the export (#122, 2026-12-08); a fresh layout review starts with drop capitals attached to their lines (`initials.py`, #162, 2026-12-21; for a book without a review, the Տօնացոյց unaffected)
- `docs/phase_11_ocr_comparison.md` — **decided 2026-12-02**: the first pass skips lines a consensus of correctors agrees on (the trio argon + Opus 5.5 `v4-all` + GPT 6.2 Sol, `՚ի` rule). Book-wide run done 2026-12-04 (#90). Audit numbers recorded (#93); capital check built (#94, 120 typed / 279 agreed / 45 flagged of 444); `audit_plan.py` and the stage-0 estimates (#97: consensus 1.81%, flagged 9.52%); each look's catch rate pinned to the plants scored by its completion (#124, 2026-12-08); Gemini's cost (#161, 2026-12-21): `gemini-4-argon` is now answered by `gemini-4-carbon`, so `correct.py` refuses an answer from a model other than the one asked for, `--image-res` sets the line images' resolution (low read as well as high on the Ճաշոց pilot's typed lines), and `--batch` sends Gemini batch jobs at half price. Next: none before R0; then human review of the output → v6 vs v4
- `docs/phase_10_ocr_test_set.md` — built 2026-10-04 (12 lines typed), not scheduled: Phase 11 chose on the ceiling sample instead. The layout review it waited for is done; the 300-line set would check that choice on the display and drop-cap strata, which the ceiling sample under-covers
- `docs/phase_8_line_segmentation_survey.md` — done: the `paddle-filled` line baseline
- `docs/phase_12_hosted_labeler.md` — **deployed, R0 under way** (`labeler_app/`): contributors correct the book-wide OCR at `ocr.andylitalo.com`, uncertain lines first with a random audit of the rest ("Progressive review"). A–C (#79, #83, #85), D1 (#88), D2 (#89), E1 (#94), E2 (#95) merged, D3 deferred; deployed 2026-12-05 (#98, #100) with the frozen run's 183 pages and the gold lines; the draft-only export (#101). Since, 2026-12-06 → 11: the screen (#103, #107, #111, #115, #121), the `՚ի` rule and chapter numerals in the fold (#105, #109), plants (#108, #110, #118, #120, #123), the admin page and its accuracy panel (#112, #124), practice pages and trust (#114, #116, #119), text caps (#120), alerts and a rough accuracy estimate (#127), practice feedback and poorly printed letters (#128, #129), typo marks (#131, #132), audit items revert plants as the export does (#134), the contributors' accuracy panel (#136), cleanups (#138); R1 designed (#139) and built: trusted labelers (#140), blind known-answer checks (#141), the whole-line confirm (#142); the practice keys loaded 2026-12-08; the empty box's prompt at the typed size (#144); the machine draft published during R0, ahead of R2 (step 9, #145, #147, 2026-12-15): `machine-draft-1`, a `draft` release locking no page, as `corpus/book.grabar.draft.md` with its `certainty.json`; showing labelers the text with the latest corrections is to be planned (maintainer). Since, 2026-12-15 → 22: admins download a working snapshot of the text (#146); the contributor agreement at sign-in (#148), its refusal wording (#150), and who accepted it in the private export (#151); the polished labeling screen (#153); practice sets (#154): two pages a set, passed with no new error and at least half the set's plants, at most 3 sets, "The key looks wrong" disputes, and `promote-practice`, which writes keys in the transcriptions' format (#165); admins open a chosen page and correct a done line by a report (#164); the misprint panel (#166). Practice pages live: p497 and p610 (2026-12-08), p517 and p616 (2026-12-22, keys checked line by line); each set pairs a Volume I page with a Volume II page (pp.553–643; maintainer, 2026-12-18). Since, 2026-12-23: a second book in the labeler (`docs/backlog/second_book.md`, steps 1–3: the book key #176, #177, #178; serving by book #182; trust and practice per book #184; provisional rules #187); grown checks G1, their selection and loading (#183, "R1 design", Part 3); the accuracy panels answer when no plant has been caught (#186); the UX redesign, phase 1: a shared top bar, admin views by hash, one row per finished page, paging on the client (#188). Since, 2026-12-23 → 25: grown checks G2, serving and the admin tile (#190); the Ճաշոց's step 4 (#192, #194, #195, #199) and its load on live, open to contributors since 2026-12-24 (`second_book.md`), with `requeue-provisional` (#196) and #197; the labeler built for many books (`docs/backlog/book_catalogue.md`, #202): the registry as its one source of books (#203), a `book` table (#204), practice that pauses on a book out of live (#206), the book catalogue (#205); the Ժամագիրք registered as a research book with its class survey (#207). Since, 2026-12-25 → 28: any line correctable by an admin (#210); three repos for many books (`docs/backlog/multi_book_repo.md`, option D, #209): the guard on `grabar-books` (#211, #212), the repo created (D2), and the Ճաշոց published there (#213, D3, 2026-12-28), its line groups and engine readings withheld until its final release; the Ժամագիրք's licence cleared (#214). Live revision `labeler-00049-2qq` at `d24e012` (2026-12-25). Next: R0 goes on, with the next practice set p470 (key checked, ready) and p560 (labeled 2026-12-22, waiting on one open adjudication item); G2 served once 14 verified lines qualify (6 on 2026-12-23); then R2, invites; step 3, the moves (`dev/line_review` → `layout_app/`, `labeling_ui/` retired), is not done
- `docs/phase_13_reading_edition.md` — **decided 2026-12-16** (D0–D6 as recommended; plan #156): a normalized reading text linked to the scans, rebuilt from each labeler export (`edition/`). Step 2, the backbone (#157, 2026-12-16); step 3, joins, line-break ը and paragraph breaks (#159, 2026-12-17), its gate waiting on the maintainer's join rulings and the sample check. Step 4, the reader, is open (#160). Next: step 4; step 3's rulings and gate sample

**Workflow:** read the current phase doc before touching any code. Update the doc with findings before moving on.

## Repository Layout
```
books/              The book registry (books.toml): each book's data root; GRABAR_BOOK picks
                    one (default the Տօնացոյց, rooted here; docs/backlog/multi_book_repo.md).
                    Also the guard on grabar-books (public_check.py, pre-push) and the copy
                    into it (publish.py)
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
edition/            Phase 13 reading edition: the normalized text linked to lines and boxes,
                    built from a labeler export (see edition/README.md)
experiments/        One-off experiments and sweeps (drop caps, Gemini budget, v4 JSON)
data_prep/          Pre-processing: PDF → pages → column crops → line crops
ml_vision/          TrOCR / Tesseract fine-tuning, evaluation, LLM-correction scripts
labeling_ui/        FastAPI app for human region-labeling / ground-truth (the crop=human path)
docs/               Phase planning docs + recorded findings (version-controlled)
data/               Data, apart from code: committed ground truth and outputs (column boxes,
                    blank markers, line-seg survey + reviews in data/lineseg_survey/, verified
                    lines, OCR predictions); PDFs, renders and crops stay ignored; the
                    transcriptions are in `grabar-ocr-private` ("Data storage")
reports/            Committed scores and result write-ups
tests/              pytest suite (`uv run pytest`)
```

## Key Conventions
- **To read the book's Grabar, start with `corpus/book.grabar.draft.md`** (the book-wide
  run, one line id per line). `corpus/book.grabar.md` is the older first run: it has far
  less text on pp.479, 550, 576, 596, 602, 620 and 634 (p.550, January 5, is nearly
  empty). It stays until `corpus/` is rebuilt from the labeler's release export
  (`docs/phase_12_hosted_labeler.md`, "Order of work", step 11), because the English
  (`book.english.md`, `pages/`), the `book.*.corrected.md` overlays and p.641 are still
  only there
- Python 3.11+; type-annotate all function signatures; `pathlib.Path` over `os.path`
- Secrets (API keys) go in a gitignored `.env` — never in code or git. The hosted
  labeler's secrets live in Secret Manager (Phase 12, "Deploy")
- GPU device selection via `CUDA_VISIBLE_DEVICES` env var — no hardcoded device indices
- All training runs log to Weights & Biases; evaluation reports CER via `jiwer`
- **Scratch: make a new directory, don't wipe one.** Every `rm -rf` stops for the
  maintainer's approval. For each scratch run, make a fresh directory inside the Scratchpad
  directory your environment section names: `mktemp -d <that dir>/<name>.XXXX` prints its
  path. Shell variables don't carry between your commands, so use that printed path
  literally afterwards, e.g.
  `mkdir <printed path>/priv && cp -R ../grabar-ocr-private/transcriptions <printed path>/priv/`.
  To start over, make another one. Leave old ones in place: the scratchpad is cleaned up
  on its own.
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
- **Books' data live in `grabar-books`** (`docs/backlog/multi_book_repo.md`, option D): a
  public repo, cloned beside this one, with one folder per book (`books/<id>/`, each with
  its LICENSE), CC BY-NC 4.0. The registry (`books/books.toml`) names each book's root; the
  Ճաշոց's is `../grabar-books/books/chashots`, the Տօնացոյց stays rooted here until D6, and
  a research book's root is under `runs/`. A book gets there only by `python -m
  books.publish <id>` and a push through the pre-push hook (`git config core.hooksPath
  .githooks` in each clone), which runs `books.public_check`; a GitHub Action reruns it.
  Before a book's final release its line groups and engine readings stay out. Workers
  never write or push there: the subagent guard refuses it.
- **Answers live in a private repo.** This repo is public, and the hosted labeler
  (`docs/phase_12_hosted_labeler.md`) reuses typed lines as hidden gold. The transcriptions
  (ceiling, test set, `stale/`, sample picks, pick lists), and later the gold lines and
  practice keys, are in `grabar-ocr-private`, cloned beside this repo
  (`../grabar-ocr-private`, or set `GRABAR_OCR_PRIVATE`); `tr.TRANSCRIPTIONS_DIR` is its
  `transcriptions/`; tools that read it go through `tr.transcriptions_dir()`, which refuses
  when the checkout is missing. Tests that read the answers skip when it is absent. Never commit answer files
  to this repo (`.gitignore` excludes `data/transcriptions/`).
