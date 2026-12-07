"""The Great Paschal table's data file (dev/ocr_eval/paschal_table.py)."""

from __future__ import annotations

import json

import pytest

from dev.line_review import layout
from dev.ocr_eval import paschal_table as pt
from grabar_shared.paschal import taregir


def _rows(text: str) -> list[dict]:
    return [json.loads(x) for x in text.splitlines()[1:]]


def test_the_committed_file_is_its_own_build() -> None:
    # byte for byte: `paschal_table write` on today's layout, keeping the file's typed lines
    assert pt.DATA.read_text(encoding="utf-8") == pt.build()


def test_the_file_has_every_line_of_the_page_in_reading_order() -> None:
    rows = pt.load()
    lines = sorted(layout.page_record(pt.PAGE)["lines"], key=lambda line: line["order"])
    assert [(r["id"], r["region"]) for r in rows] == [(x["id"], x["region"]) for x in lines]
    header = json.loads(pt.DATA.read_text(encoding="utf-8").splitlines()[0])
    assert header["lines"] == len(rows) == 582
    assert header["pending"] == sum(r["source"] == "pending" for r in rows)
    kinds = [r["kind"] for r in rows]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "side_label": 1, "title": 2, "header": 19, "year": 28, "cell": 532}


def test_the_closed_form_fills_every_year_and_cell_line() -> None:
    rows = pt.load()
    cells = [r for r in rows if r["kind"] == "cell"]
    assert [r["year"] for r in cells] == list(range(1909, 2441))
    assert all(r["text"] == taregir(r["year"]) and r["source"] == "closed-form" for r in cells)
    years = [r for r in rows if r["kind"] == "year"]
    assert [r["text"] for r in years] == [str(1909 + 19 * i) for i in range(28)]
    # p.640's worked examples, where the table puts them
    at = {(r["row"], r["col"]): r["text"] for r in cells}
    assert (at[0, 0], at[0, 1], at[0, 18], at[1, 0], at[27, 18]) == ("Ը", "Ռ", "Յ", "ԽԼ", "ՈՇ")
    others = [r for r in rows if r["kind"] not in pt.GENERATED]
    assert all(r["source"] in ("typed", "pending") for r in others)
    assert all((r["text"] is None) == (r["source"] == "pending") for r in rows)


def test_typed_lines_survive_a_rebuild(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(pt, "DATA", tmp_path / "page_641.jsonl")
    pt.write()
    pt.type_line("p641.002", "  ՅԱՌԱՋՆՈՒՄ ՏՈՂԻ  ")
    rows = pt.load()
    assert rows[1]["text"] == "ՅԱՌԱՋՆՈՒՄ ՏՈՂԻ" and rows[1]["source"] == "typed"
    assert pt.build() == pt.DATA.read_text(encoding="utf-8")
    assert json.loads(pt.DATA.read_text(encoding="utf-8").splitlines()[0])["pending"] == 21


def test_the_closed_form_lines_cannot_be_typed(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(pt, "DATA", tmp_path / "page_641.jsonl")
    with pytest.raises(SystemExit):
        pt.type_line("p641.024", "Ը")  # 1909's cell
    rows = _rows(pt.build())
    rows[23].update(text="Ռ", source="typed")
    with pytest.raises(ValueError, match="p641.024"):
        pt.build(rows)


def test_a_table_out_of_shape_is_refused() -> None:
    lines = sorted(layout.page_record(pt.PAGE)["lines"], key=lambda line: line["order"])
    swapped = lines[:30] + [lines[31], lines[30]] + lines[32:]  # two cells of row 0
    with pytest.raises(pt.TableShape, match="row 0"):
        pt.shape(swapped)
    with pytest.raises(pt.TableShape):
        pt.shape(lines[:-1])


def test_compare_reads_capitals_and_drops_strokes() -> None:
    assert pt.norm("Խլ") == "ԽԼ" and pt.norm("1928)") == "1928" and pt.norm("և") == "ԵՒ"
    assert pt.norm(None) == ""


def test_a_typed_line_is_replaced_only_with_force(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(pt, "DATA", tmp_path / "page_641.jsonl")
    pt.type_line("p641.022", "Ը")
    with pytest.raises(SystemExit, match="--force"):
        pt.type_line("p641.022", "Ժ")
    assert pt.load()[21]["text"] == "Ը"
    pt.type_line("p641.022", "Ժ", force=True)
    assert pt.load()[21]["text"] == "Ժ" and pt.load()[21]["source"] == "typed"


def test_pending_lists_the_lines_still_to_type(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(pt, "DATA", tmp_path / "page_641.jsonl")
    pt.write()
    pt.type_line("p641.003", "ԻՍԿ")
    capsys.readouterr()
    pt.pending(drafts=False)
    ids = [line.split()[0] for line in capsys.readouterr().out.splitlines()]
    assert ids == ["p641.001", "p641.002"] + [f"p641.{i:03d}" for i in range(4, 23)]


def test_compare_scores_fake_readings(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(pt, "DATA", tmp_path / "page_641.jsonl")
    pt.write()
    pt.type_line("p641.004", "ԺԹ")
    rows = pt.load()
    right = {r["region"]: r["text"] for r in rows if r["text"] is not None}
    tess, paddle = dict(right), dict(right)
    cells = [r for r in rows if r["kind"] == "cell"]
    one, two, three = cells[0], cells[1], cells[2]  # 1909 Ը, 1910 Ռ, 1911 Մ
    tess[one["region"]] = paddle[one["region"]] = "2"     # agreed, wrong
    tess[two["region"]] = "Ռ)"                            # a stray stroke: still right
    paddle[two["region"]] = "ռ"                           # lowercase: still right
    tess[three["region"]] = "Ն"                           # only tess wrong
    preds = tmp_path / "preds"
    preds.mkdir()
    for engine, lines in zip(pt.ENGINES, (tess, paddle)):
        (preds / f"{engine}.json").write_text(json.dumps({"lines": lines}), encoding="utf-8")
    s = pt.compare(preds)
    assert s["cell"]["n"] == 532
    assert s["cell"]["tess-calfa-n"]["right"] == 530
    assert s["cell"]["paddle-calfa-tiny"]["right"] == 531
    assert s["cell"]["engines_agree"] == 531
    assert s["cell"]["agree_but_wrong"] == [[one["id"], "Ը", "2"]]
    assert s["cell"]["neither_right"] == [[one["id"], "Ը", "2", "2"]]
    assert s["cell_confusions"]["tess-calfa-n"] == [("Ը->2", 1), ("Մ->Ն", 1)]
    assert s["header"]["n"] == 1 and s["header"]["tess-calfa-n"]["right"] == 1
    assert s["title"] == {"n": 0, "pending": 2}
