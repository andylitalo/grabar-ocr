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
    want = (REPO.parent / "grabar-books" / "books" / "chashots").resolve()
    assert book.id == "chashots" and book.root == want


def test_the_chashots_root_is_its_folder_in_grabar_books():
    """D3: the Ճաշոց is published, so its root is its folder in grabar-books (MR-6), and
    its own repo beside this one is no root any more."""
    from books import public_check

    assert _raw_registry()["chashots"]["root"] == public_check.PUBLIC_ROOT.format(id="chashots")
    assert not public_check.registry_problems("chashots", _raw_registry())


def test_the_root_can_be_moved(tmp_path):
    book = books.current({"GRABAR_BOOK": "chashots", "GRABAR_BOOK_ROOT": str(tmp_path)})
    assert book.root == tmp_path.resolve()


def test_a_printed_command_names_another_book_and_not_the_tonatsoyts():
    assert books.command_env(books.current({})) == ""
    assert books.command_env(books.current({"GRABAR_BOOK": "chashots"})) == "GRABAR_BOOK=chashots "


def test_an_unknown_book_is_refused():
    with pytest.raises(books.UnknownBook, match="chashots"):
        books.current({"GRABAR_BOOK": "nope"})


@pytest.mark.parametrize("book", sorted(books.registry()))
def test_every_book_defines_its_rules(book):
    rules = books.rules(books.registry()[book])
    assert callable(rules.printed_page)
    assert isinstance(rules.EXCLUDED_PAGES, frozenset)
    assert rules.DROP_CAP_KINDS is None or rules.DROP_CAP_KINDS.is_file()
    pages = rules.PRACTICE_PAGES
    assert isinstance(pages, tuple) and len(pages) == len(set(pages))
    assert all(rules.printed_page(p) is not None for p in pages)  # pages of the text
    assert not set(pages) & rules.EXCLUDED_PAGES
    assert all(isinstance(rules.volume(p), str) for p in pages)


def test_a_book_lacking_a_rule_is_refused(monkeypatch):
    import books.chashots as ch
    monkeypatch.delattr(ch, "EXCLUDED_PAGES")
    with pytest.raises(AttributeError, match="lacks EXCLUDED_PAGES"):
        books.rules(books.registry()["chashots"])


def test_tonatsoyts_rules():
    r = books.rules(books.registry()["tonatsoyts"])
    assert r.printed_page(458) == "454" and r.EXCLUDED_PAGES == {641}
    assert r.PRACTICE_PAGES == (497, 610)
    # The test set's strata are stored by these names: the split is exactly the old VOL1.
    assert all(r.volume(p) == ("vol1" if p in range(453, 552) else "vol2")
               for p in range(1, 700))


def test_chashots_practice_pages_are_one_per_part():
    """p.101 in part 1 (PDF 7-424), p.520 in part 2 (427-824): maintainer, 2026-12-22."""
    rules = books.rules(books.registry()["chashots"])
    pages = rules.PRACTICE_PAGES
    assert pages == (101, 520)
    parts = [next(i for i, (lo, hi, _) in enumerate(rules.PARTS) if lo <= p <= hi)
             for p in pages]
    assert sorted(parts) == list(range(len(rules.PARTS)))
    assert [rules.volume(p) for p in pages] == ["part1", "part2"]


def test_chashots_volume_follows_its_paginations():
    volume = books.rules(books.registry()["chashots"]).volume
    assert [volume(p) for p in (7, 101, 424, 427, 428, 520, 824)] == [
        "part1", "part1", "part1", "part2", "part2", "part2", "part2"]


def test_chashots_prints_two_paginations():
    """As read from the running headers (books/chashots.py)."""
    pp = books.rules(books.registry()["chashots"]).printed_page
    assert [pp(p) for p in (7, 8, 13, 101, 424)] == ["1", "2", "7", "95", "418"]
    assert [pp(p) for p in (425, 426)] == [None, None]
    assert [pp(p) for p in (427, 428, 431, 500, 824)] == ["1", "2", "5", "74", "398"]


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
from dev.ocr_eval import ceiling
out["rules"] = {"excluded": sorted(ceiling.EXCLUDED_PAGES), "excluded_tr": sorted(transcribe.EXCLUDED_PAGES),
                "printed_824": storage.expected_page_number(824)}
from dev.line_review import layout
from dev.ocr_eval import bookwide, capitals
out["layout"] = sorted({layout.LAYOUT_ID, bookwide.LAYOUT, capitals.LAYOUT})
out["drop_caps"] = common.DROP_CAPS.name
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
    assert out["rules"] == {"excluded": [641], "excluded_tr": [641], "printed_824": "820"}
    assert (out["layout"], out["drop_caps"]) == (["review-2026"], "review-2026.jsonl")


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
    assert out["rules"] == {"excluded": [], "excluded_tr": [], "printed_824": "398"}
    assert (out["layout"], out["drop_caps"]) == (["chashots-2026"], "chashots-2026.jsonl")


# The one book-id test outside books/: the private checkout's folder layout, not a book's fact.
ALLOWED_BRANCHES = {("dev/line_review/transcribe.py", "_BOOK.id == books.DEFAULT")}
BRANCH = re.compile(r"(?:current\(\)|\bbook|_BOOK)\.id\s*(?:[!=]=|\bin\b)|[!=]=\s*books\.DEFAULT|[\"']GRABAR_BOOK[\"']")


def test_only_books_branches_on_a_book_id():
    """A book's facts live in books/<id>.py; the shared code asks books.rules() and never
    reads GRABAR_BOOK itself."""
    hits = set()
    for p in sorted([*REPO.glob("dev/**/*.py"), *REPO.glob("experiments/**/*.py")]):
        for line in p.read_text(encoding="utf-8").splitlines():
            m = BRANCH.search(line)
            if m and not line.lstrip().startswith("#"):
                hits.add((str(p.relative_to(REPO)), line.strip()))
    assert {(f, t) for f, t in hits if not any(f == af and at in t for af, at in ALLOWED_BRANCHES)} == set()
    assert len(hits) == len(ALLOWED_BRANCHES)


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


# --- where each book's root may be (docs/backlog/multi_book_repo.md, "The guard") ---------

def root_problem(book_id: str, entry: dict) -> str | None:
    """What is wrong with a registry entry's root, or None. A root is this checkout (the
    Տօնացոյց's, decision 6), a book's folder in grabar-books (cleared, not research: rule 3),
    a research book's scratch root under runs/ (decision 4), or a book's release/ in the
    private repo (MR-5)."""
    from books import public_check

    root, status = entry["root"], entry["status"]
    if status == "research":
        inside = root.startswith("runs/") and ".." not in root.split("/")
        return None if inside else f"a research book's root {root!r} isn't under runs/"
    if root == ".":
        return None if book_id == books.DEFAULT else f"only the {books.DEFAULT}'s root is this checkout"
    if root.startswith("../grabar-books/"):
        problems = public_check.registry_problems(book_id, {book_id: entry})
        return "; ".join(problems) or None
    if root.startswith("../grabar-ocr-private/"):
        want = f"../grabar-ocr-private/books/{book_id}/release"
        return None if root == want else f"a private root is the book's release/ ({want}), not {root!r}"
    return f"{root!r} is no kind of root"


def _raw_registry() -> dict:
    import tomllib
    return tomllib.loads(books.REGISTRY.read_text(encoding="utf-8"))


@pytest.mark.parametrize("book_id", sorted(_raw_registry()))
def test_every_registry_root_is_of_a_kind_allowed(book_id):
    assert root_problem(book_id, _raw_registry()[book_id]) is None


def _entry(root: str, status: str = "live", state: str = "cleared",
           terms: str = "CC BY-NC 4.0") -> dict:
    return {"root": root, "status": status, "licence": {"state": state, "terms": terms}}


@pytest.mark.parametrize("book_id, entry, want", [
    ("x", _entry("../grabar-books/books/x", state="pending"), "licence is 'pending'"),
    ("x", _entry("../grabar-books/books/x", terms="CC BY 4.0"), "licence terms"),
    ("x", _entry("../grabar-books/books/y"), "registry root"),
    ("x", _entry("../grabar-books/books/x", status="research"), "isn't under runs/"),
    ("x", _entry("../somewhere/x", status="research"), "isn't under runs/"),
    ("x", _entry("runs/../../x", status="research"), "isn't under runs/"),
    ("x", _entry("runs/a/../../../x", status="research"), "isn't under runs/"),
    ("x", _entry("."), "only the tonatsoyts"),
    ("x", _entry("../grabar-ocr-private/books/x"), "release/"),
    ("x", _entry("../grabar-ocr-private/books/y/release"), "release/"),
    ("x", _entry("../grabar-x"), "no kind of root"),
    ("x", _entry("../grabar-chashots"), "no kind of root"),
    ("chashots", _entry("../grabar-chashots"), "no kind of root"),  # transitional until D3
])
def test_a_root_of_no_allowed_kind_is_refused(book_id, entry, want):
    assert want in (root_problem(book_id, entry) or "")


def test_roots_of_each_allowed_kind_pass():
    assert root_problem("x", _entry("../grabar-books/books/x")) is None
    assert root_problem("x", _entry("runs/x_survey/root", status="research", state="pending")) is None
    assert root_problem("x", _entry("../grabar-ocr-private/books/x/release", state="pending")) is None


# --- needs_book (tests/conftest.py) --------------------------------------------------------

INNER = '''
import pytest

@pytest.mark.needs_book("chashots")
def test_chashots():
    pass

@pytest.mark.needs_book("zhamagirk")
def test_zhamagirk():
    pass

@pytest.mark.needs_book("tonatsoyts")
def test_tonatsoyts():
    pass
'''


@pytest.mark.parametrize("require, want", [
    ("", "1 passed, 2 skipped"),
    ("1", "1 passed, 1 skipped, 1 error"),  # fails at setup; a research book still skips
])
def test_needs_book_skips_a_missing_root_or_fails_it(tmp_path, require, want):
    registry = tmp_path / "books.toml"
    text = books.REGISTRY.read_text(encoding="utf-8")
    for old in ('root = "../grabar-books/books/chashots"', 'root = "runs/zhamagirk_survey/root"'):
        assert old in text
        text = text.replace(old, 'root = "runs/no-such-root"')
    registry.write_text(text, encoding="utf-8")
    inner = tmp_path / "inner"
    inner.mkdir()
    conftest = REPO / "tests" / "conftest.py"
    (inner / "conftest.py").write_text(
        f"exec(compile(open({str(conftest)!r}).read(), {str(conftest)!r}, 'exec'))\n")
    (inner / "test_inner.py").write_text(INNER)
    env = {**os.environ, "PYTHONPATH": str(REPO), "GRABAR_BOOKS_REGISTRY": str(registry),
           "GRABAR_REQUIRE_BOOKS": require}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rsf", "-p", "no:cacheprovider",
                        str(inner)], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert want in r.stdout, r.stdout + r.stderr
    assert "chashots's data isn't here" in r.stdout
