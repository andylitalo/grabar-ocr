"""The database: a connection pool and the schema (``schema.sql``)."""

from __future__ import annotations

from importlib import resources

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


def pool(url: str, min_size: int = 1, max_size: int = 5) -> ConnectionPool:
    """A pool of connections returning rows as dicts. A connection taken with
    ``with pool.connection() as conn`` is one transaction: committed on leaving the
    block, rolled back on an exception."""
    return ConnectionPool(url, min_size=min_size, max_size=max_size,
                          kwargs={"row_factory": dict_row}, open=True)


def schema() -> str:
    return resources.files("labeler").joinpath("schema.sql").read_text(encoding="utf-8")


def apply_schema(conn: psycopg.Connection) -> None:
    """Create what is missing; idempotent."""
    conn.execute(schema())
