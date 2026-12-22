#!/usr/bin/env bash
# The book-wide layout and engine pass, local and free: every step of the pilot's README
# up to the engines, on a root made by setup_root.py (e.g. --root runs/chashots_book/root
# --pages 7-824). No paid call: the corrector runs after, in stages (README).
#
#   experiments/chashots_pilot/run_book.sh runs/chashots_book/root ../grabar-ocr
#
# Each step prints a dated line to stdout; run it with a log, in the background.
set -euo pipefail
ROOT=$(cd "$1" && pwd)
M=$(cd "$2" && pwd)
EXP=$(cd "$(dirname "$0")" && pwd)
cd "$ROOT"
export PYTHONPATH=.
P=$(ls data/pages | sed 's/\.pdf$//' | sort -n | paste -sd, -)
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
# detect writes the list, then checks it against the Տօնացոյց's typed lines, which a fresh
# book doesn't have: go on when the list is written.
"$M/.venv/bin/python" experiments/drop_caps/sweep.py detect || test -s data/drop_caps/review-2026.jsonl
"$M/.venv/bin/python" -m dev.ocr_eval.export_crops --set book --drop-caps
step "tesseract"
"$M/.venv_ml/bin/python" -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set book --drop-caps
step "paddle"
"$M/dev/lineseg_survey/.venv-hyocr/bin/python" -m dev.ocr_eval.run_paddle --set book --drop-caps
step "done"
