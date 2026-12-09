"""dev/ocr_eval/tiers.py: the typed lines sorted into the accuracy tiers, on a made-up
bundle and answers (no private checkout), and its counts file checked against the plan."""

from __future__ import annotations

import json
from pathlib import Path

from dev.ocr_eval import tiers

HEADER = {"format": "labeler-seed", "version": 3, "layout": "review-2026", "page": 1,
          "engines": ["argon"], "raw": ["paddle-calfa-tiny"],
          "groups": {"from": "freeze", "freeze": "f.json", "freeze_sha256": "abc"}}
LINES = [  # line id, group, prefill, the raw engine's reading
    ("p1.001", "consensus", "դկ․ Որ զամենազօր։", "դկ․ Որ զամենազօր։"),
    ("p1.002", "consensus", "միջոցդ իբրու անշարժք․", "միջոցդ իբրու անշարժ"),
    ("p1.003", "flagged", "Առաւօտու աստուածաին", "Առաւօտու աստուածային"),
    ("p1.004", "flagged", "գկ․ Խոր", "դկ․ Խոր"),
] + [(f"p1.{n:03}", "consensus", "աստուածային փառաց", "աստուածային փառաց")
     for n in range(5, 9)]
REFS = {
    "p1.001": "դկ․ Որ զամենազօր։",  # right
    "p1.002": "միջոցդ իբրու անշարժք,",  # a comma read as a dot: edition only
    "p1.003": "Առաւօտու աստուածային",  # a dropped letter the book vouches for
    "p1.004": "դկ․ Խոր",  # a tone code
}


def bundle(tmp_path: Path) -> Path:
    rows = [HEADER] + [
        {"region": f"p1/{i}", "line_id": i, "group": g, "prefill": p,
         "readings": {"argon": p, "paddle-calfa-tiny": r}}
        for i, g, p, r in LINES
    ]
    (tmp_path / "page_001.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return tmp_path


def test_the_typed_lines_per_group_and_reader(tmp_path: Path) -> None:
    b = bundle(tmp_path)
    lex, lines = tiers.lexicon(b)
    assert lines == len(LINES)
    groups, readers, missing = tiers.sort_typed(b, REFS, lex)
    assert missing == 0
    assert groups == {
        "consensus": {"typed": 2, "wrong": {"edition": 1, "search": 0, "reading": 0}},
        "flagged": {"typed": 2, "wrong": {"edition": 2, "search": 2, "reading": 1}},
    }
    assert readers["argon"]["wrong"] == {"edition": 3, "search": 2, "reading": 1}
    # the raw reading drops a word's last letter: wrong at every tier
    assert readers["paddle-calfa-tiny"]["wrong"] == {"edition": 1, "search": 1, "reading": 1}


def test_its_counts_must_give_the_plans_stage_0_rates(tmp_path: Path) -> None:
    groups = {"consensus": {"typed": 166, "wrong": {"edition": 3, "search": 1, "reading": 1}},
              "flagged": {"typed": 42, "wrong": {"edition": 4, "search": 4, "reading": 4}}}
    plan = {"layout": "review-2026", "cycle": "cycle1",
            "stage0": {"consensus": {"wrong_rate": 0.0181}, "flagged": {"wrong_rate": 0.0952}}}
    assert tiers.check(plan, groups) == []
    plan["stage0"]["flagged"]["wrong_rate"] = 0.1
    assert tiers.check(plan, groups) == [
        "flagged: edition 4 of 42 = 0.0952, the plan's stage-0 rate is 0.1"]
    rec = tiers.record(plan, groups, 14127, {"freeze": "f.json", "freeze_sha256": "abc"})
    assert (rec["format"], rec["version"], rec["tiers"]) == (
        "grabar-ocr accuracy tiers", 1, ["edition", "search", "reading"])
    assert rec["stage0"] == groups


def test_the_committed_file_is_the_commands_record() -> None:
    repo = Path(__file__).resolve().parents[1]
    f = json.loads((repo / "data/audit/review-2026-cycle1-tiers.json").read_text())
    plan = json.loads((repo / "data/audit/review-2026-cycle1.json").read_text())
    assert tiers.check(plan, f["stage0"]) == []
    assert f == tiers.record(plan, f["stage0"], f["lexicon_lines"], f["freeze"])
