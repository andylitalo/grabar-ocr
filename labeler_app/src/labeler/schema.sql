-- The labeler's database, slice 1 (docs/phase_12_hosted_labeler.md; maintainer,
-- 2026-12-03). The database is the live source of truth for all human work.
-- Every statement is idempotent, so applying the schema twice changes nothing.

-- People. Invite-only: the maintainer creates each row; `uid` is the Firebase user id.
CREATE TABLE IF NOT EXISTS contributor (
    id          bigserial PRIMARY KEY,
    uid         text NOT NULL UNIQUE,
    first_name  text NOT NULL,
    last_name   text,
    role        text NOT NULL DEFAULT 'contributor'
                CHECK (role IN ('contributor', 'trusted', 'admin')),
    disabled    boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- The pages of the frozen layout. `image` names the page image (a file under the
-- images dir locally; how it is served in the cloud is decided at deploy).
CREATE TABLE IF NOT EXISTS page (
    page            integer PRIMARY KEY,                  -- the PDF page (p520)
    page_number     text,                                 -- as printed ("516")
    layout          text NOT NULL,
    width           integer NOT NULL,
    height          integer NOT NULL,
    section_titles  jsonb NOT NULL DEFAULT '[]',
    image           text NOT NULL,
    priority        double precision NOT NULL DEFAULT 0,  -- served first: highest
    requeued_at     timestamptz                           -- set by Can't Finish
);

-- The lines: one region of the layout each (dev/line_review/layout.py). The stored
-- `region` is authoritative and never recomputed. A bad-crop fix retires a region
-- and names its successor; nothing is renamed or deleted.
CREATE TABLE IF NOT EXISTS region (
    region          text PRIMARY KEY CHECK (region ~ '^p[0-9]+/[0-9a-f]{16}$'),
    page            integer NOT NULL REFERENCES page,
    line_id         text NOT NULL,
    ord             integer NOT NULL,
    boundary        jsonb NOT NULL,
    bbox            jsonb NOT NULL,
    prefill_engine  text,          -- the machine reading shown as the prefill
    prefill_raw     text,          -- as the engine wrote it
    prefill         text,          -- folded (grabar_shared.text.fold); NULL: no reading
    state           text NOT NULL DEFAULT 'live' CHECK (state IN ('live', 'retired')),
    successor       text REFERENCES region,
    retired_at      timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS region_live_line ON region (line_id) WHERE state = 'live';
CREATE INDEX IF NOT EXISTS region_page ON region (page, ord);

-- A claim is one person's package of one page in one pass. One active claim per page
-- and pass (consistency over availability), and one per person at a time.
CREATE TABLE IF NOT EXISTS claim (
    id              bigserial PRIMARY KEY,
    page            integer NOT NULL REFERENCES page,
    pass            text NOT NULL CHECK (pass IN ('A', 'B')),
    contributor     bigint NOT NULL REFERENCES contributor,
    state           text NOT NULL DEFAULT 'active'
                    CHECK (state IN ('active', 'done', 'released', 'lapsed')),
    claimed_at      timestamptz NOT NULL DEFAULT now(),
    last_active_at  timestamptz NOT NULL DEFAULT now(),
    lease_until     timestamptz NOT NULL,
    ended_at        timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS claim_one_per_page_pass ON claim (page, pass)
    WHERE state = 'active';
CREATE UNIQUE INDEX IF NOT EXISTS claim_one_per_person ON claim (contributor)
    WHERE state = 'active';

-- The lines of a claim's package, with the prefill this claim shows (NULL: a blank
-- line). `kind` is private: it never leaves the server.
CREATE TABLE IF NOT EXISTS claim_line (
    claim    bigint NOT NULL REFERENCES claim,
    region   text NOT NULL REFERENCES region,
    ord      integer NOT NULL,
    kind     text NOT NULL CHECK (kind IN ('flagged', 'audit', 'flagged-audit')),
    prefill  text,
    PRIMARY KEY (claim, region)
);

-- Every save. `client_id` makes a retried save idempotent. `text` is folded,
-- `raw_text` as typed. Submissions are never updated or deleted: a later save of the
-- same line in the same claim supersedes the earlier one.
CREATE TABLE IF NOT EXISTS submission (
    id           bigserial PRIMARY KEY,
    client_id    uuid NOT NULL UNIQUE,
    claim        bigint NOT NULL REFERENCES claim,
    region       text NOT NULL REFERENCES region,
    contributor  bigint NOT NULL REFERENCES contributor,
    pass         text NOT NULL CHECK (pass IN ('A', 'B')),
    text         text NOT NULL,
    raw_text     text NOT NULL,
    status       text NOT NULL CHECK (status IN ('done', 'illegible', 'bad-crop', 'invalid')),
    at           timestamptz NOT NULL DEFAULT now(),
    seconds      double precision
);
CREATE INDEX IF NOT EXISTS submission_claim ON submission (claim, region, id);
