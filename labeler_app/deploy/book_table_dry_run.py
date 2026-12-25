"""The book table's dry run (docs/backlog/book_catalogue.md, decision 4): apply today's
schema to a local copy of the live database and check that it keeps every row, id and
config key as it was, the Ճաշոց's ``ch:`` ids and ``chashots:*`` keys among them.

Run it on a fresh copy of live taken after the Ճաշոց's load, never on live itself. It
refuses a URL naming the Cloud SQL proxy's port, a socket under ``/cloudsql`` or any host
but this machine, and, once connected, any server with a ``cloudsqlsuperuser`` role or a
``cloudsql.*`` setting (a local restore with ``--no-owner`` has neither); and a copy that
already has a book table (one migrated already).

``--dump`` takes live's dump and restores it into a new local Postgres (pgserver, the dev
extra's, 16.2) under ``--out``: ``pg_restore --no-owner --no-privileges -f -``, less
Cloud SQL's ``ALTER TABLE ONLY … ALTER COLUMN … SET (pg_attver=N);`` lines, which plain
Postgres refuses, piped into ``psql -v ON_ERROR_STOP=1``, so no plain-text copy of live
is written to disk. Take the dump with pgserver's own ``pg_dump`` (16.2): a newer one
(Homebrew's 17 and later) writes archives its ``pg_restore`` can't read::

    PGBIN=$(uv run --python 3.12 --extra dev python -m labeler_app.deploy.book_table_dry_run \\
        --pg-bin)
    "$PGBIN/pg_dump" -Fc --no-owner --no-privileges -f LIVE.dump "$LIVE_URL"  # through the proxy
    uv run --python 3.12 --extra dev python -m labeler_app.deploy.book_table_dry_run \\
        --dump LIVE.dump --out "$(mktemp -d SCRATCH/booktable.XXXX)"

``--database-url`` takes a local copy restored already. Each book's export is written
under ``--out`` before and after and compared byte for byte (``labeler.cli export``, its
default plan); ``--no-export`` skips it, and the run then never passes (exit 3).

It checks:

- every table's rows the same after as before (its count and a digest of its rows, over
  the columns it had before, table by table); the new table and column listed as added,
  and only ``book`` and ``region.prefix``;
- every config row the same after as before, the ``chashots:*`` keys among them;
- each book's region ids and line ids the same (a digest of them, in order);
- each region's computed prefix its book's (``''`` on the Տօնացոյց, ``ch`` on the Ճաշոց);
- the book table holding the registry's books, and only theirs;
- region's checks, in full: as before, with ``region_region_check`` the id's shape alone
  and ``region_book_check`` gone; the region's key and the seven book keys in place;
- no constraint naming a book (``ch:``, a registry book's id) but book_trust's
  ``book <> 'tonatsoyts'``, and no column default naming one but a book column's
  ``'tonatsoyts'``; the constraints before and after are written to ``--out``
  (``constraints_before.tsv``, ``constraints_after.tsv``);
- every index kept as it was, and the indexes added exactly the book table's and the one
  PRACTICE-PAUSE adds, which rides this migration (BA-11; maintainer, 2026-12-24):
  ``practice_attempt_one_paused_per_book``, as written; and
  ``practice_attempt_state_check`` taking ``paused``;
- the time the schema took to apply: over 5 s on the copy, the plan's trigger fallback is
  taken instead of the generated column (decision 3; maintainer, 2026-12-24);
- a second apply making nothing again (the same constraints, the same oids, the same
  indexes) and no row changed;
- each book's export the same after as before.

It prints one line per check and exits 0 when all pass, 1 when any fails (an apply that
fails among them), 2 when it refuses the database, and 3 when every check passed but the
exports were skipped.
"""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psycopg
from grabar_shared import catalogue, ids
from psycopg.rows import dict_row, tuple_row

from labeler import db

PROXY_PORT = 5434  # deploy.PROXY_PORT: the Cloud SQL proxy to live
LOCAL = {"", "localhost", "127.0.0.1", "::1"}
# seconds: over this on the copy, the trigger fallback (decision 3; maintainer, 2026-12-24:
# live's Cloud SQL tier is slower than a fresh local copy)
SLOW = 5.0
BOOK_KEYS = ("page", "alert", "release", "practice_set", "book_trust", "trust_change",
             "contributor")
WANTED = {
    ("region", "region_book_prefix_fkey"): "FOREIGN KEY (book, prefix) REFERENCES book(id, prefix)",
    **{(t, f"{t}_book_fkey"): "FOREIGN KEY (book) REFERENCES book(id)" for t in BOOK_KEYS},
}


GENERIC_CHECK = f"CHECK ((region ~ '{ids.REGION_SQL}'::text))"
# the one constraint, and the column defaults, that name a book by design
ALLOWED_CHECK = "CHECK ((book <> 'tonatsoyts'::text))"
ALLOWED_DEFAULT = "'tonatsoyts'::text"
# the indexes the change adds: the book table's, and PRACTICE-PAUSE's, applied with it
# (BA-11), whose definition is checked too
ADDED_INDEXES = ["book_id_prefix_key", "book_pkey", "book_prefix_key",
                 "practice_attempt_one_paused_per_book"]
PAUSED_INDEX = ("CREATE UNIQUE INDEX practice_attempt_one_paused_per_book ON "
                "public.practice_attempt USING btree (contributor, book) "
                "WHERE (state = 'paused'::text)")
SKIPPED = 3  # every check passed, the exports skipped
# Cloud SQL for PostgreSQL flags (on Cloud SQL, pg_settings lists them; a placeholder set
# by hand is caught by name)
CLOUDSQL_SETTINGS = ("cloudsql.iam_authentication", "cloudsql.enable_pgaudit",
                     "cloudsql.logical_decoding", "cloudsql.enable_pg_cron")

# Cloud SQL's storage setting on columns added after a table was made: plain Postgres
# refuses it, and it changes no row
ATTVER = re.compile(r"ALTER TABLE ONLY \S+ ALTER COLUMN \S+ SET \(pg_attver=\d+\);\n?")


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


def refuse_server(c: psycopg.Connection) -> None:
    """Refuse a server that is Cloud SQL's, however the URL reached it: it has a
    ``cloudsqlsuperuser`` role or ``cloudsql.*`` settings, which a local restore with
    ``--no-owner`` has not; and a copy that has a book table already."""
    role = c.execute("SELECT 1 FROM pg_roles WHERE rolname = 'cloudsqlsuperuser'").fetchone()
    settings = {r["name"] for r in c.execute(
        "SELECT name FROM pg_settings WHERE name LIKE 'cloudsql.%'"
    )}
    # set but not defined here (a placeholder pg_settings doesn't list): Cloud SQL's own
    for name in CLOUDSQL_SETTINGS:
        if c.execute("SELECT current_setting(%s, true) AS v", (name,)).fetchone()["v"]:
            settings.add(name)
    settings = sorted(settings)
    if role or settings:
        raise Refused("the server is Cloud SQL's (" + ", ".join(
            (["role cloudsqlsuperuser"] if role else []) + settings
        ) + "), not a local copy")
    if c.execute("SELECT to_regclass('public.book') IS NOT NULL AS b").fetchone()["b"]:
        raise Refused("the copy already has a book table: restore a fresh copy of live")


def strip_attver(lines: Iterable[str]) -> Iterator[str]:
    """The restore's SQL less Cloud SQL's ``pg_attver`` lines; ``strip_attver.left_out``
    counts them."""
    strip_attver.left_out = 0
    for line in lines:
        if ATTVER.fullmatch(line):
            strip_attver.left_out += 1
        else:
            yield line


def _tables(c: psycopg.Connection) -> list[str]:
    return [r["tablename"] for r in c.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    )]


def _digest(rows: Iterable[dict]) -> str:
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
    for t, names in cols.items():
        sel = ", ".join(f'"{n}"' for n in names)
        h, n = hashlib.sha256(), 0
        with c.transaction(), c.cursor(name=f"fp_{t}", row_factory=tuple_row) as cur:
            cur.itersize = 2000  # streamed, never all in memory
            cur.execute(f'SELECT {sel} FROM "{t}" ORDER BY {sel}')
            for row in cur:
                h.update(repr(row).encode())
                h.update(b"\n")
                n += 1
        out[t] = (n, h.hexdigest()[:16])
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
        "defaults": {
            (r["t"], r["col"]): r["def"] for r in c.execute(
                "SELECT a.adrelid::regclass::text AS t, att.attname AS col, "
                "pg_get_expr(a.adbin, a.adrelid) AS def FROM pg_attrdef a "
                "JOIN pg_attribute att ON att.attrelid = a.adrelid AND att.attnum = a.adnum "
                "JOIN pg_class k ON k.oid = a.adrelid "
                "WHERE k.relnamespace = 'public'::regnamespace"
            )
        },
        "indexes": {
            r["indexname"]: r["indexdef"] for r in c.execute(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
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
    was = {k: d for k, (d, _) in before["constraints"].items()}
    region_checks = lambda cs: {  # noqa: E731
        n: d for (t, n), d in cs.items() if t == "region" and d.startswith("CHECK")
    }
    want = {n: d for n, d in region_checks(was).items() if n != "region_book_check"}
    want["region_region_check"] = GENERIC_CHECK
    got = region_checks(cons)
    checks.append(("region's checks: as before, the id's shape alone, the per-book one gone",
                   got == want, json.dumps({"want": want, "got": got}, ensure_ascii=False)))
    named = book_literals(cons, after["defaults"])
    checks.append(("no constraint or default names a book but the two kept", not named,
                   "; ".join(named)))
    missing = [f"{t}.{n}" for (t, n), d in WANTED.items() if cons.get((t, n)) != d]
    checks.append(("book keys in place", not missing, ", ".join(missing)))
    lost = sorted(n for n, d in before["indexes"].items() if after["indexes"].get(n) != d)
    checks.append(("every index kept", not lost, ", ".join(lost)))
    new_indexes = sorted(set(after["indexes"]) - set(before["indexes"]))
    paused = after["indexes"].get("practice_attempt_one_paused_per_book")
    checks.append((f"added indexes: {', '.join(new_indexes) or 'none'}",
                   new_indexes == ADDED_INDEXES and paused == PAUSED_INDEX,
                   json.dumps({"want": ADDED_INDEXES, "got": new_indexes,
                               "paused_index": paused})))
    state = cons.get(("practice_attempt", "practice_attempt_state_check"), "")
    checks.append(("a practice attempt may be paused", "'paused'::text" in state, state))
    return checks


def book_literals(cons: dict, defaults: dict) -> list[str]:
    """The constraints and column defaults that name a book (``ch:``, or a registry book's
    id quoted), and region's checks naming a prefix in a pattern; but book_trust's
    ``book <> 'tonatsoyts'`` and a book column's ``'tonatsoyts'`` default, which the plan
    keeps."""
    names = [f"'{b}'" for b in catalogue.books()] + [
        f"'{b.prefix}:" for b in catalogue.books().values() if b.prefix
    ]
    found = [
        f"{t}.{n}: {d}" for (t, n), d in sorted(cons.items())
        if any(x in d for x in names) and not (t == "book_trust" and d == ALLOWED_CHECK)
    ]
    # a region check naming a prefix in a pattern, quoted or not (`(ch)`, `ch:`, `ch|`):
    # an old-shape check left under another name
    pattern = [re.compile(rf"(?<![a-z]){re.escape(b.prefix)}(?=[:)|])")
               for b in catalogue.books().values() if b.prefix]
    found += [
        f"{t}.{n}: {d}" for (t, n), d in sorted(cons.items())
        if t == "region" and d.startswith("CHECK") and any(p.search(d) for p in pattern)
        and f"{t}.{n}: {d}" not in found
    ]
    found += [
        f"{t}.{col} default {d}" for (t, col), d in sorted(defaults.items())
        if any(x in d for x in names) and not (col == "book" and d == ALLOWED_DEFAULT)
    ]
    return found


def write_constraints(path: Path, snap: dict) -> None:
    """The constraints, one a line: table, name, definition (tab-separated)."""
    path.write_text("".join(
        f"{t}\t{n}\t{d}\n" for (t, n), (d, _) in sorted(snap["constraints"].items())
    ), encoding="utf-8")


def run(url: str, out: Path, export_too: bool = True) -> int:
    """The dry run on the copy at ``url``: the constraint lists go into ``out``, and the
    exports before and after (``export_too``), compared."""
    refuse_live(url)
    with psycopg.connect(url, autocommit=True, row_factory=dict_row) as c:
        refuse_server(c)
        books = [r["book"] for r in c.execute("SELECT DISTINCT book FROM page ORDER BY book")]
        unknown = [b for b in books if b not in catalogue.books()]
        print(f"books with pages: {', '.join(books)}")
        if unknown:
            print(f"FAIL  books with pages the registry doesn't name: {', '.join(unknown)} "
                  "(their book keys would refuse them)")
            return 1
        # the export first: it records a book's audit plan in config if it is absent
        failed = export(url, out / "exports" / "before", books) if export_too else []
        before = snapshot(c)
        write_constraints(out / "constraints_before.tsv", before)
        t0 = time.monotonic()
        try:
            db.apply_schema(c)
        except (psycopg.Error, db.BookPrefixChanged) as e:
            print(f"FAIL  schema applied: {type(e).__name__}: {e}")
            return 1
        took = time.monotonic() - t0
        after = snapshot(c, before["columns"])
        whole = snapshot(c)
        write_constraints(out / "constraints_after.tsv", whole)
        db.apply_schema(c)
        again = snapshot(c)
    checks = compare(before, after)
    checks.append((f"schema applied in {took:.1f} s, within {SLOW:.0f} s", took <= SLOW,
                   "too slow for live: take the plan's trigger fallback instead of the "
                   "generated column (docs/backlog/book_catalogue.md, decision 3)"))
    made = [f"{t}.{n}" for (t, n), v in after["constraints"].items()
            if again["constraints"].get((t, n)) != v]
    made += sorted(n for n in set(again["indexes"]) | set(whole["indexes"])
                   if again["indexes"].get(n) != whole["indexes"].get(n))
    checks.append(("second apply makes nothing again",
                   not made and set(again["constraints"]) == set(after["constraints"]),
                   ", ".join(made)))
    keys = ("tables", "columns", "config", "ids", "book_rows")
    checks.append(("second apply changes no row",
                   {k: again[k] for k in keys} == {k: whole[k] for k in keys}, ""))
    if export_too:
        failed += export(url, out / "exports" / "after", books)
        checks.append(("exports ran", not failed, "; ".join(failed)))
        if not failed:
            diff = differing(out / "exports" / "before", out / "exports" / "after")
            checks.append(("exports the same after as before", not diff, ", ".join(diff[:20])))
    for what, ok, detail in checks:
        print(f"{'ok  ' if ok else 'FAIL'}  {what}" + (f": {detail}" if detail and not ok else ""))
    print(json.dumps({"rows": {t: n for t, (n, _) in whole["tables"].items()},
                      "books": after["book_rows"], "seconds": round(took, 2)},
                     ensure_ascii=False))
    if not all(ok for _, ok, _ in checks):
        return 1
    if not export_too:
        print("SKIP  exports the same after as before (--no-export): not a passing run")
        return SKIPPED
    print(f"constraints before and after: {out}/constraints_before.tsv, constraints_after.tsv")
    return 0


def pg_bin() -> Path:
    """pgserver's own binaries (16.2): its ``pg_dump`` writes the archives its
    ``pg_restore`` reads."""
    import pgserver  # the dev extra's (Python 3.12)

    return next(Path(pgserver.__file__).parent.rglob("bin/pg_restore")).parent


def restore(dump: Path, work: Path) -> str:
    """Restore live's ``dump`` into a new local Postgres under ``work`` (pgserver): its SQL
    from ``pg_restore``, less Cloud SQL's ``pg_attver`` lines, piped into ``psql``, which
    stops on any other error; no plain-text copy is written. Both tools' messages go to
    ``WORK/restore.log`` as they come (a pipe read at the end could fill and stall the
    restore). Returns its URL. The server is
    left running for a look afterwards: ``labeler.cli dev-db WORK/pg --stop`` stops it."""
    import pgserver  # the dev extra's (Python 3.12)

    server = pgserver.get_server(work / "pg", cleanup_mode=None)
    server.psql("CREATE DATABASE labeler_copy;")
    url = server.get_uri("labeler_copy")
    pgbin = pg_bin()
    log = work / "restore.log"  # both tools' messages and NOTICEs, written as they come
    with log.open("w", encoding="utf-8") as messages:
        dumped = subprocess.Popen(
            [str(pgbin / "pg_restore"), "--no-owner", "--no-privileges", "-f", "-", str(dump)],
            stdout=subprocess.PIPE, stderr=messages, text=True, encoding="utf-8",
        )
        loading = subprocess.Popen(
            [str(pgbin / "psql"), "-q", "-v", "ON_ERROR_STOP=1", "-d", url, "-f", "-"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=messages, text=True,
            encoding="utf-8",
        )
        try:
            for line in strip_attver(dumped.stdout):
                loading.stdin.write(line)
            loading.stdin.close()
        except BrokenPipeError:
            pass  # psql stopped on an error: the log has it
        dumped.stdout.close()
        failed = loading.wait() or dumped.wait()
        if failed:
            dumped.kill()
    if failed:
        tail = log.read_text(encoding="utf-8").strip()[-2000:]
        raise SystemExit(f"restore failed (messages in {log}): {tail}")
    print(f"restored {dump} into {url} ({strip_attver.left_out} pg_attver settings left out)")
    return url


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    if argv is None:
        argv = sys.argv[1:]
    if argv == ["--pg-bin"]:  # where pgserver's pg_dump is, for the dump
        print(pg_bin())
        return
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--dump", type=Path, help="live's dump, restored into a new local copy")
    src.add_argument("--database-url", help="a local copy of live, restored already")
    ap.add_argument("--out", type=Path, required=True,
                    help="a new folder: the restored copy (with --dump), the constraint lists "
                    "and the exports")
    ap.add_argument("--no-export", action="store_true",
                    help="skip the exports' comparison (the run then exits 3, never 0)")
    args = ap.parse_args(argv)
    if args.out.exists() and any(args.out.iterdir()):
        ap.error(f"{args.out}: not empty (make a new folder for each run)")
    try:
        args.out.mkdir(parents=True, exist_ok=True)
        url = restore(args.dump, args.out) if args.dump else args.database_url
        sys.exit(run(url, args.out, export_too=not args.no_export))
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
