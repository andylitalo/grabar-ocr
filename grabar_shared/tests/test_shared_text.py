"""The text rules (docs/phase_12_hosted_labeler.md, "Text rules"), on the doc's own
examples and on the committed ceiling corrector output."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from grabar_shared import text
from grabar_shared.text import ALLOWED, fold, needs_review, unlisted

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("raw, stored", [
    # every printed dot, also in abbreviations and after digits
    ("Ս. Ղուկ. Բ. 8.", "Ս․ Ղուկ․ Բ․ 8․"),
    # the Armenian full stop and the apostrophe of ՚ի
    ("աստուած:", "աստուած։"),
    ("'ի տաճարին", "՚ի տաճարին"),
    # the line-end word break, from each hyphen, right after a letter
    ("Սկիզբն աւետա-", "Սկիզբն աւետա֊"),
    ("Սկիզբն աւետա‐", "Սկիզբն աւետա֊"),
    ("Սկիզբն աւետա֊", "Սկիզբն աւետա֊"),
    ("Սկիզբն աւետա-  ", "Սկիզբն աւետա֊"),  # trailing spaces trimmed first
    # the punctuation dash: em, en, and `-` after a space, punctuation or the line start
    ("Հիպերիքեանց, — և", "Հիպերիքեանց, — և"),
    ("Հիպերիքեանց, – և", "Հիպերիքեանց, — և"),
    ("Հիպերիքեանց, - և", "Հիպերիքեանց, — և"),
    ("- և Գրիգորի", "— և Գրիգորի"),
    ("- - -", "— — —"),
    ("Պահ.-", "Պահ․—"),
    # any other `-` is not folded (the four misreads in the OCR)
    ("լման ա-ա։", "լման ա-ա։"),
    ("Ե- զայլսն տես", "Ե- զայլսն տես"),
    ("Տես մինչե- ՚ի", "Տես մինչե- ՚ի"),
    # `,` is never folded, and `՝` stays a different mark
    ("Պետրոսի, Պօղոսի՝", "Պետրոսի, Պօղոսի՝"),
    # NFC, zero-width characters, non-breaking spaces, runs of spaces
    ("ա​բ  գ⁠", "աբ գ"),
    ("  Ա   Բ  ", "Ա Բ"),
    ("ՌՅԿԴ =1364", "ՌՅԿԴ =1364"),
])
def test_fold(raw: str, stored: str) -> None:
    assert fold(raw) == stored
    assert fold(stored) == stored  # idempotent


def test_fold_nfc() -> None:
    decomposed = "é"  # not Armenian, but NFC still applies
    assert fold(decomposed) == "é"


def test_allowlist() -> None:
    assert all(c in ALLOWED for c in "ԱՖաֆև՚՛՜՝՞՟։֊․—«»(),=0123456789 ")
    assert {c for c in ALLOWED if not ("Ա" <= c <= "Ֆ" or "ա" <= c <= "և")} \
        == set("՚՛՜՝՞՟։֊․—«»(),=0123456789 ")
    for c in "+-‐–―'.:*Soa’":
        assert c not in ALLOWED


def test_unlisted_names_each_character() -> None:
    assert unlisted(fold("SoԵց 604")) == [(0, "S"), (1, "o")]  # Latin look-alikes
    assert unlisted(fold("Ե- զայլսն")) == [(1, "-")]
    assert unlisted(fold("Ա+Բ")) == [(1, "+")]
    assert unlisted(fold("Ս. Ղուկ. Բ. 8.")) == []
    assert text.describe("-") == "'-' U+002D HYPHEN-MINUS"


def test_pativ_is_allowed_and_flagged() -> None:
    assert unlisted("Ա՟") == []
    assert needs_review("Ա՟")
    assert not needs_review("Ա՚")


def test_char_map_is_context_free_part_of_fold() -> None:
    """What the browser applies as the labeler types is a subset of ``fold``: folding
    first with ``CHAR_MAP`` changes nothing ``fold`` wouldn't."""
    for raw, folded in text.CHAR_MAP.items():
        assert fold(f"Ա{raw}Բ") == f"Ա{folded}Բ"
        assert folded in ALLOWED


def test_ceiling_corrector_output() -> None:
    """The seeding report's check on the committed ceiling output (v4 + `՚ի` rule, 8,556
    lines): the lines that still fail after folding. Every one is a misread, not a rule
    gap, apart from ``―`` (U+2015) read for the punctuation dash on p559."""
    path = REPO_ROOT / "data" / "ocr_predictions" / "ceiling" / "corr-gemini-3.1-pro-v4+rules.json"
    lines = json.loads(path.read_text(encoding="utf-8"))["lines"]
    failing = {r: sorted({c for _, c in unlisted(fold(t))})
               for r, t in lines.items() if t and unlisted(fold(t))}
    assert len(lines) == 8556
    assert failing == {
        "p486/632b497291983994": ["-"],   # ա-ա
        "p520/7fc301fa05ea6632": ["o"],   # Latin o in ծoն
        "p559/89b962880755c0d8": ["―"],   # , ― և
        "p559/ddbdbe0665e25cb1": ["―"],   # , ― եւ
        "p593/138ba91292935cc8": ["-"],   # Ե- զայլսն
        "p598/136469c4a1707cf3": ["-"],   # մինչե- ՚ի
        "p629/4fb3de2c804404a9": ["-"],   # Ե- զայլսն
    }
