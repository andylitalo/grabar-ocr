"""Score the pilot's readings on its typed lines (``sample.py``'s picks, typed blank).

A reading is wrong when it differs from the typed line after the scorer's normalization,
spaces dropped (``typed.same``: the Phase 11 comparison). Each corrector is also scored
with the `՚ի` rule applied (``+rules``), as the Տօնացոյց run publishes it. Rates are
weighted back to the ten pages by the two strata's sizes. For the trio's consensus, the
error rate among the typed consensus lines comes with its one-sided 95% Clopper–Pearson
upper bound. The Bible check (``bible_check.py``) is scored as a detector: of the typed
consensus lines it flags (off the Bible), how many are wrong.

Run from the pilot root after typing:

    cd runs/chashots_pilot/root
    GRABAR_OCR_PRIVATE=../../../../grabar-ocr-private/chashots-pilot PYTHONPATH=. \
        <main checkout>/.venv/bin/python ../../../experiments/chashots_pilot/score_typed.py
"""

from __future__ import annotations

import json
from collections import Counter

from grabar_shared.stats import clopper_pearson_upper
from grabar_shared.text import apostrophe_i

from dev.line_review import transcribe as tr
from dev.ocr_eval import common
from dev.ocr_eval.typed import same

TASK = "ceiling"
ENGINES = ("tess-calfa-n", "paddle-calfa-tiny")
TRIO = ("corr-gemini-4-jv4", "corr-opus-5.5-jv4-all", "corr-gpt-6.2-jv4")


def main() -> None:
    sample = tr.load_sample(TASK)
    typed, skipped = {}, Counter()
    for p in sample["picks"]:
        rec = tr.effective_line(p["id"], TASK)
        if rec is None:
            continue
        if rec["status"] != "done":
            skipped[rec["status"]] += 1
            continue
        typed[p["id"]] = (p["stratum"], rec["text"])
    if not typed:
        raise SystemExit("no typed lines yet")
    n = Counter(s for s, _ in typed.values())
    pop = sample["population"]
    weight = {i: pop[s] / sum(pop.values()) / n[s] for i, (s, _) in typed.items()}

    common.use_set(common.BOOK)
    cache: dict = {}
    raw = {s: common.by_id(common.load_predictions(s)["lines"], cache) for s in ENGINES + TRIO}
    streams = dict(raw)
    for s in TRIO:
        streams[f"{s}+rules"] = {i: apostrophe_i(t) for i, t in raw[s].items()}

    print(f"{len(typed)} typed ({dict(n)}); left out: {dict(skipped) or 'none'}\n")
    print(f"{'stream':32} " + " ".join(f"{s:>14}" for s in n) + f" {'pages (weighted)':>17}")
    for name, preds in streams.items():
        wrong = {i for i, (_, t) in typed.items() if not same(t, preds.get(i, ""))}
        by = " ".join(f"{sum(typed[i][0] == s for i in wrong):>6} of {n[s]:<5}" for s in n)
        print(f"{name:32} {by} {sum(weight[i] for i in wrong):>16.1%}")

    ruled = [streams[f"{s}+rules"] for s in TRIO]
    cons = [i for i, (s, _) in typed.items() if s == "consensus"]
    bad = [i for i in cons if not same(typed[i][1], ruled[0][i])]
    upper = clopper_pearson_upper(len(bad), len(cons), 0.05)
    print(f"\nconsensus (+rules): {len(bad)} of {len(cons)} wrong, {len(bad) / len(cons):.2%} "
          f"(95% upper {upper:.1%}); the Տօնացոյց's: 3 of 166, 1.81% (95% upper 4.6%)")
    for i in bad:
        print(f"  {i}\n    typed: {typed[i][1]}\n    trio:  {ruled[0][i]}")

    check = common.REPO_ROOT / "runs" / "bible_check" / "lines.jsonl"
    if check.exists():
        rows = {r["id"]: r for r in map(json.loads, check.read_text(encoding="utf-8").splitlines())}
        seen = [i for i in cons if i in rows]
        flagged = [i for i in seen if rows[i]["dist"][TRIO[0]] > 0]
        caught = [i for i in flagged if i in bad]
        print(f"\nBible check on typed consensus lines matched to Scripture: {len(seen)}; "
              f"flagged {len(flagged)}, of them wrong {len(caught)}; "
              f"wrong and not flagged {sum(i in bad for i in seen) - len(caught)}")


if __name__ == "__main__":
    main()
