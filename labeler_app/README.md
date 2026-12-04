# labeler_app — the hosted labeler

Contributors correct the book-wide OCR at `ocr.andylitalo.com`
(`docs/phase_12_hosted_labeler.md`). This folder is a uv workspace member with its own
dependencies (FastAPI, psycopg 3, google-auth), so the container carries none of the
repo's PDF, OpenCV or LLM packages. The text rules come from `grabar_shared/`.

```
src/labeler/
  app.py       the API (create_app); every route but health and text-rules checks the caller
  auth.py      Firebase ID tokens (google-auth's verify_firebase_token), or a local dev stub
  claims.py    claims, packages, saves, Can't Finish, retiring a region: the save race
  schema.sql   the database (plain SQL, idempotent)
  db.py        the connection pool and the schema
  config.py    settings from the environment
tests/         API and save-race tests on a real Postgres
```

The server reads and writes only its database. Nothing here imports `dev/`: the seed
(PR C) reads the layout and the readings in the root env and loads them.

## The API

| route | what |
|---|---|
| `GET /api/health` | the database answers |
| `GET /api/text-rules` | `CHAR_MAP` and the allowlist, for the browser; the server's fold is authoritative |
| `GET /api/me` | name, role, my active claim, and a notice if my lapsed page was taken over |
| `GET /api/pages?q=` | pages by PDF page, printed number or section title, free or not |
| `POST /api/claims` `{page?}` | claim that page, or the next free one; returns the package |
| `GET /api/claims/current` | my active claim |
| `GET /api/claims/{id}` | the package: page, lines in reading order, prefills, my saves |
| `PUT /api/claims/{id}/lines/{p520}/{geom}` | save a line `{client_id, text, status, seconds}`: 200, 409 (reload), 422 (unlisted character) |
| `POST /api/claims/{id}/release` | Can't Finish |
| `GET /api/claims/{id}/image` | the page image (local files for now; cloud serving is decided at deploy) |

Every `/api/` response is `Cache-Control: no-store`.

## Run locally

```sh
LABELER_AUTH=dev LABELER_DATABASE_URL=postgresql://… LABELER_IMAGES_DIR=dev/kraken_review/data \
  uv run uvicorn labeler.app:create_app --factory --port 8093
```

`LABELER_AUTH=dev` takes the user id from the `X-Dev-User` header and refuses to start on
Cloud Run. Loading pages and contributors comes with PR C.

## Tests

`uv run --python 3.12 --extra dev pytest labeler_app/tests` starts a throwaway Postgres
from the `pgserver` package (dev only; it has no wheels for Python 3.13 yet, hence the
`--python`), or uses `LABELER_TEST_DATABASE_URL`, a database the tests wipe: each test
drops and recreates its `public` schema, so its name must end in `_test` and it can't be
`LABELER_DATABASE_URL`. Without either, the tests skip.

**Python 3.13 and later** (2026-12-04): `pgserver` 0.1.4 (June 2024) ships wheels for
Python 3.9–3.12 only; its repo has had no commits since then, and its "support python
3.13" issue (Dec 2024) is open. When 3.12 reaches end of life (October 2028) these tests
would skip. The alternatives:

| option | Python | needs | maintained |
|---|---|---|---|
| `pgserver` (now) | ≤ 3.12 | nothing else | no release since 2024-06 |
| `postgresql-binaries` + a small fixture (`initdb`, `pg_ctl start` on a socket in a temp dir) | ≥ 3.12, `py3-none` platform wheels (macOS, Linux, Windows) | nothing else | PostgreSQL 18.6 published 2026-09-20; one maintainer |
| `pytest-postgresql` | 3.11–3.15 | `pg_ctl` on PATH, from Homebrew or the system, or from `postgresql-binaries` | 10.0.0, 2026-11-04 |
| `testcontainers` | 3.10–3.14 | Docker running | 4.15.0, 2026-07-24 |
| Homebrew or system Postgres on PATH | any | a system install | the OS's |
| `testing.postgresql`, `postgresql-wheel` | ≤ 3.5, < 3.10 | — | dead (2016, 2021) |
| `py-pglite` | 3.10–3.14 | Node | PGlite serves one connection, so the race tests can't run |

**Recommended:** `postgresql-binaries` with a ~20-line fixture in `conftest.py`. It's a
drop-in for `pgserver`: one dev dependency, no Docker, no system install, a real
server, so the race tests run as now. Tried 2026-12-04 on Python 3.13 (macOS arm64):
`initdb`, `pg_ctl start` and a psycopg connection to PostgreSQL 18.6 worked. Its risk is
a single maintainer. The fallback is the same fixture pointed at a `pg_ctl` on PATH,
which `pytest-postgresql` also uses. Not switched yet. The plan (maintainer, 2026-12-04;
issue #86): `postgresql-binaries` needs Python 3.12 or later while the main checkout's
`.venv` is 3.11, so until the project moves to 3.12 both sit behind environment markers
with the same fixture: `pgserver` below Python 3.12, `postgresql-binaries` from 3.12.
