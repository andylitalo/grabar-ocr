"""The book registry and the data roots the pipeline modules take from it."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import books

REPO = Path(__file__).resolve().parents[1]


def test_default_book_is_the_tonatsoyts_in_this_checkout():
    book = books.current({})
    assert (book.id, book.root) == ("tonatsoyts", REPO)


def test_a_book_is_chosen_by_name_and_its_root_from_the_registry():
    book = books.current({"GRABAR_BOOK": "chashots"})
    assert book.id == "chashots" and book.root == (REPO.parent / "grabar-chashots").resolve()


def test_the_root_can_be_moved(tmp_path):
    book = books.current({"GRABAR_BOOK": "chashots", "GRABAR_BOOK_ROOT": str(tmp_path)})
    assert book.root == tmp_path.resolve()


def test_an_unknown_book_is_refused():
    with pytest.raises(books.UnknownBook, match="chashots"):
        books.current({"GRABAR_BOOK": "nope"})


MODULES = {  # module: its data-root constant
    "dev.line_review.layout": "REPO_ROOT",
    "dev.line_review.storage": "REPO_ROOT",
    "dev.line_review.transcribe": "REPO_ROOT",
    "dev.ocr_eval.common": "REPO_ROOT",
    "dev.lineseg_survey.common": "REPO_ROOT",
    "dev.kraken_segment": "REPO_ROOT",
}


def _roots(env: dict) -> dict:
    """Each module's data root and the paths it derives, imported fresh under ``env``."""
    code = f"""
import importlib, json, sys
sys.modules['kraken'] = type(sys)('kraken')  # kraken_segment's engine venv: not needed here
for m in ('kraken.binarization', 'kraken.blla', 'kraken.lib', 'kraken.lib.vgsl', 'pypdfium2'):
    sys.modules[m] = type(sys)(m)
sys.modules['kraken'].binarization = sys.modules['kraken.binarization']
sys.modules['kraken'].blla = sys.modules['kraken.blla']
sys.modules['kraken.lib'].vgsl = sys.modules['kraken.lib.vgsl']
out = {{}}
for name, attr in {MODULES!r}.items():
    mod = importlib.import_module(name)
    out[name] = str(getattr(mod, attr))
from dev.line_review import storage, transcribe
from dev.ocr_eval import common
from dev.lineseg_survey import common as survey
import dev.kraken_segment as ks
out['paths'] = [str(p) for p in (storage.VERIFIED_DIR, storage.RENDER_DIR, common.BOOK_PREDICTIONS_DIR,
                                 survey.SURVEY_DATA, ks.OUT_ROOT, ks.PAGES_DIR)]
out['private'] = str(transcribe.PRIVATE_ROOT)
out['code'] = str(common.CODE_ROOT)
print(json.dumps(out))
"""
    full = {k: v for k, v in os.environ.items() if not k.startswith("GRABAR_")} | env
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=full | {"PYTHONPATH": str(REPO)},
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def test_pipeline_modules_read_the_tonatsoyts_from_this_checkout_by_default():
    out = _roots({})
    assert {out[m] for m in MODULES} == {str(REPO)}
    assert all(p.startswith(str(REPO) + "/") for p in out["paths"])
    assert out["code"] == str(REPO)


def test_pipeline_modules_read_another_book_from_its_root(tmp_path):
    out = _roots({"GRABAR_BOOK": "chashots", "GRABAR_BOOK_ROOT": str(tmp_path)})
    root = str(tmp_path.resolve())
    assert {out[m] for m in MODULES} == {root}
    assert all(p.startswith(root + "/") for p in out["paths"])
    assert out["code"] == str(REPO)  # the code stays where it is
    assert out["private"].endswith("/grabar-ocr-private/books/chashots")
