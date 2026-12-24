"""The book table's dry run (docs/backlog/book_catalogue.md, decision 4): apply today's
schema to a local copy of the live database and check that it keeps every row, id and
config key as it was, the Ճաշոց's ``ch:`` ids and ``chashots:*`` keys among them.

Run it on a fresh copy of live taken after the Ճաշոց's load, never on live itself: it
refuses the Cloud SQL proxy's port, a socket under ``/cloudsql`` and any host but this
machine. ``--dump`` takes live's dump (``pg_dump -Fc --no-owner --no-privileges``, through
the proxy) and restores it into a new local Postgres (pgserver, the dev extra's) under
``--out``: ``pg_restore --no-owner --no-privileges -f -``, less Cloud SQL's
``ALTER TABLE ONLY … ALTER COLUMN … SET (pg_attver=N);`` lines, which plain Postgres
refuses, through ``psql -v ON_ERROR_STOP=1``. ``--database-url`` takes a copy restored
already. With ``--export``, each book's export is written under ``--out`` before and after
and compared byte for byte (``labeler.cli export``, its default plan)::

    uv run --python 3.12 --extra dev python -m labeler_app.deploy.book_table_dry_run \\
        --dump LIVE.dump --out "$(mktemp -d SCRATCH/booktable.XXXX)" --export

It checks:

- every table's rows the same after as before (its count and a digest of its rows, over
  the columns it had before, table by table); a new table or column is listed as added;
- every config row the same after as before;
- each book's region ids and line ids the same (a digest of them, in order);
- each region's computed prefix its book's (``''`` on the Տօնացոյց, ``ch`` on the Ճաշոց);
- the book table holding the registry's books, and only theirs;
- the per-book region check gone, its key and the seven book keys in place;
- the time the schema took to apply (over 30 s on the copy, the plan's trigger fallback
  is taken: decision 3);
- a second apply making nothing again (the same constraints, the same oids) and no row
  changed;
- each book's export the same after as before (with ``--export``).

It prints one line per check and exits 0 when all pass, 1 when any fails, and 2 when it
refuses the database.
"""

from __future__ import annotations

import argparse
import filecmp
import re
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psycopg
from grabar_shared import catalogue
from psycopg.rows import dict_row, tuple_row

from labeler import db

PROXY_PORT = 5434  # deploy.PROXY_PORT: the Cloud SQL proxy to live
LOCAL = {"", "localhost", "127.0.0.1", "::1"}
SLOW = 30.0  # seconds: over this on the copy, the trigger fallback (decision 3)
BOOK_KEYS = ("page", "alert", "release", "practice_set", "book_trust", "trust_change",
             "contributor")
WANTED = {
    ("region", "region_book_prefix_fkey"): "FOREIGN KEY (book, prefix) REFERENCES book(id, prefix)",
    **{(t, f"{t}_book_fkey"): "FOREIGN KEY (book) REFERENCES book(id)" for t in BOOK_KEYS},
}


# Cloud SQL's storage setting on columns added after a table was made: plain Postgres
# refuses it, and it changes no row
ATTVER = re.compile(r"^ALTER TABLE ONLY \S+ ALTER COLUMN \S+ SET \(pg_attver=\d+\);\n", re.M)


class Refused(RuntimeError):
    """A database this dry run must not touch."""


def refuse_live(url: str) -> None:
    """Refuse any database but a local one: the proxy's port, a Cloud SQL socket, and any
    other host are live."""
    u = urlparse(url)
    query = parse_qs(u.query)
    hosts = [u.hostname or ""] + query.get("host", [])
    ports = [u.port] + [int(p) for p in query.get("port", []) if p.isdigit()]
    if any(h.startswith("/cloudsql") or "cloudsql" in h for h in hosts):
        raise Refused(f"{url}: a Cloud SQL socket is live, not a copy")
    if PROXY_PORT in ports:
        raise Refused(f"{url}: port {PROXY_PORT} is the Cloud SQL proxy to live, not a copy")
    if any(h not in LOCAL and not h.startswith("/") for h in hosts):
        raise Refused(f"{url}: not a database on this machine")


def _tables(c: psycopg.Connection) -> list[str]:
    return [r["tablename"] for r in c.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    )]


def _digest(rows) -> str:
    h = hashlib.sha256()
    for r in rows:
        h.update(json.dumps(list(r.values()), ensure_ascii=False).encode())
        h.update(b"\n")
    return h.hexdigest()


def columns(c: psycopg.Connection) -> dict[str, list[str]]:
    """Each table's columns, in name order."""
    out: dict[str, list[str]] = {t: [] for t in _tables(c)}
    for r in c.execute(
        "SELECT table_name AS t, column_name AS col FROM information_schema.columns "
        "WHERE table_schema = 'public' ORDER BY 1, 2"
    ):
        if r["t"] in out:
            out[r["t"]].append(r["col"])
    return out


def fingerprint(c: psycopg.Connection, cols: dict[str, list[str]]) -> dict[str, tuple[int, str]]:
    """Each table's row count and a digest of its rows over ``cols`` (its columns before
    the change, so a column the change adds leaves the digest as it was)."""
    out = {}
    cur = c.cursor(row_factory=tuple_row)
    for t, names in cols.items():
        sel = ", ".join(f'"{n}"' for n in names)
        rows = cur.execute(f'SELECT {sel} FROM "{t}" ORDER BY {sel}').fetchall()
        out[t] = (len(rows), hashlib.sha256(repr(rows).encode()).hexdigest()[:16])
    return out


def snapshot(c: psycopg.Connection, cols: dict[str, list[str]] | None = None) -> dict:
    """What the schema change must keep: each table's rows (over ``cols``, else every
    column), config, ids; and what it makes."""
    now = columns(c)
    kept = now if cols is None else {t: n for t, n in cols.items() if t in now}
    has_prefix = c.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_name = 'region' "
        "AND column_name = 'prefix'"
    ).fetchone()
    has_book = c.execute("SELECT to_regclass('public.book') IS NOT NULL AS b").fetchone()["b"]
    books = [r["book"] for r in c.execute("SELECT DISTINCT book FROM page ORDER BY book")]
    return {
        "columns": now,
        "tables": fingerprint(c, kept),
        "config": {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM config")},
        "ids": {
            b: _digest(c.execute(
                "SELECT region, line_id FROM region WHERE book = %s ORDER BY region", (b,)
            ))
            for b in books
        },
        "prefixes": {
            b: sorted(r["prefix"] for r in c.execute(
                "SELECT DISTINCT prefix FROM region WHERE book = %s", (b,)
            ))
            for b in books
        } if has_prefix else {},
        "book_rows": sorted(
            (r["id"], r["prefix"]) for r in c.execute("SELECT id, prefix FROM book")
        ) if has_book else None,
        "constraints": {
            (r["t"], r["name"]): (r["def"], r["oid"]) for r in c.execute(
                # the oid where the constraint is this change's: one dropped and made
                # again gets a new one (others, as practice_attempt_state_check, are
                # replaced on every apply by their own blocks)
                "SELECT conrelid::regclass::text AS t, conname AS name, "
                "pg_get_constraintdef(oid) AS def, CASE WHEN conname LIKE '%book%' "
                "OR conrelid = 'region'::regclass THEN oid::int END AS oid FROM pg_constraint "
                "WHERE connamespace = 'public'::regnamespace"
            )
        },
        "books": books,
    }


def export(url: str, out: Path, books: list[str]) -> list[str]:
    """Each book's public and private export into ``out`` (``labeler.cli export``);
    returns the books whose export failed."""
    failed = []
    for b in books:
        env = {**os.environ, "LABELER_DATABASE_URL": url}
        r = subprocess.run(
            [sys.executable, "-m", "labeler.cli", "export", str(out / b / "public"),
             "--private", str(out / b / "private"), "--book", b],
            env=env, capture_output=True, text=True,
        )
        if r.returncode:
            failed.append(f"{b}: {r.stderr.strip().splitlines()[-1:] or r.returncode}")
    return failed


def differing(a: Path, b: Path) -> list[str]:
    """The files that differ between two folders, or are in one only."""
    out: list[str] = []

    def walk(cmp: filecmp.dircmp, rel: Path) -> None:
        out.extend(str(rel / n) for n in cmp.left_only + cmp.right_only + cmp.funny_files)
        _, mismatch, errors = filecmp.cmpfiles(cmp.left, cmp.right, cmp.common_files,
                                               shallow=False)
        out.extend(str(rel / n) for n in mismatch + errors)
        for name, sub in cmp.subdirs.items():
            walk(sub, rel / name)

    walk(filecmp.dircmp(a, b), Path())
    return sorted(out)


def compare(before: dict, after: dict) -> list[tuple[str, bool, str]]:
    """The checks of one apply: (what, passed, detail)."""
    checks = []
    changed = {
        t: {"before": before["tables"][t], "after": after["tables"].get(t)}
        for t in before["tables"] if after["tables"].get(t) != before["tables"][t]
    }
    checks.append(("every table's rows kept", not changed, json.dumps(changed)))
    added = sorted(set(after["columns"]) - set(before["columns"]))
    new_cols = sorted(
        f"{t}.{n}" for t, names in after["columns"].items() if t in before["columns"]
        for n in names if n not in before["columns"][t]
    )
    checks.append((f"added: tables {added or 'none'}, columns {new_cols or 'none'}",
                   added == ["book"] and new_cols == ["region.prefix"], ""))
    checks.append(("config kept", after["config"] == before["config"],
                   ", ".join(sorted(set(after["config"]) ^ set(before["config"])))))
    ch_keys = sorted(k for k in after["config"] if k.startswith("chashots:"))
    checks.append(("chashots:* keys kept", ch_keys == sorted(
        k for k in before["config"] if k.startswith("chashots:")), ", ".join(ch_keys)))
    checks.append(("region and line ids kept", after["ids"] == before["ids"],
                   ", ".join(b for b in after["ids"] if after["ids"][b] != before["ids"].get(b))))
    registry = catalogue.books()
    want_prefix = {b: [registry[b].prefix] for b in after["books"] if b in registry}
    got_prefix = {b: p for b, p in after["prefixes"].items() if p}
    checks.append(("each region's prefix its book's", got_prefix == want_prefix,
                   json.dumps(got_prefix, ensure_ascii=False)))
    rows = sorted((b.id, b.prefix) for b in registry.values())
    checks.append(("book table holds the registry's books", after["book_rows"] == rows,
                   json.dumps(after["book_rows"])))
    cons = {k: d for k, (d, _) in after["constraints"].items()}
    checks.append(("per-book region check dropped",
                   ("region", "region_book_check") not in cons, ""))
    missing = [f"{t}.{n}" for (t, n), d in WANTED.items() if cons.get((t, n)) != d]
    checks.append(("book keys in place", not missing, ", ".join(missing)))
    return checks


def run(url: str, out: Path | None = None) -> int:
    """The dry run on the copy at ``url``; with ``out``, the exports before and after go
    there and are compared."""
    refuse_live(url)
    with psycopg.connect(url, autocommit=True, row_factory=dict_row) as c:
        books = [r["book"] for r in c.execute("SELECT DISTINCT book FROM page ORDER BY book")]
        unknown = [b for b in books if b not in catalogue.books()]
        print(f"books with pages: {', '.join(books)}")
        if unknown:
            print(f"FAIL  books with pages the registry doesn't name: {', '.join(unknown)} "
                  "(their book keys would refuse them)")
            return 1
        # the export first: it records a book's audit plan in config if it is absent
        failed = export(url, out / "before", books) if out else []
        before = snapshot(c)
        t0 = time.monotonic()
        db.apply_schema(c)
        took = time.monotonic() - t0
        after = snapshot(c, before["columns"])
        whole = snapshot(c)
        db.apply_schema(c)
        again = snapshot(c)
    checks = compare(before, after)
    checks.append((f"schema applied in {took:.1f} s (fallback over {SLOW:.0f} s)",
                   took <= SLOW, ""))
    made = [f"{t}.{n}" for (t, n), v in after["constraints"].items()
            if again["constraints"].get((t, n)) != v]
    checks.append(("second apply makes nothing again",
                   not made and set(again["constraints"]) == set(after["constraints"]),
                   ", ".join(made)))
    keys = ("tables", "columns", "config", "ids", "book_rows")
    checks.append(("second apply changes no row",
                   {k: again[k] for k in keys} == {k: whole[k] for k in keys}, ""))
    if out:
        failed += export(url, out / "after", books)
        checks.append(("exports ran", not failed, "; ".join(failed)))
        if not failed:
            diff = differing(out / "before", out / "after")
            checks.append(("exports the same after as before", not diff, ", ".join(diff[:20])))
    for what, ok, detail in checks:
        print(f"{'ok  ' if ok else 'FAIL'}  {what}" + (f": {detail}" if detail and not ok else ""))
    print(json.dumps({"rows": {t: n for t, (n, _) in whole["tables"].items()},
                      "books": after["book_rows"], "seconds": round(took, 2)},
                     ensure_ascii=False))
    return 0 if all(ok for _, ok, _ in checks) else 1


def restore(dump: Path, work: Path) -> str:
    """Restore live's ``dump`` into a new local Postgres under ``work`` (pgserver), as
    plain SQL less Cloud SQL's ``pg_attver`` lines, stopping on any other error; returns
    its URL. The server is left running for a look afterwards: ``labeler.cli dev-db
    WORK/pg --stop`` stops it."""
    import pgserver  # the dev extra's (Python 3.12)

    server = pgserver.get_server(work / "pg", cleanup_mode=None)
    server.psql("CREATE DATABASE labeler_copy;")
    url = server.get_uri("labeler_copy")
    pgbin = next(Path(pgserver.__file__).parent.rglob("bin/pg_restore")).parent
    sql = subprocess.run(
        [str(pgbin / "pg_restore"), "--no-owner", "--no-privileges", "-f", "-", str(dump)],
        capture_output=True, text=True, check=True,
    ).stdout
    left_out = len(ATTVER.findall(sql))
    (work / "restore.sql").write_text(ATTVER.sub("", sql), encoding="utf-8")
    r = subprocess.run(
        [str(pgbin / "psql"), "-q", "-v", "ON_ERROR_STOP=1", "-d", url,
         "-f", str(work / "restore.sql")],
        capture_output=True, text=True,
    )
    if r.returncode:
        raise SystemExit(f"restore failed: {r.stderr.strip()[-2000:]}")
    print(f"restored {dump} into {url} ({left_out} pg_attver settings left out)")
    return url


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--dump", type=Path, help="live's dump, restored into a new local copy")
    src.add_argument("--database-url", help="a local copy of live, restored already")
    ap.add_argument("--out", type=Path,
                    help="a new folder: the restored copy (with --dump) and the exports")
    ap.add_argument("--export", action="store_true",
                    help="compare each book's export before and after (needs --out)")
    args = ap.parse_args(argv)
    if args.export and not args.out:
        ap.error("--export needs --out, the new folder the exports go into")
    if args.dump and not args.out:
        ap.error("--dump needs --out, the new folder the copy is restored into")
    if args.out and args.out.exists() and any(args.out.iterdir()):
        ap.error(f"{args.out}: not empty (make a new folder for each run)")
    try:
        if args.dump:
            args.out.mkdir(parents=True, exist_ok=True)
            url = restore(args.dump, args.out)
        else:
            url = args.database_url
        sys.exit(run(url, args.out / "exports" if args.export else None))
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
