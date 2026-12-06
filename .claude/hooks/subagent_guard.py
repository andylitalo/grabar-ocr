#!/usr/bin/env python3
"""PreToolUse guard for the grabar-worker and grabar-reviewer subagents.

Usage (from an agent's frontmatter): subagent_guard.py worker|reviewer
Reads the hook event on stdin. Exits 2 with a reason on stderr to block the
call; exits 0 to allow it. The master session isn't guarded: it does the merges
and publishing that the maintainer approves.

Both roles are kept out of the private repo's ``audit/`` directory (the audit seed):
file tools by the resolved path, Bash by the command's text, and a non-Markdown
Write or Edit by the text it writes. The text checks are a tripwire, not a sandbox:
a path built from pieces gets past them.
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

AUDIT_REASON = (
    "The audit seed is the maintainer's: no agent reads it or computes u values. "
    "Check with fixed test inputs, or return it as a decision."
)
# The audit directory named in text: through the private repo's name or its env var,
# or by the layout directory under it (audit/review-2026, not data/audit/review-2026-cycle1.json).
AUDIT_TEXT = re.compile(
    r"(grabar-ocr-private|\$\{?GRABAR_OCR_PRIVATE\}?)[\"']?/+audit(?![\w.-])"
    r"|(^|[^\w-])audit/+review-\d{4}(?![\w.-])",
    re.IGNORECASE,
)
MARKDOWN = {".md", ".markdown"}
GLOB_CHARS = re.compile(r"[*?\[{]")


def _words(segment: str) -> list[str]:
    words = segment.strip().split()
    while words and (ENV_ASSIGN.match(words[0]) or words[0] in WRAPPERS):
        words.pop(0)
    return words


def bash_reason(command: str, role: str) -> str | None:
    if AUDIT_TEXT.search(command):
        return AUDIT_REASON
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
            return "Merges are run by the master session after the maintainer's OK for that PR."
        if head == "gh" and sub == "api" and re.search(r"/merge\b", segment):
            return "Merges are run by the master session after the maintainer's OK for that PR."
        if head == "git" and sub == "push":
            if role == "reviewer":
                return "Reviews are read-only: findings go back in your report."
            if re.search(r"(^|\s)(-f|--force)(\s|$)", segment):
                return "Use --force-with-lease, never --force."
            if re.search(r"(^|[\s:])(main|master)(\s|$)", segment):
                return "Nothing is pushed to main: it changes only by a merge the maintainer OKs."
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


def _resolve(path: str, cwd: Path) -> Path:
    p = Path(path).expanduser()
    return (p if p.is_absolute() else cwd / p).resolve()


def audit_dirs(project_dir: Path) -> list[Path]:
    """The private repo's ``audit/``: beside the main checkout, and under
    ``$GRABAR_OCR_PRIVATE`` (a relative value is taken from the main checkout)."""
    roots = [project_dir.parent / "grabar-ocr-private"]
    if env := os.environ.get("GRABAR_OCR_PRIVATE"):
        roots.append(project_dir / Path(env).expanduser())
    return [(root / "audit").resolve() for root in roots]


def _within(path: Path, root: Path) -> bool:
    """``path`` is ``root`` or inside it, case-folded (macOS volumes ignore case)."""
    p, r = path.parts, root.parts
    return len(p) >= len(r) and [x.casefold() for x in p[: len(r)]] == [x.casefold() for x in r]


def _names_audit_path(path: Path) -> bool:
    try:
        return bool(AUDIT_TEXT.search(path.read_text(errors="replace")))
    except OSError:
        return False


def _new_text(tool: str, tool_input: dict) -> str:
    if tool == "Write":
        return str(tool_input.get("content") or "")
    if tool == "Edit":
        return str(tool_input.get("new_string") or "")
    if tool == "MultiEdit":
        return "\n".join(str(e.get("new_string") or "") for e in tool_input.get("edits") or [])
    if tool == "NotebookEdit":
        return str(tool_input.get("new_source") or "")
    return ""


def audit_reason(tool: str, tool_input: dict, project_dir: Path, cwd: Path) -> str | None:
    """Block a file tool that reaches the private repo's ``audit/``, or a non-Markdown write
    whose text names it. A file in a worktree that already names it (``dev/ocr_eval/bookwide.py``'s
    docstring) stays editable, so its unrelated edits aren't blocked."""
    audit = audit_dirs(project_dir)
    targets: list[Path] = []
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path")
    if path:
        targets.append(_resolve(str(path), cwd))
    if tool == "Glob" and (pattern := str(tool_input.get("pattern") or "")):
        if AUDIT_TEXT.search(pattern):
            return AUDIT_REASON
        literal = []
        for part in Path(pattern).parts:
            if GLOB_CHARS.search(part):
                break
            literal.append(part)
        if literal:
            base = _resolve(str(path), cwd) if path else cwd
            targets.append(_resolve(str(Path(*literal)), base))
    for target in targets:
        if any(_within(target, a) for a in audit):
            return AUDIT_REASON
        # Grep searches below its path: one above audit/ would print the seed.
        if tool == "Grep" and any(_within(a, target) for a in audit):
            return AUDIT_REASON
    if tool in {"Write", "Edit", "MultiEdit", "NotebookEdit"} and path:
        target = targets[0]
        if target.suffix.lower() not in MARKDOWN and AUDIT_TEXT.search(_new_text(tool, tool_input)):
            in_worktree = any(
                parent.parent == project_dir.parent
                and parent.name.startswith(project_dir.name)
                and parent.name != "grabar-ocr-private"
                for parent in target.parents
            )
            if not (in_worktree and _names_audit_path(target)):
                return AUDIT_REASON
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
    cwd = Path(event.get("cwd") or Path.cwd())
    if tool in {"Edit", "Write", "MultiEdit", "NotebookEdit", "Read", "Grep", "Glob"}:
        reason = audit_reason(tool, tool_input, project_dir, cwd)
        if reason:
            print(f"Blocked by the grabar-{role} guard: {reason}", file=sys.stderr)
            return 2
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
