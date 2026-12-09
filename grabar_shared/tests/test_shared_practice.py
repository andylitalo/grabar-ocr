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


# --- poorly printed letters (worn_<N>.jsonl) ----------------------------------------------


W1, W2 = "p530/" + "a" * 16, "p530/" + "b" * 16  # not a practice page


def worn(region: str = W1, text: str = "բազմոց", at: int = 2, intended: str = "զ",
         looks_like: str = "ղ", **kw) -> dict:
    return {"region": region, "key_sha256": pv.key_version(text), "at": at,
            "intended": intended, "looks_like": looks_like, "note": "",
            "at_time": "2026-12-08T10:00:00+00:00", **kw}


def worn_file(*records: object, page: int = 530) -> str:
    return file(*records, page=page, head=pv.worn_header(page))


def test_a_good_worn_file_parses() -> None:
    records, errors = pv.parse_worn(worn_file(worn(), worn(W2, "գիրք", 0, "գ", "դ")), 530)
    assert errors == [] and [r["region"] for r in records] == [W1, W2]
    assert pv.worn_places(records) == {
        W1: [{"at": 2, "intended": "զ", "looks_like": "ղ"}],
        W2: [{"at": 0, "intended": "գ", "looks_like": "դ"}]}


@pytest.mark.parametrize(
    "bad, error",
    [
        ({k: v for k, v in worn().items() if k != "looks_like"}, "missing looks_like"),
        (worn(verdict="agree"), "unknown field(s) verdict"),
        (worn("p531/" + "c" * 16), "is not on page 530"),
        (worn(at=-1), "is not an offset"),
        (worn(at=True), "is not an offset"),
        (worn(at="2"), "is not an offset"),
        (worn(intended="z"), "intended 'z' is not one Armenian letter"),
        (worn(looks_like="ղղ"), "looks_like 'ղղ' is not one Armenian letter"),
        (worn(looks_like="զ"), "looks_like is the intended letter"),
        (worn(intended=["զ"]), "intended ['զ'] is not one Armenian letter"),
        (worn(looks_like={"a": 1}), "looks_like {'a': 1} is not one Armenian letter"),
        (worn(intended=None), "intended None is not one Armenian letter"),
        ({**worn(), "note": 1}, "note is not a string"),
        ({**worn(), "at_time": "2026-12-08"}, "has no time zone"),
    ],
)
def test_worn_format_errors_name_their_line(bad: object, error: str) -> None:
    records, errors = pv.parse_worn(worn_file(worn(), bad), 530)
    assert len(errors) == 1 and errors[0].startswith("line 3: ") and error in errors[0]
    assert records == [worn()]


def test_a_worn_file_has_its_own_header_and_one_record_a_place() -> None:
    assert "header" in pv.parse_worn(file(worn()), 530)[1][0]  # a verify header
    assert pv.parse_worn(worn_file(worn(), worn(note="again")), 530)[1] == [
        f"two records at {W1} offset 2"]
    assert pv.parse_worn(worn_file(worn(), worn(at=4, intended="մ")), 530)[1] == []


def test_worn_problems_check_the_key_under_todays_rules() -> None:
    assert pv.worn_problems({W1: "բազմոց"}, [worn()]) == []
    assert pv.worn_problems({}, [worn()]) == [(W1, "worn letter at 2: not typed")]
    assert pv.worn_problems({W1: "բազմոցի"}, [worn()]) == [(W1, "worn letter at 2: stale")]
    assert pv.worn_problems({W1: "բազմոց"}, [worn(at=3, intended="զ")]) == [
        (W1, "worn letter at 3: the key has մ there, not զ")]
    assert pv.worn_problems({W1: "բազմոց"}, [worn(at=9)]) == [
        (W1, "worn letter at 9: the key has nothing there, not զ")]
    # the offset counts in the key as shown: the ՚ի rule puts ՚ before a standalone ի
    key = "ի բազմոց"
    assert pv.worn_problems({W1: key}, [worn(text=key, at=5)]) == []  # ՚ի բազմոց: զ at 5
    assert pv.worn_problems({W1: key}, [worn(text=key, at=4)]) == [  # its offset as typed
        (W1, "worn letter at 4: the key has ա there, not զ")]
