-- The labeler's database (docs/phase_12_hosted_labeler.md; slice 1 maintainer,
-- 2026-12-03; packages, plants, gold and alerts, D1, 2026-12-04). The database is the live source of truth for all human work.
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
    grp             text NOT NULL DEFAULT 'flagged' CHECK (grp IN ('consensus', 'flagged')),
    u_audit         double precision,  -- grabar_shared.audit.audit_u, stream consensus-audit
    u_blank         double precision,  -- stream blank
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
    ended_at        timestamptz,
    releases        integer NOT NULL DEFAULT 0  -- Can't Finish, counted (resumes reuse the row)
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
    blank    boolean NOT NULL DEFAULT false,  -- shown as an empty box ("Blank-typed lines")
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
    seconds      double precision,
    needs_review boolean NOT NULL DEFAULT false  -- grabar_shared.text.needs_review, at save
);
CREATE INDEX IF NOT EXISTS submission_claim ON submission (claim, region, id);
CREATE INDEX IF NOT EXISTS submission_review ON submission (id) WHERE needs_review;

-- Settings fixed at seeding, before any package is served: the round's audit share, the
-- blank and plant rates, and where the groups and the u came from (a dev load is
-- labeled here, and the app refuses to run on it without dev sign-in).
CREATE TABLE IF NOT EXISTS config (
    key    text PRIMARY KEY,
    value  jsonb NOT NULL
);
INSERT INTO config (key, value) VALUES
    ('audit_share', '0.10'),   -- round 1 (maintainer, 2026-12-04)
    ('blank_rate', '0.03'),    -- under 5% of a reviewer's lines (maintainer, 2026-12-04)
    ('plant_rate', '0.01')     -- 1% of checked lines (maintainer, 2026-11-30)
ON CONFLICT (key) DO NOTHING;

-- A plant: a realistic corruption of one package line's prefill, applied when the claim
-- is made, so the browser sees only "prefill". `pos` is where `planted` replaced
-- `original` in the line; `caught` is scored when the claim is first done. Private.
CREATE TABLE IF NOT EXISTS plant (
    claim      bigint NOT NULL REFERENCES claim,
    region     text NOT NULL REFERENCES region,
    type       text NOT NULL,
    pos        integer NOT NULL,
    original   text NOT NULL,   -- the span as the prefill had it
    planted    text NOT NULL,   -- the span as shown
    caught     boolean,         -- NULL: not scored yet (scored_at NULL), or not checked
                                -- (the line wasn't saved as done)
    scored_at  timestamptz,
    PRIMARY KEY (claim, region)
);

-- Gold lines: a region with a known answer (folded). `answer` NULL: picked as gold but
-- not typed yet, and the page isn't served until it is ("Claims"). Never revealed.
CREATE TABLE IF NOT EXISTS gold (
    region     text PRIMARY KEY REFERENCES region,
    answer     text,
    source     text,
    loaded_at  timestamptz NOT NULL DEFAULT now()
);

-- Alerts to the maintainer ("Contributors"); nothing happens to the person automatically.
CREATE TABLE IF NOT EXISTS alert (
    id           bigserial PRIMARY KEY,
    kind         text NOT NULL,
    contributor  bigint REFERENCES contributor,
    page         integer REFERENCES page,
    detail       jsonb NOT NULL DEFAULT '{}',
    at           timestamptz NOT NULL DEFAULT now()
);
