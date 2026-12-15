"""The machine draft as one book file (pipeline/draft_book.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline import draft_book

RELEASE = {"name": "machine-draft-1", "kind": "draft", "at": "2026-12-15T15:23:43.782Z"}


def _write_export(
    root: Path, pages: dict[int, tuple[int | None, list[str]]], release: dict = RELEASE
) -> Path:
    """A draft export: ``pages`` maps page -> (printed number, line texts)."""
    out = root / "review-2026"
    out.mkdir()
    lines = 0
    for page, (printed, texts) in pages.items():
        header = {"page": page, "page_number": printed, "release": release}
        rows = [
            {
                "region": f"p{page}/{i:016x}",
                "line_id": f"p{page}.{i:03d}",
                "final": {"text": t, "status": "machine"},
            }
            for i, t in enumerate(texts, 1)
        ]
        lines += len(rows)
        body = [json.dumps(header, ensure_ascii=False)]
        body += [json.dumps(r, ensure_ascii=False) for r in rows]
        (out / f"page_{page}.jsonl").write_text("\n".join(body) + "\n", encoding="utf-8")
    certainty = {
        "release": release,
        "book": {"lines": lines, "point": 3.0},
        "groups": {"consensus": {"lines": 3, "point": 1.0}, "flagged": {"lines": 1, "point": 2.0}},
    }
    (out / "certainty.json").write_text(json.dumps(certainty), encoding="utf-8")
    return out


def test_pages_come_in_page_order_with_lines_in_reading_order(tmp_path: Path) -> None:
    export = _write_export(tmp_path, {1000: (996, ["գ", "դ"]), 999: (None, ["ա", "բ"])})
    text = draft_book.render(*draft_book.read_export(export))
    body = text[text.index("\n## page") + 1 :]
    assert body == (
        "## page 999\n\np999.001\tա\np999.002\tբ\n\n"
        "## page 1000 (printed 996)\n\np1000.001\tգ\np1000.002\tդ\n"
    )
    assert "about 3 of 4 (75.0%)" in text
    assert "33.3% of the 3 lines" in text and "200.0% of the other 1" in text


def test_only_a_machine_draft_is_written(tmp_path: Path) -> None:
    export = _write_export(tmp_path, {453: (None, ["ա"])}, release={**RELEASE, "kind": "release"})
    with pytest.raises(draft_book.DraftBookError, match="not a machine draft"):
        draft_book.render(*draft_book.read_export(export))


def test_a_line_count_that_differs_from_the_certainty_is_refused(tmp_path: Path) -> None:
    export = _write_export(tmp_path, {453: (None, ["ա", "բ"])})
    cert = json.loads((export / "certainty.json").read_text())
    cert["book"]["lines"] = 3
    (export / "certainty.json").write_text(json.dumps(cert))
    with pytest.raises(draft_book.DraftBookError, match="line count"):
        draft_book.render(*draft_book.read_export(export))
