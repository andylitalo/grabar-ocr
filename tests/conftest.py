"""Shared fixtures."""

from __future__ import annotations

import pytest

from dev.line_review import layout


@pytest.fixture(autouse=True)
def _region_store(tmp_path_factory, monkeypatch):
    """No test writes the committed region store (data/regions/): verifying a page adds
    its regions there (storage.write_verified)."""
    monkeypatch.setattr(layout, "REGIONS_DIR", tmp_path_factory.mktemp("regions"))
