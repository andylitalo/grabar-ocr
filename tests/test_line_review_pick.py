"""The pick task: answers store the chosen reading's text and the choice, in the task's own files."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from dev.line_review import app as app_mod
from dev.line_review import transcribe as tr


@pytest.mark.xfail(strict=True, reason="app.py's /pick still reads records by line id; "
                   "transcriptions are keyed by region (migration step 5, the app's switch)")
def test_a_pick_stores_the_reading_and_the_choice(tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path)
    monkeypatch.setattr(app_mod, "_line", lambda key: ({"boundary": [[0, 0], [1, 0], [1, 1]]}, []))
    (tmp_path / "gpt-check").mkdir()
    (tmp_path / "gpt-check" / "lines.jsonl").write_text(json.dumps(
        {"key": "p457.057", "page": 457, "reading_1": "զքեղ", "reading_2": "զքեզ"}) + "\n")
    client = TestClient(app_mod.app)
    assert client.put("/api/pick/p457.057", json={"choice": "2"}).json()["text"] == "զքեզ"
    rec = tr.load_page(457, "gpt-check")["p457.057"]
    assert (rec["choice"], rec["text"], rec["status"]) == ("2", "զքեզ", "done")
    assert client.put("/api/pick/p457.057", json={"choice": "typed", "text": " զքէզ "}).json()["text"] == "զքէզ"
    assert client.put("/api/pick/p457.057", json={"choice": "typed", "text": ""}).status_code == 400
    assert client.put("/api/pick/p999.001", json={"choice": "1"}).status_code == 404
    assert client.get("/api/pick/state").json()["lines"][0]["choice"] == "typed"
    assert not (tmp_path / "ceiling").exists()
