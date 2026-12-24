"""The practice answer keys (dev.line_review.practice; the ``practice`` set of
dev.line_review.transcribe and /transcribe): typed blank, every line of the practice pages,
checked against the seed bundle's readings, and verified line by line.

Every test points the private checkout (``tr.TRANSCRIPTIONS_DIR``), the layout, the
renders and the bundle at temp dirs: none reads or writes grabar-ocr-private."""

from __future__ import annotations

import json
import re
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient
from grabar_shared import practice as pv
from PIL import Image, ImageChops, ImageStat

from data_prep.pdf_slicer import pdf_to_images

from dev.line_review import app as app_mod
from dev.line_review import crops, layout, storage
from dev.line_review import practice as pr
from dev.line_review import transcribe as tr

PAGE = 497
W_PAGE = 530  # not a practice page


def vline(lid: str, y: int, h: int = 40, initial: str | None = None) -> dict:
    b = [[100.0, float(y)], [900.0, float(y)], [900.0, float(y + h)], [100.0, float(y + h)]]
    return {"id": lid, "region": layout.region_id(layout.page_of(lid), b), "boundary": b,
            "bbox": [100.0, float(y), 900.0, float(y + h)], "initial": initial}


def _world(tmp_path, monkeypatch, page: int) -> dict:
    """Page ``page`` as a practice page of 4 lines (a display line, a drop cap, two body
    lines) in a temp layout, a white render of it, a seed bundle page, and an empty
    private checkout. Returns ``{line id: region}``."""
    lay = tmp_path / "layout"
    lay.mkdir()
    lines = [vline(f"p{page}.001", 100, h=80), vline(f"p{page}.002", 200, initial="Հ"),
             vline(f"p{page}.003", 260), vline(f"p{page}.004", 320)]
    (lay / f"page_{page}.json").write_text(json.dumps({"page": page, "lines": lines}))
    monkeypatch.setattr(layout, "LAYOUT_DIR", lay)
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "private" / "transcriptions")
    (tmp_path / "private").mkdir()
    monkeypatch.setattr(tr, "PRACTICE_PAGES", (page,))
    monkeypatch.setattr(storage, "RENDER_DIR", tmp_path / "renders")
    (tmp_path / "renders" / f"page_{page}").mkdir(parents=True)
    Image.new("L", (1000, 500), 255).save(storage.render_path(page))
    ids = {ln["id"]: ln["region"] for ln in lines}
    readings = {
        f"p{page}.001": dict.fromkeys(pr.CORRECTORS + pr.ENGINES, "ԿԱՆՈՆ"),
        f"p{page}.002": dict.fromkeys(pr.CORRECTORS + pr.ENGINES, "Հոգւոյն"),
        f"p{page}.003": {**dict.fromkeys(pr.CORRECTORS + pr.ENGINES, "օր ՚ի Զատկէն։"),
                     "gpt": "օր ՚ի Զատկէն", "tess-calfa-n": "օր ի Զատկէն։"},
        f"p{page}.004": dict.fromkeys(pr.CORRECTORS + pr.ENGINES, "րական դձ. տէրն"),
    }
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    rows = [{"format": "labeler-seed", "version": 3, "page": page}]
    for lid, r in readings.items():
        row = {"region": ids[lid], "line_id": lid, "readings": r, "group": "consensus"}
        if lid == f"p{page}.002":
            row["capital"] = {"pos": 0, "letters": {"typed": "Հ", "draft": "Հ"}}
        rows.append(row)
    (bundle / f"page_{page}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    ids["bundle"] = bundle
    return ids


@pytest.fixture
def world(tmp_path, monkeypatch):
    """``_world`` on p497."""
    return _world(tmp_path, monkeypatch, PAGE)


@pytest.fixture
def wworld(tmp_path, monkeypatch):
    """``_world`` on p530, not a practice page: the poorly printed letters' tests run on
    it, so no public test pairs a practice line with worn letters."""
    return _world(tmp_path, monkeypatch, W_PAGE)


def type_key(texts: dict[str, str]) -> None:
    for lid, text in texts.items():
        tr.save_line(lid, text=text, status="done", task=tr.PRACTICE)


KEY = {"p497.001": "ԿԱՆՈՆ", "p497.002": "Հոգւոյն", "p497.003": "օր 'ի Զատկէն:",
       "p497.004": "րոկան դձ. տէրն"}  # .004: a slip the OCR doesn't share


KEY_W = {k.replace("p497", "p530"): v for k, v in KEY.items()}


def short(text: str) -> str:
    return pv.key_version(text)[: pr.SHORT]


# --- the practice set in /transcribe ----------------------------------------------------


def test_the_practice_sample_is_every_line_of_the_pages_in_reading_order(world):
    smp = tr.practice_sample()
    assert [p["id"] for p in smp["picks"]] == ["p497.001", "p497.002", "p497.003", "p497.004"]
    assert [p["stratum"] for p in smp["picks"]] == ["display", "drop-cap", "vol1-body", "vol1-body"]
    assert smp["quotas"] == {"display": 1, "drop-cap": 1, "vol1-body": 2}
    assert smp["picks"][0]["region"] == world["p497.001"]
    with pytest.raises(ValueError, match=r"practice page\(s\) \[610\] not in layout"):
        tr.practice_sample((497, 610))


def test_practice_keys_are_typed_blank_into_their_own_files(world):
    client = TestClient(app_mod.app)
    tr.save_line("p497.003", text="ԹԵՍՏ", status="done")  # a test-set line on the same region
    state = client.get("/api/transcribe/state?set=practice").json()
    assert [p["id"] for p in state["picks"]] == ["p497.001", "p497.002", "p497.003", "p497.004"]
    assert all(p["status"] == "pending" for p in state["picks"])  # no test-set fallback
    assert state["missing"] == [] and state["strata"]["vol1-body"] == {
        "quota": 2, "picked": 2, "done": 0, "pool": 2}
    got = client.get("/api/lines/p497.003?set=practice").json()
    assert got["transcription"] is None  # nothing shown in the box: no prefill
    r = client.put("/api/transcribe/lines/p497.003?set=practice",
                   json={"text": "օր 'ի Զատկէն:", "region": world["p497.003"]})
    assert r.status_code == 200
    saved = json.loads((tr.TRANSCRIPTIONS_DIR / "practice" / f"page_{PAGE}.json").read_text())
    assert saved[world["p497.003"]]["prefill"] is None
    assert saved[world["p497.003"]]["typed_as"] == "p497.003"
    state = client.get("/api/transcribe/state?set=practice").json()
    assert [p["status"] for p in state["picks"]] == ["pending", "pending", "done", "pending"]


def test_a_practice_save_refuses_a_line_off_the_practice_pages(world, monkeypatch):
    client = TestClient(app_mod.app)
    monkeypatch.setattr(tr, "PRACTICE_PAGES", (610,))
    r = client.put("/api/transcribe/lines/p497.003?set=practice",
                   json={"text": "Ա", "region": world["p497.003"]})
    assert r.status_code == 400 and "not on a practice page" in r.json()["detail"]
    assert not (tr.TRANSCRIPTIONS_DIR / "practice" / f"page_{PAGE}.json").exists()
    # the same line still saves to another set
    assert client.put("/api/transcribe/lines/p497.003",
                      json={"text": "Ա", "region": world["p497.003"]}).status_code == 200
    # and the practice state says which page is missing instead of failing
    r = client.get("/api/transcribe/state?set=practice")
    assert r.status_code == 409 and "[610]" in r.json()["detail"]


# --- one line's checks --------------------------------------------------------------------


def test_line_check_compares_after_the_fold():
    line = {"readings": {**dict.fromkeys(pr.CORRECTORS + pr.ENGINES, "օր ՚ի Զատկէն։"),
                         "gpt": "օր ՚ի Զատկէն"}, "group": "flagged"}
    c = pr.line_check("օր 'ի Զատկէն:", line)
    assert c["agree"] == {"argon": True, "opus": True, "gpt": False, "tess-calfa-n": True,
                          "paddle-calfa-tiny": True}
    assert not c["correctors_agree"] and not c["key_is_consensus"] and c["attention"]
    assert c["stored"] == "օր ՚ի Զատկէն։" and c["flags"] == []
    assert c["version"] == pv.key_version("օր 'ի Զատկէն:")


def test_key_flags_are_the_text_rules_not_the_fold():
    assert pr.key_flags("Կիւրակէ. շա-") == []  # the fold's own changes are expected
    assert pr.key_flags("ա*") == ["unlisted '*' U+002A ASTERISK at 1"]
    assert pr.key_flags("Տ՟ր")[0].startswith("pativ")
    assert pr.key_flags("օր ի Զատկէն")[0].startswith("a standalone ի")
    c = pr.line_check("Կիւրակէ.", {"readings": dict.fromkeys(pr.CORRECTORS, "Կիւրակէ․")})
    assert not c["attention"] and c["stored"] == "Կիւրակէ․"


def test_capital_check():
    line = {"readings": {}, "capital": {"pos": 0, "letters": {"typed": "Հ", "draft": "Հ"}}}
    assert pr.capital_check("Հոգւոյն", line, None) == {
        "key": "Հ", "letters": {"typed": "Հ", "draft": "Հ"}, "agree": True}
    assert not pr.capital_check("Յոգւոյն", line, None)["agree"]
    assert pr.capital_check("ոգւոյն", line, None)["key"] is None
    # the layout's typed letter when the bundle has no capital check
    assert pr.capital_check("Հոգւոյն", None, "Հ")["letters"] == {"typed": "Հ"}
    assert pr.capital_check("Հոգւոյն", {"readings": {}}, None) is None


# --- the review sheet --------------------------------------------------------------------


def test_the_sheet_shows_every_line_with_its_crop_readings_and_verdict_command(world, tmp_path):
    type_key({k: v for k, v in KEY.items() if k != "p497.001"})
    out = tmp_path / "sheet"
    md = pr.sheet(PAGE, world["bundle"], out).read_text()
    assert sorted(p.name for p in (out / "crops").iterdir()) == [
        f"p497.00{i}.png" for i in range(1, 5)]
    assert (out / "context" / "p497.004.png").exists()
    assert "not typed: 1 (p497.001)" in md and "### p497.001 · display · NOT TYPED" in md
    assert "marked for attention (2): p497.003, p497.004" in md
    assert "| **key** | `րոկան դձ. տէրն` | |" in md
    assert "| key as stored | `րոկան դձ․ տէրն` | |" in md
    assert "| argon | `րական դձ. տէրն` | **no** |" in md
    assert "- capital: key Հ; typed Հ, draft Հ: agree" in md
    assert (f"`uv run python -m dev.line_review.practice verdict p497.004 agree "
            f"--key {short(KEY['p497.004'])}`") in md
    assert "verified (typed, and agree at the current key): 0 of 4 lines" in md


def test_the_sheet_shows_verdicts_and_marks_stale_ones(world, tmp_path):
    type_key(KEY)
    pr.record_verdict("p497.002", "agree", short(KEY["p497.002"]))
    pr.record_verdict("p497.004", "key-wrong", short(KEY["p497.004"]), "the print shows րական")
    type_key({"p497.004": "րական դձ. տէրն"})  # the maintainer fixes the key
    md = pr.sheet(PAGE, world["bundle"], tmp_path / "s").read_text()
    assert "- verdict: **agree** (current, " in md
    assert "- verdict: **key-wrong** (stale: made on another key text, " in md
    assert "verified (typed, and agree at the current key): 1 of 4 lines" in md


def test_the_sheet_says_a_broken_verify_file_leaves_the_count_unknown(world, tmp_path):
    type_key(KEY)
    pr.verify_path(PAGE).write_text(
        json.dumps(pv.header(PAGE)) + "\n" + json.dumps({"verdict": "agree"}) + "\n")
    md = pr.sheet(PAGE, world["bundle"], tmp_path / "s").read_text()
    assert "verified (typed, and agree at the current key): unknown: **the verify file has " \
           "format errors**" in md and "line 2: missing region, key_sha256" in md


# --- verdicts and validate ----------------------------------------------------------------


def test_a_verdict_is_appended_with_the_key_version_it_was_made_on(world):
    type_key(KEY)
    rec = pr.record_verdict("p497.001", "agree", short(KEY["p497.001"]))
    pr.record_verdict(world["p497.002"], "unsure", short(KEY["p497.002"]).upper(), " faint ")
    lines = pr.verify_path(PAGE).read_text().splitlines()
    assert json.loads(lines[0]) == {"format": "practice-verify", "version": 1, "page": PAGE}
    assert json.loads(lines[1]) == rec
    assert rec["region"] == world["p497.001"] and rec["key_sha256"] == pv.key_version("ԿԱՆՈՆ")
    assert json.loads(lines[2])["note"] == "faint"
    records, errors = pr.read_verify(PAGE)
    assert errors == [] and len(records) == 2


@pytest.mark.parametrize(
    "line, verdict, key, note, error",
    [
        ("p497.001", "agree", "0" * 12, "", "retyped since the sheet was made, or a wrong --key"),
        ("p497.001", "agree", "abc", "", "at least 8 hex digits"),
        ("p497.009", "agree", "0" * 12, "", "not a line of layout"),
        ("p497.004", "key-wrong", None, "", "verdict key-wrong needs a note"),
        ("p497.003", "agree", None, "", "has no typed key (status none)"),
    ],
)
def test_a_verdict_is_refused(world, line, verdict, key, note, error):
    type_key({k: v for k, v in KEY.items() if k != "p497.003"})
    with pytest.raises(pr.PracticeError, match=error.replace("(", r"\(").replace(")", r"\)")):
        pr.record_verdict(line, verdict, key or short(KEY[line]), note)
    assert not pr.verify_path(PAGE).exists()


def test_a_verdict_is_refused_on_a_file_with_format_errors(world):
    type_key(KEY)
    pr.verify_path(PAGE).write_text(json.dumps(pv.header(PAGE)) + "\n{oops\n")
    with pytest.raises(pr.PracticeError, match="format errors"):
        pr.record_verdict("p497.001", "agree", short(KEY["p497.001"]))


def test_validate_exit_codes(world, capsys):
    assert pr.main(["validate"]) == 1  # nothing typed
    assert capsys.readouterr().out == "p497: not ready: none of its 4 lines typed\n"
    type_key({k: v for k, v in KEY.items() if k != "p497.003"})
    pr.record_verdict("p497.001", "agree", short(KEY["p497.001"]))
    assert pr.main(["validate"]) == 1
    assert capsys.readouterr().out == (
        "p497: not ready: 1 of 4 lines not typed, 2 typed lines not verified\n"
        "  p497.002: no verdict\n  p497.003: not typed\n  p497.004: no verdict\n")
    type_key(KEY)
    for lid, text in KEY.items():
        pr.record_verdict(lid, "agree", short(text))
    assert pr.main(["validate", "497"]) == 0
    assert "p497: ready: all 4 lines typed and marked agree" in capsys.readouterr().out
    type_key({"p497.004": "րական դձ. տէրն"})  # retyped: its verdict is stale
    assert pr.main(["validate"]) == 1
    assert "p497.004: stale" in capsys.readouterr().out
    with pr.verify_path(PAGE).open("a") as f:
        f.write('{"verdict": "agree"}\n')  # no region, no key_sha256: exit 2, no traceback
    assert pr.main(["validate"]) == 2
    out = capsys.readouterr().out
    assert "format errors" in out and "missing region, key_sha256" in out


def test_validate_without_the_private_checkout_is_an_error_not_a_traceback(world, monkeypatch,
                                                                            tmp_path, capsys):
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "absent" / "transcriptions")
    assert pr.main(["validate"]) == 2
    assert capsys.readouterr().err.startswith("error: no private checkout")


def test_cli_check_and_verdict(world, tmp_path, capsys):
    type_key(KEY)
    out = tmp_path / "out"
    assert pr.main(["check", "--bundle", str(world["bundle"]), "--out", str(out)]) == 0
    assert capsys.readouterr().out.strip() == str(out / "review_497.md")
    assert pr.main(["verdict", "p497.001", "agree", "--key", short(KEY["p497.001"])]) == 0
    assert pr.main(["verdict", "p497.001", "agree", "--key", "0" * 12]) == 2
    assert "error: p497.001" in capsys.readouterr().err
    assert pr.main(["check", "--bundle", str(tmp_path / "none"), "--out", str(out)]) == 2


def test_check_writes_to_a_new_scratch_dir_and_never_inside_the_repo(world, tmp_path,
                                                                     monkeypatch, capsys):
    type_key(KEY)
    monkeypatch.setattr(pr.tempfile, "tempdir", str(tmp_path / "scratch"))
    (tmp_path / "scratch").mkdir()
    assert pr.main(["check", "--bundle", str(world["bundle"])]) == 0
    sheet = Path(capsys.readouterr().out.strip())
    assert sheet.name == "review_497.md" and sheet.parent.parent == tmp_path / "scratch"
    assert sheet.parent.name.startswith("practice-check-")
    inside = tr.REPO_ROOT / "runs" / "practice"
    assert pr.main(["check", "--bundle", str(world["bundle"]), "--out", str(inside)]) == 2
    assert "inside this repo" in capsys.readouterr().err and not inside.exists()


# --- poorly printed letters ----------------------------------------------------------------


def test_a_poorly_printed_letter_is_recorded_at_its_word_and_letter(wworld, capsys):
    type_key(KEY_W)
    # p530.003 is shown "օր ՚ի Զատկէն։": the ՚ի rule's ՚ counts, so Զ is at 6
    rec, marked = pr.record_worn("p530.003", 3, 1, "Ջ", " faint ")
    assert marked == "[Զ]ատկէն։"
    assert {k: rec[k] for k in ("region", "at", "intended", "looks_like", "note")} == {
        "region": wworld["p530.003"], "at": 6, "intended": "Զ", "looks_like": "Ջ",
        "note": "faint"}
    assert rec["key_sha256"] == pv.key_version(KEY_W["p530.003"])
    assert pr.main(["worn", "p530.002", "--word", "1", "--letter", "2", "--looks", "ա"]) == 0
    assert capsys.readouterr().out.startswith("p530.002: word 1 Հ[ո]գւոյն: ո looks like ա -> ")
    # negative counts from the end, and the same place again replaces its record
    assert pr.main(["worn", "p530.003", "--word", "-1", "--letter", "-6", "--looks", "Ճ"]) == 0
    assert "p530.003: word -1 [Զ]ատկէն։: Զ looks like Ճ" in capsys.readouterr().out
    # a word's letters are its Armenian letters: not the full stop, not ՚
    assert pr.record_worn("p530.003", -1, -1, "ղ")[1] == "Զատկէ[ն]։"
    assert pr.record_worn("p530.003", 2, 1, "ծ")[1] == "՚[ի]"
    lines = pr.worn_path(W_PAGE).read_text().splitlines()
    assert json.loads(lines[0]) == {"format": "practice-worn", "version": 1, "page": W_PAGE}
    records, errors = pr.read_worn(W_PAGE)
    assert errors == [] and records == sorted(records, key=lambda r: (r["region"], r["at"]))
    assert {(r["region"], r["at"], r["looks_like"]) for r in records} == {
        (wworld["p530.002"], 1, "ա"), (wworld["p530.003"], 4, "ծ"),
        (wworld["p530.003"], 6, "Ճ"), (wworld["p530.003"], 11, "ղ")}
    assert pr.main(["worn", "p530.003", "--word", "3", "--letter", "1", "--drop"]) == 0
    assert sorted(r["at"] for r in pr.read_worn(W_PAGE)[0]) == [1, 4, 11]


@pytest.mark.parametrize(
    "line, word, letter, looks, error",
    [
        ("p530.004", 4, 1, "ա", "no word 4: the key line has 3 words"),
        ("p530.004", -4, 1, "ա", "no word -4: the key line has 3 words"),
        ("p530.004", 0, 1, "ա", "no word 0"),
        ("p530.004", 1, -6, "ա", "no letter -6 in word 1 (րոկան): it has 5"),
        ("p530.004", 1, 6, "ա", "no letter 6 in word 1 (րոկան): it has 5"),
        ("p530.004", 2, 3, "ա", "no letter 3 in word 2 (դձ․): it has 2"),
        ("p530.004", 1, 2, "ո", "looks_like is the intended letter"),
        ("p530.004", 1, 2, "o", "looks_like 'o' is not one Armenian letter"),
        ("p530.009", 1, 1, "ա", "not a line of layout"),
    ],
)
def test_a_poorly_printed_letter_is_refused(wworld, line, word, letter, looks, error):
    type_key(KEY_W)
    with pytest.raises(pr.PracticeError, match=re.escape(error)):
        pr.record_worn(line, word, letter, looks)
    assert not pr.worn_path(W_PAGE).exists()


def test_worn_needs_looks_or_drop_and_drop_needs_a_record(wworld, capsys):
    type_key(KEY_W)
    with pytest.raises(SystemExit):
        pr.main(["worn", "p530.004", "--word", "1", "--letter", "1"])
    with pytest.raises(SystemExit):
        pr.main(["worn", "p530.004", "--word", "1", "--letter", "1", "--looks", "ա", "--drop"])
    assert pr.main(["worn", "p530.004", "--word", "1", "--letter", "1", "--drop"]) == 2
    assert "no poorly printed letter recorded at [ր]ոկան" in capsys.readouterr().err


def test_validate_and_the_sheet_check_the_poorly_printed_letters(wworld, tmp_path, capsys):
    type_key(KEY_W)
    for lid, text in KEY_W.items():
        pr.record_verdict(lid, "agree", short(text))
    pr.record_worn("p530.004", 1, 2, "ա")
    assert pr.main(["validate"]) == 0
    assert capsys.readouterr().out == (
        "p530: ready: all 4 lines typed and marked agree; 1 poorly printed letter recorded\n")
    md = pr.sheet(W_PAGE, wworld["bundle"], tmp_path / "s").read_text()
    assert "- poorly printed: `ո` at 1 looks like `ա` (current)" in md
    assert "- poorly printed letters recorded: 1" in md
    type_key({"p530.004": "րական դձ. տէրն"})  # retyped: the record is stale
    pr.record_verdict("p530.004", "agree", short("րական դձ. տէրն"))
    assert pr.main(["validate"]) == 1
    assert capsys.readouterr().out == (
        "p530: not ready: 1 poorly printed letter doesn't fit the key\n"
        "  p530.004: worn letter at 1: stale\n")
    md = pr.sheet(W_PAGE, wworld["bundle"], tmp_path / "s2").read_text()
    assert "(worn letter at 1: stale)" in md
    with pr.worn_path(W_PAGE).open("a") as f:
        f.write('{"at": 1}\n')
    assert pr.main(["validate"]) == 2
    assert "worn_530.jsonl: line 3: missing region" in capsys.readouterr().out
    with pytest.raises(pr.PracticeError, match="format errors"):
        pr.record_worn("p530.004", 1, 2, "ա")


# --- hires crops (check --hires) ----------------------------------------------------------
# On p530, not a practice page, from a generated PDF: no test needs the page PDFs.

BAND = (100, 260, 900, 300)  # p530.003's box in the world's 1000 x 500 render


def page_pdf(pdf_dir: Path, page: int, scan_px: int | None = None,
             size: tuple[float, float] = (240.0, 120.0)) -> Path:
    """A one-page PDF of ``size`` points (240 x 120: the world's render at 300 DPI) with a
    black band where p530.003 is, over a white scan ``scan_px`` pixels wide if given."""
    doc = fitz.open()
    pg = doc.new_page(width=size[0], height=size[1])
    if scan_px:
        pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, scan_px, scan_px // 2), False)
        pix.clear_with(255)
        pg.insert_image(pg.rect, pixmap=pix)
    pg.draw_rect(fitz.Rect(*(v * 72 / 300 for v in BAND)), color=None, fill=(0, 0, 0))
    pdf_dir.mkdir(exist_ok=True)
    path = pdf_dir / f"{page}.pdf"
    doc.save(str(path))
    return path


def test_pdf_dpis_are_the_renders_and_the_scans(tmp_path):
    assert pr.pdf_dpis(page_pdf(tmp_path / "a", W_PAGE), 1000) == (300.0, 0.0)
    path = page_pdf(tmp_path / "b", W_PAGE, scan_px=3000)
    render, scan = pr.pdf_dpis(path, 1000)
    assert render == 300.0 and scan == pytest.approx(900.0)
    # a small, finer image drawn on the scan (a stamp, say) is not the scan
    doc = fitz.open(str(path))
    stamp = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 200, 200), False)
    stamp.clear_with(255)
    doc[0].insert_image(fitz.Rect(0, 0, 12, 12), pixmap=stamp)
    doc.save(str(tmp_path / "stamped.pdf"))
    assert pr.pdf_dpis(tmp_path / "stamped.pdf", 1000)[1] == pytest.approx(900.0)


@pytest.mark.parametrize("scan_px, dpi", [(None, 600), (1000, 600), (3000, 900)])
def test_the_hires_page_is_the_scans_resolution_and_at_least_twice_the_renders(
        tmp_path, scan_px, dpi):
    hires = pr.hires_page(W_PAGE, page_pdf(tmp_path / "pdfs", W_PAGE, scan_px).parent,
                          (1000, 500))
    assert hires.dpi == dpi and hires.scale == pytest.approx(dpi / 300)
    assert hires.image.mode == "L" and hires.image.size == (1000 * dpi // 300, 500 * dpi // 300)


def test_the_hires_crop_is_the_same_polygon_scaled(wworld, tmp_path):
    pdfs = page_pdf(tmp_path / "pdfs", W_PAGE).parent
    pdf_to_images(pdfs / f"{W_PAGE}.pdf", tmp_path / "r", dpi=300)[0].replace(
        storage.render_path(W_PAGE))  # the world's render: the same PDF at 300 DPI
    line = next(ln for ln in pr.page_lines(W_PAGE) if ln["id"] == "p530.003")
    low = crops.line_crop(Image.open(storage.render_path(W_PAGE)).convert("L"), line)
    hires = pr.hires_page(W_PAGE, pdfs, (1000, 500))
    high = pr.hires_crop(hires, line)
    assert high.size == (2 * low.width, 2 * low.height)
    # the band fills the polygon and the pad is white, in both
    assert high.getpixel((high.width // 2, high.height // 2)) < 50
    assert high.getpixel((2, 2)) == 255 and low.getpixel((1, 1)) == 255
    back = high.resize(low.size, Image.Resampling.BOX)
    diff = ImageStat.Stat(ImageChops.difference(back, low)).mean[0]
    assert diff < 8  # grey levels, out of 255: the same pixels, finer


@pytest.mark.parametrize("height", [240.0, 120.6])  # twice as tall; 0.5% taller
def test_hires_refuses_a_pdf_not_of_the_renders_shape(tmp_path, height):
    pdfs = page_pdf(tmp_path / "pdfs", W_PAGE, size=(240.0, height)).parent
    with pytest.raises(pr.PracticeError, match="not the render's shape"):
        pr.hires_page(W_PAGE, pdfs, (1000, 500))


def test_hires_allows_rounding_of_the_renders_shape(tmp_path):
    pdfs = page_pdf(tmp_path / "pdfs", W_PAGE).parent
    assert pr.hires_page(W_PAGE, pdfs, (1000, 501)).scale == pytest.approx(2.0)


def test_check_hires_adds_each_lines_hires_crop_to_the_sheet(wworld, tmp_path, capsys):
    pdfs = page_pdf(tmp_path / "pdfs", W_PAGE).parent
    out = tmp_path / "out"
    assert pr.main(["check", str(W_PAGE), "--bundle", str(wworld["bundle"]), "--out", str(out),
                    "--hires", "--pdfs", str(pdfs)]) == 0
    md = (out / f"review_{W_PAGE}.md").read_text()
    assert sorted(p.name for p in (out / "hires").iterdir()) == [
        f"p530.00{i}.png" for i in range(1, 5)]
    assert "![p530.003 at 600 DPI](hires/p530.003.png)" in md
    assert f"cut from `{pdfs / '530.pdf'}` rendered at 600 DPI (2.00× the 300-DPI render)" in md
    assert pr.main(["check", str(W_PAGE), "--bundle", str(wworld["bundle"]),
                    "--out", str(tmp_path / "plain")]) == 0
    assert not (tmp_path / "plain" / "hires").exists()
    plain = (tmp_path / "plain" / f"review_{W_PAGE}.md").read_text()
    assert "](hires/" not in plain and "- hires crops:" not in plain
    capsys.readouterr()
    assert pr.main(["check", str(W_PAGE), "--bundle", str(wworld["bundle"]), "--out", str(out),
                    "--hires", "--pdfs", str(tmp_path / "none")]) == 2
    assert "error: no page PDF" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        pr.main(["check", str(W_PAGE), "--out", str(out), "--pdfs", str(pdfs)])
    assert "--pdfs is for --hires" in capsys.readouterr().err


# --- the grown checks' answers (--task grown) --------------------------------------------


def _grown(world: dict, lids: tuple[str, ...]) -> None:
    """A grown checks' page file holding ``lids`` of p530, as ``labeler.cli grow-checks``
    writes it: the lines that qualify, not the page."""
    recs = {world[lid]: {"text": KEY_W[lid], "status": "done", "prefill": None,
                         "typed_as": lid, "grown": {"submission": 1, "final_status": "single"}}
            for lid in lids}
    folder = tr.transcriptions_dir() / pr.GROWN
    folder.mkdir(parents=True)
    (folder / f"page_{W_PAGE}.json").write_text(json.dumps(recs, ensure_ascii=False))


def test_a_grown_sheet_covers_only_the_files_lines(wworld, tmp_path, capsys):
    _grown(wworld, ("p530.002", "p530.004"))
    out = tmp_path / "out"
    assert pr.main(["check", "--task", "grown", "--bundle", str(wworld["bundle"]),
                    "--out", str(out)]) == 0
    assert capsys.readouterr().out.strip() == str(out / "grown_530.md")  # every grown page
    md = (out / "grown_530.md").read_text()
    assert md.startswith("# Grown checks, page 530: review sheet")
    assert "### p530.002" in md and "### p530.004" in md and "p530.001" not in md
    assert "- lines: 2; typed: 2; not typed: 0" in md
    assert (f"verdict p530.004 agree --key {short(KEY_W['p530.004'])} --task grown`") in md
    assert not (out / "review_530.md").exists()


def test_grown_verdicts_worn_letters_and_validate_use_the_grown_files(wworld, capsys):
    _grown(wworld, ("p530.002", "p530.004"))
    assert pr.main(["validate", "--task", "grown"]) == 1
    assert capsys.readouterr().out == (
        "p530: not ready: 0 of 2 lines not typed, 2 typed lines not verified\n"
        "  p530.002: no verdict\n  p530.004: no verdict\n")
    with pytest.raises(pr.PracticeError, match="has no typed key"):  # not a grown line
        pr.record_verdict("p530.001", "agree", "0" * 12, task=pr.GROWN)
    for lid in ("p530.002", "p530.004"):
        assert pr.main(["verdict", lid, "agree", "--key", short(KEY_W[lid]),
                        "--task", "grown"]) == 0
    assert pr.main(["worn", "p530.004", "--word", "1", "--letter", "1", "--looks", "ր",
                    "--task", "grown"]) == 2  # ր is the key's own letter there
    assert pr.main(["worn", "p530.004", "--word", "1", "--letter", "2", "--looks", "ա",
                    "--task", "grown"]) == 0
    capsys.readouterr()
    assert pr.main(["validate", "--task", "grown"]) == 0
    assert "p530: ready: all 2 lines typed and marked agree; 1 poorly printed letter" \
        in capsys.readouterr().out
    grown = tr.transcriptions_dir() / pr.GROWN
    assert pr.verify_path(W_PAGE, pr.GROWN) == grown / "verify_530.jsonl"
    assert len(pr.read_verify(W_PAGE, pr.GROWN)[0]) == 2
    assert len(pr.read_worn(W_PAGE, pr.GROWN)[0]) == 1
    assert not pr.verify_path(W_PAGE).exists() and not pr.worn_path(W_PAGE).exists()


def test_a_worn_letter_on_a_dropped_grown_line_is_passed_over_and_dropped_without_a_key(
    wworld, capsys
):
    _grown(wworld, ("p530.002", "p530.004"))
    for lid in ("p530.002", "p530.004"):
        pr.record_verdict(lid, "agree", short(KEY_W[lid]), task=pr.GROWN)
    pr.record_worn("p530.004", 1, 2, "ա", task=pr.GROWN)
    path = tr.transcriptions_dir() / pr.GROWN / f"page_{W_PAGE}.json"
    recs = json.loads(path.read_text())
    del recs[wworld["p530.004"]]  # a rerun of grow-checks dropped the line
    path.write_text(json.dumps(recs, ensure_ascii=False))
    assert pr.main(["validate", "--task", "grown"]) == 0
    assert "p530: ready: all 1 lines typed and marked agree" in capsys.readouterr().out
    assert pr.main(["worn", "p530.004", "--word", "1", "--letter", "2", "--drop",
                    "--task", "grown"]) == 0
    assert "(no key: 1 removed): removed" in capsys.readouterr().out
    assert pr.read_worn(W_PAGE, pr.GROWN)[0] == []
    assert pr.main(["worn", "p530.004", "--word", "1", "--letter", "2", "--drop",
                    "--task", "grown"]) == 2  # nothing left to drop
    assert "no poorly printed letter recorded on it" in capsys.readouterr().err


def test_check_and_validate_say_when_there_is_no_grown_folder(wworld, tmp_path, capsys):
    assert pr.main(["validate", "--task", "grown"]) == 2
    assert "no grown/ folder" in capsys.readouterr().err
    assert pr.main(["check", "530", "--task", "grown", "--bundle", str(wworld["bundle"]),
                    "--out", str(tmp_path / "out")]) == 2
    assert "no grown/ folder" in capsys.readouterr().err


# --- the sheet pinned on the Տօնացոյց's v3 bundle, and another book's v4 -----------------

PINNED_V3 = Path(__file__).with_name("fixtures") / "practice_sheet_v3.md"
NOW = "2026-12-24T00:00:00+00:00"


def _pinned_sheet(mod, world: dict, tmp_path: Path, monkeypatch) -> str:
    """``mod``'s sheet of p530 on the v3 bundle, with a line not typed, one for attention,
    a key as stored, a capital, a current and a stale verdict and a poorly printed letter;
    its clock fixed and the temp dir written ``<tmp>``."""
    monkeypatch.setattr(mod, "_now", lambda: NOW)
    type_key({k: v for k, v in KEY_W.items() if k != "p530.001"})
    mod.record_verdict("p530.002", "agree", short(KEY_W["p530.002"]))
    mod.record_verdict("p530.004", "key-wrong", short(KEY_W["p530.004"]), "the print: րական")
    mod.record_worn("p530.003", 3, 1, "Ջ")
    type_key({"p530.004": "րական դձ. տէրն"})  # the verdict on it is stale now
    md = mod.sheet(W_PAGE, world["bundle"], tmp_path / "pinned").read_text(encoding="utf-8")
    return md.replace(str(tmp_path), "<tmp>")


def test_the_tonatsoyts_v3_sheet_is_byte_identical(wworld, tmp_path, monkeypatch):
    # PINNED_V3 was written by this test's _pinned_sheet on main before the sheet read v4
    # bundles (34e148a): the Տօնացոյց's sheet doesn't change with them
    assert _pinned_sheet(pr, wworld, tmp_path, monkeypatch) == PINNED_V3.read_text(
        encoding="utf-8")


V4_READERS = ("carbon",), ("tess-calfa-n", "paddle-calfa-tiny")


def _v4_bundle(tmp_path: Path, world: dict, header: dict | None = None) -> Path:
    """The Ճաշոց's seed bundle of the world's p530: v4, its ids prefixed ``ch:``, one
    corrector (carbon) and the raw engines named in its header."""
    head = {"format": "labeler-seed", "version": 4, "book": "chashots",
            "layout": "chashots-2026", "page": W_PAGE, "groups": {"from": "dev"},
            "engines": list(V4_READERS[0]), "raw": list(V4_READERS[1]), **(header or {})}
    readings = {"p530.001": "ԿԱՆՈՆ", "p530.002": "Հոգւոյն", "p530.003": "օր ՚ի Զատկէն։",
                "p530.004": "րական դձ. տէրն"}
    rows = [head]
    for lid, text in readings.items():
        rs = dict.fromkeys(V4_READERS[0] + V4_READERS[1], text)
        if lid == "p530.003":
            rs["paddle-calfa-tiny"] = "օր ի Զատկէն"
        rows.append({"region": f"ch:{world[lid]}", "line_id": f"ch:{lid}", "readings": rs,
                     "group": "consensus"})
    folder = tmp_path / "v4"
    folder.mkdir(exist_ok=True)
    (folder / f"page_{W_PAGE}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return folder


def test_a_v4_bundle_is_read_by_the_readers_its_header_names(wworld, tmp_path, monkeypatch):
    monkeypatch.setenv("GRABAR_BOOK", "chashots")
    bundle = pr.read_bundle(W_PAGE, _v4_bundle(tmp_path, wworld))
    assert (bundle.correctors, bundle.engines) == V4_READERS
    # keyed by the region as the book's layout writes it, without the prefix
    assert sorted(bundle.lines) == sorted(wworld[f"p530.00{i}"] for i in range(1, 5))
    c = pr.line_check("օր 'ի Զատկէն:", bundle.lines[wworld["p530.003"]], None,
                      bundle.correctors, bundle.engines)
    assert c["agree"] == {"carbon": True, "tess-calfa-n": True, "paddle-calfa-tiny": False}
    assert c["correctors_agree"] and c["key_is_consensus"] and not c["attention"]


def test_check_verdict_worn_and_validate_on_another_books_v4_bundle(wworld, tmp_path,
                                                                     monkeypatch, capsys):
    monkeypatch.setenv("GRABAR_BOOK", "chashots")
    folder = _v4_bundle(tmp_path, wworld)
    type_key(KEY_W)
    out = tmp_path / "out"
    assert pr.main(["check", "--bundle", str(folder), "--out", str(out)]) == 0
    md = (out / "review_530.md").read_text(encoding="utf-8")
    assert md.startswith("# Practice key of the Ճաշոց Գիրք (Jerusalem, 1967), page 530: "
                         "review sheet")
    # a command pasted from the sheet goes to the book's files
    assert (f"- record: `GRABAR_BOOK=chashots uv run python -m dev.line_review.practice "
            f"verdict p530.004 agree --key {short(KEY_W['p530.004'])}`") in md
    assert "- the key is the corrector's (carbon) reading after the fold on 3 of 4 typed " \
           "lines" in md
    assert "marked for attention (1): p530.004" in md
    assert "| carbon | `ԿԱՆՈՆ` | yes |" in md and "| argon |" not in md
    assert "| paddle-calfa-tiny | `օր ի Զատկէն` | **no** |" in md
    assert "- the key is the corrector's (carbon) reading: **no**; seed group: consensus" in md
    assert "correctors agree with each other" not in md
    for lid, text in KEY_W.items():
        assert pr.main(["verdict", lid, "agree", "--key", short(text)]) == 0
    assert pr.main(["worn", "p530.004", "--word", "1", "--letter", "2", "--looks", "ա"]) == 0
    capsys.readouterr()
    assert pr.main(["validate"]) == 0
    assert capsys.readouterr().out == (
        "p530: ready: all 4 lines typed and marked agree; 1 poorly printed letter recorded\n")
    md = pr.sheet(W_PAGE, folder, tmp_path / "again").read_text(encoding="utf-8")
    assert "verified (typed, and agree at the current key): 4 of 4 lines" in md
    assert "- poorly printed: `ո` at 1 looks like `ա` (current)" in md


def _relabel(folder: Path, line: int, region: str) -> None:
    """Give line ``line`` (from 1) of the v4 bundle page ``region``."""
    path = folder / f"page_{W_PAGE}.jsonl"
    rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
    rows[line]["region"] = region
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")


@pytest.mark.parametrize(
    "region, error",
    [
        (lambda r: r, "is a region of tonatsoyts, not of the bundle's book, chashots"),
        (lambda r: "ch:" + r.replace("/", "-"), "is neither a region nor a line id"),
    ],
)
def test_a_bundle_line_of_another_book_or_no_region_is_refused(wworld, tmp_path, monkeypatch,
                                                               capsys, region, error):
    monkeypatch.setenv("GRABAR_BOOK", "chashots")
    type_key(KEY_W)
    folder = _v4_bundle(tmp_path, wworld)
    _relabel(folder, 2, region(wworld["p530.002"]))  # unprefixed: the Տօնացոյց's
    assert pr.main(["check", "--bundle", str(folder), "--out", str(tmp_path / "out")]) == 2
    assert error in capsys.readouterr().err


@pytest.mark.parametrize(
    "book, header, error",
    [
        ("tonatsoyts", {}, "the chashots bundle, not the tonatsoyts one"),
        ("chashots", {"raw": ["carbon"]}, "each once and none in both"),
        ("chashots", {"version": 5}, "not a labeler-seed v3 or v4 bundle"),
    ],
)
def test_a_bundle_the_labeler_refuses_or_of_another_book_is_refused(
        wworld, tmp_path, monkeypatch, capsys, book, header, error):
    monkeypatch.setenv("GRABAR_BOOK", book)
    type_key(KEY_W)
    folder = _v4_bundle(tmp_path, wworld, header)
    assert pr.main(["check", "--bundle", str(folder), "--out", str(tmp_path / "out")]) == 2
    assert error in capsys.readouterr().err


def test_a_v3_bundle_is_refused_for_another_book(wworld, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GRABAR_BOOK", "chashots")
    type_key(KEY_W)
    assert pr.main(["check", "--bundle", str(wworld["bundle"]),
                    "--out", str(tmp_path / "out")]) == 2
    assert "the tonatsoyts bundle, not the chashots one" in capsys.readouterr().err


def test_check_refuses_out_inside_the_books_data_root(wworld, tmp_path, monkeypatch, capsys):
    root = tmp_path / "book-root"
    monkeypatch.setattr(tr, "REPO_ROOT", root)  # another book's root, beside this repo
    assert pr.main(["check", "--bundle", str(wworld["bundle"]),
                    "--out", str(root / "runs" / "practice")]) == 2
    assert "inside the book's data root" in capsys.readouterr().err
    assert not (root / "runs").exists()
