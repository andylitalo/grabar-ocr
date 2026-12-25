"""The guard on grabar-books (books/public_check.py) and the copy into it (books/publish.py):
docs/backlog/multi_book_repo.md, "The guard". Every repo here is a throwaway git repo under
tmp_path, standing in for grabar-books, grabar-ocr-private and the code repo's origin/main;
no answer is read into a fixture."""

from __future__ import annotations

import json
import os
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


def test_rule_8_allows_the_carriers_after_the_final_release(world, capsys):
    files = {f"books/alpha/{p}": t for p, t, _ in CARRIERS.values()}
    assert problems(world, capsys, {**files, **final_export()}) == ""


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
    remote = tmp / "remote.git"
    git(tmp, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "main")
    pushed = git(repo, "rev-parse", "HEAD")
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


def test_the_hook_script_runs_the_check_from_the_code_checkout_beside_it():
    hook = REPO / "books" / "pre-push"
    assert os.access(hook, os.X_OK)
    subprocess.run(["sh", "-n", str(hook)], check=True)
    text = hook.read_text()
    assert '"$books/../grabar-ocr"' in text and "books.public_check --pre-push" in text
    assert "--no-private" not in text.split("set -eu")[1]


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


def test_publish_refuses_the_destination_as_its_source(world, capsys):
    argv = publish_argv(world, world["books"] / "books" / "alpha")
    assert publish.main(argv) == 2
    assert "is the destination" in capsys.readouterr().err


# --- the constants written out, pinned to their sources -----------------------------------


def test_the_constants_match_their_sources():
    from grabar_shared.audit import SEED_FORMAT
    from labeler import bundle, export

    from dev.ocr_eval import gemini_engine

    assert pc.PRIVATE_FILES == frozenset(export.PRIVATE_FILES)
    assert (pc.PRIVATE_FORMAT, pc.CORRECTIONS_FORMAT) == (export.PRIVATE_FORMAT, export.FORMAT)
    assert pc.SEED_FORMAT == SEED_FORMAT
    assert pc.GROUPS_FORMAT == gemini_engine.FORMAT
    assert pc.BUNDLE_FORMAT == bundle.FORMAT


# --- the real books ------------------------------------------------------------------------


def _private_clone() -> Path | None:
    try:
        return pc.private_root()
    except pc.CheckError:
        return None


@pytest.mark.needs_book("chashots")
@pytest.mark.skipif(_private_clone() is None, reason="needs grabar-ocr-private")
def test_the_chashots_tracked_files_pass_once_published(tmp_path, capsys):
    """D1's done condition: a scratch copy of the Ճաշոց's tracked files, published into a
    scratch grabar-books with its root moved there (as D3 will), passes the check."""
    registry = tmp_path / "books.toml"
    text = books.REGISTRY.read_text(encoding="utf-8")
    old = 'root = "../grabar-chashots"'
    assert old in text
    registry.write_text(text.replace(old, 'root = "../grabar-books/books/chashots"'))
    dest = init(tmp_path / "grabar-books")
    head = commit(dest, {"LICENSE": LICENCE, "README.md": "# grabar-books\n"})
    src = books.registry()["chashots"].root
    argv = ["chashots", "--from", str(src), "--to", str(dest), "--registry", str(registry),
            "--write"]
    assert publish.main(argv) == 0, capsys.readouterr().err
    out = capsys.readouterr().out
    assert "left out (rule 8): data/freezes/" in out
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
