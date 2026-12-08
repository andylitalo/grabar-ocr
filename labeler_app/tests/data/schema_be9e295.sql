-- The labeler's schema at be9e295 (unchanged to 812cade), before practice and trust:
-- test_labeler_practice.py applies it, then today's, to a database holding work.
-- The labeler's database (docs/phase_12_hosted_labeler.md; slice 1 maintainer,
-- 2026-12-03; packages, plants, gold and alerts, D1, 2026-12-04; the pick screen,
-- adjudication and reports, D2, 2026-12-04; releases, public ids and credit, E2,
-- 2026-12-04). The database is the live source of truth for all human work.
-- Every statement is idempotent, so applying the schema twice changes nothing.

-- People. Invite-only: the maintainer creates each row; `uid` is the Firebase user id.
-- `public_id` is the only id the public export shows: random, so it says nothing about
-- the person or the order they joined. `credit`: named in the release notes' credits
-- (opt-in; otherwise counted as an anonymous contributor).
CREATE TABLE IF NOT EXISTS contributor (
    id          bigserial PRIMARY KEY,
    uid         text NOT NULL UNIQUE,
    public_id   text NOT NULL UNIQUE
                DEFAULT substr(replace(gen_random_uuid()::text, '-', ''), 1, 12),
    first_name  text NOT NULL,
    last_name   text,
    role        text NOT NULL DEFAULT 'contributor'
                CHECK (role IN ('contributor', 'trusted', 'admin')),
    credit      boolean NOT NULL DEFAULT false,
    disabled    boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- The pages of the frozen layout. `image` names the page image: a file under the
-- images dir locally, the object of that name in the images bucket in the cloud.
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
    u_engine        double precision,  -- stream engine: which raw reading is shown
    readings        jsonb NOT NULL DEFAULT '{}',  -- {trio: {reader: text}, engines: {…}},
                                                  -- folded (labeler.readings); private
    capital         jsonb,         -- {pos, letters: {reader: letter|null}}, from E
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

-- The lines of a claim's package, with the readings this claim shows: `options`, in
-- the shuffled order shown, `[{key, text, src}]` (text as shown, a plant included; `src`
-- private), empty for a line typed in the box (a blank line, or one with no reading).
-- `kind` is private: it never leaves the server.
CREATE TABLE IF NOT EXISTS claim_line (
    claim    bigint NOT NULL REFERENCES claim,
    region   text NOT NULL REFERENCES region,
    ord      integer NOT NULL,
    kind     text NOT NULL CHECK (kind IN ('flagged', 'audit', 'flagged-audit')),
    options  jsonb NOT NULL DEFAULT '[]',
    blank    boolean NOT NULL DEFAULT false,  -- shown as an empty box ("Blank-typed lines")
    PRIMARY KEY (claim, region)
);

-- Every save. `client_id` makes a retried save idempotent. `text` is folded, with the
-- `՚ի` rule (`grabar_shared.text.normalize`; saves before 2026-12-06 are folded only),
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
    needs_review boolean NOT NULL DEFAULT false,  -- grabar_shared.text.needs_review, at save
    pick         text      -- the option key picked; NULL: typed in the box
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
    ('plant_rate', '0.04'),    -- lines with several options (maintainer, 2026-12-04; was 0.01)
    ('plant_rate_single', '0.04')  -- lines with one option (maintainer, 2026-12-04)
ON CONFLICT (key) DO NOTHING;

-- A plant: a realistic corruption of one package line, applied when the claim is made
-- in the part every option shares, the same in each, so the browser sees only options.
-- `at` is where `planted` replaced `original` in each option (`{key: pos}`); `caught`
-- is scored when the claim is first done, against the option picked (or, for a typed
-- line, the closest one): `shown` and `shown_pos`. Private.
CREATE TABLE IF NOT EXISTS plant (
    claim      bigint NOT NULL REFERENCES claim,
    region     text NOT NULL REFERENCES region,
    source     text NOT NULL,  -- 'rate': drawn at plant_rate(_single) when the claim was made
    stratum    text NOT NULL CHECK (stratum IN ('single', 'multi')),  -- options shown
    type       text NOT NULL,
    at         jsonb NOT NULL,  -- {option key: pos}
    original   text NOT NULL,   -- the span as the reading had it
    planted    text NOT NULL,   -- the span as shown
    caught     boolean,         -- NULL: not scored yet (scored_at NULL), or not checked
                                -- (the line wasn't saved as done)
    shown      text,            -- the option it was scored against
    shown_pos  integer,
    scored_at  timestamptz,
    PRIMARY KEY (claim, region)
);

-- A line drawn for a plant that had no place for one in the shared part: no plant, and
-- the skip is counted per stratum beside the catch rate.
CREATE TABLE IF NOT EXISTS plant_skip (
    claim    bigint NOT NULL REFERENCES claim,
    region   text NOT NULL REFERENCES region,
    stratum  text NOT NULL CHECK (stratum IN ('single', 'multi')),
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

-- A correction reported on a line outside the package ("Report a line outside the
-- package"): it becomes an adjudication item (the line's current text against it) and
-- never counts toward the audit. `text` folded.
CREATE TABLE IF NOT EXISTS report (
    id           bigserial PRIMARY KEY,
    claim        bigint NOT NULL REFERENCES claim,
    region       text NOT NULL REFERENCES region,
    contributor  bigint NOT NULL REFERENCES contributor,
    text         text NOT NULL,
    raw_text     text NOT NULL,
    at           timestamptz NOT NULL DEFAULT now()
);

-- Adjudication items are derived (labeler.adjudicate: a change on an audit line, a
-- report); a lease holds one for a decider for 5 minutes, with its options in the
-- shuffled order shown (`[{key, text, src}]`, `src` private). One row per item.
CREATE TABLE IF NOT EXISTS pick_lease (
    id           bigserial PRIMARY KEY,
    item         text NOT NULL UNIQUE,     -- audit:<submission id> | report:<report id>
    region       text NOT NULL REFERENCES region,
    contributor  bigint REFERENCES contributor,
    until        timestamptz,
    options      jsonb NOT NULL DEFAULT '[]'
);

-- A decision on an adjudication item: the option picked, or a typed text. The first
-- decision settles the item.
CREATE TABLE IF NOT EXISTS decision (
    id           bigserial PRIMARY KEY,
    client_id    uuid NOT NULL UNIQUE,
    item         text NOT NULL UNIQUE,
    region       text NOT NULL REFERENCES region,
    contributor  bigint NOT NULL REFERENCES contributor,
    pick         text,                     -- the option key; NULL: typed
    choice       text NOT NULL,            -- the picked option's src, or 'typed'
    text         text NOT NULL,            -- folded
    raw_text     text NOT NULL,
    capital      boolean NOT NULL DEFAULT false,  -- the change touches a drop cap's letter
    fix          boolean NOT NULL,         -- a confirmed change is a fix, not an audit find
    stratum      text CHECK (stratum IN ('single', 'multi', 'none')),  -- the line's
                                           -- options in pass A (none: an empty box);
                                           -- NULL: not in a package (a report)
    seconds      double precision,
    at           timestamptz NOT NULL DEFAULT now()
);

-- A release (``labeler.cli export --release`` or ``--draft``): the export it was made
-- from locks the pages whose human text it includes (a done claim), so a finished page's
-- saves can't change what was published (a save on its done claim is refused, 409).
-- ``draft``: an export with no human text, which locks no page: the machine draft
-- (``--draft``: every line's machine text, even once pages have human text), or a
-- ``--release`` made before any page was done; ``release``: one with human text;
-- ``final``: the last release, which publishes each line's group.
CREATE TABLE IF NOT EXISTS release (
    id     bigserial PRIMARY KEY,
    name   text NOT NULL UNIQUE,
    kind   text NOT NULL CHECK (kind IN ('draft', 'release', 'final')),
    at     timestamptz NOT NULL DEFAULT now(),
    pages  integer[] NOT NULL DEFAULT '{}'
);
