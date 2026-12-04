# Phase 11 OCR engine comparison

Plan and results: `docs/phase_11_ocr_comparison.md`. Report: `reports/phase11_ocr_comparison.md`.

Every engine reads the same crops (`dev/line_review/crops.line_crop`, what the human
transcribed from) and predicts every sampled test line; `score.py` scores the lines
transcribed so far. Re-runs only predict lines an engine hasn't seen (`--redo` for all).

```bash
uv run python -m dev.ocr_eval.export_crops                          # after each "Top up sample"
.venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n
.venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-grabar
PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle
.venv_ml/bin/python -m dev.ocr_eval.run_trocr                       # ~5 s/line on MPS
uv run python -m dev.ocr_eval.run_gemini --model flash              # ~6 s/line, API
uv run python -m dev.ocr_eval.run_gemini --model pro                # ~25 s/line, API
PYTHONPATH=. dev/lineseg_survey/.venv-surya/bin/python -m dev.ocr_eval.run_surya   # needs llama-server; ~5 min load
PYTHONPATH=. dev/ocr_eval/.venv-mlx/bin/python -m dev.ocr_eval.run_dots           # MLX, ~1 s/line
uv run python -m dev.ocr_eval.score                                 # writes the report
```

**Drop-cap lines** (Phase 11, "Drop-cap lines") are read from their `scaled` crop: the
capital shrunk to the body text's size (`drop_caps.py`). The lines and their capitals' boxes
are listed in `data/drop_caps/review-2026.jsonl` (`experiments/drop_caps/sweep.py`). Export
their `scaled` crops beside the plain ones (`p520/<geometry>.scaled.png`), then give the
runners and the corrector `--drop-caps`, which records the list and the cut in their settings
(`common.drop_caps_settings`). The corrector refuses engine readings made without the same
setting, and needs `--redo` over corrections made from the plain crop:

```bash
uv run python -m dev.ocr_eval.ceiling export                       # every line's plain crop
uv run python -m dev.ocr_eval.export_crops --set ceiling --drop-caps
.venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set ceiling --drop-caps
PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle --set ceiling --drop-caps
```

| file | engine | venv |
|---|---|---|
| `run_tesseract.py` | `tess-calfa-n`, `tess-grabar` | `.venv_ml` |
| `run_paddle.py` | `paddle-calfa-tiny` (recognition only) | `.venv-hyocr` |
| `run_trocr.py` | `trocr-ft` | `.venv_ml` |
| `run_gemini.py` | `gemini-flash`, `gemini-pro` | repo `.venv` |
| `run_surya.py` | `surya` (block mode) | `.venv-surya` |
| `run_dots.py` | `dots-mocr` (MLX) | `dev/ocr_eval/.venv-mlx` (`uv venv -p 3.12` + `uv pip install mlx-vlm`) |
| `score.py` | CER table, breakdowns, noise floor, worst lines | repo `.venv` |

Engine confidence: `--confidence` on `run_paddle.py` and `run_tesseract.py` records each
character's probability and runner-up in `data/ocr_predictions/<set>/confidence/<engine>.jsonl`,
apart from the predictions file (format: `confidence.py`). `--sample` limits it to the set's
sample picks (`--set ceiling --confidence --sample`).

Predictions: `data/ocr_predictions/<engine>.json` (committed). Crops: `runs/ocr_eval/crops/`
(scratch, regenerable).

## Ceiling experiment (`ceiling.py`)

How often do the two Calfa engines err across the whole book? See the docstring of
`ceiling.py` for the steps (export every line, run both engines with `--set ceiling`,
sample, score). Type the sample at `/transcribe?set=ceiling`.

LLM correction (`correct.py`, `--prompt v2|v3|v4|v5`; v4 adds line images for disagreements, v5 shows them with
neighbouring lines)
and the `՚ի` rule (`rules.py`) write more prediction files to the ceiling set, scored the
same way.

## Routing rules (`routing.py`)

The routing rules beyond consensus (Phase 11 doc, "Routing rules beyond consensus"),
as decided 2026-12-01: hymn tone codes, day rows that break the calendar cycle, and
near-duplicate lines.
They are pure functions over `{line key: text}` and reading order, and only route lines.
`uv run python -m dev.ocr_eval.routing` measures them on the typed ceiling lines and writes
`reports/phase11_routing.md`.

## Book-wide outputs (`outputs.py`)

Page files of the book-wide run go to the GCS bucket `grabar-ocr-outputs`, tracked by
the committed manifest and settings table in `data/ocr_outputs/`. Writers publish (local,
upload, manifest record); a failed upload is queued for `push`; readers refuse a file
whose sha256 differs from its record; nothing is overwritten or deleted. Publish from the
main checkout only, never from a worktree (a `gs://` publish from one is refused). The
design and the cloud setup are in `docs/backlog/region_keyed_data.md`.

    uv run python -m dev.ocr_eval.outputs list | verify | push | pull <layout> <engine>

## The book-wide run (`bookwide.py`)

The engines and the trio read the `book` set (`--set book`: the ceiling crops, predictions
under `runs/bookwide/predictions/`, scratch), then `bookwide.py` publishes each stream per
page, computes every line's signals and group, and freezes them before any review.
First the crops, plain and scaled (local, free), and the audit seed (private, once):

    uv run python -m dev.ocr_eval.ceiling export
    uv run python -m dev.ocr_eval.export_crops --set ceiling --drop-caps
    uv run python -m dev.ocr_eval.bookwide seed

Then, in order (a `+rules` stream is published after `rules` has run on its member, and
after the member's own page is published):

    .venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set book --drop-caps
    .venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set book --drop-caps --confidence
    PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle --set book --drop-caps
    PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle --set book --drop-caps --confidence
    uv run python -m dev.ocr_eval.bookwide estimate [--pages 520,522]
    uv run python -m dev.ocr_eval.correct --set book --model gemini-4 --prompt v4 --drop-caps
    uv run python -m dev.ocr_eval.correct --set book --model opus-5.5 --prompt v4-all --drop-caps
    uv run python -m dev.ocr_eval.correct --set book --model gpt-6.2 --prompt v4 --drop-caps
    uv run python -m dev.ocr_eval.rules --set book corr-gemini-4-v4 corr-opus-5.5-v4-all corr-gpt-6.2-v4
    uv run python -m dev.ocr_eval.bookwide publish <engines, conf-…, members>
    uv run python -m dev.ocr_eval.bookwide publish <members' +rules>
    uv run python -m dev.ocr_eval.bookwide signals
    uv run python -m dev.ocr_eval.bookwide check     # what stops a freeze
    uv run python -m dev.ocr_eval.bookwide freeze
    uv run python -m dev.ocr_eval.bookwide status

Each engine runs twice: `--confidence` writes only the confidence file, not predictions,
and the run needs both. The engine venvs' dependencies aren't recorded anywhere: for this
run `.venv_ml` needed `shapely` (added 2026-12-04). Publishing to `gs://` needs fresh
Application Default Credentials (the gcloud login lasts about a day); an upload that
fails is queued, and `outputs push` sends it later.

`signals` always reads the whole book (routing runs across pages). Each page's header
carries the run's `inputs_sha256` (every source book-wide, and the seed's hash), so a run
stopped part-way is caught by `check`: run `signals` again until it finishes. A run on
unchanged inputs adds nothing.

**A smoke run** (e.g. pages 520 and 522): the engines and their confidence over the whole
book (free, and `signals` needs both engines on every page), the trio with `--pages
520,522`, `rules`, `publish`, then `signals --partial` (the other pages have no
corrector) and `check --pages 520,522`. That check accepts the partial signals on its pages,
and should print `2 pages, 0 problems`. `check` on the whole book lists every other page's
problems, and `freeze` refuses: a smoke run is never frozen.

Set `OCR_OUTPUTS_BUCKET=file:///…`, `OCR_OUTPUTS_DIR` and `OCR_OUTPUTS_CACHE` for a dry
run (`publish --from data/ocr_predictions/ceiling` publishes the committed ceiling files).

## The audit plan (`audit_plan.py`)

Checks the hand-written audit plan `data/audit/review-2026-cycle1.json` against the frozen
run and the labeler's bound rule, then prints Phase 11's audit tables ("What the rounds
buy", "Projected bounds"). Free and local: it reads neither the audit seed nor an API.
`--simulate RUNS` adds the simulated bars (`--seed`, default 0); `--bundle DIR` recounts the
lines shown per stratum from a seed bundle; `--stage0 --bundle DIR` prints each group's
stage-0 estimate from the typed ceiling lines (counts only, never a line id or text;
it reads the answers in `grabar-ocr-private`).

    uv run python -m dev.ocr_eval.audit_plan [--simulate 2000] [--bundle DIR]
    uv run python -m dev.ocr_eval.audit_plan --stage0 --bundle DIR
