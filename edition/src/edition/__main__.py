"""``python -m edition {build,join-candidates,join-sample,join-gate} … (--export DIR | --draft-book MD --certainty JSON)``,
``python -m edition images OUT --renders DIR`` and ``python -m edition serve BUNDLE``

- ``build OUT --edition ID``: builds an edition from a release of the default source and
  writes its tables and reader files into OUT, a new folder (``edition.bundle``).
- ``join-candidates OUT``: the line-end hyphens whose joined word is written whole
  nowhere else, for the maintainer to rule on (``candidates.html``, ``candidates.jsonl``).
- ``join-sample OUT --seed N``: the gate's sample of confirmed joins and unjoined line
  ends (``index.html``, ``sample.json``) and pages of paragraph breaks to look over
  (``paragraphs.html``).
- ``join-gate ANSWERS``: redraws the sample named in the answers file's header and
  scores the answers against it (the gate's result, from committed files).
- ``images OUT --renders DIR``: the reader's public page images, WebP at two widths, and
  their list (``edition.images``), into OUT, a new folder.
- ``serve BUNDLE --renders DIR``: the reader on this machine, on the build in BUNDLE, with
  a page from a second local origin that embeds it (``edition.serve``).

Run from the repository root (``uv run python -m edition …``); the layout, the region
store, the sections, the sources and the join rulings default to their committed paths.
``--vocab-dir`` (the join commands only, never the build; maintainer, 2026-12-16, C4) adds
a local copy of the Grabar Bible's chapter pages to the words that confirm a join; its
word list's sha256 is recorded in what they write. ``--renders`` points at the page
renders (``page_<N>/render.png``) the review pages crop.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from . import build, bundle, images, joins, layout, release, review, sheets, sources, units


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


def _inputs(p: argparse.ArgumentParser) -> None:
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--export", type=Path, help="a labeler export folder")
    src.add_argument("--draft-book", type=Path, help="corpus/book.grabar.draft.md")
    p.add_argument("--certainty", type=Path, help="the draft book's certainty.json")
    p.add_argument("--layout-dir", type=Path, default=Path("data/verified_lines"))
    p.add_argument("--regions-dir", type=Path, default=Path("data/regions"),
                   help="the region store, for lines a release moved to another region")
    p.add_argument("--sections", type=Path, default=Path("data/sections/sections.csv"))
    p.add_argument("--sources", type=Path, default=Path("data/edition/sources.json"))
    p.add_argument("--joins", type=Path, default=Path("data/edition/joins.jsonl"),
                   help="the join rulings")


def _review(p: argparse.ArgumentParser) -> None:
    p.add_argument("--vocab-dir", type=Path,
                   help="a local copy of the Grabar Bible's chapter pages (t<Book>_<n>.htm)")
    p.add_argument("--renders", type=Path,
                   help="the page renders to crop (page_<N>/render.png), e.g. dev/kraken_review/data")


def _build(ap: argparse.ArgumentParser, args: argparse.Namespace,
           edition_id: str) -> tuple[build.Edition, dict]:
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
    rulings = joins.load(args.joins)
    ed = build.build(edition_id, source, lay, rel, unit_list, members,
                     layout.RegionStore(args.regions_dir), rulings)
    # a moved line's region id is its boundary's hash, so the release pins it
    inputs = {
        "release": rel.sha256,
        "layout": lay.sha256,
        "sections": _sha_file(args.sections),
        "sources": _sha_file(args.sources),
        "joins": rulings.sha256,
    }
    return ed, inputs


def _vocab(ed: build.Edition, vocab_dir: Path | None) -> tuple[Counter, dict]:
    words = joins.book_words([list(r.lines) for r in ed.readings.values()], ed.release.text)
    info: dict = {"book_forms": len(words), "bible": None}
    if vocab_dir:
        bible = joins.bible_words(vocab_dir)
        info["bible"] = {"files": len(list(vocab_dir.glob("t*.htm"))), "forms": len(bible),
                         "sha256": joins.words_sha256(bible)}
        words = words + bible
    return words, info


def _candidates(args: argparse.Namespace, ed: build.Edition, inputs: dict) -> None:
    vocab, info = _vocab(ed, args.vocab_dir)
    rows, groups = review.candidates(ed, vocab)
    head = {"format": "grabar-edition join candidates", "version": 1,
            "release": ed.release.release_id, "inputs": inputs, "vocab": info,
            "groups": dict(groups), "code_commit": _commit()}
    with bundle.staged(args.out) as tmp:
        bundle.write_jsonl(tmp / "candidates.jsonl", head, rows)
        (tmp / "candidates.html").write_text(
            sheets.candidates_page(ed, args.renders, rows, joins.GROUP_NOTES), encoding="utf-8")
    print(f"{sum(groups.values())} line-end hyphens: "
          + ", ".join(f"{g} {n}" for g, n in groups.most_common())
          + f" -> {args.out / 'candidates.html'}")


def _draw(args: argparse.Namespace, ed: build.Edition, inputs: dict,
          seed: int, n_joins: int, n_ends: int) -> dict:
    vocab, info = _vocab(ed, args.vocab_dir)
    items, meta = review.draw(ed, vocab, seed, n_joins, n_ends)
    meta.update(format=review.SAMPLE, version=1, release=ed.release.release_id,
                inputs=inputs, vocab=info, items=items)
    return meta


def _sample(args: argparse.Namespace, ed: build.Edition, inputs: dict) -> None:
    meta = _draw(args, ed, inputs, args.seed, args.joins_n, args.ends_n)
    items = meta["items"]
    pages = review.draw_pages(ed, args.seed, args.pages)
    meta.update(pages=pages, code_commit=_commit())
    with bundle.staged(args.out) as tmp:
        (tmp / "sample.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        (tmp / "index.html").write_text(
            sheets.sample_page(ed, args.renders, items, meta), encoding="utf-8")
        (tmp / "paragraphs.html").write_text(
            sheets.paragraphs_page(ed, args.renders, pages, args.seed), encoding="utf-8")
    print(f"{meta['joins']['drawn']} of {meta['joins']['population']} confirmed joins, "
          f"{meta['unjoined']['drawn']} of {meta['unjoined']['population']} unjoined line "
          f"ends, {len(pages)} pages -> {args.out}")
    if meta["unconfirmed_unruled"]:
        print(f"  note: {meta['unconfirmed_unruled']} unconfirmed hyphens are not ruled yet "
              "(join-candidates); the gate needs them ruled")


def _gate(args: argparse.Namespace, ed: build.Edition, inputs: dict) -> None:
    first = args.answers.read_text(encoding="utf-8").partition("\n")[0]
    head = json.loads(first) if first.strip() else {}
    if head.get("format") != review.ANSWERS:
        raise SystemExit(f"error: {args.answers} is not a {review.ANSWERS} file")
    try:
        seed, n_joins, n_ends = head["seed"], head["joins"]["drawn"], head["unjoined"]["drawn"]
    except (KeyError, TypeError):
        raise SystemExit(f"error: {args.answers}'s header lacks the seed or the pools' "
                         "sizes") from None
    fresh = _draw(args, ed, inputs, seed, n_joins, n_ends)
    result = review.gate(args.answers, fresh)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if not result["pass"]:
        raise SystemExit(1)


def _images(args: argparse.Namespace) -> None:
    source = sources.default(sources.load(args.sources))
    lay = layout.load(args.layout_dir, source["layout"])
    pages = None
    if args.pages:
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", args.pages)
        if not m or int(m[2] or m[1]) < int(m[1]):
            raise SystemExit(f"error: --pages {args.pages!r}: a page or a range, e.g. 453-460")
        pages = list(range(int(m[1]), int(m[2] or m[1]) + 1))
        if not set(pages) & set(lay.pages):
            raise SystemExit(f"error: --pages {args.pages}: no page of the layout")
    head = images.write(lay, source["source_id"], args.renders, args.out, _commit(), pages)
    print(f"{head['pages']} pages, {head['bytes'] / 1e6:.1f} MB -> {args.out}"
          + (f"; no render for {head['missing']}" if head["missing"] else ""))


def _serve(args: argparse.Namespace) -> None:
    import time

    from . import serve

    if not (args.bundle / "reader" / "v").is_dir():
        raise SystemExit(f"error: {args.bundle} has no reader/v/ (a build's OUT folder)")
    site = serve.Site(args.web, args.bundle, args.renders, args.images_dir)
    serve.start(site, args.port, args.host_port)
    print(f"reader: {site.reader_origin}/   embed: {site.reader_origin}/embed.html\n"
          f"another site embedding it: {site.host_origin}/   (Ctrl-C stops)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m edition", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build an edition and write its bundle")
    b.add_argument("out", type=Path, help="a new folder for the bundle")
    b.add_argument("--edition", required=True, help="the edition's id, e.g. reading-0")
    _inputs(b)
    c = sub.add_parser("join-candidates", help="the unconfirmed line-end hyphens to rule on")
    c.add_argument("out", type=Path, help="a new folder for the sheet")
    _inputs(c)
    _review(c)
    s = sub.add_parser("join-sample", help="the gate's sample of joins and unjoined line ends")
    s.add_argument("out", type=Path, help="a new folder for the sample")
    s.add_argument("--seed", type=int, required=True)
    s.add_argument("--joins-n", type=int, default=100, help="confirmed joins to draw")
    s.add_argument("--ends-n", type=int, default=100, help="unjoined line ends to draw")
    s.add_argument("--pages", type=int, default=10, help="pages of paragraph breaks to show")
    _inputs(s)
    _review(s)
    g = sub.add_parser("join-gate", help="score the gate's answers against a fresh draw")
    g.add_argument("answers", type=Path, help="the answers file the sample page saved")
    _inputs(g)
    g.add_argument("--vocab-dir", type=Path, help="the Bible pages the sample was drawn with")
    im = sub.add_parser("images", help="the reader's public page images (WebP)")
    im.add_argument("out", type=Path, help="a new folder for the images")
    im.add_argument("--renders", type=Path, required=True,
                    help="the page renders (page_<N>/render.png), e.g. dev/kraken_review/data")
    im.add_argument("--pages", help="a page or a range (453-460); default every page")
    im.add_argument("--layout-dir", type=Path, default=Path("data/verified_lines"))
    im.add_argument("--sources", type=Path, default=Path("data/edition/sources.json"))
    sv = sub.add_parser("serve", help="the reader on this machine, on a build's bundle")
    sv.add_argument("bundle", type=Path, help="a build's OUT folder")
    sv.add_argument("--renders", type=Path, help="the page renders, served as the images")
    sv.add_argument("--images", dest="images_dir", type=Path,
                    help="an `images` OUT folder, served before the renders")
    sv.add_argument("--web", type=Path, default=Path("reader_web"))
    sv.add_argument("--port", type=int, default=8095)
    sv.add_argument("--host-port", type=int, default=8096)
    args = ap.parse_args(argv)
    if args.cmd == "serve":
        return _serve(args)
    if args.cmd == "images":
        try:
            return _images(args)
        except (sources.SourceError, layout.LayoutError, images.ImageError,
                bundle.BundleError) as e:
            raise SystemExit(f"error: {e}") from None

    try:
        ed, inputs = _build(ap, args, getattr(args, "edition", "check"))
        if args.cmd == "join-candidates":
            return _candidates(args, ed, inputs)
        if args.cmd == "join-sample":
            return _sample(args, ed, inputs)
        if args.cmd == "join-gate":
            return _gate(args, ed, inputs)
        rep = bundle.write(ed, args.out, _commit(), inputs)
    except (sources.SourceError, release.ReleaseError, layout.LayoutError, units.UnitError,
            build.BuildError, bundle.BundleError, joins.JoinError, review.GateError,
            FileNotFoundError) as e:
        raise SystemExit(f"error: {e}") from None
    print(f"edition {rep['edition']} from {rep['release']}: {rep['readings']} readings, "
          f"{rep['lines_read']:,} lines, {rep['characters']:,} characters -> {args.out}")
    for uid, w in rep["without_text"].items():
        print(f"  {uid}: {w['lines']} lines without text ({w['first']}–{w['last']})")
    if rep["moved"]:
        print(f"  {len(rep['moved'])} lines boxed on the release's region, not the layout's")
    j = rep["joins"]
    print(f"  joins: {j['actions']}; paragraph breaks: {sum(rep['paragraphs'].values()):,}")
    for k in ("orphans", "unused", "hyphen_at_unit_end"):
        if j[k]:
            print(f"  {k.replace('_', ' ')}: {', '.join(j[k][:10])}")


if __name__ == "__main__":
    main()
