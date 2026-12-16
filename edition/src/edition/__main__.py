"""``python -m edition build OUT --edition ID (--export DIR | --draft-book MD --certainty JSON)``

Builds an edition from a release of the default source and writes its tables and reader
files into OUT, a new folder (``edition.bundle``). Run from the repository root
(``uv run python -m edition build …``); the layout, the region store, the sections and
the sources default to their committed paths.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
from pathlib import Path

from . import build, bundle, layout, release, sources, units


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _commit() -> str | None:
    """The checkout's commit, ``-dirty`` when tracked files differ from it."""
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return head + ("-dirty" if dirty else "")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m edition", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build an edition and write its bundle")
    b.add_argument("out", type=Path, help="a new folder for the bundle")
    b.add_argument("--edition", required=True, help="the edition's id, e.g. reading-0")
    src = b.add_mutually_exclusive_group(required=True)
    src.add_argument("--export", type=Path, help="a labeler export folder")
    src.add_argument("--draft-book", type=Path, help="corpus/book.grabar.draft.md")
    b.add_argument("--certainty", type=Path, help="the draft book's certainty.json")
    b.add_argument("--layout-dir", type=Path, default=Path("data/verified_lines"))
    b.add_argument("--regions-dir", type=Path, default=Path("data/regions"),
                   help="the region store, for lines a release moved to another region")
    b.add_argument("--sections", type=Path, default=Path("data/sections/sections.csv"))
    b.add_argument("--sources", type=Path, default=Path("data/edition/sources.json"))
    args = ap.parse_args(argv)

    try:
        srcs = sources.load(args.sources)
        source = sources.default(srcs)
        if args.export:
            rel = release.from_export(args.export)
        else:
            if not args.certainty:
                ap.error("--draft-book needs --certainty")
            rel = release.from_draft_book(args.draft_book, args.certainty, source["layout"])
        lay = layout.load(args.layout_dir, source["layout"])
        unit_list, members = units.load(args.sections, lay.book_order())
        ed = build.build(args.edition, source, lay, rel, unit_list, members,
                         layout.RegionStore(args.regions_dir))
        # a moved line's region id is its boundary's hash, so the release pins it
        inputs = {
            "release": rel.sha256,
            "layout": lay.sha256,
            "sections": _sha_file(args.sections),
            "sources": _sha_file(args.sources),
        }
        rep = bundle.write(ed, args.out, _commit(), inputs)
    except (sources.SourceError, release.ReleaseError, layout.LayoutError, units.UnitError,
            build.BuildError, bundle.BundleError) as e:
        raise SystemExit(f"error: {e}") from None
    print(f"edition {rep['edition']} from {rep['release']}: {rep['readings']} readings, "
          f"{rep['lines_read']:,} lines, {rep['characters']:,} characters -> {args.out}")
    for uid, w in rep["without_text"].items():
        print(f"  {uid}: {w['lines']} lines without text ({w['first']}–{w['last']})")
    if rep["moved"]:
        print(f"  {len(rep['moved'])} lines boxed on the release's region, not the layout's")


if __name__ == "__main__":
    main()
