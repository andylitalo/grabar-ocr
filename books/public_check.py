"""The guard on grabar-books: what a public tree may hold (docs/backlog/multi_book_repo.md,
"The guard", rules 1–8; MR-7).

A push to grabar-books publishes, so this runs before one. It checks a tree and names
each failure; it exits non-zero when there is any:

    python -m books.public_check STAGED_DIR                 # a staged copy (books.publish)
    python -m books.public_check --range A..B --repo R      # every commit in a range
    python -m books.public_check --pre-push origin --repo R # git's pre-push lines on stdin
    ... --no-private                                        # the Action: rule 7 skipped

A git tree is read as committed, commit by commit, so a gitignored file is never read and a
file added then deleted inside the range is still caught. Without ``--no-private`` it
refuses to run unless ``grabar-ocr-private`` is cloned beside the code checkout (or where
``GRABAR_OCR_PRIVATE`` points). Rules 2 and 3 read the registry from the code repo's
``origin/main`` (``git show origin/main:books/books.toml``), never from a working tree, so
an uncommitted edit to a root can't pass rule 3; ``--registry`` names a file instead.

A tree fails when:

1. its top level holds anything but ``TOP_FILES`` and ``TOP_DIRS``;
2. ``books/<id>/`` names a book the registry doesn't have (or ``books/`` holds a file);
3. that book's registry ``root`` isn't ``../grabar-books/books/<id>``, its licence isn't
   cleared with ``CC BY-NC 4.0``, or its ``status`` is ``research``;
4. the folder lacks a ``BOOK.toml`` whose ``id`` is ``<id>``, or a ``LICENSE`` with the
   top-level one's bytes;
5. a file is an answer by its place (a folder in ``ANSWER_DIRS`` anywhere, or
   ``books/<id>/audit/``), its name (``PRIVATE_FILES``) or its content (a JSON or JSONL
   header whose ``format`` is the private export's or the audit seed's);
6. a file is an image, a PDF or binary (``BINARY_SUFFIXES``, bytes that aren't UTF-8, or a
   symlink or submodule), or over ``MAX_BYTES``;
7. a file has the sha256 of a non-empty file in the private clone, outside its ``audit/``
   folders (never opened) and the publishing book's own ``books/<id>/release/``;
8. the book has no final release (``data/corrections/<layout>/``, every page file's header
   ``release.kind`` final) and a file would show its line groups or its engines' readings:
   the groups' or a labeler bundle's format, any record with a ``group`` key, the draft's
   flag ``⚑`` or its engines' line (``↳ tess: …``).

Stdlib only, like the rest of ``books/``: the constants the labeler, ``grabar_shared`` and
``dev/ocr_eval`` define are written out here, and ``tests/test_public_check.py`` pins them
to their sources.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import CODE_ROOT

# Rule 1: the top level of grabar-books (the Action's .github/ allowed: MR-8).
TOP_FILES = frozenset({"LICENSE", "README.md", ".gitignore", ".gitattributes"})
TOP_DIRS = frozenset({".githooks", ".github", "books"})
# Rule 3.
PUBLIC_ROOT = "../grabar-books/books/{id}"
CLEARED = "cleared"
TERMS = "CC BY-NC 4.0"
RESEARCH = "research"
# Rule 4.
BOOK_FILE = "BOOK.toml"
LICENSE = "LICENSE"
# Rule 5. data/audit/ (the audit plan, public for the Տօնացոյց) is allowed; a book's
# books/<id>/audit/ (the seed's place in the private repo) is not.
ANSWER_DIRS = frozenset({"transcriptions", "stale", "context_test", "labeler"})
AUDIT_DIR = "audit"
# labeler.export.PRIVATE_FILES and PRIVATE_FORMAT; grabar_shared.audit.SEED_FORMAT.
PRIVATE_FILES = frozenset({
    "release.json", "plants.jsonl", "audit.jsonl", "groups.jsonl", "gold.jsonl",
    "alerts.jsonl", "contributors.json", "practice_keys.jsonl", "practice.jsonl",
    "typo_marks.jsonl", "requeue.jsonl", "requeued_saves.jsonl", "agreements.jsonl",
})
PRIVATE_FORMAT = "grabar-ocr labeler private export"
SEED_FORMAT = "grabar-ocr audit seed"
# Rule 6 (decision 5; the largest committed data file of either book is 3.4 MB).
BINARY_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".pdf", ".gz",
                             ".zip", ".npy", ".pt"})
MAX_BYTES = 10_000_000
# Rule 7: the private repo's own folders that are never hashed.
PRIVATE_SKIP = frozenset({".git", AUDIT_DIR})
# Rule 8 (R1). dev.ocr_eval.gemini_engine.FORMAT; labeler.bundle.FORMAT;
# labeler.export.FORMAT, the public export's page files.
GROUPS_FORMAT = "grabar-ocr gemini-engine groups"
BUNDLE_FORMAT = "labeler-seed"
CORRECTIONS_FORMAT = "grabar-ocr corrections"
FINAL = "final"
FLAG = "⚑"
ENGINE_LINE = re.compile(r"↳\s*[\w.-]+:")

REGISTRY_PATH = "books/books.toml"
REGISTRY_REV = "origin/main"
PRIVATE_ENV = "GRABAR_OCR_PRIVATE"
ZERO = re.compile(r"^0+$")


class CheckError(RuntimeError):
    """The check can't run: no private clone, no registry, a git command that failed."""


# --- the registry -------------------------------------------------------------------


def load_registry(text: str) -> dict[str, dict]:
    return tomllib.loads(text)


def registry_at(rev: str = REGISTRY_REV, code: Path = CODE_ROOT) -> dict[str, dict]:
    """The registry as committed at ``rev`` of the code repo (default ``origin/main``)."""
    try:
        text = _git(code, "show", f"{rev}:{REGISTRY_PATH}").decode("utf-8")
    except CheckError as e:
        raise CheckError(f"no registry at {rev} in {code}: {e}") from None
    return load_registry(text)


def registry_problems(book_id: str, registry: dict[str, dict]) -> list[str]:
    """Rules 2 and 3, which read only the registry: may ``book_id`` be public?"""
    where = f"books/{book_id}"
    entry = registry.get(book_id)
    if entry is None:
        return [f"rule 2: {where}: no book {book_id!r} in the registry"]
    out = []
    root, want = entry.get("root"), PUBLIC_ROOT.format(id=book_id)
    if not isinstance(root, str) or posixpath.normpath(root) != want:
        out.append(f"rule 3: {where}: its registry root is {root!r}, not {want!r}")
    licence = entry.get("licence") or {}
    if licence.get("state") != CLEARED:
        out.append(f"rule 3: {where}: its licence is {licence.get('state')!r}, not {CLEARED!r}")
    if licence.get("terms") != TERMS:
        out.append(f"rule 3: {where}: its licence terms are {licence.get('terms')!r}, not {TERMS!r}")
    if entry.get("status") == RESEARCH:
        out.append(f"rule 3: {where}: its status is {RESEARCH!r}")
    return out


# --- what a file holds ---------------------------------------------------------------


@dataclass(frozen=True)
class Facts:
    """What the rules ask of one file's bytes."""

    size: int
    sha256: str
    text: bool  # UTF-8
    formats: frozenset[str]  # its header's ``format``: the whole document's, or line 1's
    release_kind: str | None  # its header's ``release.kind``
    group: bool  # a record holds a ``group`` key, at any depth
    flag: bool  # the draft's flag mark
    engines: bool  # the draft's engines' line


def _headers(text: str) -> tuple[list[object], list[dict]]:
    """The parsed records of a JSON or JSONL text (the whole document, else each line that
    parses), and its header candidates (the document, the first line)."""
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None
    else:
        return [doc], [doc] if isinstance(doc, dict) else []
    records: list[object] = []
    heads: list[dict] = []
    first = True
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            first = False
            continue
        records.append(rec)
        if first and isinstance(rec, dict):
            heads.append(rec)
        first = False
    return records, heads


def _has_key(obj: object, key: str) -> bool:
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            if key in o:
                return True
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)
    return False


def facts(data: bytes) -> Facts:
    sha = hashlib.sha256(data).hexdigest()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return Facts(len(data), sha, False, frozenset(), None, False, False, False)
    formats: set[str] = set()
    kind = None
    group = False
    if "format" in text or "group" in text:
        records, heads = _headers(text)
        for h in heads:
            if isinstance(h.get("format"), str):
                formats.add(h["format"])
            if kind is None and isinstance(h.get("release"), dict):
                k = h["release"].get("kind")
                kind = k if isinstance(k, str) else None
        group = "group" in text and any(_has_key(r, "group") for r in records)
    return Facts(len(data), sha, True, frozenset(formats), kind, group, FLAG in text,
                 bool(ENGINE_LINE.search(text)))


# --- trees --------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    path: str  # posix, from the tree's top
    key: str  # what ``Tree.read`` and the facts cache take
    regular: bool = True  # False: a symlink or a submodule


class Tree:
    """The files of one tree, read on demand, their facts cached by ``key``."""

    name: str

    def entries(self) -> list[Entry]:
        raise NotImplementedError

    def read(self, key: str) -> bytes:
        raise NotImplementedError


class DirTree(Tree):
    """A directory on disk (a staged copy). A ``.git`` at its top is left out."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.name = str(root)

    def entries(self) -> list[Entry]:
        out = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            here = Path(dirpath)
            if here == self.root and ".git" in dirnames:
                dirnames.remove(".git")
            links = [d for d in dirnames if (here / d).is_symlink()]
            for name in sorted(filenames + links):
                p = here / name
                rel = p.relative_to(self.root).as_posix()
                out.append(Entry(rel, str(p), p.is_file() and not p.is_symlink()))
        return sorted(out, key=lambda e: e.path)

    def read(self, key: str) -> bytes:
        return Path(key).read_bytes()


class Git:
    """One repo's git, with a ``cat-file --batch`` reader kept open."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self._batch: subprocess.Popen | None = None

    def run(self, *args: str) -> bytes:
        return _git(self.repo, *args)

    def blob(self, sha: str) -> bytes:
        if self._batch is None:
            self._batch = subprocess.Popen(
                ["git", "-C", str(self.repo), "cat-file", "--batch"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        assert self._batch.stdin and self._batch.stdout
        self._batch.stdin.write(sha.encode() + b"\n")
        self._batch.stdin.flush()
        head = self._batch.stdout.readline().split()
        if len(head) != 3:
            raise CheckError(f"{self.repo}: no object {sha}")
        data = self._batch.stdout.read(int(head[2]))
        self._batch.stdout.read(1)  # the newline after each object
        return data

    def close(self) -> None:
        if self._batch is not None:
            assert self._batch.stdin
            self._batch.stdin.close()
            self._batch.wait()
            self._batch = None


class GitTree(Tree):
    """A commit's tree, as committed (``git ls-tree -r``), or one folder of it."""

    def __init__(self, git: Git, commit: str, folder: str = "") -> None:
        self.git, self.commit, self.folder = git, commit, folder.strip("/")
        self.name = f"{commit[:12]}" + (f":{self.folder}" if self.folder else "")

    def entries(self) -> list[Entry]:
        spec = f"{self.commit}:{self.folder}" if self.folder else f"{self.commit}^{{tree}}"
        out = []
        for row in self.git.run("ls-tree", "-r", "-z", spec).split(b"\0"):
            if not row:
                continue
            meta, path = row.split(b"\t", 1)
            mode, kind, sha = meta.decode().split()
            out.append(Entry(path.decode("utf-8", "surrogateescape"), sha,
                             kind == "blob" and mode in ("100644", "100755")))
        return out

    def read(self, key: str) -> bytes:
        return self.git.blob(key)


# --- the private clone (rule 7) -----------------------------------------------------


def private_root(given: Path | None = None, env: dict[str, str] | None = None) -> Path:
    """The private clone: ``given``, else ``GRABAR_OCR_PRIVATE`` (a relative path taken
    from the code checkout), else ``grabar-ocr-private`` beside the code checkout. Refuses
    when it isn't a git clone."""
    env = os.environ if env is None else env
    root = given or (CODE_ROOT / Path(env.get(PRIVATE_ENV) or CODE_ROOT.parent
                                      / "grabar-ocr-private").expanduser())
    root = root.resolve()
    if not (root / ".git").exists():
        raise CheckError(
            f"no private clone at {root}: clone grabar-ocr-private beside the code "
            f"checkout (or set {PRIVATE_ENV}); only the Action runs --no-private")
    return root


class PrivateIndex:
    """The private clone's non-empty files by size, hashed only when a public file has
    their size. Folders named ``audit`` (the repo's and each book's) and ``.git`` are
    pruned before they are entered: never listed, never opened."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.by_size: dict[int, list[Path]] = {}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.casefold() not in PRIVATE_SKIP]
            for name in filenames:
                p = Path(dirpath) / name
                if p.is_symlink() or not p.is_file():
                    continue
                size = p.stat().st_size
                if size:
                    self.by_size.setdefault(size, []).append(p)
        self._sha: dict[Path, str] = {}

    def matches(self, f: Facts, skip: Iterable[str] = ()) -> list[str]:
        """The private files with ``f``'s bytes, outside each ``books/<id>/release/`` of
        ``skip`` (the books being published)."""
        if not f.size:
            return []
        skipped = [self.root / "books" / b / "release" for b in skip]
        out = []
        for p in self.by_size.get(f.size, ()):
            if any(p.is_relative_to(s) for s in skipped):
                continue
            if p not in self._sha:
                self._sha[p] = hashlib.sha256(p.read_bytes()).hexdigest()
            if self._sha[p] == f.sha256:
                out.append(p.relative_to(self.root).as_posix())
        return out


# --- the rules ----------------------------------------------------------------------


@dataclass
class Checker:
    """Runs the rules on trees; ``private`` None is ``--no-private`` (rule 7 skipped)."""

    registry: dict[str, dict]
    private: PrivateIndex | None
    cache: dict[str, Facts] = field(default_factory=dict)

    def facts_of(self, tree: Tree, e: Entry) -> Facts:
        if e.key not in self.cache:
            self.cache[e.key] = facts(tree.read(e.key))
        return self.cache[e.key]

    def check(self, tree: Tree) -> list[str]:
        entries = tree.entries()
        regular = [e for e in entries if e.regular]
        by_path = {e.path: e for e in regular}
        out: list[str] = []
        book_ids = sorted({PurePosixPath(e.path).parts[1] for e in entries
                           if len(PurePosixPath(e.path).parts) > 2
                           and PurePosixPath(e.path).parts[0] == "books"})
        # 1
        for e in entries:
            parts = PurePosixPath(e.path).parts
            if (len(parts) == 1 and parts[0] not in TOP_FILES) or (
                    len(parts) > 1 and parts[0] not in TOP_DIRS):
                out.append(f"rule 1: {e.path}: not allowed at grabar-books' top level")
        # 2, 3, 4
        for e in entries:
            parts = PurePosixPath(e.path).parts
            if len(parts) == 2 and parts[0] == "books":
                out.append(f"rule 2: {e.path}: books/ holds only books' folders")
        top_licence = by_path.get(LICENSE)
        finals = {}
        for b in book_ids:
            out += registry_problems(b, self.registry)
            where = f"books/{b}"
            meta = by_path.get(f"{where}/{BOOK_FILE}")
            if meta is None:
                out.append(f"rule 4: {where}: no {BOOK_FILE}")
            else:
                try:
                    got = tomllib.loads(tree.read(meta.key).decode("utf-8")).get("id")
                except (UnicodeDecodeError, tomllib.TOMLDecodeError) as err:
                    got = f"unreadable ({err})"
                if got != b:
                    out.append(f"rule 4: {where}/{BOOK_FILE}: its id is {got!r}, not {b!r}")
            lic = by_path.get(f"{where}/{LICENSE}")
            if lic is None:
                out.append(f"rule 4: {where}: no {LICENSE}")
            elif top_licence is None:
                out.append(f"rule 4: {where}/{LICENSE}: no top-level {LICENSE} to match")
            elif self.facts_of(tree, lic).sha256 != self.facts_of(tree, top_licence).sha256:
                out.append(f"rule 4: {where}/{LICENSE}: not the top-level {LICENSE}'s bytes")
            finals[b] = self.has_final(tree, b, by_path)
        # 5, 6, 7, 8: each file
        for e in entries:
            out += self.file_problems(tree, e, finals, book_ids)
        return out

    def has_final(self, tree: Tree, book_id: str, by_path: dict[str, Entry]) -> bool:
        """The book's folder holds its public export with every page file's header a final
        release (rule 8). A book the registry doesn't have has none."""
        layout = (self.registry.get(book_id) or {}).get("layout")
        if not isinstance(layout, str):
            return False
        folder = f"books/{book_id}/data/corrections/{layout}/"
        pages = [e for p, e in by_path.items() if p.startswith(folder)
                 and re.fullmatch(r"page_[^/]+\.jsonl", p[len(folder):])]
        return bool(pages) and all(
            CORRECTIONS_FORMAT in (f := self.facts_of(tree, e)).formats
            and f.release_kind == FINAL for e in pages)

    def file_problems(self, tree: Tree, e: Entry, finals: dict[str, bool],
                      publishing: Iterable[str] = ()) -> list[str]:
        out = []
        p = PurePosixPath(e.path)
        folders = [x.casefold() for x in p.parts[:-1]]
        # 5: by place and by name
        if hit := sorted(ANSWER_DIRS & set(folders)):
            out.append(f"rule 5: {e.path}: in a folder named {hit[0]!r} (answers)")
        if len(folders) >= 3 and folders[0] == "books" and folders[2] == AUDIT_DIR:
            out.append(f"rule 5: {e.path}: in books/<id>/audit/ (the audit seed's place)")
        if p.name.casefold() in PRIVATE_FILES:
            out.append(f"rule 5: {e.path}: named as a private export file")
        # 6
        if not e.regular:
            out.append(f"rule 6: {e.path}: a symlink or a submodule, not a file")
            return out
        if p.suffix.casefold() in BINARY_SUFFIXES:
            out.append(f"rule 6: {e.path}: an image, a PDF or binary ({p.suffix})")
        f = self.facts_of(tree, e)
        if not f.text:
            out.append(f"rule 6: {e.path}: bytes that aren't UTF-8")
        if f.size > MAX_BYTES:
            out.append(f"rule 6: {e.path}: {f.size:,} bytes, over {MAX_BYTES:,}")
        # 5: by content
        for fmt in sorted(f.formats & {PRIVATE_FORMAT, SEED_FORMAT}):
            out.append(f"rule 5: {e.path}: a {fmt!r} file")
        # 7
        if self.private is not None and (same := self.private.matches(f, publishing)):
            out.append(f"rule 7: {e.path}: the bytes of the private repo's {same[0]}")
        # 8
        book = p.parts[1] if len(p.parts) > 2 and p.parts[0] == "books" else None
        if book is not None and not finals.get(book, False):
            out += [f"rule 8: {e.path}: {why}, and {book} has no final release"
                    for why in carriers(f)]
        return out


def carriers(f: Facts) -> list[str]:
    """What in a file would show its book's line groups or its engines' readings (rule 8)."""
    out = [f"a {fmt!r} file" for fmt in sorted(f.formats & {GROUPS_FORMAT, BUNDLE_FORMAT})]
    if f.group:
        out.append("a record with a 'group' key")
    if f.flag:
        out.append(f"the draft's flag {FLAG}")
    if f.engines:
        out.append("the draft's engines' line (↳ …:)")
    return out


# --- git ranges ---------------------------------------------------------------------


def _git(repo: Path, *args: str) -> bytes:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if r.returncode:
        raise CheckError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


def range_commits(git: Git, revs: list[str]) -> list[str]:
    """Every commit ``git rev-list`` names for ``revs`` (``A..B``, ``B --not A``), oldest
    first."""
    return git.run("rev-list", "--reverse", *revs).decode().split()


def pushed_commits(git: Git, remote: str, lines: Iterable[str]) -> list[str]:
    """Every commit a push would send, from git's pre-push lines (``<local ref> <local sha>
    <remote ref> <remote sha>``): each ref's commits not on the remote already. A deleted
    ref sends none."""
    seen: dict[str, None] = {}
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        _, local, _, theirs = parts
        if ZERO.match(local):
            continue
        revs = [local, "--not", f"--remotes={remote}"]
        if not ZERO.match(theirs) and subprocess.run(
                ["git", "-C", str(git.repo), "cat-file", "-e", f"{theirs}^{{commit}}"],
                capture_output=True).returncode == 0:
            revs.append(theirs)
        for c in range_commits(git, revs):
            seen.setdefault(c, None)
    return list(seen)


def check_commits(checker: Checker, git: Git, commits: list[str]) -> list[str]:
    out = []
    for c in commits:
        out += [f"{c[:12]}: {msg}" for msg in checker.check(GitTree(git, c))]
    return out


# --- the command --------------------------------------------------------------------


def make_checker(no_private: bool, private: Path | None, registry: dict[str, dict]) -> Checker:
    return Checker(registry, None if no_private else PrivateIndex(private_root(private)))


def registry_from_args(args: argparse.Namespace) -> dict[str, dict]:
    if args.registry:
        return load_registry(Path(args.registry).read_text(encoding="utf-8"))
    return registry_at(args.registry_rev, Path(args.code))


def add_registry_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--registry", type=Path,
                    help="read the registry from this file, not from the code repo's git")
    ap.add_argument("--registry-rev", default=REGISTRY_REV,
                    help=f"the code repo's revision to read {REGISTRY_PATH} at (default %(default)s)")
    ap.add_argument("--code", type=Path, default=CODE_ROOT,
                    help="the code checkout whose git the registry is read from (default this one)")


def main(argv: list[str] | None = None, stdin: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m books.public_check",
                                 description=__doc__.split("\n\n")[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("tree", nargs="?", type=Path, help="a directory: a staged copy")
    what.add_argument("--range", nargs="+", metavar="REV",
                      help="every commit git rev-list names (A..B)")
    what.add_argument("--pre-push", metavar="REMOTE",
                      help="the pre-push hook: git's ref lines on stdin")
    ap.add_argument("--repo", type=Path, default=Path("."),
                    help="the grabar-books checkout, for --range and --pre-push")
    ap.add_argument("--no-private", action="store_true",
                    help="the Action's mode: no private clone, rule 7 skipped")
    ap.add_argument("--private", type=Path, help="the private clone (default beside the code)")
    add_registry_args(ap)
    args = ap.parse_args(argv)
    try:
        registry = registry_from_args(args)
        checker = make_checker(args.no_private, args.private, registry)
        if args.tree is not None:
            problems = checker.check(DirTree(args.tree.resolve()))
            checked = str(args.tree)
        else:
            git = Git(args.repo.resolve())
            try:
                if args.range:
                    commits = range_commits(git, args.range)
                else:
                    commits = pushed_commits(git, args.pre_push,
                                             sys.stdin if stdin is None else stdin)
                problems = check_commits(checker, git, commits)
            finally:
                git.close()
            checked = f"{len(commits)} commit(s)"
    except CheckError as e:
        print(f"public_check: refused: {e}", file=sys.stderr)
        return 2
    mode = " (--no-private: rule 7 skipped)" if args.no_private else ""
    for msg in problems:
        print(msg, file=sys.stderr)
    if problems:
        print(f"public_check: {len(problems)} failure(s) in {checked}{mode}", file=sys.stderr)
        return 1
    print(f"public_check: {checked} pass{mode}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

