"""The committed data's text format: ``grabar_shared.jsonfmt``, re-exported here for the
repo's tools (moved to the shared package so the labeler's ``promote-practice`` writes the
same bytes).

The OCR engine venvs (``.venv_ml``, ``dev/lineseg_survey/.venv-hyocr``) don't install
``grabar_shared``, and the runners import this module through ``dev/ocr_eval/common.py``:
there the shared file is loaded by its path. Stdlib only.
"""

from __future__ import annotations

try:
    from grabar_shared.jsonfmt import PREDICTIONS, REGIONS, SAMPLE, VERIFIED, dumps, jsonl, one
except ImportError:  # an engine venv: the same file, loaded by path
    import importlib.util
    from pathlib import Path

    _SRC = Path(__file__).resolve().parents[2] / "grabar_shared/src/grabar_shared/jsonfmt.py"
    _spec = importlib.util.spec_from_file_location("_grabar_shared_jsonfmt", _SRC)
    assert _spec is not None and _spec.loader is not None
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    PREDICTIONS, REGIONS, SAMPLE, VERIFIED = (
        _mod.PREDICTIONS, _mod.REGIONS, _mod.SAMPLE, _mod.VERIFIED
    )
    dumps, jsonl, one = _mod.dumps, _mod.jsonl, _mod.one

__all__ = ["PREDICTIONS", "REGIONS", "SAMPLE", "VERIFIED", "dumps", "jsonl", "one"]
