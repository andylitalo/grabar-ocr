"""The text rules (docs/phase_12_hosted_labeler.md, "Text rules"), on the doc's own
examples and on the committed ceiling corrector output."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from grabar_shared import text
from grabar_shared.text import ALLOWED, fold, needs_review, unlisted

REPO_ROOT = Path(__file__).resolve().parents[2]


FOLDS = [
    # every printed dot, also in abbreviations and after digits
    ("Ս. Ղուկ. Բ. 8.", "Ս․ Ղուկ․ Բ․ 8․"),
    # the Armenian full stop and the apostrophe of ՚ի
    ("աստուած:", "աստուած։"),
    ("'ի տաճարին", "՚ի տաճարին"),
    ("’ի տաճարին", "՚ի տաճարին"),  # U+2019
    ("Ա\u00adԲ", "ԱԲ"),  # the soft hyphen is removed
    # the line-end word break, from each hyphen, right after a letter
    ("Սկիզբն աւետա-", "Սկիզբն աւետա֊"),
    ("Սկիզբն աւետա‐", "Սկիզբն աւետա֊"),
    ("Սկիզբն աւետա֊", "Սկիզբն աւետա֊"),
    ("Սկիզբն աւետա-  ", "Սկիզբն աւետա֊"),  # trailing spaces trimmed first
    # the punctuation dash: em, en, and `-` after a space, punctuation or the line start
    ("Հիպերիքեանց, — և", "Հիպերիքեանց, — և"),
    ("Հիպերիքեանց, – և", "Հիպերիքեանց, — և"),
    ("Հիպերիքեանց, ― և", "Հիպերիքեանց, — և"),  # U+2015, read on p559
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
    ("ա\u2007բ\u202fգ", "ա բ գ"),
    ("  Ա   Բ  ", "Ա Բ"),
    ("ՌՅԿԴ =1364", "ՌՅԿԴ =1364"),
    # chapter numerals in a citation are capitals (maintainer, 2026-12-06)
    ("Մարգարէ Զաքար. ժԱ. 11. Եւ ծա-", "Մարգարէ Զաքար․ ԺԱ․ 11․ Եւ ծա֊"),
    ("Աւետարան Մարկ. ժԵ. 1.", "Աւետարան Մարկ․ ԺԵ․ 1․"),
]

CHAPTERS = [
    # before `. <verse>.`, with or without a space, and at the line start
    ("Զաքար. ժԱ. 11.", "Զաքար․ ԺԱ․ 11․"),
    ("Կորն.ա.3.", "Կորն․Ա․3․"),
    ("ժդ. 1. Եւ", "ԺԴ․ 1․ Եւ"),
    ("Եսայ. Իթ. 11.", "Եսայ․ ԻԹ․ 11․"),
    # after `վ.`, the verse with no dot after it
    ("վ. ժԴ. 6:", "վ․ ԺԴ․ 6։"),
    ("վ.ժբ. 4 պսակ", "վ․ԺԲ․ 4 պսակ"),
    # a psalm's number, after `Սաղ.` or `Սաղմոս`
    ("Սաղ. իզ. Լուր", "Սաղ․ ԻԶ․ Լուր"),
    ("Սաղմոս ճժէ.", "Սաղմոս ՃԺԷ․"),
    ("Սաղ Ձէ. Եդին", "Սաղ ՁԷ․ Եդին"),
    # left alone: an ordinal, the abbreviation կց (no Ց), a tone code, a word whose
    # letters aren't a numeral's, a word too long, a mistyped numeral, the ՚ի
    ("բ. Կորն. ա. 3.", "բ․ Կորն․ Ա․ 3․"),
    ("Սաղ. կց. Քեզ", "Սաղ․ կց․ Քեզ"),
    ("Սաղմոսն. 3.", "Սաղմոսն․ 3․"),
    ("ձայն բձ. 3.", "ձայն բձ․ 3․"),
    ("Համբ. 43.", "Համբ․ 43․"),
    ("ի ժամ. 3.", "՚ի ժամ․ 3․"),
    ("ժամանակին. 12.", "ժամանակին․ 12․"),
    ("վ. ժէԷ. 13.", "վ․ ժէԷ․ 13․"),
    ("'ի. 3.", "՚ի․ 3․"),
    ("Մատթ. 5.", "Մատթ․ 5․"),
    # left alone: no verse follows (a year, a day number, a numeral in a sentence)
    ("ռյկդ =1364", "ռյկդ =1364"),
    ("ամսոյ ժա. Տօն", "ամսոյ ժա․ Տօն"),
    ("Կորն. ա. Այլ", "Կորն․ ա․ Այլ"),
]


@pytest.mark.parametrize("raw, want", CHAPTERS)
def test_chapter_numerals_are_capitals(raw: str, want: str) -> None:
    assert text.normalize(raw) == want
    assert text.normalize(want) == want  # idempotent
    assert fold(fold(raw)) == fold(raw)


def test_a_numeral_is_written_with_falling_places() -> None:
    assert text.NUMERALS[0] == "Ա" and text.NUMERALS[-1] == "Ռ" and len(text.NUMERALS) == 28
    assert "Ց" not in text.NUMERALS
    for word in ("Ա", "ԺԱ", "ժա", "ՃԾ", "ՃԽԷ", "ՌՅԿԴ", "Մ"):
        assert text.numeral(word)
    for word in ("ժամ", "այն", "բձ", "ԺԺԱ", "ԱԺ", "կց", "Համբ"):
        assert not text.numeral(word)


def test_a_standalone_i_before_a_verse_is_the_numeral() -> None:
    """The fold comes before the ``՚ի`` rule: ``ի․ 3․`` is the chapter Ի, and an
    apostrophe already typed keeps its ի (not a word of its own)."""
    assert text.normalize("ի. 3.") == "Ի․ 3․"
    assert text.normalize("՚ի. 3.") == "՚ի․ 3․"


@pytest.mark.parametrize("raw, stored", FOLDS)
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


@pytest.mark.parametrize("raw, stored", FOLDS)
def test_char_map_is_part_of_fold(raw: str, stored: str) -> None:
    """What the browser applies as the labeler types is part of ``fold``: applying
    ``CHAR_MAP`` first changes nothing ``fold`` gives."""
    assert fold(raw.translate(str.maketrans(text.CHAR_MAP))) == fold(raw)


def test_char_map_targets_are_allowed() -> None:
    for raw, folded in text.CHAR_MAP.items():
        assert fold(f"Ա{raw}Բ") == f"Ա{folded}Բ"
        assert folded in ALLOWED


APOSTROPHE_I = [
    # the preposition standing alone: at the line start or end, before a space or a mark
    ("ի վերդ ես։", "՚ի վերդ ես։"),
    ("Կուսին ի յԱննայէ", "Կուսին ՚ի յԱննայէ"),
    ("մնայ ի", "մնայ ՚ի"),
    ("ի", "՚ի"),
    ("ա ի։ բ", "ա ՚ի։ բ"),
    ("ա ի, բ", "ա ՚ի, բ"),
    ("ա ի՝ բ", "ա ՚ի՝ բ"),
    ("ա ի. բ", "ա ՚ի. բ"),  # the dot unfolded (Phase 11's outputs)
    ("ա ի․ բ", "ա ՚ի․ բ"),  # and folded (the labeler's texts)
    ("ի ի", "՚ի ՚ի"),
    # already there, or not the preposition
    ("Կուսին ՚ի յԱննայէ", "Կուսին ՚ի յԱննայէ"),
    ("Ի ՚ի Ի", "Ի ՚ի Ի"),  # capital Ի: the numeral 20, or a sentence-initial preposition
    ("զի երկրի ինքն իմ", "զի երկրի ինքն իմ"),  # word-final, word-initial
    ("զ՚ի ներքոյ", "զ՚ի ներքոյ"),  # printed with ՚, but left to the labeler (no rule)
    ("Տես ի֊", "Տես ի֊"),  # a word broken at the line end
]


@pytest.mark.parametrize("raw, want", APOSTROPHE_I)
def test_apostrophe_i_marks_only_the_standalone_preposition(raw: str, want: str) -> None:
    assert text.apostrophe_i(raw) == want
    assert text.apostrophe_i(want) == want  # idempotent


def test_normalize_is_the_fold_then_the_rule() -> None:
    assert text.normalize(" ի  տէր. ") == "՚ի տէր․"
    assert text.normalize("'ի տէր") == "՚ի տէր"  # the typed apostrophe, folded
    for raw, _ in FOLDS + APOSTROPHE_I + CHAPTERS:
        assert text.normalize(raw) == text.apostrophe_i(fold(raw))
        assert text.normalize(text.normalize(raw)) == text.normalize(raw)


def _failing(corrector: str) -> dict[str, list[str]]:
    """The lines of a committed ceiling output that still fail the check after folding:
    region -> the unlisted characters."""
    path = REPO_ROOT / "data" / "ocr_predictions" / "ceiling" / f"{corrector}.json"
    lines = json.loads(path.read_text(encoding="utf-8"))["lines"]
    assert len(lines) == 8556
    return {r: sorted({c for _, c in unlisted(fold(t))})
            for r, t in lines.items() if t and unlisted(fold(t))}


def test_ceiling_argon() -> None:
    """The seeding report's check on argon's ceiling output (v4 + `՚ի` rule), the prefill
    for a flagged line with no majority: both are misreads or an unlisted printed mark
    (p487 ``*``, not yet checked against the page)."""
    assert _failing("corr-gemini-4-v4+rules") == {
        "p487/807b85a7b8f72740": ["*"],   # *Աղօթք
        "p520/7fc301fa05ea6632": ["o"],   # Latin o in ծoն
    }


def test_ceiling_gemini_3_1_pro() -> None:
    """The same on 3.1 Pro's: every failure a misread. (The two p559 lines with ``―``,
    U+2015, for the punctuation dash pass since it folds to ``—``.)"""
    assert _failing("corr-gemini-3.1-pro-v4+rules") == {
        "p486/632b497291983994": ["-"],   # ա-ա
        "p520/7fc301fa05ea6632": ["o"],   # Latin o in ծoն
        "p593/138ba91292935cc8": ["-"],   # Ե- զայլսն
        "p598/136469c4a1707cf3": ["-"],   # մինչե- ՚ի
        "p629/4fb3de2c804404a9": ["-"],   # Ե- զայլսն
    }


def test_letters_keeps_letters_and_digits_only() -> None:
    assert text.letters("՚ի Սուրբ Գրոց՛՛, ԺԲ. 3։") == "իՍուրբԳրոցԺԲ3"
    assert text.letters("ասէ") != text.letters("ասե")  # a letter still counts
