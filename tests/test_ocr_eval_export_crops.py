"""export_crops.py: the test set's crops, named by region through the layout."""

from __future__ import annotations

from PIL import Image

from dev.line_review import crops, storage
from dev.line_review import transcribe as tr
from dev.ocr_eval import common, export_crops


def test_picks_are_exported_by_region_and_kept(tmp_path, monkeypatch, test_layout, capsys):
    region = test_layout("p500.001", "p500.002")
    monkeypatch.setattr(common, "CROPS_DIR", tmp_path / "crops")
    picks = [{"region": region["p500.001"], "id": "p500.001", "page": 500},
             {"region": region["p500.002"], "id": "p500.002", "page": 500},
             {"region": "p500/0000000000000000", "id": "p500.007", "page": 500}]  # retired
    monkeypatch.setattr(tr, "load_sample", lambda *a: {"picks": picks})
    Image.new("L", (10, 10), 255).save(tmp_path / "render.png")
    monkeypatch.setattr(storage, "render_path", lambda page: tmp_path / "render.png")
    cropped = []
    monkeypatch.setattr(crops, "line_crop",
                        lambda render, line: cropped.append(line["id"]) or Image.new("L", (4, 2)))

    export_crops.main([])
    assert sorted(p.relative_to(tmp_path / "crops").as_posix()
                  for p in (tmp_path / "crops").rglob("*.png")) == sorted(
        f"{r}.png" for r in region.values())
    assert [common.crop_region(p) for p in common.crop_paths()] == sorted(region.values())
    assert "1 picks not in layout" in capsys.readouterr().out

    export_crops.main([])  # a region never changes shape: nothing is cropped again
    assert cropped == ["p500.001", "p500.002"]
    assert "0 crops written" in capsys.readouterr().out
