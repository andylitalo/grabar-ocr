"""The PreToolUse guard that keeps grabar-worker and grabar-reviewer inside their grants."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "subagent_guard.py"


def run_guard(role: str, tool: str, tool_input: dict, project_dir: Path, cwd: Path) -> int:
    event = {"tool_name": tool, "tool_input": tool_input, "cwd": str(cwd)}
    result = subprocess.run(
        [sys.executable, str(GUARD), role],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        cwd=cwd,
        env={"CLAUDE_PROJECT_DIR": str(project_dir), "PATH": "/usr/bin:/bin"},
    )
    return result.returncode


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
