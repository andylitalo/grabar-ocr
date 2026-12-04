"""The capital check (dev/ocr_eval/capitals.py) and its committed file."""

from __future__ import annotations

import hashlib
from collections import Counter

from grabar_shared import capitals as caps

from dev.ocr_eval import capitals, common


def test_capital_row_takes_each_readers_letter_and_the_status() -> None:
    entry = {"region": "p520/0", "id": "p520.001", "kind": "day_heading", "initial": None}
    row = capitals.capital_row(
        entry, {"tess-calfa-n": "6․ ՀԻՆԳ", "paddle-calfa-tiny": "6 ՀԻՆԳ", "draft": "6․ ՀԻՆԳ"}
    )
    assert row["letters"] == {"tess-calfa-n": "Հ", "paddle-calfa-tiny": "Հ", "draft": "Հ"}
    assert row["status"] == "agreed" and row["typed"] is None
    lost = capitals.capital_row(entry, {"tess-calfa-n": "Երկ", "paddle-calfa-tiny": "րկ"})
    assert lost["letters"]["paddle-calfa-tiny"] is None and lost["status"] == "flagged"
    typed = capitals.capital_row({**entry, "initial": "Ե"}, {"tess-calfa-n": "Բ", "draft": "Եկ"})
    assert typed["status"] == "typed" and typed["typed"] == "Ե"
    # a typed capital the draft doesn't give: a digit in its place, or none at all
    for draft in ("1 Կիւրակէին", "յԱստուած"):
        row = capitals.capital_row({**entry, "initial": "Ի"}, {"draft": draft})
        assert row["status"] == "flagged"


def test_the_committed_file_covers_the_list_with_the_rules_statuses() -> None:
    header, rows = capitals.read()
    assert header["list"]["sha256"] == hashlib.sha256(common.DROP_CAPS.read_bytes()).hexdigest()
    listed = capitals.drop_cap_list()
    assert [r["region"] for r in rows] == [e["region"] for e in listed]
    assert [r["typed"] for r in rows] == [e.get("initial") or None for e in listed]
    for r in rows:
        assert r["status"] == caps.status({**r["letters"], caps.TYPED: r["typed"]})
    assert Counter(r["status"] for r in rows) == {"typed": 120, "agreed": 279, "flagged": 45}
    tess = header["readers"]["tess-calfa-n"]
    assert (
        tess["crop"] == "orig"
        and tess["sha256"] == hashlib.sha256(capitals.TESS_ORIG.read_bytes()).hexdigest()
    )


def test_the_score_reports_the_typed_capitals() -> None:
    header, rows = capitals.read()
    entries = {e["region"]: e for e in capitals.drop_cap_list()}
    text = capitals.score(rows, {}, entries, header)
    assert "| all | 120 | 279 | 45 | 444 |" in text
    assert "**agreed** on 89, wrong on 0" in text
