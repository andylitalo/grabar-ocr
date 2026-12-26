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

Bash is read twice, and a command is refused if either reading refuses it. The checks
as they were at 88b6c4b (#211) run unchanged on their own split (``OLD_SEGMENT_SPLIT``:
every line, heredoc bodies included), so nothing they refused passes, with one deliberate
exception: a git command naming hooksPath, which they refused whatever it did, passes in
the allow-listed read shapes of ``_hooks_path_read`` (``git commit -m '…'``, ``git log
-S…``/``-G…``, ``git grep …``, ``git config --get``/``--get-all``/``--get-regexp
<key>``, ``git config <key>``), in a segment with no ``$``, backtick or redirection, and
only when the second reading parsed the whole command. The second reading doesn't try to
parse shell exactly,
only to add refusals. ``_segments`` splits on ``&&``, ``||``, ``;``, ``|``, a newline, a
lone ``&`` and around ``$(…)`` and backticks, outside quotes; a word-initial ``#`` is a
comment, ``$'…'`` is read with its escapes, and a heredoc's body is checked as commands
too, on its own (line by line when a quote in it runs on). Each command's words come from
``shlex``. A leading ``(`` or ``{``, ``X=y`` and the wrappers and keywords in
``WRAPPERS`` (``sudo``, ``if``, ``then``, ``do`` …) are taken off before its first word.
``sh -c '…'`` (``-lc``, ``-ec``, after ``--norc``, ``--login`` or ``--``; ksh and fish
too) and ``eval …`` are checked again, both ways, as commands of their own, up to
``MAX_DEPTH`` deep. A known false positive follows: a heredoc commit message or PR body
that reads like a command (``then git push origin main``) is refused, so write it to a
file and pass ``-F`` or ``--body-file``.

No worker pushes to grabar-books, the public books repo, where every branch is public as
soon as it is pushed (docs/backlog/multi_book_repo.md, "The guard"). A push's target repo
is found from the working directory, each ``cd`` or ``pushd`` before it, ``-C``,
``--git-dir`` and ``GIT_DIR``; the push is refused when its remote argument is a
grabar-books URL, or the target repo's top-level folder is named ``grabar-books``, or the
remote it names (any, if it names none) points at one, or an earlier ``git remote
add``/``set-url`` or ``git config`` in the same command named a grabar-books URL. Branch
names and parent folders aren't read. A ``--git-dir`` or ``GIT_DIR`` is judged by the
folder holding it, so one outside a folder named ``grabar-books`` relies on the remote
check. A push that changes its URL with ``-c``,
``--config-env`` or ``GIT_CONFIG_*`` (``remote.<x>.url``, ``remote.<x>.pushurl``,
``url.<base>.insteadOf``, ``url.<base>.pushInsteadOf``) is refused. A git alias is
expanded first, from ``-c alias.<sub>=…`` or from ``git config --get alias.<sub>`` in the
target repo, so an alias for ``push`` gets the push checks, and a shell alias (``!…``)
from the config is checked as the command it runs, from the repo's top level. Three alias
forms are refused outright, since their whole text may not be visible: an inline shell
alias (``-c 'alias.p=!…'``), an alias set by ``--config-env``, and one set through a
``GIT_CONFIG_*`` variable. A push with a ``$(…)``, a backtick or a ``$VAR`` among its
arguments is refused, since what they expand to isn't visible. Pushing with
``--no-verify`` (or a prefix of it), which skips the pre-push hook, is refused everywhere,
and so is setting ``core.hooksPath``: as a ``-c`` or ``--config-env`` value, by a ``git
config`` write, or in a ``GIT_CONFIG_*`` variable; so is ``git config --edit``, whose
editor can set it. Any other git command naming it is refused too, outside the read
shapes above.

File tools (Edit, Write, MultiEdit, NotebookEdit) don't write into grabar-books: a path
is judged, through symlinks and ``..``, by the repo holding its nearest existing folder,
the same way as a push's target. That's conservative: a scratch copy that is a repo, or
a folder named ``grabar-books``, is refused too (``books.publish`` writes it, not the file
tools). As a tripwire on its gate, a Bash word naming grabar-books' ``.git/`` or
``.githooks/`` (its variables expanded), a variable set to one (except ``GIT_DIR``, left to
the git checks), a ``.git``/``.githooks`` path used from inside the repo, and a ``git
config`` write in it are refused. ``books.publish --write`` (``-mbooks.publish``,
``books/publish.py``) is refused unless its ``--to`` is a folder inside the system temp
dir or the session scratchpad (``mktemp -d``); a symlink made in the same command (``ln -s
../grabar-books /tmp/claude-<uid>/x && … --to /tmp/claude-<uid>/x``) gets past it, since the
link doesn't exist yet when the guard resolves the path. Other Bash writes into a
grabar-books checkout (``cp``, ``>``) aren't checked: its pre-push hook is the gate on
what goes public.

Known gaps: ``core.hooksPath`` set through ``include.path``, or in a file that
``GIT_CONFIG_GLOBAL`` or ``GIT_CONFIG_SYSTEM`` names, isn't seen, since the guard reads the
command's text, not config files. ``cd -`` and ``cd $VAR`` leave the push target unknown
or wrong. The wrappers ``env`` with options (``env -i``), ``nice``, ``xargs``, ``timeout``
and ``command -p`` hide the command after them. One more false positive is left in: a shallow search of the root, its ``books/`` or a book's folder
(``find ../grabar-ocr-private -maxdepth 1``) is blocked too. ``dev/ocr_eval/bookwide.py``
reads the seed by default but prints only its sha256, so it doesn't leak it.
"""

from __future__ import annotations

import codecs
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
KEY_NAME = re.compile(r"\b(GEMINI|GOOGLE|ANTHROPIC|OPENAI)_API_KEY\b")
WRAPPERS = {"sudo", "time", "env", "nohup", "command", "exec",
            "!", "if", "then", "do", "else", "elif", "while", "until"}
# ``bash -c '…'``: the string is checked as a command
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "mksh", "fish"}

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
ALIAS_REASON = (
    "A shell alias given inline, or an alias set through GIT_CONFIG_*, hides what git runs: "
    "run the command itself."
)
BOOKS_WRITE_REASON = (
    "grabar-books is the maintainer's: no agent writes into it. Return the change as a decision."
)
PUBLISH_REASON = (
    "books.publish --write writes only into a scratch grabar-books here: give --to a folder "
    "made by mktemp -d (in the system temp dir or the session scratchpad), as a literal path. "
    "Writing the real checkout is the maintainer's."
)
# git's own commands: git ignores an alias with one of their names, so they aren't looked up.
GIT_BUILTINS = {
    "add", "am", "apply", "bisect", "blame", "branch", "bundle", "cat-file", "check-ignore",
    "checkout", "cherry", "cherry-pick", "clean", "clone", "commit", "config", "describe",
    "diff", "diff-tree", "fetch", "for-each-ref", "format-patch", "fsck", "gc", "grep", "help",
    "init", "log", "ls-files", "ls-remote", "ls-tree", "maintenance", "merge", "merge-base",
    "mv", "name-rev", "notes", "pull", "push", "range-diff", "rebase", "reflog", "remote",
    "reset", "restore", "rev-list", "rev-parse", "revert", "rm", "shortlog", "show",
    "show-ref", "sparse-checkout", "stash", "status", "submodule", "switch", "symbolic-ref",
    "tag", "update-ref", "var", "version", "worktree",
}
CONFIG_READ_FLAGS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l"}
CONFIG_WRITE_FLAGS = {"--add", "--replace-all", "--unset", "--unset-all", "--rename-section",
                      "--remove-section", "--edit", "-e"}
CONFIG_OPTS_WITH_VALUE = {"-f", "--file", "--blob", "--type", "--default", "--comment",
                          "--value", "--url"}
MAX_DEPTH = 5  # sh -c, eval and shell aliases inside each other, and alias chains
PUSH_EXPANSION_REASON = (
    "Type a push's arguments out: no $(…), backtick or $VAR in them, since the guard can't "
    "see what they expand to."
)
EDIT_CONFIG_REASON = (
    "git config --edit opens an editor that can set anything, core.hooksPath among it: "
    "set a value with git config instead."
)
NEST_REASON ="Commands nested this deep (sh -c, eval, shell aliases) aren't read: run it plainly."
PUSH_URL_KEY = re.compile(r"^remote\..+\.(push)?url$|^url\..+\.(push)?insteadof$", re.IGNORECASE)
PUSH_URL_REASON = (
    "A push goes where the repo's remotes say: don't change its URL with -c, --config-env or "
    "GIT_CONFIG_*."
)
BOOKS_GIT_REASON = (
    "grabar-books' .git/, .githooks/ and git config hold its pre-push gate: no agent touches "
    "them. Return it as a decision."
)
# grabar-books' .git/ or .githooks/ named in a command (``../grabar-books/.githooks``).
BOOKS_GIT_TEXT = re.compile(r"grabar-books/+\.git(hooks)?(?![\w.-])", re.IGNORECASE)
DOT_GIT_WORD = re.compile(r"(^|/)\.git(hooks)?(/|$)")


HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^']*)'|\"([^\"]*)\"|([^\s;&|<>()]+))")


class Body(str):
    """A heredoc's body: checked as commands, but on its own, so a quote in it (``Don't``)
    doesn't run on into the lines after it."""


class Host(str):
    """A command cut short by a ``$(…)`` or backtick in it: what follows is computed."""


def _ansi_c(command: str, i: int) -> tuple[str | None, int]:
    """The ``$'…'`` string at ``i``, its escapes read, and the index after it; None when
    it isn't closed."""
    j = i + 2
    while j < len(command) and command[j] != "'":
        j += 2 if command[j] == "\\" else 1
    if j >= len(command):
        return None, len(command)
    raw = command[i + 2:j]
    try:
        text = codecs.decode(raw, "unicode_escape")
    except (UnicodeDecodeError, ValueError):
        text = raw
    return text, j + 1


def _segments(command: str) -> tuple[list[str], bool]:
    """The simple commands in ``command``, and whether it parsed to the end: False when it
    ends inside a quote, a ``$(…)``, a backtick or a heredoc. It splits on ``&&``, ``||``,
    ``;``, ``|``, a newline and a lone ``&`` (not ``&>``, ``>&`` or ``2>&1``), and around
    ``$(…)`` and backticks, never inside quotes. A word-initial ``#`` starts a comment;
    ``$'…'`` is read with its escapes. A heredoc's body comes back as a ``Body``, in its
    place: it is checked too, on its own."""
    out: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    subs: list[tuple[str, str | None, int]] = []  # an open ``$(`` or backtick: its quote
    parens = 0  # bare ``(`` open in the current substitution or at the top
    pending: list[tuple[str, bool]] = []  # heredocs on this line: delimiter, strip tabs
    closed = True
    i, n = 0, len(command)

    def cut() -> None:
        out.append("".join(cur))
        cur.clear()

    def word_start() -> bool:
        return not cur or cur[-1][-1:] in " \t;&|()"

    while i < n:
        ch = command[i]
        if quote == "'":
            cur.append(ch)
            quote = None if ch == "'" else quote
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            cur.append(command[i:i + 2])
            i += 2
            continue
        if quote is None and command.startswith("$'", i):
            text, i = _ansi_c(command, i)
            if text is None:
                closed = False
            else:
                cur.append(shlex.quote(text))
            continue
        opens_sub = command.startswith("$(", i) or (
            ch == "`" and not (subs and subs[-1][0] == "`"))
        if opens_sub:
            subs.append(("`" if ch == "`" else "$(", quote, parens))
            quote, parens = None, 0
            out.append(Host("".join(cur)))
            cur.clear()
            i += 1 if ch == "`" else 2
            continue
        if ch == "`" or (quote is None and ch == ")" and parens == 0 and subs):
            _, quote, parens = subs.pop()
            cut()
            i += 1
            continue
        if quote == '"':
            cur.append(ch)
            quote = None if ch == '"' else quote
            i += 1
            continue
        if ch == "#" and word_start():  # a comment, to the end of the line
            end = command.find("\n", i)
            i = n if end < 0 else end
            continue
        if ch in "'\"":
            quote = ch
        elif ch == "(":
            parens += 1
        elif ch == ")":
            parens = max(parens - 1, 0)
        elif command.startswith("<<", i) and not command.startswith("<<<", i):
            if m := HEREDOC.match(command, i):
                quoted = next((g for g in m.groups()[1:3] if g is not None), None)
                delim = quoted if quoted is not None else re.sub(r"[\"'\\]", "", m.group(4))
                pending.append((delim, m.group(1) == "-"))
                cur.append(m.group(0))
                i = m.end()
                continue
        elif ch == "\n" and pending:
            cut()
            i += 1
            for delim, tabs in pending:
                body: list[str] = []
                found = False
                while i < n:
                    end = command.find("\n", i)
                    line = command[i:] if end < 0 else command[i:end]
                    i = n if end < 0 else end + 1
                    if (line.lstrip("\t") if tabs else line) == delim:
                        found = True
                        break
                    body.append(line)
                out.append(Body("\n".join(body)))
                closed = closed and found
            pending.clear()
            continue
        if command.startswith(("&&", "||"), i):
            cut()
            i += 2
            continue
        if ch in ";|\n" or (ch == "&" and not (cur and cur[-1][-1:] in "<>")
                             and not command.startswith("&>", i)):
            cut()
            i += 1
            continue
        cur.append(ch)
        i += 1
    cut()
    return out, closed and quote is None and not subs and not pending


def _strip_head(words: list[str], env: dict[str, str] | None = None) -> list[str]:
    """Take off what comes before a command's first word: ``(`` and ``{`` (subshells and
    groups), ``X=y`` (kept in ``env``), and wrappers and keywords (``sudo``, ``then`` …);
    and a closing ``)`` or ``}`` at the end. ``sh -c`` and ``eval`` are read by
    ``bash_reason``, which checks their command as a command of its own."""
    words = list(words)
    while words:
        first = words[0].lstrip("({")
        if not first:
            words.pop(0)
            continue
        words[0] = first
        if ENV_ASSIGN.match(first):
            if env is not None:
                key, _, value = first.partition("=")
                env[key] = value
            words.pop(0)
        elif first in WRAPPERS:
            words.pop(0)
        else:
            break
    while words and words[-1] in {")", "}"}:
        words.pop()
    if words and words[-1].endswith(")"):
        words[-1] = words[-1].rstrip(")")
    return words


def _inner_command(words: list[str]) -> str | None:
    """The command ``sh -c '…'`` (``-lc``, ``-ec`` …) or ``eval …`` runs; None otherwise."""
    head = Path(words[0]).name
    if head == "eval":
        return " ".join(words[1:])
    if head not in SHELLS:
        return None
    has_c, i = False, 1
    while i < len(words):
        w = words[i]
        if w in {"-o", "+o", "-O", "+O", "--rcfile", "--init-file", "-C", "--command"}:
            if w in {"-C", "--command"}:  # fish: ``-C cmd``, ``--command cmd``
                return words[i + 1] if i + 1 < len(words) else ""
            i += 2  # an option's value follows
            continue
        if w == "--":  # the end of the options: the command string is next
            return (words[i + 1] if i + 1 < len(words) else "") if has_c else None
        if w.startswith("--"):  # a long option: --norc, --login, --command=…
            if w.startswith("--command="):
                return w.partition("=")[2]
            i += 1
            continue
        if not re.fullmatch(r"[-+][A-Za-z]+", w):
            return w if has_c else None  # the command string: the first operand
        has_c = has_c or (w.startswith("-") and "c" in w)
        i += 1
    return "" if has_c else None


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
    try:  # quoted words stay whole: a commit message, ``-c 'alias.p=-C x push'``
        words = shlex.split(segment)
    except ValueError:  # a quote that the split on ``&&`` or ``;`` cut in two
        words = [_unquote(w) for w in segment.strip().split()]
    return env, _strip_head(words, env)


def _is_git(head: str) -> bool:
    return Path(head).name == "git"


def _git_parse(rest: list[str]) -> dict:
    """git's own options (``-C`` dirs, ``-c`` and ``--config-env`` settings, ``--git-dir``),
    its subcommand, the subcommand's arguments and the words before the subcommand."""
    out: dict = {"dirs": [], "configs": [], "config_env": [], "git_dir": None, "sub": "",
                 "args": [], "pre": list(rest)}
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
                out["sub"], out["args"], out["pre"] = w, rest[i + 1:], rest[:i]
                return out
            i += 1
            continue
        if name == "-C":
            out["dirs"].append(value)
        elif name == "-c":
            out["configs"].append(value)
        elif name == "--config-env":
            out["config_env"].append(value)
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


def _git_out(target: list[str], *args: str, env: dict[str, str] | None = None) -> str | None:
    try:
        r = subprocess.run(["git", *target, *args], capture_output=True, text=True, timeout=10,
                           env={**os.environ, **env} if env else None)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _target_opts(start: Path | None, git_dir: Path | None) -> list[str]:
    target: list[str] = []
    if start is not None:
        target += ["-C", str(start)]
    if git_dir is not None:
        target += ["--git-dir", str(git_dir)]
    return target


def _is_books_repo(start: Path | None, git_dir: Path | None, remote: str | None = None) -> bool:
    """The repo at ``start`` (and ``git_dir``) is grabar-books: its top-level folder is named
    for it (inside ``.git``, the folder holding it; not a repo, ``start`` itself), or the
    remote ``remote`` (any, if None) points at it. Parent folders aren't read."""
    if start is None and git_dir is None:
        return False
    target = _target_opts(start, git_dir)
    top = _git_out(target, "rev-parse", "--show-toplevel")
    if top and top.strip():
        folder = Path(top.strip())
    elif (gd := _git_out(target, "rev-parse", "--absolute-git-dir")) and gd.strip():
        found = Path(gd.strip())
        folder = found.parent if found.name == ".git" else found
    elif git_dir is not None:
        folder = git_dir.parent if git_dir.name == ".git" else git_dir
    else:
        folder = start
    if folder is not None and folder.name.casefold() == BOOKS:
        return True
    key = rf"^remote\.{re.escape(remote)}\.(push)?url$" if remote else r"^remote\..*\.(push)?url$"
    urls = _git_out(target, "config", "--get-regexp", key) or ""
    return any(BOOKS_URL.search(line.split(" ", 1)[-1].strip()) for line in urls.splitlines())


def _pushes_to_books(start: Path | None, git_dir: Path | None, remote: str | None) -> bool:
    """A push from ``start`` (and ``git_dir``) to ``remote`` reaches grabar-books: the remote
    argument is its URL, or the target repo is grabar-books (``_is_books_repo``)."""
    if remote is not None and ("/" in remote or ":" in remote):
        return bool(BOOKS_URL.search(remote))
    return _is_books_repo(start, git_dir, remote)


def _target(call: dict, env: dict[str, str], here: Path | None) -> tuple[Path | None, Path | None]:
    """A git command's working directory (``here``, then each ``-C``) and its git dir."""
    start = here
    for d in call["dirs"]:
        start = _resolve_dir(d, start)
    git_dir = call["git_dir"] or env.get("GIT_DIR")
    return start, (_resolve_dir(git_dir, start) if git_dir else None)


def _alias(call: dict, env: dict[str, str], here: Path | None) -> str | None:
    """What ``call``'s subcommand expands to as a git alias: the last ``-c alias.<sub>=…``,
    else ``git config --get alias.<sub>`` in the target repo, which reads the command's
    ``GIT_CONFIG_*`` variables too (``GIT_CONFIG_GLOBAL``); None when it isn't one."""
    sub = call["sub"]
    if not sub or sub in GIT_BUILTINS:
        return None
    key = f"alias.{sub}".casefold()
    inline = [v for k, _, v in (c.partition("=") for c in call["configs"]) if k.casefold() == key]
    if inline:
        return inline[-1]
    start, gd = _target(call, env, here)
    git_env = {k: v for k, v in env.items() if k.startswith("GIT_CONFIG")}
    value = _git_out(_target_opts(start, gd), "config", "--get", f"alias.{sub}", env=git_env)
    return value.strip() if value and value.strip() else None


def _sets_hooks_path(call: dict) -> bool:
    """``call`` sets ``core.hooksPath``: a ``-c`` or ``--config-env`` setting of it, or a
    ``git config`` write that names it. Reading it, or naming it anywhere else, doesn't."""
    if any("hookspath" in c.partition("=")[0].casefold()
           for c in call["configs"] + call["config_env"]):
        return True
    args = call["args"]
    return (call["sub"] == "config" and any("hookspath" in a.casefold() for a in args)
            and _config_write(args))


def _config_write(args: list[str]) -> bool:
    """``git config <args>`` writes: ``git config <key>`` alone reads, and so does a read
    flag (``--get``, ``--list``) or ``get``/``list``; a value, ``set``/``unset`` or a write
    flag writes. An option's value (``--comment --list``) isn't read as a flag."""
    positional, read, write, i = [], False, False, 0
    while i < len(args):
        a = args[i]
        if a in CONFIG_OPTS_WITH_VALUE:
            i += 2
            continue
        if a in CONFIG_READ_FLAGS:
            read = True
        elif a in CONFIG_WRITE_FLAGS:
            write = True
        elif not a.startswith("-"):
            positional.append(a)
        i += 1
    if read or positional[:1] in (["get"], ["list"]):
        return False
    return write or len(positional) >= 2 or positional[:1] == ["edit"]


def _overrides_push_url(call: dict, env: dict[str, str]) -> bool:
    """A ``-c``/``--config-env`` setting or a ``GIT_CONFIG_*`` variable that changes where a
    push goes: ``remote.<x>.url``, ``remote.<x>.pushurl``, ``url.<base>.(push)insteadOf``."""
    keys = [c.partition("=")[0] for c in call["configs"] + call["config_env"]]
    keys += [v for k, v in env.items() if k.startswith("GIT_CONFIG")]
    return any(PUSH_URL_KEY.search(k) for k in keys)


def _git_reason(env: dict[str, str], rest: list[str], here: Path | None, role: str,
                depth: int = 0, state: dict | None = None) -> str | None:
    """The guard's checks on one git command run in ``here``, its alias expanded first.
    ``state`` carries what earlier commands of the same Bash call did (a remote added for a
    grabar-books URL)."""
    state = {} if state is None else state
    if any(k.startswith("GIT_CONFIG") and "alias." in v.casefold() for k, v in env.items()):
        return ALIAS_REASON
    call = _git_parse(rest)
    for _ in range(MAX_DEPTH):
        # Inline shell aliases (a quoted ``&&`` in one splits the command in two), and
        # aliases from ``--config-env``, whose variable may not be visible here.
        if any(c.partition("=")[0].casefold().startswith("alias.")
               and c.partition("=")[2].startswith("!") for c in call["configs"]) or any(
            c.casefold().startswith("alias.") for c in call["config_env"]
        ):
            return ALIAS_REASON
        if (expansion := _alias(call, env, here)) is None:
            break
        if expansion.startswith("!"):  # a shell alias runs from the repo's top level
            if depth >= MAX_DEPTH:
                return ALIAS_REASON
            start, gd = _target(call, env, here)
            top = _git_out(_target_opts(start, gd), "rev-parse", "--show-toplevel")
            shell = " ".join([expansion[1:], *(shlex.quote(a) for a in call["args"])])
            return bash_reason(shell, role, Path(top.strip()) if top else start, depth + 1,
                               state)
        try:
            words = shlex.split(expansion)
        except ValueError:
            return ALIAS_REASON
        call = _git_parse(call["pre"] + words + call["args"])
    else:
        return ALIAS_REASON
    sub, args = call["sub"], call["args"]
    if _sets_hooks_path(call):
        return HOOKS_PATH_REASON
    if sub == "config" and (any(a in {"-e", "--edit"} for a in args) or args[:1] == ["edit"]):
        return EDIT_CONFIG_REASON
    if (sub == "remote" and args[:1] in (["add"], ["set-url"])) or (
        sub == "config" and _config_write(args)
    ):
        if any(BOOKS_URL.search(a) for a in args):
            state["books_remote"] = True  # a push later in this command may use it
        if sub == "config" and _is_books_repo(*_target(call, env, here)):
            return BOOKS_GIT_REASON
    if sub == "push":
        remote, refspecs, options = _push_parts(args)
        if any(len(o) >= len("--no-v") and "--no-verify".startswith(o) for o in options):
            return NO_VERIFY_REASON
        if role == "reviewer":
            return "Reviews are read-only: findings go back in your report."
        if _overrides_push_url(call, env):
            return PUSH_URL_REASON
        start, gd = _target(call, env, here)
        if state.get("books_remote") or _pushes_to_books(start, gd, remote):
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


def scratch_roots() -> list[Path]:
    """The folders ``mktemp -d`` makes scratch dirs in: the system temp dir (``TMPDIR``) and
    the session scratchpads under ``/tmp/claude-<uid>``."""
    roots = [Path(tempfile.gettempdir()).resolve()]
    if hasattr(os, "getuid"):
        roots.append((Path("/tmp") / f"claude-{os.getuid()}").resolve())
    return roots


def _in_scratch(path: Path) -> bool:
    """``path`` is a folder inside a scratch root (not the root itself), symlinks resolved."""
    path = path.resolve()
    return any(path != root and _within(path, root) for root in scratch_roots())


def _is_publish(word: str) -> bool:
    """``books.publish`` (``-mbooks.publish`` too) or a path to ``books/publish.py``
    (``./books//publish.py``)."""
    if word in {"books.publish", "-mbooks.publish"}:
        return True
    return os.path.normpath(word).replace(os.sep, "/").endswith("books/publish.py")


def _runs_publish(words: list[str]) -> bool:
    """``python -m books.publish …``, ``uv run … books/publish.py …``: a Python or uv run."""
    head = Path(words[0]).name
    if not (re.fullmatch(r"python[\d.]*|uv|uvx", head) or _is_publish(words[0])):
        return False
    return any(_is_publish(w) for w in words)


def _publish_reason(words: list[str], here: Path | None) -> str | None:
    """``books.publish --write`` whose ``--to`` (by default ``../grabar-books``) isn't a
    folder inside a scratch root. argparse takes a prefix of an option (``--wr``)."""
    if not _runs_publish(words):
        return None
    write, dest = False, None
    i = 0
    while i < len(words):
        w = words[i]
        name, eq, value = w.partition("=")
        if len(w) >= 3 and "--write".startswith(w):
            write = True
        elif name in {"--t", "--to"}:
            if not eq:
                value = words[i + 1] if i + 1 < len(words) else ""
                i += 1
            dest = value
        i += 1
    if not write:
        return None
    if not dest or "$" in dest:
        return PUBLISH_REASON
    path = _resolve_dir(dest, here)
    return None if path is not None and _in_scratch(path) else PUBLISH_REASON


# ---- The Bash checks as they were at 88b6c4b (#211), run on every command. They split on
# OLD_SEGMENT_SPLIT, every line and heredoc body included, so nothing they refused can pass:
# the new parsing above only adds refusals. The one deliberate exception: a git command
# naming hooksPath, refused there whatever it did, passes in the read shapes of
# ``_hooks_path_read``, and only when the new parser read the whole command (``narrow``).

OLD_SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n]|\$\(|`")
OLD_WRAPPERS = {"sudo", "time", "env", "nohup", "command", "exec"}
READ_SEPARATORS = {None, "&&", "||", ";", "|", "\n"}  # not ``$(`` or a backtick
CONFIG_READ_SHAPE_FLAGS = {"--global", "--local", "--system", "--worktree", "--show-origin",
                           "--show-scope", "--name-only", "-z", "--null", "--includes",
                           "--no-includes"}


def _expands_or_redirects(text: str, redirects: bool = True) -> bool:
    """``text`` has a ``$`` or a backtick outside single quotes (an expansion), or, with
    ``redirects``, a ``<`` or ``>`` outside quotes (a redirection)."""
    quote = None
    for ch in text:
        if quote == "'":
            quote = None if ch == "'" else quote
        elif ch in "$`":
            return True
        elif quote == '"':
            quote = None if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "<>" and redirects:
            return True
    return False


def _value_of(args: list[str], j: int, options: tuple[str, ...]) -> bool:
    """``args[j]`` is the value of one of ``options``: after it, or attached (``-Sx``,
    ``--message=x``)."""
    return (j > 0 and args[j - 1] in options) or any(
        args[j].startswith(o + ("=" if o.startswith("--") else "")) and args[j] != o
        for o in options)


def _hooks_path_read(segment: str, before: str | None, after: str | None) -> bool:
    """An 88b6c4b segment that names hooksPath in one of the allow-listed read shapes:
    ``git commit -m '…'``, ``git log -S…``/``-G…``, ``git grep …``, ``git config`` with
    ``--get``, ``--get-all`` or ``--get-regexp`` and one key, and ``git config <key>``.
    Only a plain segment qualifies: not cut by ``$(`` or a backtick, with no expansion and
    no redirection, its words read by shlex, git first, with no option but ``-C``."""
    if before not in READ_SEPARATORS or after not in READ_SEPARATORS:
        return False
    if _expands_or_redirects(segment):
        return False
    try:
        words = shlex.split(segment)
    except ValueError:
        return False
    if not words or Path(words[0]).name != "git":
        return False
    rest, i = words[1:], 0
    while i < len(rest) and rest[i].startswith("-"):
        if rest[i] == "-C" and i + 1 < len(rest):
            i += 2
        elif rest[i] in {"--no-pager", "-P"}:
            i += 1
        else:
            return False
    if i >= len(rest):
        return False
    sub, args = rest[i], rest[i + 1:]
    named = [j for j, a in enumerate(args) if "hookspath" in a.casefold()]
    if sub == "commit":
        return all(_value_of(args, j, ("-m", "--message")) for j in named)
    if sub == "log":
        return all(_value_of(args, j, ("-S", "-G")) for j in named)
    if sub == "grep":
        return not any(a.startswith(("-O", "--open-files-in-pager")) for a in args)
    if sub != "config":
        return False
    flags = [a for a in args if a.startswith("-")]
    reads = [f for f in flags if f in {"--get", "--get-all", "--get-regexp"}]
    if len(reads) > 1 or any(f not in CONFIG_READ_SHAPE_FLAGS and f not in reads
                             for f in flags):
        return False
    return len([a for a in args if not a.startswith("-")]) == 1


def _old_words(segment: str) -> list[str]:
    words = segment.strip().split()
    while words and (ENV_ASSIGN.match(words[0]) or words[0] in OLD_WRAPPERS):
        words.pop(0)
    return words


def _old_split(segment: str, exported: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """A segment's environment (``exported``, then its own leading ``X=y``) and its words,
    quotes dropped, wrappers (``env``, ``sudo`` …) taken off."""
    env = dict(exported)
    words = [_unquote(w) for w in segment.strip().split()]
    while words and (ENV_ASSIGN.match(words[0]) or words[0] in OLD_WRAPPERS):
        if ENV_ASSIGN.match(words[0]):
            key, _, value = words[0].partition("=")
            env[key] = value
        words.pop(0)
    return env, words


def _old_git_parse(rest: list[str]) -> dict:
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


def _old_pushes_to_books(start: Path | None, git_dir: Path | None, remote: str | None) -> bool:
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


def _old_git_reason(env: dict[str, str], rest: list[str], here: Path | None, role: str,
                    read_ok: bool = False) -> str | None:
    """The guard's checks on one git command run in ``here``."""
    call = _old_git_parse(rest)
    sub = call["sub"]
    if any("hookspath" in w.casefold() for w in rest) and not read_ok:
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
        if _old_pushes_to_books(start, gd, remote):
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


def _old_bash_reason(command: str, role: str, cwd: Path | None = None,
                     narrow: bool = False) -> str | None:
    if AUDIT_TEXT.search(command):
        return AUDIT_REASON
    for segment in OLD_SEGMENT_SPLIT.split(command):
        words = _old_words(segment)
        if words and (reason := _audit_bash_reason(words[0], words[1:])):
            return reason
    if KEY_NAME.search(command):
        return "API keys reach a worktree only when the master links .env in after the maintainer's yes for a paid run."
    exported: dict[str, str] = {}
    here = cwd
    seps = OLD_SEGMENT_SPLIT.findall(command)  # seps[k - 1] before segment k, seps[k] after
    for k, segment in enumerate(OLD_SEGMENT_SPLIT.split(command)):
        read_ok = narrow and "hookspath" in segment.casefold() and _hooks_path_read(
            segment, seps[k - 1] if k else None, seps[k] if k < len(seps) else None)
        env, words = _old_split(segment, exported)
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
        if _is_git(head) and (reason := _old_git_reason(env, rest, here, role, read_ok)):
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


def bash_reason(command: str, role: str, cwd: Path | None = None, depth: int = 0,
                state: dict | None = None) -> str | None:
    """Why ``command``, run in ``cwd``, is refused, or None: refused when the 88b6c4b checks
    or the new ones refuse it. ``sh -c '…'``, ``eval`` and a configured shell alias are
    checked again, both ways, as commands of their own, ``depth`` deep."""
    state = {} if state is None else state
    new, parsed = _new_reason(command, role, cwd, depth, state)
    return _old_bash_reason(command, role, cwd, narrow=parsed) or new


def _body_reason(body: str, role: str, here: Path | None, depth: int, state: dict) -> str | None:
    """A heredoc's body, checked as commands; when a quote in it runs on (``Don't``), line
    by line, each line that is itself unbalanced left to the 88b6c4b checks."""
    if depth >= MAX_DEPTH:
        return NEST_REASON
    reason, parsed = _new_reason(body, role, here, depth + 1, state)
    if reason or parsed:
        return reason
    for line in body.splitlines():
        if reason := _new_reason(line, role, here, depth + 1, state)[0]:
            return reason
    return None


def _expand(word: str, env: dict[str, str]) -> str:
    """``$X`` and ``${X}`` in ``word`` from the variables this command set."""
    return re.sub(r"\$\{?([A-Za-z_]\w*)\}?", lambda m: env.get(m[1], m[0]), word)


def _books_git_value(env: dict[str, str], before: dict[str, str]) -> bool:
    """A variable set here (other than ``GIT_DIR``, which the git checks read) names
    grabar-books' ``.git/`` or ``.githooks/``."""
    return any(k != "GIT_DIR" and before.get(k) != v and BOOKS_GIT_TEXT.search(v)
               for k, v in env.items())


def _new_reason(command: str, role: str, cwd: Path | None, depth: int,
                state: dict) -> tuple[str | None, bool]:
    """The checks on ``_segments``' reading of ``command``, and whether it read it to the
    end. When it didn't (a quote, ``$(`` or heredoc left open), its refusals still count,
    and ``bash_reason`` leaves every hooksPath mention to the 88b6c4b checks."""
    segments, parsed = _segments(command)
    return _new_segments_reason(command, segments, role, cwd, depth, state), parsed


def _new_segments_reason(command: str, segments: list[str], role: str, cwd: Path | None,
                         depth: int, state: dict) -> str | None:
    if AUDIT_TEXT.search(command):  # the whole text: a heredoc that writes a script too
        return AUDIT_REASON
    for segment in segments:
        if isinstance(segment, Body):
            continue  # checked in place, below
        words = _split(segment, {})[1]
        if words and (reason := _audit_bash_reason(words[0], words[1:])):
            return reason
    if KEY_NAME.search(command):
        return "API keys reach a worktree only when the master links .env in after the maintainer's yes for a paid run."
    exported: dict[str, str] = {}
    here = cwd
    pushed: list[Path | None] = []
    for segment in segments:
        if isinstance(segment, Body):
            if reason := _body_reason(segment, role, here, depth, state):
                return reason
            continue
        env, words = _split(segment, exported)
        if any(k.startswith("GIT_CONFIG") and "hookspath" in v.casefold() for k, v in env.items()):
            return HOOKS_PATH_REASON
        if _books_git_value(env, exported):
            return BOOKS_GIT_REASON
        if not words:
            exported = env  # a bare ``X=y``
            continue
        if (inner := _inner_command(words)) is not None:
            if depth >= MAX_DEPTH:
                return NEST_REASON
            if reason := bash_reason(inner, role, here, depth + 1, state):
                return reason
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
            before = dict(exported)
            for w in rest:
                if ENV_ASSIGN.match(w):
                    key, _, value = w.partition("=")
                    exported[key] = value
            if any(k.startswith("GIT_CONFIG") and "hookspath" in v.casefold()
                   for k, v in exported.items()):
                return HOOKS_PATH_REASON
            if _books_git_value(exported, before):
                return BOOKS_GIT_REASON
        if head in {"cd", "pushd"}:
            args = [w for w in rest if not w.startswith("-") or w == "-"]
            target = args[0] if args else ("~" if head == "cd" else "-")  # bare pushd: a swap
            if head == "pushd":
                pushed.append(here)
            here = None if target == "-" or target[:1] in "+-" else _resolve_dir(target, here)
        if head == "popd":
            here = pushed.pop() if pushed else None
        if _is_git(head) and (isinstance(segment, Host)
                              or _expands_or_redirects(segment, redirects=False)):
            git_sub = _git_parse(rest)["sub"]
            if git_sub == "push" or (git_sub and git_sub not in GIT_BUILTINS):  # or an alias
                return PUSH_EXPANSION_REASON
        if _is_git(head) and (reason := _git_reason(env, rest, here, role, depth, state)):
            return reason
        if reason := _publish_reason(words, here):
            return reason
        # A tripwire on grabar-books' gate: its .git/ or .githooks/ named in a word, its
        # variables expanded, or reached from inside the repo (``cd ../grabar-books && rm
        # .githooks/pre-push``). Assignments were checked above, ``GIT_DIR`` left to git.
        expanded = [_expand(w, env) for w in words] if head != "export" else []
        if any(BOOKS_GIT_TEXT.search(w) for w in expanded) or (
            any(DOT_GIT_WORD.search(w) for w in expanded) and _is_books_repo(here, None)
        ):
            return BOOKS_GIT_REASON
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


def books_write_reason(path: str, cwd: Path) -> str | None:
    """A file tool's write into grabar-books: the path, through symlinks and ``..``, is in
    a repo that ``_is_books_repo`` names, judged from its nearest existing folder."""
    folder = _resolve(path, cwd)
    while not folder.is_dir() and folder.parent != folder:
        folder = folder.parent
    return BOOKS_WRITE_REASON if _is_books_repo(folder, None) else None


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
        if not reason and path and tool in {"Edit", "Write", "MultiEdit", "NotebookEdit"}:
            reason = books_write_reason(path, cwd)
    if reason:
        print(f"Blocked by the grabar-{role} guard: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
