"""The book-wide run's driver (dev/ocr_eval/bookwide.py) and what it needs from outputs.py,
on a temp layout and a folder standing in for the bucket."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dev.line_review import transcribe as tr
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
    (tmp_path / "private").mkdir()
    monkeypatch.setattr(tr, "PRIVATE_ROOT", tmp_path / "private")
    bookwide.make_seed(bookwide.seed_path())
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


def write_conf(pred: Path, engine: str, region: dict, settings: dict | None = None,
               texts: dict | None = None) -> None:
    recs = [{"region": region[k], "text": t, "chars": [[t[0], 0.9, None, 0.0]]}
            for k, t in (texts or TEXT).items()]
    head = {"settings": settings or {"drop_caps": common.drop_caps_settings()}}
    (pred / "confidence").mkdir(exist_ok=True)
    (pred / "confidence" / f"{engine}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in [head, *recs]) + "\n")


def publish_all(book, members: dict[str, dict] | None = None, text: dict | None = None,
                **sections) -> None:
    """Both engines, their confidence records and the trio with ``+rules``, all published,
    reading ``text`` (default ``TEXT``) unless ``members`` gives a member's own."""
    region, out, pred = book
    text = text or TEXT
    for e in bookwide.ENGINES:
        write(pred, e, text, region)
        write_conf(pred, e, region, texts=text)
    for m in bookwide.TRIO:
        texts = (members or {}).get(m, text)
        write(pred, m, texts, region, **sections.get(m, {}))
        write(pred, m + bookwide.RULES, texts, region, {"from": m, "rules": ["apostrophe-i"]},
              **sections.get(m, {}))
    for stream in (*bookwide.ENGINES, *bookwide.CONFIDENCE, *bookwide.TRIO, *RULED):
        counts, problems = bookwide.publish(out, stream, pred, [600, 601])
        assert not problems and counts["published"] + counts["unchanged"] == 2


def reread(book, texts: dict) -> None:
    """Tesseract read again, with its confidence records, and both published."""
    region, out, pred = book
    write(pred, "tess-calfa-n", texts, region)
    write_conf(pred, "tess-calfa-n", region, texts=texts)
    bookwide.publish(out, "tess-calfa-n", pred, [600, 601])
    bookwide.publish(out, "conf-tess-calfa-n", pred, [600, 601])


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


def test_pages_a_file_never_read_are_counted_apart(book):
    region, out, pred = book
    write(pred, "tess-calfa-n", {k: v for k, v in TEXT.items() if k.startswith("p600")}, region)
    counts, problems = bookwide.publish(out, "tess-calfa-n", pred, [600, 601])
    assert counts == {"published": 1, "unread": 1} and not problems


def test_a_rules_page_must_be_the_rule_applied_to_its_members_current_page(book):
    region, out, pred = book
    publish_all(book)
    m = bookwide.TRIO[0]
    write(pred, m, {**TEXT, "p601.001": "Ալելուիա"}, region)  # the member re-read; rules not run
    bookwide.publish(out, m, pred, [601])
    counts, problems = bookwide.publish(out, m + bookwide.RULES, pred, [600, 601])
    assert counts == {"unchanged": 1} and "run `rules --set book" in problems[0]
    assert "p601" in bookwide.provenance_problems(out, [600, 601])[0]  # the old +rules page
    with pytest.raises(SystemExit, match="made from"):
        bookwide.signals(out, partial=True)  # provenance is checked even in a dry run
    write(pred, m + bookwide.RULES, {**TEXT, "p601.001": "Ալելուիա"}, region, {"from": m})
    assert bookwide.publish(out, m + bookwide.RULES, pred, [601])[0] == {"published": 1}
    assert bookwide.provenance_problems(out, [600, 601]) == []


def test_a_rules_page_waits_for_its_members_queued_upload(book, tmp_path):
    region, _, pred = book

    class Down(LocalBucket):
        def create(self, path, data):
            raise ConnectionError("no network")

    out = Outputs(Down(tmp_path / "down"), tmp_path / "d2", tmp_path / "c2",
                  commit=lambda: ("c0ffee", False), worktree=lambda: False)
    m = bookwide.TRIO[0]
    write(pred, m, TEXT, region)
    write(pred, m + bookwide.RULES, TEXT, region, {"from": m})
    assert bookwide.publish(out, m, pred, [600])[0] == {"queued": 1}
    counts, problems = bookwide.publish(out, m + bookwide.RULES, pred, [600])
    assert not counts and "no page in the manifest" in problems[0]


def test_read_current_reads_the_newest_page_or_none(book):
    region, out, pred = book
    assert out.read_current(bookwide.LAYOUT, "tess-calfa-n", 600) is None
    publish_all(book)
    head, lines = out.read_current(bookwide.LAYOUT, "tess-calfa-n", 600)
    assert head["page"] == 600 and lines[region["p600.001"]] == TEXT["p600.001"]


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
    write_conf(pred, "paddle-calfa-tiny", region, {"v": 1})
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
    summary = bookwide.signals(out)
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
    assert bookwide.signals(out)["pages"] == {"unchanged": 2}


def test_a_line_a_member_gave_no_reading_is_never_consensus(book):
    region, out, _ = book
    gpt = {k: v for k, v in TEXT.items() if k != "p601.001"}
    publish_all(book, {bookwide.TRIO[2]: gpt}, **{bookwide.TRIO[2]: {
        "no_reading": {"p601.001": {"reason": "too_far", "text": "?"}}}})
    bookwide.signals(out)
    row = rows(out, 601)[region["p601.001"]]
    assert row["fallback"] == {RULED[2]: "no reading: too_far"}
    assert row["group"] == "flagged" and row["voters"] == [RULED[0], RULED[1]]


def test_signals_always_republish_the_whole_book(book):
    """Routing reads the whole book, so a page left out could keep a stale route: signals
    take no --pages. A changed input anywhere moves every page's inputs_sha256; a run on
    unchanged inputs adds nothing."""
    region, out, pred = book
    publish_all(book)
    bookwide.signals(out)
    reread(book, {**TEXT, "p600.001": "Տեր ողորմեա"})
    assert bookwide.signals(out)["pages"] == {"published": 2}
    assert bookwide.signals(out)["pages"] == {"unchanged": 2}
    assert bookwide.check(out) == []
    with pytest.raises(SystemExit):
        bookwide.main(["signals", "--pages", "600"])


def test_signals_need_every_member_and_todays_drop_cap_list(book, tmp_path):
    region, out, pred = book
    for e in bookwide.ENGINES:
        write(pred, e, TEXT, region)
        bookwide.publish(out, e, pred, [600, 601])
    with pytest.raises(SystemExit, match="not published"):
        bookwide.signals(out)
    summary = bookwide.signals(out, partial=True)
    assert summary["groups"] == {"flagged": 5}
    problems = bookwide.check(out)
    assert any("--partial" in x for x in problems)
    assert any("signals made without" in x for x in problems)
    assert any("no conf-tess-calfa-n" in x for x in problems)
    publish_all(book)
    (tmp_path / "list.jsonl").write_text('{"format": "drop caps"}\n')  # the list changed
    with pytest.raises(SystemExit, match="other drop-cap settings"):
        bookwide.signals(out)
    problems = bookwide.check(out)
    assert sum("other drop-cap settings" in x for x in problems) == 7  # engines, conf, trio


def test_freeze_pins_the_manifest_and_refuses_stale_signals(book):
    region, out, pred = book
    publish_all(book)
    with pytest.raises(SystemExit, match="no signals"):
        bookwide.freeze(out)
    bookwide.signals(out, partial=True)
    with pytest.raises(SystemExit, match="--partial"):
        bookwide.freeze(out)
    bookwide.signals(out)
    reread(book, {**TEXT, "p600.001": "Տեր ողորմեա"})
    with pytest.raises(SystemExit, match="run `signals` again"):
        bookwide.freeze(out)
    bookwide.signals(out)
    assert bookwide.check(out) == []
    rec = bookwide.freeze(out)
    assert rec["groups"] == {"consensus": 4, "flagged": 1} and rec["lines"] == 5
    assert rec["manifest"]["records"] == len(out.records())
    assert json.loads(bookwide.freeze_path(out).read_text()) == rec
    seed = json.loads(bookwide.seed_path().read_text())["seed"]
    assert rec["seed_sha256"] == bookwide.seed_sha256(seed) and seed not in json.dumps(rec)
    assert {p: f["path"] for p, f in rec["signals"]["files"].items()} == {
        str(p): out.current(bookwide.LAYOUT, bookwide.SIGNALS, p).path for p in (600, 601)}
    with pytest.raises(SystemExit, match="frozen"):
        bookwide.freeze(out)
    assert bookwide.check_freeze(out) == []
    reread(book, TEXT)  # later records don't touch the freeze
    assert bookwide.check_freeze(out) == []
    text = out.manifest_path.read_text().splitlines(keepends=True)
    out.manifest_path.write_text("".join([text[0], *text[2:]]))  # a record removed
    assert bookwide.check_freeze(out)


def test_the_seed_is_private_made_once_and_signals_carry_its_commitment(book, tmp_path, monkeypatch):
    region, out, _ = book
    with pytest.raises(SystemExit, match="is made"):
        bookwide.make_seed()
    assert bookwide.seed_path().stat().st_mode & 0o077 == 0
    with pytest.raises(SystemExit, match="public repo"):
        bookwide.make_seed(common.REPO_ROOT / "runs" / "seed.json")
    publish_all(book)
    elsewhere = tmp_path / "other" / "seed.json"
    with pytest.raises(SystemExit, match="no seed"):
        bookwide.signals(out, seed=elsewhere)
    bookwide.signals(out)
    head = out.read(out.current(bookwide.LAYOUT, bookwide.SIGNALS, 600))[0]
    assert head["seed_sha256"] == bookwide.seed_sha256(bookwide.load_seed()["seed"])
    rec = bookwide.make_seed(elsewhere)  # a new seed: the signals must be made again
    assert "seed" not in rec and len(rec["seed_sha256"]) == 64
    assert any("another audit seed" in x for x in bookwide.check(out, seed=elsewhere))
    with pytest.raises(SystemExit, match="another audit seed"):
        bookwide.freeze(out, seed=elsewhere)
    assert bookwide.signals(out, seed=elsewhere)["pages"] == {"published": 2}
    assert bookwide.check(out, seed=elsewhere) == []
    assert bookwide.freeze(out, seed=elsewhere)["seed_sha256"] == rec["seed_sha256"]
    monkeypatch.setattr(tr, "PRIVATE_ROOT", tmp_path / "missing")
    with pytest.raises(FileNotFoundError, match="no private checkout"):
        bookwide.seed_path()


def test_a_smoke_runs_check_accepts_partial_signals_on_its_pages(book):
    region, out, pred = book
    publish_all(book)
    bookwide.signals(out, partial=True)
    assert any("--partial" in x for x in bookwide.check(out))
    assert bookwide.check(out, [600]) == []


def test_confidence_pages_must_read_as_their_engine_does(book):
    region, out, pred = book
    publish_all(book)
    bookwide.signals(out)
    write(pred, "paddle-calfa-tiny", {**TEXT, "p601.001": "Ալելուիա"}, region)  # re-read
    bookwide.publish(out, "paddle-calfa-tiny", pred, [601])
    bookwide.signals(out)
    problems = bookwide.check(out)
    assert problems == ["p601: conf-paddle-calfa-tiny reads 1 lines otherwise than "
                        "paddle-calfa-tiny's current page; read it again"]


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
    assert correct.select_pages(common.BOOK, "601", False) == [601]
    with pytest.raises(SystemExit, match="not pages of the book"):
        correct.select_pages(common.BOOK, "641", False)
    with pytest.raises(SystemExit, match="--set book only"):  # never the ceiling file
        correct.select_pages("ceiling", "all", False)
    with pytest.raises(SystemExit, match="--all is for the ceiling sample"):
        correct.select_pages(common.BOOK, None, True)


def test_book_runs_are_logged_apart_and_left_out_of_the_ceiling_cost(tmp_path, monkeypatch):
    (tmp_path / "reports").mkdir()
    monkeypatch.setattr(common, "REPO_ROOT", tmp_path)
    meter = correct.Meter()
    meter.add({"in": 1, "out": 2, "thoughts": 1})
    correct._log_usage("corr-a", {}, False, meter, set_name=common.BOOK)
    correct._log_usage("corr-a", {}, False, meter)
    runs = json.loads((tmp_path / "reports" / "phase11_correction_usage.json").read_text())
    assert [r["set"] for r in runs] == ["book", "ceiling"] and runs[0]["thoughts"] == 1


def test_confidence_with_drop_caps_reads_the_scaled_crops(tmp_path, monkeypatch, test_layout):
    from PIL import Image

    from dev.ocr_eval import confidence

    region = test_layout("p500.001", "p500.002")
    monkeypatch.setattr(common, "CROPS_DIR", tmp_path / "crops")
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path / "pred")
    monkeypatch.setattr(common, "DROP_CAPS", tmp_path / "list.jsonl")
    (tmp_path / "list.jsonl").write_text(
        '{"format": "drop caps"}\n' + json.dumps({"region": region["p500.001"], "rule": "A"}) + "\n")
    for r in region.values():
        common.crop_path(r).parent.mkdir(parents=True, exist_ok=True)
        Image.new("L", (4, 2), 255).save(common.crop_path(r))
    Image.new("L", (3, 2), 255).save(common.crop_path(region["p500.001"], "scaled"))
    confidence.run("eng", {"v": 1}, lambda png: {"text": png.name}, drop_caps=True)
    header, records = confidence.load("eng")
    assert records[region["p500.001"]]["text"].endswith(".scaled.png")
    assert not records[region["p500.002"]]["text"].endswith(".scaled.png")
    assert header["settings"] == {"v": 1, "drop_caps": common.drop_caps_settings()}


def test_the_command_line(book, monkeypatch, tmp_path, capsys):
    region, _, pred = book
    monkeypatch.setenv("OCR_OUTPUTS_BUCKET", (tmp_path / "bucket").as_uri())
    monkeypatch.setenv("OCR_OUTPUTS_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OCR_OUTPUTS_CACHE", str(tmp_path / "cache"))
    with pytest.raises(SystemExit) as e:
        bookwide.main(["check"])
    assert e.value.code == 1 and "no signals" in capsys.readouterr().out
    publish_all(book)  # publishes through its own store on the same dirs
    for stream in bookwide.STREAMS:
        with pytest.raises(SystemExit) as e:
            bookwide.main(["publish", "--from", str(pred), stream])
        assert e.value.code == 0
    bookwide.main(["signals"])
    with pytest.raises(SystemExit) as e:
        bookwide.main(["check"])
    assert e.value.code == 0
    with pytest.raises(SystemExit):
        bookwide.main(["freeze", "--pages", "600"])  # the whole book only
    bookwide.main(["freeze"])
    capsys.readouterr()
    bookwide.main(["status"])
    got = capsys.readouterr().out
    assert "signals-trio                 2/2 pages" in got and "cycle1 frozen, manifest intact" in got
    bookwide.main(["estimate", "--pages", "600"])
    assert "3 lines" in capsys.readouterr().out
    elsewhere = book[1].manifest_path.parent / "other-seed.json"
    bookwide.main(["seed", "--seed", str(elsewhere)])
    got = capsys.readouterr().out
    seed = json.loads(elsewhere.read_text())["seed"]
    assert "seed_sha256" in got and seed not in got
    with pytest.raises(SystemExit):
        bookwide.main(["freeze", "--cycle", "cycle2"])  # one cycle so far


def test_a_signals_run_stopped_part_way_is_caught_by_check(book, monkeypatch):
    """p601's routing reads p600 (near duplicates are book-wide): after the inputs change, a
    run stopped once p600 is out leaves p601 from the old run, with its sources unchanged."""
    region, out, pred = book
    near = {**TEXT, "p600.001": "Փառք Հօր եւ Որդւոյ", "p600.003": "Փառք Հօր եւ Որդւոյ",
            "p601.002": "Փառք Հօր եւ Որդոյ"}
    publish_all(book, text=near)
    bookwide.signals(out)
    assert bookwide.check(out) == []
    publish_all(book, text={**near, "p600.001": "Տէր ողորմեա"})
    publish = out.publish

    def stop_after_one(**kw):
        if kw["engine"] == bookwide.SIGNALS and kw["page"] == 601:
            raise KeyboardInterrupt
        return publish(**kw)

    monkeypatch.setattr(out, "publish", stop_after_one)
    with pytest.raises(KeyboardInterrupt):
        bookwide.signals(out)
    monkeypatch.setattr(out, "publish", publish)
    problems = bookwide.check(out)
    assert any("weren't made in one run" in p for p in problems), problems
    assert not any(p.startswith("p601: signals read") for p in problems)  # sources look current
    with pytest.raises(SystemExit):
        bookwide.freeze(out)
    bookwide.signals(out)  # the whole run again
    assert bookwide.check(out) == []
    heads = {out.read(out.current(bookwide.LAYOUT, bookwide.SIGNALS, p))[0]["inputs_sha256"]
             for p in (600, 601)}
    assert len(heads) == 1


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
