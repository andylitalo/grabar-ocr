"""Pick the pilot's lines to type: a random sample in two strata, by the trio's agreement.

- **consensus**: the three correctors read the line alike (after the scorer's
  normalization). These lines would skip the first review, so their error rate is the
  number that decides the run (the Տօնացոյց's: 1.81%, 3 of 166).
- **flagged**: the correctors differ.

Lines are ranked by ``transcribe.rank`` (a hash of the seed and the line id) and taken in
that order, so the pick is reproducible. Written as the ``ceiling`` task's sample in the
private checkout that ``GRABAR_OCR_PRIVATE`` names, which the typing screen serves at
``/transcribe?set=ceiling``. Run from the pilot root:

    cd runs/chashots_pilot/root
    GRABAR_OCR_PRIVATE=../../../../grabar-ocr-private/chashots-pilot PYTHONPATH=. \
        <main checkout>/.venv/bin/python ../../../experiments/chashots_pilot/sample.py

Refuses to replace a sample that exists: typed lines are keyed to its picks.
"""

from __future__ import annotations

from datetime import datetime, timezone

from dev.line_review import layout
from dev.line_review import transcribe as tr
from dev.ocr_eval import common
from dev.ocr_eval.score import normalize

TASK = "ceiling"
TRIO = ("corr-gemini-4-jv4", "corr-opus-5.5-jv4-all", "corr-gpt-6.2-jv4")
QUOTAS = {"consensus": 100, "flagged": 50}
SEED = "chashots-pilot-2026-12-15"


def main() -> None:
    path = tr.sample_path(TASK)
    if path.exists():
        raise SystemExit(f"{path} exists: typed lines are keyed to its picks")
    common.use_set(common.BOOK)
    cache: dict = {}
    preds = {s: common.by_id(common.load_predictions(s)["lines"], cache) for s in TRIO}
    strata: dict[str, list[str]] = {name: [] for name in QUOTAS}
    for line_id in preds[TRIO[0]]:
        agree = len({normalize(preds[s][line_id]) for s in TRIO}) == 1
        strata["consensus" if agree else "flagged"].append(line_id)
    picks = []
    for name, quota in QUOTAS.items():
        for line_id in sorted(strata[name], key=lambda i: tr.rank(SEED, i))[:quota]:
            picks.append({"region": layout.region_of(line_id), "id": line_id,
                          "stratum": name, "page": layout.page_of(line_id)})
    sample = {"seed": SEED, "engines": list(TRIO),
              "population": {name: len(ids) for name, ids in strata.items()},
              "quotas": QUOTAS, "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "picks": picks}
    tr.save_sample(sample, TASK)
    print(f"{len(picks)} picks -> {path}; population {sample['population']}")


if __name__ == "__main__":
    main()
