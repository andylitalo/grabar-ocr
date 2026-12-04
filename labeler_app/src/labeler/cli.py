"""Maintainer commands for the labeler's database (``LABELER_DATABASE_URL``)::

    python -m labeler.cli dev-db runs/labeler_db      # local Postgres (pgserver), prints its URL
    python -m labeler.cli dev-db runs/labeler_db --stop
    python -m labeler.cli init-db                     # apply the schema (idempotent)
    python -m labeler.cli load runs/labeler_seed/ceiling [--pages 520-530]
    python -m labeler.cli add-contributor UID FIRST_NAME [--last-name …] [--role admin]

``load`` reads a seed bundle (``labeler_app/seed/build.py``) and adds its pages. A page
already loaded is left as it is if its lines are the same, and refused otherwise: the
layout is frozen once seeded, and a bad-crop fix retires a region instead.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import psycopg
from grabar_shared.text import fold
from psycopg.rows import dict_row

from . import db
from .bundle import SeedError, parse_pages, read_page, refuse_public_answers

REPO = Path(__file__).resolve().parents[3]  # a checkout (absent in the container)


def _priority(lines: list[dict]) -> float:
    """Slice 1's stand-in for the expected wrong lines: lines whose readings aren't
    unanimous (folded), or have none."""
    n = 0
    for line in lines:
        texts = {None if t is None else fold(t) for t in line["readings"].values()}
        n += len(texts) != 1 or None in texts
    return float(n)


def _differences(conn: psycopg.Connection, header: dict, lines: list[dict]) -> list[str]:
    """What the database holds differently from the bundle for an already loaded page:
    the page's fields, each seeded region's line id, order and prefill, and regions the
    bundle lacks. A region added since as a bad-crop fix's successor isn't compared, and a
    retired seeded region still is."""
    page = header["page"]
    p = conn.execute("SELECT * FROM page WHERE page = %s", (page,)).fetchone()
    out = [
        f"page {page}: {k} {p[k]!r} != {v!r}"
        for k, v in (
            ("page_number", header["page_number"]),
            ("layout", header["layout"]),
            ("width", header["render"]["width"]),
            ("height", header["render"]["height"]),
            ("section_titles", header["section_titles"]),
            ("image", header["image"]),
        )
        if p[k] != v
    ]
    have = {
        r["region"]: r
        for r in conn.execute(
            "SELECT region, line_id, ord, prefill_engine, prefill_raw FROM region WHERE page = %s",
            (page,),
        ).fetchall()
    }
    successors = {
        r["successor"]
        for r in conn.execute(
            "SELECT successor FROM region WHERE page = %s AND successor IS NOT NULL", (page,)
        ).fetchall()
    }
    seeded = {ln["region"] for ln in lines}
    out += [
        f"{reg} ({r['line_id']}): in the database, not in the bundle"
        for reg, r in have.items()
        if reg not in seeded and reg not in successors
    ]
    for ln in lines:
        r = have.get(ln["region"])
        want = (ln["line_id"], ln["order"], ln["prefill_engine"], ln["prefill"])
        if r is None:
            out.append(f"{ln['region']} ({ln['line_id']}): not loaded")
        elif (r["line_id"], r["ord"], r["prefill_engine"], r["prefill_raw"]) != want:
            out.append(f"{ln['region']} ({ln['line_id']}): line id, order or prefill differ")
    return out


def load_page(conn: psycopg.Connection, header: dict, lines: list[dict]) -> bool:
    """Add one page; False if it was already loaded the same. A page loaded differently
    is refused (the layout and prefill are frozen once seeded): the error lists what
    differs."""
    page = header["page"]
    if not lines:
        raise SeedError(f"page {page} has no lines")
    if conn.execute("SELECT 1 FROM page WHERE page = %s", (page,)).fetchone() is not None:
        diff = _differences(conn, header, lines)
        if diff:
            raise SeedError(
                f"page {page} is already loaded differently: "
                + "; ".join(diff[:5])
                + (f"; and {len(diff) - 5} more" if len(diff) > 5 else "")
            )
        return False
    conn.execute(
        "INSERT INTO page (page, page_number, layout, width, height, section_titles, image, "
        "priority) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (
            page,
            header["page_number"],
            header["layout"],
            header["render"]["width"],
            header["render"]["height"],
            json.dumps(header["section_titles"]),
            header["image"],
            _priority(lines),
        ),
    )
    for ln in lines:
        raw = ln["prefill"]
        conn.execute(
            "INSERT INTO region (region, page, line_id, ord, boundary, bbox, prefill_engine, "
            "prefill_raw, prefill) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                ln["region"],
                page,
                ln["line_id"],
                ln["order"],
                json.dumps(ln["boundary"]),
                json.dumps(ln["bbox"]),
                ln["prefill_engine"],
                raw,
                None if raw is None else fold(raw),
            ),
        )
    return True


def load(conn: psycopg.Connection, bundle: Path, pages: set[int] | None = None) -> dict:
    """Load a bundle directory; counts of pages added and pages already there. Refuses
    while answer files sit in a checkout's public tree."""
    if (REPO / "labeler_app").is_dir():
        refuse_public_answers(REPO)
    added = same = 0
    for path in sorted(bundle.glob("page_*.jsonl")):
        header, lines = read_page(path)
        if pages is not None and header["page"] not in pages:
            continue
        if load_page(conn, header, lines):
            added += 1
        else:
            same += 1
    return {"added": added, "unchanged": same}


def add_contributor(
    conn: psycopg.Connection,
    uid: str,
    first_name: str,
    last_name: str | None = None,
    role: str = "contributor",
) -> dict:
    return conn.execute(
        "INSERT INTO contributor (uid, first_name, last_name, role) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (uid) DO UPDATE SET first_name = EXCLUDED.first_name, "
        "last_name = EXCLUDED.last_name, role = EXCLUDED.role RETURNING *",
        (uid, first_name, last_name, role),
    ).fetchone()


def _connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["LABELER_DATABASE_URL"], row_factory=dict_row)


def _pages(spec: str | None) -> set[int] | None:
    return set(parse_pages(spec)) if spec else None


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m labeler.cli", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dev-db", help="start a local Postgres (pgserver) and print its URL")
    d.add_argument("dir", type=Path)
    d.add_argument("--stop", action="store_true", help="stop the server instead")
    sub.add_parser("init-db", help="apply the schema")
    lo = sub.add_parser("load", help="load a seed bundle")
    lo.add_argument("bundle", type=Path)
    lo.add_argument("--pages")
    ac = sub.add_parser("add-contributor", help="add (or update) an invited contributor")
    ac.add_argument("uid")
    ac.add_argument("first_name")
    ac.add_argument("--last-name")
    ac.add_argument("--role", default="contributor", choices=("contributor", "trusted", "admin"))
    args = ap.parse_args(argv)

    if args.cmd == "dev-db":
        import pgserver  # dev only (the root env's dev extra)

        if args.stop:
            pgserver.get_server(args.dir.resolve(), cleanup_mode="stop").cleanup()
            print("stopped")
            return
        args.dir.parent.mkdir(parents=True, exist_ok=True)
        server = pgserver.get_server(args.dir.resolve(), cleanup_mode=None)
        print(server.get_uri())
        return
    with _connect() as conn:
        if args.cmd == "init-db":
            db.apply_schema(conn)
            print("schema applied")
        elif args.cmd == "load":
            print(json.dumps(load(conn, args.bundle, _pages(args.pages))))
        elif args.cmd == "add-contributor":
            row = add_contributor(conn, args.uid, args.first_name, args.last_name, args.role)
            print(f"contributor {row['id']}: {row['uid']} ({row['role']})")


if __name__ == "__main__":
    main()
