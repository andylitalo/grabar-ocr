"""Tesseract engines: tess-calfa-n (zero-shot) and tess-grabar (our fine-tune).

Settings are Phase 2's (``predict_lines_tesseract.recognize``): raw-line --psm 13,
--dpi 300, Armenian character whitelist.

    .venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n
    .venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-grabar

``--drop-caps`` reads the drop-cap list's lines from their ``scaled`` crop
(``common.drop_cap_crops``; export them first with ``export_crops --drop-caps``):

    .venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n --set ceiling --drop-caps

``--confidence`` reads the same settings as hOCR with character boxes and LSTM choices,
and records word and character confidences and each character's runner-up instead
(``confidence.py``), leaving the predictions file as it is; ``--sample`` limits it to the
set's sample picks:

    .venv_ml/bin/python -m dev.ocr_eval.run_tesseract --model hye-calfa-n \\
        --set ceiling --confidence --sample
"""

from __future__ import annotations

import argparse
import shlex
import sys

import pytesseract
from PIL import Image

from . import confidence
from .common import REPO_ROOT, add_drop_caps_arg, add_set_arg, run, use_set

sys.path.insert(0, str(REPO_ROOT / "ml_vision" / "scripts"))
from predict_lines_tesseract import CHAR_WHITELIST, TESSDATA, recognize

ENGINES = {"hye-calfa-n": "tess-calfa-n", "hye-grabar": "tess-grabar"}
PSM = 13
HOCR = {"hocr_char_boxes": 1, "lstm_choice_mode": 2}


def hocr(image: Image.Image, lang: str) -> str:
    """``recognize``'s call (whitelist on) as hOCR, with character boxes and LSTM choices."""
    config = (f"--psm {PSM} --dpi 300 --tessdata-dir {TESSDATA}"
              " -c " + shlex.quote("tessedit_char_whitelist=" + CHAR_WHITELIST)
              + " -c preserve_interword_spaces=1"
              + "".join(f" -c {k}={v}" for k, v in HOCR.items()))
    return pytesseract.image_to_pdf_or_hocr(image, lang=lang, extension="hocr",
                                            config=config).decode("utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=list(ENGINES), required=True)
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--workers", type=int,
                    help="parallel tesseract processes (default 8; not with --confidence)")
    ap.add_argument("--confidence", action="store_true",
                    help="write confidence/<engine>.jsonl, not the predictions file")
    ap.add_argument("--sample", action="store_true",
                    help="with --confidence: only the set's sample picks")
    add_set_arg(ap)
    add_drop_caps_arg(ap)
    a = ap.parse_args()
    if a.drop_caps and a.confidence:
        ap.error("--drop-caps reads predictions, not --confidence")
    if a.sample and not a.confidence:
        ap.error("--sample needs --confidence")
    if a.workers is not None and a.confidence:
        ap.error("--confidence reads one line at a time; drop --workers")
    use_set(a.set)
    settings = {"lang": a.model, "psm": PSM, "dpi": 300, "whitelist": True}
    if a.confidence:
        confidence.run(
            ENGINES[a.model],
            {**settings, **HOCR, "tesseract": str(pytesseract.get_tesseract_version())},
            lambda png: confidence.hocr_record(hocr(Image.open(png), a.model)),
            keys=confidence.sample_keys(a.set) if a.sample else None, redo=a.redo)
        return
    run(ENGINES[a.model], settings,
        lambda png: recognize(Image.open(png), PSM, a.model, whitelist=True),
        only_missing=not a.redo, workers=a.workers or 8, drop_caps=a.drop_caps)


if __name__ == "__main__":
    main()
