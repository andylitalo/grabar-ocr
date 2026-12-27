"""The Ճաշոց's machine draft (experiments/chashots_pilot/make_draft.py): by default it shows
no line groups, as its public folder must before the book's final release
(docs/backlog/multi_book_repo.md, R1), and each line's text is the one the grouped draft
gives it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import books

REPO = Path(__file__).resolve().parents[1]
PREDICTIONS = Path("runs") / "bookwide" / "predictions"
PAGE = 101  # the pilot's page: flagged lines, and a part-1 number


def _inputs_root() -> Path | None:
    """A root holding the book-wide run's predictions (gitignored, local only): the book's
    own, else the sibling ``grabar-chashots``, its root until D3, read here and never
    written."""
    for root in (books.registry()["chashots"].root, REPO.parent / "grabar-chashots"):
        if (root / PREDICTIONS).is_dir() and (root / "data" / "verified_lines").is_dir():
            return root
    return None


ROOT = _inputs_root()

PROBE = f"""
import json
from experiments.chashots_pilot import make_draft as md
from dev.ocr_eval import common
from dev.ocr_eval.gemini_engine import load_inputs
_, preds, fallback = load_inputs(common.BOOK_PREDICTIONS_DIR)
out = {{}}
for groups in (False, True):
    counts = {{"lines": 0, "flagged": 0, "unread": 0}}
    out[str(groups)] = [md.page_text({PAGE}, preds, fallback, counts, groups), counts]
print(json.dumps(out, ensure_ascii=False))
"""


@pytest.mark.skipif(ROOT is None, reason="no Ճաշոց predictions here (runs/bookwide/predictions)")
def test_the_draft_shows_no_groups_and_keeps_each_lines_text():
    env = {**os.environ, "GRABAR_BOOK": "chashots", "GRABAR_BOOK_ROOT": str(ROOT),
           "PYTHONPATH": str(REPO)}
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=REPO, env=env, capture_output=True,
                       text=True, check=True)
    out = json.loads(r.stdout)
    (plain, plain_counts), (grouped, counts) = out["False"], out["True"]
    assert "⚑" not in plain and "↳" not in plain
    assert counts["flagged"] > 0 and "⚑" in grouped and "↳" in grouped
    assert plain_counts["lines"] == counts["lines"] > 0
    # the grouped draft less its flags and its engines' lines is the plain one, line by line
    ungrouped = [ln.replace("` ⚑ ", "` ") for ln in grouped.splitlines() if "↳" not in ln]
    assert plain.splitlines() == ungrouped
    committed = ROOT / "draft" / f"page_{PAGE:04d}.md"
    if committed.exists() and "⚑" in committed.read_text(encoding="utf-8"):
        assert committed.read_text(encoding="utf-8") == grouped  # the draft it wrote before
