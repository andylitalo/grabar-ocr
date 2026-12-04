"""paddle-calfa-tiny: Calfa's PP-OCR recognition model, run recognition-only on each crop.

A crop is already exactly one verified line, so no text detection runs (hye-open-ocr's
``PaddleRecognizer`` would detect lines inside the crop first, which can split a line or
drop its drop cap). The model directory and name come from ``armenian_ocr`` itself.

    dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle

``--drop-caps`` reads the drop-cap list's lines from their ``scaled`` crop
(``common.drop_cap_crops``; export them first with ``export_crops --drop-caps``):

    PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle \\
        --set ceiling --drop-caps

``--confidence`` records each character's probability and runner-up instead
(``confidence.py``), leaving the predictions file as it is; ``--sample`` limits it to the
set's sample picks:

    PYTHONPATH=. dev/lineseg_survey/.venv-hyocr/bin/python -m dev.ocr_eval.run_paddle \\
        --set ceiling --confidence --sample
"""

from __future__ import annotations

import argparse

import numpy as np
import paddlex
from armenian_ocr import models
from armenian_ocr.recognition.paddle import _rec_model_name_from_dir
from paddleocr import TextRecognition

from . import confidence
from .common import add_drop_caps_arg, add_set_arg, run, use_set

ENGINE = "paddle-calfa-tiny"


class _KeepProbs:
    """Wraps PaddleX's ``CTCLabelDecode``: keeps the softmaxed CTC output it is handed
    (frames × classes per line) before it is decoded and averaged into ``rec_score``."""

    def __init__(self, decode) -> None:
        self.decode = decode
        self.probs = None

    def __call__(self, pred, **kwargs):
        self.probs = np.array(pred[0])
        return self.decode(pred, **kwargs)

    def __getattr__(self, name: str):
        return getattr(self.decode, name)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--redo", action="store_true", help="re-predict every line")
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
    use_set(a.set)

    rec_dir = models.get_paddle_rec_dir()
    name = _rec_model_name_from_dir(str(rec_dir))
    model = TextRecognition(model_dir=str(rec_dir), model_name=name)
    settings = {"model": name, "model_dir": rec_dir.name, "mode": "recognition-only"}

    if not a.confidence:
        def recognize(png) -> str:
            (res,) = model.predict(str(png))
            return res["rec_text"].strip()

        run(ENGINE, settings, recognize, only_missing=not a.redo, drop_caps=a.drop_caps)
        return

    predictor = model.paddlex_predictor
    keep = _KeepProbs(predictor.post_op)
    predictor.post_op = keep
    charset = list(keep.character)

    def read(png) -> dict:
        (res,) = model.predict(str(png))
        (probs,) = keep.probs  # batch of one
        rec = confidence.ctc_record(probs, charset)
        if rec["text"] != res["rec_text"] or abs(rec["score"] - res["rec_score"]) > 1e-3:
            raise ValueError(f"decode differs from PaddleX: {rec['text']!r} "
                             f"{rec['score']} vs {res['rec_text']!r} {res['rec_score']:.4f}")
        return rec

    confidence.run(ENGINE, {**settings, "paddlex": paddlex.__version__, "detail": "ctc-top2"},
                   read, keys=confidence.sample_keys(a.set) if a.sample else None,
                   redo=a.redo)


if __name__ == "__main__":
    main()
