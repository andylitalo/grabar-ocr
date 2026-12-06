"""The dropped-letter plant (maintainer, 2026-12-06; Phase 12, "Audit: gold lines and
plants"): a letter dropped inside a word, the type that replaces the retired dropped
``՚``. It goes only on a letter with a different letter on both sides, never on a tone
code or a letter numeral, neither the fold nor the ``՚ի`` rule puts it back, it is
caught when the letter is restored and missed when it is kept, and a missed one is
reverted in the export."""

from __future__ import annotations

import itertools
import json
import random
import uuid

import pytest
from grabar_shared import text as tx
from labeler_fixtures import as_, region

from labeler import export as ex
from labeler import plants

R1 = region(520, 1)
LINES = [
    "՚ի տէր։ բձ․",
    "Եւ ասէ տէր Աստուած։",
    "Հարց աձ․ Ողորմեա ինձ Աստուած",
    "Սաղ․ ՃԺԸ․ Լուր",
    "Եսայ․ ԽԵ․ 1․ Այսպէս ասէ տէր․ վ․ 13․",
    "՚ին ի տուն ի վերայ երկրի։",
    "զի եդեալքդ — Յովհաննէս բազ֊",
    "Ալէլուիա․ աւետարան ըստ Մատթէոսի։",
]


def _drops(text: str) -> list[tuple[int, str]]:
    return [(i, c) for i, c, _ in plants._places(text).get("dropped-letter", [])]


def test_the_type_is_placed_and_has_a_note() -> None:
    assert "dropped-letter" in plants.TYPES
    assert "dropped-letter" not in plants.RETIRED
    assert set(plants.NOTES) == set(plants.TYPES) | set(plants.RETIRED)


@pytest.mark.parametrize("text", LINES)
def test_a_letter_is_dropped_only_inside_a_word(text: str) -> None:
    for i, c in _drops(text):
        left, right = text[i - 1], text[i + 1]
        assert {left, c, right} <= tx.LETTERS, (text, i)
        assert c not in (left, right), (text, i)  # never one of a doubled letter


def test_the_places_on_a_line() -> None:
    assert _drops("Աստուած") == [(1, "ս"), (2, "տ"), (3, "ո"), (4, "ւ"), (5, "ա")]
    # Յովհաննէս: neither ն of the doubled նն, nor the first and last letters
    assert [c for _, c in _drops("Յովհաննէս")] == ["ո", "վ", "հ", "ա", "է"]
    assert _drops("Աաա") == []  # the middle ա is beside another ա
    assert _drops("ի տէր, տեր։") == [(3, "է"), (8, "ե")]
    for one_or_two in ("Ա", "ի", "՚ի", "Եւ", "զի", "Ա֊ա", "ա—ա", "ա-ա", "ա՛ա", "1ա2"):
        assert _drops(one_or_two) == []


def test_no_tone_code_numeral_or_letter_of_the_apostrophe_i_gets_one() -> None:
    # a tone code's letters: a letter of the code is never inside a word, and they are
    # left out by name too
    assert _drops("Հարց աձ․") == [(1, "ա"), (2, "ր")]
    assert _drops("դկ․ գձ․ աԿ․") == []
    # letter numerals before a dot: a psalm, chapter or verse-end number
    assert _drops("Սաղ․ ՃԺԸ․ Լուր") == [(1, "ա"), (11, "ո"), (12, "ւ")]
    assert _drops("Մտթ․ ճժը․ 3․") == [(1, "տ")]
    assert _drops("վ․ ՌՃԺԸ․ 13․") == []
    # the same letters in a word of five or more, or not before a dot, are word letters
    assert (2, "Ժ") in _drops("ՃԻԺԸԱ․") and (2, "Ժ") in _drops("ՃԻԺԸ ա")
    # the letters of ՚ի: ՚ isn't a letter and ի follows it, so neither is inside a word
    assert _drops("՚ի տուն") == [(4, "ո"), (5, "ւ")]
    assert _drops("՚ին") == [] and (1, "ի") not in _drops("՚իւր")


def _contexts() -> list[str]:
    """Words around a standalone ի, a ՚ի, a line-end break, dashes and hyphens, and every
    three-letter word with ի in it over a few letters, in a line."""
    out = list(LINES)
    letters = "իանւզԻ"
    for a, b, c in itertools.product(letters, repeat=3):
        word = a + b + c
        if "ի" in word:
            out += [f"{word} տուն", f"տուն {word}։", f"՚{word} {word}֊", f"ի {word} ի"]
    out += ["ա իին ա", "ի նին․", "ինի, ինի՝", "ա -նին- ա", "երկրի ի նմա"]
    return out


@pytest.mark.parametrize("text", _contexts())
def test_neither_the_fold_nor_the_apostrophe_i_rule_undoes_one(text: str) -> None:
    """A plant scores on the save folded (``fold``) and is stored with the ``՚ի`` rule
    (``normalize``): neither may give the letter back."""
    text = tx.normalize(text)  # as prefills are offered
    for i, c in _drops(text):
        p = plants.Plant("dropped-letter", i, c, "")
        shown = p.apply(text)
        assert tx.fold(shown) == shown
        stored = tx.normalize(shown)
        assert stored != tx.normalize(text)
        assert not plants.caught(shown, p, stored)
        assert len(stored) == len(shown) + stored.count("՚") - shown.count("՚")


def test_a_seeded_draw_is_the_same_every_time() -> None:
    def draws(seed: int) -> list[plants.Plant | None]:
        rng = random.Random(seed)
        return [plants.draw("Աստուած", rng) for _ in range(3)]

    assert draws(7) == [
        plants.Plant("dropped-letter", 2, "տ", ""),
        plants.Plant("dropped-letter", 1, "ս", ""),
        plants.Plant("dropped-letter", 5, "ա", ""),
    ]
    assert draws(7) == draws(7)
    # uniform over the types that apply: on a line with a full stop and a confusable
    # letter too, all three come up
    rng = random.Random(0)
    seen = {plants.draw("Եւ ասէ տէր Աստուած։", rng).type for _ in range(200)}
    assert seen == {"confusable", "missing-full-stop", "dropped-letter"}


@pytest.mark.parametrize(
    "original, pos, submitted, want",
    [
        ("Աստուած", 2, "Աստուած", True),  # restored
        ("Աստուած", 2, "Ասուած", False),  # kept
        ("Աստուած", 2, "Ասդուած", False),  # another letter put in its place
        ("Եւ ասէ տէր Աստուած։", 13, "Եւ ասէ Տէր Աստուած։", True),  # and a change elsewhere
        ("Եւ ասէ տէր Աստուած։", 13, "Եւ ասէ Տէր Ասուած։", False),
        ("Յովհաննէս", 7, "Յովհաննէս", True),
        ("Յովհաննէս", 7, "Յովհաննս", False),
    ],
)
def test_it_is_caught_when_restored_and_missed_when_kept(original, pos, submitted, want) -> None:
    p = plants.Plant("dropped-letter", pos, original[pos], "")
    assert (pos, original[pos]) in _drops(original)
    assert plants.caught(p.apply(original), p, submitted) is want


def test_a_missed_one_is_reverted_in_the_export() -> None:
    original, pos = "Եւ ասէ տէր Աստուած։", 13
    p = plants.Plant("dropped-letter", pos, "տ", "")
    shown = p.apply(original)
    assert plants.revert(shown, p, shown) == original
    assert plants.revert(shown, p, "Եւ ասէ Տէր Ասուած։") == "Եւ ասէ Տէր Աստուած։"
    s = {
        "text": shown,
        "raw_text": shown,
        "plant_type": "dropped-letter",
        "shown": shown,
        "shown_pos": pos,
        "options": None,
        "pick": None,
        "plant_at": {},
        "original": "տ",
        "planted": "",
    }
    assert ex._unplant(s, None) == (original, original)
    # caught: the save stands as given
    caught = {**s, "text": "Եւ ասէ Տէր Աստուած։", "raw_text": "Եւ ասէ Տէր Աստուած։"}
    assert ex._unplant(caught, None) == ("Եւ ասէ Տէր Աստուած։",) * 2
    # a retired region's line: found again from the prefill
    assert ex._unplant({**s, "shown": None, "plant_at": {"k1": pos}}, original) == (
        original,
        original,
    )


def test_a_place_must_be_one_in_every_option() -> None:
    """In ``Երրա`` the ր of ``Եբրա`` sits beside another ր: an exact restore of that
    option would score as a miss and the export would put a third ր in, so no option
    gets that place."""
    options = ["Եբրա տուն", "Երրա տուն"]
    assert (2, "ր") in _drops(options[0])
    p = plants.Plant("dropped-letter", 2, "ր", "")
    shown = p.apply(options[1])
    assert not plants.caught(shown, p, options[1])  # why it is left out
    rng = random.Random(0)
    for _ in range(300):
        plant, at = plants.draw_shared(options, rng)
        assert (plant.type, plant.pos) != ("dropped-letter", 2)
        if plant.type == "dropped-letter":
            for o, i in zip(options, at):
                at_i = plants.Plant(plant.type, i, plant.original, "")
                assert plants.caught(at_i.apply(o), at_i, o)


def test_a_restore_with_an_edit_nearby_is_not_put_in_twice() -> None:
    """The alignment can draw a restored letter away from its place when the save has
    another edit beside it: the plant scores as a miss (``caught`` is left as it is),
    but the export doesn't put the letter in a second time."""
    p = plants.Plant("dropped-letter", 2, "ռ", "")
    shown = p.apply("Փառաւորեալ")
    assert shown == "Փաաւորեալ"
    restored = "Փառաաւորեալ"  # ռ restored, and an ա typed twice
    assert plants.caught(shown, p, restored) is False
    assert plants.revert(shown, p, restored) == restored
    # a real miss, with or without an edit elsewhere, is still reverted
    assert plants.revert(shown, p, shown) == "Փառաւորեալ"
    assert plants.revert(shown, p, "Փաաւորեալս") == "Փառաւորեալս"


def test_a_kept_plant_with_an_edit_nearby_is_still_reverted() -> None:
    p = plants.Plant("dropped-letter", 5, "ր", "")
    shown = p.apply("Մարգարէ")
    assert shown == "Մարգաէ"
    # the plant kept and the ա beside it deleted: a ա-ր-է window holds another ա, but
    # putting ր back still brings the save closer to Մարգարէ
    assert plants.caught(shown, p, "Մարգէ") is False
    assert plants.revert(shown, p, "Մարգէ") == "Մարգրէ"


@pytest.mark.parametrize(
    "submitted, want",
    [
        ("տէր Ամէն", "տէր։ Ամէն"),  # kept
        ("տէ Ամէն", "տէ։ Ամէն"),  # kept, a letter beside it deleted
        ("տէր Աէն", "տէր։ Աէն"),  # kept, an edit further on
        ("տէրԱմէն", "տէր։Ամէն"),  # kept, the space after it deleted
        ("տէ։ Ամէն", "տէ։ Ամէն"),  # restored, a letter beside it deleted: not doubled
    ],
)
def test_a_dropped_full_stop_is_reverted_once(submitted: str, want: str) -> None:
    p = plants.Plant("missing-full-stop", 3, "։", "")
    shown = p.apply("տէր։ Ամէն")
    assert plants.caught(shown, p, submitted) is False
    assert plants.revert(shown, p, submitted) == want


def test_an_old_dropped_apostrophe_plant_still_scores() -> None:
    p = plants.Plant("dropped-apostrophe", 0, "՚", "")
    assert "dropped-apostrophe" in plants.RETIRED and "dropped-apostrophe" not in plants.TYPES
    assert plants.caught("ի տէր", p, "՚ի տէր") is True
    assert plants.caught("ի տէր", p, "ի տէր") is False
    assert plants.revert("ի տէր", p, "ի տէր") == "՚ի տէր"


# ------------------------------------------------------------------ in a claim

WORD = "Աստուած"  # no tone code, confusable letter or ։: a dropped letter is the only type


def _claim_planted(client, pool) -> tuple[int, dict]:
    trio = {"argon": WORD, "opus": WORD, "gpt": WORD}
    with pool.connection() as c:
        c.execute("UPDATE region SET grp = 'consensus', u_audit = 0.9 WHERE region <> %s", (R1,))
        c.execute(
            "UPDATE region SET readings = %s, u_engine = 0.1, u_blank = 0.9, prefill = %s "
            "WHERE region = %s",
            (json.dumps({"trio": trio, "engines": {}}), WORD, R1),
        )
        for k in ("plant_rate", "plant_rate_single"):
            c.execute("UPDATE config SET value = '1.0' WHERE key = %s", (k,))
    pkg = client.post("/api/claims", json={"page": 520}, headers=as_("alice")).json()
    return pkg["claim"]["id"], next(ln for ln in pkg["lines"] if ln["region"] == R1)


def _put(client, cid, **body):
    body = {"client_id": str(uuid.uuid4()), **body}
    return client.put(f"/api/claims/{cid}/lines/{R1}", headers=as_("alice"), json=body)


def test_a_dropped_letter_kept_is_a_miss_with_its_note(client, pool) -> None:
    cid, ln = _claim_planted(client, pool)
    (opt,) = ln["options"]
    assert len(opt["text"]) == len(WORD) - 1
    with pool.connection() as c:
        p = c.execute("SELECT type, original, planted FROM plant").fetchone()
    assert p["type"] == "dropped-letter" and p["planted"] == ""
    assert _put(client, cid, key=opt["key"]).json()["claim_state"] == "done"
    rev = client.get(f"/api/claims/{cid}/reveal", headers=as_("alice")).json()
    (found,) = rev["plants"]
    assert found["found"] is False and found["original"] == WORD
    assert found["note"] == plants.NOTES["dropped-letter"]


def test_a_dropped_letter_restored_is_caught(client, pool) -> None:
    cid, _ = _claim_planted(client, pool)
    assert _put(client, cid, text=WORD).json()["claim_state"] == "done"
    with pool.connection() as c:
        assert c.execute("SELECT caught FROM plant").fetchone()["caught"] is True


# ------------------------------------------------------------------ the fold


def test_no_place_whose_plant_the_fold_would_change() -> None:
    """A plant the fold would change is never placed, whatever the type: a contributor
    who kept it would have it changed by the fold. On main, a
    ։ standing between spaces or at the end after one leaves two spaces or a trailing
    space when dropped, which the fold collapses or trims."""
    rng = random.Random(0)
    for options in (["տէր ։"], ["տէր ։ Ամէն"], ["տէր ։ Ամէն", "տեր ։ Ամէն"]):
        assert any(t == "missing-full-stop" for t, *_ in _all_places(options[0]))
        for _ in range(100):
            drawn = plants.draw_shared(options, rng)
            assert drawn is None or drawn[0].type != "missing-full-stop"
    # the same ։ after a letter is a place
    assert {plants.draw_shared(["տէր։"], rng)[0].type for _ in range(50)} >= {"missing-full-stop"}


def test_a_fold_rule_added_later_takes_places_out_by_itself(monkeypatch) -> None:
    """A fold rule added later (such as a numeral's case) applies with no change here:
    a planted text it would change is no place, for a dropped letter or a confusable
    swap alike."""
    text = "Սաղ կաց Զէ տուն"
    rng = random.Random(0)

    def drawn() -> set[tuple[str, int, str]]:
        out = set()
        for _ in range(400):
            plant, _ = plants.draw_shared([text], rng)
            out.add((plant.type, plant.pos, plant.planted))
        return out

    before = drawn()
    assert ("dropped-letter", 5, "") in before  # կաց → կց
    assert ("confusable", 8, "Ձ") in before and ("confusable", 8, "Չ") in before
    real = tx.fold

    def fold(raw: str) -> str:  # a rule that upper-cases the words կց and Ձէ
        words = real(raw).split(" ")
        return " ".join(w.upper() if w in ("կց", "Ձէ") else w for w in words)

    monkeypatch.setattr(tx, "fold", fold)
    after = drawn()
    assert ("dropped-letter", 5, "") not in after
    assert ("confusable", 8, "Ձ") not in after and ("confusable", 8, "Չ") in after
    assert ("dropped-letter", 1, "") in after  # the rest stay


def test_no_place_whose_restore_a_later_fold_rule_would_change(monkeypatch) -> None:
    """A fold rule added after the prefills were stored can change an exact restore too:
    such a place, which would score a contributor who undid the plant as missing it, is
    no place either, for any type."""
    text = "Սաղ իզ տուն"
    rng = random.Random(0)

    seen = {plants.draw_shared([text], rng)[0] for _ in range(300)}
    assert plants.Plant("confusable", 5, "զ", "ղ") in seen
    real = tx.fold

    def fold(raw: str) -> str:  # a rule that upper-cases the word իզ
        return " ".join(w.upper() if w == "իզ" else w for w in real(raw).split(" "))

    monkeypatch.setattr(tx, "fold", fold)
    # Սաղ իղ տուն is left as it is by the rule, but its restore Սաղ իզ տուն becomes
    # Սաղ ԻԶ տուն, which no longer reads as the original; every other place keeps իզ, so
    # the rule changes its planted text: no place is left on the line
    p = plants.Plant("confusable", 5, "զ", "ղ")
    assert tx.fold(p.apply(text)) == p.apply(text)
    assert not plants.caught(p.apply(text), p, tx.fold(text))
    assert plants.draw_shared([text], rng) is None


def _all_places(text: str) -> list[tuple[str, int]]:
    return [(t, pos) for t, v in plants._places(text).items() for pos, _, _ in v]
