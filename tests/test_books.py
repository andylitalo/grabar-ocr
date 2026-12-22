"""The book registry and the data roots the pipeline modules take from it."""

import json
import os
import re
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


# The modules the book pipeline runs, whose data root is the chosen book's.
DATA_MODULES = [
    "dev.line_review.layout",
    "dev.line_review.storage",
    "dev.line_review.transcribe",
    "dev.ocr_eval.common",
    "dev.lineseg_survey.common",
    "dev.kraken_segment",
]
# Every other module the pipeline imports: each must import under any book (the engine
# libraries are stubbed; this repo's own modules, ml_vision/scripts included, are not).
PIPELINE = [
    "dev.lineseg_survey.run_kraken", "dev.lineseg_survey.run_hyocr", "dev.lineseg_survey.run_surya",
    "dev.lineseg_survey.ensemble", "dev.ocr_eval.ceiling", "dev.ocr_eval.export_crops",
    "dev.ocr_eval.run_tesseract", "dev.ocr_eval.run_paddle", "dev.ocr_eval.correct",
    "dev.ocr_eval.outputs", "dev.ocr_eval.run_gemini", "dev.kraken_review.storage",
    "dev.line_review.sections",
]
SCRIPTS = ["experiments/drop_caps/run.py", "experiments/drop_caps/sweep.py"]
ENGINE_LIBS = ("kraken", "pypdfium2", "pytesseract", "paddlex", "paddle", "paddleocr",
               "armenian_ocr", "surya", "torch", "transformers")

PROBE = """
import importlib, importlib.abc, importlib.machinery, importlib.util, inspect, json, sys, types

class _Stub(types.ModuleType):  # an engine library: any attribute, any call
    __path__ = []
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Stub(f"{self.__name__}.{name}")
    def __call__(self, *a, **k):
        return _Stub(self.__name__ + "()")
    def __mro_entries__(self, bases):
        return (object,)

class _Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ENGINE_LIBS:
            return importlib.machinery.ModuleSpec(name, self)
    def create_module(self, spec):
        return _Stub(spec.name)
    def exec_module(self, module):
        pass

sys.meta_path.insert(0, _Finder())
out = {"data": {}, "loaded": []}
for name in DATA_MODULES:
    out["data"][name] = str(importlib.import_module(name).REPO_ROOT)
for name in PIPELINE:
    importlib.import_module(name)
    out["loaded"].append(name)
for path in SCRIPTS:
    spec = importlib.util.spec_from_file_location(path.replace("/", "_")[:-3], path)
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    out["loaded"].append(path)
from dev.line_review import sections, storage, transcribe
from dev.ocr_eval import common, outputs
from dev.lineseg_survey import common as survey, run_hyocr
from dev.kraken_review import storage as kstorage
import dev.kraken_segment as ks
out["book_paths"] = [str(p) for p in (storage.VERIFIED_DIR, storage.RENDER_DIR, common.BOOK_PREDICTIONS_DIR,
                                      survey.SURVEY_DATA, ks.OUT_ROOT, ks.PAGES_DIR, kstorage.RENDER_DIR,
                                      kstorage.SURVEY_DATA)]
out["code_paths"] = [str(p) for p in (common.CODE_ROOT, run_hyocr.TESSDATA,
                                      inspect.signature(outputs.git_commit).parameters["repo"].default,
                                      inspect.signature(outputs.in_worktree).parameters["repo"].default,
                                      sections.INDEX_PATH)]
out["private"] = str(transcribe.PRIVATE_ROOT)
print(json.dumps(out))
"""


def _probe(env: dict) -> dict:
    """Import the pipeline fresh under ``env`` and report the paths it derives."""
    code = (f"ENGINE_LIBS = {ENGINE_LIBS!r}\nDATA_MODULES = {DATA_MODULES!r}\n"
            f"PIPELINE = {PIPELINE!r}\nSCRIPTS = {SCRIPTS!r}\n" + PROBE)
    full = {k: v for k, v in os.environ.items() if not k.startswith("GRABAR_")} | env
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=full | {"PYTHONPATH": str(REPO)},
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.splitlines()[-1])


def test_the_pipeline_reads_the_tonatsoyts_from_this_checkout_by_default():
    out = _probe({})
    assert set(out["data"].values()) == {str(REPO)}
    assert all(p.startswith(str(REPO) + "/") for p in out["book_paths"])
    assert len(out["loaded"]) == len(PIPELINE) + len(SCRIPTS)


def test_the_pipeline_reads_another_book_from_its_root_and_its_code_from_here(tmp_path):
    out = _probe({"GRABAR_BOOK": "chashots", "GRABAR_BOOK_ROOT": str(tmp_path)})
    root = str(tmp_path.resolve())
    assert set(out["data"].values()) == {root}
    assert all(p.startswith(root + "/") for p in out["book_paths"])
    assert len(out["loaded"]) == len(PIPELINE) + len(SCRIPTS)
    code = out["code_paths"]
    assert code[0] == str(REPO)
    assert all(p.startswith(str(REPO) + "/") or p == str(REPO) for p in code[1:4])
    assert code[4].startswith(str(REPO.parent / "armenian-lectionary"))
    assert out["private"] == str(REPO.parent / "grabar-ocr-private" / "books" / "chashots")


def test_another_checkout_of_the_answers_keeps_the_book_folder(tmp_path):
    out = _probe({"GRABAR_BOOK": "chashots", "GRABAR_BOOK_ROOT": str(tmp_path),
                  "GRABAR_OCR_PRIVATE": str(tmp_path / "priv")})
    assert out["private"] == str(tmp_path / "priv" / "books" / "chashots")
    assert _probe({"GRABAR_OCR_PRIVATE": str(tmp_path / "priv")})["private"] == str(tmp_path / "priv")


CODE_SIDE = re.compile(r'(?:REPO_ROOT|REPO)\b[^=\n]*/\s*"(?:ml_vision|experiments|docs|grabar_shared|'
                       r'labeler_app|books|\.env|tessdata)|(?:REPO_ROOT|REPO)\.parent')


def test_no_code_path_is_built_from_a_book_root():
    """Code (scripts, tessdata, .env, sibling repos) comes from CODE_ROOT. Files whose own
    REPO is the checkout (``Path(__file__)``) are the Տօնացոյց-only tools: left as they are."""
    bad = []
    for path in sorted([*REPO.glob("dev/**/*.py"), *REPO.glob("experiments/**/*.py")]):
        src = path.read_text(encoding="utf-8")
        if re.search(r"^(?:REPO|REPO_ROOT) = Path\(__file__\)", src, re.M):
            continue
        bad += [f"{path.relative_to(REPO)}:{i}" for i, line in enumerate(src.splitlines(), 1)
                if CODE_SIDE.search(line)]
    assert not bad
