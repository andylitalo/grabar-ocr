"""The Ճաշոց's seed bundle (docs/backlog/second_book.md, step 4): its groups by one Gemini
reading and the raw engines (``dev.ocr_eval.gemini_engine``), the v4 bundle
``labeler_app/seed/build.py`` writes for it, its load beside the Տօնացոյց with its own
audit share, gold and practice pages, and the page-by-page check
(``labeler_app/seed/check_loaded.py``). Synthetic Ճաշոց pages only: no real line of the
book is in this public repo. And the Տօնացոյց's bundle, byte for byte as before."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import zlib
from pathlib import Path

import pytest
from grabar_shared import audit, ids
from grabar_shared import practice as shared_practice
from labeler_fixtures import region
from psycopg.rows import dict_row

from dev.line_review import layout
from dev.ocr_eval import audit_plan, gemini_engine, outputs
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
# and the book-wide run's 183 pages in the frozen groups, as main's writer (bb31946)
# builds it from the local copies of the run (runs/, gitignored; the test skips without
# them; GRABAR_TEST_RUNS names another checkout's runs/). A code-regression pin, not the
# deployed file: runs/labeler_seed/cycle1 (built 2026-12-04, before #109) names opus,
# not argon, as the prefill engine of 3 flagged lines (p478.046, p478.092, p533.012),
# fold-equal, and is kept, since load and refold check the live database against it
FROZEN_SHA256 = "3ab8755a4993561f5730f50ca8235c602be56486659a3305d50d2985f6020d1d"
RUNS = Path(os.environ.get("GRABAR_TEST_RUNS", REPO / "runs"))
BOOKWIDE = {
    "argon": "corr-gemini-4-v4+rules",
    "opus": "corr-opus-5.5-v4-all+rules",
    "gpt": "corr-gpt-6.2-v4+rules",
}
CORRECTOR = gemini_engine.CORRECTOR
NAME = gemini_engine.NAME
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


class _NoDownload:
    """The outputs bucket's name, refusing any read: the test reads the local copies."""

    url = f"gs://{outputs.BUCKET}"

    def get(self, path: str) -> bytes:
        raise AssertionError(f"the test would download {path}")


def test_the_tonatsoyts_live_bundle_is_byte_for_byte_as_before(tmp_path: Path) -> None:
    preds = RUNS / "bookwide" / "predictions"
    files = [preds / f"{f}.json" for f in BOOKWIDE.values()] + [
        preds / f"{e}.json" for e in build.RAW]
    if not all(f.is_file() for f in files) or not (RUNS / "ocr_outputs").is_dir():
        pytest.skip(f"no local copy of the book-wide run under {RUNS}")
    out = outputs.Outputs(_NoDownload(), cache_dir=RUNS / "ocr_outputs")
    trio = {e: build.load_readings(preds / f"{f}.json") for e, f in BOOKWIDE.items()}
    raw = {e: build.load_readings(preds / f"{e}.json") for e in build.RAW}
    pages = sorted({layout.page_of(r) for rs in trio.values() for r in rs} & set(layout.pages()))
    caps = build.load_capitals(capital_check.OUT)
    counts = build.write_bundle(tmp_path / "b", pages, trio, build.frozen_groups(out), raw=raw,
                                capitals=caps)
    assert (counts["pages"], counts["lines"]) == (183, 14127)
    assert _tree_sha256(tmp_path / "b") == FROZEN_SHA256


# --- a synthetic Ճաշոց: two pages, a blank one, and its predictions ----------------------

# (Gemini, as its raw file has it, tess, paddle) per line; None: the engine has no line
# there. Made-up texts: no line of the book is written here
P1 = [
    ("Աբ գդ", "Աբ գդ", "Աւ գդ"),  # Gemini = tess: consensus
    ("ի եզ", "՚ի եզ", "ի եզ"),  # equal with the ՚ի rule (the prefill has it): consensus
    ("Էը թժ", "Էը թծ", "Էր թժ"),  # agrees with neither: flagged
    ("իլ խծ", "իլ խծ", "իլ խծ"),  # a fallback answer: flagged
    (None, None, None),  # no engine read it (its box changed): flagged, typed blank
    ("Մշ չպ", None, None),  # Gemini read it, no engine did: flagged, not unread
]
P2 = [
    # the abbreviation mark: Gemini's " is tess's ՛՛, consensus only by the rule
    ('Կհ" ձղ', "Կհ՛՛ ձղ", "Կհ՛ ձղ"),
    ("ճմ՛՛ յն", "ճմ յն", 'ճմ" յն'),  # and Paddle's " is Gemini's ՛՛ (engines_ruled)
]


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
    """A data root with the layout of pages 101 (6 lines), 102 (blank) and 520 (2 lines),
    its predictions, groups file, page renders and their images; ``layout`` points at
    it."""
    root = tmp_path / "grabar-chashots"
    lay = root / "data" / "verified_lines"
    lay.mkdir(parents=True)
    preds = root / "runs" / "bookwide" / "predictions"
    preds.mkdir(parents=True)
    pages = {101: P1, 102: [], 520: P2}
    texts: dict[str, dict[str, str]] = {CORRECTOR: {}, TESS: {}, PADDLE: {}}
    for page, rows in pages.items():
        lines = [_line(page, n) for n in range(1, len(rows) + 1)]
        titles = ["Ա. Կիրակէ"] if page == 520 else []
        (lay / f"page_{page}.json").write_text(json.dumps({
            "page": page, "render": {"width": 40, "height": 60},
            "page_number": {"value": str(page - 6)}, "section_titles": titles, "lines": lines,
        }, ensure_ascii=False))
        for ln, row in zip(lines, rows):
            for name, text in zip((CORRECTOR, TESS, PADDLE), row):
                if text is not None:
                    texts[name][ln["region"]] = text
        _png(root / "renders" / f"page_{page}" / "render.png", 40, 60)
        image = root / "images" / CH / f"page_{page}" / "render.png"
        image.parent.mkdir(parents=True)
        image.write_bytes((root / "renders" / f"page_{page}" / "render.png").read_bytes())
    fallback = {region(101, 4): {"reason": "too_far", "asked": 1}}
    for name, lines in texts.items():
        rec = {"engine": name, "lines": lines} | ({"fallback": fallback} if name == CORRECTOR else {})
        (preds / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False))
    monkeypatch.setattr(layout, "LAYOUT_ID", "chashots-2026")
    monkeypatch.setattr(layout, "REPO_ROOT", root)
    header, records = gemini_engine.derive(sorted(pages), preds, layout_dir=lay)
    groups = root / "data" / "freezes" / "chashots-2026-cycle1.jsonl"
    groups.parent.mkdir(parents=True)
    groups.write_text(gemini_engine.dumps(header, records))
    return {"root": root, "layout": lay, "preds": preds, "groups": groups,
            "images": root / "images", "renders": root / "renders", "header": header}


def _inputs(ch: dict, seed: str = "dev", **files: Path) -> tuple:
    """``build.gemini_inputs`` on the fixture's files, ``files`` replacing some by name."""
    paths = {n: ch["preds"] / f"{n}.json" for n in (CORRECTOR, TESS, PADDLE)} | files
    return build.gemini_inputs(ch["groups"], seed, {NAME: paths[CORRECTOR]},
                               {e: paths[e] for e in (TESS, PADDLE)})


def _bundle(ch: dict, out: Path, seed: str = "dev") -> dict:
    readings, raw, groups = _inputs(ch, seed)
    return build.write_bundle(out, [101, 102, 520], readings, groups, ch["layout"], raw,
                              book=CH)


def test_the_groups_rule(chashots) -> None:
    h = chashots["header"]
    assert (h["rule"], h["corrector"], h["rules"], h["layout"]) == (
        "gemini-engine", CORRECTOR, ["apostrophe-i", "abbreviation-mark"], "chashots-2026")
    # the raw files are pinned: no derived file, no time stamp
    assert h["inputs"] == {n: hashlib.sha256((chashots["preds"] / f"{n}.json").read_bytes())
                           .hexdigest() for n in (CORRECTOR, TESS, PADDLE)}
    assert (h["pages"], h["lines"], h["groups"], h["unread"], h["fallback"]) == (
        2, 8, {"consensus": 4, "flagged": 4}, 1, 1)
    _, of = gemini_engine.read(chashots["groups"])
    assert [of[101][region(101, n)] for n in range(1, 7)] == [
        "consensus", "consensus", "flagged", "flagged", "flagged", "flagged"]
    assert gemini_engine.check(chashots["groups"], chashots["preds"], chashots["layout"]) == []


def test_the_abbreviation_mark_is_read_as_the_book_prints_it(chashots, monkeypatch) -> None:
    """The Ճաշոց's abbreviation mark, read " by Gemini and Paddle, is ՛՛ (maintainer,
    2026-12-23): in the prefill and the engines' readings, and in the groups' comparison.
    Both p520 lines are consensus by the rule alone: without it they are flagged."""
    assert gemini_engine.abbreviation_mark('Աբ" գ""') == "Աբ՛՛ գ՛՛՛՛"
    r1, r2 = region(520, 1), region(520, 2)
    _, of = gemini_engine.read(chashots["groups"])
    assert (of[520][r1], of[520][r2]) == ("consensus", "consensus")
    readings, raw, _ = _inputs(chashots)
    assert (readings[NAME][r1], readings[NAME][r2]) == ("Կհ՛՛ ձղ", "ճմ՛՛ յն")
    assert (raw[TESS][r1], raw[PADDLE][r1]) == ("Կհ՛՛ ձղ", "Կհ՛ ձղ")
    assert raw[PADDLE][r2] == "ճմ՛՛ յն"
    _, lines = read_page(_bundle_dir(chashots) / "page_520.jsonl")
    assert [ln["prefill"] for ln in lines] == ["Կհ՛՛ ձղ", "ճմ՛՛ յն"]
    monkeypatch.setattr(gemini_engine, "abbreviation_mark", lambda text: text)
    _, records = gemini_engine.derive([520], chashots["preds"], layout_dir=chashots["layout"])
    (rec,) = [r for r in records if r["page"] == 520]
    assert (rec["consensus"], sorted(rec["flagged"])) == ([], sorted([r1, r2]))


def _bundle_dir(ch: dict) -> Path:
    _bundle(ch, ch["root"] / "b")
    return ch["root"] / "b"


def test_the_groups_file_is_written_whole(chashots, monkeypatch) -> None:
    out = chashots["groups"].with_name("again.jsonl")
    monkeypatch.setattr(layout, "pages", lambda layout_dir=None: [101, 102, 520])
    monkeypatch.setattr(layout, "page_record",
                        lambda p, d=None, _r=layout.page_record: _r(p, chashots["layout"]))
    gemini_engine.main(["write", "--out", str(out), "--predictions", str(chashots["preds"])])
    assert out.read_bytes() == chashots["groups"].read_bytes()
    assert not out.with_name(out.name + ".tmp").exists()
    with pytest.raises(SystemExit, match="exists"):
        gemini_engine.main(["write", "--out", str(out), "--predictions", str(chashots["preds"])])


def test_the_chashots_bundle_is_v4(chashots, tmp_path: Path) -> None:
    counts = _bundle(chashots, chashots["root"] / "b")
    assert (counts["pages"], counts["empty"], counts["lines"], counts["prefilled"],
            counts["consensus"]) == (2, 1, 8, 7, 4)
    header, lines = read_page(chashots["root"] / "b" / "page_101.jsonl")  # the reader takes it
    assert (header["version"], header["book"], header["layout"]) == (4, CH, "chashots-2026")
    assert header["image"] == "chashots/page_101/render.png" and header["page_number"] == "95"
    assert header["engines"] == [NAME] and header["raw"] == [TESS, PADDLE]
    g = header["groups"]
    assert (g["from"], g["file"], g["seed_sha256"]) == (
        "gemini-engine", "data/freezes/chashots-2026-cycle1.jsonl", "dev")
    assert g["sha256"] == hashlib.sha256(chashots["groups"].read_bytes()).hexdigest()
    assert [ln["line_id"] for ln in lines] == [f"ch:p101.{n:03d}" for n in range(1, 7)]
    assert all(ln["region"] == ids.in_book(region(101, n), CH) for n, ln in enumerate(lines, 1))
    unread = lines[4]  # typed blank: no prefill, no reading
    assert (unread["prefill"], unread["group"]) == (None, "flagged")
    assert set(unread["readings"].values()) == {None}
    # the prefill is Gemini's reading with the ՚ի rule, applied as the groups were made
    assert lines[1]["prefill"] == "՚ի եզ" and lines[1]["group"] == "consensus"
    # Gemini read it and no engine did: prefilled, flagged, the engines' readings empty
    gemini_only = lines[5]
    assert (gemini_only["prefill"], gemini_only["prefill_engine"], gemini_only["group"]) == (
        "Մշ չպ", NAME, "flagged")
    assert (gemini_only["readings"][TESS], gemini_only["readings"][PADDLE]) == (None, None)
    assert all("capital" not in ln for ln in lines)


def test_the_writer_refuses_what_doesnt_fit(chashots, tmp_path: Path) -> None:
    preds = chashots["preds"]
    # each file must be its own name's: swapped readings, or two engines swapped, are refused
    with pytest.raises(SystemExit, match=f"files given for {CORRECTOR}, {TESS}"):
        _inputs(chashots, **{CORRECTOR: preds / f"{TESS}.json", TESS: preds / f"{CORRECTOR}.json"})
    with pytest.raises(SystemExit, match=f"files given for {TESS}, {PADDLE}"):
        _inputs(chashots, **{TESS: preds / f"{PADDLE}.json", PADDLE: preds / f"{TESS}.json"})
    with pytest.raises(SystemExit, match="name the one corrector"):
        build.gemini_inputs(chashots["groups"], "dev", {"argon": preds / f"{CORRECTOR}.json"},
                            {e: preds / f"{e}.json" for e in (TESS, PADDLE)})
    with pytest.raises(SystemExit, match="--raw: the groups name"):
        build.gemini_inputs(chashots["groups"], "dev", {NAME: preds / f"{CORRECTOR}.json"},
                            {TESS: preds / f"{TESS}.json"})
    # the derived +rules file isn't what the groups pin; remaking it changes nothing
    ruled = preds / f"{CORRECTOR}+rules.json"
    rec = json.loads((preds / f"{CORRECTOR}.json").read_text())
    ruled.write_text(json.dumps(rec | {"lines": gemini_engine.ruled(rec["lines"]),
                                       "generated_at": "2026-12-23T00:00:00"}))
    with pytest.raises(SystemExit, match=f"files given for {CORRECTOR}"):
        _inputs(chashots, **{CORRECTOR: ruled})
    # the bundle stays under the book's data root: not this checkout, nor any other
    with pytest.raises(SystemExit, match="not under chashots's data root"):
        _bundle(chashots, REPO / "runs" / "never-written")
    assert not (REPO / "runs" / "never-written").exists()
    other = tmp_path / "grabar-ocr-other" / "runs" / "b"  # another checkout beside it
    with pytest.raises(SystemExit, match="not under chashots's data root"):
        _bundle(chashots, other)
    assert not other.exists()
    _bundle(chashots, chashots["root"] / "runs" / "labeler_seed" / "b")  # its own root: written


def test_load_beside_the_tonatsoyts_and_check_page_by_page(
    chashots, tmp_path: Path, pool, dev
) -> None:
    _bundle(chashots, chashots["root"] / "b")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({
        **json.loads((REPO / "data" / "audit" / "review-2026-cycle1.json").read_text()),
        "layout": "chashots-2026",
    }))
    with pool.connection() as c:
        c.execute("UPDATE config SET value = '0.2' WHERE key = 'audit_share'")  # the Տօնացոյց's round 2
        with pytest.raises(cli.SeedError, match="audit_share 0.2"):  # a Տօնացոյց plan's round 1
            cli.record_plan(c, REPO / "data" / "audit" / "review-2026-cycle1.json")
        assert cli.load(c, chashots["root"] / "b", cli.Seed.dev(), plan=plan, book=CH) == {
            "added": 2, "unchanged": 0}
        # the Ճաշոց's round starts at its own plan's round 1, apart from the Տօնացոյց's
        assert claims.audit_share(c, CH) == 0.1 and claims.audit_share(c) == 0.2
        assert cli.load(c, chashots["root"] / "b", cli.Seed.dev(), plan=plan, book=CH) == {
            "added": 0, "unchanged": 2}
    with pool.connection() as c:
        c.row_factory = dict_row
        counts, out = _check(c, chashots)
        assert out == [] and counts == {
            "pages": 2, "lines": 8, "loaded_lines": 8, "not_text": 0, "mismatches": 0}
        # each field off, the image missing or not its render, is reported
        r3, r1 = ids.in_book(region(101, 3), CH), ids.in_book(region(101, 1), CH)
        for sql, args, want in [
            ("UPDATE region SET grp = 'consensus' WHERE region = %s", (r3,),
             "group consensus, not flagged"),
            ("UPDATE region SET u_audit = 0.5 WHERE region = %s", (r1,), "u_audit"),
            ("UPDATE region SET u_audit = 0.5 WHERE region = %s", (r3,), "u_audit"),
            ("UPDATE region SET u_engine = 0.5 WHERE region = %s", (r3,), "u_engine"),
            ("UPDATE region SET prefill_engine = 'argon' WHERE region = %s", (r1,),
             "prefill engine argon"),
            ("UPDATE page SET priority = 0 WHERE book = %s AND page = 101", (CH,), "priority 0.0"),
            ("UPDATE page SET section_titles = '[]' WHERE book = %s AND page = 520", (CH,),
             "section_titles []"),
        ]:
            with c.transaction(force_rollback=True):
                c.execute(sql, args)
                _, out = _check(c, chashots)
                assert len(out) == 1 and want in out[0], (want, out)
        assert _check(c, chashots)[1] == []
        # a line marked Not text (retired, no successor) left on purpose: counted, no mismatch
        # (p101.005 has no reading: the page's priority stays as loaded)
        with c.transaction(force_rollback=True):
            claims.retire_region(c, r1)
            claims.retire_region(c, ids.in_book(region(101, 5), CH))
            counts, out = _check(c, chashots)
            assert out == [] and (counts["loaded_lines"], counts["not_text"]) == (6, 2)
        image = chashots["images"] / CH / "page_520" / "render.png"
        good = image.read_bytes()
        image.write_bytes(good[:-12] + bytes(12))  # the render's size, other bytes
        assert ["not the render" in m for m in _check(c, chashots)[1]] == [True]
        image.unlink()
        assert ["no image" in m for m in _check(c, chashots)[1]] == [True]
        image.write_bytes(good)
        # with a real seed, its file must be named, and be the one loaded
        seed = tmp_path / "seed.json"
        seed.write_text(json.dumps({"format": audit.SEED_FORMAT, "layout": "chashots-2026", "seed": "ab" * 32}))
        c.execute("UPDATE config SET value = %s WHERE key = 'chashots:seed'",
                  (json.dumps(audit.seed_sha256("ab" * 32)),))
        with pytest.raises(SystemExit, match="name its file with --seed"):
            _check(c, chashots)
        _, out = _check(c, chashots, seed=seed)  # loaded with the dev seed: every u differs
        assert len(out) == 8 and all("u_blank" in m for m in out)
        c.execute("UPDATE config SET value = %s WHERE key = 'chashots:seed'",
                  (json.dumps("0" * 64),))
        with pytest.raises(SystemExit, match="not the seed"):
            _check(c, chashots, seed=seed)


def _check(conn, ch: dict, seed: Path | None = None) -> tuple[dict, list[str]]:
    return check_loaded.check(conn, ch["groups"], ch["images"], CH, ch["preds"], ch["layout"],
                              seed=seed, renders=ch["renders"])


def _typed(private: Path, task: str, page: int, ns: list[int]) -> None:
    f = private / task / f"page_{page}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    recs = json.loads(f.read_text()) if f.exists() else {}
    for n in ns:
        recs[region(page, n)] = {"text": "Կհ ձղ", "status": "done", "prefill": None,
                                 "typed_as": f"p{page}.{n:03d}"}
    f.write_text(json.dumps(recs, ensure_ascii=False))


def _verified(private: Path, page: int) -> None:
    key = json.loads((private / "practice" / f"page_{page}.json").read_text())
    rows = [shared_practice.header(page)] + [
        {"region": r, "key_sha256": shared_practice.key_version(rec["text"]),
         "verdict": "agree", "note": "", "at": "2026-12-23T00:00:00+00:00"}
        for r, rec in key.items()
    ]
    (private / "practice" / f"verify_{page}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def test_the_tonatsoyts_gold_wins_over_a_practice_key(pool, seeded, tmp_path: Path) -> None:
    """As on main: a typed line on a Տօնացոյց practice page stays gold, the key leaves it
    out."""
    repo = tmp_path / "repo"
    (repo / "labeler_app").mkdir(parents=True)
    private = tmp_path / "private"
    _typed(private, "ceiling", 520, [1, 2])
    (private / "testset").mkdir()
    with pool.connection() as c:
        before = cli.load_gold(c, private, repo)
        gold = c.execute("SELECT region, answer, source FROM gold ORDER BY region").fetchall()
        _typed(private, "practice", 520, [1, 2, 3])  # the page's key names the gold lines
        assert cli.load_gold(c, private, repo) == before | {"removed": 0}
        assert before["added"] == 2 and before["practice"] == 0
        assert c.execute("SELECT region, answer, source FROM gold ORDER BY region").fetchall() == gold


def test_another_books_key_wins_over_its_typed_lines(chashots, tmp_path: Path, pool, dev,
                                                    monkeypatch) -> None:
    # what the book's folder in grabar-books publishes is test_labeler_book_cli's
    monkeypatch.setattr(cli, "public_folder", lambda book, repo=REPO: None)
    _bundle(chashots, chashots["root"] / "b")
    private = tmp_path / "private"
    # p101.004 and p520.002: no test or doc names their ch: ids, so they aren't kept out
    # as published
    _typed(private, "ceiling", 101, [4])
    _typed(private, "ceiling", 520, [2])
    _typed(private, "practice", 520, [1])  # a key that doesn't name the typed line yet
    with pool.connection() as c:
        cli.load(c, chashots["root"] / "b", cli.Seed.dev(), book=CH)
        counts = cli.load_gold(c, private, REPO, tasks=("ceiling",), book=CH)
        assert (counts["added"], counts["practice"]) == (2, 0)
        # the key takes the pilot's typed line (copied in, as the maintainer did): it
        # leaves gold, and the key keeps every line, verified
        _typed(private, "practice", 520, [2])
        counts = cli.load_gold(c, private, REPO, tasks=("ceiling",), book=CH)
        assert (counts["added"], counts["practice"], counts["removed"]) == (1, 1, 1)
        assert [r["region"] for r in c.execute("SELECT region FROM gold")] == [
            ids.in_book(region(101, 4), CH)]
        _verified(private, 520)
        assert cli.load_practice(c, private, [520], book=CH) == {
            "pages": 1, "keys": 2, "left_out": 0}


def test_the_plan_is_the_books_own_by_default(tmp_path: Path) -> None:
    root = cli.plan_default("chashots")
    want = (REPO / "../grabar-books/books/chashots").resolve() / "data" / "audit"
    assert root == want / "chashots-2026-cycle1.json"
    assert cli.plan_default("tonatsoyts").resolve() == cli.PLAN.resolve()
    # the container has no registry: the Տօնացոյց's plan, and another book's must be named
    assert cli.plan_default("tonatsoyts", tmp_path) == cli.PLAN
    assert cli.plan_default("chashots", tmp_path) is None
    assert audit_plan.PLAN.name == f"{layout.LAYOUT_ID}-cycle1.json"


def test_a_missing_plan_is_refused_by_name(tmp_path: Path, monkeypatch) -> None:
    """A book whose root isn't here (the Ճաշոց between D3's merge and its copy): export and
    load name the plan to give, not a FileNotFoundError."""
    monkeypatch.setattr(cli, "plan_default", lambda book, repo=None: tmp_path / "none.json")
    with pytest.raises(cli.SeedError, match="no audit plan at .*none.json: name chashots's with --plan"):
        cli._plan_of("chashots", None)
    with pytest.raises(cli.SeedError, match="no audit plan at"):
        cli._plan_of("chashots", tmp_path / "given.json")
    (tmp_path / "given.json").write_text("{}")
    assert cli._plan_of("chashots", tmp_path / "given.json") == tmp_path / "given.json"


def test_stage0_reads_a_v4_bundle(chashots, tmp_path: Path) -> None:
    _bundle(chashots, chashots["root"] / "b")
    refs = {"p101.001": "Աբ գդ", "p101.003": "Էը թժ", "p520.002": "ճմ յն:"}
    est, missing = audit_plan.stage0(chashots["root"] / "b", refs)
    assert missing == 0
    assert (est["consensus"].wrong, est["consensus"].typed) == (1, 2)
    assert (est["flagged"].wrong, est["flagged"].typed) == (0, 1)


def test_an_unread_line_is_in_its_groups_size_but_no_stratum(chashots) -> None:
    _bundle(chashots, chashots["root"] / "b")
    strata, sizes, unread = audit_plan.bundle_strata(chashots["root"] / "b")
    assert (sizes, unread) == ({"consensus": 4, "flagged": 4}, 1)
    assert sum(strata["flagged"].values()) == 3 and "none" not in strata["flagged"]
