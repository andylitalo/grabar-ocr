"""The Ճաշոց's seed bundle (docs/backlog/second_book.md, step 4): its groups by one Gemini
reading and the raw engines (``dev.ocr_eval.gemini_engine``), the v4 bundle
``labeler_app/seed/build.py`` writes for it, its load beside the Տօնացոյց with its own
audit share, gold and practice pages, and the page-by-page check
(``labeler_app/seed/check_loaded.py``). Synthetic Ճաշոց pages only: no real line of the
book is in this public repo. And the Տօնացոյց's bundle, byte for byte as before."""

from __future__ import annotations

import hashlib
import json
import struct
import zlib
from pathlib import Path

import pytest
from grabar_shared import ids
from grabar_shared import practice as shared_practice
from labeler_fixtures import region
from psycopg.rows import dict_row

from dev.line_review import layout
from dev.ocr_eval import audit_plan, gemini_engine
from dev.ocr_eval import capitals as capital_check
from labeler import claims, cli
from labeler.bundle import read_page
from labeler_app.seed import build, check_loaded

CH = "chashots"
REPO = Path(__file__).resolve().parents[2]
CEILING = REPO / "data" / "ocr_predictions" / "ceiling"
TRIO = {
    "argon": "corr-gemini-4-v4+rules",
    "opus": "corr-opus-5.5-v4-all+rules",
    "gpt": "corr-gpt-6.2-v4+rules",
}
# the Տօնացոյց's bundle of the ceiling pages (dev groups, the raw engines, its capitals),
# as main wrote it before the Ճաշոց's writer (bb31946): every file's name and bytes
TONATSOYTS_SHA256 = "8e532fe1eb60bcbd044d7c67c2ee9335bf52b5588c288f448ea03a335753e00a"
RULED = gemini_engine.RULED
TESS, PADDLE = gemini_engine.ENGINES


@pytest.fixture
def dev(monkeypatch) -> None:
    monkeypatch.setenv("LABELER_AUTH", "dev")


def _tree_sha256(folder: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(folder.iterdir()):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def test_the_tonatsoyts_bundle_is_byte_for_byte_as_before(dev, tmp_path: Path) -> None:
    trio = {e: build.load_readings(CEILING / f"{f}.json") for e, f in TRIO.items()}
    raw = {e: build.load_readings(p) for e, p in build.RAW.items()}
    pages = sorted({layout.page_of(r) for rs in trio.values() for r in rs})
    caps = build.load_capitals(capital_check.OUT)
    build.write_bundle(tmp_path / "b", pages, trio, build.dev_groups(trio), raw=raw, capitals=caps)
    assert _tree_sha256(tmp_path / "b") == TONATSOYTS_SHA256
    header = json.loads((tmp_path / "b" / "page_520.jsonl").read_text().splitlines()[0])
    assert header["version"] == 3 and "book" not in header


# --- a synthetic Ճաշոց: two pages, a blank one, and its predictions ----------------------

# (Gemini +rules, tess, paddle) per line; None: the engine has no line there
# made-up texts: no line of the book is written here
P1 = [
    ("Աբ գդ", "Աբ գդ", "Աւ գդ"),  # Gemini = tess: consensus
    ("՚ի եզ", "ի եզ", "ի եզ"),  # equal with the ՚ի rule: consensus
    ("Էը թժ", "Էը թծ", "Էր թժ"),  # agrees with neither: flagged
    ("իլ խծ", "իլ խծ", "իլ խծ"),  # a fallback answer: flagged
    (None, None, None),  # no engine read it (its box changed): flagged, typed blank
]
P2 = [("Կհ ձղ", "Կհ ձղ", "Կհ ձղ"), ("ճմ յն", "ճմ յն", "ճմ յն")]


def _line(page: int, n: int) -> dict:
    y = 10 * n
    return {
        "id": f"p{page}.{n:03d}", "order": n, "region": region(page, n),
        "boundary": [[0.0, y], [50.0, y], [50.0, y + 8.0], [0.0, y + 8.0]],
        "bbox": [0.0, float(y), 50.0, y + 8.0],
    }


def _png(path: Path, w: int, h: int) -> None:
    """A tiny valid PNG of ``w`` × ``h`` (one grey row repeated)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    raw = b"".join(b"\x00" + b"\x80" * w for _ in range(h))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


@pytest.fixture
def chashots(tmp_path: Path, monkeypatch) -> dict:
    """A data root with the layout of pages 101 (5 lines), 102 (blank) and 520 (2 lines),
    its predictions, groups file and page images; ``layout`` points at it."""
    root = tmp_path / "grabar-chashots"
    lay = root / "data" / "verified_lines"
    lay.mkdir(parents=True)
    preds = root / "runs" / "bookwide" / "predictions"
    preds.mkdir(parents=True)
    pages = {101: P1, 102: [], 520: P2}
    texts: dict[str, dict[str, str]] = {RULED: {}, TESS: {}, PADDLE: {}}
    for page, rows in pages.items():
        lines = [_line(page, n) for n in range(1, len(rows) + 1)]
        (lay / f"page_{page}.json").write_text(json.dumps({
            "page": page, "render": {"width": 40, "height": 60},
            "page_number": {"value": str(page - 6)}, "section_titles": [], "lines": lines,
        }))
        for ln, row in zip(lines, rows):
            for name, text in zip((RULED, TESS, PADDLE), row):
                if text is not None:
                    texts[name][ln["region"]] = text
        _png(root / "images" / CH / f"page_{page}" / "render.png", 40, 60)
    fallback = {region(101, 4): {"reason": "too_far", "asked": 1}}
    for name, lines in texts.items():
        rec = {"engine": name, "lines": lines} | ({"fallback": fallback} if name == RULED else {})
        (preds / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False))
    monkeypatch.setattr(layout, "LAYOUT_ID", "chashots-2026")
    monkeypatch.setattr(layout, "REPO_ROOT", root)
    header, records = gemini_engine.derive(sorted(pages), preds, layout_dir=lay)
    groups = root / "data" / "freezes" / "chashots-2026-cycle1.jsonl"
    groups.parent.mkdir(parents=True)
    groups.write_text(gemini_engine.dumps(header, records))
    shas = {n: hashlib.sha256((preds / f"{n}.json").read_bytes()).hexdigest() for n in texts}
    return {"root": root, "layout": lay, "preds": preds, "groups": groups, "shas": shas,
            "images": root / "images", "header": header}


def _bundle(ch: dict, out: Path, seed: str = "dev") -> dict:
    readings = {"carbon": build.load_readings(ch["preds"] / f"{RULED}.json")}
    raw = {e: build.load_readings(ch["preds"] / f"{e}.json") for e in (TESS, PADDLE)}
    groups = build.gemini_groups(ch["groups"], seed, ch["shas"])
    return build.write_bundle(out, [101, 102, 520], readings, groups, ch["layout"], raw,
                              book=CH)


def test_the_groups_rule(chashots) -> None:
    h = chashots["header"]
    assert (h["rule"], h["corrector"], h["layout"]) == ("gemini-engine", RULED, "chashots-2026")
    assert (h["pages"], h["lines"], h["groups"], h["unread"], h["fallback"]) == (
        2, 7, {"consensus": 4, "flagged": 3}, 1, 1)
    _, of = gemini_engine.read(chashots["groups"])
    assert [of[101][region(101, n)] for n in range(1, 6)] == [
        "consensus", "consensus", "flagged", "flagged", "flagged"]
    assert gemini_engine.check(chashots["groups"], chashots["preds"], chashots["layout"]) == []


def test_the_chashots_bundle_is_v4(chashots, tmp_path: Path) -> None:
    counts = _bundle(chashots, tmp_path / "b")
    assert (counts["pages"], counts["empty"], counts["lines"], counts["prefilled"],
            counts["consensus"]) == (2, 1, 7, 6, 4)
    header, lines = read_page(tmp_path / "b" / "page_101.jsonl")  # the reader takes it
    assert (header["version"], header["book"], header["layout"]) == (4, CH, "chashots-2026")
    assert header["image"] == "chashots/page_101/render.png" and header["page_number"] == "95"
    assert header["engines"] == ["carbon"] and header["raw"] == [TESS, PADDLE]
    g = header["groups"]
    assert (g["from"], g["file"], g["seed_sha256"]) == (
        "gemini-engine", "data/freezes/chashots-2026-cycle1.jsonl", "dev")
    assert g["sha256"] == hashlib.sha256(chashots["groups"].read_bytes()).hexdigest()
    assert [ln["line_id"] for ln in lines] == [f"ch:p101.{n:03d}" for n in range(1, 6)]
    assert all(ln["region"] == ids.in_book(region(101, n), CH) for n, ln in enumerate(lines, 1))
    unread = lines[4]  # typed blank: no prefill, no reading
    assert (unread["prefill"], unread["group"]) == (None, "flagged")
    assert set(unread["readings"].values()) == {None}
    assert lines[1]["prefill"] == "՚ի եզ" and lines[1]["group"] == "consensus"
    assert all("capital" not in ln for ln in lines)


def test_the_writer_refuses_what_doesnt_fit(chashots, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="other predictions files"):
        build.gemini_groups(chashots["groups"], "dev", {**chashots["shas"], TESS: "0" * 64})
    with pytest.raises(SystemExit, match="inside the public grabar-ocr checkout"):
        _bundle(chashots, REPO / "runs" / "never-written")
    assert not (REPO / "runs" / "never-written").exists()


def test_load_beside_the_tonatsoyts_and_check_page_by_page(
    chashots, tmp_path: Path, pool, dev
) -> None:
    _bundle(chashots, tmp_path / "b")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({
        **json.loads((REPO / "data" / "audit" / "review-2026-cycle1.json").read_text()),
        "layout": "chashots-2026",
    }))
    with pool.connection() as c:
        c.execute("UPDATE config SET value = '0.2' WHERE key = 'audit_share'")  # the Տօնացոյց's round 2
        with pytest.raises(cli.SeedError, match="audit_share 0.2"):  # a Տօնացոյց plan's round 1
            cli.record_plan(c, REPO / "data" / "audit" / "review-2026-cycle1.json")
        assert cli.load(c, tmp_path / "b", cli.Seed.dev(), plan=plan, book=CH) == {
            "added": 2, "unchanged": 0}
        # the Ճաշոց's round starts at its own plan's round 1, apart from the Տօնացոյց's
        assert claims.audit_share(c, CH) == 0.1 and claims.audit_share(c) == 0.2
        assert cli.load(c, tmp_path / "b", cli.Seed.dev(), plan=plan, book=CH) == {
            "added": 0, "unchanged": 2}
    with pool.connection() as c:
        c.row_factory = dict_row
        counts, out = check_loaded.check(c, chashots["groups"], chashots["images"], CH,
                                         chashots["preds"], chashots["layout"])
        assert out == [] and counts == {"pages": 2, "lines": 7, "loaded_lines": 7, "mismatches": 0}
        # a changed line, a missing image and a page the layout doesn't have are reported
        c.execute("UPDATE region SET grp = 'consensus' WHERE region = %s",
                  (ids.in_book(region(101, 3), CH),))
        (chashots["images"] / CH / "page_520" / "render.png").unlink()
        counts, out = check_loaded.check(c, chashots["groups"], chashots["images"], CH,
                                         chashots["preds"], chashots["layout"])
        assert len(out) == 2 and "group consensus, not flagged" in out[0]
        assert "no image" in out[1]


def test_gold_leaves_out_the_practice_pages_whose_keys_take_them(chashots, tmp_path: Path, pool, dev) -> None:
    _bundle(chashots, tmp_path / "b")
    private = tmp_path / "private"
    # p101.004: no test or doc names its ch: id, so it isn't kept out as published
    for task, page, n in (("ceiling", 101, 4), ("ceiling", 520, 1), ("practice", 520, 2)):
        (private / task).mkdir(parents=True, exist_ok=True)
        f = private / task / f"page_{page}.json"
        recs = json.loads(f.read_text()) if f.exists() else {}
        recs[region(page, n)] = {"text": "Կհ ձղ", "status": "done", "prefill": None,
                                 "typed_as": f"p{page}.{n:03d}"}
        f.write_text(json.dumps(recs, ensure_ascii=False))
    with pool.connection() as c:
        cli.load(c, tmp_path / "b", cli.Seed.dev(), book=CH)
        counts = cli.load_gold(c, private, REPO, tasks=("ceiling",), book=CH)
        assert (counts["added"], counts["practice"]) == (1, 1)
        assert [r["region"] for r in c.execute("SELECT region FROM gold")] == [
            ids.in_book(region(101, 4), CH)]
        # the page's key: the pilot's typed line (copied in, as the maintainer did) and the
        # rest typed blank, every line verified; the pilot's line isn't gold, so it is keyed
        key = json.loads((private / "practice" / "page_520.json").read_text())
        key |= {region(520, 1): json.loads((private / "ceiling" / "page_520.json").read_text())[
            region(520, 1)]}
        (private / "practice" / "page_520.json").write_text(json.dumps(key, ensure_ascii=False))
        rows = [shared_practice.header(520)] + [
            {"region": r, "key_sha256": shared_practice.key_version(rec["text"]),
             "verdict": "agree", "note": "", "at": "2026-12-23T00:00:00+00:00"}
            for r, rec in key.items()
        ]
        (private / "practice" / "verify_520.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        assert cli.load_practice(c, private, [520], book=CH) == {
            "pages": 1, "keys": 2, "left_out": 0}


def test_the_plan_is_the_books_own_by_default(tmp_path: Path) -> None:
    root = cli.plan_default("chashots")
    assert root == (REPO / "../grabar-chashots").resolve() / "data" / "audit" / "chashots-2026-cycle1.json"
    assert cli.plan_default("tonatsoyts").resolve() == cli.PLAN.resolve()
    # the container has no registry: the Տօնացոյց's plan, and another book's must be named
    assert cli.plan_default("tonatsoyts", tmp_path) == cli.PLAN
    assert cli.plan_default("chashots", tmp_path) is None
    assert audit_plan.PLAN.name == f"{layout.LAYOUT_ID}-cycle1.json"


def test_stage0_reads_a_v4_bundle(chashots, tmp_path: Path) -> None:
    _bundle(chashots, tmp_path / "b")
    refs = {"p101.001": "Աբ գդ", "p101.003": "Էը թժ", "p520.002": "ճմ յն:"}
    est, missing = audit_plan.stage0(tmp_path / "b", refs)
    assert missing == 0
    assert (est["consensus"].wrong, est["consensus"].typed) == (1, 2)
    assert (est["flagged"].wrong, est["flagged"].typed) == (0, 1)
