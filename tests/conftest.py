"""Shared fixtures."""

from __future__ import annotations

import json

import pytest

from dev.line_review import layout, storage
from dev.ocr_eval.typed import Typed


@pytest.fixture(autouse=True)
def _region_store(tmp_path_factory, monkeypatch):
    """No test writes the committed region store (data/regions/): verifying a page adds
    its regions there (storage.write_verified)."""
    monkeypatch.setattr(layout, "REGIONS_DIR", tmp_path_factory.mktemp("regions"))


@pytest.fixture
def typed() -> Typed:
    """Four typed ceiling lines for the ocr_eval measurement tests."""
    # 2 agree lines (book: 60 lines), 2 disagree (book: 40): weights .3 and .2 each
    refs = {"a1": ("agree", "Ա"), "a2": ("agree", "Բ"), "d1": ("disagree", "Գ"),
            "d2": ("disagree", "Դ")}
    return Typed.from_sample(refs, {"agree": 60, "disagree": 40})


@pytest.fixture
def test_layout(tmp_path, monkeypatch):
    """``make(*ids) -> {line id: region}``: a layout of those lines in a temp dir (each
    page's lines in the order given, 50 px apart), set as the layout every lookup reads
    (``layout.LAYOUT_DIR`` and the review tool's ``storage.VERIFIED_DIR``), so no test
    resolves a line through the committed one."""
    root = tmp_path / "layout"
    root.mkdir()
    monkeypatch.setattr(layout, "LAYOUT_DIR", root)
    monkeypatch.setattr(storage, "VERIFIED_DIR", root)
    pages: dict[int, list] = {}

    def make(*ids: str, shift: int = 0) -> dict[str, str]:
        for lid in ids:
            page = layout.page_of(lid)
            y = 100 + 50 * int(lid.split(".")[1]) + shift
            b = [[100.0, float(y)], [900.0, float(y)], [900.0, y + 40.0], [100.0, y + 40.0]]
            lines = [l for l in pages.setdefault(page, []) if l["id"] != lid]
            pages[page] = lines + [{"id": lid, "region": layout.region_id(page, b), "boundary": b}]
            (root / f"page_{page}.json").write_text(json.dumps({"page": page, "lines": pages[page]}))
        return {l["id"]: l["region"] for ls in pages.values() for l in ls}

    return make
