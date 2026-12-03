"""run_gemini.py: an empty reply is retried and then raised, never stored as a reading."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("google.genai")
from dev.ocr_eval import run_gemini  # noqa: E402


class Client:
    def __init__(self, texts: list[str | None]) -> None:
        self.texts = iter(texts)
        self.calls = 0
        self.models = self

    def generate_content(self, **kw):
        self.calls += 1
        return NS(text=next(self.texts), candidates=[NS(finish_reason="SAFETY")])


@pytest.fixture
def png(tmp_path) -> Path:
    p = tmp_path / "geom.png"
    p.write_bytes(b"\x89PNG")
    return p


def test_an_empty_reply_is_tried_again(monkeypatch, png):
    monkeypatch.setattr(run_gemini.time, "sleep", lambda s: None)
    client = Client(["", "  Տէր  "])
    assert run_gemini.recognize_with(client, "m", None, png) == "Տէր"
    assert client.calls == 2


def test_a_line_still_empty_is_raised_not_stored(monkeypatch, png):
    monkeypatch.setattr(run_gemini.time, "sleep", lambda s: None)
    client = Client([None, "", " "])
    with pytest.raises(run_gemini.EmptyReply, match="SAFETY"):
        run_gemini.recognize_with(client, "m", None, png)
    assert client.calls == run_gemini.RETRIES
