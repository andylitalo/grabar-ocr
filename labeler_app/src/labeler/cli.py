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

FORMAT, VERSION = "labeler-seed", 1


class SeedError(ValueError):
    """A bundle that doesn't fit the database."""


def read_page(path: Path) -> tuple[dict, list[dict]]:
    header, *lines = (json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s)
    if (header.get("format"), header.get("version")) != (FORMAT, VERSION):
        raise SeedError(f"{path}: not a {FORMAT} v{VERSION} bundle")
    return header, lines


def _priority(lines: list[dict]) -> float:
    """Slice 1's stand-in for the expected wrong lines: lines whose readings aren't
    unanimous (folded), or have none."""
    n = 0
    for line in lines:
        texts = {None if t is None else fold(t) for t in line["readings"].values()}
        n += len(texts) != 1 or None in texts
    return float(n)


def load_page(conn: psycopg.Connection, header: dict, lines: list[dict]) -> bool:
    """Add one page; False if it was already loaded with the same lines."""
    page = header["page"]
    if not lines:
        raise SeedError(f"page {page} has no lines")
    if conn.execute("SELECT 1 FROM page WHERE page = %s", (page,)).fetchone() is not None:
        have = conn.execute(
            "SELECT region, line_id, ord FROM region WHERE page = %s ORDER BY ord", (page,)
        ).fetchall()
        want = [
            {"region": ln["region"], "line_id": ln["line_id"], "ord": ln["order"]} for ln in lines
        ]
        if have != want:
            raise SeedError(f"page {page} is already loaded with other lines")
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
    """Load a bundle directory; counts of pages added and pages already there."""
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
    if not spec:
        return None
    out: set[int] = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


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
