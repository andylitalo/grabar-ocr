"""The guard on grabar-books (books/public_check.py) and the copy into it (books/publish.py):
docs/backlog/multi_book_repo.md, "The guard". Every repo here is a throwaway git repo under
tmp_path, standing in for grabar-books, grabar-ocr-private and the code repo's origin/main;
no answer is read into a fixture."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

import books
from books import public_check as pc
from books import publish

REPO = Path(__file__).resolve().parents[1]
ZERO = "0" * 40

REGISTRY = """
[alpha]
root = "../grabar-books/books/alpha"
layout = "alpha-2026"
status = "live"
[alpha.licence]
state = "cleared"
terms = "CC BY-NC 4.0"

[elsewhere]
root = "../grabar-elsewhere"
layout = "e"
status = "live"
[elsewhere.licence]
state = "cleared"
terms = "CC BY-NC 4.0"

[pending]
root = "../grabar-books/books/pending"
layout = "p"
status = "loaded"
[pending.licence]
state = "pending"
terms = "CC BY-NC 4.0"

[otherterms]
root = "../grabar-books/books/otherterms"
layout = "o"
status = "live"
[otherterms.licence]
state = "cleared"
terms = "CC BY 4.0"

[survey]
root = "../grabar-books/books/survey"
layout = "s"
status = "research"
[survey.licence]
state = "cleared"
terms = "CC BY-NC 4.0"
"""
LICENCE = "CC BY-NC 4.0 legal code (a stand-in)\n"
ANSWER = '{"line": "p101.001", "text": "Ա"}\n'  # a typed line, invented here


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def init(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "commit.gpgsign", "false")
    return repo


def commit(repo: Path, files: dict[str, str | bytes | None], msg: str = "c") -> str:
    """Write (or, for None, delete) ``files`` and commit them all; the commit's sha."""
    for rel, data in files.items():
        p = repo / rel
        if data is None:
            git(repo, "rm", "-q", rel)
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def book_files(book: str = "alpha") -> dict[str, str]:
    return {
        f"books/{book}/BOOK.toml": f'id = "{book}"\ncode_commit = "abc"\n',
        f"books/{book}/LICENSE": LICENCE,
        f"books/{book}/README.md": "# A book\n",
        f"books/{book}/data/verified_lines/page_0001.json": '{"page": 1, "lines": []}\n',
    }


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    """A grabar-books checkout with one book that passes, a private clone and a registry."""
    registry = tmp_path / "books.toml"
    registry.write_text(REGISTRY, encoding="utf-8")
    priv = init(tmp_path / "priv")
    commit(priv, {"transcriptions/ceiling.jsonl": ANSWER, ".lock": "",
                  "books/alpha/release/data/kept.json": '{"kept": 1}\n',
                  "books/other/release/data/kept.json": '{"other": 1}\n'})
    seed = priv / "audit" / "s.json"  # stands in for the seed: never opened
    seed.parent.mkdir()
    seed.write_text('{"seed": "x"}\n')
    seed.chmod(0)
    pub = init(tmp_path / "grabar-books")
    commit(pub, {"LICENSE": LICENCE, "README.md": "# grabar-books\n", ".gitignore": "*.png\n",
                 **book_files()})
    yield {"registry": registry, "priv": priv, "books": pub, "tmp": tmp_path}
    seed.chmod(stat.S_IRUSR | stat.S_IWUSR)


def run(world: dict[str, Path], *args: str, stdin: list[str] | None = None,
        private: bool = True) -> int:
    argv = [*args, "--registry", str(world["registry"])]
    argv += ["--private", str(world["priv"])] if private else ["--no-private"]
    return pc.main(argv, stdin=stdin)


def problems(world: dict[str, Path], capsys, files: dict, *, private: bool = True) -> str:
    """The failures of the checkout's working tree with ``files`` committed (dir mode)."""
    commit(world["books"], files)
    capsys.readouterr()
    run(world, str(world["books"]), private=private)
    return capsys.readouterr().err


def test_a_clean_book_passes_in_each_mode(world, capsys):
    assert run(world, str(world["books"])) == 0
    assert run(world, str(world["books"]), private=False) == 0
    assert "rule 7 skipped" in capsys.readouterr().out
    head = git(world["books"], "rev-parse", "HEAD")
    assert run(world, "--range", head, "--repo", str(world["books"])) == 0


# Each rule's refusal: the files added, and the failure they must name.
CASES = {
    "rule 1: a file at the top": ({"notes.txt": "x\n"}, "rule 1: notes.txt"),
    "rule 1: a folder at the top": ({"data/x.json": "{}\n"}, "rule 1: data/x.json"),
    "rule 2: an unknown book": ({**book_files("nope")}, "rule 2: books/nope: no book"),
    "rule 2: a file in books/": ({"books/x.md": "x\n"}, "rule 2: books/x.md"),
    "rule 3: a root elsewhere": ({**book_files("elsewhere")},
                                 "rule 3: books/elsewhere: its registry root"),
    "rule 3: a licence not cleared": ({**book_files("pending")},
                                      "rule 3: books/pending: its licence is 'pending'"),
    "rule 3: other terms": ({**book_files("otherterms")},
                            "rule 3: books/otherterms: its licence terms"),
    "rule 3: a research book": ({**book_files("survey")}, "rule 3: books/survey: its status"),
    "rule 4: no BOOK.toml": ({"books/alpha/BOOK.toml": None}, "rule 4: books/alpha: no BOOK.toml"),
    "rule 4: BOOK.toml's id": ({"books/alpha/BOOK.toml": 'id = "beta"\n'},
                               "its id is 'beta', not 'alpha'"),
    "rule 4: no LICENSE": ({"books/alpha/LICENSE": None}, "rule 4: books/alpha: no LICENSE"),
    "rule 4: another LICENSE": ({"books/alpha/LICENSE": LICENCE + " "},
                                "not the top-level LICENSE's bytes"),
    "rule 5: transcriptions/": ({"books/alpha/data/transcriptions/a.json": "{}\n"},
                                "in a folder named 'transcriptions'"),
    "rule 5: stale/": ({"books/alpha/x/stale/a.json": "{}\n"}, "named 'stale'"),
    "rule 5: context_test/": ({"books/alpha/context_test/a.json": "{}\n"}, "named 'context_test'"),
    "rule 5: labeler/": ({"books/alpha/labeler/a.txt": "x\n"}, "named 'labeler'"),
    "rule 5: books/<id>/audit/": ({"books/alpha/audit/x.json": "{}\n"},
                                  "in books/<id>/audit/"),
    "rule 5: a private export's name": ({"books/alpha/data/gold.jsonl": "{}\n"},
                                        "named as a private export file"),
    "rule 5: the private export's format": (
        {"books/alpha/data/kept.jsonl": json.dumps({"format": pc.PRIVATE_FORMAT}) + "\n{}\n"},
        "a 'grabar-ocr labeler private export' file"),
    "rule 5: the seed's format, renamed": (
        {"books/alpha/notes.txt": json.dumps({"format": pc.SEED_FORMAT, "seed": "x"})},
        "a 'grabar-ocr audit seed' file"),
    "rule 5: a labeler snapshot (practice keys)": (
        {"books/alpha/data/s.jsonl": json.dumps({"format": pc.SNAPSHOT_FORMAT}) + "\n"},
        "a 'grabar-ocr snapshot' file"),
    "rule 5: a header after a BOM": (
        {"books/alpha/x.json": "\ufeff" + json.dumps({"format": pc.SEED_FORMAT})},
        "a 'grabar-ocr audit seed' file"),
    "rule 5: a header on the first line that parses": (
        {"books/alpha/x.jsonl": "not json\n" + json.dumps({"format": pc.PRIVATE_FORMAT}) + "\n"},
        "a 'grabar-ocr labeler private export' file"),
    "rule 5: a header as an array's first element": (
        {"books/alpha/x.json": json.dumps([{"format": pc.SEED_FORMAT}, {}])},
        "a 'grabar-ocr audit seed' file"),
    "rule 6: an image": ({"books/alpha/page.PNG": "not really\n"}, "an image, a PDF or binary"),
    "rule 6: a PDF": ({"books/alpha/scan.pdf": "x\n"}, "an image, a PDF or binary"),
    "rule 6: bytes that aren't UTF-8": ({"books/alpha/x.txt": b"\xff\xfe\x00"},
                                        "bytes that aren't UTF-8"),
    "rule 7: an answer under another name": ({"books/alpha/data/notes.jsonl": ANSWER},
                                             "rule 7: books/alpha/data/notes.jsonl"),
    "rule 7: another book's release": ({"books/alpha/data/k.json": '{"other": 1}\n'},
                                       "private repo's books/other/release/data/kept.json"),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_each_rule_refuses_a_tree_built_to_break_it(world, capsys, case):
    files, want = CASES[case]
    assert want in problems(world, capsys, files)


def test_a_file_over_10_mb_is_refused(world, capsys):
    big = "a" * (pc.MAX_BYTES + 1)
    assert "over 10,000,000" in problems(world, capsys, {"books/alpha/big.txt": big})


def test_a_symlink_is_refused(world, capsys):
    (world["books"] / "books/alpha/link").symlink_to("README.md")
    assert "rule 6: books/alpha/link: a symlink" in problems(world, capsys, {})


def test_the_audit_plan_folder_is_allowed(world, capsys):
    """data/audit/ (the audit plan) isn't books/<id>/audit/ (the seed's place)."""
    assert problems(world, capsys, {"books/alpha/data/audit/plan.json": '{"plan": 1}\n'}) == ""


def test_no_private_mode_skips_rule_7_but_not_the_content_checks(world, capsys):
    err = problems(world, capsys, {"books/alpha/data/notes.jsonl": ANSWER,
                                   "books/alpha/data/x.json": json.dumps({"format": pc.SEED_FORMAT})},
                   private=False)
    assert "rule 7:" not in err and "a 'grabar-ocr audit seed' file" in err


def test_rule_7_skips_empty_files_the_audit_folder_and_the_books_own_release(world, capsys):
    # The private clone tracks an empty .lock; its audit/ file is unreadable (mode 0), so
    # opening it would raise; books/alpha/release/ is what is being published.
    files = {"books/alpha/empty.txt": "", "books/alpha/data/seedlike.json": '{"seed": "x"}\n',
             "books/alpha/data/kept.json": '{"kept": 1}\n'}
    assert problems(world, capsys, files) == ""


def test_rule_7_finds_an_answer_in_the_private_history(world, capsys):
    """An answer since changed in the private repo is still an answer (by blob id)."""
    (world["priv"] / "transcriptions/ceiling.jsonl").write_text(ANSWER + ANSWER)
    git(world["priv"], "commit", "-qam", "changed")
    err = problems(world, capsys, {"books/alpha/data/old.jsonl": ANSWER})
    assert "transcriptions/ceiling.jsonl (in its history)" in err


def test_a_sparse_or_dirty_private_clone_is_refused(world, capsys):
    priv = world["priv"]
    (priv / "transcriptions/ceiling.jsonl").write_text("changed\n")
    with pytest.raises(pc.CheckError, match="uncommitted changes"):
        pc.private_root(priv)
    git(priv, "checkout", "-q", "--", ".")
    assert pc.private_root(priv) == priv.resolve()  # an untracked file (the seed) is fine
    git(priv, "config", "core.sparseCheckout", "true")
    with pytest.raises(pc.CheckError, match="sparse"):
        pc.private_root(priv)


def test_refused_without_the_private_clone(world, capsys):
    argv = [str(world["books"]), "--registry", str(world["registry"]),
            "--private", str(world["tmp"] / "missing")]
    assert pc.main(argv) == 2
    assert "no private clone" in capsys.readouterr().err
    with pytest.raises(pc.CheckError, match="no private clone"):
        pc.private_root(None, {"GRABAR_OCR_PRIVATE": str(world["tmp"] / "missing")})


# --- rule 8 ------------------------------------------------------------------------------

CARRIERS = {
    "the groups' format": ("data/freezes/c.jsonl",
                           json.dumps({"format": pc.GROUPS_FORMAT}) + "\n", "gemini-engine groups"),
    "a labeler bundle": ("bundle/page_0001.jsonl",
                         json.dumps({"format": pc.BUNDLE_FORMAT, "version": 4}) + "\n",
                         "'labeler-seed' file"),
    "a per-line group key": ("seeding_report.jsonl",
                             '{"n": 1}\n{"line_id": "x", "group": "flagged"}\n', "'group' key"),
    "a nested group key": ("data/x.json", '{"lines": [{"group": "consensus"}]}', "'group' key"),
    "an outputs page": ("outputs/page_0001.jsonl",
                        json.dumps({"format": pc.OUTPUTS_FORMAT, "engine": "tess"}) + "\n",
                        "'grabar-ocr outputs page' file"),
    "an engine's predictions": ("data/ocr_predictions/tess.json",
                                json.dumps({"engine": "tess", "lines": {"r1": "Ա"}}),
                                "an engine's predictions"),
    "a segmentation file's readings": (
        "data/lineseg_survey/paddle-filled/pages/page_1/segmentation.json",
        json.dumps({"page": 1, "tool": "paddle-filled", "lines": [
            {"id": "line_001", "boundary": [[0, 0]], "baseline": [[0, 0]], "bbox": [0, 0, 1, 1]},
            {"id": "line_002", "boundary": [[0, 0]], "baseline": [[0, 0]], "bbox": [0, 0, 1, 1],
             "text": "Ա", "source": "hyocr-paddle"}]}, indent=1),
        "a reading beside a line's box"),
    "a renamed segmentation file": (
        "data/layout/p1.jsonl",
        '{"n": 1}\n' + json.dumps({"lines": [{"boundary": [], "baseline": [], "text": "Ա"}]},
                                   ensure_ascii=False) + "\n",
        "a reading beside a line's box"),
    "the draft's flag": ("draft/page_0007.md", "text ⚑\n", "flag ⚑"),
    "the engines' line": ("draft/page_0008.md", "&nbsp;↳ tess: Ա · paddle: Բ\n", "engines' line"),
}


def final_export(kind: str = "final", pages: int = 2) -> dict[str, str]:
    head = {"format": pc.CORRECTIONS_FORMAT, "version": 1, "release": {"kind": kind}}
    return {f"books/alpha/data/corrections/alpha-2026/page_{n:04d}.jsonl":
            json.dumps(head) + '\n{"line_id": "a", "group": "consensus"}\n'
            for n in range(1, pages + 1)}


@pytest.mark.parametrize("case", sorted(CARRIERS))
def test_rule_8_refuses_a_carrier_before_the_final_release(world, capsys, case):
    path, text, want = CARRIERS[case]
    err = problems(world, capsys, {f"books/alpha/{path}": text})
    assert f"rule 8: books/alpha/{path}" in err and want in err and "no final release" in err


SEGMENTATION = "data/lineseg_survey/paddle-filled/pages/page_{}/segmentation.json"


def _segmentation(text: str | None) -> str:
    line = {"id": "line_001", "boundary": [[0, 0]], "baseline": [[0, 0]], "bbox": [0, 0, 1, 1],
            "source": "hyocr-paddle"}
    if text is not None:
        line["text"] = text
    return json.dumps({"page": 1, "tool": "paddle-filled", "lines": [line]}, indent=1)


@pytest.mark.parametrize("text", [None, "", "  "])
def test_a_segmentation_file_without_readings_passes(world, capsys, text):
    assert problems(world, capsys, {f"books/alpha/{SEGMENTATION.format(1)}":
                                    _segmentation(text)}) == ""


def test_a_segmentation_file_with_readings_is_refused_in_a_range_and_left_out_by_publish(
        world, capsys):
    repo = world["books"]
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, {f"books/alpha/{SEGMENTATION.format(1)}": _segmentation("Ա")}, "add")
    assert run(world, "--range", f"{base}..HEAD", "--repo", str(repo)) == 1
    assert "a reading beside a line's box" in capsys.readouterr().err
    src = init(world["tmp"] / "grabar-alpha")
    commit(src, {"README.md": "# alpha\n", SEGMENTATION.format(1): _segmentation("Ա"),
                 SEGMENTATION.format(2): _segmentation(None)})
    assert publish.main(publish_argv(world, src)) == 0
    out = capsys.readouterr().out
    assert f"left out (rule 8): {SEGMENTATION.format(1)}: a reading beside a line's box" in out
    assert SEGMENTATION.format(2) not in out and ", 1 left out;" in out


READING = "a reading beside a line's box ('text', as a segmentation file's)"
# A reading beside a line's box, in the shapes a renamed or reshaped copy could take.
READING_SHAPES = {
    "bare line records in JSONL": '{"n": 1}\n{"id": "l1", "boundary": [], "text": "Ա"}\n',
    "a top-level list of pages": '[{"page": 1, "lines": [{"bbox": [0, 0, 1, 1], "text": "Ա"}]}]',
    "pages under another key":
        '{"book": {"pages": {"1": {"lines": [{"polygon": [], "text": "Ա"}]}}}}',
    "lines as a dict": '{"lines": {"l1": {"baseline": [], "text": "Ա"}}}',
    "the key regions": '{"regions": [{"boundary": [], "text": "Ա"}]}',
    "only a bbox, no baseline": '{"lines": [{"bbox": [0, 0, 1, 1], "text": "Ա"}]}',
    "text nested in words": '{"lines": [{"bbox": [0, 0, 1, 1], "words": [{"text": "Ա"}]}]}',
    "an escaped key": '{"lines": [{"boundary": [], "\\u0074ext": "\\u0531"}]}',
    "the key spelled Text": '{"lines": [{"BBox": [], "Text": "Ա"}]}',
}
NOT_READINGS = {
    "boxes with no text": '{"lines": [{"boundary": [], "baseline": [], "bbox": [0, 0, 1, 1]}]}',
    "an empty text": '{"lines": [{"bbox": [0, 0, 1, 1], "text": " "}]}',
    "a text with no box": '{"title": "x", "text": "Ա"}',
    "a box and a text in two sibling objects": '{"a": {"bbox": []}, "b": {"text": "Ա"}}',
}


@pytest.mark.parametrize("shape", sorted(READING_SHAPES))
def test_a_reading_beside_a_box_is_a_carrier_in_any_shape(shape):
    assert READING in pc.carriers(pc.facts(READING_SHAPES[shape].encode()))


@pytest.mark.parametrize("shape", sorted(NOT_READINGS))
def test_no_reading_beside_a_box_is_no_carrier(shape):
    assert pc.carriers(pc.facts(NOT_READINGS[shape].encode())) == []


def test_a_reshaped_reading_is_refused_in_a_book_folder(world, capsys):
    err = problems(world, capsys, {"books/alpha/data/x.txt": READING_SHAPES["an escaped key"]})
    assert "rule 8: books/alpha/data/x.txt" in err and "a reading beside a line's box" in err


def _nested(depth: int, inner: str = "[]") -> str:
    """``inner`` (one level itself) inside ``depth - 1`` arrays: ``depth`` levels in all."""
    return "[" * (depth - 1) + inner + "]" * (depth - 1)


TOO_DEEP = f"JSON nested deeper than {pc.MAX_DEPTH} levels, too deep to check"
TOO_LONG = "JSON holding an integer over Python's digit limit, too long to read"
# Files the content checks can't read whole: deeper than MAX_DEPTH, past the recursion
# _segment_text would hit (~1,000), and past what json.loads parses (about 1,000 levels on
# Python 3.11, which the grabar-books Action runs, and 10,000 on 3.13: 200,000 is past both,
# so its RecursionError is caught on every version).
DEEP_FILES = {
    "just past the limit": ("x.json", _nested(pc.MAX_DEPTH + 1)),
    "1,000 levels": ("x.json", _nested(1_000)),
    "too deep for json.loads": ("x.json", _nested(200_000)),
    "one deep line in JSONL": ("x.jsonl", '{"n": 1}\n' + _nested(1_000) + "\n{\"n\": 2}\n"),
    "a JSONL line too deep for json.loads": (
        "y.jsonl", '{"n": 1}\n' + _nested(200_000) + "\n{\"n\": 2}\n"),
    "deep under a key": ("x.txt", '{"lines": [{"w": ' + _nested(500) + "}]}"),
}


@pytest.mark.parametrize("case", sorted(DEEP_FILES))
def test_a_file_nested_too_deep_is_refused_by_name(world, capsys, case):
    name, text = DEEP_FILES[case]
    assert TOO_DEEP in pc.facts(text.encode()).unreadable
    commit(world["books"], {f"books/alpha/data/{name}": text})
    capsys.readouterr()
    assert run(world, str(world["books"])) == 1  # as any other refusal
    err = capsys.readouterr().err
    assert f"rule 6: books/alpha/data/{name}: {TOO_DEEP}" in err
    assert "Traceback" not in err and "RecursionError" not in err


def test_a_file_at_a_realistic_depth_is_still_checked(world, capsys):
    """At MAX_DEPTH itself a file is read whole: a reading beside a box at that depth is a
    carrier, and the same boxes with no reading pass."""
    # The line record is a level and its bbox another: MAX_DEPTH levels in all.
    reading = _nested(pc.MAX_DEPTH - 1, '{"bbox": [0, 0, 1, 1], "text": "Ա"}')
    plain = _nested(pc.MAX_DEPTH - 1, '{"bbox": [0, 0, 1, 1]}')
    assert not pc.facts(reading.encode()).unreadable
    assert TOO_DEEP in pc.facts(("[" + reading + "]").encode()).unreadable  # one level more
    assert READING in pc.carriers(pc.facts(reading.encode()))
    err = problems(world, capsys, {"books/alpha/data/r.json": reading,
                                   "books/alpha/data/p.json": plain})
    assert "rule 8: books/alpha/data/r.json" in err and READING in err
    assert "p.json" not in err and TOO_DEEP not in err


def test_a_reading_hidden_past_the_limit_is_refused_not_passed(world, capsys):
    """A reading beside a box nested past MAX_DEPTH, which rule 8's walk never reaches, is
    refused by rule 6, even after a final release (where rule 8 would allow a carrier)."""
    hidden = '{"lines": [{"bbox": [0, 0, 1, 1], "w": ' + _nested(
        pc.MAX_DEPTH + 1, '{"text": "Ա"}') + "}]}"
    for files in ({}, final_export()):
        commit(world["books"], {"books/alpha/data/h.json": hidden, **files})
        capsys.readouterr()
        assert run(world, str(world["books"])) == 1
        assert f"rule 6: books/alpha/data/h.json: {TOO_DEEP}" in capsys.readouterr().err


def test_a_commit_message_too_deep_is_refused(world, capsys):
    repo = world["books"]
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, {}, _nested(1_000))
    capsys.readouterr()
    assert run(world, "--range", f"{base}..HEAD", "--repo", str(repo)) == 1
    assert f"its message holds {TOO_DEEP}" in capsys.readouterr().err


def _dup(key: str) -> str:
    return f"JSON with a duplicate key {key!r}, one of whose values would go unchecked"


# Valid JSON Python can't read whole: refused under rule 6, never read as not JSON.
UNREADABLE = {
    "an integer over the digit limit": ('{"n": ' + "1" * 5_000 + "}", TOO_LONG),
    "a long integer on a JSONL line": ('{"n": 1}\n[' + "9" * 5_000 + "]\n", TOO_LONG),
    "a duplicate key at the top": ('{"page": 1, "page": 2}', _dup("page")),
    "a duplicate key nested": ('{"lines": [{"id": "a", "bbox": [], "id": "b"}]}', _dup("id")),
    "a duplicate key on a JSONL line": ('{"n": 1}\n{"x": {"k": 1, "k": 2}}\n', _dup("k")),
}


@pytest.mark.parametrize("case", sorted(UNREADABLE))
def test_json_python_cannot_read_whole_is_refused_by_name(world, capsys, case):
    text, why = UNREADABLE[case]
    assert pc.facts(text.encode()).unreadable == {why}
    commit(world["books"], {"books/alpha/data/u.txt": text})
    capsys.readouterr()
    assert run(world, str(world["books"])) == 1
    err = capsys.readouterr().err
    assert f"rule 6: books/alpha/data/u.txt: {why}" in err and "Traceback" not in err


def test_a_reading_hidden_by_a_duplicate_key_is_refused(world, capsys):
    """json keeps a repeated key's last value, so an empty ``text`` after the reading would
    hide it from rule 8: the file is refused, even after a final release."""
    hidden = '{"lines": [{"bbox": [0, 0, 1, 1], "text": "Ա", "text": ""}]}'
    assert pc.carriers(pc.facts(hidden.encode())) == []
    for files in ({}, final_export()):
        commit(world["books"], {"books/alpha/data/h.json": hidden, **files})
        capsys.readouterr()
        assert run(world, str(world["books"])) == 1
        assert f"rule 6: books/alpha/data/h.json: {_dup('text')}" in capsys.readouterr().err


def test_a_commit_message_with_a_duplicate_key_is_refused(world, capsys):
    repo = world["books"]
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, {}, '{"a": 1, "a": 2}')
    capsys.readouterr()
    assert run(world, "--range", f"{base}..HEAD", "--repo", str(repo)) == 1
    assert f"its message holds {_dup('a')}" in capsys.readouterr().err


def test_publish_refuses_a_file_too_deep_to_check(world, capsys):
    src = init(world["tmp"] / "grabar-alpha")
    commit(src, {"README.md": "# alpha\n", "data/deep.json": _nested(1_000)})
    assert publish.main(publish_argv(world, src)) == 1
    assert f"rule 6: books/alpha/data/deep.json: {TOO_DEEP}" in capsys.readouterr().err


def test_the_tonatsoyts_baseline_in_this_repo_is_untouched():
    """Rule 8 reads only a grabar-books tree: the Տօնացոյց's own baseline in grabar-ocr
    carries its readings (a copy into grabar-books would be refused) and keeps the bytes
    its manifest pins."""
    import hashlib

    base = REPO / "data" / "lineseg_survey" / "paddle-filled"
    pinned = json.loads((base / "baseline_sha256.json").read_text())
    page = base / "pages" / "page_520" / "segmentation.json"
    data = page.read_bytes()
    assert pc.facts(data).segment_text
    assert hashlib.sha256(data).hexdigest() == pinned["520"]


def test_rule_8_allows_the_carriers_after_the_final_release(world, capsys):
    files = {f"books/alpha/{p}": t for p, t, _ in CARRIERS.values()}
    assert problems(world, capsys, {**files, **final_export()}) == ""


@pytest.mark.parametrize("path", [".github/workflows/check.yml", ".githooks/notes", "README.md"])
def test_rule_8_checks_files_in_no_books_folder_even_after_a_final_release(world, capsys, path):
    err = problems(world, capsys, {path: "a line ↳ tess: Ա ⚑\n", **final_export()})
    assert f"rule 8: {path}: the draft's flag ⚑, in no book's folder" in err


def test_a_draft_export_or_one_draft_page_is_no_final_release(world, capsys):
    path, text, _ = CARRIERS["the draft's flag"]
    assert "rule 8" in problems(world, capsys, {f"books/alpha/{path}": text,
                                                **final_export("draft")})
    one_draft = final_export()
    one_draft.update({k: v.replace('"final"', '"draft"')
                      for k, v in list(final_export(pages=1).items())})
    assert "rule 8" in problems(world, capsys, one_draft)


# --- git ranges and the hook --------------------------------------------------------------


def test_an_answer_added_then_deleted_in_the_range_is_refused(world, capsys):
    repo = world["books"]
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, {"books/alpha/data/notes.jsonl": ANSWER}, "add")
    commit(repo, {"books/alpha/data/notes.jsonl": None}, "delete")
    assert run(world, str(repo)) == 0  # the tree as it ends is clean
    capsys.readouterr()
    assert run(world, "--range", f"{base}..HEAD", "--repo", str(repo)) == 1
    err = capsys.readouterr().err
    assert "rule 7: books/alpha/data/notes.jsonl" in err and "1 failure(s) in 2 commit(s)" in err


def test_pre_push_checks_each_refs_new_commits(world, capsys):
    repo, tmp = world["books"], world["tmp"]
    pushed = _remote(world)
    commit(repo, {"books/alpha/data/notes.jsonl": ANSWER}, "add")
    head = commit(repo, {"books/alpha/data/notes.jsonl": None}, "delete")
    line = f"refs/heads/main {head} refs/heads/main {pushed}"
    assert run(world, "--pre-push", "origin", "--repo", str(repo), stdin=[line]) == 1
    assert "1 failure(s) in 2 commit(s)" in capsys.readouterr().err
    # A new branch: only what the remote doesn't have; a deleted ref sends nothing.
    new = f"refs/heads/x {pushed} refs/heads/x {ZERO}"
    gone = f"(delete) {ZERO} refs/heads/y {pushed}"
    assert run(world, "--pre-push", "origin", "--repo", str(repo), stdin=[new, gone]) == 0
    assert "0 commit(s) pass" in capsys.readouterr().out
    # Without the private clone, the hook refuses.
    argv = ["--pre-push", "origin", "--repo", str(repo), "--registry", str(world["registry"]),
            "--private", str(tmp / "missing")]
    assert pc.main(argv, stdin=[line]) == 2


def _remote(world) -> str:
    repo, tmp = world["books"], world["tmp"]
    remote = tmp / "remote.git"
    git(tmp, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "main")
    return git(repo, "rev-parse", "HEAD")


def pre_push(world, *lines: str) -> int:
    return run(world, "--pre-push", "origin", "--repo", str(world["books"]), stdin=list(lines))


def test_a_force_push_and_an_unknown_remote_sha_check_every_new_commit(world, capsys):
    repo = world["books"]
    pushed = _remote(world)
    git(repo, "reset", "-q", "--hard", "HEAD")
    git(repo, "commit", "-q", "--amend", "-m", "rewritten")
    head = commit(repo, {"books/alpha/data/notes.jsonl": ANSWER})
    assert pre_push(world, f"refs/heads/main {head} refs/heads/main {pushed}") == 1
    assert "2 commit(s)" in capsys.readouterr().err  # the amended commit and the answer
    assert pre_push(world, f"refs/heads/main {head} refs/heads/main {'1' * 40}") == 1
    assert "rule 7" in capsys.readouterr().err


def test_a_commit_message_is_checked(world, capsys):
    repo = world["books"]
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "-q", "--allow-empty", "-m", "draft ⚑ notes")
    assert run(world, "--range", f"{base}..HEAD", "--repo", str(repo)) == 1
    assert "its message holds the draft's flag ⚑" in capsys.readouterr().err


def test_tags_are_peeled_and_their_messages_checked(world, capsys):
    repo = world["books"]
    pushed = _remote(world)
    git(repo, "tag", "-a", "v1", "-m", "release one")
    tag = git(repo, "rev-parse", "v1")
    assert pre_push(world, f"refs/tags/v1 {tag} refs/tags/v1 {ZERO}") == 0
    git(repo, "tag", "-a", "v2", "-m", json.dumps({"format": pc.SEED_FORMAT}))
    tag = git(repo, "rev-parse", "v2")
    assert pre_push(world, f"refs/tags/v2 {tag} refs/tags/v2 {ZERO}") == 1
    assert "its message is a 'grabar-ocr audit seed' file" in capsys.readouterr().err
    blob = subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
                          input=ANSWER, capture_output=True, text=True, check=True).stdout.strip()
    git(repo, "tag", "loose", blob)
    assert pre_push(world, f"refs/tags/loose {blob} refs/tags/loose {ZERO}") == 1
    assert "points at a blob, not a commit" in capsys.readouterr().err
    tree = git(repo, "rev-parse", "HEAD^{tree}")
    assert pre_push(world, f"refs/heads/t {tree} refs/heads/t {ZERO}") == 1
    assert "points at a tree" in capsys.readouterr().err
    assert pushed


def test_a_tag_message_too_deep_or_with_a_duplicate_key_is_refused(world, capsys):
    repo = world["books"]
    _remote(world)
    for name, msg, why in [("deep", _nested(1_000), TOO_DEEP), ("dup", '{"a": 1, "a": 2}',
                                                                 _dup("a"))]:
        git(repo, "tag", "-a", name, "-m", msg)
        tag = git(repo, "rev-parse", name)
        capsys.readouterr()
        assert pre_push(world, f"refs/tags/{name} {tag} refs/tags/{name} {ZERO}") == 1
        assert f"(tag {tag[:12]}): its message holds {why}" in capsys.readouterr().err


def test_the_hook_reads_rule_3_from_origin_main_not_the_working_tree(world, capsys):
    code = init(world["tmp"] / "code")
    moved = REGISTRY.replace('root = "../grabar-books/books/alpha"', 'root = "../somewhere"')
    commit(code, {"books/books.toml": moved})
    git(code, "update-ref", "refs/remotes/origin/main", "HEAD")
    (code / "books/books.toml").write_text(REGISTRY)  # an uncommitted edit back
    argv = [str(world["books"]), "--code", str(code), "--private", str(world["priv"])]
    assert pc.main(argv) == 1
    assert "its registry root is '../somewhere'" in capsys.readouterr().err
    git(code, "commit", "-qam", "back")
    assert pc.main(argv) == 1  # not pushed: origin/main is unchanged
    git(code, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert pc.main(argv) == 0


HOOK = REPO / "books" / "pre-push"


@pytest.fixture
def hooked(tmp_path: Path) -> dict[str, Path]:
    """grabar-books with the hook, and beside it a code checkout (books/ only, at
    origin/main) and a private clone, as the hook finds them."""
    code = init(tmp_path / "grabar-ocr")
    commit(code, {"books/__init__.py": (REPO / "books/__init__.py").read_text(),
                  "books/public_check.py": (REPO / "books/public_check.py").read_text(),
                  "books/books.toml": REGISTRY, ".gitignore": "__pycache__/\n"})
    git(code, "update-ref", "refs/remotes/origin/main", "HEAD")
    priv = init(tmp_path / "grabar-ocr-private")
    commit(priv, {"transcriptions/ceiling.jsonl": ANSWER})
    pub = init(tmp_path / "grabar-books")
    commit(pub, {"LICENSE": LICENCE, "README.md": "# grabar-books\n", **book_files()})
    return {"code": code, "priv": priv, "books": pub}


def run_hook(where: dict[str, Path], *lines: str, env: dict | None = None):
    environ = {k: v for k, v in os.environ.items() if k != "GRABAR_OCR_PRIVATE"}
    return subprocess.run(["sh", str(HOOK), "origin", "url"], cwd=where["books"],
                          input="".join(f"{ln}\n" for ln in lines), capture_output=True,
                          text=True, env={**environ, **(env or {})})


@pytest.mark.skipif(shutil.which("uv") is None, reason="the hook runs the check with uv")
def test_the_hook_end_to_end(hooked):
    pub = hooked["books"]
    base = git(pub, "rev-parse", "HEAD")
    assert os.access(HOOK, os.X_OK)
    r = run_hook(hooked, f"refs/heads/main {base} refs/heads/main {ZERO}")
    assert r.returncode == 0, r.stderr
    assert "pass; registry: origin/main of" in r.stdout
    head = commit(pub, {"books/alpha/data/notes.jsonl": ANSWER})
    commit(pub, {"books/alpha/data/notes.jsonl": None})
    tip = git(pub, "rev-parse", "HEAD")
    r = run_hook(hooked, f"refs/heads/main {tip} refs/heads/main {base}")
    assert r.returncode == 1 and f"{head[:12]}: rule 7" in r.stderr
    # Without the private clone, refused.
    r = run_hook(hooked, f"refs/heads/main {base} refs/heads/main {ZERO}",
                 env={"GRABAR_OCR_PRIVATE": str(hooked["priv"].parent / "missing")})
    assert r.returncode == 2 and "no private clone" in r.stderr


@pytest.mark.parametrize("how", ["uncommitted", "committed, not on origin/main", "untracked"])
def test_the_hook_refuses_a_code_checkout_off_origin_main(hooked, how):
    code = hooked["code"]
    if how == "uncommitted":
        (code / "books/books.toml").write_text(REGISTRY + "\n# edited\n")
    elif how == "untracked":
        (code / "books/extra.py").write_text("x = 1\n")
    else:
        commit(code, {"books/books.toml": REGISTRY + "\n# edited\n"})
    base = git(hooked["books"], "rev-parse", "HEAD")
    r = run_hook(hooked, f"refs/heads/main {base} refs/heads/main {ZERO}")
    assert r.returncode == 1 and "isn't origin/main's" in r.stderr


def test_the_hook_refuses_without_the_code_checkout(tmp_path):
    pub = init(tmp_path / "grabar-books")
    commit(pub, {"LICENSE": LICENCE})
    r = run_hook({"books": pub}, f"refs/heads/main {ZERO} refs/heads/main {ZERO}")
    assert r.returncode == 1 and "no grabar-ocr checkout" in r.stderr


# --- publish ------------------------------------------------------------------------------


@pytest.fixture
def source(world) -> Path:
    """A book's data root as a git repo (as grabar-chashots is), with rule-8 carriers."""
    src = init(world["tmp"] / "grabar-alpha")
    commit(src, {"README.md": "# alpha\n", ".gitignore": "/runs/\n",
                 "data/verified_lines/page_0001.json": '{"page": 1, "lines": []}\n',
                 "data/freezes/c.jsonl": json.dumps({"format": pc.GROUPS_FORMAT}) + "\n",
                 "draft/page_0001.md": "text ⚑\n", "draft/page_0002.md": "clean\n",
                 "LICENSE": "another licence\n"})
    (src / "uncommitted.txt").write_text("x\n")
    (src / "runs").mkdir()
    (src / "runs" / "scratch.png").write_bytes(b"\x89PNG")
    return src


def publish_argv(world, source: Path, *extra: str) -> list[str]:
    return ["alpha", "--from", str(source), "--to", str(world["books"]), "--registry",
            str(world["registry"]), "--private", str(world["priv"]), "--code-commit", "c0de",
            *extra]


def test_publish_is_a_dry_run_by_default(world, source, capsys):
    before = git(world["books"], "status", "--porcelain")
    assert publish.main(publish_argv(world, source)) == 0
    out = capsys.readouterr().out
    assert "dry run" in out and "left out (rule 8): data/freezes/c.jsonl" in out
    assert "left out (rule 8): draft/page_0001.md" in out
    assert git(world["books"], "status", "--porcelain") == before


def test_publish_writes_the_staged_book_and_never_commits(world, source, capsys):
    dest = world["books"]
    head = git(dest, "rev-parse", "HEAD")
    assert publish.main(publish_argv(world, source, "--write")) == 0
    assert git(dest, "rev-parse", "HEAD") == head
    folder = dest / "books" / "alpha"
    got = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    assert got == [".gitignore", "BOOK.toml", "LICENSE", "README.md",
                   "data/verified_lines/page_0001.json", "draft/page_0002.md"]
    assert (folder / "LICENSE").read_text() == LICENCE
    assert 'id = "alpha"' in (folder / "BOOK.toml").read_text()
    assert 'code_commit = "c0de"' in (folder / "BOOK.toml").read_text()
    assert git(source, "rev-parse", "HEAD") in capsys.readouterr().out
    # The written tree passes the check as committed.
    commit(dest, {})
    assert run(world, "--range", f"{head}..HEAD", "--repo", str(dest)) == 0
    # A second publish refuses uncommitted changes, and removes what the copy dropped.
    (folder / "README.md").write_text("edited\n")
    assert publish.main(publish_argv(world, source, "--write")) == 2
    git(dest, "checkout", "-q", "--", ".")
    commit(source, {"draft/page_0002.md": None})
    assert publish.main(publish_argv(world, source, "--write")) == 0
    assert not (folder / "draft").exists()


def test_publish_checks_the_registry_before_it_reads_anything(world, capsys):
    argv = ["elsewhere", "--from", str(world["tmp"] / "no-such-root"), "--to",
            str(world["books"]), "--registry", str(world["registry"]),
            "--private", str(world["tmp"] / "missing")]
    assert publish.main(argv) == 1
    assert "rule 3: books/elsewhere: its registry root" in capsys.readouterr().err
    assert publish.main(["nope", *argv[1:]]) == 1


def test_publish_refuses_a_tree_rule_and_writes_nothing(world, source, capsys):
    commit(source, {"data/notes.jsonl": ANSWER, "transcriptions/a.json": "{}\n"})
    assert publish.main(publish_argv(world, source, "--write")) == 1
    err = capsys.readouterr().err
    assert "rule 7: books/alpha/data/notes.jsonl" in err and "rule 5" in err
    assert not (world["books"] / "books" / "alpha" / "draft").exists()


def test_publish_refuses_without_the_private_clone(world, source, capsys):
    argv = publish_argv(world, source)
    argv[argv.index("--private") + 1] = str(world["tmp"] / "missing")
    assert publish.main(argv) == 2
    assert "no private clone" in capsys.readouterr().err


def test_publish_from_a_repo_subfolder(world, capsys):
    """A root that is a folder of a repo (a book's release/ in the private repo, D4)."""
    repo = init(world["tmp"] / "prepared")
    commit(repo, {"books/alpha/release/README.md": "# alpha\n",
                  "books/alpha/release/data/x.json": '{"x": 1}\n',
                  "books/alpha/transcriptions/t.json": "{}\n"})
    argv = publish_argv(world, repo / "books" / "alpha" / "release", "--write")
    assert publish.main(argv) == 0, capsys.readouterr().err
    folder = world["books"] / "books" / "alpha"
    got = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    assert got == ["BOOK.toml", "LICENSE", "README.md", "data/x.json"]


def test_publish_refuses_the_destination_as_its_source(world, capsys):
    argv = publish_argv(world, world["books"] / "books" / "alpha")
    assert publish.main(argv) == 2
    assert "is the destination" in capsys.readouterr().err


# --- the constants written out, pinned to their sources -----------------------------------


def test_the_constants_match_their_sources():
    from grabar_shared.audit import SEED_FORMAT
    from labeler import bundle, cli, export, snapshot

    from dev.ocr_eval import gemini_engine, outputs

    assert pc.PRIVATE_FILES == frozenset(export.PRIVATE_FILES)
    assert (pc.PRIVATE_FORMAT, pc.CORRECTIONS_FORMAT) == (export.PRIVATE_FORMAT, export.FORMAT)
    assert pc.SEED_FORMAT == SEED_FORMAT
    assert pc.GROUPS_FORMAT == gemini_engine.FORMAT
    assert pc.BUNDLE_FORMAT == bundle.FORMAT
    assert pc.SNAPSHOT_FORMAT == snapshot.FORMAT
    assert pc.OUTPUTS_FORMAT == outputs.PAGE_FORMAT
    assert pc.PUBLIC_ROOT == cli.PUBLIC_ROOT  # gold reads a published book's folder


def test_engine_readings_are_carriers_as_their_writers_write_them():
    """An outputs page as ``outputs.page_bytes`` writes it, and a committed predictions
    file (``{"engine", "lines"}``, dev/ocr_eval/common.py)."""
    from dev.ocr_eval import outputs

    page = outputs.page_bytes("l", "tess-calfa-n", {"a": 1}, 5, {"r1": "Ա"})
    assert pc.carriers(pc.facts(page)) == ["a 'grabar-ocr outputs page' file"]
    predictions = REPO / "data" / "ocr_predictions" / "dots-mocr.json"
    assert pc.carriers(pc.facts(predictions.read_bytes())) == ["an engine's predictions"]


# --- the real books ------------------------------------------------------------------------


def _private_clone() -> Path | None:
    try:
        return pc.private_root()
    except pc.CheckError:
        return None


@pytest.mark.needs_book("chashots")
@pytest.mark.skipif(_private_clone() is None, reason="needs grabar-ocr-private")
def test_the_published_chashots_passes_again(tmp_path, capsys):
    """The Ճաշոց's folder in grabar-books (its root since D3), published again into a
    scratch grabar-books, passes the check with nothing left out: no line groups, no flag
    and no engines' line went public before its final release (R1)."""
    registry = books.REGISTRY
    dest = init(tmp_path / "grabar-books")
    head = commit(dest, {"LICENSE": LICENCE, "README.md": "# grabar-books\n"})
    src = books.registry()["chashots"].root
    argv = ["chashots", "--from", str(src), "--to", str(dest), "--registry", str(registry),
            "--write"]
    assert publish.main(argv) == 0, capsys.readouterr().err
    out = capsys.readouterr().out
    assert "left out (rule 8)" not in out and ", 0 left out;" in out, out
    commit(dest, {})
    assert pc.main(["--range", f"{head}..HEAD", "--repo", str(dest), "--registry",
                    str(registry)]) == 0, capsys.readouterr().err


SIBLING = REPO.parent / "grabar-books"


@pytest.mark.skipif(not (SIBLING / ".git").exists(), reason="no grabar-books beside this checkout")
def test_the_sibling_grabar_books_passes(capsys):
    """The code repo's suite, on a sibling grabar-books when there is one: its HEAD as
    committed, against this checkout's registry."""
    argv = ["--range", "-1", "HEAD", "--repo", str(SIBLING), "--registry", str(books.REGISTRY)]
    if _private_clone() is None:
        argv.append("--no-private")
    assert pc.main(argv) == 0, capsys.readouterr().err
