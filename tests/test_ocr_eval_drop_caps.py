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
# sha256 over run.py's 371 scaled crops (runs/drop_caps/scaled/, name then bytes, by name),
# as cut on 2026-12-03 for experiments/drop_caps/README.md, re-cut on 2026-12-04 with the
# stroke bar at 0.6 (drop_caps.STROKE), which changes 8 of them (p458.063 among them)
REFERENCE_CROPS = "358ee9524a513ce1ae31640606ddaf4ef5af2145160e3106d10ade63c02d1b8c"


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


@pytest.mark.parametrize("height, joins", [(60, False), (68, True)])
def test_a_tall_blob_beside_the_capital_joins_it_only_from_the_stroke_bar(height, joins):
    """A tall body letter (կ, ի: 0.50-0.556 of the capital's height) stays in the body; a
    second stroke of the capital (Վ's first: 0.62 and up) joins it (drop_caps.STROKE)."""
    a = np.asarray(line_with_capital()).copy()
    a[100 - height:100, 60:74] = 0  # the first body letter, 60 or 68 px of the capital's 110
    cap = drop_caps.find_cap(Image.fromarray(a))
    assert height / 110 < drop_caps.STROKE if not joins else height / 110 >= drop_caps.STROKE
    assert cap["cap_box"][2] == (74 if joins else 35)


@pytest.mark.skipif(not storage.render_path(458).exists(), reason="needs the page renders")
def test_p458_063_s_capital_leaves_the_tall_body_letter_to_the_body():
    """p458.063's Ե: under a stroke bar of 0.5 its capital took the կ of its body (to x=101)."""
    e = {r["id"]: r for r in common.drop_cap_entries().values()}["p458.063"]
    assert e["cap_box"] == [10, 12, 62, 83]
    line = next(ln for ln in layout.page_record(458)["lines"] if ln["region"] == e["region"])
    img = crops.line_crop(Image.open(storage.render_path(458)).convert("L"), line)
    assert list(drop_caps.capital(img, e)["cap_box"]) == [10, 12, 62, 83]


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


def line_with_split_capital() -> Image.Image:
    """Like ``line_with_capital``, with a bold piece of the capital (an Ի's bowl) in the text
    band right of its stem, which the grow rule leaves to the body."""
    a = np.asarray(line_with_capital()).copy()
    a[55:85, 42:56] = 0
    return Image.fromarray(a)


def test_the_op_cut_tried_in_run_py_adds_the_pieces_review_s_box_holds():
    """``run.op_cap`` (measured 2026-12-04, not adopted): the blobs an ``initial`` box holds
    at least half of join the capital; on a day heading only from its left edge on."""
    from experiments.drop_caps import run

    img = line_with_split_capital()
    g = drop_caps.capital(img, entry("p500/0000000000000000"))
    assert g["cap_box"] == (5, 5, 35, 115)  # the grow rule leaves the bowl to the body
    cap = run.op_cap(img, g, (0, 0, 58, 120))
    assert cap["cap_box"] == (5, 5, 56, 115) and not cap["body_mask"][:, 42:56].any()
    b = np.asarray(img).copy()
    b[60:80, 0:4] = 0  # a piece left of the capital: Զ's left half, or a day heading's `6.`
    b = Image.fromarray(b)
    g = drop_caps.find_cap(b)
    assert run.op_cap(b, g, (0, 0, 58, 120))["cap_box"][0] == 0
    assert run.op_cap(b, g, (0, 0, 58, 120), day_heading=True)["cap_box"][0] == 5


def test_with_pieces_keeps_the_capital_when_nothing_would_be_left_of_the_body():
    from experiments.drop_caps import run

    img = line_with_capital()
    lab, blobs, _, _ = drop_caps.blobs_of(img)
    cap = drop_caps.find_cap(img)
    assert run.with_pieces(lab, cap, set(blobs)) is cap
    one = run.with_pieces(lab, cap, {max(blobs, key=lambda i: blobs[i][0])})
    assert one["cap_box"][2] == 60 + 28 * 11 + 14 and one["body_mask"].any()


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
    cut = hashlib.sha256((REPO / "dev/ocr_eval/drop_caps.py").read_bytes()).hexdigest()[:12]
    assert common.drop_caps_settings() == {"crop": "scaled", "list_sha256": sha,
                                           "plain_rules": ["D"], "cut_sha256": cut}
    monkeypatch.setattr(common, "DROP_CAPS_CUT", tmp_path / "list.jsonl")  # another cut
    assert common.drop_caps_settings()["cut_sha256"] == sha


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
    crop = out / f"{region['p500.001']}.scaled.png"
    crop.write_bytes(b"stale")  # a crop from another cut is replaced, not kept
    export_crops.main(["--set", "ceiling", "--drop-caps"])  # cut again every time
    assert cut == ["p500.001", "p501.001"] * 2
    assert Image.open(crop).size == drop_caps.scaled_crop(line_with_capital(), entry("x")).size
    assert not list(out.rglob(".*.tmp"))  # written through a temp file, renamed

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
    A), which the README's measurements were made on. The reference crops are pinned by
    hash, so a rerun of ``run.py crops`` with a changed cut can't make the test compare the
    cut with itself."""
    h = hashlib.sha256()
    for f in sorted((REPO / "runs/drop_caps/scaled").glob("*.png")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    assert h.hexdigest() == REFERENCE_CROPS, "runs/drop_caps/scaled isn't run.py's 2026-12-04 crops"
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


# --- the corrector's --drop-caps (correct.main) -------------------------------------------


def _correct(tmp_path, monkeypatch, test_layout, *, engines_drop_caps: bool, argv, kept=None):
    """``correct.main`` on two lines of p520, the first on the drop-cap list, with the
    engines' files written with the run's ``drop_caps`` settings (``engines_drop_caps``) or
    none, and a stand-in model. Returns ``(regions, images sent per call)``."""
    import sys

    texts = {"p520.001": "Շաբաթ. տօն", "p520.002": "Եւ առաւօտու"}
    R = test_layout(*texts)
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(common, "CROPS_DIR", tmp_path / "runs" / "ocr_eval" / "ceiling_crops")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path / "data" / "ocr_predictions" / "ceiling")
    monkeypatch.setattr(common, "DROP_CAPS", tmp_path / "list.jsonl")
    write_list(common.DROP_CAPS, [entry(R["p520.001"], lid="p520.001")])
    (tmp_path / "reports").mkdir(exist_ok=True)
    for e in correct.ENGINES:
        common._write(e, {"drop_caps": common.drop_caps_settings()} if engines_drop_caps else {},
                      texts)
    if kept is not None:
        common._write("corr-opus-5.5-v4-all", kept, {R["p520.001"]: "old"})
    path = common.crop_path(R["p520.001"], "scaled")
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("L", (37, 9), 255).save(path)
    Image.new("L", (1000, 400), 255).save(tmp_path / "render.png")
    monkeypatch.setattr(storage, "render_path", lambda page: tmp_path / "render.png")
    monkeypatch.setattr(correct.crops, "line_crop", lambda render, line: Image.new("L", (100, 20), 255))
    monkeypatch.setattr(correct.tr, "load_sample",
                        lambda task: {"picks": [{"id": i, "page": 520} for i in texts]})
    monkeypatch.setattr(correct, "reference", lambda key: "typed")
    sent = []

    def call(model, prompt, system, images):
        sent.append([Image.open(io.BytesIO(png)).size for _, png in images])
        return "\n".join(f"{n}\t{t}" for n, t in enumerate(texts.values(), 1)), {
            "in": 1, "out": 1, "served_by": model}

    monkeypatch.setitem(correct.CALL, "anthropic", call)
    monkeypatch.setattr(sys, "argv", ["correct", "--model", "opus-5.5", "--prompt", "v4-all", *argv])
    correct.main()
    return R, sent


def test_the_corrector_with_drop_caps_sends_the_scaled_crop_and_records_it(tmp_path, monkeypatch,
                                                                         test_layout):
    R, sent = _correct(tmp_path, monkeypatch, test_layout, engines_drop_caps=True, argv=["--drop-caps"])
    assert sent == [[(37, 9), (100, 20)]]  # the listed line's scaled crop, the other's plain one
    rec = common.load_predictions("corr-opus-5.5-v4-all")
    assert rec["settings"]["drop_caps"] == common.drop_caps_settings()
    assert set(rec["lines"]) == set(R.values())


def test_the_corrector_refuses_engine_readings_of_the_plain_crop(tmp_path, monkeypatch, test_layout):
    with pytest.raises(SystemExit, match="didn't read the drop-cap lines"):
        _correct(tmp_path, monkeypatch, test_layout, engines_drop_caps=False, argv=["--drop-caps"])


def test_the_corrector_without_the_flag_refuses_engine_readings_of_the_scaled_crop(
        tmp_path, monkeypatch, test_layout):
    with pytest.raises(SystemExit, match="correct with --drop-caps"):
        _correct(tmp_path, monkeypatch, test_layout, engines_drop_caps=True, argv=[])


def test_the_corrector_refuses_to_mix_plain_crop_corrections_without_redo(tmp_path, monkeypatch,
                                                                        test_layout):
    plain = {"prompt_version": "v4-all"}  # a correction made from the plain crop
    with pytest.raises(SystemExit, match="pass --redo"):
        _correct(tmp_path, monkeypatch, test_layout, engines_drop_caps=True, argv=["--drop-caps"],
                 kept=plain)
    _, sent = _correct(tmp_path, monkeypatch, test_layout, engines_drop_caps=True,
                       argv=["--drop-caps", "--redo"], kept=plain)
    rec = common.load_predictions("corr-opus-5.5-v4-all")
    assert sent and rec["uniform_settings"]
    assert [e["text"] for v in rec["stale"].values() for e in v] == ["old"]  # set aside, not lost


def test_drop_caps_refusal():
    dc = {"crop": "scaled", "list_sha256": "a"}
    ok = {e: {"settings": {"drop_caps": dc}} for e in correct.ENGINES}
    assert correct.drop_caps_refusal(dc, ok, kept=False, uniform=False) is None
    assert correct.drop_caps_refusal(dc, ok, kept=True, uniform=True) is None
    assert "--redo" in correct.drop_caps_refusal(dc, ok, kept=True, uniform=False)
    other = {**ok, correct.ENGINES[0]: {"settings": {"drop_caps": {**dc, "list_sha256": "b"}}}}
    assert correct.ENGINES[0] in correct.drop_caps_refusal(dc, other, kept=False, uniform=True)
    plain = {e: {"settings": {}} for e in correct.ENGINES}
    assert correct.drop_caps_refusal(None, plain, kept=True, uniform=False) is None  # as before
    assert "--drop-caps" in correct.drop_caps_refusal(None, ok, kept=False, uniform=True)


# --- the runners' flag ------------------------------------------------------------------


def _import_runner(monkeypatch, name: str, stubs: dict[str, dict]):
    """``dev.ocr_eval.<name>`` imported with its engine packages stubbed (they live in the
    engines' own venvs)."""
    import importlib
    import sys
    import types

    for mod, attrs in stubs.items():
        m = types.ModuleType(mod)
        for k, v in attrs.items():
            setattr(m, k, v)
        monkeypatch.setitem(sys.modules, mod, m)
    monkeypatch.delitem(sys.modules, f"dev.ocr_eval.{name}", raising=False)
    return importlib.import_module(f"dev.ocr_eval.{name}")


@pytest.mark.parametrize("flag", [[], ["--drop-caps"]])
def test_the_runners_pass_the_flag_to_run(monkeypatch, flag):
    import sys

    tess = _import_runner(monkeypatch, "run_tesseract", {
        "pytesseract": {"get_tesseract_version": lambda: "5"}, "predict_lines_tesseract": {"CHAR_WHITELIST": "", "TESSDATA": "",
                                                       "recognize": lambda *a, **k: ""}})

    class Rec:
        def __init__(self, **kw):
            from types import SimpleNamespace
            self.paddlex_predictor = SimpleNamespace(post_op=SimpleNamespace(character=[]))

    paddle = _import_runner(monkeypatch, "run_paddle", {
        "paddlex": {"__version__": "0"}, "armenian_ocr": {},
        "armenian_ocr.models": {"get_paddle_rec_dir": lambda: Path("/m/rec")},
        "armenian_ocr.recognition": {},
        "armenian_ocr.recognition.paddle": {"_rec_model_name_from_dir": lambda d: "m"},
        "paddleocr": {"TextRecognition": Rec}})
    sys.modules["armenian_ocr"].models = sys.modules["armenian_ocr.models"]
    for mod, argv in ((tess, ["--model", "hye-calfa-n"]), (paddle, [])):
        got = {}
        monkeypatch.setattr(mod, "run", lambda *a, **k: got.update(k))
        monkeypatch.setattr(mod, "use_set", lambda name: None)
        monkeypatch.setattr(sys, "argv", ["runner", *argv, *flag])
        mod.main()
        assert got["drop_caps"] is bool(flag), mod.__name__
        # --confidence reads the same crops as the readings (the book-wide run records both)
        conf = {}
        monkeypatch.setattr(mod.confidence, "run", lambda *a, **k: conf.update(k))
        monkeypatch.setattr(sys, "argv", ["runner", *argv, *flag, "--confidence"])
        mod.main()
        assert conf["drop_caps"] is bool(flag), mod.__name__


# --- the sweep's list (sweep.py detect) ----------------------------------------------------


def _sweep(monkeypatch):
    import importlib
    import sys

    monkeypatch.syspath_prepend(str(REPO / "experiments" / "drop_caps"))
    for m in ("sweep", "run"):
        monkeypatch.delitem(sys.modules, m, raising=False)
    return importlib.import_module("sweep")


def test_page_box_moves_a_crop_box_onto_the_page(monkeypatch):
    sweep = _sweep(monkeypatch)
    assert sweep.page_box({"bbox": [100.4, 200.6, 900, 300]}, [12, 21, 129, 169]) == [
        12 + 100 - crops.PAD, 21 + 201 - crops.PAD, 129 + 100 - crops.PAD, 169 + 201 - crops.PAD]
    assert sweep.page_box({"bbox": [2, 3, 9, 9]}, [1, 1, 4, 4]) == [1, 1, 4, 4]  # clipped at 0


def test_detect_writes_each_capitals_box_on_the_page_and_where_it_came_from(tmp_path, monkeypatch):
    sweep = _sweep(monkeypatch)
    lines = [{"id": f"p520.00{i}", "region": f"p520/00000000000000a{i}", "key": f"line_00{i}",
              "bbox": [100.0, 100.0 * i, 900.0, 100.0 * i + 80], "derived_from": None}
             for i in (1, 2, 3)]
    (tmp_path / "layout").mkdir()
    (tmp_path / "layout" / "page_520.json").write_text(json.dumps({"page": 520, "lines": lines}))
    monkeypatch.setattr(layout, "LAYOUT_DIR", tmp_path / "layout")
    feat = {"page": 520, "initial": None, "band": 20.0}
    feats = [{**feat, "id": "p520.001", "region": lines[0]["region"], "found": True,
              "cap_box": [5, 5, 35, 75], "v2_box": [5, 5, 35, 75]},
             {**feat, "id": "p520.002", "region": lines[1]["region"], "found": False,
              "v2_box": [80, 5, 110, 75], "v2_bands": 3.0, "v2_ratio": 1.5, "h_page": 1.6,
              "v2_pbands": 3.5, "v2_fill": 0.8, "left_reach": 3.0},
             {**feat, "id": "p520.003", "region": lines[2]["region"], "found": False,
              "v2_box": None, "left_reach": 1.0, "h_page": 1.0}]
    (tmp_path / "sweep").mkdir()
    (tmp_path / "sweep" / "features.jsonl").write_text("".join(json.dumps(f) + "\n" for f in feats))
    (tmp_path / "kinds.txt").write_text("# kinds\np520.002 day_heading\n")
    monkeypatch.setattr(sweep, "OUT", tmp_path / "sweep")
    monkeypatch.setattr(sweep, "KINDS", tmp_path / "kinds.txt")
    monkeypatch.setattr(sweep, "LIST", tmp_path / "out" / "list.jsonl")
    monkeypatch.setattr(sweep, "REPO", tmp_path)
    monkeypatch.setattr(sweep.run, "review_ops",
                        lambda: {520: {"line_001": {"op": "initial", "box": [90, 80, 140, 190]}}})
    preds = tmp_path / "data" / "ocr_predictions" / "ceiling"
    preds.mkdir(parents=True)
    for e in ("tess-calfa-n", "paddle-calfa-tiny"):
        (preds / f"{e}.json").write_text(json.dumps({"lines": {ln["region"]: "Ա" for ln in lines}}))

    sweep.cmd_detect()
    head, *rows = [json.loads(x) for x in (tmp_path / "out" / "list.jsonl").read_text().splitlines()]
    assert head["lines"] == 2
    assert rows == [
        {"id": "p520.001", "region": lines[0]["region"], "rule": "A", "kind": "drop_cap",
         "cap_box": [5, 5, 35, 75], "cap_box_page": [90, 80, 140, 190], "cap_from": "op",
         "initial": None},
        {"id": "p520.002", "region": lines[1]["region"], "rule": "C", "kind": "day_heading",
         "cap_box": [80, 5, 110, 75], "cap_box_page": [174, 199, 204, 269], "cap_from": "detector",
         "initial": None}]
