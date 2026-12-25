-- The labeler's database (docs/phase_12_hosted_labeler.md; slice 1 maintainer,
-- 2026-12-03; packages, plants, gold and alerts, D1, 2026-12-04; the pick screen,
-- adjudication and reports, D2, 2026-12-04; releases, public ids and credit, E2,
-- 2026-12-04). The database is the live source of truth for all human work.
-- Every statement is idempotent, so applying the schema twice changes nothing.
-- Applied to the live database while the app runs (`init-db`): an ALTER waits at most 5 s
-- for its lock, then the whole application fails and changes nothing, rather than
-- queueing behind live claims and stalling every request behind it.
SET LOCAL lock_timeout = '5s';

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
-- images dir locally, the object of that name in the images bucket in the cloud. Keyed
-- by (book, page) since the book key (its section, at the end).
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
    region          text PRIMARY KEY CHECK (region ~ '^([a-z]+:)?p[1-9][0-9]*/[0-9a-f]{16}$'),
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
-- its index by page, `region_book_page`, is in the book-key section below

-- A claim is one person's package of one page in one pass. One active claim per page
-- and pass (consistency over availability), and one per person at a time.
CREATE TABLE IF NOT EXISTS claim (
    id              bigserial PRIMARY KEY,
    page            integer NOT NULL REFERENCES page,
    pass            text NOT NULL CHECK (pass IN ('A', 'B')),
    contributor     bigint NOT NULL REFERENCES contributor,
    state           text NOT NULL DEFAULT 'active'
                    CHECK (state IN ('active', 'done', 'released', 'lapsed', 'requeued')),
    claimed_at      timestamptz NOT NULL DEFAULT now(),
    last_active_at  timestamptz NOT NULL DEFAULT now(),
    lease_until     timestamptz NOT NULL,
    ended_at        timestamptz,
    releases        integer NOT NULL DEFAULT 0  -- Can't Finish, counted (resumes reuse the row)
);
-- one active claim per page and pass: `claim_one_per_book_page_pass`, in the book-key
-- section below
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
    claim        bigint REFERENCES claim,  -- NULL: an admin's, on a page not reviewed yet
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
                                           -- | known:<known_item id> (R1)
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

-- ------------------------------------------------------------------ practice and trust
-- (docs/phase_12_hosted_labeler.md, "Contributors" and "Practice pages"; maintainer,
-- 2026-12-07.) Everything below is additive: new tables, and new columns with defaults,
-- so applying it to a database that already holds work changes no existing row's data
-- (test_labeler_practice.py, test_the_schema_applies_over_a_database_holding_work).

-- A contributor's trust: `practice` (new: the practice pages come first), `trained`
-- (real pages), `paused` (no work). Rows that exist when the column arrives are
-- `trained` (the maintainer, 2026-12-07); new rows start in `practice`. Admins are never
-- gated by it. `trust_at`: when it was last set; practice attempts count from it.
-- The check below is the first one: the DO block in "trust per book" widens it to take
-- `provisional`, as it widens `trust_change`'s trust and source checks.
ALTER TABLE contributor ADD COLUMN IF NOT EXISTS trust text NOT NULL DEFAULT 'trained'
    CHECK (trust IN ('practice', 'trained', 'paused'));
ALTER TABLE contributor ALTER COLUMN trust SET DEFAULT 'practice';
ALTER TABLE contributor ADD COLUMN IF NOT EXISTS trust_at timestamptz NOT NULL DEFAULT now();

-- Every change of trust: by the maintainer (`cli`, `admin`), or by
-- the practice pages passed (`practice`). `admin`: the admin who made it, from the admin
-- route. Its trust and source checks are widened in "trust per book" (the DO block).
CREATE TABLE IF NOT EXISTS trust_change (
    id           bigserial PRIMARY KEY,
    contributor  bigint NOT NULL REFERENCES contributor,
    trust        text NOT NULL CHECK (trust IN ('practice', 'trained', 'paused')),
    source       text NOT NULL CHECK (source IN ('cli', 'admin', 'practice')),
    admin        bigint REFERENCES contributor,
    note         text,
    at           timestamptz NOT NULL DEFAULT now()
);

-- The practice pages, in the order a contributor takes them (`labeler.cli
-- load-practice`). A practice page is never served for review, and its lines with a key
-- leave the bound's groups: the key is their final text (`resolved`).
CREATE TABLE IF NOT EXISTS practice_page (
    page       integer PRIMARY KEY REFERENCES page,
    ord        integer NOT NULL,
    loaded_at  timestamptz NOT NULL DEFAULT now()
);

-- A practice page's answer key, one row per line: typed blank by the maintainer and
-- verified by Claude (grabar-ocr-private/transcriptions/practice/). `answer` folded
-- (grabar_shared.text.fold), as gold; `raw` as typed; `verified` the verification record
-- it was loaded with. Private: a line's key leaves the server only as the feedback on
-- that line, after its first practice save, and in the export as the page's final text.
CREATE TABLE IF NOT EXISTS practice_key (
    region     text PRIMARY KEY REFERENCES region,
    page       integer NOT NULL REFERENCES practice_page,
    answer     text NOT NULL,
    raw        text NOT NULL,
    source     text NOT NULL,
    verified   jsonb NOT NULL,
    loaded_at  timestamptz NOT NULL DEFAULT now()
);
-- The key line's poorly printed letters (maintainer, 2026-12-08: the key keeps the letter
-- the context makes clear where the print looks like another letter): `[{at, intended,
-- looks_like}]`, `at` an offset in the key as shown (grabar_shared.text.normalize), from
-- practice/worn_<N>.jsonl (grabar_shared.practice). The feedback explains the convention
-- where a save has the look-alike there. Private, as the key.
ALTER TABLE practice_key ADD COLUMN IF NOT EXISTS worn jsonb NOT NULL DEFAULT '[]';

-- One try at one practice page. `n`: the page's tries since the contributor's
-- `trust_at`. Since practice sets (below; maintainer, 2026-12-15) an attempt belongs to
-- a set and ends `ended` once every line has a first save, its set judged then;
-- `passed` and `failed` are attempts from before sets (a page judged alone). `stopped`
-- when a change of trust ends it first (it counts as no try). `paused` while its book is
-- no longer served (docs/backlog/book_catalogue.md, BA-11): kept as it was, the same try,
-- taking no saves until it is picked up again (`active`).
CREATE TABLE IF NOT EXISTS practice_attempt (
    id              bigserial PRIMARY KEY,
    contributor     bigint NOT NULL REFERENCES contributor,
    page            integer NOT NULL REFERENCES practice_page,
    n               integer NOT NULL,
    state           text NOT NULL DEFAULT 'active'
                    CHECK (state IN ('active', 'passed', 'failed', 'stopped')),
    started_at      timestamptz NOT NULL DEFAULT now(),
    last_active_at  timestamptz NOT NULL DEFAULT now(),
    ended_at        timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS practice_attempt_one_active ON practice_attempt (contributor)
    WHERE state = 'active';

-- A practice attempt's lines: every keyed line of the page, with its options as shown
-- (as claim_line; a blank line shows none).
CREATE TABLE IF NOT EXISTS practice_line (
    attempt  bigint NOT NULL REFERENCES practice_attempt,
    region   text NOT NULL REFERENCES region,
    ord      integer NOT NULL,
    options  jsonb NOT NULL DEFAULT '[]',
    blank    boolean NOT NULL DEFAULT false,
    PRIMARY KEY (attempt, region)
);

-- Practice saves (as submission). `judged`: the line's first save in the attempt, the
-- one the attempt is judged on; `correct`: it matched the key (both read with
-- grabar_shared.text.normalize), as judged when it was saved. Kept for internal analysis
-- only: never in the public export.
CREATE TABLE IF NOT EXISTS practice_save (
    id           bigserial PRIMARY KEY,
    client_id    uuid NOT NULL UNIQUE,
    attempt      bigint NOT NULL REFERENCES practice_attempt,
    region       text NOT NULL REFERENCES region,
    contributor  bigint NOT NULL REFERENCES contributor,
    text         text NOT NULL,
    raw_text     text NOT NULL,
    status       text NOT NULL CHECK (status IN ('done', 'illegible', 'bad-crop', 'invalid')),
    pick         text,
    judged       boolean NOT NULL,
    correct      boolean NOT NULL,
    seconds      double precision,
    at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS practice_save_attempt ON practice_save (attempt, region, id);

-- A practice plant (as plant): `labeler.practice.PLANTS` per attempt (2 since
-- 2026-12-15; 3 before), on distinct types where it can, each where the shown options
-- and the key agree, so undoing it gives the key. Scored on the line's first save. They
-- count for the set's pass, and in the admin's totals; never in the plant-miss alert's
-- window (since 2026-12-15) nor in *c*.
CREATE TABLE IF NOT EXISTS practice_plant (
    attempt    bigint NOT NULL REFERENCES practice_attempt,
    region     text NOT NULL REFERENCES region,
    type       text NOT NULL,
    at         jsonb NOT NULL,
    original   text NOT NULL,
    planted    text NOT NULL,
    caught     boolean,
    shown      text,
    shown_pos  integer,
    scored_at  timestamptz,
    PRIMARY KEY (attempt, region)
);

-- ------------------------------------------------------------------ typos in the print
-- (docs/phase_12_hosted_labeler.md, "Typos in the print"; maintainer, 2026-12-08.)
-- A true typo is typed as printed and marked. Additive: new tables only.

-- A save's typo marks (labeler.typos), written in the save's transaction and never
-- changed, like the save: a later save of the line supersedes them with its own. Words
-- `word` to `word + count - 1` of the save's raw text (each word there is the same word
-- of the text as read, whatever the rules: labeler.typos) were printed where `intended`
-- was meant ('': the words shouldn't be there). `printed` and `intended` as read when
-- saved; `intended_raw` as typed, read again with today's rules. Who, which claim and
-- when come from the submission.
CREATE TABLE IF NOT EXISTS typo_mark (
    submission    bigint NOT NULL REFERENCES submission,
    n             smallint NOT NULL,        -- the mark's place among the save's, in word order
    kind          text NOT NULL DEFAULT 'typo' CHECK (kind IN ('typo')),
    word          integer NOT NULL CHECK (word >= 0),
    count         integer NOT NULL CHECK (count >= 1),
    printed       text NOT NULL,
    intended      text NOT NULL,
    intended_raw  text NOT NULL,
    PRIMARY KEY (submission, n)
);

-- The maintainer's verdicts on typos (labeler.typo_review, the admin's typo queue): on
-- words `word`.. of `text`, the line as judged (as read), `printed` there; `intended`
-- the maintainer's reading. `typo` (with its `class`, as corpus/TYPOS.md classes them)
-- puts it on the public list (typos.jsonl) while the final text keeps those words;
-- `not-typo`: printed so, rightly; `misread`: the print has the intended reading, so the
-- line is corrected by a decision (`decision`). The latest verdict on a place stands.
CREATE TABLE IF NOT EXISTS typo_verdict (
    id        bigserial PRIMARY KEY,
    region    text NOT NULL REFERENCES region,
    text      text NOT NULL,
    word      integer NOT NULL CHECK (word >= 0),
    count     integer NOT NULL CHECK (count >= 1),
    printed   text NOT NULL,
    intended  text NOT NULL,
    verdict   text NOT NULL CHECK (verdict IN ('typo', 'not-typo', 'misread')),
    class     text CHECK (class IN ('consequential', 'inconsequential')),
    note      text,
    admin     bigint NOT NULL REFERENCES contributor,
    decision  bigint REFERENCES decision,  -- a misread's correction: item typo:<uuid>
    at        timestamptz NOT NULL DEFAULT now(),
    CHECK ((verdict = 'typo') = (class IS NOT NULL)),
    CHECK ((verdict = 'misread') = (decision IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS typo_verdict_region ON typo_verdict (region, id);

-- ------------------------------------------------------------------ trusted labelers
-- (docs/phase_12_hosted_labeler.md, "R1 design"; maintainer, 2026-12-11.) Additive: a
-- new table only.

-- A change of role from the admin page (R1; maintainer, 2026-12-11): trusted or back
-- to contributor, with the admin who made it and a required note.
CREATE TABLE IF NOT EXISTS role_change (
    id           bigserial PRIMARY KEY,
    contributor  bigint NOT NULL REFERENCES contributor,
    role         text NOT NULL CHECK (role IN ('contributor', 'trusted')),
    admin        bigint NOT NULL REFERENCES contributor,
    note         text NOT NULL,
    at           timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ known-answer items
-- (docs/phase_12_hosted_labeler.md, "R1 design"; maintainer, 2026-12-11.) Additive: a
-- new table, a new config key, and a new column on pick_lease.

-- The pick screen's item id: random, so neither it nor its order tells a known-answer
-- item from a real one (orchestrator, 2026-12-11); the serial id stays internal. Rows
-- that exist when the column arrives each get their own.
ALTER TABLE pick_lease ADD COLUMN IF NOT EXISTS token text NOT NULL
    DEFAULT replace(gen_random_uuid()::text, '-', '');
CREATE UNIQUE INDEX IF NOT EXISTS pick_lease_token ON pick_lease (token);

-- A known-answer item (R1): a gold line on the pick screen, its two readings carrying
-- the same plant in their shared part. Scored like a plant; never a decision.
CREATE TABLE IF NOT EXISTS known_item (
    id           bigserial PRIMARY KEY,
    region       text NOT NULL REFERENCES region,         -- a gold line
    contributor  bigint NOT NULL REFERENCES contributor,  -- the decider it was drawn for
    lease        bigint UNIQUE REFERENCES pick_lease,     -- item 'known:<id>'
    type         text NOT NULL,
    at           jsonb NOT NULL,                          -- {option key: pos}
    original     text NOT NULL,
    planted      text NOT NULL,
    drawn_at     timestamptz NOT NULL DEFAULT now(),
    client_id    uuid UNIQUE,                             -- the answer, as a decision's
    pick         text,
    raw_text     text,
    seconds      double precision,
    answered_at  timestamptz,
    caught       boolean,
    shown        text,
    shown_pos    integer,
    side         text CHECK (side IN ('answer', 'wrong')),  -- the reading scored against
                                                           -- (orchestrator, 2026-12-11)
    UNIQUE (region, contributor)
);
INSERT INTO config (key, value) VALUES ('known_rate', '0.10') ON CONFLICT (key) DO NOTHING;

-- ------------------------------------------------------------------ the agreement
-- (docs/phase_12_hosted_labeler.md, "Accounts and licence"; maintainer, 2026-12-15.)
-- Additive: a new table only.

-- Each version of the contributor agreement a contributor accepted, and when
-- (labeler.agreement). A row per version, never overwritten: work done before a new
-- version stays under the version accepted at the time (the agreement, "If these terms
-- change"). The version is the text's own "Version N" line.
CREATE TABLE IF NOT EXISTS agreement_acceptance (
    contributor  bigint NOT NULL REFERENCES contributor,
    version      integer NOT NULL CHECK (version > 0),
    agreed_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (contributor, version)
);

-- ------------------------------------------------------------------ practice sets
-- (docs/phase_12_hosted_labeler.md, "Practice pages"; maintainer, 2026-12-15.) New tables
-- and new columns with defaults, one widened check (an attempt may end `ended`), and one
-- idempotent update: an attempt still open from before sets is stopped (it counts as no
-- try), so everyone in practice starts a set afresh.

-- A practice set: the pages a contributor takes together (labeler.practice: `SET_PAGES`,
-- each page never one they have practised before), judged as one: no new error, and at
-- least half its plants caught. `n`: the set's number since the contributor's
-- `trust_at`. `pending`: the outcome waits on the maintainer's ruling on a disputed key;
-- `stopped`: a change of trust ended it. `verdict`: the counts it was judged on.
CREATE TABLE IF NOT EXISTS practice_set (
    id           bigserial PRIMARY KEY,
    contributor  bigint NOT NULL REFERENCES contributor,
    n            integer NOT NULL,
    pages        integer[] NOT NULL,
    state        text NOT NULL DEFAULT 'active'
                 CHECK (state IN ('active', 'pending', 'passed', 'failed', 'stopped')),
    started_at   timestamptz NOT NULL DEFAULT now(),
    ended_at     timestamptz,
    verdict      jsonb,
    alerted      boolean NOT NULL DEFAULT false
);
-- one open set per book: `practice_set_one_open_per_book`, in the trust-per-book section

-- An attempt's set (null: an attempt from before sets). Such an attempt ends `ended`: the
-- set holds the verdict.
ALTER TABLE practice_attempt ADD COLUMN IF NOT EXISTS set_id bigint REFERENCES practice_set;
ALTER TABLE practice_attempt DROP CONSTRAINT IF EXISTS practice_attempt_state_check;
ALTER TABLE practice_attempt ADD CONSTRAINT practice_attempt_state_check
    CHECK (state IN ('active', 'paused', 'ended', 'passed', 'failed', 'stopped'));
UPDATE practice_attempt SET state = 'stopped', ended_at = now()
    WHERE state = 'active' AND set_id IS NULL;

-- The new errors in a save (labeler.practice.new_errors): differences from the key where
-- the readings shown agreed with the key (a blank line: every difference). Null on saves
-- from before sets.
ALTER TABLE practice_save ADD COLUMN IF NOT EXISTS new_errors integer;

-- Where a practice page's key came from: `typed` (typed blank, p497 and p610) or
-- `promoted` (a page reviewed in R0, its final text rechecked line by line by the
-- maintainer: `rechecked` holds their note and when).
ALTER TABLE practice_page ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'typed'
    CHECK (source IN ('typed', 'promoted'));
ALTER TABLE practice_page ADD COLUMN IF NOT EXISTS rechecked jsonb;

-- "The key looks wrong" on a practice line's feedback: the line counts for neither pass
-- nor fail until the maintainer rules (`labeler.cli practice-dispute`): `key-right`, or
-- `key-fixed` once the key is reloaded with the fix. `key_sha256`: the key's version
-- disputed (grabar_shared.practice.key_version of its raw text), never its text.
CREATE TABLE IF NOT EXISTS practice_dispute (
    id           bigserial PRIMARY KEY,
    attempt      bigint NOT NULL REFERENCES practice_attempt,
    region       text NOT NULL REFERENCES region,
    contributor  bigint NOT NULL REFERENCES contributor,
    key_sha256   text NOT NULL,
    at           timestamptz NOT NULL DEFAULT now(),
    ruling       text CHECK (ruling IN ('key-right', 'key-fixed')),
    note         text,
    ruled_at     timestamptz,
    UNIQUE (attempt, region)
);

-- ------------------------------------------------------------------ the book key
-- (docs/backlog/second_book.md, step 1; maintainer, 2026-12-15 and 2026-12-22.) One
-- database holds several books: a page is keyed by its book and its PDF page, since both
-- books have a p.101. Rows that exist when the column arrives are the Տօնացոյց's
-- (`tonatsoyts`, the default when the column arrives). Then the default goes: every
-- insert names its book (second_book.md, step 1, "The defaults"; applied only once no
-- revision from before the book key runs, since its inserts name none). A region's id
-- carries its book's prefix (`ch:p101/<16 hex>`; the Տօնացոյց's has none:
-- grabar_shared.ids), checked against its row's book (by its key to the book table, "the
-- book table" below), so the tables keyed by region need no book. Every statement is
-- idempotent, and the file runs as one transaction in three batches (db.apply_schema: the
-- file up to `-- @books` as one simple query, the registry's books as parameters, then
-- the rest as one simple query), so the migration is all or nothing.

ALTER TABLE page ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
ALTER TABLE region ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
ALTER TABLE claim ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
-- an alert names its book: its page's, or a failed practice set's (which names no page);
-- NOT NULL below, with the defaults' drop
ALTER TABLE alert ADD COLUMN IF NOT EXISTS book text DEFAULT 'tonatsoyts';
ALTER TABLE practice_page ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
ALTER TABLE practice_key ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
ALTER TABLE practice_attempt ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
-- the book of `pages`
ALTER TABLE release ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
ALTER TABLE practice_set ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
-- a row naming no book would be a guess once two books are loaded
ALTER TABLE page ALTER COLUMN book DROP DEFAULT;
ALTER TABLE region ALTER COLUMN book DROP DEFAULT;
ALTER TABLE claim ALTER COLUMN book DROP DEFAULT;
ALTER TABLE alert ALTER COLUMN book DROP DEFAULT;
ALTER TABLE practice_page ALTER COLUMN book DROP DEFAULT;
ALTER TABLE practice_key ALTER COLUMN book DROP DEFAULT;
ALTER TABLE practice_attempt ALTER COLUMN book DROP DEFAULT;
ALTER TABLE release ALTER COLUMN book DROP DEFAULT;
ALTER TABLE practice_set ALTER COLUMN book DROP DEFAULT;
ALTER TABLE alert ALTER COLUMN book SET NOT NULL;  -- a no-op once set
-- the check it replaces, `page IS NULL OR book IS NOT NULL`
ALTER TABLE alert DROP CONSTRAINT IF EXISTS alert_book_check;

-- The keys: `page` and `practice_page` become (book, page), and every table that names a
-- page references it by both; an attempt's set is of its book. The single-column foreign
-- keys hang on the old keys, so they go first; a key is swapped only while it isn't
-- (book, page) yet, and a foreign key added only where it is missing.
ALTER TABLE region DROP CONSTRAINT IF EXISTS region_page_fkey;
ALTER TABLE claim DROP CONSTRAINT IF EXISTS claim_page_fkey;
ALTER TABLE alert DROP CONSTRAINT IF EXISTS alert_page_fkey;
ALTER TABLE practice_page DROP CONSTRAINT IF EXISTS practice_page_page_fkey;
ALTER TABLE practice_key DROP CONSTRAINT IF EXISTS practice_key_page_fkey;
ALTER TABLE practice_attempt DROP CONSTRAINT IF EXISTS practice_attempt_page_fkey;
DO $$
DECLARE
    t text;
    key_name text;
    key_columns text[];
BEGIN
    FOREACH t IN ARRAY ARRAY['page', 'practice_page'] LOOP
        SELECT c.conname, array_agg(a.attname::text ORDER BY k.n)
          INTO key_name, key_columns
          FROM pg_constraint c
          CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS k(attnum, n)
          JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
         WHERE c.conrelid = t::regclass AND c.contype = 'p'
         GROUP BY c.conname;
        IF key_columns IS DISTINCT FROM ARRAY['book', 'page'] THEN
            EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', t, key_name);
            EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I PRIMARY KEY (book, page)',
                           t, t || '_pkey');
        END IF;
    END LOOP;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'practice_set'::regclass
                   AND conname = 'practice_set_id_book_key') THEN
        ALTER TABLE practice_set ADD CONSTRAINT practice_set_id_book_key UNIQUE (id, book);
    END IF;
END $$;
DO $$
DECLARE
    fk text[];
BEGIN
    -- {table, constraint, its columns, referenced table, its columns}
    FOREACH fk SLICE 1 IN ARRAY ARRAY[
        ['region', 'region_book_page_fkey', 'book, page', 'page', 'book, page'],
        ['claim', 'claim_book_page_fkey', 'book, page', 'page', 'book, page'],
        ['alert', 'alert_book_page_fkey', 'book, page', 'page', 'book, page'],
        ['practice_page', 'practice_page_book_page_fkey', 'book, page', 'page', 'book, page'],
        ['practice_key', 'practice_key_book_page_fkey', 'book, page', 'practice_page',
         'book, page'],
        ['practice_attempt', 'practice_attempt_book_page_fkey', 'book, page', 'practice_page',
         'book, page'],
        ['practice_attempt', 'practice_attempt_set_book_fkey', 'set_id, book', 'practice_set',
         'id, book']
    ] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_constraint
                        WHERE conrelid = fk[1]::regclass AND conname = fk[2]) THEN
            EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY (%s) REFERENCES %I (%s)',
                           fk[1], fk[2], fk[3], fk[4], fk[5]);
        END IF;
    END LOOP;
END $$;

-- The check: a region id's shape, a prefix of lowercase letters or none
-- (grabar_shared.ids.REGION_SQL). Which book a prefix names is the `book` table's, below
-- ("the book table"), so no book is named here. It is replaced only when its definition
-- differs from the one wanted, compared as Postgres prints both (the wanted one made on an
-- empty copy of the table), so a second application scans no table under its lock. The
-- check of a region's book against its prefix that stood here (`region_book_check`,
-- naming each book) is dropped in the book table's section, once its key replaces it.
DO $$
DECLARE
    ck text[];
    have text;
    want text;
BEGIN
    -- {table, constraint, expression}
    FOREACH ck SLICE 1 IN ARRAY ARRAY[
        ['region', 'region_region_check', 'region ~ ''^([a-z]+:)?p[1-9][0-9]*/[0-9a-f]{16}$''']
    ] LOOP
        EXECUTE format('CREATE TEMP TABLE book_key_want (LIKE %I) ON COMMIT DROP', ck[1]);
        EXECUTE format('ALTER TABLE book_key_want ADD CONSTRAINT want CHECK (%s)', ck[3]);
        SELECT pg_get_constraintdef(oid) INTO want FROM pg_constraint
         WHERE conrelid = 'book_key_want'::regclass AND conname = 'want';
        DROP TABLE book_key_want;
        SELECT pg_get_constraintdef(oid) INTO have FROM pg_constraint
         WHERE conrelid = ck[1]::regclass AND conname = ck[2];
        IF have IS DISTINCT FROM want THEN
            EXECUTE format('ALTER TABLE %I DROP CONSTRAINT IF EXISTS %I', ck[1], ck[2]);
            EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I CHECK (%s)', ck[1], ck[2], ck[3]);
        END IF;
    END LOOP;
END $$;

-- The indexes keyed by page (their single-column versions above are no longer made).
DROP INDEX IF EXISTS claim_one_per_page_pass;
CREATE UNIQUE INDEX IF NOT EXISTS claim_one_per_book_page_pass ON claim (book, page, pass)
    WHERE state = 'active';
DROP INDEX IF EXISTS region_page;
CREATE INDEX IF NOT EXISTS region_book_page ON region (book, page, ord);

-- ------------------------------------------------------------------ serving by book
-- (docs/backlog/second_book.md, step 3.) The book a contributor works on, chosen with
-- home's book picker (`claims.choose`): NULL until they choose one, which serves the
-- Տօնացոյց while it is loaded (`claims.chosen_book`). Only added, so the revision before
-- it runs on this schema unchanged.
ALTER TABLE contributor ADD COLUMN IF NOT EXISTS book text;

-- ------------------------------------------------------------------ trust per book
-- (docs/backlog/second_book.md, section 4; maintainer, 2026-12-23.) A contributor's trust
-- is per book. The Տօնացոյց's stays in `contributor.trust` and `trust_at`, so the
-- revision before it reads and writes it unchanged; another book's is a `book_trust` row,
-- and with none it is `practice`, since the contributor joined (labeler.practice.trust_of).
-- `provisional`: a one-page practice set passed by someone trained on another book, until
-- their first checked plants in real work on the book decide (labeler.practice, "Trust").
-- Only added and widened, so the revision before it runs on this schema: its inserts name
-- no book, and `trust_change.book` defaulted to the Տօնացոյց until "provisional rules"
-- (below) dropped the default, as the book key's was dropped.
CREATE TABLE IF NOT EXISTS book_trust (
    contributor  bigint NOT NULL REFERENCES contributor,
    book         text NOT NULL CHECK (book <> 'tonatsoyts'),
    trust        text NOT NULL CHECK (trust IN ('practice', 'provisional', 'trained', 'paused')),
    trust_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (contributor, book)
);
ALTER TABLE trust_change ADD COLUMN IF NOT EXISTS book text NOT NULL DEFAULT 'tonatsoyts';
-- a short set: one page, for someone trained on another book (labeler.practice, "Sets")
ALTER TABLE practice_set ADD COLUMN IF NOT EXISTS short boolean NOT NULL DEFAULT false;
-- one open set per contributor and book (it was one per contributor)
CREATE UNIQUE INDEX IF NOT EXISTS practice_set_one_open_per_book ON practice_set
    (contributor, book) WHERE state IN ('active', 'pending');
DROP INDEX IF EXISTS practice_set_one_open;
-- one paused practice page per contributor and book (as one open set per book holds one
-- open page), outside `practice_attempt_one_active`: several across books (BA-11)
CREATE UNIQUE INDEX IF NOT EXISTS practice_attempt_one_paused_per_book ON practice_attempt
    (contributor, book) WHERE state = 'paused';
-- The trust checks take `provisional`, and a change's source `verification` (the check
-- after a short set). Each is replaced only when its definition differs from the one
-- wanted, as the book key's checks are, so a second application scans no table.
DO $$
DECLARE
    ck text[];
    have text;
    want text;
BEGIN
    -- {table, constraint, expression}
    FOREACH ck SLICE 1 IN ARRAY ARRAY[
        ['contributor', 'contributor_trust_check',
         'trust IN (''practice'', ''provisional'', ''trained'', ''paused'')'],
        ['trust_change', 'trust_change_trust_check',
         'trust IN (''practice'', ''provisional'', ''trained'', ''paused'')'],
        ['trust_change', 'trust_change_source_check',
         'source IN (''cli'', ''admin'', ''practice'', ''verification'')']
    ] LOOP
        EXECUTE format('CREATE TEMP TABLE trust_want (LIKE %I) ON COMMIT DROP', ck[1]);
        EXECUTE format('ALTER TABLE trust_want ADD CONSTRAINT want CHECK (%s)', ck[3]);
        SELECT pg_get_constraintdef(oid) INTO want FROM pg_constraint
         WHERE conrelid = 'trust_want'::regclass AND conname = 'want';
        DROP TABLE trust_want;
        SELECT pg_get_constraintdef(oid) INTO have FROM pg_constraint
         WHERE conrelid = ck[1]::regclass AND conname = ck[2];
        IF have IS DISTINCT FROM want THEN
            EXECUTE format('ALTER TABLE %I DROP CONSTRAINT IF EXISTS %I', ck[1], ck[2]);
            EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I CHECK (%s)', ck[1], ck[2], ck[3]);
        END IF;
    END LOOP;
END $$;

-- ------------------------------------------------------------------ grown checks
-- (docs/phase_12_hosted_labeler.md, "R1 design", Part 3; maintainer, 2026-12-23.)
-- Additive: a new table only. G1 loads it (labeler.grown, `labeler.cli load-grown`); G2
-- serves it on the pick screen.

-- A grown check's answer: an admin's pass-A save that matched none of the readings
-- shown, verified on its crop (grabar-ocr-private/transcriptions/grown/). `answer`
-- folded, as gold; `raw` the text as verified; `submission` the save it was grown from;
-- `verified` the verification record it was loaded with. Withdrawn, and kept for the
-- checks answered on it: `practice` (its page became a practice page), `changed` (its
-- final text changed, or it left the files), `wrong` (the maintainer found it wrong).
-- Private: never shown to a contributor.
CREATE TABLE IF NOT EXISTS grown_answer (
    region        text PRIMARY KEY REFERENCES region,
    book          text NOT NULL,
    page          integer NOT NULL,
    answer        text NOT NULL,
    raw           text NOT NULL,
    submission    bigint NOT NULL REFERENCES submission,
    source        text NOT NULL,
    verified      jsonb NOT NULL,
    loaded_at     timestamptz NOT NULL DEFAULT now(),
    withdrawn     text CHECK (withdrawn IN ('practice', 'changed', 'wrong')),
    withdrawn_at  timestamptz,
    FOREIGN KEY (book, page) REFERENCES page (book, page),
    CHECK ((withdrawn IS NULL) = (withdrawn_at IS NULL))
);

-- ------------------------------------------------------------------ provisional rules
-- (docs/backlog/second_book.md, section 4, "Provisional"; maintainer, 2026-12-23.) Every
-- trust change names its book: the revision running before this one (ae56e9d) does, as
-- every revision since trust per book (cc53582) has, so the default kept for the one
-- before them (3ae3dc3) goes, as the book key's did (a no-op once dropped).
ALTER TABLE trust_change ALTER COLUMN book DROP DEFAULT;

-- ------------------------------------------------------------------ grown checks served
-- (docs/phase_12_hosted_labeler.md, "R1 design", Part 3; maintainer, 2026-12-23.) G2.
-- Additive: a new table and a new config key, so the revision before it runs on this
-- schema: it never draws a grown check, and a grown check's lease ('grown:<id>') is no
-- real item to it, so a decision on one is refused there as changed (409).

-- A grown check drawn for a decider: a line every reading of which was wrong, shown with
-- its two wrong readings nearest the answer and no plant; never a decision. `matched`:
-- the save, read with today's rules, is the answer; `distance` the save's edit distance
-- to the answer; `nearest` the nearer reading shown's.
CREATE TABLE IF NOT EXISTS grown_item (
    id           bigserial PRIMARY KEY,
    region       text NOT NULL REFERENCES grown_answer,
    contributor  bigint NOT NULL REFERENCES contributor,
    lease        bigint UNIQUE REFERENCES pick_lease,    -- item 'grown:<id>'
    drawn_at     timestamptz NOT NULL DEFAULT now(),
    client_id    uuid UNIQUE,                            -- the answer, as a decision's
    pick         text,
    raw_text     text,
    seconds      double precision,
    answered_at  timestamptz,
    matched      boolean,
    distance     integer,
    nearest      integer,
    UNIQUE (region, contributor)
);
-- the share of checks drawn that are grown, while one is open to the decider
INSERT INTO config (key, value) VALUES ('grown_share', '0.5') ON CONFLICT (key) DO NOTHING;

-- ------------------------------------------------------------------ requeue
-- (docs/backlog/second_book.md, section 4, "Provisional rules", and step 5; maintainer,
-- 2026-12-23.) `labeler.cli requeue-provisional` (labeler.requeue). A claim's state
-- takes `requeued`: a done claim whose work no longer counts, its page free for its pass
-- again. Additive: a widened check and a new table, so the revision before it runs on
-- this schema, and never writes the new state. It doesn't know it either: it would
-- resume a requeued claim claimed again by number and serve its page back to its person,
-- so the command is run only once the revision that has it serves all traffic. A fresh
-- database makes the check with `requeued` (`claim` above); an older one has it replaced
-- here, only when its definition differs from the one wanted, as the trust checks are,
-- so a second application scans no table.
DO $$
DECLARE
    have text;
    want text;
BEGIN
    CREATE TEMP TABLE claim_want (LIKE claim) ON COMMIT DROP;
    ALTER TABLE claim_want ADD CONSTRAINT want
        CHECK (state IN ('active', 'done', 'released', 'lapsed', 'requeued'));
    SELECT pg_get_constraintdef(oid) INTO want FROM pg_constraint
     WHERE conrelid = 'claim_want'::regclass AND conname = 'want';
    DROP TABLE claim_want;
    SELECT pg_get_constraintdef(oid) INTO have FROM pg_constraint
     WHERE conrelid = 'claim'::regclass AND conname = 'claim_state_check';
    IF have IS DISTINCT FROM want THEN
        ALTER TABLE claim DROP CONSTRAINT IF EXISTS claim_state_check;
        ALTER TABLE claim ADD CONSTRAINT claim_state_check
            CHECK (state IN ('active', 'done', 'released', 'lapsed', 'requeued'));
    END IF;
END $$;

-- Every claim requeued: the failed check's alert that listed its page, the admin who
-- ran the command (`--by`), their note, and when. One row per claim: a second run
-- finds the claim requeued and writes nothing.
CREATE TABLE IF NOT EXISTS requeue (
    id     bigserial PRIMARY KEY,
    claim  bigint NOT NULL UNIQUE REFERENCES claim,
    alert  bigint NOT NULL REFERENCES alert,
    admin  bigint NOT NULL REFERENCES contributor,
    note   text,
    at     timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------ the book table
-- (docs/backlog/book_catalogue.md, decision 3; maintainer, 2026-12-24.) Every book the
-- database may hold, with its ids' prefix: the registry's (books/books.toml, read through
-- grabar_shared.catalogue), whose rows `db.apply_schema` adds where `@books` marks them,
-- as parameters in this file's transaction (`db.add_books`), so this file names no book.
-- A new book is a row (`init-db`, or its first `load`), never a change here. A row is
-- never deleted, and its prefix never changes once ids carry it: a registry whose prefix
-- differs from a row's is refused.
CREATE TABLE IF NOT EXISTS book (
    id        text PRIMARY KEY CHECK (id ~ '^[a-z][a-z0-9_]*$'),
    prefix    text NOT NULL UNIQUE CHECK (prefix ~ '^[a-z]*$'),
    added_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, prefix)
);
-- @books

-- A region's prefix, from its id (grabar_shared.ids.PREFIX_SQL): computed, never written.
-- Its key to `book (id, prefix)` checks that the prefix is its row's book's, for every
-- book, where `region_book_check` named each one. Adding the column rewrites `region`
-- under its lock; the dry run on a copy of the live database times it (the plan's
-- decision 4). The revision before runs on this schema unchanged: it reads `region`'s
-- columns by name (its one `SELECT *`, typo_review's, takes an extra column), and it
-- inserts into `region` naming its columns.
ALTER TABLE region ADD COLUMN IF NOT EXISTS prefix text NOT NULL
    GENERATED ALWAYS AS (coalesce(substring(region from '^([a-z]+):'), '')) STORED;

-- Every book column names a book of the table: the tables keyed by (book, page) reach it
-- through `page`, and a region's book and prefix reach it together. Each key is added
-- only where it is missing.
DO $$
DECLARE
    fk text[];
BEGIN
    -- {table, constraint, its columns, the book table's columns}
    FOREACH fk SLICE 1 IN ARRAY ARRAY[
        ['region', 'region_book_prefix_fkey', 'book, prefix', 'id, prefix'],
        ['page', 'page_book_fkey', 'book', 'id'],
        ['alert', 'alert_book_fkey', 'book', 'id'],
        ['release', 'release_book_fkey', 'book', 'id'],
        ['practice_set', 'practice_set_book_fkey', 'book', 'id'],
        ['book_trust', 'book_trust_book_fkey', 'book', 'id'],
        ['trust_change', 'trust_change_book_fkey', 'book', 'id'],
        ['contributor', 'contributor_book_fkey', 'book', 'id']
    ] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_constraint
                        WHERE conrelid = fk[1]::regclass AND conname = fk[2]) THEN
            EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY (%s) REFERENCES book (%s)',
                           fk[1], fk[2], fk[3], fk[4]);
        END IF;
    END LOOP;
END $$;
-- the key replaces it
ALTER TABLE region DROP CONSTRAINT IF EXISTS region_book_check;

-- ------------------------------------------------------------------ correcting any line
-- An admin corrects a line whose page isn't reviewed yet (`adjudicate.admin_report`):
-- its report has no claim to sit under (maintainer, 2026-12-25). A no-op once applied.
ALTER TABLE report ALTER COLUMN claim DROP NOT NULL;
