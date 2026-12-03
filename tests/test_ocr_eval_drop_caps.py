"""Drop-cap lines read from their ``scaled`` crop: the cut (drop_caps.py), its export
(``export_crops --drop-caps``), the runners' ``--drop-caps`` (common.run) and the corrector's
line images (correct.page_images)."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from dev.line_review import crops, layout, storage
from dev.ocr_eval import common, correct, drop_caps, export_crops

REPO = Path(__file__).resolve().parents[1]


def line_with_capital() -> Image.Image:
    """A line crop: a capital 110 px tall at the left, then 12 letters 20 px tall."""
    a = np.full((120, 420), 255, np.uint8)
    a[5:115, 5:35] = 0
    for i in range(12):
        x = 60 + 28 * i
        a[60:80, x:x + 14] = 0
    return Image.fromarray(a)


def entry(region: str, rule: str = "A", cap_box=(5, 5, 35, 115), lid: str = "p500.001") -> dict:
    return {"id": lid, "region": region, "rule": rule, "kind": "drop_cap",
            "cap_box": list(cap_box), "cap_box_page": list(cap_box), "cap_from": "detector",
            "initial": None}


def write_list(path: Path, entries: list[dict]) -> None:
    head = {"about": "test", "layout": "test", "lines": len(entries)}
    path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in [head, *entries]),
                    encoding="utf-8")


def test_the_capital_is_found_and_shrunk_to_the_body_text():
    img = line_with_capital()
    cap = drop_caps.capital(img, entry("p500/0000000000000000"))
    assert cap["cap_box"] == (5, 5, 35, 115)
    assert drop_caps.best_cap(img)["cap_box"] == cap["cap_box"]  # rules B-E grow it the same here
    scaled = drop_caps.scaled_crop(img, entry("p500/0000000000000000"))
    a = np.asarray(scaled) < drop_caps.INK
    rows = np.nonzero(a.any(axis=1))[0]
    assert scaled.height < img.height and rows.max() - rows.min() + 1 == 20  # the body's height
    cols = np.nonzero(a.any(axis=0))[0]
    assert cols.min() == drop_caps.PAD  # the line still opens with its (shrunk) capital
    assert scaled.width < img.width


def test_a_capital_that_grows_elsewhere_than_the_list_says_is_refused():
    with pytest.raises(drop_caps.StaleCapital, match="rerun the sweep"):
        drop_caps.capital(line_with_capital(), entry("p500/0000000000000000", cap_box=(5, 5, 36, 115)))
    blank = Image.new("L", (420, 120), 255)
    with pytest.raises(drop_caps.StaleCapital):
        drop_caps.capital(blank, entry("p500/0000000000000000", rule="B"))


def test_crop_path_names_the_scaled_crop_beside_the_plain_one_and_runners_skip_it(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "CROPS_DIR", tmp_path)
    region = "p500/5ca6df5c851878ef"
    assert common.crop_path(region) == tmp_path / "p500" / "5ca6df5c851878ef.png"
    assert common.crop_path(region, "scaled") == tmp_path / "p500" / "5ca6df5c851878ef.scaled.png"
    for v in (None, "scaled"):
        common.crop_path(region, v).parent.mkdir(parents=True, exist_ok=True)
        Image.new("L", (4, 2), 255).save(common.crop_path(region, v))
    assert common.crop_region(common.crop_path(region, "scaled")) is None
    assert common.crop_paths() == [common.crop_path(region)]


def test_rule_d_lines_are_read_from_their_plain_crop(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "DROP_CAPS", tmp_path / "list.jsonl")
    write_list(common.DROP_CAPS, [entry("p500/000000000000000a"),
                                  entry("p500/000000000000000d", rule="D", lid="p500.002")])
    assert list(common.drop_cap_entries()) == ["p500/000000000000000a"]
    sha = hashlib.sha256(common.DROP_CAPS.read_bytes()).hexdigest()[:12]
    assert common.drop_caps_settings() == {"crop": "scaled", "list_sha256": sha}


@pytest.fixture
def drop_cap_set(tmp_path, monkeypatch, test_layout):
    """Two lines with plain crops; the first is on the drop-cap list and has a scaled crop."""
    region = test_layout("p500.001", "p500.002")
    monkeypatch.setattr(common, "CROPS_DIR", tmp_path / "crops")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path / "pred")
    monkeypatch.setattr(common, "DROP_CAPS", tmp_path / "list.jsonl")
    write_list(common.DROP_CAPS, [entry(region["p500.001"])])
    for r in region.values():
        common.crop_path(r).parent.mkdir(parents=True, exist_ok=True)
        Image.new("L", (4, 2), 255).save(common.crop_path(r))
    Image.new("L", (3, 2), 255).save(common.crop_path(region["p500.001"], "scaled"))
    return region


def test_run_with_drop_caps_reads_listed_lines_from_the_scaled_crop(drop_cap_set):
    region = drop_cap_set
    common.run("eng", {"v": 1}, lambda png: png.name, drop_caps=True)
    rec = common.load_predictions("eng")
    assert rec["lines"] == {region["p500.001"]: f"{region['p500.001'].split('/')[1]}.scaled.png",
                            region["p500.002"]: f"{region['p500.002'].split('/')[1]}.png"}
    assert rec["settings"] == {"v": 1, "drop_caps": common.drop_caps_settings()}

    common.run("plain", {"v": 1}, lambda png: png.name)  # without the flag: every plain crop
    rec = common.load_predictions("plain")
    assert all(not t.endswith(".scaled.png") for t in rec["lines"].values())
    assert rec["settings"] == {"v": 1}


def test_run_with_drop_caps_refuses_a_listed_line_without_its_scaled_crop(drop_cap_set):
    common.crop_path(drop_cap_set["p500.001"], "scaled").unlink()
    with pytest.raises(SystemExit, match="export_crops"):
        common.run("eng", {"v": 1}, lambda png: png.name, drop_caps=True)
    assert not common.load_predictions("eng")


def test_export_drop_caps_writes_a_scaled_crop_for_every_listed_line(tmp_path, monkeypatch, test_layout):
    region = test_layout("p500.001", "p500.002", "p501.001")
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(common, "DROP_CAPS", tmp_path / "list.jsonl")
    write_list(common.DROP_CAPS, [entry(region["p500.001"]),
                                  entry(region["p501.001"], rule="B", lid="p501.001"),
                                  entry(region["p500.002"], rule="D", lid="p500.002")])
    Image.new("L", (10, 10), 255).save(tmp_path / "render.png")
    monkeypatch.setattr(storage, "render_path", lambda page: tmp_path / "render.png")
    cut = []
    monkeypatch.setattr(crops, "line_crop", lambda render, line: cut.append(line["id"]) or line_with_capital())

    export_crops.main(["--set", "ceiling", "--drop-caps"])
    out = tmp_path / "runs" / "ocr_eval" / "ceiling_crops"
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.png")) == sorted(
        f"{region[i]}.scaled.png" for i in ("p500.001", "p501.001"))
    export_crops.main(["--set", "ceiling", "--drop-caps"])  # kept, not cut again
    assert cut == ["p500.001", "p501.001"]

    write_list(common.DROP_CAPS, [entry("p502/00000000000000ff", lid="p502.001")])
    with pytest.raises(SystemExit, match="not in layout"):
        export_crops.main(["--set", "ceiling", "--drop-caps"])


def test_export_of_another_sets_plain_crops_is_refused():
    with pytest.raises(SystemExit):
        export_crops.main(["--set", "ceiling"])


def test_the_corrector_sends_a_drop_cap_lines_scaled_crop(tmp_path, monkeypatch):
    Image.new("L", (200, 200), 255).save(tmp_path / "render.png")
    monkeypatch.setattr(storage, "render_path", lambda page: tmp_path / "render.png")
    box = [[10.0, 10.0], [190.0, 10.0], [190.0, 40.0], [10.0, 40.0]]
    lines = [{"key": r, "region": r, "id": f"p500.00{i}", "bbox": [10.0, 10.0, 190.0, 40.0],
              "boundary": box} for i, r in enumerate(("p500/000000000000000a", "p500/000000000000000b"), 1)]
    Image.new("L", (37, 9), 255).save(tmp_path / "scaled.png")
    preds = {e: {ln["key"]: e for ln in lines} for e in correct.ENGINES}  # every line disagrees
    images = correct.page_images(500, lines, preds, "line", scaled={lines[0]["region"]: tmp_path / "scaled.png"})
    sizes = [Image.open(io.BytesIO(png)).size for _, png in images]
    assert sizes == [(37, 9), (192, 42)]  # the scaled crop; the other line's plain crop


@pytest.mark.skipif(not (REPO / "runs/drop_caps/scaled").is_dir()
                    or not storage.render_path(457).exists(),
                    reason="needs the page renders and run.py's crops (runs/drop_caps/, git-ignored)")
def test_the_cut_matches_run_py_s_scaled_crops_pixel_for_pixel():
    """The OCR step's cut reproduces the experiment's ``scaled`` crops on its 371 lines (rule
    A), which the README's measurements were made on."""
    rows = [json.loads(x) for x in common.DROP_CAPS.read_text(encoding="utf-8").splitlines()[1:]]
    by_page: dict[int, list[dict]] = {}
    for r in rows:
        if r["rule"] == "A":
            by_page.setdefault(layout.page_of(r["region"]), []).append(r)
    checked = 0
    for page, es in by_page.items():
        render = Image.open(storage.render_path(page)).convert("L")
        lines = {ln["region"]: ln for ln in layout.page_record(page)["lines"]}
        for e in es:
            got = np.asarray(drop_caps.scaled_crop(crops.line_crop(render, lines[e["region"]]), e))
            want = np.asarray(Image.open(REPO / "runs/drop_caps/scaled" / f"{e['id']}.png"))
            assert got.shape == want.shape and (got == want).all(), e["id"]
            checked += 1
    assert checked == 371
