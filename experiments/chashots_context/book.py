"""What the Ճաշոց context test reads from the book (docs/backlog/chashots_context_test.md):
the layout, the book-wide run's readings, the cycle-1 groups, and the typed answers at a
committed revision of the private checkout. Read only: nothing here writes.

Run with ``GRABAR_BOOK=chashots``: the layout, the predictions and the groups are the
chosen book's, and ``groups`` refuses a groups file of another layout.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dev.line_review import layout
from dev.ocr_eval import common, correct
from dev.ocr_eval import gemini_engine as ge

PAGES = (13, 101, 180, 260, 340, 428, 520, 610, 701, 790)  # the pilot's typed pages
SMOKE_PAGE = 102  # no typed lines (decision 10)
OUT = common.REPO_ROOT / "runs" / "context_test"  # the book's data root: gitignored there
TASKS = ("ceiling", "practice")  # the typed answers: the pilot's lines, the practice keys
PAGE_FILE = re.compile(r"(?:^|/)page_(\d+)\.json$")
EXCLUDED = ("bad-crop", "illegible")  # a line typed so in any task is left out


@dataclass
class Readings:
    """The book-wide run's readings by region: the current text (the corrector's, ruled:
    the prefill) and the two engines' (``engines_ruled``); the files read, by name."""
    current: dict[str, str]
    tess: dict[str, str | None]
    paddle: dict[str, str | None]
    files: dict[str, Path]

    def engines(self) -> dict[str, dict[str, str]]:
        """``correct.py``'s ``preds``: each engine's readings by region ("" for none)."""
        return {correct.ENGINES[0]: {k: v or "" for k, v in self.tess.items()},
                correct.ENGINES[1]: {k: v or "" for k, v in self.paddle.items()}}


def readings(predictions: Path | None = None) -> Readings:
    files, preds, _ = ge.load_inputs(predictions or common.BOOK_PREDICTIONS_DIR)
    return Readings(preds[ge.CORRECTOR], preds[ge.ENGINES[0]], preds[ge.ENGINES[1]], files)


def page_lines(page: int, r: Readings) -> list[dict]:
    """The page's lines in reading order, each with ``key`` (its region), ``id``, its box
    and its readings: ``current``, ``tess``, ``paddle``."""
    return [{**ln, "current": r.current.get(ln["key"]), "tess": r.tess.get(ln["key"]),
             "paddle": r.paddle.get(ln["key"])} for ln in correct.layout_lines(page)]


def groups(path: Path = ge.PATH) -> dict[str, str]:
    """Each line's cycle-1 group by region (``consensus`` or ``flagged``), from the frozen
    groups file, which this test only reads."""
    _, by_page = ge.read(path)
    return {reg: g for regs in by_page.values() for reg, g in regs.items()}


# --- the answers ---------------------------------------------------------------------------


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout


@dataclass
class Answers:
    """The typed lines at one commit: ``text`` by region, and why lines were left out."""
    commit: str
    text: dict[str, str]
    left_out: Counter


def answers(transcriptions: Path, commit: str = "HEAD") -> Answers:
    """The typed lines in ``transcriptions`` (the private checkout's, ``tr.transcriptions_dir()``)
    as **committed** at ``commit``, never the working copy: a line counts once its record is
    ``done`` with text. A line marked bad crop or illegible in any task is left out; where
    the pilot's line and the key disagree, the key's text is taken (``left_out`` counts
    each case)."""
    top = Path(_git(transcriptions, "rev-parse", "--show-toplevel").strip())
    sha = _git(top, "rev-parse", f"{commit}^{{commit}}").strip()
    rel = transcriptions.resolve().relative_to(top.resolve())
    paths = _git(top, "ls-tree", "-r", "--name-only", sha, "--",
                 *(str(rel / t) for t in TASKS)).split()
    by_task: dict[str, dict[str, dict]] = {t: {} for t in TASKS}
    for p in paths:
        task = Path(p).relative_to(rel).parts[0]
        if task in by_task and PAGE_FILE.search(p) and "/stale/" not in p:
            by_task[task].update(json.loads(_git(top, "show", f"{sha}:{p}")))
    text: dict[str, str] = {}
    left: Counter = Counter()
    excluded = {r for recs in by_task.values() for r, rec in recs.items()
                if rec.get("status") in EXCLUDED}
    for task in TASKS:  # the practice key last: its text wins
        for reg, rec in by_task[task].items():
            if reg in excluded:
                continue
            if rec.get("status") != "done" or not rec.get("text"):
                left[f"{task}: not done"] += 1
                continue
            if reg in text and text[reg] != rec["text"]:
                left["the pilot's line and the key differ (the key's taken)"] += 1
            text[reg] = rec["text"]
    left["bad crop or illegible"] = len(excluded)
    return Answers(sha, text, left)


def scored(ans: Answers, group_of: Mapping[str, str]) -> tuple[dict[str, str], Counter]:
    """The answers whose region is a line of the layout and has a group, and the count of
    those left out for not being one."""
    live = {reg for p in layout.pages() for _, reg in layout.lines(p)}
    out, left = {}, Counter()
    for reg, t in ans.text.items():
        if reg not in live:
            left["no longer a line of the layout"] += 1
        elif reg not in group_of:
            left["no group"] += 1
        else:
            out[reg] = t
    return out, left
