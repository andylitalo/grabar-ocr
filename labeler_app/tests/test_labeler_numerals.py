"""Chapter numerals in the fold (maintainer, 2026-12-06; docs/backlog/bible_verse_lookup.md,
stage 1): ``labeler.cli refold`` folds a loaded database again, saves made before are
read folded again from their raw text, and no plant is undone by the rule."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

import psycopg
import pytest
from grabar_shared import text as tx
from labeler_fixtures import region
from psycopg.rows import dict_row

from dev.line_review import transcribe as tr
from labeler import adjudicate, claims, cli, plants
from labeler import export as ex
from labeler import readings as rd

PAGE = 600
SPLIT, AGREED, PLAIN = region(PAGE, 1), region(PAGE, 2), region(PAGE, 3)
LOWER, UPPER = "Մարգարէ Զաքար. ժԱ. 11. Եւ", "Մարգարէ Զաքար. ԺԱ. 11. Եւ"
OLD = "Մարգարէ Զաքար․ ժԱ․ 11․ Եւ"  # LOWER as the fold gave it before the rule
HEADER = {
    "format": "labeler-seed",
    "version": 3,
    "layout": "review-2026",
    "page": PAGE,
    "page_number": "596",
    "render": {"width": 100, "height": 100},
    "section_titles": [],
    "image": f"page_{PAGE}/render.png",
    "engines": ["argon", "opus", "gpt"],
    "raw": ["tess-calfa-n", "paddle-calfa-tiny"],
    "groups": {"from": "dev"},
}


def _line(reg: str, n: int, readings: dict, group: str, **extra) -> dict:
    box = [[0, 10 * n], [100, 10 * n], [100, 10 * n + 9], [0, 10 * n + 9]]
    trio = [readings.get(e) for e in ("argon", "opus", "gpt")]
    prefill = max(trio, key=trio.count)  # the majority (every line here has one)
    return {
        "region": reg,
        "line_id": f"p{PAGE}.{n:03d}",
        "order": n,
        "boundary": box,
        "bbox": [0, 10 * n, 100, 10 * n + 9],
        "prefill_engine": next(e for e in ("argon", "opus", "gpt") if readings[e] == prefill),
        "prefill": prefill,
        "readings": readings,
        "group": group,
        **extra,
    }


LINES = [
    # the trio split by case alone: flagged, two options before, one after
    _line(
        SPLIT,
        1,
        {
            "argon": UPPER,
            "opus": LOWER,
            "gpt": LOWER,
            "tess-calfa-n": LOWER,
            "paddle-calfa-tiny": None,
        },
        "flagged",
    ),
    # the trio agree; an engine reading differs by case alone
    _line(
        AGREED,
        2,
        {
            "argon": "Ղուկ. ԺԲ. 8.",
            "opus": "Ղուկ. ԺԲ. 8.",
            "gpt": "Ղուկ. ԺԲ. 8.",
            "tess-calfa-n": "Ղուկ. ժԲ. 8.",
            "paddle-calfa-tiny": None,
        },
        "consensus",
    ),
    _line(
        PLAIN,
        3,
        {
            "argon": "Սկիզբն",
            "opus": "Սկիզբն",
            "gpt": "Սկիզբն",
            "tess-calfa-n": "Սկիզբն",
            "paddle-calfa-tiny": None,
        },
        "consensus",
    ),
]


def write_bundle(path: Path, lines: list[dict] = LINES, header: dict = HEADER) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / f"page_{header['page']}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *lines]),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def dev(monkeypatch) -> None:
    monkeypatch.setenv("LABELER_AUTH", "dev")


def without_the_rule(monkeypatch) -> None:
    """The fold as it was before the chapter-numeral rule."""
    monkeypatch.setattr(tx, "chapter_numerals", lambda t: t)


@pytest.fixture
def loaded(pool, tmp_path: Path, dev, monkeypatch) -> Path:
    """The bundle loaded with the fold as it was before; the rule back on after."""
    bundle = write_bundle(tmp_path / "bundle")
    with monkeypatch.context() as m:
        without_the_rule(m)
        with pool.connection() as c:
            assert cli.load(c, bundle, cli.Seed.dev()) == {"added": 1, "unchanged": 0}
            c.execute(
                "UPDATE config SET value = '0' WHERE key IN ('plant_rate', 'plant_rate_single')"
            )
            assert sorted(_options(c, SPLIT)) == sorted([tx.fold(UPPER), tx.fold(LOWER)])
    return bundle


def _region(c, reg: str) -> dict:
    return c.execute("SELECT * FROM region WHERE region = %s", (reg,)).fetchone()


def _options(c, reg: str) -> list[str]:
    r = _region(c, reg)
    return [t for t, _ in rd.compose(r["readings"], r["prefill"], 0.1, r["capital"])]


# ------------------------------------------------------------------ refold


def test_refold_folds_the_loaded_readings_again(pool, loaded: Path) -> None:
    with pool.connection() as c:
        # the original bundle, read with today's fold, differs from what was stored
        with pytest.raises(cli.SeedError, match="readings"):
            cli.load(c, loaded, cli.Seed.dev())
    with pool.connection() as c:
        before = _region(c, SPLIT)
        counts, changes = cli.refold(c, loaded)  # a dry run writes nothing
        assert counts == {
            "pages": 1,
            "not_loaded": 0,
            "regions": 3,
            "prefill": 1,
            "readings": 2,
            "gold": 0,
        }
        assert _region(c, SPLIT) == before
        assert [ch["region"] for ch in changes] == [SPLIT, AGREED]
        assert changes[0]["prefill"] == [OLD, tx.fold(UPPER)]
        counts, _ = cli.refold(c, loaded, apply=True)
    with pool.connection() as c:
        r = _region(c, SPLIT)
        assert (r["prefill_raw"], r["prefill"]) == (LOWER, tx.fold(UPPER))
        assert set(r["readings"]["trio"].values()) == {tx.fold(UPPER)}
        # each line now shows one option: the case split and the engine's are gone
        assert _options(c, SPLIT) == [tx.fold(UPPER)]
        assert _options(c, AGREED) == ["Ղուկ․ ԺԲ․ 8․"]
        # load accepts the original bundle again, and a second refold changes nothing
        assert cli.load(c, loaded, cli.Seed.dev()) == {"added": 0, "unchanged": 1}
        counts, changes = cli.refold(c, loaded, apply=True)
        assert (counts["prefill"], counts["readings"], changes) == (0, 0, [])


def test_refold_folds_gold_answers_and_logs_no_answer(pool, loaded: Path, tmp_path) -> None:
    with pool.connection() as c:
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, %s)", (SPLIT, OLD))
        counts, changes = cli.refold(c, loaded, apply=True)
        assert counts["gold"] == 1
        assert c.execute("SELECT answer FROM gold").fetchone()["answer"] == tx.fold(UPPER)
    log = tmp_path / "refold.jsonl"
    cli.write_refold_log(log, loaded, counts, changes)
    head, *recs = map(json.loads, log.read_text(encoding="utf-8").splitlines())
    assert head["format"] == cli.REFOLD_LOG and head["counts"] == counts
    assert {"region": SPLIT, "line_id": f"p{PAGE}.001", "gold": True} in recs
    assert all(set(r) <= {"region", "line_id", "prefill", "readings", "gold"} for r in recs)
    with pytest.raises(cli.SeedError, match="never overwritten"):
        cli.write_refold_log(log, loaded, counts, changes)
    with pytest.raises(cli.SeedError, match="public repo"):
        cli.write_refold_log(cli.REPO / "runs" / "refold.jsonl", loaded, counts, changes)


def test_the_refold_command_checks_its_log_before_it_folds(
    pool, pg_url: str, loaded: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """``refold --apply`` refuses a bad log path before anything is folded; a good one
    is written before the commit and marked committed after it."""
    monkeypatch.setattr(cli, "_connect", lambda: psycopg.connect(pg_url, row_factory=dict_row))
    with pool.connection() as c:
        before = _region(c, SPLIT)
    existing = tmp_path / "old.jsonl"
    existing.write_text("")
    for log, match in (
        (None, "needs --log"),
        (cli.REPO / "runs" / "refold.jsonl", "public repo"),
        (tmp_path / "missing" / "refold.jsonl", "doesn't exist"),
        (existing, "never overwritten"),
    ):
        args = ["refold", str(loaded), "--apply"] + ([] if log is None else ["--log", str(log)])
        with pytest.raises(cli.SeedError, match=match):
            cli.main(args)
        with pool.connection() as c:
            assert _region(c, SPLIT) == before
    cli.main(["refold", str(loaded)])  # the dry run
    assert json.loads(capsys.readouterr().out)["prefill"] == 1
    with pool.connection() as c:
        assert _region(c, SPLIT) == before
    log = tmp_path / "refold.jsonl"
    cli.main(["refold", str(loaded), "--apply", "--log", str(log)])
    head, *recs, last = map(json.loads, log.read_text(encoding="utf-8").splitlines())
    assert head["counts"]["prefill"] == 1 and len(recs) == 2 and "committed" in last
    with pool.connection() as c:
        assert _region(c, SPLIT)["prefill"] == tx.fold(UPPER)


def test_refold_refuses_another_bundle(pool, loaded: Path, tmp_path: Path) -> None:
    changed = [dict(ln) for ln in LINES]
    changed[2] = {**changed[2], "prefill": "Ա"}
    with pool.connection() as c, pytest.raises(cli.SeedError, match="differ"):
        cli.refold(c, write_bundle(tmp_path / "other", changed))
    frozen = {**HEADER, "groups": {"from": "freeze", "freeze_sha256": "x", "seed_sha256": "y"}}
    with pool.connection() as c, pytest.raises(cli.SeedError, match="other groups"):
        cli.refold(c, write_bundle(tmp_path / "frozen", header=frozen))
    (tmp_path / "empty").mkdir()
    with pool.connection() as c, pytest.raises(cli.SeedError, match="lacks loaded pages"):
        cli.refold(c, tmp_path / "empty")


def test_refold_refuses_a_capital_built_with_another_fold(pool, tmp_path, dev, monkeypatch):
    """A drop-cap line whose prefill starts with a chapter numeral: its capital (the
    draft's letter) was read off the old fold, so the bundle is rebuilt, not folded."""
    raw = "ժԱ. 1. Եւ"
    line = _line(
        SPLIT,
        1,
        {"argon": raw, "opus": raw, "gpt": raw, "tess-calfa-n": raw, "paddle-calfa-tiny": None},
        "consensus",
        capital={
            "pos": 0,
            "letters": {"tess-calfa-n": "Ժ", "paddle-calfa-tiny": "Ժ", "draft": None},
        },
    )
    bundle = write_bundle(tmp_path / "b", [line])
    with monkeypatch.context() as m:
        without_the_rule(m)
        with pool.connection() as c:
            cli.load(c, bundle, cli.Seed.dev())
    with pool.connection() as c, pytest.raises(cli.SeedError, match="capital"):
        cli.refold(c, bundle)


# ------------------------------------------------------------------ saves read again


def test_saves_made_before_are_read_folded_again(pool, loaded: Path, monkeypatch) -> None:
    """A save stored with the old fold reads with today's: on the screen, in the admin
    queue, for gold, in adjudication and in the export; its raw text is kept."""
    with pool.connection() as c:
        me = cli.add_contributor(c, "alice", "Alice")
        c.execute("UPDATE contributor SET trust = 'trained' WHERE id = %s", (me["id"],))
        # the consensus lines are audit lines; the split line stays flagged
        c.execute("UPDATE region SET u_audit = 0.0 WHERE grp = 'consensus'")
        c.execute("UPDATE region SET u_blank = 0.9")
        c.execute("INSERT INTO gold (region, answer) VALUES (%s, %s)", (AGREED, "Ղուկ․ ԺԲ․ 8․"))
    with monkeypatch.context() as m:  # saved before the rule
        without_the_rule(m)
        with pool.connection() as c:
            cid = claims.claim(c, me, PAGE, rng=random.Random(0))["id"]
            for i, (reg, typed) in enumerate(
                ((SPLIT, LOWER), (AGREED, "Ղուկ. ժԲ. 8."), (PLAIN, "Սկիզբն"))
            ):
                claims.save(
                    c,
                    me,
                    cid,
                    reg,
                    client_id=f"00000000-0000-0000-0000-00000000000{i}",
                    text=typed,
                    status="invalid" if reg == PLAIN else "done",
                )
            stored = c.execute("SELECT text FROM submission ORDER BY id").fetchall()
            assert stored[0]["text"] == OLD
            assert c.execute("SELECT count(*) AS n FROM alert").fetchone()["n"] == 1
    with pool.connection() as c:
        cli.refold(c, loaded, apply=True)
        pkg = claims.package(c, me, cid)
        saved = {ln["region"]: ln["saved"]["text"] for ln in pkg["lines"] if ln.get("saved")}
        assert saved[SPLIT] == tx.fold(UPPER) and saved[AGREED] == "Ղուկ․ ԺԲ․ 8․"
        # a case-only difference from the machine text is no change on an audit line
        assert adjudicate.items(c) == []
        # the export's final text and the submissions it publishes
        st = ex.read_state(c)
        finals = {
            r["region"]: ex.final(r, st.subs.get(r["region"], []), [], st.package.get(r["region"]))
            for r in st.regions
        }
        assert finals[SPLIT] == {"text": tx.fold(UPPER), "status": "single"}
        assert [s["raw_text"] for s in st.subs[SPLIT]] == [LOWER]
        # a save now, case-only off the gold answer, raises no alert
        claims.save(
            c,
            me,
            cid,
            AGREED,
            client_id="00000000-0000-0000-0000-000000000009",
            text="Ղուկ. ժբ. 8.",
        )
        assert c.execute("SELECT count(*) AS n FROM alert").fetchone()["n"] == 1


# ------------------------------------------------------------------ plants


CEILING = cli.REPO / "data" / "ocr_predictions" / "ceiling"
TRIO_FILES = ("corr-gemini-4-v4+rules", "corr-opus-5.5-v4-all+rules", "corr-gpt-6.2-v4+rules")


def test_the_rule_never_undoes_a_plant(monkeypatch) -> None:
    """On every committed ceiling reading the rule can touch (a digit or ``Սաղ``), every
    place of every plant type: the save that keeps the plant and the one that puts the
    reading back are scored the same with the rule as without it (``score_plants`` folds
    the save). No plant is a change of case alone, so the fold can't undo one."""
    assert all(a.lower() != b.lower() for a, bs in plants.CONFUSABLE.items() for b in bs)
    texts = {
        tx.fold(t)
        for f in TRIO_FILES
        for t in json.loads((CEILING / f"{f}.json").read_text(encoding="utf-8"))["lines"].values()
        if t and re.search(r"[0-9]|Սաղ", t)
    }
    cases = []
    for p in texts:
        for kind, places in plants._places(p).items():
            for pos, original, changes in places:
                for change in changes:
                    plant = plants.Plant(kind, pos, original, change)
                    cases.append((plant.apply(p), plant, p))

    def scores() -> list[tuple[bool, bool]]:
        return [
            (plants.caught(shown, pl, tx.fold(shown)), plants.caught(shown, pl, tx.fold(p)))
            for shown, pl, p in cases
        ]

    with_rule = scores()
    monkeypatch.setattr(tx, "chapter_numerals", lambda t: t)
    assert len(texts) > 1000 and len(cases) > 10_000
    assert with_rule == scores()


# ------------------------------------------------------------------ typed answers


@pytest.mark.skipif(not tr.TRANSCRIPTIONS_DIR.is_dir(), reason="needs grabar-ocr-private")
def test_the_rule_changes_no_typed_answer(monkeypatch) -> None:
    """Stage 1's gate (counts only): no typed answer's fold changes under the rule."""
    root = tr.transcriptions_dir()
    texts = []
    for task in ("ceiling", "testset", "gpt-check"):
        for path in sorted((root / task).rglob("*.json")):
            recs = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(recs, dict):
                texts += [
                    r["text"]
                    for r in recs.values()
                    if isinstance(r, dict) and isinstance(r.get("text"), str)
                ]
    new = [tx.fold(t) for t in texts]
    monkeypatch.setattr(tx, "chapter_numerals", lambda t: t)
    changed = sum(a != tx.fold(t) for a, t in zip(new, texts))
    assert texts and changed == 0, f"{changed} of {len(texts)} typed answers change"
