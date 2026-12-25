"""The PreToolUse guard that keeps grabar-worker and grabar-reviewer inside their grants."""

from __future__ import annotations

import json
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
