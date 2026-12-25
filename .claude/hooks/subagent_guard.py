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
soon as it is pushed (docs/backlog/multi_book_repo.md, "The guard"). A push's target repo
is found from the working directory, each ``cd`` before it, ``-C``, ``--git-dir`` and
``GIT_DIR``; the push is refused when its remote argument is a grabar-books URL, or the
target repo's top-level folder is named ``grabar-books``, or the remote it names (any, if
it names none) points at one. Branch names and parent folders aren't read. Pushing with
``--no-verify`` (or a prefix of it), which skips the pre-push hook, is refused everywhere,
and so is ``core.hooksPath`` in any git command (``-c``, ``--config-env``, ``git config``)
or a ``GIT_CONFIG_*`` variable. One false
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
BOOKS = "grabar-books"
# A grabar-books URL or path: its last component (``…/grabar-books.git``, ``host:grabar-books``).
BOOKS_URL = re.compile(r"(^|[/:])grabar-books(\.git)?/*$", re.IGNORECASE)
HOOKS_PATH_REASON = (
    "core.hooksPath replaces the hooks, grabar-books' pre-push gate among them: don't set it."
)
BOOKS_PUSH_REASON = (
    "Only the maintainer pushes to grabar-books: every branch there is public once pushed. "
    "Return the push as a decision."
)
NO_VERIFY_REASON = (
    "A push runs its hooks (grabar-books' pre-push hook is the gate on what goes public): "
    "never --no-verify."
)
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
                       "--super-prefix", "--list-cmds", "--attr-source"}
PUSH_OPTS_WITH_VALUE = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}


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


def _unquote(word: str) -> str:
    return word.replace("'", "").replace('"', "")


def _split(segment: str, exported: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """A segment's environment (``exported``, then its own leading ``X=y``) and its words,
    quotes dropped, wrappers (``env``, ``sudo`` …) taken off."""
    env = dict(exported)
    words = [_unquote(w) for w in segment.strip().split()]
    while words and (ENV_ASSIGN.match(words[0]) or words[0] in WRAPPERS):
        if ENV_ASSIGN.match(words[0]):
            key, _, value = words[0].partition("=")
            env[key] = value
        words.pop(0)
    return env, words


def _is_git(head: str) -> bool:
    return Path(head).name == "git"


def _git_parse(rest: list[str]) -> dict:
    """git's own options (``-C`` dirs, ``-c`` and ``--config-env`` settings, ``--git-dir``),
    its subcommand and the subcommand's arguments."""
    out: dict = {"dirs": [], "configs": [], "git_dir": None, "sub": "", "args": []}
    i = 0
    while i < len(rest):
        w = rest[i]
        name, eq, value = w.partition("=")
        if w in GIT_OPTS_WITH_VALUE:
            value = rest[i + 1] if i + 1 < len(rest) else ""
            i += 1
            name = w
        elif not (w.startswith("--") and eq and name in GIT_OPTS_WITH_VALUE):
            if not w.startswith("-"):
                out["sub"], out["args"] = w, rest[i + 1:]
                return out
            i += 1
            continue
        if name == "-C":
            out["dirs"].append(value)
        elif name in {"-c", "--config-env"}:
            out["configs"].append(value)
        elif name == "--git-dir":
            out["git_dir"] = value
        i += 1
    return out


def _sub(rest: list[str]) -> str:
    """The git subcommand after git's own options (``git -C x push`` is a push)."""
    return _git_parse(rest)["sub"]


def _push_parts(args: list[str]) -> tuple[str | None, list[str], list[str]]:
    """A push's remote argument (None: not given), its refspecs and its options."""
    positional, options = [], []
    i = 0
    while i < len(args):
        w = args[i]
        if w in PUSH_OPTS_WITH_VALUE:
            if w == "--repo" and i + 1 < len(args):
                positional.insert(0, args[i + 1])
            i += 2
            continue
        if w.startswith("--repo="):
            positional.insert(0, w.split("=", 1)[1])
        elif w.startswith("-"):
            options.append(w)
        else:
            positional.append(w)
        i += 1
    return (positional[0] if positional else None), positional[1:], options


def _resolve_dir(path: str, base: Path | None) -> Path | None:
    p = Path(path).expanduser()
    if p.is_absolute():
        return p.resolve()
    return (base / p).resolve() if base is not None else None


def _git_out(target: list[str], *args: str) -> str | None:
    try:
        r = subprocess.run(["git", *target, *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _pushes_to_books(start: Path | None, git_dir: Path | None, remote: str | None) -> bool:
    """A push from ``start`` (and ``git_dir``) to ``remote`` reaches grabar-books: the remote
    argument is its URL, or the target repo's top-level folder is named for it, or the
    named remote (any, if none is named) points at it."""
    if remote is not None and ("/" in remote or ":" in remote):
        return bool(BOOKS_URL.search(remote))
    target: list[str] = []
    if start is not None:
        target += ["-C", str(start)]
    if git_dir is not None:
        target += ["--git-dir", str(git_dir)]
    if start is None and git_dir is None:
        return False
    top = _git_out(target, "rev-parse", "--show-toplevel")
    if top and top.strip():
        folder = Path(top.strip())
    elif git_dir is not None:
        folder = git_dir.parent if git_dir.name == ".git" else git_dir
    else:
        folder = start
    if folder is not None and folder.name.casefold() == BOOKS:
        return True
    key = rf"^remote\.{re.escape(remote)}\.(push)?url$" if remote else r"^remote\..*\.(push)?url$"
    urls = _git_out(target, "config", "--get-regexp", key) or ""
    return any(BOOKS_URL.search(line.split(" ", 1)[-1].strip()) for line in urls.splitlines())


def _git_reason(env: dict[str, str], rest: list[str], here: Path | None, role: str) -> str | None:
    """The guard's checks on one git command run in ``here``."""
    call = _git_parse(rest)
    sub = call["sub"]
    if any("hookspath" in w.casefold() for w in rest):
        return HOOKS_PATH_REASON
    if sub == "push":
        remote, refspecs, options = _push_parts(call["args"])
        if any(len(o) >= len("--no-v") and "--no-verify".startswith(o) for o in options):
            return NO_VERIFY_REASON
        if role == "reviewer":
            return "Reviews are read-only: findings go back in your report."
        start = here
        for d in call["dirs"]:
            start = _resolve_dir(d, start)
        git_dir = call["git_dir"] or env.get("GIT_DIR")
        gd = _resolve_dir(git_dir, start) if git_dir else None
        if _pushes_to_books(start, gd, remote):
            return BOOKS_PUSH_REASON
        if any(o == "--force" or re.fullmatch(r"-[A-Za-z]*f[A-Za-z]*", o) for o in options) or any(
            r.startswith("+") for r in refspecs
        ):
            return "Use --force-with-lease, never --force."
        if any(re.search(r"(^|:)\+?(refs/heads/)?(main|master)$", r) for r in refspecs):
            return "Nothing is pushed to main: it changes only by a merge the maintainer OKs."
    if role == "reviewer" and sub in {"commit", "merge", "rebase", "cherry-pick", "revert"}:
        return "Reviews are read-only: findings go back in your report."
    return None


def bash_reason(command: str, role: str, cwd: Path | None = None) -> str | None:
    if AUDIT_TEXT.search(command):
        return AUDIT_REASON
    for segment in SEGMENT_SPLIT.split(command):
        words = _words(segment)
        if words and (reason := _audit_bash_reason(words[0], words[1:])):
            return reason
    if KEY_NAME.search(command):
        return "API keys reach a worktree only when the master links .env in after the maintainer's yes for a paid run."
    exported: dict[str, str] = {}
    here = cwd
    for segment in SEGMENT_SPLIT.split(command):
        env, words = _split(segment, exported)
        if any(k.startswith("GIT_CONFIG") and "hookspath" in v.casefold() for k, v in env.items()):
            return HOOKS_PATH_REASON
        if not words:
            exported = env  # a bare ``X=y``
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
        if head == "export":
            for w in rest:
                if ENV_ASSIGN.match(w):
                    key, _, value = w.partition("=")
                    exported[key] = value
            if any(k.startswith("GIT_CONFIG") and "hookspath" in v.casefold()
                   for k, v in exported.items()):
                return HOOKS_PATH_REASON
        if head == "cd":
            target = rest[0] if rest else "~"
            here = None if target == "-" else _resolve_dir(target, here)
        if _is_git(head) and (reason := _git_reason(env, rest, here, role)):
            return reason
        if role == "reviewer":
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
