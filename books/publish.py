"""Copy a book into a grabar-books checkout: the one road into the public repo
(docs/backlog/multi_book_repo.md, "The guard" and D1).

    python -m books.publish chashots --from ../grabar-chashots           # a dry run
    python -m books.publish chashots --from ../grabar-chashots --write   # writes books/chashots/

In this order:

1. rules 2 and 3 (``public_check.registry_problems``) on the registry as the pre-push hook
   reads it, the code repo's ``origin/main``, before anything is read or copied;
2. a staged scratch copy: the grabar-books checkout's own files outside ``books/`` at its
   HEAD, and ``books/<id>/``, the files the source root tracks at its HEAD (as committed,
   so nothing uncommitted or gitignored is copied), with a ``BOOK.toml`` (its id and the
   code commit) and the top-level ``LICENSE``. While the book has no final release, what
   rule 8 refuses is left out, each file named;
3. the tree rules on the staged copy, with the private clone (it refuses to run without
   one);
4. with ``--write`` only, ``books/<id>/`` in the checkout replaced by the staged one: the
   folder's tracked files that the copy no longer has are removed, and it refuses a folder
   with uncommitted changes. It never commits or pushes: the maintainer commits, naming the
   source head and the code commit it prints, and pushes through the hook.

The source is ``--from``, else the book's root (``GRABAR_BOOK_ROOT`` moves it, as for any
tool); a root that is the destination is refused.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from . import CODE_ROOT, current
from .public_check import (
    BOOK_FILE,
    LICENSE,
    Checker,
    CheckError,
    DirTree,
    Git,
    GitTree,
    PrivateIndex,
    add_registry_args,
    carriers,
    private_root,
    registry_from_args,
    registry_problems,
)

DEST = CODE_ROOT.parent / "grabar-books"


def book_toml(book_id: str, code_commit: str) -> bytes:
    return (f'# Written by grabar-ocr books/publish.py.\nid = "{book_id}"\n'
            f'code_commit = "{code_commit}"  # the grabar-ocr commit it was last written from\n'
            ).encode()


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _rev(git: Git, rev: str = "HEAD") -> str:
    return git.run("rev-parse", "--verify", f"{rev}^{{commit}}").decode().strip()


class Publish:
    """One book's copy, staged and checked; ``write`` puts it in the checkout."""

    def __init__(self, book_id: str, source: Path, dest: Path, registry: dict[str, dict],
                 private: Path | None = None, code_commit: str | None = None) -> None:
        self.book_id, self.registry = book_id, registry
        self.problems = registry_problems(book_id, registry)
        if self.problems:  # rules 2 and 3: nothing is read or copied
            return
        self.source, self.dest = source.resolve(), dest.resolve()
        if self.source == (self.dest / "books" / book_id).resolve():
            raise CheckError(f"the source {self.source} is the destination: name the book's "
                             "data with --from or GRABAR_BOOK_ROOT")
        if not (self.dest / ".git").exists():
            raise CheckError(f"no grabar-books checkout at {self.dest}")
        self.private = PrivateIndex(private_root(private))
        src_git, self.dest_git = Git(self.source), Git(self.dest)
        try:
            self.head = _rev(src_git)
            prefix = src_git.run("rev-parse", "--show-prefix").decode().strip()
            self.source_tree = GitTree(src_git, self.head, prefix)
            try:
                self.dest_head = _rev(self.dest_git)
            except CheckError:
                raise CheckError(f"{self.dest} has no commit: grabar-books starts with its "
                                 "LICENSE, README and hook (D2)") from None
            self.code_commit = code_commit or _rev(Git(CODE_ROOT))
            self._stage(src_git)
        finally:
            src_git.close()
            self.dest_git.close()

    def _stage(self, src_git: Git) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix=f"publish-{self.book_id}-")
        self.staged = Path(self._tmp.name)
        folder = f"books/{self.book_id}"
        top = GitTree(self.dest_git, self.dest_head)
        top_files = {e.path: e for e in top.entries() if not e.path.startswith("books/")}
        for e in top_files.values():
            _write(self.staged / e.path, top.read(e.key))
        self.replaced = []
        self.files: list[str] = []
        entries = self.source_tree.entries()
        if odd := [e.path for e in entries if not e.regular]:
            self.problems = [f"rule 6: {folder}/{p}: a symlink or a submodule, not a file"
                             for p in odd]
            return
        for e in entries:
            if e.path in (BOOK_FILE, LICENSE):
                self.replaced.append(e.path)
                continue
            _write(self.staged / folder / e.path, self.source_tree.read(e.key))
            self.files.append(e.path)
        _write(self.staged / folder / BOOK_FILE, book_toml(self.book_id, self.code_commit))
        if LICENSE in top_files:
            _write(self.staged / folder / LICENSE, (self.staged / LICENSE).read_bytes())
        self.checker = Checker(self.registry, self.private)
        tree = DirTree(self.staged)
        by_path = {e.path: e for e in tree.entries() if e.regular}
        self.final = self.checker.has_final(tree, self.book_id, by_path)
        self.left_out: list[tuple[str, list[str]]] = []
        if not self.final:
            for path, e in by_path.items():
                if path.startswith(folder + "/") and (why := carriers(self.checker.facts_of(tree, e))):
                    Path(e.key).unlink()
                    self.left_out.append((path[len(folder) + 1:], why))
        self.problems = self.checker.check(DirTree(self.staged))

    def write(self) -> list[str]:
        """Replace ``books/<id>/`` in the checkout with the staged copy; the paths written."""
        folder = f"books/{self.book_id}"
        dirty = self.dest_git.run("status", "--porcelain", "--", folder).decode().strip()
        if dirty:
            raise CheckError(f"{self.dest / folder} has uncommitted changes: commit or "
                             "discard them first")
        staged = self.staged / folder
        new = {p.relative_to(staged).as_posix() for p in staged.rglob("*") if p.is_file()}
        tracked = self.dest_git.run("ls-files", "-z", "--", folder).decode().split("\0")
        for rel in (t[len(folder) + 1:] for t in tracked if t):
            if rel not in new:
                (self.dest / folder / rel).unlink(missing_ok=True)
        for dirpath, _, _ in sorted(os.walk(self.dest / folder), key=lambda w: -len(w[0])):
            if not os.listdir(dirpath):
                os.rmdir(dirpath)
        for rel in sorted(new):
            _write(self.dest / folder / rel, (staged / rel).read_bytes())
        return sorted(new)

    def close(self) -> None:
        if getattr(self, "_tmp", None) is not None:
            self._tmp.cleanup()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m books.publish",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("book", help="the book's id in the registry")
    ap.add_argument("--from", dest="source", type=Path,
                    help="the book's data (default its root, or GRABAR_BOOK_ROOT)")
    ap.add_argument("--to", dest="dest", type=Path, default=DEST,
                    help="the grabar-books checkout (default %(default)s)")
    ap.add_argument("--write", action="store_true",
                    help="write books/<id>/ into the checkout (default: a dry run)")
    ap.add_argument("--private", type=Path, help="the private clone (default beside the code)")
    ap.add_argument("--code-commit", help="the code commit BOOK.toml names (default HEAD)")
    add_registry_args(ap)
    args = ap.parse_args(argv)
    pub = None
    try:
        registry, registry_source = registry_from_args(args)
        source = args.source
        if source is None and not registry_problems(args.book, registry):
            env = {"GRABAR_BOOK": args.book}
            if os.environ.get("GRABAR_BOOK_ROOT"):
                env["GRABAR_BOOK_ROOT"] = os.environ["GRABAR_BOOK_ROOT"]
            source = current(env).root
        pub = Publish(args.book, source or Path("."), args.dest, registry, args.private,
                      args.code_commit)
        if pub.problems:
            for msg in pub.problems:
                print(msg, file=sys.stderr)
            print(f"publish: refused, {len(pub.problems)} failure(s); nothing written",
                  file=sys.stderr)
            return 1
        for path, why in pub.left_out:
            print(f"left out (rule 8): {path}: {'; '.join(why)}")
        if pub.replaced:
            print(f"replaced by publish's own: {', '.join(pub.replaced)}")
        where = pub.dest / "books" / args.book
        print(f"publish: {len(pub.files)} file(s) from {pub.source} at {pub.head}, "
              f"{len(pub.left_out)} left out; code {pub.code_commit}; final release: "
              f"{'yes' if pub.final else 'no'}; registry: {registry_source}")
        if not args.write:
            print(f"publish: dry run, the tree rules pass; --write puts it in {where}")
            return 0
        written = pub.write()
        print(f"publish: wrote {len(written)} file(s) to {where}; nothing committed or pushed. "
              f"Commit naming source {pub.head} and code {pub.code_commit}, then push "
              "through the hook.")
        return 0
    except CheckError as e:
        print(f"publish: refused: {e}", file=sys.stderr)
        return 2
    finally:
        if pub is not None:
            pub.close()


if __name__ == "__main__":
    sys.exit(main())
