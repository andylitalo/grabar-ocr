"""Shared fixtures."""

from __future__ import annotations

import pytest

from dev.line_review import layout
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
