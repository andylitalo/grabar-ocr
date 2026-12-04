"""The book-wide run's driver (dev/ocr_eval/bookwide.py) and what it needs from outputs.py,
on a temp layout and a folder standing in for the bucket."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dev.ocr_eval import bookwide, common, correct, outputs
from dev.ocr_eval.outputs import GCSBucket, LocalBucket, Outputs

RULED = [m + bookwide.RULES for m in bookwide.TRIO]


# ---------------------------------------------------------------------------- audit u


def test_audit_u_is_pinned_per_seed_stream_and_region():
    """The labeler's seed draws with the same formula: these values must never change."""
    r = "p520/5ca6df5c851878ef"
    assert bookwide.audit_u("seed-0", "consensus-audit", r) == 0.8100076494118424
    assert bookwide.audit_u("seed-0", "blank", r) == 0.3966849690500609
    assert bookwide.audit_u("seed-1", "consensus-audit", r) == 0.2636904904979438
    assert bookwide.audit_u("seed-0", "consensus-audit", "p453/0000000000000000") == 0.22838945256497922


def test_audit_u_is_uniform_enough():
    us = [bookwide.audit_u("s", "consensus-audit", f"p500/{i:016x}") for i in range(4000)]
    assert all(0 <= u < 1 for u in us)
    assert 0.08 < sum(u < 0.1 for u in us) / len(us) < 0.12


# ---------------------------------------------------------------------------- outputs.py


def test_page_rows_carry_extras_in_a_fixed_order_and_text_may_be_null():
    data = outputs.page_bytes("L", "e", {"v": 1}, 520, {"p520/b": None, "p520/a": "Ա"},
                              extras={"p520/a": {"z": 1, "b": [1, 2]}})
    assert data == outputs.page_bytes("L", "e", {"v": 1}, 520, {"p520/a": "Ա", "p520/b": None},
                                      extras={"p520/a": {"b": [1, 2], "z": 1}})
    head, rows = outputs.parse_rows(data)
    assert rows == {"p520/a": {"region": "p520/a", "text": "Ա", "b": [1, 2], "z": 1},
                    "p520/b": {"region": "p520/b", "text": None}}
    assert outputs.parse_page(data)[1] == {"p520/a": "Ա", "p520/b": None}
    assert data.decode().splitlines()[1] == '{"region": "p520/a", "text": "Ա", "b": [1, 2], "z": 1}'


@pytest.mark.parametrize("extras", [{"p520/a": {"text": "x"}}, {"p520/c": {"n": 1}}])
def test_extras_may_not_reuse_row_fields_or_name_other_lines(extras):
    with pytest.raises(ValueError):
        outputs.page_bytes("L", "e", {}, 520, {"p520/a": "Ա"}, extras=extras)


def test_publishing_to_gcs_from_a_worktree_is_refused(tmp_path):
    out = Outputs(GCSBucket("b", session=object()), tmp_path / "d", tmp_path / "c",
                  commit=lambda: ("c0ffee", False), worktree=lambda: True)
    with pytest.raises(RuntimeError, match="main checkout"):
        out.publish(layout="dry-run", engine="e", settings={}, page=520, lines={"p520/a": "x"})
    with pytest.raises(RuntimeError, match="main checkout"):
        out.push()


def test_this_worktree_is_seen_as_one_or_not_as_git_says():
    assert isinstance(outputs.in_worktree(), bool)


# ---------------------------------------------------------------------------- the run


@pytest.fixture
def book(tmp_path, monkeypatch, test_layout):
    """A two-page book (pages 600, 601), an outputs store in tmp dirs, a drop-cap list
    naming p600.002, and local predictions in ``tmp_path / "pred"``."""
    region = test_layout("p600.001", "p600.002", "p600.003", "p601.001", "p601.002")
    monkeypatch.setattr(common, "DROP_CAPS", tmp_path / "list.jsonl")
    (tmp_path / "list.jsonl").write_text(
        '{"format": "drop caps"}\n' + json.dumps({"region": region["p600.002"], "rule": "A"}) + "\n")
    out = Outputs(LocalBucket(tmp_path / "bucket"), tmp_path / "data", tmp_path / "cache",
                  commit=lambda: ("c0ffee", False), worktree=lambda: False)
    (tmp_path / "pred").mkdir()
    return region, out, tmp_path / "pred"


def write(pred: Path, stream: str, lines: dict, region: dict, settings: dict | None = None,
          **sections) -> None:
    rec = {"engine": stream, "settings": settings or {"drop_caps": common.drop_caps_settings()},
           "lines": {region[k]: v for k, v in lines.items()}}
    for name, section in sections.items():
        rec[name] = {region[k]: v for k, v in section.items()}
    (pred / f"{stream}.json").write_text(json.dumps(rec, ensure_ascii=False))


TEXT = {"p600.001": "Տէր ողորմեա", "p600.002": "Շաբաթ. տօն է", "p600.003": "Հարց դկ.",
        "p601.001": "Ալէլուիա", "p601.002": "Փառք Հօր"}


def publish_all(book, members: dict[str, dict] | None = None, **sections) -> None:
    region, out, pred = book
    for e in bookwide.ENGINES:
        write(pred, e, TEXT, region)
    for m in bookwide.TRIO:
        texts = (members or {}).get(m, TEXT)
        write(pred, m, texts, region, **sections.get(m, {}))
        write(pred, m + bookwide.RULES, texts, region, {"from": m, "rules": ["apostrophe-i"]},
              **sections.get(m, {}))
    for stream in (*bookwide.ENGINES, *bookwide.TRIO, *RULED):
        counts, problems = bookwide.publish(out, stream, pred, [600, 601])
        assert not problems and counts["published"] + counts["unchanged"] == 2


def rows(out, page: int) -> dict[str, dict]:
    return out.read_rows(out.current(bookwide.LAYOUT, bookwide.SIGNALS, page))[1]


def test_corrector_pages_carry_their_region_list_fallbacks_and_source(book):
    region, out, _ = book
    publish_all(book, **{bookwide.TRIO[0]: {
        "fallback": {"p600.002": {"reason": "too_far", "asked": 1}}}})
    head, lines = out.read(out.current(bookwide.LAYOUT, bookwide.TRIO[0], 600))
    order = [region[k] for k in ("p600.001", "p600.002", "p600.003")]
    assert head["regions_sha256"] == bookwide.regions_sha256(order)
    assert head["fallback"] == {region["p600.002"]: {"reason": "too_far", "asked": 1}}
    assert head["no_reading"] == {} and len(lines) == 3
    ruled = out.read(out.current(bookwide.LAYOUT, RULED[0], 600))[0]
    assert ruled["source"] == out.current(bookwide.LAYOUT, bookwide.TRIO[0], 600).path
    assert "regions_sha256" not in out.read(out.current(bookwide.LAYOUT, "tess-calfa-n", 600))[0]


def test_a_page_with_failures_or_missing_lines_is_held_back(book):
    region, out, pred = book
    lines = dict(TEXT)
    del lines["p601.002"]
    write(pred, "tess-calfa-n", lines, region, failures={"p600.001": "Timeout"})
    counts, problems = bookwide.publish(out, "tess-calfa-n", pred, [600, 601])
    assert not counts and len(problems) == 2
    assert "failed" in problems[0] and "1 of 2 lines" in problems[1]


def test_publishing_again_adds_nothing_and_a_change_supersedes(book):
    region, out, pred = book
    publish_all(book)
    counts, _ = bookwide.publish(out, "tess-calfa-n", pred, [600, 601])
    assert counts == {"unchanged": 2}
    write(pred, "tess-calfa-n", {**TEXT, "p601.001": "Ալելուիա"}, region)
    counts, _ = bookwide.publish(out, "tess-calfa-n", pred, [600, 601])
    assert counts == {"unchanged": 1, "published": 1}
    assert len(out.history(bookwide.LAYOUT, "tess-calfa-n", 601)) == 2


def test_confidence_records_are_published_with_their_fields_as_extras(book):
    region, out, pred = book
    (pred / "confidence").mkdir()
    recs = [{"region": region[k], "text": t, "chars": [[t[0], 0.9, None, 0.0]]} for k, t in TEXT.items()]
    (pred / "confidence" / "paddle-calfa-tiny.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in [{"settings": {"v": 1}}, *recs]) + "\n")
    counts, problems = bookwide.publish(out, "conf-paddle-calfa-tiny", pred, [600, 601])
    assert counts == {"published": 2} and not problems
    got = out.read_rows(out.current(bookwide.LAYOUT, "conf-paddle-calfa-tiny", 600))[1]
    assert got[region["p600.001"]]["chars"] == [["Տ", 0.9, None, 0.0]]


def test_signals_group_lines_and_draft_the_text(book):
    region, out, _ = book
    opus, gpt = dict(TEXT), dict(TEXT)
    opus["p601.001"] = "Ալելուիա"  # argon and GPT agree: two of three
    opus["p601.002"], gpt["p601.002"] = "Փառք Հաւր", "Փառք Հոր"  # all three differ
    publish_all(book, {bookwide.TRIO[1]: opus, bookwide.TRIO[2]: gpt},
                **{bookwide.TRIO[2]: {"fallback": {"p600.001": {"reason": "too_far", "asked": 1}}}})
    summary = bookwide.signals(out, [600, 601])
    r600, r601 = rows(out, 600), rows(out, 601)
    first = r600[region["p600.001"]]
    assert first["agree"] and first["group"] == "flagged"  # B5: a fallback is never consensus
    assert first["fallback"] == {RULED[2]: "fallback: too_far"}
    assert r600[region["p600.002"]]["group"] == "consensus" and r600[region["p600.002"]]["drop_cap"]
    assert r600[region["p600.003"]]["routes"] == {"hymn tone codes": "hymn tone code"}
    two = r601[region["p601.001"]]
    assert (two["text"], two["voters"], two["group"]) == ("Ալէլուիա", [RULED[0], RULED[2]], "flagged")
    assert two["distances"][f"{RULED[0]} {RULED[1]}"] == 1
    none = r601[region["p601.002"]]
    assert (none["text"], none["draft_from"], none["voters"]) == ("Փառք Հօր", RULED[0], [RULED[0]])
    assert summary["groups"] == {"consensus": 1, "flagged": 4}
    assert summary["pages"] == {"published": 2}
    assert bookwide.signals(out, [600, 601])["pages"] == {"unchanged": 2}


def test_signals_need_every_member_and_todays_drop_cap_list(book, tmp_path):
    region, out, pred = book
    for e in bookwide.ENGINES:
        write(pred, e, TEXT, region)
        bookwide.publish(out, e, pred, [600, 601])
    with pytest.raises(SystemExit, match="not published"):
        bookwide.signals(out, [600, 601])
    summary = bookwide.signals(out, [600, 601], partial=True)
    assert summary["groups"] == {"flagged": 5}
    publish_all(book)
    (tmp_path / "list.jsonl").write_text('{"format": "drop caps"}\n')  # the list changed
    with pytest.raises(SystemExit, match="other drop-cap settings"):
        bookwide.signals(out, [600, 601])


def test_freeze_pins_the_manifest_and_refuses_stale_signals(book):
    region, out, pred = book
    publish_all(book)
    with pytest.raises(SystemExit, match="no signals"):
        bookwide.freeze(out, [600, 601])
    bookwide.signals(out, [600, 601])
    write(pred, "tess-calfa-n", {**TEXT, "p600.001": "Տեր ողորմեա"}, region)
    bookwide.publish(out, "tess-calfa-n", pred, [600, 601])
    with pytest.raises(SystemExit, match="run `signals` again"):
        bookwide.freeze(out, [600, 601])
    bookwide.signals(out, [600, 601])
    rec = bookwide.freeze(out, [600, 601])
    assert rec["groups"] == {"consensus": 4, "flagged": 1} and rec["lines"] == 5
    assert rec["manifest"]["records"] == len(out.records())
    with pytest.raises(SystemExit, match="frozen"):
        bookwide.freeze(out, [600, 601])
    assert bookwide.check_freeze(out) == []
    write(pred, "tess-calfa-n", TEXT, region)  # later records don't touch the freeze
    bookwide.publish(out, "tess-calfa-n", pred, [600, 601])
    assert bookwide.check_freeze(out) == []
    text = out.manifest_path.read_text().splitlines(keepends=True)
    out.manifest_path.write_text("".join([text[0], *text[2:]]))  # a record removed
    assert bookwide.check_freeze(out)


def test_estimate_scales_the_measured_tokens_to_the_lines():
    rows = {r["member"]: r for r in bookwide.estimate(14_127, 183, margin=0.0)}
    argon = rows["corr-gemini-4-v4"]
    assert argon["thoughts"] == 512 * 183
    assert argon["cost"] == pytest.approx((3.69 * 4 + 0.20 * 20) * 14_127 / 8_556
                                          + 512 * 183 * 20 / 1e6)
    assert rows["corr-gpt-6.2-v4"]["thoughts"] == 0
    total = sum(r["cost"] for r in rows.values())
    assert 56 < total < 60  # the doc's ~$56, plus argon's thought tokens
    assert sum(r["with_margin"] for r in bookwide.estimate(14_127, 183, 0.15)) == pytest.approx(total * 1.15)


# ---------------------------------------------------------------------------- the runners' side


def test_the_book_set_reads_the_ceiling_crops_and_writes_scratch(monkeypatch):
    monkeypatch.setattr(common, "CROPS_DIR", common.CROPS_DIR)
    monkeypatch.setattr(common, "PREDICTIONS_DIR", common.PREDICTIONS_DIR)
    common.use_set(common.BOOK)
    assert common.CROPS_DIR == common.REPO_ROOT / "runs" / "ocr_eval" / "ceiling_crops"
    assert common.PREDICTIONS_DIR == common.REPO_ROOT / "runs" / "bookwide" / "predictions"
    assert common.PREDICTIONS_DIR == bookwide.PREDICTIONS_DIR


def test_correct_selects_every_book_page_for_the_book_set(test_layout):
    test_layout("p600.001", "p601.001", "p641.001")
    assert correct.select_pages(common.BOOK, None, False) == [600, 601]  # not the Paschal table
    assert correct.select_pages("ceiling", "601", False) == [601]
    with pytest.raises(SystemExit, match="not pages of the book"):
        correct.select_pages(common.BOOK, "641", False)
    assert correct.book_pages() == bookwide.book_pages()


def test_the_meter_counts_gemini_thought_tokens_within_out():
    meter = correct.Meter()
    meter.add({"in": 10, "out": 7, "thoughts": 5})
    meter.add({"in": 1, "out": 1})
    assert meter.tokens == {"in": 11, "out": 8, "thoughts": 5}


def test_call_gemini_bills_thoughts_as_output(monkeypatch):
    from types import SimpleNamespace

    from google import genai

    usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=20,
                            thoughts_token_count=300)
    resp = SimpleNamespace(text="1\tԱ", usage_metadata=usage, model_version="gemini-4-argon")

    class Client:
        def __init__(self, **_):
            self.models = SimpleNamespace(generate_content=lambda **_: resp)

    monkeypatch.setattr(genai, "Client", Client)
    _, u = correct.call_gemini("gemini-4-argon", "1\tԱ")
    assert (u["in"], u["out"], u["thoughts"]) == (100, 320, 300)
