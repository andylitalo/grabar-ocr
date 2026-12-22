#!/usr/bin/env bash
# The book-wide layout and engine pass, local and free: every step of the pilot's README
# up to the engines, for the book GRABAR_BOOK names, on the pages cut into its root
# (data_prep/cut_book_pages.py). No paid call: the corrector runs after, in stages (README).
#
#   GRABAR_BOOK=chashots experiments/chashots_pilot/run_book.sh ../grabar-ocr
#
# Run from a checkout (its code); the argument is the main checkout, whose venvs run the
# engines. A worktree needs the main checkout's gitignored ml_vision/tessdata linked in.
# It is a new book's first pass: it refuses a root that already has its paddle-filled
# baseline, which is pinned and never regenerated. Each step prints a dated line to stdout;
# run it with a log, in the background.
set -euo pipefail
: "${GRABAR_BOOK:?set GRABAR_BOOK (books/books.toml)}"
M=$(cd "${1:?usage: GRABAR_BOOK=<id> $0 <main checkout>}" && pwd)
EXP=$(cd "$(dirname "$0")" && pwd)
cd "$EXP/../.."
export PYTHONPATH=.
ROOT=$("$M/.venv/bin/python" -c "import books; print(books.root())")
if [ -e "$ROOT/data/lineseg_survey/paddle-filled/baseline_sha256.json" ]; then
  echo "$ROOT already has its paddle-filled baseline: this pass is for a new root" >&2; exit 1
fi
if [ ! -s ml_vision/tessdata/hye-calfa-n.traineddata ]; then
  echo "no ml_vision/tessdata/hye-calfa-n.traineddata here: link the main checkout's in" >&2; exit 1
fi
P=$( { ls "$ROOT/data/pages" 2>/dev/null || true; } | sed 's/\.pdf$//' | sort -n | paste -sd, -)
if [ -z "$P" ]; then
  echo "no pages in $ROOT/data/pages: cut them first (data_prep/cut_book_pages.py)" >&2; exit 1
fi
echo "== $GRABAR_BOOK: root $ROOT, $(echo "$P" | tr , '\n' | wc -l | tr -d ' ') pages"
step() { echo "== $(date '+%F %T') $*"; }

step "kraken: renders + lines"
"$M/dev/venv-grabar/bin/python" dev/kraken_segment.py --pages "$P"
python3 dev/lineseg_survey/run_kraken.py --pages "$P"
step "paddle lines"
"$M/dev/lineseg_survey/.venv-hyocr/bin/python" dev/lineseg_survey/run_hyocr.py --config paddle --pages "$P"
step "surya lines"
"$M/dev/lineseg_survey/.venv-surya/bin/python" dev/lineseg_survey/run_surya.py --pages "$P"
step "paddle-filled"
"$M/.venv/bin/python" dev/lineseg_survey/ensemble.py --write --pages "$P"
step "layout, no review (page number, drop capitals, unclip)"
"$M/.venv/bin/python" "$EXP/accept_layout.py"
step "line crops"
"$M/.venv/bin/python" -m dev.ocr_eval.ceiling export
step "drop-cap list + scaled crops"
"$M/.venv/bin/python" experiments/drop_caps/sweep.py features
"$M/.venv/bin/python" experiments/drop_caps/sweep.py detect
"$M/.venv/bin/python" -m dev.ocr_eval.export_crops --set book --drop-caps
step "tesseract"
"$M/.venv_ml/bin/python" -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set book --drop-caps
step "paddle"
"$M/dev/lineseg_survey/.venv-hyocr/bin/python" -m dev.ocr_eval.run_paddle --set book --drop-caps
step "done"
