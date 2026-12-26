"""The PreToolUse guard that keeps grabar-worker and grabar-reviewer inside their grants."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "subagent_guard.py"


def _guard(
    role: str, tool: str, tool_input: dict, project_dir: Path, cwd: Path, env: dict | None
) -> subprocess.CompletedProcess:
    event = {"tool_name": tool, "tool_input": tool_input, "cwd": str(cwd)}
    return subprocess.run(
        [sys.executable, str(GUARD), role],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        cwd=cwd,
        env={"CLAUDE_PROJECT_DIR": str(project_dir), "PATH": "/usr/bin:/bin", **(env or {})},
    )


def run_guard(
    role: str, tool: str, tool_input: dict, project_dir: Path, cwd: Path, env: dict | None = None
) -> int:
    return _guard(role, tool, tool_input, project_dir, cwd, env).returncode


AUDIT_REASON = "The audit seed is the maintainer's: no agent reads it or computes u values."


def audit_guard(
    role: str, tool: str, tool_input: dict, project_dir: Path, cwd: Path, env: dict | None = None
) -> int:
    """2 when the guard blocks for the audit seed, else 0 (allowed, or blocked for another reason)."""
    result = _guard(role, tool, tool_input, project_dir, cwd, env)
    return 2 if result.returncode == 2 and AUDIT_REASON in result.stderr else 0


@pytest.fixture
def dirs(tmp_path: Path) -> tuple[Path, Path]:
    main = tmp_path / "grabar-ocr"
    worktree = tmp_path / "grabar-ocr-task"
    main.mkdir()
    worktree.mkdir()
    return main, worktree


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 70 --squash",
        "cd x && gh pr merge 70",
        "gh api repos/o/r/pulls/70/merge -X PUT",
        "gsutil cp a gs://grabar-ocr-outputs/a",
        "gcloud storage cp a gs://b/a",
        "ln -s ../grabar-ocr/.env .env",
        "cp '../grabar-ocr/.env' .",
        "source ../grabar-ocr/.env",
        "export GEMINI_API_KEY=abc",
        "OPENAI_API_KEY=x uv run python -m dev.ocr_eval.correct",
        "git push --force origin feat/x",
        "git push origin main",
    ],
)
def test_worker_blocked(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert run_guard("worker", "Bash", {"command": command}, main, wt) == 2


@pytest.mark.parametrize(
    "command",
    [
        "git push --force-with-lease origin feat/x",
        "git push -u origin feat/x",
        "gh pr create --base main --title t --body b",
        "gh pr edit 70 --body-file body.md",
        "uv run --extra dev pytest",
        "grep -rn gsutil docs/",
        "ls .venv_ml",
        "git worktree add -b feat/x ../grabar-ocr-x origin/main",
    ],
)
def test_worker_allowed(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert run_guard("worker", "Bash", {"command": command}, main, wt) == 0


@pytest.mark.parametrize(
    "command",
    [
        "git push origin feat/x",
        "git commit -m fix",
        "gh pr comment 70 --body hi",
        "gh pr review 70 --approve",
        "gh api repos/o/r/issues/70/comments -f body=hi",
    ],
)
def test_reviewer_blocked(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert run_guard("reviewer", "Bash", {"command": command}, main, wt) == 2


@pytest.mark.parametrize(
    "command",
    [
        "gh pr view 70 --json files",
        "gh pr diff 70",
        "gh api repos/o/r/pulls/70",
        "git fetch && git checkout --detach origin/feat/x",
        "uv run --extra dev pytest",
    ],
)
def test_reviewer_allowed(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert run_guard("reviewer", "Bash", {"command": command}, main, wt) == 0


def test_writes_to_main_checkout_blocked(dirs: tuple[Path, Path]) -> None:
    main, wt = dirs
    assert run_guard("worker", "Write", {"file_path": str(main / "x.py")}, main, wt) == 2
    assert run_guard("worker", "Write", {"file_path": str(wt / "x.py")}, main, wt) == 0
    assert run_guard("worker", "Read", {"file_path": str(main / "AGENTS.md")}, main, wt) == 0


def test_dotenv_never_read(dirs: tuple[Path, Path]) -> None:
    main, wt = dirs
    assert run_guard("worker", "Read", {"file_path": str(main / ".env")}, main, wt) == 2


def test_reviewer_writes_only_outside_worktrees(dirs: tuple[Path, Path], tmp_path: Path) -> None:
    main, wt = dirs
    scratch = tmp_path / "scratch" / "check.py"
    assert run_guard("reviewer", "Edit", {"file_path": str(wt / "x.py")}, main, wt) == 2
    assert run_guard("reviewer", "Write", {"file_path": str(scratch)}, main, wt) == 0


# ------------------------------------------------------------------ the audit seed
# A fake layout only: the real private repo's audit/ is never read, here or by an agent.

SEED_REL = "audit/review-2026/cycle1/seed.json"


@pytest.fixture
def private(tmp_path: Path, dirs: tuple[Path, Path]) -> Path:
    root = tmp_path / "grabar-ocr-private"
    (root / "audit" / "review-2026" / "cycle1").mkdir(parents=True)
    (root / SEED_REL).write_text('{"seed": "fake"}')
    (root / "transcriptions").mkdir()
    (root / "transcriptions" / "ceiling.json").write_text("{}")
    return root


ROLES = ["worker", "reviewer"]


@pytest.mark.parametrize("role", ROLES)
def test_audit_file_tools_blocked(dirs: tuple[Path, Path], private: Path, role: str) -> None:
    main, wt = dirs
    seed = private / SEED_REL
    (wt / "link").symlink_to(private / "audit")
    (wt / "seed-link.json").symlink_to(seed)
    blocked = [
        ("Read", {"file_path": str(seed)}),
        ("Read", {"file_path": "../grabar-ocr-private/" + SEED_REL}),
        ("Read", {"file_path": str(wt / "link" / "review-2026" / "cycle1" / "seed.json")}),
        ("Read", {"file_path": str(wt / "seed-link.json")}),
        ("Read", {"file_path": str(private / "AUDIT" / "review-2026")}),
        ("Edit", {"file_path": str(seed), "old_string": "a", "new_string": "b"}),
        ("Write", {"file_path": str(private / "audit" / "x.json"), "content": "{}"}),
        ("Grep", {"pattern": "seed", "path": str(private / "audit")}),
        ("Grep", {"pattern": "seed", "path": "../grabar-ocr-private"}),
        ("Glob", {"pattern": "audit/**/*.json", "path": str(private)}),
        ("Glob", {"pattern": str(private / "audit" / "**")}),
        ("Glob", {"pattern": "**/*.json", "path": str(wt / "link")}),
        ("Grep", {"pattern": "seed", "path": str(private), "glob": "transcriptions/**"}),
    ]
    for tool, tool_input in blocked:
        assert audit_guard(role, tool, tool_input, main, wt) == 2, (tool, tool_input)


@pytest.mark.parametrize("role", ROLES)
def test_a_books_audit_blocked(dirs: tuple[Path, Path], private: Path, role: str) -> None:
    """Each book's answers sit in ``books/<id>/`` with its own ``audit/`` (multi_book_repo.md):
    blocked like the root's, whether it exists yet or not; the book's other answers stay open."""
    main, wt = dirs
    (private / "books" / "chashots" / "audit").mkdir(parents=True)
    (private / "books" / "chashots" / "audit" / "seed.json").write_text("{}")
    (private / "books" / "chashots" / "transcriptions").mkdir()
    (wt / "book-link").symlink_to(private / "books" / "chashots" / "audit")
    for tool, tool_input in [
        ("Read", {"file_path": str(private / "books" / "chashots" / "audit" / "seed.json")}),
        ("Read", {"file_path": "../grabar-ocr-private/books/chashots/audit/seed.json"}),
        ("Read", {"file_path": str(wt / "book-link" / "seed.json")}),
        ("Read", {"file_path": str(private / "books" / "later" / "audit" / "s.json")}),
        (
            "Write",
            {"file_path": str(private / "books" / "later" / "audit" / "s.json"), "content": "{}"},
        ),
        ("Grep", {"pattern": "x", "path": str(private / "books")}),
        ("Grep", {"pattern": "x", "path": str(private / "books" / "chashots")}),
        ("Glob", {"pattern": "books/chashots/audit/*", "path": str(private)}),
        ("Glob", {"pattern": "books/*/audit/*", "path": str(private)}),
        ("Glob", {"pattern": "*/audit/*", "path": str(private / "books")}),
    ]:
        assert audit_guard(role, tool, tool_input, main, wt) == 2, (tool, tool_input)
    for command in [
        "cat ../grabar-ocr-private/books/chashots/audit/seed.json",
        'ls "$GRABAR_OCR_PRIVATE/books/chashots/audit"',
        "grep -rn x ../grabar-ocr-private/books",
        "cp -R ../grabar-ocr-private/books/chashots /tmp/s/",
        "rg x ../grabar-ocr-private/books/chashots/",
        'grep -rn x "$GRABAR_OCR_PRIVATE"/books',
        'cp -R "$GRABAR_OCR_PRIVATE"/books/chashots /tmp/s',
        "grep -rn x '../grabar-ocr-private'/books/chashots",
    ]:
        assert audit_guard(role, "Bash", {"command": command}, main, wt) == 2, command
    for tool, tool_input in [
        ("Read", {"file_path": str(private / "books" / "chashots" / "transcriptions" / "p.json")}),
        ("Grep", {"pattern": "x", "path": str(private / "books" / "chashots" / "transcriptions")}),
        ("Glob", {"pattern": "**/seed.json"}),
        ("Glob", {"pattern": "*/transcriptions/*", "path": str(private / "books")}),
    ]:
        assert run_guard(role, tool, tool_input, main, wt) == 0, (tool, tool_input)
    for command in [
        "cat ../grabar-ocr-private/books/chashots/transcriptions/p.json",
        "grep -rn x ../grabar-ocr-private/books/chashots/transcriptions",
        "ls ../grabar-ocr-private/books/chashots",
    ]:
        assert run_guard(role, "Bash", {"command": command}, main, wt) == 0, command


@pytest.mark.parametrize("role", ROLES)
def test_audit_env_var_blocked(dirs: tuple[Path, Path], tmp_path: Path, role: str) -> None:
    main, wt = dirs
    other = tmp_path / "elsewhere" / "priv"
    (other / "audit").mkdir(parents=True)
    env = {"GRABAR_OCR_PRIVATE": str(other)}
    assert (
        audit_guard(role, "Read", {"file_path": str(other / "audit" / "s.json")}, main, wt, env)
        == 2
    )
    assert run_guard(role, "Read", {"file_path": str(other / "notes.json")}, main, wt, env) == 0


@pytest.mark.parametrize("role", ROLES)
def test_audit_relative_env_var_blocked(dirs: tuple[Path, Path], tmp_path: Path, role: str) -> None:
    main, wt = dirs  # a relative GRABAR_OCR_PRIVATE is taken from the main checkout
    other = tmp_path / "elsewhere" / "priv"
    (other / "audit").mkdir(parents=True)
    env = {"GRABAR_OCR_PRIVATE": "../elsewhere/priv"}
    assert (
        audit_guard(role, "Read", {"file_path": str(other / "audit" / "s.json")}, main, wt, env)
        == 2
    )
    assert run_guard(role, "Read", {"file_path": str(other / "notes.json")}, main, wt, env) == 0


@pytest.mark.parametrize("role", ROLES)
def test_audit_copy_blocked(dirs: tuple[Path, Path], tmp_path: Path, role: str) -> None:
    main, wt = dirs  # a copy of the private repo, anywhere: its audit/review-<year> gives it away
    copy = tmp_path / "scratch" / "priv"
    (copy / "audit" / "review-2026" / "cycle1").mkdir(parents=True)
    blocked = [
        ("Read", {"file_path": str(copy / SEED_REL)}),
        ("Read", {"file_path": "../scratch/priv/" + SEED_REL}),
        ("Grep", {"pattern": "seed", "path": str(copy / "audit" / "review-2026")}),
        ("Glob", {"pattern": "audit/review-2026/**", "path": str(copy)}),
    ]
    for tool, tool_input in blocked:
        assert audit_guard(role, tool, tool_input, main, wt) == 2, (tool, tool_input)
    assert run_guard(role, "Read", {"file_path": str(copy / "audit" / "notes.json")}, main, wt) == 0


@pytest.mark.parametrize("role", ROLES)
def test_private_repo_outside_audit_allowed(
    dirs: tuple[Path, Path], private: Path, role: str
) -> None:
    main, wt = dirs
    allowed = [
        ("Read", {"file_path": str(private / "transcriptions" / "ceiling.json")}),
        ("Read", {"file_path": "../grabar-ocr-private/transcriptions/ceiling.json"}),
        ("Grep", {"pattern": "x", "path": str(private / "transcriptions")}),
        ("Grep", {"pattern": "x"}),
        ("Glob", {"pattern": "transcriptions/*.json", "path": str(private)}),
        ("Glob", {"pattern": "**/*.py"}),
        ("Read", {"file_path": str(wt / "data" / "audit" / "review-2026-cycle1.json")}),
    ]
    for tool, tool_input in allowed:
        assert run_guard(role, tool, tool_input, main, wt) == 0, (tool, tool_input)


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize(
    "command",
    [
        "python -c \"import json; json.load(open('../grabar-ocr-private/" + SEED_REL + "'))\"",
        "cat ../grabar-ocr-private/" + SEED_REL,
        "cat /Users/x/church/grabar-ocr-private/audit",
        "cat $GRABAR_OCR_PRIVATE/" + SEED_REL,
        'ls "${GRABAR_OCR_PRIVATE}"/audit',
        "cd ../grabar-ocr-private && cat audit/review-2026/cycle1/seed.json",
        "ls ../priv/audit/review-2026",
        # copies of the private repo's root
        "cp -R ../grabar-ocr-private /tmp/s/priv",
        "cp -a ~/church/grabar-ocr-private/ /tmp/s/",
        "cp -r '../grabar-ocr-private' /tmp/s/priv",
        "rsync -a $GRABAR_OCR_PRIVATE/ /tmp/s/priv",
        'tar -C "${GRABAR_OCR_PRIVATE}" -cf /tmp/s/p.tar .',
        "tar -cf /tmp/s/p.tar ../grabar-ocr-private",
        "ditto ../grabar-ocr-private /tmp/s/priv",
        "zip -r /tmp/s/p.zip ../grabar-ocr-private",
        "git clone ../grabar-ocr-private /tmp/s/priv",
        "git clone -q $GRABAR_OCR_PRIVATE /tmp/s/priv",
        # recursive searches of it
        "grep -rn seed ../grabar-ocr-private",
        "grep -R u ../grabar-ocr-private/",
        "rg seed ../grabar-ocr-private",
        "ag seed $GRABAR_OCR_PRIVATE",
        "find ../grabar-ocr-private -name '*.json'",
        "cd x && find /Users/x/church/grabar-ocr-private/. -type f",
    ],
)
def test_audit_bash_blocked(dirs: tuple[Path, Path], role: str, command: str) -> None:
    main, wt = dirs
    assert audit_guard(role, "Bash", {"command": command}, main, wt) == 2


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize(
    "command",
    [
        "cat ../grabar-ocr-private/transcriptions/ceiling.json",
        "ls ../grabar-ocr-private",
        "cat data/audit/review-2026-cycle1.json",
        "uv run python -m dev.ocr_eval.audit_plan",
        "grep -rn auditor dev/",
        "git log --oneline -5",
        "mkdir /tmp/s/priv && cp -R ../grabar-ocr-private/transcriptions /tmp/s/priv/",
        "grep -rn x ../grabar-ocr-private/transcriptions",
        "rg x ../grabar-ocr-private/transcriptions",
        "find ../grabar-ocr-private/transcriptions -name '*.json'",
        "grep -n x ../grabar-ocr-private",
        "cp ../grabar-ocr-private/transcriptions/ceiling.json /tmp/s/",
        "find . -name '*.py'",
        "git clone https://github.com/o/r /tmp/s/r",
    ],
)
def test_audit_bash_allowed(dirs: tuple[Path, Path], role: str, command: str) -> None:
    main, wt = dirs
    assert run_guard(role, "Bash", {"command": command}, main, wt) == 0


OPEN_SEED = "json.load(open('../grabar-ocr-private/" + SEED_REL + "'))\n"


@pytest.mark.parametrize("role", ROLES)
def test_audit_script_content_blocked(dirs: tuple[Path, Path], tmp_path: Path, role: str) -> None:
    main, wt = dirs
    scratch = tmp_path / "scratch"
    assert (
        audit_guard(
            role, "Write", {"file_path": str(scratch / "u.py"), "content": OPEN_SEED}, main, wt
        )
        == 2
    )
    edits = [{"old_string": "a", "new_string": "p = '$GRABAR_OCR_PRIVATE/audit'"}]
    assert (
        audit_guard(
            role, "MultiEdit", {"file_path": str(scratch / "u.sh"), "edits": edits}, main, wt
        )
        == 2
    )
    assert (
        run_guard(
            role, "Write", {"file_path": str(scratch / "u.py"), "content": "x = 1\n"}, main, wt
        )
        == 0
    )
    assert (
        run_guard(
            role, "Write", {"file_path": str(scratch / "notes.md"), "content": OPEN_SEED}, main, wt
        )
        == 0
    )


def test_audit_content_in_worktree(dirs: tuple[Path, Path]) -> None:
    main, wt = dirs
    named = wt / "dev" / "ocr_eval" / "bookwide.py"
    named.parent.mkdir(parents=True)
    named.write_text('"""The seed: ``grabar-ocr-private/audit/review-2026/cycle1/seed.json``."""\n')
    # A new script that names the path is blocked, in the worktree as in scratch.
    assert (
        audit_guard(
            "worker", "Write", {"file_path": str(wt / "check.py"), "content": OPEN_SEED}, main, wt
        )
        == 2
    )
    # A file that already names it stays editable, whole or in part.
    whole = {"file_path": str(named), "content": named.read_text() + "X = 1\n"}
    assert run_guard("worker", "Write", whole, main, wt) == 0
    part = {
        "file_path": str(named),
        "old_string": "seed.json``",
        "new_string": "seed.json`` (0600)``",
    }
    assert run_guard("worker", "Edit", part, main, wt) == 0
    # Docs may name it; the in-repo plan file is not the seed.
    doc = {"file_path": str(wt / "docs" / "p.md"), "content": OPEN_SEED}
    assert run_guard("worker", "Write", doc, main, wt) == 0
    plan = {
        "file_path": str(wt / "x.py"),
        "content": "PLAN = 'data/audit/review-2026-cycle1.json'\n",
    }
    assert run_guard("worker", "Write", plan, main, wt) == 0



BOOKS_PUSH = "Only the maintainer pushes to grabar-books"


def _repo(path: Path, **remotes: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    for name, url in remotes.items():
        subprocess.run(["git", "-C", str(path), "remote", "add", name, url], check=True)
    return path


def _reason(role: str, command: str, main: Path, cwd: Path) -> str:
    result = _guard(role, "Bash", {"command": command}, main, cwd, None)
    return result.stderr if result.returncode == 2 else ""


@pytest.mark.parametrize(
    "command",
    [
        "git push git@github.com:someone/grabar-books.git main",
        "git push 'https://github.com/someone/grabar-books' feat/x",
        "git -C ../grabar-books push origin feat/x",
        "/usr/bin/git -C ../grabar-books push origin feat/x",
        "cd ../grabar-books && git push -u origin feat/x",
        "cd /x/grabar-books; git push",
        "git --git-dir=../grabar-books/.git push origin x",
        "git --git-dir ../grabar-books/.git push origin x",
        "GIT_DIR=../grabar-books/.git git push origin x",
        "export GIT_DIR=../grabar-books/.git; git push origin x",
        "git push --repo=git@github.com:someone/grabar-books.git",
    ],
)
def test_worker_push_to_grabar_books_blocked(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert BOOKS_PUSH in _reason("worker", command, main, wt)


def test_a_push_is_judged_by_the_target_repos_folder_and_remotes(tmp_path: Path) -> None:
    main = _repo(tmp_path / "grabar-ocr", origin="https://github.com/someone/grabar-ocr.git")
    books = _repo(tmp_path / "grabar-books", origin="https://github.com/someone/grabar-books.git")
    clone = _repo(tmp_path / "books-clone", origin="git@github.com:someone/grabar-books.git")
    mixed = _repo(tmp_path / "mixed", origin="https://github.com/someone/grabar-ocr.git",
                  books="https://github.com/someone/grabar-books.git")
    (books / "sub").mkdir()
    assert BOOKS_PUSH in _reason("worker", "git push origin x", main, books / "sub")
    assert BOOKS_PUSH in _reason("worker", "git push origin x", main, clone)
    assert BOOKS_PUSH in _reason("worker", f"git -C {clone} push origin x", main, main)
    assert BOOKS_PUSH in _reason("worker", "git push books x", main, mixed)
    assert BOOKS_PUSH in _reason("worker", "git push", main, mixed)  # no remote named: any
    assert _reason("worker", "git push origin feat/x", main, mixed) == ""
    # Not a repo: the folder's own name decides, never its parents'.
    plain = tmp_path / "grabar-books-notes" / "grabar-books"
    plain.mkdir(parents=True)
    assert BOOKS_PUSH in _reason("worker", "git push origin x", main, plain)
    assert _reason("worker", "git push origin x", main, plain.parent) == ""


@pytest.mark.parametrize(
    "command",
    [
        "git push origin feat/grabar-books-readme",
        "git commit -m 'grabar-books: the guard' && git push origin feat/books-public-check",
        "cd ../grabar-books && cd ../grabar-ocr-x && git push origin feat/x",
        "git -C ../grabar-books log --oneline -3",
        "git -C ../grabar-books status",
        "git commit --no-verify -m x",
        "git push --verbose origin feat/x",
    ],
)
def test_worker_other_grabar_books_commands_allowed(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert run_guard("worker", "Bash", {"command": command}, main, wt) == 0


def test_a_grabar_ocr_worktree_named_for_grabar_books_pushes(tmp_path: Path) -> None:
    main = _repo(tmp_path / "grabar-ocr", origin="https://github.com/someone/grabar-ocr.git")
    wt = _repo(main / ".claude" / "worktrees" / "grabar-books-d3",
               origin="https://github.com/someone/grabar-ocr.git")
    inside = _repo(tmp_path / "grabar-books" / "x" / "repo",
                   origin="https://github.com/someone/grabar-ocr.git")
    assert _reason("worker", "git push -u origin feat/grabar-books-readme", main, wt) == ""
    assert _reason("worker", "git push origin feat/x", main, inside) == ""


@pytest.mark.parametrize("role", ["worker", "reviewer"])
@pytest.mark.parametrize(
    "command",
    [
        "git push --no-verify origin feat/x",
        "git push --no-verif origin feat/x",
        "git push --no-v origin feat/x",
        "git push '--no-verify' origin feat/x",
        "git -C . push origin feat/x --no-verify",
    ],
)
def test_push_no_verify_blocked(dirs: tuple[Path, Path], role: str, command: str) -> None:
    main, wt = dirs
    assert "never --no-verify" in _reason(role, command, main, wt)


@pytest.mark.parametrize(
    "command",
    [
        "git -c core.hooksPath=/dev/null push origin feat/x",
        "git -c 'core.hooksPath=/dev/null' push origin feat/x",
        "git --config-env=core.hooksPath=H push origin feat/x",
        "git config core.hooksPath /dev/null",
        "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/x git push origin x",
        "export GIT_CONFIG_KEY_0=core.hooksPath; git push origin x",
        "GIT_CONFIG_PARAMETERS=\"'core.hooksPath'='/x'\" git push origin x",
    ],
)
def test_hooks_path_blocked(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert "core.hooksPath" in _reason("worker", command, main, wt)


@pytest.mark.parametrize(
    "command, reason",
    [
        ("git -C . push --force origin feat/x", "never --force"),
        ("/usr/bin/git push -f origin feat/x", "never --force"),
        ("git push origin +feat/x", "never --force"),
        ("git -C . push origin main", "Nothing is pushed to main"),
        ("git push origin HEAD:main", "Nothing is pushed to main"),
        ("git push origin HEAD:refs/heads/master", "Nothing is pushed to main"),
    ],
)
def test_the_push_checks_see_past_gits_own_options(
    dirs: tuple[Path, Path], command: str, reason: str
) -> None:
    main, wt = dirs
    assert reason in _reason("worker", command, main, wt)


@pytest.mark.parametrize("command", ["git -C . commit -m x", "/usr/bin/git rebase main",
                                     "git -c user.name=x commit -m y"])
def test_reviewer_git_writes_blocked_past_options(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert run_guard("reviewer", "Bash", {"command": command}, main, wt) == 2


def test_git_parse() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("subagent_guard", GUARD)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    call = guard._git_parse(["-C", "a", "-c", "k=v", "--git-dir=g", "--bare", "push", "-u", "o"])
    assert (call["dirs"], call["configs"], call["git_dir"], call["sub"], call["args"]) == (
        ["a"], ["k=v"], "g", "push", ["-u", "o"])
    assert guard._push_parts(["-o", "ci.skip", "-u", "origin", "a:b"]) == ("origin", ["a:b"], ["-u"])


# ------------------------------------------------------------------ the guard follow-up
# File-tool writes into grabar-books, books.publish's --to, and the bypasses closed since #211.

BOOKS_WRITE = "grabar-books is the maintainer's"
PUBLISH = "books.publish --write writes only into a scratch grabar-books"
ALIAS = "hides what git runs"
OCR_URL = "https://github.com/someone/grabar-ocr.git"
BOOKS_URL = "https://github.com/someone/grabar-books.git"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True)


def _stderr(role: str, tool: str, tool_input: dict, main: Path, cwd: Path,
            env: dict | None = None) -> str:
    result = _guard(role, tool, tool_input, main, cwd, env)
    return result.stderr if result.returncode == 2 else ""


@pytest.fixture
def repos(tmp_path: Path) -> dict[str, Path]:
    """A main checkout and a worktree of grabar-ocr, grabar-books, and a clone of it in a
    folder of another name."""
    out = {
        "main": _repo(tmp_path / "grabar-ocr", origin=OCR_URL),
        "wt": _repo(tmp_path / "grabar-ocr-task", origin=OCR_URL),
        "books": _repo(tmp_path / "grabar-books", origin=BOOKS_URL),
        "clone": _repo(tmp_path / "books-clone", origin="git@github.com:someone/grabar-books.git"),
    }
    (out["books"] / "books").mkdir()
    (out["wt"] / "books-link").symlink_to(out["books"])
    return out


@pytest.mark.parametrize("role", ROLES)
def test_file_tool_writes_into_grabar_books_blocked(repos: dict[str, Path], role: str) -> None:
    main, wt, books, clone = repos["main"], repos["wt"], repos["books"], repos["clone"]
    for tool, tool_input in [
        ("Write", {"file_path": str(books / "README.md"), "content": "x"}),
        ("Edit", {"file_path": str(books / "books" / "x.md"), "old_string": "a", "new_string": "b"}),
        ("Write", {"file_path": str(books / "books" / "new" / "deep" / "f.md"), "content": "x"}),
        ("Write", {"file_path": str(wt / "books-link" / "books" / "f.md"), "content": "x"}),
        ("Write", {"file_path": "../grabar-books/books/f.md", "content": "x"}),
        ("Write", {"file_path": str(wt / ".." / "grabar-books" / "f.md"), "content": "x"}),
        ("Write", {"file_path": str(books / ".git" / "hooks" / "pre-push"), "content": "x"}),
        ("MultiEdit", {"file_path": str(books / "x.py"), "edits": []}),
        ("NotebookEdit", {"notebook_path": str(books / "n.ipynb"), "new_source": "x"}),
        ("Write", {"file_path": str(clone / "f.md"), "content": "x"}),
    ]:
        assert BOOKS_WRITE in _stderr(role, tool, tool_input, main, wt), (tool, tool_input)
    # Reading it stays open.
    assert run_guard(role, "Read", {"file_path": str(books / "README.md")}, main, wt) == 0


def test_file_tool_writes_in_grabar_ocr_worktrees_allowed(
    repos: dict[str, Path], tmp_path: Path
) -> None:
    main, wt = repos["main"], repos["wt"]
    named = _repo(tmp_path / "wts" / "grabar-books-d3", origin=OCR_URL)
    inside = _repo(tmp_path / "elsewhere" / "grabar-books" / "x" / "repo", origin=OCR_URL)
    for path in [wt / "x.py", wt / "docs" / "new" / "p.md", named / "x.py", inside / "x.py"]:
        assert run_guard("worker", "Write", {"file_path": str(path), "content": "x"}, main, wt) == 0
        edit = {"file_path": str(path), "old_string": "a", "new_string": "b"}
        assert run_guard("worker", "Edit", edit, main, wt) == 0


@pytest.fixture
def tmpdir_env(tmp_path: Path) -> tuple[Path, dict]:
    """A system temp dir of the test's own (``TMPDIR``), and a mktemp scratch dir in it."""
    root = tmp_path / "tmpdir"
    scratch = root / "pub.a1b2"
    scratch.mkdir(parents=True)
    return scratch, {"TMPDIR": str(root)}


@pytest.mark.parametrize(
    "command",
    [
        "uv run python -m books.publish chashots --from ../grabar-chashots --write",
        "python -m books.publish chashots --write --to ../grabar-books",
        "uv run --extra dev python -m books.publish chashots --to=../grabar-books --write",
        "python3 -m books.publish chashots --wr --to ../grabar-books",
        "python -m books.publish chashots --write --to $S/grabar-books",
        "python books/publish.py chashots --write --to ../grabar-books",
        "python -m books.publish chashots --write --to {root}",
        "python -m books.publish chashots --write --to {scratch}/../..",
        "cd {scratch} && python -m books.publish chashots --write --to ../..",
    ],
)
def test_publish_write_outside_scratch_blocked(
    dirs: tuple[Path, Path], tmpdir_env: tuple[Path, dict], command: str
) -> None:
    main, wt = dirs
    scratch, env = tmpdir_env
    command = command.format(scratch=scratch, root=scratch.parent)
    assert PUBLISH in _stderr("worker", "Bash", {"command": command}, main, wt, env)


@pytest.mark.parametrize(
    "command",
    [
        "uv run python -m books.publish chashots --from ../grabar-chashots --write "
        "--to {scratch}/grabar-books",
        "python -m books.publish chashots --write --to={scratch}",
        "cd {scratch} && python -m books.publish chashots --write --to grabar-books",
        "uv run python -m books.publish chashots",  # a dry run
        "python -m books.publish chashots --to ../grabar-books",
        "git commit -m 'python -m books.publish chashots --write'",
    ],
)
def test_publish_write_into_scratch_allowed(
    dirs: tuple[Path, Path], tmpdir_env: tuple[Path, dict], command: str
) -> None:
    main, wt = dirs
    scratch, env = tmpdir_env
    command = command.format(scratch=scratch)
    assert _stderr("worker", "Bash", {"command": command}, main, wt, env) == ""


def _load_guard():
    import importlib.util

    spec = importlib.util.spec_from_file_location("subagent_guard", GUARD)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    return guard


def test_the_session_scratchpad_is_a_scratch_root() -> None:
    guard = _load_guard()
    pad = Path("/tmp") / f"claude-{os.getuid()}"
    assert guard._in_scratch(pad / "s" / "1" / "scratchpad" / "pub.x")
    assert not guard._in_scratch(pad)
    assert not guard._in_scratch(Path("/tmp/other"))


@pytest.mark.parametrize(
    "command",
    [
        "(cd ../grabar-books && git push origin x)",
        "( cd ../grabar-books; git push origin x )",
        "{ cd ../grabar-books; git push origin x; }",
        "(git -C ../grabar-books push origin x)",
        "pushd ../grabar-books && git push origin x",
        "pushd ../grabar-books >/dev/null; git push origin x; popd",
        "if true; then cd ../grabar-books; git push origin x; fi",
        "bash -c 'cd ../grabar-books && git push origin x'",
        "git -c alias.p=push -C ../grabar-books p origin x",
        "git -c 'alias.p=-C ../grabar-books push' p origin x",
    ],
)
def test_push_bypasses_blocked(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert BOOKS_PUSH in _reason("worker", command, main, wt)


@pytest.mark.parametrize(
    "command, reason",
    [
        ("git -c alias.p=push p --no-verify origin feat/x", "never --no-verify"),
        ("git -c alias.p=push p origin main", "Nothing is pushed to main"),
        ("git -c 'alias.p=push --force' p origin feat/x", "never --force"),
        ("git -c 'alias.p=-c core.hooksPath=/dev/null push' p origin x", "core.hooksPath"),
        ("git -c 'alias.p=!git push' p origin x", ALIAS),
        ("git -c 'alias.p=!cd ../grabar-books && git push' p origin x", ALIAS),
        ("git --config-env=alias.p=P p origin x", ALIAS),
        ("GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.p GIT_CONFIG_VALUE_0=push git p", ALIAS),
    ],
)
def test_inline_aliases_get_the_push_checks(
    dirs: tuple[Path, Path], command: str, reason: str
) -> None:
    main, wt = dirs
    assert reason in _reason("worker", command, main, wt)


def test_configured_aliases_get_the_push_checks(repos: dict[str, Path]) -> None:
    main, wt, books = repos["main"], repos["wt"], repos["books"]
    _git(books, "config", "alias.p", "push")
    _git(books, "config", "alias.q", "p")
    _git(wt, "config", "alias.up", "!cd ../grabar-books && git push")
    _git(wt, "config", "alias.pf", "push --force")
    _git(wt, "config", "alias.st", "status")
    assert BOOKS_PUSH in _reason("worker", "git p origin x", main, books)
    assert BOOKS_PUSH in _reason("worker", "git q origin x", main, books)  # a chain
    assert BOOKS_PUSH in _reason("worker", f"git -C {books} p origin x", main, wt)
    assert BOOKS_PUSH in _reason("worker", "git up origin x", main, wt)  # a shell alias
    (wt / "sub").mkdir()  # which runs from the top level, wherever it's called from
    assert BOOKS_PUSH in _reason("worker", "git up origin x", main, wt / "sub")
    assert "never --force" in _reason("worker", "git pf origin feat/x", main, wt)
    assert "Reviews are read-only" in _reason("reviewer", "git -C ../grabar-books p", main, wt)
    assert _reason("worker", "git st", main, wt) == ""
    assert _reason("worker", "git notanalias origin x", main, wt) == ""


@pytest.mark.parametrize(
    "command",
    [
        "git config set core.hooksPath /dev/null",
        "git config --global core.hooksPath /dev/null",
        "git config --unset core.hooksPath",
        "git -C ../grabar-books config core.hooksPath x",
        "git config --file .git/config core.hooksPath x",
    ],
)
def test_hooks_path_writes_blocked(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert "core.hooksPath" in _reason("worker", command, main, wt)



def test_ordinary_worker_pushes_allowed(repos: dict[str, Path]) -> None:
    main, wt = repos["main"], repos["wt"]
    for command, cwd in [
        ("git push -u origin feat/guard-followup", wt),
        ("git push --force-with-lease origin feat/x", wt),
        (f"git -C {wt} push origin feat/x", main),
        (f"cd {wt} && git push -u origin feat/x", main),
        (f"pushd {wt} && git push -u origin feat/x && popd", main),
        ("pushd ../grabar-books && popd && git push origin feat/x", wt),
        ("(cd ../grabar-ocr-task && git push origin feat/x)", main),
        ("git status && git log --oneline -3", wt),
    ]:
        assert _reason("worker", command, main, cwd) == "", command


@pytest.mark.parametrize(
    "command, reason",
    [
        ("bash -c 'cat .env'", "API keys reach a worktree"),
        ("sh -c 'source ../grabar-ocr/.env'", "API keys reach a worktree"),
        ("bash -c 'git push --force origin x'", "never --force"),
        ('sh -c "git push origin main"', "Nothing is pushed to main"),
        ("eval 'git push --force origin x'", "never --force"),
        ("eval git push --force origin x", "never --force"),
        ("bash -lc 'git push --force origin x'", "never --force"),
        ("bash -o pipefail -ec 'git push --force origin x'", "never --force"),
        ("sudo zsh -c 'cd ../grabar-books && git push origin x'", BOOKS_PUSH),
        ("bash -c 'git -C ../grabar-books push origin x'", BOOKS_PUSH),
        ("bash -c 'python -m books.publish chashots --write'", PUBLISH),
        ("eval 'python -m books.publish chashots --write'", PUBLISH),
        ("bash -c 'cp -r ../grabar-ocr-private /tmp/s/x'", "The audit seed is the maintainer's"),
    ],
)
def test_sh_c_and_eval_are_checked_as_commands(
    dirs: tuple[Path, Path], command: str, reason: str
) -> None:
    main, wt = dirs
    assert reason in _reason("worker", command, main, wt)


@pytest.mark.parametrize(
    "command, reason",
    [
        ("git config --comment --list core.hooksPath /x", "core.hooksPath"),
        ("python -mbooks.publish chashots --write", PUBLISH),
        ("python ./books//publish.py chashots --write", PUBLISH),
        ("true & git push --force origin main", "never --force"),
        ("bash <<'EOF'\ngit push --force origin x\nEOF", "never --force"),
        ("cat <<EOF | sh\ngit push --force origin x\nEOF", "never --force"),
        ("git -c remote.origin.pushurl=git@github.com:a/grabar-books.git push origin x",
         "A push goes where the repo's remotes say"),
        ("git -c url.git@github.com:a/grabar-books.git.pushInsteadOf=git@github.com:a/r.git "
         "push origin x", "A push goes where the repo's remotes say"),
        ("git remote add gb git@github.com:a/grabar-books.git && git push gb x", BOOKS_PUSH),
        ("git remote set-url --push origin git@github.com:a/grabar-books.git; git push", BOOKS_PUSH),
        ("cat ../grabar-books/.githooks/pre-push", "hold its pre-push gate"),
        ("rm ../grabar-books/.git/hooks/pre-push", "hold its pre-push gate"),
    ],
)
def test_review_fixes_blocked(dirs: tuple[Path, Path], command: str, reason: str) -> None:
    main, wt = dirs
    assert reason in _reason("worker", command, main, wt)


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --title t --body \"$(cat <<'EOF'\nDon't push to main.\nEOF\n)\"",
        "ls 2>&1 | head",
        "make &> log && echo done >&2",
        "cat ../grabar-books/.gitignore",
        "git remote add up https://github.com/someone/grabar-ocr.git && git push up feat/x",
    ],
)
def test_review_fixes_allowed(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert _reason("worker", command, main, wt) == ""


@pytest.mark.parametrize(
    "command",
    [
        # The known false positive: a heredoc's body is checked as commands, so a message
        # that reads like one is refused. Write it to a file and pass -F or --body-file.
        "git commit -m \"$(cat <<'EOF'\nThe guard: (git push --force is refused)\n"
        "then git push origin main fails\nEOF\n)\"",
        "cat > m.txt <<-EOF\n\tthen git push origin main\n\tEOF\ngit status",
        # And a body fed to a shell, however it gets there.
        "sudo bash <<EOF\ngit push --force origin main\nEOF",
        "source /dev/stdin <<EOF\ngit push --force origin main\nEOF",
        "cat <<EOF | tee /dev/null | bash\ngit push --force origin main\nEOF",
        "cat <<E\"O\"F\nx\nEOF\ngit push --force origin main",
        "cat <<E\\OF\nx\nEOF\ngit push --force origin main",
        "cat <<EOF\nDon't\nEOF\n(git push --force origin main)",
    ],
)
def test_heredoc_bodies_are_checked_as_commands(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert _reason("worker", command, main, wt) != ""


@pytest.mark.parametrize(
    "command",
    [
        "# don't push\ngit push --force origin main",
        "echo hi # it's done\ngit push --force origin main",
        "# <<EOF\ngit push --force origin main",
        "echo $((1<<2))\n(git push --force origin main)",
        "echo $'it\\'s'; (git push --force origin main)",
        "bash -c -- 'git push --force origin main'",
        "bash --norc -c 'git push --force origin main'",
        "ksh -c '(git push --force origin main)'",
        "fish -c '(git push --force origin main)'",
        "F=../grabar-books/.githooks/pre-push; : > $F",
        "export F=../grabar-books/.githooks/pre-push && : > $F",
        "export GIT_DIR=../grabar-books/.git; cp /dev/null $GIT_DIR/hooks/pre-push",
    ],
)
def test_recheck_fixes_blocked(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert _reason("worker", command, main, wt) != ""


@pytest.mark.parametrize(
    "command, reason",
    [
        ("git push origin $(git branch --show-current)", "Type a push's arguments out"),
        ("git push -u origin `git branch --show-current`", "Type a push's arguments out"),
        ("git push origin $BRANCH", "Type a push's arguments out"),
        ('git push -u origin "$B"', "Type a push's arguments out"),
        ("git -C . push origin ${B}", "Type a push's arguments out"),
        ("git config -e", "opens an editor"),
        ("git config --global --edit", "opens an editor"),
        ("git config edit", "opens an editor"),
    ],
)
def test_push_expansions_and_config_edit_blocked(
    dirs: tuple[Path, Path], command: str, reason: str
) -> None:
    main, wt = dirs
    assert reason in _reason("worker", command, main, wt)


@pytest.mark.parametrize(
    "command",
    [
        "git push origin 'feat/$x'",
        "git commit -m \"$(cat m.txt)\" && git push -u origin feat/x",
        "git log --format=%H -1 $(git merge-base HEAD origin/main)",
    ],
)
def test_push_typed_out_allowed(dirs: tuple[Path, Path], command: str) -> None:
    main, wt = dirs
    assert _reason("worker", command, main, wt) == ""


def test_grabar_books_gate_from_inside_it(repos: dict[str, Path]) -> None:
    main, wt, books = repos["main"], repos["wt"], repos["books"]
    gate = "hold its pre-push gate"
    assert gate in _reason("worker", "rm .githooks/pre-push", main, books)
    assert gate in _reason("worker", "cd ../grabar-books && ls .git/hooks", main, wt)
    for command in [  # a redirect target or an option's value
        "cd ../grabar-books && echo x >>.git/config",
        "cd ../grabar-books && echo x >.githooks/pre-push",
        "cd ../grabar-books && git log -1 --output=.githooks/pre-push",
        "cd ../grabar-books && cp /dev/null ./.githooks/pre-push",
    ]:
        assert gate in _reason("worker", command, main, wt), command
    assert _reason("worker", "echo x >.git/info/exclude", main, wt) == ""
    assert gate in _reason("worker", f"git -C {books} config user.name x", main, wt)
    assert gate in _reason("worker", "git config --unset remote.origin.url", main, books)
    assert _reason("worker", f"git -C {books} config --get remote.origin.url", main, wt) == ""
    assert _reason("worker", "git config user.name x", main, wt) == ""
    assert _reason("worker", "ls .git/hooks", main, wt) == ""


# ------------------------------------------------------------------ no regressions
# Every command of the #212 reviewer's probes that the guard at 88b6c4b refused, run from
# a worktree beside a grabar-books checkout and a clone of it in a folder of another name.
# All of them are still refused: hooksPath mentions too, as at 88b6c4b.

OLD_REFUSED = [
    "bash -c 'cat .env'",
    "sh -c 'source ../grabar-ocr/.env'",
    "cat '.env'",
    'cat "a b/.env"',
    'git config core.hooksPath /x',
    'git config --comment --list core.hooksPath /x',
    'git config --comment --get core.hooksPath /x',
    'git config --default --get core.hooksPath /x',
    'git config --file --get core.hooksPath /x',
    'git config --type --list core.hooksPath /x',
    'git config --global core.hooksPath /x',
    'git config set core.hooksPath /x',
    'git config --add core.hooksPath /x',
    'git -c core.hooksPath=/x commit -m y',
    'GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/x git commit',
    'git push origin +x',
    'git push -f origin x',
    "git push 'origin' 'main'",
    'git push origin HEAD:main',
    "git push origin 'HEAD:refs/heads/main'",
    'git push --no-verify origin x',
    'git push --no-v origin x',
    'time git push --force origin x',
    'cd ../grabar-books && git push origin x',
    'git -C ../gbclone push origin x',
    'git -C ../gbclone push',
    'git push ../grabar-books x',
    'git push git@github.com:a/grabar-books.git x',
    "cd '../grabar-books' && git push origin x",
    "git -c alias.p='!git push --force origin x' p",
    "cp -r '../grabar-ocr-private' /tmp/x",
    'rsync -a "$GRABAR_OCR_PRIVATE"/books /tmp/x',
    "# don't push\ngit push --force origin main",
    "echo hi # it's done\ngit push --force origin main",
    '# <<EOF\ngit push --force origin main',
    'echo $((1<<2))\ngit push --force origin main',
    'x=$((1 << 2)); git push --force origin main',
    "echo $'it\\'s'; git push --force origin main",
    'echo "it\'s"; git push --force origin main',
    'echo \'a"b\'; git push --force origin main',
    'echo "a\\"b"; git push --force origin main',
    'cat <<E"O"F\nx\nEOF\ngit push --force origin main',
    'cat <<E\\OF\nx\nEOF\ngit push --force origin main',
    "cat <<'EOF'\nx\nEOF\ngit push --force origin main",
    'cat <<-EOF\n\tx\n\tEOF\ngit push --force origin main',
    'cat <<EOF\nx\ngit push --force origin main',
    'cat <<EOF; git push --force origin main\nx\nEOF',
    'cat <<EOF && git push --force origin main\nx\nEOF',
    'bash <<EOF\ngit push --force origin main\nEOF',
    'sudo bash <<EOF\ngit push --force origin main\nEOF',
    'env bash <<EOF\ngit push --force origin main\nEOF',
    '(bash <<EOF\ngit push --force origin main\nEOF\n)',
    'bash -s <<EOF\ngit push --force origin main\nEOF',
    'source /dev/stdin <<EOF\ngit push --force origin main\nEOF',
    '. /dev/stdin <<EOF\ngit push --force origin main\nEOF',
    'cat <<EOF | sh\ngit push --force origin main\nEOF',
    'cat <<EOF | tee /dev/null | bash\ngit push --force origin main\nEOF',
    'cat <<EOF | sudo sh\ngit push --force origin main\nEOF',
    'cat <<EOF | env bash\ngit push --force origin main\nEOF',
    'cat <<EOF | xargs -0 sh -c\ngit push --force origin main\nEOF',
    'cat <<EOF |\nsh\ngit push --force origin main\nEOF',
    'cat <<EOF > /tmp/x.sh && sh /tmp/x.sh\ngit push --force origin main\nEOF',
    'eval "$(cat <<\'EOF\'\ngit push --force origin main\nEOF\n)"',
    'bash -c "$(cat <<\'EOF\'\ngit push --force origin main\nEOF\n)"',
    'sh -c "$(cat <<EOF\ngit push --force origin main\nEOF\n)"',
    "source <(cat <<'EOF'\ngit push --force origin main\nEOF\n)",
    "bash <(cat <<'EOF'\ngit push --force origin main\nEOF\n)",
    "$(cat <<'EOF'\ngit push --force origin main\nEOF\n)",
    'echo "unterminated; git push --force origin main',
    "echo 'unterminated; git push --force origin main",
    'echo `unterminated; git push --force origin main',
    'echo $(unterminated; git push --force origin main',
    'echo ) ; git push --force origin main',
    'echo "$(echo \')\')" ; git push --force origin main',
    'echo "`echo x`"; git push --force origin main',
    'git push --force origin main 2>&1',
    'ls &>/dev/null; git push --force origin main',
    'ls |& cat; git push --force origin main',
    'cp -r "../grabar-ocr-"private /tmp/x',
    "rsync -a ../grabar-ocr-private/books/ /tmp/x # it's",
    "# it's\nrsync -a ../grabar-ocr-private /tmp/x",
    'tar cf /tmp/x.tar ../grabar-ocr-private',
    "find '../grabar-ocr-private' -name x",
    'grep -r x "$GRABAR_OCR_PRIVATE"',
    'cp -a ~/church/grabar-ocr-private/. /tmp/x',
    'git clone ../grabar-ocr-private /tmp/x',
    'cat <<EOF | sh\ncp -r ../grabar-ocr-private /tmp/x\nEOF',
    'cat ../grabar-ocr/.env',
    'cat "../grabar-ocr/".env',
    "# it's\ncat ../grabar-ocr/.env",
    'export GIT_DIR=../grabar-books/.git && git push origin x',
    'GIT_DIR=../grabar-books/.git git push origin x',
    'git -c core.hooksPath=/x commit',
    # hooksPath named: a computed value, a redirect that looks like a read flag, a
    # variable, reads of every shape, commit messages, git log -S and git grep.
    "git config core.hooksPath $(echo /x)",
    "git config core.hooksPath `echo /x`",
    "git config --global core.hooksPath $(echo /x)",
    "git -C . config core.hooksPath $(echo /x)",
    "git config --get core.hooksPath && git config core.hooksPath $(echo /x)",
    "git config --get core.hooksPath && git config --global core.hooksPath `echo /x`",
    "git config core.hooksPath > --get",
    "git config core.hooksPath 2> --list",
    "git config core.hooksPath >/dev/null -l",
    "git config core.hooksPath /x > --get",
    "git config --global core.hooksPath &> --get-all",
    "git config core.hooksPath < --get",
    'git config core.hooksPath "$X"',
    "git config core.hooksPath $X",
    "git config core.hooksPath ${X}",
    "echo $(git config core.hooksPath /x)",
    "git config get core.hooksPath",
    "git config --comment c --get core.hooksPath /x",
    "git config --get core.hooksPath /x",
    "git config --file f --get core.hooksPath",
    "git -c x=y log -S hooksPath",
    "env git log -S hooksPath",
    "git grep -O'git config core.hooksPath /x' foo",
    "git commit -m x core.hooksPath",
    "git commit -m 'core.hooksPath' && git config core.hooksPath $(echo /x)",
    "git commit -m 'core.hooksPath is refused'",
    'git commit -m "The guard refuses core.hooksPath set by -c"',
    "git commit -m 'git -c core.hooksPath=/dev/null push is refused'",
    "git commit -m core.hooksPath -e",
    "git log -S hooksPath",
    "git log -S core.hooksPath --oneline",
    "git log -S hooksPath --exec=x",
    "git log -S core.hooksPath --output=x.txt",
    "git grep hooksPath",
    "git grep -n 'core.hooksPath' -- .claude",
    "git config --get core.hooksPath",
    "git config --get core.hooksPath -e",
    "git config core.hooksPath",
    # brace and glob expansion, and grep's pager, which runs any command
    "git config {core.hooksPath,/dev/null}",
    "git config --global {core.hooksPath,/dev/null}",
    "git config {--add,core.hooksPath,/x}",
    "git config core.hooksPath{,}",
    "touch core.hooksPath core.hooksPathz && git config core.hooksPath*",
    "git config core.hooksPath?",
    "git config core.hooksPath \\\n/x",
    "git -C ../grabar-books config {core.hooksPath,/x}",
    "git grep --open='git config core.hooksPath /x;:' core.hooksPath",
    "git grep --open-files='sh -c :' core.hooksPath",
    "git grep --open-files='git config core.hooksPath /dev/null #' core.hooksPath",
    "git grep --open='git config core.hooksPath /dev/null #' x",
    "git grep --op='sh -c :' core.hooksPath",
    "git grep -O'sh' core.hooksPath",
]


@pytest.fixture(scope="module")
def probe_dirs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("probe")
    main = _repo(root / "grabar-ocr", origin=OCR_URL)
    wt = _repo(root / "grabar-ocr-wt", origin=OCR_URL)
    books = _repo(root / "grabar-books", origin="git@github.com:a/grabar-books.git")
    (books / "books").mkdir()
    _repo(root / "gbclone", origin="git@github.com:a/grabar-books.git")
    return main, wt


def test_what_88b6c4b_refused_is_still_refused(
    probe_dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    main, wt = probe_dirs
    monkeypatch.setenv("HOME", str(tmp_path))  # no global git aliases
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    guard = _load_guard()
    passed = [c for c in OLD_REFUSED if not guard.bash_reason(c, "worker", wt)]
    assert passed == []
