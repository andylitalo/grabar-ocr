"""One text format for committed line data (dev/line_review/jsonfmt.py): every writer
produces it, and every region-keyed committed file is already in it byte for byte, so the
next write of a converted file changes only the records that changed."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dev.line_review import jsonfmt, layout, migrate
from dev.line_review import transcribe as tr
from dev.ocr_eval import common, confidence

REPO = Path(__file__).resolve().parents[1]
R1, R2 = "p520/0123456789abcdef", "p520/fedcba9876543210"


def _canonical(path: Path, expand: tuple[str, ...] = ()) -> bool:
    text = path.read_text(encoding="utf-8")
    return text == jsonfmt.dumps(json.loads(text), expand=expand)


def test_dumps_is_json_with_one_record_per_line():
    rec = {"engine": "e", "lines": {R1: "Ա", R2: "Բ"}, "stale": {}, "settings": {"p": 1}}
    text = jsonfmt.dumps(rec, expand=jsonfmt.PREDICTIONS)
    assert json.loads(text) == rec
    assert text.splitlines() == ['{', ' "engine": "e",', ' "lines": {', f'  "{R1}": "Ա",',
                                 f'  "{R2}": "Բ"', ' },', ' "stale": {},', ' "settings": {"p": 1}', '}']
    assert jsonfmt.dumps([]) == "[]\n" and jsonfmt.dumps({}) == "{}\n"


def test_the_format_lives_in_the_shared_package(monkeypatch):
    """The labeler's container installs grabar_shared only; the engine venvs install neither,
    and load the shared file by its path."""
    import importlib
    import sys

    from grabar_shared import jsonfmt as shared

    assert jsonfmt.dumps is shared.dumps and jsonfmt.PREDICTIONS is shared.PREDICTIONS
    rec = {R1: {"text": "Ա", "status": "done"}, "lines": [1, 2]}
    monkeypatch.setitem(sys.modules, "grabar_shared.jsonfmt", None)  # as in an engine venv
    try:
        importlib.reload(jsonfmt)
        assert jsonfmt.dumps is not shared.dumps
        assert jsonfmt.dumps(rec, expand=("lines",)) == shared.dumps(rec, expand=("lines",))
        assert jsonfmt.jsonl([rec]) == shared.jsonl([rec])
    finally:
        monkeypatch.undo()
        importlib.reload(jsonfmt)
    assert jsonfmt.dumps is shared.dumps


def test_predictions_writer(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    common._write("e", {"p": 1}, {R2: "Բ", R1: "Ա"})
    assert _canonical(tmp_path / "e.json", jsonfmt.PREDICTIONS)


def test_transcription_and_sample_writers(tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path)
    tr._write_page(520, "ceiling", {R1: {"text": "Ա", "status": "done", "typed_as": "p520.001"}})
    tr.save_sample({"seed": "s", "picks": [{"region": R1, "id": "p520.001"}]}, "ceiling")
    assert _canonical(tmp_path / "ceiling" / "page_520.json")
    assert _canonical(tmp_path / "ceiling" / "sample.json", jsonfmt.SAMPLE)


def test_migrate_writer(tmp_path, monkeypatch):
    """`migrate repair` sets a transcription of a line the layout lost aside in stale/."""
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "t")
    monkeypatch.setattr(layout, "LAYOUT_DIR", tmp_path / "layout")
    (tmp_path / "layout").mkdir()
    (tmp_path / "layout" / "page_520.json").write_text(json.dumps({"page": 520, "lines": []}))
    tr._write_page(520, "ceiling", {R1: {"text": "Ա", "status": "done", "typed_as": "p520.001"}})
    migrate.repair()
    assert _canonical(tmp_path / "t" / "ceiling" / "stale" / "page_520.json")


def test_confidence_writer(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    confidence.write("e", {}, {R1: {"region": R1, "text": "Ա", "chars": [["Ա", 99.0]]}})
    text = confidence.path("e").read_text(encoding="utf-8")
    assert text == jsonfmt.jsonl([json.loads(s) for s in text.splitlines()])


def _committed(pattern: str) -> list[Path]:
    return sorted(p for p in REPO.glob(pattern) if not p.name.startswith("."))


def _load(path: Path):
    text = path.read_text(encoding="utf-8")
    return [json.loads(s) for s in text.splitlines()] if path.suffix == ".jsonl" else json.loads(text)


def _converted(path: Path) -> bool:
    """Region-keyed already (id-keyed files keep their old format until converted)."""
    rec = _load(path)
    if path.suffix == ".jsonl":
        return len(rec) > 1 and all("region" in r for r in rec[1:])
    if path.name == "sample.json":
        return bool(rec["picks"]) and all("region" in p for p in rec["picks"])
    keys = rec.get("lines", rec) if isinstance(rec, dict) else [e.get("region", "") for e in rec]
    return any("/" in k for k in keys)


def _converted_files(*patterns: str) -> list[Path]:
    return [p for pat in patterns for p in _committed(pat) if _converted(p)]


def _private_files(*patterns: str) -> list:
    """Converted answer files in the private checkout; one skipped case when it is absent."""
    root = tr.TRANSCRIPTIONS_DIR
    if not root.is_dir():
        return [pytest.param(None, marks=pytest.mark.skip(reason=f"no private answers at {root}"))]
    return [p for pat in patterns for p in sorted(root.glob(pat))
            if not p.name.startswith(".") and _converted(p)]


@pytest.mark.parametrize("path", _converted_files("data/ocr_predictions/**/*.json"), ids=str)
def test_committed_predictions_are_canonical(path):
    assert _canonical(path, jsonfmt.PREDICTIONS)


@pytest.mark.parametrize("path", _private_files("*/page_*.json", "*/stale/page_*.json"), ids=str)
def test_committed_transcriptions_are_canonical(path):
    assert _canonical(path)


@pytest.mark.parametrize("path", _private_files("*/sample.json"), ids=str)
def test_committed_samples_are_canonical(path):
    assert _canonical(path, jsonfmt.SAMPLE)


@pytest.mark.parametrize("path", _converted_files("data/ocr_predictions/**/confidence/*.jsonl"), ids=str)
def test_committed_confidence_is_canonical(path):
    text = path.read_text(encoding="utf-8")
    assert text == jsonfmt.jsonl(_load(path))


@pytest.mark.parametrize("path", _private_files("*/lines.jsonl"), ids=str)
def test_committed_pick_lists_are_canonical(path):
    assert path.read_text(encoding="utf-8") == jsonfmt.jsonl(_load(path))
