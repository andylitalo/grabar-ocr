"""Tests for the Phase 11 scorer's normalization and CER (dev.ocr_eval.score)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dev.ocr_eval import score


def test_look_alike_punctuation_is_folded():
    assert score.normalize("գը֊") == score.normalize("գը-")
    assert score.normalize("Եբր․") == score.normalize("Եբր.")
    assert score.normalize("ասա։") == score.normalize("ասա:")
    assert score.normalize("գը֊", fold=False) != score.normalize("գը-", fold=False)


def test_spacing_around_punctuation_can_be_ignored():
    ref, hyp = "Բ. 11. Քանզի", "Բ . 11 . Քանզի"
    assert score.edits(score.normalize(ref), score.normalize(hyp)) == 2
    assert score.edits(score.normalize(ref, spaces=False), score.normalize(hyp, spaces=False)) == 0


def test_pooled_cer_weights_by_reference_length():
    assert score.pooled([(1, 10), (0, 30)]) == 1 / 40
    assert score.edits("աբգ", "") == 3 and score.edits("", "աբ") == 2


def test_apostrophe_forms_are_folded_but_a_missing_one_still_counts():
    assert score.normalize("'ի") == score.normalize("՚ի") == score.normalize("’ի")
    assert score.edits(score.normalize("՚ի տեղւոյս"), score.normalize("ի տեղւոյս")) == 1


def test_apostrophe_rule_marks_only_standalone_i():
    from dev.ocr_eval.rules import apply_rules
    assert apply_rules("ի վերդ ես։") == "՚ի վերդ ես։"
    assert apply_rules("Կուսին ի յԱննայէ։") == "Կուսին ՚ի յԱննայէ։"
    assert apply_rules("Կուսին ՚ի յԱննայէ") == "Կուսին ՚ի յԱննայէ"   # already there
    assert apply_rules("ինքն իմ ի") == "ինքն իմ ՚ի"                       # only the word ի
    assert apply_rules("զի ի֊") == "զի ի֊"            # word-final ի, a broken word's first ի


@pytest.mark.parametrize("rules_file", sorted(
    (Path(__file__).resolve().parents[1] / "data" / "ocr_predictions").rglob("*+rules.json")),
    ids=lambda p: p.name)
def test_committed_rules_outputs_are_the_shared_rule_of_their_source(rules_file: Path):
    """Every committed ``+rules`` file's lines are ``apply_rules`` (now
    ``grabar_shared.text.apostrophe_i``) of the lines of the file it was made from, so the
    rule's move to ``grabar_shared`` (with ``․`` added to its lookahead) left Phase 11's
    outputs and scores as they were."""
    from dev.ocr_eval.rules import apply_rules
    rec = json.loads(rules_file.read_text(encoding="utf-8"))
    base = rules_file.with_name(f"{rec['settings']['from']}.json")
    src = json.loads(base.read_text(encoding="utf-8"))["lines"]
    assert rec["lines"] == {k: apply_rules(v) for k, v in src.items()}


def test_correction_parse_strips_a_kept_label_and_rejects_shifted_lines():
    from dev.ocr_eval.correct import ENGINES, parse, parse_reasons
    keys = ["k1", "k2", "k3"]
    preds = {ENGINES[0]: {"k1": "Բչ. Ճաշու սաղ.", "k2": "Եւ առաւօտու օրհնութիւն", "k3": "Տէր թագաւորեաց"},
             ENGINES[1]: {"k1": "Բշ. Ճաշու սաղ.", "k2": "Եւ առաւօտու օրհնութիւն", "k3": "Տէր թագաւորեաց"}}
    # Line 1 chose reading B but kept its label; row 2 carries line 3's text (a row was
    # skipped and the rest renumbered: 2 rows for 3 lines), so the rows are aligned by
    # edit distance and only line 2 is missing.
    out, reasons = parse_reasons("1\tB: Բշ. Ճաշու սաղ.\n2\tՏէր թագաւորեաց", keys, preds)
    assert out["k1"] == "Բշ. Ճաշու սաղ."
    assert out["k2"] == "Եւ առաւօտու օրհնութիւն" and out["k3"] == "Տէր թագաւորեաց"
    assert reasons == {"k2": "missing"}
    # numbered 1..N, the same text in row 2 is shifted, and row 3 missing
    out, fallbacks = parse("1\tԲշ. Ճաշու սաղ.\n2\tՏէր թագաւորեաց\n3\t", keys, preds)
    assert fallbacks == 2


def test_a_worse_retry_does_not_replace_the_first_answer():
    """p508 (2026-11-23): 1 fallback, then a retry that skipped a row and shifted the rest."""
    from dev.ocr_eval.correct import ENGINES, correct_page
    keys = ["k1", "k2", "k3"]
    texts = {"k1": "Բշ. Ճաշու սաղ.", "k2": "Եւ առաւօտու օրհնութիւն", "k3": "Տէր թագաւորեաց"}
    preds = {e: dict(texts) for e in ENGINES}
    answers = iter([f"1\t{texts['k1']}\n2\t{texts['k2']}",    # line 3 missing
                    f"1\t{texts['k2']}\n2\t{texts['k3']}"])   # shifted: lines 1-3 fall back
    usage = [{"in": 10, "out": 1, "served_by": "m"}, {"in": 20, "out": 2, "served_by": "m"}]
    calls = iter(zip(answers, usage))
    corrected, reasons, u = correct_page(lambda: next(calls), keys, preds)
    assert reasons == {"k3": "missing"} and corrected == texts
    assert (u["in"], u["out"]) == (30, 3)  # both attempts are billed


# --- re-asking the lines that fall back (2026-11-25) -----------------------------------

WORDS = ["Բշ. Ճաշու սաղ.", "Եւ առաւօտու օրհնութիւն", "Տէր թագաւորեաց", "Շարական գկ.",
         "Առակ. Թ. Իմաստութիւն", "Սաղմոս Դաւթի", "Աւետարան ըստ Մատթէոսի", "Յերրորդում աւուր",
         "Կոզմայի եւ Դամիանոսի", "Երկրորդ կիւրակէ"]


def _page(n=10):
    from dev.ocr_eval.correct import ENGINES
    keys = [f"k{i}" for i in range(1, n + 1)]
    texts = dict(zip(keys, WORDS[:n]))
    return keys, texts, {e: dict(texts) for e in ENGINES}


def test_reask_windows_take_neighbours_merge_and_stay_on_the_page():
    from dev.ocr_eval.correct import reask_windows
    keys = [f"k{i}" for i in range(1, 21)]
    assert reask_windows(keys, ["k10"], 3) == [(6, 13)]             # 3 either side
    assert reask_windows(keys, ["k1"], 3) == [(0, 4)]               # clipped at the top
    assert reask_windows(keys, ["k20"], 3) == [(16, 20)]            # and at the bottom
    assert reask_windows(keys, ["k5", "k9"], 3) == [(1, 12)]        # overlapping: one request
    assert reask_windows(keys, ["k3", "k17"], 3) == [(0, 6), (13, 20)]


def test_reask_takes_only_the_fallback_line_from_its_window():
    from dev.ocr_eval.correct import reask
    keys, texts, preds = _page()
    corrected = dict(texts, k5="OCR reading kept")      # k5 fell back on the page
    asked = []

    def ask(window):
        asked.append(window)
        # the window's answer also "changes" a neighbour: that must be ignored
        rows = [texts[k] + (" ՚ի" if k == "k4" else "") for k in window]
        return "\n".join(f"{n}\t{t}" for n, t in enumerate(rows, 1)), {"in": 5, "out": 1}

    out, still, u = reask(ask, keys, preds, corrected, ["k5"], context=3)
    assert asked == [["k2", "k3", "k4", "k5", "k6", "k7", "k8"]]
    assert out["k5"] == texts["k5"] and out["k4"] == texts["k4"]   # neighbour keeps the page's
    assert still == {} and (u["in"], u["out"]) == (5, 1)


def test_a_line_that_falls_back_again_keeps_the_ocr():
    from dev.ocr_eval.correct import ENGINES, reask
    keys, texts, preds = _page()
    # The window's answer drops k5's row again (renumbered: aligned, so k5 is missing).
    answer = "\n".join(f"{n}\t{texts[k]}" for n, k in enumerate(["k2", "k3", "k4", "k6", "k7", "k8"], 1))
    out, still, _ = reask(lambda w: (answer, {"in": 1, "out": 1}), keys, preds,
                          dict(texts), ["k5"], context=3)
    assert still == {"k5": "missing"} and out["k5"] == preds[ENGINES[1]]["k5"]


# --- why a line fell back: misaligned (ask again) or too far (a person reviews) -----------

# p508.011 (2026-11-25): a heading both engines garbled, and Gemini's reconstruction.
HEADING = {"tess-calfa-n": "Շաք.-է տատհուի 1ա-", "paddle-calfa-tiny": "աթ, տն էսրոյն րիդորիԼու"}
HEADING_ANSWER = "Շաբաթ, տօն է սրբոյն Գրիգորի Լու-"


def test_each_kind_of_fallback_gets_its_reason():
    from dev.ocr_eval.correct import ENGINES, parse_reasons
    keys, texts, preds = _page(6)
    for e in ENGINES:
        preds[e]["k6"] = HEADING[e]
    rows = {1: texts["k1"],                                    # right
            2: "A: " + texts["k2"] + " ‖ B: " + texts["k2"],   # echoed
            3: "",                                             # missing
            4: texts["k5"],                                    # k5's text in k4's slot: shifted
            5: texts["k5"],                                    # right
            6: HEADING_ANSWER}                                 # too far, and no neighbour's
    answer = "\n".join(f"{n}\t{t}" for n, t in rows.items())
    out, reasons = parse_reasons(answer, keys, preds)
    assert reasons == {"k2": "echoed", "k3": "missing", "k4": "shifted", "k6": "too_far"}
    assert out["k1"] == texts["k1"] and out["k6"] == preds[ENGINES[1]]["k6"]


def test_a_too_far_line_alone_is_not_asked_again():
    from dev.ocr_eval.correct import ENGINES, correct_page
    keys, texts, preds = _page(3)
    for e in ENGINES:
        preds[e]["k3"] = HEADING[e]
    calls = []

    def call():
        calls.append(1)
        return f"1\t{texts['k1']}\n2\t{texts['k2']}\n3\t{HEADING_ANSWER}", {"in": 1, "out": 1}

    _, reasons, _ = correct_page(call, keys, preds)
    assert reasons == {"k3": "too_far"} and len(calls) == 1


def test_a_shifted_answer_is_asked_again():
    from dev.ocr_eval.correct import correct_page
    keys, texts, preds = _page(4)
    answers = iter([  # a row dropped and the rest renumbered, then a good answer
        "\n".join(f"{n}\t{texts[k]}" for n, k in enumerate(["k1", "k3", "k4"], 1)),
        "\n".join(f"{n}\t{texts[k]}" for n, k in enumerate(keys, 1))])
    corrected, reasons, _ = correct_page(lambda: (next(answers), {"in": 1, "out": 1}), keys, preds)
    assert reasons == {} and corrected == texts



def test_an_aligned_retry_with_more_fallbacks_does_not_win():
    from dev.ocr_eval.correct import correct_page
    keys, texts, preds = _page(10)
    answers = iter([  # the last line missing, then every line rewritten too far
        "\n".join(f"{n}\t{texts[k]}" for n, k in enumerate(keys[:-1], 1)),
        "\n".join(f"{n}\t{HEADING_ANSWER}" for n in range(1, 11))])
    corrected, reasons, _ = correct_page(lambda: (next(answers), {"in": 1, "out": 1}), keys, preds)
    assert reasons == {"k10": "missing"}
    assert all(corrected[k] == texts[k] for k in keys[:-1])


def test_the_rules_copy_keeps_the_no_reading_lines(tmp_path, monkeypatch, test_layout):
    """``+rules`` is scored as its own row: a line its source gave no reading must stay
    no reading there, or the scorer drops it instead of counting it wrong."""
    import json
    import sys

    from dev.ocr_eval import common, rules
    monkeypatch.setattr(common, "use_set", lambda s: None)
    monkeypatch.setattr(common, "PREDICTIONS_DIR", tmp_path)
    R = test_layout("p520.001", "p520.002")
    gone = {R["p520.002"]: {"reason": "drift", "text": "Ս"}}
    (tmp_path / "corr-img.json").write_text(json.dumps(
        {"lines": {R["p520.001"]: "ի վերդ"}, "no_reading": gone}))
    monkeypatch.setattr(sys, "argv", ["rules", "corr-img"])
    rules.main()
    rec = json.loads((tmp_path / "corr-img+rules.json").read_text())
    assert rec["lines"] == {R["p520.001"]: "՚ի վերդ"} and rec["no_reading"] == gone


def test_the_test_set_is_read_through_the_layout(tmp_path, monkeypatch, test_layout):
    """Predictions and transcriptions are keyed by region; ``load`` reads them by line id,
    and a line reshaped since (its old region no longer in the layout) is left out."""
    import json

    from dev.line_review import transcribe as tr
    from dev.ocr_eval import score
    R = test_layout("p520.001", "p520.002")
    monkeypatch.setattr(tr, "TRANSCRIPTIONS_DIR", tmp_path / "t")
    monkeypatch.setattr(score, "PREDICTIONS_DIR", tmp_path / "p")
    (tmp_path / "p").mkdir()
    tr.save_sample({"seed": "s", "picks": [
        {"region": R[k], "id": k, "stratum": "vol1-body", "page": 520} for k in R]})
    tr.save_line("p520.001", text="Ա", status="done")
    tr.save_line("p520.002", text="Բ", status="done")
    old = R["p520.002"]
    R = test_layout("p520.002", shift=3)  # reshaped after it was typed and read
    (tmp_path / "p" / "eng.json").write_text(json.dumps(
        {"engine": "eng", "lines": {R["p520.001"]: "Ա", old: "Բ"}}))
    data, strata, preds = score.load()
    assert data["refs"] == {"p520.001": "Ա"} and preds == {"eng": {"p520.001": "Ա"}}
    assert set(strata) == {"p520.001", "p520.002"}
