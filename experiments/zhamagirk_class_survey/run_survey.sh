#!/usr/bin/env bash
# The survey's free pass, local and with no paid call: the Ժամագիրք's pages (scan
# pp.179-452 of the 1915 volume) through the Ճաշոց pilot's layout and engine steps
# (experiments/chashots_pilot/run_book.sh: kraken, paddle and surya lines, paddle-filled,
# the layout with no review and drop capitals attached, the drop-cap crops, hye-calfa-n
# and paddle-calfa-tiny), then the search (survey.py hits).
#
#   experiments/zhamagirk_class_survey/run_survey.sh ../grabar-ocr [root]
#
# The argument is the main checkout: its venvs run the engines and its data/pages holds
# the cut page PDFs, linked (not copied) into the root. The root (default
# runs/zhamagirk_survey/root, gitignored) must be new: run_book.sh refuses one that has a
# baseline. About 2.5 h and 0.5 GB on an M-series Mac; run it in the background, with a log.
set -euo pipefail
M=$(cd "${1:?usage: $0 <main checkout> [root]}" && pwd)
EXP=$(cd "$(dirname "$0")" && pwd)
cd "$EXP/../.."
ROOT=${2:-runs/zhamagirk_survey/root}
mkdir -p "$ROOT/data/pages"
ROOT=$(cd "$ROOT" && pwd)
for p in $(seq 179 452); do
  [ -e "$ROOT/data/pages/$p.pdf" ] || ln -s "$M/data/pages/$p.pdf" "$ROOT/data/pages/$p.pdf"
done
export GRABAR_BOOK=zhamagirk GRABAR_BOOK_ROOT="$ROOT" PYTHONPATH=.
experiments/chashots_pilot/run_book.sh "$M"
"$M/.venv/bin/python" "$EXP/survey.py" hits
