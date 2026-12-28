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
LINE = 1  # a consensus line of it, made a fallback line in one test

md = pytest.importorskip("experiments.chashots_pilot.make_draft")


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
from dev.line_review import layout
from dev.ocr_eval import common
from dev.ocr_eval.gemini_engine import load_inputs
_, preds, fallback = load_inputs(common.BOOK_PREDICTIONS_DIR)
lines = layout.page_record({PAGE})["lines"]
picked = next(ln for ln in lines if ln["id"] == "p{PAGE}.{LINE:03d}")
out = {{"fallback": sorted(ln["id"] for ln in lines if ln["region"] in fallback)}}
for name, fb in (("real", fallback), ("one more", fallback | {{picked["region"]}})):
    for groups in (False, True):
        counts = {{"lines": 0, "flagged": 0, "unread": 0}}
        out[f"{{name}} {{groups}}"] = [md.page_text({PAGE}, preds, fb, counts, groups), counts]
print(json.dumps(out, ensure_ascii=False))
"""


def _probe() -> dict:
    env = {**os.environ, "GRABAR_BOOK": "chashots", "GRABAR_BOOK_ROOT": str(ROOT),
           "PYTHONPATH": str(REPO)}
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=REPO, env=env, capture_output=True,
                       text=True, check=True)
    return json.loads(r.stdout)


def _by_id(text: str) -> dict[str, str]:
    return {ln.split("`")[1]: ln for ln in text.splitlines() if ln.startswith("`")}


@pytest.mark.skipif(ROOT is None, reason="no Ճաշոց predictions here (runs/bookwide/predictions)")
def test_the_draft_shows_no_groups_and_keeps_each_lines_text():
    out = _probe()
    (plain, plain_counts), (grouped, counts) = out["real False"], out["real True"]
    assert "⚑" not in plain and "↳" not in plain
    assert counts["flagged"] > 0 and "⚑" in grouped and "↳" in grouped
    assert plain_counts["lines"] == counts["lines"] > 0
    # the grouped draft less its flags and its engines' lines is the plain one, line by
    # line, but for a fallback line, whose text is an engine's (R1)
    ungrouped = [ln.replace("` ⚑ ", "` ") for ln in grouped.splitlines() if "↳" not in ln]
    plain_lines = plain.splitlines()
    assert len(plain_lines) == len(ungrouped)
    for a, b in zip(plain_lines, ungrouped):
        lid = a.split("`")[1] if a.startswith("`") else None
        assert a == (f"`{lid}` {md.NO_READING}  " if lid in out["fallback"] else b)
    committed = ROOT / "draft" / f"page_{PAGE:04d}.md"
    if committed.exists() and "⚑" in committed.read_text(encoding="utf-8"):
        assert committed.read_text(encoding="utf-8") == grouped  # the draft it wrote before


@pytest.mark.skipif(ROOT is None, reason="no Ճաշոց predictions here (runs/bookwide/predictions)")
def test_a_fallback_line_has_no_text_in_the_draft_and_its_text_with_groups():
    out = _probe()
    lid = f"p{PAGE}.{LINE:03d}"
    assert lid not in out["fallback"]
    real, more = _by_id(out["real False"][0]), _by_id(out["one more False"][0])
    assert more[lid] == f"`{lid}` {md.NO_READING}  " and real[lid] != more[lid]
    assert {k: v for k, v in more.items() if k != lid} == {k: v for k, v in real.items()
                                                          if k != lid}  # the rest unchanged
    text = real[lid].split("` ", 1)[1]
    assert f"`{lid}` ⚑ {text}" in out["one more True"][0]  # flagged, with its text
