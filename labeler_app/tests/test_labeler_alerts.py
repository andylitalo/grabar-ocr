"""The alert's log line and its one-sentence ``summary`` (docs/phase_12_hosted_labeler.md,
"Contributors" and "Cloud", "Alerts"; maintainer, 2026-12-08): the email's subject names
the person by first name and id, never an email, with the page and the counts."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from labeler_fixtures import region

from labeler import claims

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


def test_a_plant_miss_alert() -> None:
    s = claims.alert_summary(
        "plant misses", 1, "Andy", 488, "484", {"claim": 7, "misses": 4, "of": 20}
    )
    assert s == "Andy (contributor 1) missed 4 of the last 20 plants — p488 (printed 484)"


def test_a_gold_disagreement_alert() -> None:
    s = claims.alert_summary(
        "gold disagreement", 1, "Andy", 488, "484", {"claim": 7, "region": "p488/ab"},
        line_id="p488.012",
    )
    assert s == (
        "Andy (contributor 1): a save disagrees with a gold line — p488 (printed 484), "
        "line p488.012"
    )


def test_a_page_released_twice_alert() -> None:
    s = claims.alert_summary(
        "page released twice", 1, "Andy", 488, "484", {"pass": "A", "releases": 2}
    )
    assert s == "Andy (contributor 1) released p488 (printed 484), now released twice in pass A"
    s = claims.alert_summary(
        "page released twice", 2, "Bob", 488, None, {"pass": "B", "releases": 3}
    )
    assert s == "Bob (contributor 2) released p488, now released 3 times in pass B"


def test_a_practice_set_failed_alert() -> None:
    """Every failed set alerts (maintainer, 2026-12-15), saying what comes next."""
    detail = {"practice_set": 9, "n": 1, "new_errors": 1, "plants": 4, "caught": 2}
    s = claims.alert_summary("practice set failed", 4, "Ani", 497, "493", detail)
    assert s == (
        "Ani (contributor 4) didn't pass practice set 1 (1 new error, 2 of 4 planted "
        "mistakes found); a new set comes next"
    )
    s = claims.alert_summary(
        "practice set failed", 4, "Ani", 497, "493",
        detail | {"n": 2, "new_errors": 0, "caught": 1, "no_pages_left": True},
    )
    assert s == (
        "Ani (contributor 4) didn't pass practice set 2 (0 new errors, 1 of 4 planted "
        "mistakes found); no practice pages left for a new set"
    )
    s = claims.alert_summary(
        "practice set failed", 4, "Ani", 497, "493", detail | {"n": 3, "blocked": True}
    )
    assert s.endswith("; blocked after 3 sets")


def test_a_practice_key_disputed_alert() -> None:
    s = claims.alert_summary(
        "practice key disputed", 4, "Ani", 497, "493",
        {"practice_attempt": 9, "region": "p497/ab"}, line_id="p497.012",
    )
    assert s == "Ani (contributor 4) flagged a practice key as wrong — p497 (printed 493), line p497.012"


def test_a_missing_first_name_and_an_unknown_kind() -> None:
    detail = {"claim": 7, "misses": 2, "of": 20}
    for name in (None, "", "  "):
        s = claims.alert_summary("plant misses", 5, name, 488, "484", detail)
        assert s == "Contributor 5 missed 2 of the last 20 plants — p488 (printed 484)"
    assert claims.alert_summary("something new", None, None, None, None, {}) == (
        "Someone: something new"
    )


def test_a_summary_stays_well_under_the_subject_limit() -> None:
    """Cloud Monitoring cuts a subject at 255 bytes after filling in the variables; the
    policy's subject is ``labeler: `` and the summary. A long name is capped."""
    name = "Աստուածատուր " * 10
    s = claims.alert_summary(
        "practice set failed", 123456, name, 643, "639",
        {"practice_set": 99999, "n": 3, "new_errors": 120, "plants": 12, "caught": 0,
         "blocked": True},
    )
    assert len(("labeler: " + s).encode()) < 200
    assert "\n" not in s
    # a provisional contributor's check (second_book.md, section 4): failed, with many
    # pages done, and open past the bound
    for kind, detail in (
        ("provisional check failed", {"book": "chashots", "checked": 4, "caught": 1, "of": 4,
                                      "pages": [{"page": 600 + i} for i in range(120)]}),
        ("provisional check open", {"book": "chashots", "pages": 120, "checked": 3,
                                    "caught": 0, "of": 4, "bound": 6}),
    ):
        s = claims.alert_summary(kind, 123456, name, None, None, detail)
        assert s.startswith("Աստուածատուր") and "chashots" in s, s
        # a failed check names the requeue command, so with the longest name, a 6-digit id
        # and 120 pages it passes 200 bytes (231): still under the limit itself
        bound = 255 if kind == "provisional check failed" else 200
        assert len(("labeler: " + s).encode()) < bound, (kind, len(("labeler: " + s).encode()))
        assert "\n" not in s


def test_the_log_line_carries_the_summary_and_no_email(pool, seeded, caplog) -> None:
    """Through ``claims.alert``: the first name from the contributor table, the printed
    number from the page table, the line id from the region; never an email."""
    with pool.connection() as c:
        alice = c.execute("SELECT id FROM contributor WHERE uid = 'alice'").fetchone()["id"]
        c.execute("UPDATE contributor SET first_name = '' WHERE uid = 'bob'")
        bob = c.execute("SELECT id FROM contributor WHERE uid = 'bob'").fetchone()["id"]
        printed = c.execute("SELECT page_number FROM page WHERE page = 520").fetchone()
        line = c.execute(
            "SELECT line_id FROM region WHERE region = %s", (region(520, 1),)
        ).fetchone()["line_id"]
        with caplog.at_level(logging.WARNING, logger="labeler"):
            claims.alert(
                c, "gold disagreement", alice, "tonatsoyts", 520,
                {"claim": 1, "region": region(520, 1)},
            )
            claims.alert(
                c, "page released twice", bob, "tonatsoyts", 521, {"pass": "A", "releases": 2}
            )
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "labeler"]
    assert [x["alert"] for x in lines] == ["gold disagreement", "page released twice"]
    assert lines[0]["summary"] == (
        f"Alice (contributor {alice}): a save disagrees with a gold line — "
        f"p520 (printed {printed['page_number']}), line {line}"
    )
    assert lines[0]["contributor"] == alice and lines[0]["region"] == region(520, 1)
    assert lines[1]["summary"].startswith(f"Contributor {bob} released p521")
    assert all("@" not in json.dumps(x) for x in lines)


def test_the_policy_puts_the_summary_in_the_subject() -> None:
    policy = json.loads((DEPLOY / "alert_log_policy.json").read_text())
    extract = policy["conditions"][0]["conditionMatchedLog"]["labelExtractors"]
    assert extract["summary"] == "EXTRACT(jsonPayload.summary)"
    assert extract["contributor"] == "EXTRACT(jsonPayload.contributor)"
    assert set(extract) == {"kind", "contributor", "summary"}
    doc = policy["documentation"]
    assert doc["subject"] == "labeler: ${log.extracted_label.summary}"
    assert "https://ocr.andylitalo.com/admin.html#c${log.extracted_label.contributor}" in (
        doc["content"]
    )
    assert "${log.extracted_label.summary}" in doc["content"]
