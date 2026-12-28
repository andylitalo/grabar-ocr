"""Bundle v4 and ``--book`` on the command line (docs/backlog/second_book.md, step 2): a
v4 bundle names its book, each book loads, folds and exports alone with its own seed,
groups and plan, the ids read from a book's own files take its prefix, and the
Տօնացոյց's export is the same, byte for byte, with another book beside it."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from grabar_shared import ids
from grabar_shared import practice as shared_practice
from labeler_fixtures import as_, region, registry_with

from labeler import cli
from labeler import export as ex
from labeler.bundle import SeedError, groups_made_by, read_page

CH = "chashots"
REPO = Path(__file__).resolve().parents[2]
PLAN = {
    "format": "grabar-ocr audit plan",
    "version": 1,
    "layout": "review-2026",
    "cycle": "cycle1",
    "alpha": 0.05,
    "groups": {
        "consensus": {"n": 3, "rounds": [0.10, 0.20, 0.35, 0.50, 0.70, 1.00], "alpha": 0.025},
        "flagged": {"n": 3, "rounds": [0.10, 0.25, 0.50, 0.70, 1.00], "alpha": 0.015},
    },
    "catch_rate": {
        "alpha": 0.01,
        "looks": 11,
        "strata": ["single", "multi"],
        "bound_uses": "lowest over all strata",
    },
    "plants": {"rates": {"single": 0.04, "multi": 0.04}, "changes": []},
    "stage0": {"consensus": {"wrong_rate": 0.012, "upper95": 0.037, "source": "t"}, "flagged": None},
}
TEXTS = ("Ա", "Բ", "Գ", "Դ", "Ե")


def plan_file(path: Path, layout: str = "review-2026") -> Path:
    path.write_text(json.dumps({**PLAN, "layout": layout}), encoding="utf-8")
    return path


def ch_region(page: int, n: int) -> str:
    """The Ճաշոց's region, as the labeler holds it: the own id (``region``) with ``ch:``."""
    return ids.in_book(region(page, n), CH)


def v4_header(page: int, book: str = CH, **change) -> dict:
    return {
        "format": "labeler-seed",
        "version": 4,
        "book": book,
        "layout": "chashots-2026",
        "page": page,
        "page_number": str(page - 6),
        "render": {"width": 100, "height": 100},
        "section_titles": [],
        "image": f"chashots/page_{page}/render.png",
        "engines": ["gemini"],
        "raw": ["tess-calfa-n"],
        "groups": {"from": "dev"},
        **change,
    }


def v4_lines(page: int, n: int = len(TEXTS)) -> list[dict]:
    return [
        {
            "region": ch_region(page, i),
            "line_id": ids.line_id(CH, page, i),
            "order": i,
            "boundary": [[0, i], [10, i], [10, i + 1], [0, i + 1]],
            "bbox": [0, i, 10, i + 1],
            "prefill_engine": "gemini",
            "prefill": TEXTS[i - 1],
            "readings": {"gemini": TEXTS[i - 1], "tess-calfa-n": TEXTS[i - 1]},
            "group": "flagged",
        }
        for i in range(1, n + 1)
    ]


def write_bundle(folder: Path, header: dict, lines: list[dict]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    rows = [header, *lines]
    (folder / f"page_{header['page']}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    return folder


def load_ch(c, page: int, n: int = len(TEXTS)) -> None:
    assert cli.load_page(c, v4_header(page), v4_lines(page, n), cli.Seed.dev())


def config(c) -> dict:
    return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM config")}


def save_page(client: TestClient, who: str, page: int, regions: list[str]) -> None:
    """``who`` claims ``page`` of the regions' book and saves every line done."""
    book = CH if regions[0].startswith("ch:") else "tonatsoyts"
    r = client.post("/api/claims", json={"page": page, "book": book}, headers=as_(who))
    assert r.status_code == 200, r.text
    cid = r.json()["claim"]["id"]
    for i, reg in enumerate(regions):
        body = {"client_id": str(uuid.uuid4()), "text": TEXTS[i % len(TEXTS)], "status": "done"}
        r = client.put(f"/api/claims/{cid}/lines/{reg}", json=body, headers=as_(who))
        assert r.status_code == 200, r.text


# ------------------------------------------------------------------ bundle v4


def test_a_v4_bundle_names_its_book_and_the_rule_that_made_its_groups(tmp_path: Path) -> None:
    groups = {"from": "gemini-engine", "file": "groups.jsonl", "sha256": "ab", "seed_sha256": "s"}
    folder = write_bundle(tmp_path, v4_header(101, groups=groups), v4_lines(101))
    header, lines = read_page(folder / "page_101.jsonl")
    assert (header["book"], header["layout"]) == (CH, "chashots-2026")
    assert groups_made_by(header) == "ab" and len(lines) == len(TEXTS)
    v3 = {"version": 3, "groups": {"from": "freeze", "freeze_sha256": "cd"}}
    assert groups_made_by(v3) == "cd"
    assert groups_made_by({"version": 4, "groups": {"from": "dev"}}) == "dev"


@pytest.mark.parametrize(
    "change, error",
    [
        ({"version": 3}, "a v3 header names no book"),
        ({"book": None}, "book None is not one of"),
        ({"book": "nope"}, "book 'nope' is not one of"),
        ({"layout": ""}, "no layout"),
        ({"groups": {"from": "trio"}}, "groups.from is not one of freeze, gemini-engine, dev"),
        ({"groups": {"from": "freeze", "file": "f"}}, "name no file, sha256, seed_sha256"),
        ({"raw": ["gemini"]}, "each once and none in both"),
        ({"raw": ["tess-calfa-n", "tess-calfa-n"]}, "each once and none in both"),
        ({"engines": "gemini"}, "lists of engine names"),
    ],
)
def test_a_v4_header_that_doesnt_fit_is_refused(tmp_path: Path, change: dict, error: str) -> None:
    folder = write_bundle(tmp_path, v4_header(101, **change), v4_lines(101))
    with pytest.raises(SeedError, match=error):
        read_page(folder / "page_101.jsonl")


def test_a_v4_line_with_an_engine_the_header_doesnt_name_is_refused(tmp_path: Path) -> None:
    lines = v4_lines(101)
    lines[1]["readings"]["argon"] = "Ա"
    folder = write_bundle(tmp_path, v4_header(101), lines)
    with pytest.raises(SeedError, match=r"ch:p101.002: readings of engines .*\['argon'\]"):
        read_page(folder / "page_101.jsonl")


# ------------------------------------------------------------------ load and refold


def test_load_takes_one_books_pages_with_its_own_seed_and_groups(
    pool, seeded, tmp_path: Path, monkeypatch
) -> None:
    """``load --book chashots`` loads a v4 Ճաշոց bundle and records its seed and groups
    under its own keys, beside the Տօնացոյց's; without ``--book`` (the Տօնացոյց) the same
    bundle is refused, and so is a page of another layout."""
    monkeypatch.setenv("LABELER_AUTH", "dev")
    folder = write_bundle(tmp_path / "b", v4_header(101), v4_lines(101))
    with pool.connection() as c:
        c.execute("INSERT INTO config (key, value) VALUES ('seed', '\"abc\"')")
        with pytest.raises(SeedError, match="a chashots page, not tonatsoyts's"):
            cli.load(c, folder, cli.Seed.dev())
        assert cli.load(c, folder, cli.Seed.dev(), book=CH) == {"added": 1, "unchanged": 0}
        cfg = config(c)
        assert (cfg["seed"], cfg["chashots:seed"], cfg["chashots:groups_from"]) == (
            "abc", "dev", "dev"
        )
        assert "groups_from" not in cfg
        other = write_bundle(tmp_path / "o", v4_header(102, layout="review-2026"), v4_lines(102))
        with pytest.raises(SeedError, match="layout review-2026, not chashots's chashots-2026"):
            cli.load(c, other, cli.Seed.dev(), book=CH)


def test_a_research_book_is_not_loaded(pool, seeded, tmp_path: Path, monkeypatch) -> None:
    """``load`` refuses a book the registry lists as research only, before any page
    (docs/backlog/book_catalogue.md, decision 5); as ``loaded``, it loads."""
    monkeypatch.setenv("LABELER_AUTH", "dev")
    folder = write_bundle(tmp_path / "b", v4_header(101), v4_lines(101))
    for status, loads in (("research", False), ("loaded", True)):
        registry_with(tmp_path, monkeypatch, CH, status)
        with pool.connection() as c:
            if loads:
                assert cli.load(c, folder, cli.Seed.dev(), book=CH)["added"] == 1
            else:
                with pytest.raises(SeedError, match="chashots is research only"):
                    cli.load(c, folder, cli.Seed.dev(), book=CH)
                assert not c.execute("SELECT 1 FROM page WHERE book = %s", (CH,)).fetchone()


def test_each_book_pins_its_own_plan(pool, seeded, tmp_path: Path) -> None:
    """Each book's plan under its own key, for its own layout: ``record_plan`` and the
    export (``export.pin_plan``) refuse a plan for another book's."""
    with pool.connection() as c:
        cli.record_plan(c, plan_file(tmp_path / "t.json"))
        cli.record_plan(c, plan_file(tmp_path / "c.json", "chashots-2026"), CH)
        cfg = config(c)
        assert cfg["audit_plan"]["layout"] == "review-2026"
        assert cfg["chashots:audit_plan"]["layout"] == "chashots-2026"
        with pytest.raises(SeedError, match="not tonatsoyts's review-2026"):
            cli.record_plan(c, tmp_path / "c.json")
        assert ex.plan_alpha(c, CH) == ex.plan_alpha(c) == 0.01 / 11
    out, private = tmp_path / "out", tmp_path / "private"
    for plan, book, match in (("t.json", CH, "layout review-2026, not chashots's"),
                              ("c.json", ex.DEFAULT_BOOK, "layout chashots-2026, not tonatsoyts's")):
        with pool.connection() as c, pytest.raises(ex.ExportError, match=match):
            ex.export(c, out, private, tmp_path / plan, repo=REPO, book=book)


def test_refold_folds_one_book_and_leaves_the_others_pages(
    pool, seeded, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("LABELER_AUTH", "dev")
    folder = write_bundle(tmp_path / "b", v4_header(101), v4_lines(101))
    with pool.connection() as c:
        cli.load(c, folder, cli.Seed.dev(), book=CH)
        counts, changes = cli.refold(c, folder, book=CH)
        assert (counts["pages"], counts["regions"], changes) == (1, len(TEXTS), [])
        with pytest.raises(SeedError, match="a chashots page, not tonatsoyts's"):
            cli.refold(c, folder)
        (tmp_path / "empty").mkdir()
        with pytest.raises(SeedError, match=r"lacks loaded pages \[101\] of chashots"):
            cli.refold(c, tmp_path / "empty", book=CH)


# ------------------------------------------------------------------ the export


def _files(*folders: Path) -> dict[str, bytes]:
    return {
        str(f.relative_to(folder.parent)): f.read_bytes()
        for folder in folders
        for f in sorted(folder.rglob("*"))
        if f.is_file()
    }


def test_the_tonatsoyts_export_is_the_same_byte_for_byte_beside_another_book(
    pool, seeded, client: TestClient, tmp_path: Path
) -> None:
    """The Տօնացոյց's public and private export, and so its accuracy figures
    (``certainty.json``), are the same files with Ճաշոց pages loaded beside it: worked
    on, given gold, an alert, plants scored at the rate and a skipped one, package lines
    (the catch rate's inputs), and work by a contributor who hasn't accepted the
    agreement (``agreements.jsonl``); ``--book chashots`` exports its pages alone."""
    plan, ch_plan = plan_file(tmp_path / "t.json"), plan_file(tmp_path / "c.json", "chashots-2026")
    with pool.connection() as c:
        cli.record_plan(c, plan)
        c.execute("INSERT INTO gold (region, answer, source) VALUES (%s, 'Բ', 'ceiling')",
                  (region(520, 3),))
        # no agreement accepted; contributors are the database's (contributors.json), so
        # she is on record before the Ճաշոց work that must stay out of the Տօնացոյց's
        dora = c.execute(
            "INSERT INTO contributor (uid, first_name, trust) VALUES ('dora', 'Dora', "
            "'trained') RETURNING id"
        ).fetchone()["id"]
    save_page(client, "alice", 520, [region(520, n) for n in (1, 2, 3)])

    def export(name: str, book: str = ex.DEFAULT_BOOK, p: Path = plan) -> tuple[Path, Path]:
        out, private = tmp_path / name / "public", tmp_path / name / "private"
        with pool.connection() as c:
            ex.export(c, out, private, p, repo=REPO, book=book)
        return out, private

    before = _files(*export("before"))
    with pool.connection() as c:
        load_ch(c, 101)
        cli.record_plan(c, ch_plan, CH)
        c.execute("INSERT INTO gold (region, answer, source) VALUES (%s, 'Ա', 'ceiling')",
                  (ch_region(101, 5),))
    save_page(client, "bob", 101, [ch_region(101, n) for n in (1, 2, 3, 4, 5)])
    with pool.connection() as c:
        c.execute(
            "INSERT INTO alert (kind, contributor, book, page) VALUES ('gold disagreement', 2, "
            "'chashots', 101)"
        )
        load_ch(c, 102, 2)
        cid = c.execute(
            "INSERT INTO claim (book, page, pass, contributor, state, lease_until, ended_at) "
            "VALUES ('chashots', 102, 'A', %s, 'done', now(), now()) RETURNING id",
            (dora,),
        ).fetchone()["id"]
        for n in (1, 2):
            c.execute(
                "INSERT INTO claim_line (claim, region, ord, kind, options) VALUES "
                "(%s, %s, %s, 'flagged', '[{\"key\": \"a\", \"text\": \"Ա\"}]')",
                (cid, ch_region(102, n), n),
            )
        c.execute(
            "INSERT INTO plant (claim, region, source, stratum, type, at, original, planted, "
            "caught, scored_at) VALUES (%s, %s, 'rate', 'single', 'swap', '{}', 'Ա', 'Բ', "
            "true, now())",
            (cid, ch_region(102, 1)),
        )
        c.execute(
            "INSERT INTO plant_skip (claim, region, stratum) VALUES (%s, %s, 'single')",
            (cid, ch_region(102, 2)),
        )
        c.execute(
            "INSERT INTO submission (client_id, claim, region, contributor, pass, text, "
            "raw_text, status) VALUES (gen_random_uuid(), %s, %s, %s, 'A', 'Բ', 'Բ', 'done')",
            (cid, ch_region(102, 2), dora),
        )
    after = _files(*export("after"))
    assert after.keys() == before.keys() and "public/certainty.json" in after
    assert [k for k in after if after[k] != before[k]] == []

    out, private = export("ch", CH, ch_plan)
    assert sorted(f.name for f in out.glob("page_*.jsonl")) == ["page_101.jsonl", "page_102.jsonl"]
    rows = [json.loads(r) for r in (out / "page_101.jsonl").read_text().splitlines()[1:]]
    assert [r["line_id"] for r in rows] == [f"ch:p101.{n:03d}" for n in range(1, 6)]
    assert {r["final"]["status"] for r in rows} == {"single"}
    cert = json.loads((out / "certainty.json").read_text())
    assert cert["book"]["lines"] == 7 and cert["counts"]["single"] == 6
    assert cert["catch_rate"]["single"]["plants"] == 1  # the Ճաշոց's plant, its own
    agreements = (private / "agreements.jsonl").read_text().splitlines()[0]
    assert [w["saves"] for w in json.loads(agreements)["work_before_acceptance"]] == [1]
    gold = [json.loads(r) for r in (private / "gold.jsonl").read_text().splitlines()[1:]]
    assert [g["region"] for g in gold] == [ch_region(101, 5)]
    alerts = [json.loads(r) for r in (private / "alerts.jsonl").read_text().splitlines()[1:]]
    assert alerts and {a["page"] for a in alerts} == {101}  # bob's gold miss, and ours
    before_cert = json.loads(before["public/certainty.json"])
    assert before_cert["catch_rate"]["single"]["plants"] == 0


def test_the_export_command_names_another_books_plan(
    pool, seeded, pg_url: str, monkeypatch, tmp_path: Path
) -> None:
    """Where there is no registry (the container), another book's plan must be named; a
    checkout's default is the book's own (``cli.plan_default``)."""
    monkeypatch.setenv("LABELER_DATABASE_URL", pg_url)
    monkeypatch.setattr(cli, "REPO", tmp_path)
    with pytest.raises(SeedError, match="name chashots's audit plan with --plan"):
        cli.main(["export", "out", "--private", "priv", "--book", CH])


# ------------------------------------------------------------------ gold and practice


def test_load_gold_gives_the_private_ids_the_books_prefix(pool, seeded, tmp_path: Path) -> None:
    """The Ճաշոց's private transcriptions key its lines unprefixed, as its own files do:
    load-gold gives them ``ch:``. Its published lines are left out: its ``ch:`` ids
    anywhere, and its unprefixed ones where its own answers were published
    (its ``published`` in the registry); an unprefixed id elsewhere is the Տօնացոյց's."""
    repo = tmp_path / "repo"
    (repo / "labeler_app").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "notes.md").write_text("p101.002 (the Տօնացոյց's) and ch:p101.003")
    (repo / "experiments" / "chashots_pilot").mkdir(parents=True)
    (repo / "experiments" / "chashots_pilot" / "README.md").write_text("p101.004 was typed")
    (tmp_path / "grabar-books" / "books" / CH).mkdir(parents=True)  # its root, published
    task = tmp_path / "priv" / "transcriptions" / "ceiling"
    task.mkdir(parents=True)
    recs = {
        region(101, n): {"text": TEXTS[n - 1], "status": "done", "prefill": None,
                         "typed_as": f"p101.{n:03d}"}
        for n in range(1, 6)
    }
    (task / "page_101.json").write_text(json.dumps(recs, ensure_ascii=False))
    with pool.connection() as c:
        load_ch(c, 101)
        counts = cli.load_gold(c, task.parent, repo, tasks=("ceiling",), book=CH)
        assert (counts["added"], counts["published"]) == (3, 2)
        gold = [r["region"] for r in c.execute("SELECT region FROM gold ORDER BY region")]
        assert gold == sorted(ch_region(101, n) for n in (1, 2, 5))
        assert cli.load_gold(c, task.parent, repo, tasks=("ceiling",))["not_loaded"] == 5
        # a book's own files write no prefix: one that does is refused, not left out
        for key, bad in (("region", ch_region(101, 1)), ("typed_as", "ch:p101.001"),
                         ("typed_as", "zz:p101.001")):
            rec = {**recs[region(101, 1)], "typed_as": "p101.001"}
            reg = bad if key == "region" else region(101, 1)
            if key == "typed_as":
                rec["typed_as"] = bad
            (task / "page_101.json").write_text(json.dumps({reg: rec}, ensure_ascii=False))
            with pytest.raises(SeedError, match="carries a prefix|no book has the id prefix"):
                cli.load_gold(c, task.parent, repo, tasks=("ceiling",), book=CH)


def _chashots_typed(tmp_path: Path) -> tuple[Path, Path]:
    """A checkout with nothing published, and the Ճաշոց's ceiling p.101, lines 1–5 typed."""
    repo = tmp_path / "repo"
    (repo / "labeler_app").mkdir(parents=True)
    task = tmp_path / "priv" / "transcriptions" / "ceiling"
    task.mkdir(parents=True)
    recs = {
        region(101, n): {"text": TEXTS[n - 1], "status": "done", "prefill": None,
                         "typed_as": f"p101.{n:03d}"}
        for n in range(1, 6)
    }
    (task / "page_101.json").write_text(json.dumps(recs, ensure_ascii=False))
    return repo, task.parent


def test_an_answer_in_the_books_grabar_books_folder_is_published(
    pool, seeded, tmp_path: Path
) -> None:
    """The Ճաշոց's root is its folder in grabar-books (D3): the ids its folder prints
    beside answers are published (its README, a report, bare or prefixed), but not the
    layout's, the draft's or what stays local (``cli.NOT_ANSWERS``). A checkout without
    that folder can't tell what it publishes, so load-gold refuses."""
    repo, transcriptions = _chashots_typed(tmp_path)
    folder = tmp_path / "grabar-books" / "books" / CH
    assert cli.public_folder(CH, repo) == folder.resolve()
    assert cli.public_folder("tonatsoyts", repo) is None
    with pool.connection() as c:
        load_ch(c, 101)
        with pytest.raises(SeedError, match="isn't here"):
            cli.load_gold(c, transcriptions, repo, tasks=("ceiling",), book=CH)
        for rel, text in {
            "README.md": "`p101.001` was typed as Ա",
            "reports/scores.md": "ch:p101.002 read Բ",
            "draft/page_0101.md": "`p101.003` Գ",
            "data/verified_lines/page_0101.json": '{"p101.004": {}}',
            "runs/labeler_seed/x.jsonl": '{"line_id": "p101.005"}',
            "dev/notes.txt": "p101.005",
        }.items():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_text(text, encoding="utf-8")
        assert cli.published_line_ids(repo, book=CH) == {"ch:p101.001", "ch:p101.002"}
        counts = cli.load_gold(c, transcriptions, repo, tasks=("ceiling",), book=CH)
        assert (counts["added"], counts["published"]) == (3, 2)


def test_the_private_export_never_goes_into_grabar_books(tmp_path: Path) -> None:
    """Whatever the book: beside the checkout, and beside the main checkout of a worktree
    nested in it (``.claude/worktrees/<name>``)."""
    repo = tmp_path / "repo"
    books_clone = tmp_path / "grabar-books"
    public = books_clone / "books" / CH / "data" / "corrections" / "chashots-2026"
    for book in (CH, "tonatsoyts"):
        for private in (books_clone / "books" / CH / "labeler" / "x", books_clone / "x"):
            with pytest.raises(SeedError, match="the private export of .* never goes in it"):
                cli.check_export_paths(book, private, None, repo)
        with pytest.raises(SeedError, match="the credits list of .* never goes in it"):
            cli.check_export_paths(book, tmp_path / "priv", public.parent / "credits.txt", repo)
        cli.check_export_paths(book, tmp_path / "priv" / "books" / CH / "labeler" / "x",
                               tmp_path / "credits.txt", repo)
    # a worktree nested in the main checkout: its sibling grabar-books is the main's
    (repo / ".git" / "worktrees" / "w").mkdir(parents=True)
    wt = repo / ".claude" / "worktrees" / "w"
    wt.mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {repo / '.git' / 'worktrees' / 'w'}\n")
    assert cli._main_checkout(wt) == repo.resolve()
    assert books_clone.resolve() in cli.grabar_books_checkouts(wt)
    with pytest.raises(SeedError, match="inside grabar-books"):
        cli.check_export_paths("tonatsoyts", None, books_clone / "credits.txt", wt)


def _practice_files(root: Path, page: int, regions: list[str]) -> Path:
    folder = root / "transcriptions" / "practice"
    folder.mkdir(parents=True, exist_ok=True)
    recs = {
        reg: {"text": TEXTS[i], "status": "done", "prefill": None,
              "typed_as": f"p{page}.{i + 1:03d}"}
        for i, reg in enumerate(regions)
    }
    (folder / f"page_{page}.json").write_text(json.dumps(recs, ensure_ascii=False))
    rows = [shared_practice.header(page)] + [
        {"region": reg, "key_sha256": shared_practice.key_version(rec["text"]),
         "verdict": "agree", "note": "", "at": "2026-12-23T00:00:00+00:00"}
        for reg, rec in recs.items()
    ]
    (folder / f"verify_{page}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    )
    return folder.parent


def test_load_practice_gives_the_keys_the_books_prefix(pool, seeded, tmp_path: Path) -> None:
    with pool.connection() as c:
        load_ch(c, 530)
        own = _practice_files(tmp_path / "own", 530, [region(530, n) for n in range(1, 6)])
        got = cli.load_practice(c, own, [530], book=CH)
        assert got == {"pages": 1, "keys": 5, "left_out": 0}
        keys = [r["region"] for r in c.execute("SELECT region FROM practice_key ORDER BY region")]
        assert keys == sorted(ch_region(530, n) for n in range(1, 6))
        page = c.execute("SELECT book, page FROM practice_page").fetchone()
        assert (page["book"], page["page"]) == (CH, 530)
        with pytest.raises(SeedError, match="p530: not loaded"):
            cli.load_practice(c, own, [530])  # the Տօնացոյց has no p.530
        prefixed = _practice_files(tmp_path / "pre", 530, [ch_region(530, n) for n in (1, 2)])
        with pytest.raises(SeedError, match="carries a prefix: a book's own files write none"):
            cli.load_practice(c, prefixed, [530], book=CH)


def test_promote_practice_writes_the_books_own_ids(
    pool, seeded, client: TestClient, tmp_path: Path
) -> None:
    """A reviewed Ճաշոց page's key is written as the book's own files hold it: region ids
    and ``typed_as`` unprefixed."""
    with pool.connection() as c:
        load_ch(c, 101)
    save_page(client, "alice", 101, [ch_region(101, n) for n in range(1, 6)])
    transcriptions = tmp_path / "priv" / "transcriptions"
    (transcriptions / "practice").mkdir(parents=True)
    with pool.connection() as c:
        got = cli.promote_practice(c, transcriptions, [101], book=CH)
        assert got[0]["problems"] == [] and got[0]["keys"] == 5
        assert cli.promote_practice(c, None, [101])[0]["problems"] == [
            "no done pass-A claim"
        ]  # the Տօնացոյց has no p.101
    written = json.loads((transcriptions / "practice" / "page_101.json").read_text())
    assert sorted(written) == sorted(region(101, n) for n in range(1, 6))
    assert {rec["typed_as"] for rec in written.values()} == {f"p101.{n:03d}" for n in range(1, 6)}
