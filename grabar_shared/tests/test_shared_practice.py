"""The practice keys' verify file (grabar_shared.practice): the key version, the format
check, and which key lines are still unverified."""

from __future__ import annotations

import hashlib
import json

import pytest
from grabar_shared import practice as pv

R1, R2 = "p497/" + "a" * 16, "p497/" + "b" * 16


def rec(region: str = R1, text: str = "Ա", verdict: str = "agree", note: str = "", **kw) -> dict:
    return {"region": region, "key_sha256": pv.key_version(text), "verdict": verdict,
            "note": note, "at": "2026-12-08T10:00:00+00:00", **kw}


def file(*records: object, page: int = 497, head: object = None) -> str:
    rows = [head if head is not None else pv.header(page), *records]
    return "".join((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n"
                   for r in rows)


def test_key_version_is_the_sha256_of_the_stored_text() -> None:
    assert pv.key_version("Ա") == hashlib.sha256("Ա".encode()).hexdigest()
    assert pv.key_version("Ա.") != pv.key_version("Ա․")  # not folded: any retype counts


def test_a_good_file_parses() -> None:
    records, errors = pv.parse(file(rec(), rec(R2, "Բ", "key-wrong", "the print shows Գ")), 497)
    assert errors == [] and [r["region"] for r in records] == [R1, R2]


@pytest.mark.parametrize(
    "bad, error",
    [
        ({k: v for k, v in rec().items() if k != "at"}, "missing at"),
        (rec(extra=1), "unknown field(s) extra"),
        (rec("p497.003"), "is not p<N>/<16 hex>"),
        (rec("p610/" + "c" * 16), "is not on page 497"),
        ({**rec(), "key_sha256": "abc"}, "64 lowercase hex"),
        (rec(verdict="maybe"), "is not one of agree, key-wrong, unsure"),
        (rec(verdict="key-wrong"), "verdict key-wrong needs a note"),
        (rec(verdict="unsure", note="  "), "verdict unsure needs a note"),
        ({**rec(), "note": None}, "note is not a string"),
        ({**rec(), "at": "2026-12-08T10:00:00"}, "has no time zone"),
        ({**rec(), "at": "yesterday"}, "is not an ISO 8601 time"),
        ({**rec(), "at": 5}, "is not an ISO 8601 time"),
        ([1], "not a JSON object"),
    ],
)
def test_format_errors_name_their_line(bad: object, error: str) -> None:
    records, errors = pv.parse(file(rec(), bad), 497)
    assert len(errors) == 1 and errors[0].startswith("line 3: ") and error in errors[0]
    assert records == [rec()]  # only the records that pass


@pytest.mark.parametrize("bad", [{"verdict": "agree"}, [1, 2], {"region": R1}, "5"])
def test_malformed_records_are_dropped_so_unverified_never_crashes(bad: object) -> None:
    records, errors = pv.parse(file(rec(), bad), 497)
    assert errors and records == [rec()]
    assert pv.unverified([R1, R2], {R1: "Ա"}, records) == {R2: "not typed"}


def test_header_and_json_errors() -> None:
    assert "header" in pv.parse(file(rec(), page=610), 497)[1][0]  # another page's file
    assert pv.parse(file(rec(), head={"format": "x"}), 497)[1][0].startswith("line 1: header")
    assert pv.parse(file("{not json"), 497)[1] == ["line 2: not JSON (Expecting property name "
                                                   "enclosed in double quotes)"]
    assert pv.parse("", 497)[1] == ["empty file: no header"]


def test_unverified_says_why_and_the_last_verdict_counts() -> None:
    regions, key = [R1, R2], {R1: "Ա", R2: "Բ"}
    assert pv.unverified(regions, key, []) == {R1: "no verdict", R2: "no verdict"}
    assert pv.unverified(regions, key, [rec(), rec(R2, "Բ")]) == {}
    # the key line was retyped after its verdict
    assert pv.unverified(regions, {R1: "Ա։", R2: "Բ"}, [rec(), rec(R2, "Բ")]) == {R1: "stale"}
    assert pv.unverified(regions, key, [rec(), rec(R2, "Բ", "unsure", "faint")]) == {R2: "unsure"}
    assert pv.unverified(regions, key, [rec(), rec(R2, "Բ"), rec(R2, "Բ", "key-wrong", "Գ")]) == {
        R2: "key-wrong"}
    assert pv.unverified(regions, key, [rec(), rec(R2, "Բ", "key-wrong", "Գ"), rec(R2, "Բ")]) == {}
    # a verdict on a region the page no longer has (the line was reshaped) is ignored
    assert pv.unverified([R1], {R1: "Ա"}, [rec(), rec(R2, "Բ", "key-wrong", "Գ")]) == {}


def test_a_line_missing_from_the_key_is_not_typed_whatever_its_verdict() -> None:
    assert pv.unverified([R1, R2], {R1: "Ա"}, [rec(), rec(R2, "Բ")]) == {R2: "not typed"}
