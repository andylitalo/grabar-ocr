"""The machine draft as one book file (pipeline/draft_book.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline import draft_book

RELEASE = {"name": "machine-draft-1", "kind": "draft", "at": "2026-12-15T15:23:43.782Z"}

Pages = dict[int, tuple[int | None, list[dict]]]


def _line(page: int, i: int, text: str | None) -> dict:
    return {
        "region": f"p{page}/{i:016x}",
        "line_id": f"p{page}.{i:03d}",
        "final": {"text": text, "status": "machine"},
    }


def _retired(page: int, i: int) -> dict:
    return {"region": f"p{page}/{i:016x}", "line_id": f"p{page}.{i:03d}", "successor": "x"}


def _plain(pages: dict[int, tuple[int | None, list[str]]]) -> Pages:
    return {
        page: (printed, [_line(page, i, t) for i, t in enumerate(texts, 1)])
        for page, (printed, texts) in pages.items()
    }


def _write_export(root: Path, pages: Pages, release: dict = RELEASE, lines: int = -1) -> Path:
    """A draft export: ``pages`` maps page -> (printed number, records)."""
    out = root / "review-2026"
    out.mkdir()
    live = 0
    for page, (printed, rows) in pages.items():
        header = {"page": page, "page_number": printed, "release": release}
        live += sum("final" in r for r in rows)
        body = [json.dumps(header, ensure_ascii=False)]
        body += [json.dumps(r, ensure_ascii=False) for r in rows]
        (out / f"page_{page}.jsonl").write_text("\n".join(body) + "\n", encoding="utf-8")
    certainty = {
        "release": release,
        "book": {"lines": live if lines < 0 else lines, "point": 1.0},
        "groups": {"consensus": {"lines": 3, "point": 0.5}, "flagged": {"lines": 1, "point": 0.5}},
        "config": {"stage0": {"consensus": {"upper95": 0.046}, "flagged": {"upper95": 0.205}}},
    }
    (out / "certainty.json").write_text(json.dumps(certainty), encoding="utf-8")
    return out


def _render(export: Path) -> str:
    return draft_book.render(*draft_book.read_export(export))


def _body(text: str) -> str:
    return text[text.index("\n## page") + 1 :]


def test_pages_come_in_page_order_with_lines_in_reading_order(tmp_path: Path) -> None:
    export = _write_export(tmp_path, _plain({1000: (996, ["գ", "դ"]), 999: (None, ["ա", "բ"])}))
    text = _render(export)
    assert _body(text) == (
        "## page 999\n\np999.001\tա\np999.002\tբ\n\n"
        "## page 1000 (printed 996)\n\np1000.001\tգ\np1000.002\tդ\n"
    )
    assert "about 1 of 4 (25.0%)" in text
    assert "16.7% of the 3 lines the correctors agree on (95% upper bound 4.6%)" in text
    assert "50.0% of the other 1 (95% upper bound 20.5%)" in text
    assert draft_book.LICENSE in text


def test_a_retired_region_is_left_out_and_not_counted(tmp_path: Path) -> None:
    rows = [_line(453, 1, "ա"), _retired(453, 2), _line(453, 3, "գ")]
    export = _write_export(tmp_path, {453: (None, rows)})
    assert _body(_render(export)) == "## page 453\n\np453.001\tա\np453.003\tգ\n"


def test_a_line_without_text_is_refused(tmp_path: Path) -> None:
    export = _write_export(tmp_path, {453: (None, [_line(453, 1, None)])})
    with pytest.raises(draft_book.DraftBookError, match="p453.001 has no text"):
        _render(export)


def test_only_a_machine_draft_is_written(tmp_path: Path) -> None:
    pages = _plain({453: (None, ["ա"])})
    export = _write_export(tmp_path, pages, release={**RELEASE, "kind": "release"})
    with pytest.raises(draft_book.DraftBookError, match="not a machine draft"):
        _render(export)


def test_a_page_from_another_export_is_refused(tmp_path: Path) -> None:
    export = _write_export(tmp_path, _plain({453: (None, ["ա"]), 454: (None, ["բ"])}))
    f = export / "page_454.jsonl"
    rows = f.read_text(encoding="utf-8").splitlines()
    header = json.loads(rows[0])
    header["release"] = {**RELEASE, "name": "machine-draft-0"}
    f.write_text("\n".join([json.dumps(header), *rows[1:]]) + "\n", encoding="utf-8")
    with pytest.raises(draft_book.DraftBookError, match="page 454 is from another export"):
        _render(export)


def test_a_line_count_that_differs_from_the_certainty_is_refused(tmp_path: Path) -> None:
    export = _write_export(tmp_path, _plain({453: (None, ["ա", "բ"])}), lines=3)
    with pytest.raises(draft_book.DraftBookError, match="line count"):
        _render(export)


def test_a_folder_without_pages_is_refused(tmp_path: Path) -> None:
    export = _write_export(tmp_path, {})
    with pytest.raises(draft_book.DraftBookError, match="no page_<N>.jsonl"):
        draft_book.read_export(export)


def test_main_writes_the_file_and_exits_with_the_reason(tmp_path: Path) -> None:
    export = _write_export(tmp_path, _plain({453: (None, ["ա"])}))
    out = tmp_path / "book.md"
    draft_book.main([str(export), str(out)])
    assert out.read_text(encoding="utf-8").endswith("p453.001\tա\n")
    (export / "page_453.jsonl").unlink()
    with pytest.raises(SystemExit, match="error: .* no page_<N>.jsonl"):
        draft_book.main([str(export), str(tmp_path / "other.md")])
