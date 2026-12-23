"""The seed: building a bundle from the layout and the ceiling readings
(``labeler_app/seed/build.py``) and loading it (``labeler.cli``)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from grabar_shared import capitals as caps
from grabar_shared.text import fold
from labeler_fixtures import CONTACT, agree, as_

from dev.line_review import layout
from dev.ocr_eval import capitals as capital_check
from labeler import cli
from labeler.app import create_app
from labeler.config import Settings
from labeler_app.seed import build

REPO = Path(__file__).resolve().parents[2]
CEILING = REPO / "data" / "ocr_predictions" / "ceiling"
TRIO = {
    "argon": "corr-gemini-4-v4+rules",
    "opus": "corr-opus-5.5-v4-all+rules",
    "gpt": "corr-gpt-6.2-v4+rules",
}


@pytest.mark.parametrize(
    "readings, want",
    [
        ({"argon": "Ա", "opus": "Բ", "gpt": "Բ"}, ("opus", "Բ")),  # majority
        ({"argon": "Ա.", "opus": "Ա․", "gpt": "Բ"}, ("argon", "Ա.")),  # compared folded
        ({"argon": "Ա", "opus": "Բ", "gpt": "Գ"}, ("argon", "Ա")),  # no majority: argon
        ({"argon": None, "opus": "Բ", "gpt": "Գ"}, ("opus", "Բ")),  # argon has none
        ({"argon": None, "opus": None, "gpt": None}, (None, None)),  # typed blank
    ],
)
def test_prefill(readings, want) -> None:
    assert build.prefill(readings) == want


@pytest.fixture(scope="module")
def trio() -> dict[str, dict[str, str]]:
    return {e: build.load_readings(CEILING / f"{f}.json") for e, f in TRIO.items()}


@pytest.fixture
def dev(monkeypatch) -> None:
    monkeypatch.setenv("LABELER_AUTH", "dev")


@pytest.fixture
def groups(trio, dev) -> build.Groups:
    return build.dev_groups(trio)


SEED = cli.Seed.dev()


def test_page_bundle_follows_the_layout(trio, groups) -> None:
    header, *lines = build.page_bundle(520, trio, groups)
    assert header["format"] == "labeler-seed" and header["page_number"] == "516"
    assert header["image"] == "page_520/render.png" and header["engines"] == list(TRIO)
    assert [(ln["line_id"], ln["region"]) for ln in lines] == layout.lines(520)
    assert all(set(ln["readings"]) == set(TRIO) for ln in lines)


def test_the_bundle_carries_the_raw_engines_readings(trio, groups) -> None:
    raw = {e: build.load_readings(p) for e, p in build.RAW.items()}
    header, *lines = build.page_bundle(520, trio, groups, raw=raw)
    assert header["version"] == 3 and header["raw"] == ["tess-calfa-n", "paddle-calfa-tiny"]
    assert all(set(ln["readings"]) == set(TRIO) | set(raw) for ln in lines)
    assert any(ln["readings"]["tess-calfa-n"] for ln in lines)
    # the prefill and the groups come from the correctors only
    plain = build.page_bundle(520, trio, groups)
    assert [ln["prefill"] for ln in lines] == [ln["prefill"] for ln in plain[1:]]


def test_drop_cap_lines_carry_their_capital(trio, groups) -> None:
    capitals = build.load_capitals(capital_check.OUT)
    rows = capitals.rows
    page = 458  # p458.001: a typed Ի
    header, *lines = build.page_bundle(page, trio, groups, capitals=capitals)
    assert header["capitals"]["file"] == "data/drop_caps/capitals/review-2026.jsonl"
    with_cap = [ln for ln in lines if "capital" in ln]
    assert {ln["region"] for ln in with_cap} == {r for r in rows if layout.page_of(r) == page}
    for ln in with_cap:
        row, cap = rows[ln["region"]], ln["capital"]
        if row["typed"]:
            assert cap["letters"] == {
                "typed": row["typed"],
                "draft": caps.letter(fold(ln["prefill"] or "")),
            }
        else:
            assert cap["letters"]["tess-calfa-n"] == row["letters"]["tess-calfa-n"]
            assert cap["letters"]["draft"] == caps.letter(ln["prefill"])
        assert cap["pos"] == (caps.position(fold(ln["prefill"])) or 0 if ln["prefill"] else 0)
    plain = build.page_bundle(page, trio, groups)
    assert "capitals" not in plain[0] and not any("capital" in ln for ln in plain[1:])


def test_a_capitals_file_from_another_list_is_refused(tmp_path: Path) -> None:
    header, rows = capital_check.read()
    header["list"]["sha256"] = "0" * 64
    path = tmp_path / "capitals.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *rows]))
    with pytest.raises(SystemExit, match="another drop-cap list"):
        build.load_capitals(path)


def test_readings_must_be_region_keyed(tmp_path: Path) -> None:
    f = tmp_path / "old.json"
    f.write_text(json.dumps({"lines": {"p520.001": "Ա"}}))
    with pytest.raises(ValueError):
        build.load_readings(f)


def test_build_and_load(trio, groups, tmp_path: Path, pool, monkeypatch) -> None:
    counts = build.write_bundle(tmp_path / "b", [520, 521, 522], trio, groups)
    assert (counts["pages"], counts["empty"]) == (2, 1)  # p521 has no lines
    assert counts["lines"] == len(layout.lines(520)) + len(layout.lines(522))
    with pool.connection() as c:
        assert cli.load(c, tmp_path / "b", SEED) == {"added": 2, "unchanged": 0}
        assert cli.load(c, tmp_path / "b", SEED) == {"added": 0, "unchanged": 2}  # idempotent
        assert cli.load(c, tmp_path / "b", SEED, {520}) == {"added": 0, "unchanged": 1}
        n = c.execute("SELECT count(*) AS n FROM region").fetchone()["n"]
        assert n == counts["lines"]
        # the prefill is stored raw and folded
        rows = c.execute(
            "SELECT prefill_raw, prefill FROM region " "WHERE prefill_raw IS NOT NULL"
        ).fetchall()
        assert rows and all(r["prefill"] == fold(r["prefill_raw"]) for r in rows)
        assert any(r["prefill"] != r["prefill_raw"] for r in rows)
        cli.add_contributor(c, "maintainer", "Andy", role="admin")
        agree(c, "maintainer")
    # a page loaded differently is refused: a line missing, a prefill, the page's fields
    path = tmp_path / "b" / "page_520.jsonl"
    original = path.read_text(encoding="utf-8")
    recs = [json.loads(r) for r in original.splitlines()]
    for change in ("drop a line", "prefill", "page_number"):
        changed = [dict(r) for r in recs]
        if change == "drop a line":
            changed = changed[:-1]
        elif change == "prefill":
            changed[1]["prefill"] = "Ա"
        else:
            changed[0]["page_number"] = "999"
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in changed))
        with pool.connection() as c, pytest.raises(cli.SeedError):
            cli.load(c, tmp_path / "b", SEED, {520})
    path.write_text(original, encoding="utf-8")
    # a bad-crop fix since (a region retired, its successor added) doesn't refuse it
    first = recs[1]
    with pool.connection() as c:
        c.execute(
            "INSERT INTO region (region, book, page, line_id, ord, boundary, bbox) "
            "VALUES ('p520/ffffffffffffffff', 'tonatsoyts', 520, %s, %s, '[]', '[]')",
            (first["line_id"] + "x", first["order"]),
        )
        from labeler import claims

        claims.retire_region(c, first["region"], "p520/ffffffffffffffff")
    with pool.connection() as c:
        assert cli.load(c, tmp_path / "b", SEED, {520}) == {"added": 0, "unchanged": 1}
    # the seeding report: prefills that still fail the check after folding
    report = (tmp_path / "b" / "seeding_report.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(report) == counts["failing"]
    # the loaded page can be claimed and labeled through the API
    monkeypatch.delenv("K_SERVICE", raising=False)
    client = TestClient(create_app(Settings(database_url="unused", auth="dev"), pool=pool))
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("maintainer")).json()
    ids = [i for i, _ in layout.lines(520)]
    assert [ln["line_id"] for ln in pkg["lines"]] == [ids[0] + "x"] + ids[1:]  # the successor


def test_load_refuses_another_format_and_v1_or_v2(tmp_path: Path, pool, dev) -> None:
    (tmp_path / "page_1.jsonl").write_text('{"format": "other"}\n')
    with pool.connection() as c, pytest.raises(cli.SeedError, match="not a labeler-seed v3"):
        cli.load(c, tmp_path, SEED)
    for v in (1, 2):
        (tmp_path / "page_1.jsonl").write_text(f'{{"format": "labeler-seed", "version": {v}}}\n')
        with (
            pool.connection() as c,
            pytest.raises(cli.SeedError, match=f"v{v} bundle, which has no raw engine.*rebuild"),
        ):
            cli.load(c, tmp_path, SEED)


def test_seeding_refuses_answers_in_the_public_tree(tmp_path: Path) -> None:
    from labeler.bundle import SeedError, refuse_public_answers

    refuse_public_answers(tmp_path)
    (tmp_path / "data" / "transcriptions" / "ceiling").mkdir(parents=True)
    (tmp_path / "data" / "transcriptions" / "ceiling" / "page_520.json").write_text("{}")
    with pytest.raises(SeedError):
        refuse_public_answers(tmp_path)


def test_the_screen_needs_dev_sign_in_or_a_web_dir(pool, monkeypatch) -> None:
    from labeler.config import WEB_DIR

    firebase = TestClient(
        create_app(Settings(database_url="unused", contact_email=CONTACT), pool=pool)
    )
    assert firebase.get("/").status_code == 404  # the run.app URL serves no sign-in page
    served = TestClient(
        create_app(
            Settings(database_url="unused", web_dir=WEB_DIR, contact_email=CONTACT), pool=pool
        )
    )
    assert served.get("/").status_code == 200


def test_the_screen_is_served_locally(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200 and "Grabar OCR labeler" in r.text
    assert client.get("/app.js").status_code == 200
    assert client.get("/api/health").json() == {"ok": True}  # the API still wins
