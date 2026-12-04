#!/usr/bin/env python3
"""PreToolUse guard for the grabar-worker and grabar-reviewer subagents.

Usage (from an agent's frontmatter): subagent_guard.py worker|reviewer
Reads the hook event on stdin. Exits 2 with a reason on stderr to block the
call; exits 0 to allow it. The master session isn't guarded: it does the merges
(grabar-orchestrate, step 6) and the publishing the maintainer approves.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n]|\$\(|`")
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
KEY_NAME = re.compile(r"\b(GEMINI|GOOGLE|ANTHROPIC|OPENAI)_API_KEY\b")
WRAPPERS = {"sudo", "time", "env", "nohup", "command", "exec"}


def _words(segment: str) -> list[str]:
    words = segment.strip().split()
    while words and (ENV_ASSIGN.match(words[0]) or words[0] in WRAPPERS):
        words.pop(0)
    return words


def bash_reason(command: str, role: str) -> str | None:
    if KEY_NAME.search(command):
        return "API keys reach a worktree only when the master links .env in after the maintainer's yes for a paid run."
    for segment in SEGMENT_SPLIT.split(command):
        words = _words(segment)
        if not words:
            continue
        head, rest = words[0], words[1:]
        sub = rest[0] if rest else ""
        if any(Path(w.strip("'\"")).name == ".env" for w in rest):
            return "API keys reach a worktree only when the master links .env in after the maintainer's yes for a paid run."
        if head in {"gsutil"} or (head == "gcloud" and sub == "storage"):
            return "GCS publishing runs from the main checkout by the master, after the maintainer's yes."
        if head == "gh" and sub == "pr" and len(rest) > 1 and rest[1] == "merge":
            return "Merges are run by the master session (grabar-orchestrate, step 6)."
        if head == "gh" and sub == "api" and re.search(r"/merge\b", segment):
            return "Merges are run by the master session (grabar-orchestrate, step 6)."
        if head == "git" and sub == "push":
            if role == "reviewer":
                return "Reviews are read-only: findings go back in your report."
            if re.search(r"(^|\s)(-f|--force)(\s|$)", segment):
                return "Use --force-with-lease, never --force."
            if re.search(r"(^|[\s:])(main|master)(\s|$)", segment):
                return "Nothing is pushed to main: it changes only by a merge the master runs."
        if role == "reviewer":
            if head == "git" and sub in {"commit", "merge", "rebase", "cherry-pick", "revert"}:
                return "Reviews are read-only: findings go back in your report."
            if (
                head == "gh"
                and sub in {"pr", "issue"}
                and len(rest) > 1
                and rest[1]
                in {
                    "comment",
                    "review",
                    "edit",
                    "close",
                    "reopen",
                    "create",
                    "ready",
                    "merge",
                }
            ):
                return "Reviews are read-only on GitHub: findings go back in your report."
            if (
                head == "gh"
                and sub == "api"
                and re.search(
                    r"(-X|--method)\s*(POST|PUT|PATCH|DELETE)|(^|\s)(-f|-F|--field|--raw-field|--input)(\s|$)",
                    segment,
                )
            ):
                return "Reviews are read-only on GitHub: findings go back in your report."
    return None


def file_reason(tool: str, path: str, role: str, project_dir: Path) -> str | None:
    p = Path(path).expanduser()
    if p.name == ".env":
        return "API keys stay out of agent context and out of worktrees."
    if tool == "Read":
        return None
    resolved = p.resolve() if p.is_absolute() else (Path.cwd() / p).resolve()
    if resolved == project_dir or project_dir in resolved.parents:
        return "The main checkout stays untouched: write only in your own worktree."
    if role == "reviewer" and resolved.parent != resolved:
        sibling = re.compile(re.escape(project_dir.name) + r"[^/]*$")
        for parent in [resolved, *resolved.parents]:
            if parent.parent == project_dir.parent and sibling.match(parent.name):
                return "Reviews are read-only: keep scripts in a tmp dir, outside every worktree."
    return None


def main() -> int:
    role = sys.argv[1] if len(sys.argv) > 1 else "worker"
    event = json.load(sys.stdin)
    tool = event.get("tool_name", "")
    tool_input = event.get("tool_input", {}) or {}
    project_dir = Path(os.environ.get("CLAUDE_PROJECT_DIR", event.get("cwd", "."))).resolve()
    if tool == "Bash":
        reason = bash_reason(tool_input.get("command", ""), role)
    elif tool in {"Edit", "Write", "MultiEdit", "NotebookEdit", "Read"}:
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        reason = file_reason(tool, path, role, project_dir) if path else None
    else:
        reason = None
    if reason:
        print(f"Blocked by the grabar-{role} guard: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
