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
