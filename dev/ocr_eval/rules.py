"""Deterministic fixes applied after OCR or correction (Phase 11).

Writes ``<engine>+rules`` beside any predictions file in the ceiling set, so the scorer
shows each engine with and without the rules. No model calls.

Rules (each from the maintainer's reading of the print, checked on the typed lines):
- **apostrophe-i**: the preposition ի standing alone is printed ՚ի (confirmed
  2026-10-09; 10 of 10 standalone ի in the first 87 typed lines). Tesseract never reads
  the ՚, and Paddle reads it only sometimes (as ASCII `'`). The correctors add it only
  sometimes: the base and v3 prompts never did, and on the 8,556 ceiling lines v4 writes
  it on 126 lines where neither engine had it, while the rule still changes 575 of v4's
  lines (2026-11-25). The rule itself is ``grabar_shared.text.apostrophe_i``, which the
  hosted labeler applies too; its lookahead takes the folded dot ``․`` as well as ``.``,
  which changes none of the Phase 11 outputs (no reading has a standalone ի before ``․``).

    uv run python -m dev.ocr_eval.rules corr-gemini-3.1-pro-v3 paddle-calfa-tiny
"""

from __future__ import annotations

import argparse

from grabar_shared.text import apostrophe_i

from . import common


def apply_rules(text: str) -> str:
    return apostrophe_i(text)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("engines", nargs="+")
    ap.add_argument("--set", default="ceiling")
    a = ap.parse_args()
    common.use_set(a.set)
    for engine in a.engines:
        rec = common.load_predictions(engine)
        if not rec:
            raise SystemExit(f"no predictions for {engine}")
        try:
            common.hold(common.PREDICTIONS_DIR / f"{engine}+rules.json")
        except common.Busy as e:
            raise SystemExit(str(e))
        lines = {k: apply_rules(v) for k, v in rec["lines"].items()}
        changed = sum(lines[k] != v for k, v in rec["lines"].items())
        # every line is derived now, from `engine`'s current lines, with these settings;
        # its no-reading lines stay no reading (the scorer counts them wrong), and its
        # fallback lines stay marked as the OCR's (fallback) or as having no reading (failures)
        common._write(f"{engine}+rules", {"from": engine, "rules": ["apostrophe-i"]}, lines,
                      uniform=True, no_reading=rec.get("no_reading"), fallback=rec.get("fallback"),
                      failures=rec.get("failures"))
        print(f"{engine}+rules: {changed} of {len(lines)} lines changed")


if __name__ == "__main__":
    main()
