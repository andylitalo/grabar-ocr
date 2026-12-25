#!/usr/bin/env python3
"""PreToolUse guard for the grabar-worker and grabar-reviewer subagents.

Usage (from an agent's frontmatter): subagent_guard.py worker|reviewer
Reads the hook event on stdin. Exits 2 with a reason on stderr to block the
call; exits 0 to allow it. The master session isn't guarded: it does the merges
and publishing that the maintainer approves.

Both roles are kept out of the private repo's ``audit/`` directory (the audit seed), and
out of each book's ``books/<id>/audit/`` in it (docs/backlog/multi_book_repo.md). File
tools are checked by the resolved path, and by an ``audit/review-<year>`` in it, which
catches a copy; Grep and Glob are checked too, for sessions where those tools exist.
Bash is checked by the command's text, and by copies or recursive searches of the
private repo's root, its ``books/`` or a book's folder. A non-Markdown Write or Edit is
checked by the text it writes. These checks are a tripwire, not a sandbox: shell
wildcards (``aud*``), ``cd`` in steps (into the private repo, then into ``audit``), a
script saved as ``.md`` and run, new code in a file that already names the path,
``grep -r`` from a parent directory, a Grep-tool search at a copy's root, ``git`` run
inside the private repo, and a path built from pieces all get past them.

No worker pushes to grabar-books, the public books repo, where every branch is public as
soon as it is pushed (docs/backlog/multi_book_repo.md, "The guard"): a push is refused
when the push names it, a ``cd`` before it does, the working directory is in a folder
named for it, or a remote of the repo there points at it. ``git push --no-verify``, which
skips its pre-push hook, is refused everywhere. One false
positive is left in: a shallow search of the root, its ``books/`` or a book's folder
(``find ../grabar-ocr-private -maxdepth 1``) is blocked too. ``dev/ocr_eval/bookwide.py``
reads the seed by default but prints only its sha256, so it doesn't leak it.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n]|\$\(|`")
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
KEY_NAME = re.compile(r"\b(GEMINI|GOOGLE|ANTHROPIC|OPENAI)_API_KEY\b")
WRAPPERS = {"sudo", "time", "env", "nohup", "command", "exec"}

AUDIT_REASON = (
    "The audit seed is the maintainer's: no agent reads it or computes u values. "
    "Check with fixed test inputs, or return it as a decision. "
    "To name the path in a commit or PR body, "
    "write it to a .md file with the Write tool and pass -F or --body-file; "
    "in code, write `<private>/audit/...` as dev/ocr_eval/bookwide.py does."
)
# The layout directory under audit/, in any copy (not data/audit/review-2026-cycle1.json).
AUDIT_LAYOUT = r"(^|[^\w-])audit/+review-\d{4}(?![\w.-])"
# The audit directory named in text: through the private repo's name or its env var (its
# own audit/ or a book's books/<id>/audit/), or by the layout directory under it.
AUDIT_TEXT = re.compile(
    r"(grabar-ocr-private|\$\{?GRABAR_OCR_PRIVATE\}?)[\"']?/+(books/+[^/\s\"']+/+)?audit(?![\w.-])|"
    + AUDIT_LAYOUT,
    re.IGNORECASE,
)
AUDIT_LAYOUT_TEXT = re.compile(AUDIT_LAYOUT, re.IGNORECASE)
# The private repo's root by name, as one shell word (quotes stripped): `../grabar-ocr-private`,
# `$GRABAR_OCR_PRIVATE/`, `~/x/grabar-ocr-private/.`, `grabar-ocr-private/*`; and the
# folders above a book's audit/: `grabar-ocr-private/books`, `.../books/chashots/`.
PRIVATE_ROOT_WORD = re.compile(
    r"(^|/|=)(grabar-ocr-private|\$\{?GRABAR_OCR_PRIVATE\}?)(/+books(/+[^/\s]+)?)?/*(\.|\*)?$",
    re.IGNORECASE,
)
RECURSIVE_FLAG = re.compile(r"^(-[A-Za-z]*[rR][A-Za-z]*|--recursive|--dereference-recursive)$")
COPY_TOOLS = {"rsync", "tar", "ditto", "zip"}  # and cp -r, git clone
SEARCH_TOOLS = {"rg", "ag", "find"}
MARKDOWN = {".md", ".markdown"}
GLOB_CHARS = re.compile(r"[*?\[{]")
BOOKS_REPO = re.compile(r"grabar-books", re.IGNORECASE)
BOOKS_PUSH_REASON = (
    "Only the maintainer pushes to grabar-books: every branch there is public once pushed. "
    "Return the push as a decision."
)
NO_VERIFY_REASON = (
    "A push runs its hooks (grabar-books' pre-push hook is the gate on what goes public): "
    "never --no-verify."
)
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}


def _words(segment: str) -> list[str]:
    words = segment.strip().split()
    while words and (ENV_ASSIGN.match(words[0]) or words[0] in WRAPPERS):
        words.pop(0)
    return words


def _audit_bash_reason(head: str, rest: list[str]) -> str | None:
    """A recursive copy or search of the private repo's root, its ``books/`` or a book's
    folder, by name: it would reach an audit/. Quotes anywhere in a word are dropped
    (``"$GRABAR_OCR_PRIVATE"/books``)."""
    args = [w.replace("'", "").replace('"', "") for w in rest]
    if not any(PRIVATE_ROOT_WORD.search(a) for a in args):
        return None
    if head in COPY_TOOLS or head in SEARCH_TOOLS or (head == "git" and "clone" in args):
        return AUDIT_REASON
    if head == "cp" and any(RECURSIVE_FLAG.match(a) or re.match(r"^-[A-Za-z]*a", a) for a in args):
        return AUDIT_REASON
    if head == "grep" and any(RECURSIVE_FLAG.match(a) for a in args):
        return AUDIT_REASON
    return None


def _git_sub(rest: list[str]) -> str:
    """The git subcommand after git's own options (``git -C x push`` is a push)."""
    skip = False
    for w in rest:
        if skip:
            skip = False
        elif w in GIT_OPTS_WITH_VALUE:
            skip = True
        elif not w.startswith("-"):
            return w
    return ""


def _in_books_repo(cwd: Path | None) -> bool:
    """``cwd`` is in a folder named for grabar-books, or its repo has a remote there."""
    if cwd is None:
        return False
    if any(BOOKS_REPO.search(p.name) for p in [cwd, *cwd.parents]):
        return True
    try:
        r = subprocess.run(
            ["git", "-C", str(cwd), "config", "--get-regexp", r"^remote\..*url$"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(BOOKS_REPO.search(r.stdout))


def bash_reason(command: str, role: str, cwd: Path | None = None) -> str | None:
    if AUDIT_TEXT.search(command):
        return AUDIT_REASON
    for segment in SEGMENT_SPLIT.split(command):
        words = _words(segment)
        if words and (reason := _audit_bash_reason(words[0], words[1:])):
            return reason
    if KEY_NAME.search(command):
        return "API keys reach a worktree only when the master links .env in after the maintainer's yes for a paid run."
    cds_to_books = False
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
        if head == "git" and _git_sub(rest) == "push":
            if re.search(r"(^|\s)--no-verify(\s|$)", segment):
                return NO_VERIFY_REASON
            if role == "worker" and (BOOKS_REPO.search(segment) or cds_to_books or _in_books_repo(cwd)):
                return BOOKS_PUSH_REASON
        if head == "cd" and any(BOOKS_REPO.search(w) for w in rest):
            cds_to_books = True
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


def private_roots(project_dir: Path) -> list[Path]:
    """The private repo: beside the main checkout, and ``$GRABAR_OCR_PRIVATE`` (a relative
    value is taken from the main checkout)."""
    roots = [project_dir.parent / "grabar-ocr-private"]
    if env := os.environ.get("GRABAR_OCR_PRIVATE"):
        roots.append(project_dir / Path(env).expanduser())
    return [root.resolve() for root in roots]


def audit_dirs(project_dir: Path) -> list[Path]:
    """The private repo's ``audit/``, and every book's ``books/<id>/audit/`` that exists."""
    out = []
    for root in private_roots(project_dir):
        out.append((root / "audit").resolve())
        out += sorted(p.resolve() for p in root.glob("books/*/audit"))
    return out


def _in_book_audit(path: Path, roots: list[Path]) -> bool:
    """``path`` is inside ``<private>/books/<id>/audit``, whether or not that exists yet."""
    for root in roots:
        n = len(root.parts)
        if (
            _within(path, root / "books")
            and len(path.parts) > n + 2
            and path.parts[n + 2].casefold() == "audit"
        ):
            return True
    return False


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
    roots = private_roots(project_dir)
    targets: list[Path] = []
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path")
    if path:
        if AUDIT_LAYOUT_TEXT.search(str(path)):
            return AUDIT_REASON
        targets.append(_resolve(str(path), cwd))
    if tool == "Glob" and (pattern := str(tool_input.get("pattern") or "")):
        if AUDIT_TEXT.search(pattern):
            return AUDIT_REASON
        literal = []
        for part in Path(pattern).parts:
            if GLOB_CHARS.search(part):
                break
            literal.append(part)
        base = _resolve(str(path), cwd) if path else cwd
        if literal:
            targets.append(_resolve(str(Path(*literal)), base))
        # A wildcard book id (``books/*/audit/*``) has no literal prefix that reaches it.
        if _in_book_audit(_resolve(pattern, base), roots):
            return AUDIT_REASON
    for target in targets:
        if (
            AUDIT_LAYOUT_TEXT.search(str(target))
            or any(_within(target, a) for a in audit)
            or _in_book_audit(target, roots)
        ):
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


def file_reason(tool: str, path: str, role: str, project_dir: Path, cwd: Path) -> str | None:
    if Path(path).name == ".env":
        return "API keys stay out of agent context and out of worktrees."
    if tool == "Read":
        return None
    resolved = _resolve(path, cwd)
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
    reason = None
    if tool == "Bash":
        reason = bash_reason(tool_input.get("command", ""), role, cwd)
    elif tool in {"Edit", "Write", "MultiEdit", "NotebookEdit", "Read", "Grep", "Glob"}:
        reason = audit_reason(tool, tool_input, project_dir, cwd)
        path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if not reason and path and tool not in {"Grep", "Glob"}:
            reason = file_reason(tool, path, role, project_dir, cwd)
    if reason:
        print(f"Blocked by the grabar-{role} guard: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
