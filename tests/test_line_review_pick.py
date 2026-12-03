"""The pick task: answers store the chosen reading's text and the choice, in the task's own
files, under the region the list names."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from dev.line_review import app as app_mod
from dev.line_review import transcribe as tr


@pytest.fixture
def pick_task(tmp_path, monkeypatch, test_layout):
    """A gpt-check list of one line, p457.057, in a temp layout; -> its region."""
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "t")
    region = test_layout("p457.056", "p457.057")["p457.057"]
    (tmp_path / "t" / "gpt-check").mkdir(parents=True)
    (tmp_path / "t" / "gpt-check" / "lines.jsonl").write_text(json.dumps(
        {"region": region, "page": 457, "reading_1": "զքեղ", "reading_2": "զքեզ"}) + "\n")
    return region


def test_a_pick_stores_the_reading_and_the_choice(pick_task, tmp_path):
    region = pick_task
    client = TestClient(app_mod.app)
    assert client.put(f"/api/pick/{region}", json={"choice": "2"}).json()["text"] == "զքեզ"
    rec = tr.load_page(457, "gpt-check")[region]
    assert (rec["choice"], rec["text"], rec["status"], rec["typed_as"]) == ("2", "զքեզ", "done", "p457.057")
    assert client.put(f"/api/pick/{region}", json={"choice": "typed", "text": " զքէզ "}).json()["text"] == "զքէզ"
    assert client.put(f"/api/pick/{region}", json={"choice": "typed", "text": ""}).status_code == 400
    assert client.put("/api/pick/p999/0123456789abcdef", json={"choice": "1"}).status_code == 404
    line = client.get("/api/pick/state").json()["lines"][0]
    assert (line["region"], line["id"], line["choice"]) == (region, "p457.057", "typed")
    assert not (tmp_path / "t" / "ceiling").exists()


def test_a_line_reshaped_since_the_list_was_made_cant_be_answered(pick_task, test_layout):
    region = pick_task
    test_layout("p457.057", shift=2)
    client = TestClient(app_mod.app)
    assert client.get("/api/pick/state").json()["lines"][0]["id"] is None
    assert client.put(f"/api/pick/{region}", json={"choice": "1"}).status_code == 409
    assert tr.load_page(457, "gpt-check") == {}
