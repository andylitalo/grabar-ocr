"""The committed region store (data/regions/) holds every region the layout and the data
name, each under its own boundary's id, written in the committed format."""

from __future__ import annotations

import json
from pathlib import Path

from dev.line_review import jsonfmt
from dev.ocr_eval import region_keys as rk

STORE = Path(__file__).resolve().parents[1] / "data" / "regions"


def test_every_region_named_is_in_the_store():
    assert rk.check_regions(regions_dir=STORE) == []


def test_store_files_are_canonical():
    for path in sorted(STORE.glob("page_*.json")):
        text = path.read_text(encoding="utf-8")
        assert text == jsonfmt.dumps(json.loads(text), expand=jsonfmt.REGIONS), path.name
