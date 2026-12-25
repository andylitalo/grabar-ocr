# Phase 12 — hosted labeler: people correct the book-wide OCR

**Status:** deployed 2026-12-05 (`labeler_app/`, `ocr.andylitalo.com`), R0 under way ("Order of work", step 6; "Where this stands") · **Created:** 2026-11-17 · **Owner:** maintainer
**Depends on:** Phase 9's gate and its "After the gate" steps; the region-keyed migration
(`docs/backlog/region_keyed_data.md`), including moving the answers to private storage
(step 4b); the book-wide OCR run with the chosen pipeline (Phase 11: hye-calfa-n + Paddle
→ Gemini 3.1 Pro v4 → `՚ի` rule), plus the three correctors and the certainty score of
Phase 11's "Planned: corrector comparison" and "Planned: certainty score and the consensus
audit" (if no trio beats the baseline, the "likely correct" bucket stands in for the
consensus group).
**Feeds:** `corpus/` (a draft text, then the final text), Phase 11's v6 comparison (scored
on the corrections), Phase 10's test set (typed in this app's blank mode).

## Goal

Contributors log in at `ocr.andylitalo.com` and correct the OCR of the book, page by page:
first the lines the machines aren't sure of, then a growing random sample of the rest
("Progressive review"). The goal (maintainer, 2026-11-26) is as few wrong lines as the
reviewers' time allows, counted as wrong lines in this book (14,127 lines on 183 pages,
the book-wide run's count, 2026-12-04; ~400k characters). A release is published at each
**release bar** the book's 95% upper bound passes: **≤1%** (141 lines), **≤0.5%** (70)
and **≤0.1%** (14). The
review stops at 0.1% or when contributors run out. 0.5% is the realistic top bar; 0.1%
stays the goal as a stretch, which likely needs more review and more contributors than
are available now (maintainer, 2026-11-30). The v4 output is about 95% of lines
(about 99.8% of characters) correct, so the work is finding the ~710 wrong lines without
breaking the right ones.

The first deliverable is the **machine draft**: every line, published together with the
stage-0 accuracy estimates (step 9 of "Order of work"), through a draft-only export: the
machine text only, exported as kind `draft`, locking no page (maintainer, 2026-12-04).
It was published during R0, ahead of R2 (maintainer, 2026-12-15), so the machine
transcription can be read while the review goes on. Each later release (the release bars
under "Progressive review") publishes the text with its estimate, which improves as
people review. A second, blind pass covers what is still short of the target.

## Decisions (maintainer, 2026-10-11 → 2026-11-17)

### How 99.9% is reached

- One careful pass can't get there. Leftover wrong lines = OCR errors missed + correct
  lines broken, and even a careful typist slips (2 of the first 160 ceiling lines typed,
  p512 and p604, caught only because the engines read otherwise). Most of v4's remaining
  errors (7 of 9) are on lines where both engines agree, plausible enough to fool people
  too.
- So accuracy comes from the process, not from policing people:
  - **C, two blind passes + adjudication** on every line that isn't shown good enough
    by the consensus audit ("Progressive review"). Pass B corrects from the same prefill
    and never sees pass A's text. Lines where the passes agree are accepted; where they
    differ, a trusted labeler decides. If each pass catches 90% and the passes were
    independent, about 720 × 0.1 × 0.1 ≈ 7 lines stay wrong; the shared misses make it
    more, which is what E and F are for.
  - **E, a machine third reader.** Another model re-reads the human-final text with the
    image; differences go to the adjudication queue (~$20–40 for the book).
  - **F, word and consistency checks.** Words never seen elsewhere in the corpus or the
    Grabar Bible texts; recurring liturgical formulas typed two ways.
- **Breadth-first.** Pass A covers the book's flagged lines first, with the hidden audit
  lines, and E and F run on its output and on the consensus lines ("Progressive review",
  2026-11-25). Pass B is targeted by certainty. There is no review mode: a blind
  pass B costs about the same as checking A's text, and keeps the passes independent.
- **Deferred: D** (pass B starts from a different prefill). Raw Paddle or Tesseract output
  doesn't help, because it contains the agreed-line errors. Promote D only if a later
  evaluation shows a reader of similar accuracy with a different error profile.

### Line statuses and certainty

- Every line has one status: `consensus` or `flagged` (machine text, nobody has reviewed
  it; see "Progressive review"), `single` (one pass), `verified` (two passes agree),
  `resolved` (a trusted labeler settled a disagreement or a flag), or `invalid` (an
  unlisted character, or a bad crop). The corpus manifest carries the status per line,
  with `consensus` and `flagged` both shown as `machine` until the final release, when the
  certainty score and group are added per line ("What is public, and what we trust").
- Draft text per line: `resolved` → `verified` → `single` → the corrector reading
  (`consensus`, or for `flagged` the majority reading, else argon's; maintainer,
  2026-12-03). The same reading is the line's prefill.
- **A drop-cap line's capital has a status of its own**, apart from the line's: its
  letter is read and checked apart from the rest of the line (`docs/phase_11_ocr_comparison.md`,
  "Drop-cap lines", decided 2026-11-26): `typed`, `agreed` or `flagged`, by the capital
  check (Phase 11 drop-cap step 4, built in E). A flagged capital is reviewed with its
  line ("The labeling screen", "Flagged capitals go with the body text").
- **Published estimate** (each release): a point estimate of wrong lines and a 95% upper
  bound, one term per group, each from a random audit of that group's current text
  (Phase 11, "Published estimate", which also gives the α split and the planned looks).
- **Point estimate for reviewed flagged lines** before their audit (before pass B): wrong
  lines left ≈ errors found × (1 − c) / c + correct lines broken. *c* is the team's catch
  rate on plants; lines broken come from the gold lines. Gold lines are drawn from engine
  disagreements, which are harder than average, so this errs pessimistic. It is a point
  estimate only; its bound would have too much slack (Phase 11, "The flagged lines need
  their own audit").
  - **Main risk: plant realism.** If plants are easier than real errors, *c* is too high.
    Check: the catch rate on gold lines whose prefill was really wrong is a second,
    honest *c*. A large gap between the two is a warning.
- **After pass B:** capture–recapture, using Chapman's estimator (maintainer,
  2026-11-30). With *n*<sub>A</sub> errors found by A, *n*<sub>B</sub> by B and *m* by
  both, the total is (*n*<sub>A</sub>+1)(*n*<sub>B</sub>+1)/(*m*+1) − 1, so the errors
  both missed are that minus (*n*<sub>A</sub> + *n*<sub>B</sub> − *m*). The older
  Lincoln–Petersen form, (only A × only B) / both, is biased upward at small counts and
  undefined when *m* = 0; Chapman's is nearly unbiased and stays finite. Neither handles
  **heterogeneity**: errors that are hard to catch are missed by both passes, which
  inflates *m*, so the estimate undercounts. Two passes alone can't measure that. So it is
  computed per error type, and the plants give each type's catch rate in each pass, which
  shows how far the types differ. Within a type, heterogeneity stays unmeasured. It is a point estimate; the bound comes from the
  flagged audit (stage 5).
- Published as "about X% of lines wrong (95% upper bound Y%)".

### Progressive review (maintainer, 2026-11-25)

The goal is a full text as soon as possible, at an accuracy that is measured at every
step, so that fewer contributors than planned still leave a true, published figure. The
statistics (groups, the certainty score, the audit bound, its rules) are in Phase 11,
"Planned: certainty score and the consensus audit".

**Two groups of lines** come from the book-wide run: **`consensus`** (the three correctors
give the same reading and no routing rule fires) and **`flagged`** (everything else).
Every line also has a **certainty score**, the estimated chance its text is right.

**Stages:**

0. **Machine draft, published during R0** (maintainer, 2026-12-15; planned for after
   R0–R2 until then). The text only: every line's corrector reading, marked "machine
   text", with the per-group point estimate from the ceiling lines in aggregate. It goes
   out at step 9 of "Order of work", through a draft-only export: the machine text only,
   exported as kind `draft`, locking no page (maintainer, 2026-12-04). Each line's group
   and score stay private until the final release, since they would show which lines in
   a package are audit lines.
1. **Flagged lines, worst pages first.** Pass A claims pages in order of expected wrong
   lines (the sum of 1 − score over the page's flagged lines). The reviewer works through
   the page's **package** (below), not every line.
2. **Hidden audit lines, from the first page on.** Each consensus line is an audit line
   of the first round with probability 10%, by its own random number *u* (Phase 11, "The
   model behind the bound"). Its seed was made at the book-wide run (2026-12-04; the
   `cycle1` freeze holds its `seed_sha256`, `462fab948ef7…`, and the seed stays in
   `grabar-ocr-private`), and *u* is drawn from it at `load` (D1). Each package hides its
   page's audit lines. Once every page with a package has been claimed, round 1 is done,
   and its lines are a random sample of the consensus lines across the whole book. A page
   with no flagged and no audit line has no package and isn't served (`labeler_app/`,
   D1).
3. **More audit rounds over the consensus lines.** Each round raises the share (20%, 35%,
   50%, 70%, 100%; Phase 11, "Looks and α") and covers every page, in random page
   order. The bound is recomputed at the end of each round, never in between.
4. **Pass B** over the flagged lines, blind, most uncertain first. After pass A they have
   one human and no machine agreement behind them. Pass A reviews only the flagged lines,
   so at a ~90% catch rate it leaves ~10% of their errors. If flagging works, most of the
   ~710 wrong lines are flagged, so that is up to ~71 lines (~0.5% of the book) where
   0.1% allows 14. The rest of the ~710 are consensus errors, left to the audit rounds.
   A pass-A text that matches two of the three correctors is more certain than one no
   model gave, so the second kind comes first.
5. **The flagged audit**, after pass B. The flagged lines get their own random number
   *u* and rounds (10%, 25%, 50%, and 70% and 100% as a stretch for 0.1%). Audit lines go
   into packages with their current text as
   the prefill, with plants, and their changes are confirmed. A flagged-audit line goes
   to someone other than that page's pass-A and pass-B reviewers, who would likely repeat
   their own misses (maintainer, 2026-11-30). This gives the flagged lines their 95%
   bound; before it, they carry only a point estimate.

**Packages.** A claim is still one page. Its package is that page's flagged lines, its
hidden audit lines and its plants, all looking alike: the same pill, and each line shown
on the pick screen with its options, shuffled and with their differences marked (the
trio's distinct readings, plus a differing engine reading when that leaves fewer than
two; maintainer, 2026-12-04, "The labeling screen", "Readings in pass A"). Audit lines
come only from the same page: a line from another page would give itself away by the
jump. A few lines show an empty box instead of options ("Audit", blank-typed lines).
They are drawn from both audit and flagged lines, so an empty box doesn't mark an audit
line, and they carry no plants.

**Release bars** are labels on the book's 95% bound at the end of a round, not separate
tests. A bar is passed when the book's bound (the consensus bound plus the flagged bound)
is within it; no share is set aside for either group (Phase 11, "Release bars, on the
book's total"). The book-wide run gave 11,235 consensus and 2,892 flagged lines (frozen,
`cycle1`); `load` makes 25 more flagged, the consensus lines whose drop-cap capital is
flagged ("The labeling screen"; `reports/phase11_capitals.md`), so 11,210 and 2,917. By
what pass A shows, the consensus lines are 8,118 with one option and 3,092 with several,
the flagged lines 963 and 1,954 (groups after `load`; recounted 2026-12-06, once an engine
reading differing from the trio's only by the `՚` of `՚ի` stopped adding an option, and
again once the fold upper-cased chapter numerals, "Text rules"; claims made before keep
the strata they were given). The bars are 141, 70 and 14
lines of the book; when each is first passed, by scenario, is projected in Phase 11,
"Projected bounds through the whole review".

**Before pass B, no bar** (maintainer, 2026-11-30). The flagged lines get their bound only
from the flagged audit, which follows pass B. Until then each release publishes the
book's point estimate and the consensus group's bound for that group only. Short of a bar,
the last bar passed stands.

**Which round next.** The bars don't split the error budget, but reviewers' time is still
divided between the groups: after pass B, the next round is the one projected to lower
the book's bound most per line checked (Phase 11). The order can follow the data, since
the looks and their α are fixed in advance.

**If contributors run short,** each stage still leaves a true published figure (the
estimate below). The order of the stages is chosen so that each hour of review removes
the most expected wrong lines first, with the audit running from the start.

**The error types consensus lines have** (for the audit plants), a list that grows:

1. the ceiling's agreed-but-wrong lines: tone-code letter-numerals (`բձ.`→`բկ.`, `դկ.`→
   `գկ.`, `աձ.`→`այ.`), a letter inside a word (`ճըգ`/`ճըդ`, `զոգի`/`զողի`), a dropped
   letter (`եդեալքդ`→`եդեալդ`), a capital at a passage start, a comma read as a period;
2. the engines' confusions mined from their disagreements (Phase 11's v3 rules: Չ/Ձ/Զ,
   չ/շ, զ/ղ, է/ե, գ/դ): a confusion one engine makes where they disagree is likely made
   by both elsewhere;
3. the losing reading of each 2-against-1 split that a reviewer settles: a mistake a
   strong model really made;
4. every error the audit finds.

**Plants are drawn uniformly over the types a line allows, with no per-type weights, and
*c* is one rate pooled over all types** (maintainer, 2026-12-08): the type mix can't be
measured reliably (type 1 has 4 typed errors, and type 2 disagrees with it), and weights
would mean fixing ratios by hand. A plant goes only where its type can occur (a tone-code
plant on a line with a tone code). Types 3–4 can still add types to the list; a new type
joins the uniform draw. The realism check ("Audit") compares the catch rate on plants
with the catch rate on real errors.

**Finding: the mix as measured** (2026-12-08, on the frozen run's seed bundle,
`runs/labeler_seed/cycle1`; readings folded with the `՚ի` rule). Type 2: each engine's
reading against the trio's agreed reading on the 13,335 lines where the trio agree (26,670
readings), counting only the errors a plant reproduces, gives confusable 2,254 (85.1%),
tone-code 204 (7.7%), dropped letter 190 (7.2%) and missing `։` 1. 59% of the differences
fit no plant type; the most common is a missing `․` (155), a possible future plant type.
Type 1, the typed ceiling lines the trio agree on but get wrong: 4; a plant could
reproduce 2 of them, and neither is a confusable (95% upper bound 78%), against type 2's
85%. The uniform draw gives consensus lines confusable 36.9%, dropped letter
42.4%, missing `։` 20.5% and tone code 0.2% (#108).

### Releases

- **R0:** the maintainer alone: real pages, and the practice flow tried with a second,
  test account (maintainer, 2026-12-07: admins never practise, and the maintainer types
  the keys, so practising on them would test nothing). Tests the operational unknowns
  (see "Risks to test in R0").
- **R1:** the trusted-labeler adjudication queue (on the pick screen, "The labeling
  screen") is built, with known-answer items and the whole-line confirm ("R1 design";
  maintainer, 2026-12-11). Recalibration pages were dropped then.
- **R2:** invited contributors.

### R1 design (decided, maintainer, 2026-12-11)

Scoped by the maintainer, 2026-12-10, in two parts: **Part 1**, recalibration pages and
the trusted labelers' queue, designed ready to build; **Part 2**, the two R0 risks that
feed the queue's design, counted, each with the rule that decides it. Proposed
2026-12-10 (#139) and decided by the maintainer on 2026-12-11. The counts come from a
read-only snapshot of the live database taken 2026-12-10: 12 done claims, all the
maintainer's, with 344 package lines, 350 saves, 12 plants and no decision or report.
They are aggregates only.

#### Part 1a: recalibration pages are dropped

Recalibration is not built (maintainer, 2026-12-11; "Considered and not chosen"). At the
4% plant rate each person already gets about one rate plant per page (R0: 12 plants on
13 claims), so the plant-miss window of 6 renews every ~6 pages (20 before 2026-12-15). Recalibration would
add 3 plants per 26, 51 or 101 pages, only 3–12% more. It is revisited if R2 shows drift
that the plants miss. So `plant.source` stays `rate`, and `adjudicate.counted_plants` and
the export are unchanged.

#### Part 1b: the trusted labelers' queue

Built in D2 ("The labeling screen", the pick screen): the queue at `GET /api/pick/next`
and `POST /api/pick/{lease}`, with derived items (a change on an audit line, a report)
and 5-minute leases. Deciders have role `trusted` or `admin` and pass `practice.gate`.
Nobody decides an item they made, nor one on a page where they hold or held any claim.
Home shows the count waiting. Pass A against pass B, and E's differences, come with pass
B and E (steps 10 and 12), not in R1. Decided for R1 (maintainer, 2026-12-11):

- **Who decides what.** As built, plus known-answer items (below), which any decider may
  get, except a gold line on a page they have claimed, and each gold line at most once
  per decider. Decided beside the design (orchestrator, 2026-12-11):
  - a check comes only from a gold line on a page whose pass A someone else has done, as
    a real item's line does; never from a practice page (its key was shown as practice
    feedback), nor from a line the decider has decided;
  - afterwards the line never comes to that decider as a real item, and its page is
    never served to them for review, in pass A or pass B (`claims.CHECKED_PAGE`).

  **There is no override for an admin's own pages:** a confirmed audit
  change counts as a find in the bound, so it needs a second person. Items on the
  maintainer's own pages wait for R2 (none is open today).
- **Making a trusted labeler: a control on the admin page**, beside the trust control
  (P1b, #119), not a CLI command. It sets a contributor's role to `trusted` or back to
  `contributor`, with a required note. It has the same admin guard as the trust route,
  and there is no control on an admin's row: admins stay set by `labeler.cli
  add-contributor`. Each change is recorded in `role_change` and logged as one JSON line
  (`{"role_change": …}`, with the ids, the role and the admin). The admin page shows what
  the maintainer judges by (pages, plants caught, gold agreement); it is not a gate.
- **Known-answer items** (D3's traps, moved into R1). A gold line is shown as an item
  with two readings: the answer, and the line's reading nearest to it that is wrong (of
  the trio's and the engines' readings, folded, by edit distance, so the item looks like
  an ordinary change). Both carry the same plant in the part they share
  (`plants.draw_shared`). It is scored like a plant (`plants.caught`): picking either
  reading keeps the plant, and typing the line can undo it. Of the 172 gold lines, 82
  have a wrong engine reading, so they can make an item; fewer once a shared place is
  required.
  - **Mixed in:** when a decider asks for the next item and a real item is open to them,
    a known-answer item comes first with probability `known_rate`, 0.10 (a new `config`
    key), with at most one unanswered at a time. It never comes when no real item is
    open, so the queue is never all checks. Home's count shows real items only.
  - **Never a decision:** the export reads every `decision` row as the line's
    `resolved` text, so a known-answer item's answer stays in its own table, and the
    item's payload and response look like any other.
  - **Blind** (orchestrator, 2026-12-11): home's decide card shows only the count of
    real items, naming no line; the item's `id` is a random token (`pick_lease.token`),
    so neither it nor its order tells a check from an item; the payload's fields and
    their kinds are a real item's.
  - **For the person:** a miss counts in the plant-miss window. Home shows "Checks in the
    queue: found X of Y", and its Results list each one as the reveal shows a plant: the
    planted span and the note, the same as a page's reveal, but naming no line
    (orchestrator, 2026-12-11).
  - **Recorded:** besides whether the plant was undone, which reading the answer was
    scored against (`side`: `answer` or `wrong`; orchestrator, 2026-12-11).
  - **Admins see checks' answers** (orchestrator, 2026-12-11): the admin plant list
    shows each check as the reveal does, and the reading it was scored against, with
    the plant undone, may be the gold answer. Fine while the maintainer, who typed the
    gold, is the only admin; revisit if a second admin is added.
- **The whole-line confirm** (Part 2(a): the rule says it is needed): on the pick screen
  a number key prefills that reading instead of saving it, and Enter confirms the line
  (what ⌥ + a number and Enter already do). The pick screen is both pass A's review
  screen and the queue's, and Part 2(a)'s events are pass A's, so the confirm applies to
  both. Each save and decision keeps its `seconds`, so the time per line with the confirm
  is measured against R0's.
- **Schema:**

  ```sql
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
      UNIQUE (region, contributor)
  );
  -- The pick screen's item id, random (orchestrator, 2026-12-11).
  ALTER TABLE pick_lease ADD COLUMN IF NOT EXISTS token text NOT NULL
      DEFAULT replace(gen_random_uuid()::text, '-', '');
  CREATE UNIQUE INDEX IF NOT EXISTS pick_lease_token ON pick_lease (token);
  INSERT INTO config (key, value) VALUES ('known_rate', '0.10') ON CONFLICT (key) DO NOTHING;
  ```
- **Routes:**
  - new, `POST /api/admin/contributors/{contributor}/role`: `{role: "trusted" |
    "contributor", note}`, which returns `{contributor, role}`. Admins only; 422 on an
    empty note or another role, 409 on an admin's row;
  - `GET /api/admin/contributors/{contributor}/practice` (the trust control's report)
    lists the role changes beside the trust changes;
  - `GET /api/pick/next` and `POST /api/pick/{lease}` keep their payloads, but the
    item's `id`, and so `{lease}`, is the lease's random token (orchestrator, 2026-12-11);
  - `GET /api/progress`'s `decide` gains `checks: {found, of}`, and loses `lines`
    (orchestrator, 2026-12-11: checks stay blind);
  - new, `GET /api/pick/checks`: the decider's scored known-answer items, as reveal
    entries;
  - `GET /api/admin/stats` gives each contributor `decisions` and `checks`, and lists
    known-answer items among the plants (`source: known`). It also gains `both_wrong`:
    Part 2(a)'s counts and the rule's reading of them.
- **Screens:**
  - the admin page: a "Trusted labeler" control beside each trust control, asking for
    its note; the contributors' decisions and checks; a "Both readings wrong" tile;
  - home: for deciders, the checks line and its Results;
  - the pick screen: the confirm.
- **Tests:**
  - the role control: an admin sets trusted and back, and the change is recorded with
    its note and logged; a non-admin is refused; an empty note, an admin's row or the
    role `admin` is refused; a contributor made trusted can decide, and one set back
    can't;
  - who decides: not their own item, not one on a page they claimed; a contributor or
    paused decider is refused; a known-answer item never on a page the decider claimed,
    and never twice;
  - the mix: none while no real item is open; at most one unanswered;
  - scoring: a pick keeps the plant, a typed restore undoes it, a tie is a miss; no
    `decision` row, and the export and `certainty.json` are unchanged by any answer; the
    payload has no field that tells a check from an item;
  - a miss enters `recent_plants`; `progress.decide.checks` and `/api/pick/checks`
    agree;
  - the confirm: a number key fills the box and saves nothing; Enter saves it as that
    reading picked (`key`), and an edit saves typed text;
  - the schema applies over a database holding work.

**PRs, in landing order** (maintainer, 2026-12-11). Each targets `main`; none stacks on
another. Schema changes need `init-db` on Cloud SQL after a backup (maintainer):

1. **R1-1, trusted labelers:** `role_change`, the role route and the admin page's
   control, the contributors' decisions, and the "Both readings wrong" tile from pass A's
   shared plants. Built (#140): `admin.set_role`, `admin.both_wrong` (its fields in
   `labeler_app/README.md`); set back, a decider's held item is let go at once. Needs
   `init-db` after a backup.
2. **R1-2, known-answer items:** `known_item`, `known_rate`, the mix in
   `adjudicate.next_item`, the answer in `adjudicate.decide`, `PERSON_PLANTS`, home's
   checks, `GET /api/pick/checks`, the admin plant list, tests. Built (#141): `known.py`
   (the fields in `labeler_app/README.md`); known-answer items also join Part 2(a)'s
   count (`admin.both_wrong`, `known`); the orchestrator's additions above (checks blind,
   drawn from pages done by others, kept off their decider's review). Needs `init-db`
   after a backup, before this code is deployed: it reads `pick_lease.token`, and the
   code before it runs on the new schema.
3. **R1-3, the whole-line confirm:** the pick screen's number keys prefill, and Enter
   confirms, on pass A's screen and the queue's. Built (#142): a number key or a
   click puts the reading in the box, as ⌥ + its number does, and saves nothing; Enter
   saves it unedited as that reading picked (`key`), edited as typed text; the same on
   practice pages, and for a known-answer item as for a real one. `seconds` still runs
   from the line shown to the save. Screen only (`web/`): no schema change, no
   `init-db`. Decided (orchestrator, 2026-12-11): practice keeps the confirm; saves
   before and after it are told apart by the deploy's time, with no marker column.
   Decided (maintainer, 2026-12-11): in the box, a plain number key 1..n switches the
   reading, as a click would, while the box holds a reading unedited, the caret at its
   end and nothing selected; otherwise it types its digit. So `1`, `2`, Enter saves
   reading 2, never the reading with a stray `2`.

**Overlap with #130** (accuracy tiers, open): it adds `adjudicate.counted_plant_rows`
through `counted_plants`, and changes `accuracy.py` and `export.py`. R1 changes neither
`counted_plants` nor export's counting, so its numbers are untouched. R1-2 edits
`adjudicate.py` beside #130's addition, so whichever lands second rebases.

#### Part 2: what R0 has measured

**(a) Both readings wrong on the pick screen.** On the adjudication screen, no event has
happened yet: there is no decision, known-answer items aren't built, and every item would
be on the maintainer's own pages. Pass A uses the same screen, though, and its plants on
lines with several options are the same event: every reading carries the planted error
in its shared part, and the readings differ elsewhere. They count as events (maintainer,
2026-12-11). Pass A has scored 9 such plants; 4 were undone and 5 were kept by picking a
planted reading. Of the 4, 3 were typed at the first save, and 1 was picked and then
corrected. The 2 plants on one-option lines were both undone. The 5 misses fall on 4 of
the 12 pages.

- **Rule** (maintainer, 2026-12-11): call *k* the shared plants undone, out of *n* scored
  on the pick screen (pass A's lines with several options, and known-answer items once
  built), with one-sided 95% Clopper–Pearson limits:
  - a whole-line confirm is needed when the upper limit is below 0.90, the catch rate
    the plan's projections assume;
  - it isn't needed when the lower limit is at least 0.75, about the *c*<sub>L</sub> the
    plan projects at the first consensus look;
  - otherwise, collect more.
- **Result: a confirm is needed.** 4 of 9, upper limit 0.749. All 9 come from one reader,
  mostly from the first R0 sessions. Reversing it would take 35 undone of 40, that is 31
  more events, all undone, about 41 more pages at R0's 0.75 per page. So R1-3 builds the
  confirm (maintainer, 2026-12-11).
- **Time per line without a confirm** (first saves): a reading picked on a line with
  several options takes a median of 8.2 s (n = 231), on a one-option line 7.4 s (92); a
  typed multi-option line takes 36.5 s (12). The time with the confirm is measured once
  R1-3 is deployed, as the median over at least 100 option lines, beside its catch rate
  under the same rule.
- **With the confirm** (a read-only snapshot of the live database, 2026-12-23, aggregates
  only; R1-3 live since `labeler-00027-qlz`, 2026-12-11T21:09Z): 9 done pass-A claims,
  all the maintainer's, with 202 first done saves on lines shown with readings, median
  9.3 s. A reading picked on a multi-option line: 9.8 s (n = 132), against 8.2 s before;
  on a one-option line: 7.8 s (61), against 7.4 s; typed: 18.2 s (9). Plants drawn at the
  rate on those claims: multi-option 5 undone of 7 (before: 4 of 9), one-option 0 of 1
  (before: 2 of 2).
  - **What they show.** The 100-line condition is met (193 picked option lines). A pick
    takes about 1.6 s longer on a multi-option line and 0.4 s on a one-option line. If
    those differences are the confirm's, over the review's ~4,950 multi-option and
    ~14,400 one-option checked lines (the ~198 and ~577 plants at 4%, "Audit") the
    confirm costs about 2.2 and 1.6 hours. Under Part 2(a)'s rule, 5 of 7 has one-sided
    95% limits 0.341 and 0.947: **collect more**.
  - **What they don't.** The plants are few: 8 since the deploy. Every save is the
    maintainer's, who knows how plants are made and decided on the confirm, so the catch
    rate after the deploy can't be told apart from a reader learning, and the times
    can't be told apart from other screen changes or the pages' mix since 2026-12-11.
    The typed lines (9) are too few to set beside R0's 36.5 s (12 typed multi-option
    lines). Nothing here reverses the decision for the confirm (4 of 9, upper limit
    0.749); a reversal needs a lower limit of at least 0.75. **The confirm stays as
    built** (maintainer, 2026-12-23, #179), and is looked at again with R2's readers.

**(b) Plant realism.** Plants: 11 scored, 6 caught (one-option lines 2 of 2, several
options 4 of 9).

- **Real errors on gold lines: 0, and with today's gold lines there can't be any.** All
  172 gold lines' machine text equals their answer: the typed lines the machines got
  wrong are among the 46 named beside their answers in `reports/` and `docs/`, which
  `load-gold` leaves out. Gold lines also rarely reach a package: only 1 so far in 12
  pages, since 142 of the 172 are consensus lines, which join a package only as audit
  lines.
- **Blank-typed audit lines: 0 finds.** 1 was saved in 12 pages (7 lines were shown
  blank, 6 of them flagged), and no change has been confirmed, since there is no
  decision. At the plan's rates (3% of ~8 audit lines a page, the consensus group's 1.81%
  error rate) that is ~0.004 real errors a page, about 6 over the whole review's ~340
  blank audit lines (Phase 11, "Catch rate": "a handful"): never enough to decide
  anything.
- **Rule** (maintainer, 2026-12-11): plants are easier than real errors when the real
  errors' catch rate has a one-sided 95% upper limit below the plants' ĉ. Phase 11's
  fixed rule stands either way: if the gold lines' catch rate is below the plants'
  *c*<sub>L</sub>, the bound uses the gold lines' lower limit. Against plants at 0.90, a
  15-point gap (real errors at 0.75) shows by 14 real errors, the target, and a 10-point
  gap by 33. A smaller gap stays unseen.
- **Measured in R2, not R0** (maintainer, 2026-12-11). No R0 page can show a real error
  with a known answer to a reader who doesn't know it, since the maintainer typed the
  gold. Lines like that are grown from R0 instead. On 7 lines in 12 pages (~0.6 a page),
  the maintainer typed text that matches none of the readings, so every reading shown
  was wrong. Once each is verified against its crop, as the practice keys were, it is a
  real error with a known answer. 14 such lines need about 12 more R0 pages. In R2 they
  are served to other deciders as known-answer items with no plant, scored as right when
  the save equals the answer, beside the planted ones on the same screen. Their
  verification and serving are designed when the 14 exist: decided in Part 3,
  2026-12-23, with 16 such lines.

#### Part 3: grown checks (decided 2026-12-23, maintainer, as recommended; #179)

The real errors with known answers that Part 2(b) grows from R0, designed now that there
are enough of them (maintainer, 2026-12-23). From a read-only snapshot of the live
database taken 2026-12-23, aggregates only: 21 done pass-A pages, all the maintainer's.
On 20 lines that aren't gold, the maintainer's final save matches none of the readings
shown, compared after `grabar_shared.text.normalize` (~0.95 a page, against ~0.6 by
2026-12-10). 1 of them is on a practice page and 3 are on the two pages to be promoted in
the next practice set, which leaves 16, against the 14 the rule needs. Their ids and
texts are never written in this repo.

A **grown check** is a known-answer item with no plant: a line every reading of which
was wrong, served on the pick screen with two of those readings. Its answer is the
maintainer's R0 save, verified on the crop. It sits beside the gold lines' planted checks
(Part 1b, `labeler.known`), and both are blind in the same way.

1. **Which lines qualify** (`labeler.cli grow-checks`, built like `promote-practice`). It
   reads the database and writes nothing to it. `--check` lists the qualifying lines and
   why the rest don't, by line id and reason, never with text. `--transcriptions DIR`
   writes the private files (2). A line qualifies when:
   - its final text (`export.finals_of`) is the latest done save of a done pass-A claim
     by an admin (R0's are the maintainer's). There is no decision or report on the line
     and no open adjudication item, and no known-answer item on it is unanswered. An
     unanswered grown check on it doesn't count: otherwise `load-grown` would refuse the
     whole set whenever one is out (maintainer, 2026-12-23, G2-D3). A line two passes
     agree on (`verified`) is left out too (orchestrator, 2026-12-23);
   - that text, read with today's rules, matches none of the options the line was shown
     in pass A, and has no character outside the allowlist. A line shown blank (stratum
     `none`) is compared with all of its readings;
   - it isn't gold, and its page isn't a practice page;
   - its final save has no typo mark. A decider who typed the
     intended form would be scored wrong on a convention, not on a reading;
   - it can make an item (3): it has two distinct wrong readings with no character
     outside the allowlist. Since G2-D4 (maintainer, 2026-12-23) one of them is the
     machine text, so that must be there, inside the allowlist and not the answer
     (`grown.item_problems`, which `make` uses too).

   The three lines on the pages promoted next drop out because that practice set is
   loaded first: those pages are practice pages by then, so there is no option to skip
   pages (maintainer, 2026-12-23). The orchestrator runs it on the live database, as it
   runs `promote-practice --check`.
2. **Verification**, as the practice keys were verified ("Practice pages"):
   - **The answers** go in `grabar-ocr-private/transcriptions/grown/page_<N>.json`, one
     file for each page with a qualifying line, holding those lines only. Each file is
     the `/transcribe` records (`{text, status, prefill, typed_as, at, by}` plus
     `grown: {submission, final_status}`), written by `grow-checks` through
     `grabar_shared.jsonfmt` with one record per line, byte for byte as `promote-practice`
     writes a promoted key. Region ids are unprefixed, in the book's own form
     (`ids.own`).
   - **The verdicts** go in `grown/verify_<N>.jsonl`, in the `practice-verify` v1 format
     unchanged (`grabar_shared.practice`: a header, then one verdict per line,
     appended). Poorly printed letters, if any, go in `grown/worn_<N>.jsonl`
     (`practice-worn` v1). No new format.
   - **The tools.** `dev/line_review/practice` `check`, `verdict`, `validate` and `worn`
     gain `--task grown` (the default stays `practice`). For `grown`, the sheet and the
     readiness check cover only the lines with a record, not the whole page. A Claude
     Code session on the Mac compares each line with its crop (`check --hires`) and
     records its verdicts. It may read `transcriptions/grown/` and nothing else in the
     private repo. The maintainer settles on the scan each line not marked `agree`. On a
     `key-wrong` the maintainer accepts, either the line is corrected in the labeler (an
     admin report, decided) and `grow-checks` is run again, or it is dropped. Each verdict
     is pinned to the text's sha256, so a text retyped after its check is refused.
   - **Loading** (`labeler.cli load-grown TRANSCRIPTIONS`, into `grown_answer`). It
     refuses the whole set unless every record is marked `agree` at its current version,
     every poorly printed letter fits, and every line still qualifies (1) with its final
     text equal to the record. It refuses a transcriptions folder inside this repo, as
     `load-gold` does. Loading again replaces the set: a line that left the files, or
     that no longer qualifies, is withdrawn (`withdrawn`, below) and kept for the checks
     answered on it.
3. **Serving**, mixed in beside the planted checks:
   - **The mix.** `adjudicate.next_item` draws a check as it does now: with probability
     `known_rate` (0.10), only while a real item is open to the decider, and at most one
     unanswered at a time, of either kind. When one is drawn, it is a grown check with
     probability `grown_share` (a new `config` key, 0.5) if one is open to the
     decider, else a planted one; and a grown check when no planted one can be made. The
     share of checks in the queue stays the same, and planted and grown checks reach the
     same deciders over the same weeks, so they compare like for like.
   - **Exclusions,** as a planted check's: only a line on a page whose pass A someone
     else has done. Every R0 page is the maintainer's, so none is ever served to the
     maintainer, who typed the answers. It is never on a page the decider has claimed,
     in any pass, released or lapsed too; never on a line they decided; never on a line
     among the real items open to them (`skip`); and each line comes at most once per
     decider (`UNIQUE (region, contributor)`). Afterwards the line never comes to them
     as a real item (`adjudicate._mine`), and its page is never served to them for
     review (`claims.CHECKED_PAGE` reads both tables). It is never drawn on a withdrawn
     answer or a practice page. An unanswered one is never served once its answer is
     withdrawn or its page claimed, as `known.pending` works now.
   - **Its two readings.** (Since G2-D4, maintainer, 2026-12-23: the line's machine text
     and the other wrong reading nearest the answer; 5.2.) Every reading was wrong, so the
     item shows the line's two distinct wrong readings nearest the answer: of the trio's and the engines'
     readings, read with today's rules, by edit distance, as `known.wrong_reading`
     picks one. They are shuffled under opaque keys and highlighted as any item's are
     (`readings.marks`), with no plant. Like a real item's two texts, both are plausible
     machine texts. Like a planted check's, picking either is wrong, and only typing the
     line can be right. A line whose readings give a single wrong text, because every
     reader read it the same way, makes no item. Pairing it with a partial fix (the
     answer with one of the reading's differences left in) is revisited only if fewer
     than 14 lines survive the selection.
   - **Blind:** the lease's random token, the payload's fields and kinds as a real
     item's, and home's count of real items only (Part 1b).
   - **Scored** right when the save, read with today's rules, equals the answer, as the
     gold agreement compares (`admin._gold_agreement`). Recorded: `matched`, the pick or
     the typed text, `seconds`, and two edit distances to the answer, the save's and the
     nearest reading's. With them a looser reading (a save nearer the answer than any
     reading) can be reported beside the rule's, which uses equality.
   - **Never a decision:** the answer is stored in `grown_item`, as `known_item` stores
     a planted check's. The export and `certainty.json` are unchanged by any answer.
   - **For the person:** silent, as gold lines are ("Gold lines are never
     revealed"). A grown check is not in home's checks, not in its Results, and not in
     the plant-miss window, whose 3 of 6 was set on plants; grown checks are expected
     to be harder. A save that isn't the answer raises an alert to the maintainer
     (`grown disagreement`), which names the item and never the text. The maintainer
     judges it on the crop. If the answer was wrong, the line is corrected (an admin
     report, decided) and its answer withdrawn as `wrong`, and the checks answered on
     it leave the count.
   - **Schema:**

     ```sql
     -- A grown check's answer (Part 3): an R0 save that matched no reading shown,
     -- verified on its crop (grabar-ocr-private/transcriptions/grown/). Private.
     CREATE TABLE IF NOT EXISTS grown_answer (
         region       text PRIMARY KEY REFERENCES region,
         book         text NOT NULL,                          -- as built (G1, #183)
         page         integer NOT NULL,
         answer       text NOT NULL,                          -- folded, as gold
         raw          text NOT NULL,                          -- the text as verified
         submission   bigint NOT NULL REFERENCES submission,  -- the save it grew from
         source       text NOT NULL,                          -- grown/page_<N>.json
         verified     jsonb NOT NULL,                         -- the verdict it was loaded with
         loaded_at    timestamptz NOT NULL DEFAULT now(),
         withdrawn    text CHECK (withdrawn IN ('practice', 'changed', 'wrong')),
         withdrawn_at timestamptz,
         FOREIGN KEY (book, page) REFERENCES page (book, page),
         CHECK ((withdrawn IS NULL) = (withdrawn_at IS NULL))
     );
     -- A grown check drawn for a decider: no plant; never a decision.
     CREATE TABLE IF NOT EXISTS grown_item (
         id           bigserial PRIMARY KEY,
         region       text NOT NULL REFERENCES grown_answer,
         contributor  bigint NOT NULL REFERENCES contributor,
         lease        bigint UNIQUE REFERENCES pick_lease,    -- item 'grown:<id>'
         drawn_at     timestamptz NOT NULL DEFAULT now(),
         client_id    uuid UNIQUE,
         pick         text,
         raw_text     text,
         seconds      double precision,
         answered_at  timestamptz,
         matched      boolean,   -- the save, read with today's rules, is the answer
         distance     integer,   -- the save to the answer
         nearest      integer,   -- the nearer reading shown to the answer
         UNIQUE (region, contributor)
     );
     INSERT INTO config (key, value) VALUES ('grown_share', '0.5') ON CONFLICT (key) DO NOTHING;
     ```

     These are tables of their own, not a kind on `known_item`. Its plant columns are
     `NOT NULL`, and five readers count its rows as plants (`claims.PERSON_PLANTS`,
     `known.counts`, `admin.both_wrong`, `admin.plant_history`, `admin.contributors`). A
     kind column would need every one of them to filter, and a reader that missed it
     would count a real error as a plant. The readers that must see both kinds are
     `known.pending`, `claims.CHECKED_PAGE`, `adjudicate._mine`, `promote-practice`'s
     unanswered check, and `decide`'s lookup by `client_id`.
4. **What it measures and where it is shown.** Part 2(b)'s rule: plants are easier than
   real errors when the grown checks' rate, *k* matched of *n* answered (leaving out
   answers withdrawn as `wrong`), has a one-sided 95% upper limit below the plants' ĉ.
   - **The plants it is set against:** the planted checks answered over the
     same weeks, with the same screen, deciders and both readings wrong, with pass A's
     pooled ĉ shown beside them.
   - **What *n* counts:** answers, each line once per decider, with the
     distinct lines shown beside. Several deciders answering the same 16 lines aren't
     independent errors, so the limit is optimistic while there are few lines.
   - **On the admin page:** a "Real errors on the pick screen" tile beside "Both
     readings wrong": answered, matched, the upper limit, the planted checks' ĉ, and the
     reading, `plants easier` or `not shown`, with *n* against the 14. Below it, the
     answered grown checks, each with its line, save and answer, for the maintainer to
     look at (admins see checks' answers already, Part 1b). `GET /api/admin/stats`
     gains `grown`.
   - **Not in the bound.** Phase 11's fixed rule says that if gold lines
     with a wrong prefill have a catch rate below the plants' *c*<sub>L</sub>, the bound
     uses the gold lines' lower limit. That rule is about pass A's catch rate. Grown
     checks measure deciders on the queue, so they are shown and not fed to the bound,
     and the maintainer decides what a gap changes once one shows.
   - **Withdrawn, when its page becomes a practice page.** No new check is drawn there
     (`draw` leaves practice pages out), an unanswered one is never served,
     `promote-practice` refuses a page with an unanswered grown check as it refuses one
     with a planted check, and the next `load-grown` marks the answer `practice`. Its
     answered checks stay counted, since they were answered blind before. A line whose
     final text changes later (a decision, a report, a later save, pass B) is withdrawn
     as `changed`: `draw` needs the line's latest done save to still be `submission`,
     with no decision on the line.
   - **Released pages.** Once a release with human text publishes a page, its final
     texts, the grown answers among them, are public in the export, where a decider
     could look one up. So `draw` skips lines on pages in such a release
     (`release.pages`). Planted checks have the same exposure, since a gold line
     reviewed right has its answer as its final text, so they take the same rule, in
     G2.
5. **The PRs**, in landing order. Each is code with its tests; the answers are private,
   so there is no data PR here:
   1. **G1, selection and loading** (targets `main`): `grow-checks`, `load-grown`,
      `grown_answer` in the schema, `practice --task grown`, and their tests. It needs
      `init-db` after a backup before `load-grown` runs. Then the orchestrator runs
      `grow-checks --check` and `--transcriptions` on the live database, the Claude
      check and the maintainer's look follow, the master commits the files to
      `grabar-ocr-private`, and `load-grown` runs. **Built** (#183): `labeler.grown`
      (`candidates`, `write`, `load`; its rules and fields in `labeler_app/README.md`),
      `known.wrong_readings` (the *n* nearest, which `known.wrong_reading` now takes the
      first of), and `dev/line_review/practice --task grown`. `grown_answer` carries its
      `book` and `page`, a foreign key to `page`, as the other page tables do
      (orchestrator, 2026-12-23). A line shown with a plant is compared with its options
      with the plant undone. `raw` holds the text as verified, and `withdrawn` and
      `withdrawn_at` are set together (a `CHECK`; maintainer, ratified 2026-12-23). A line
      that stops qualifying, its page promoted or its save changed, leaves by running
      `grow-checks --transcriptions` again, then `load-grown`. It needs its own
      `init-db` after a backup, which only adds the table: the book key's migration
      (#176, #178) ran live with #180.
   2. **G2, serving and the tile** (stacked on G1, or after it lands): `grown_item`,
      `grown_share`, the mix, the scoring, the exclusions in the readers listed above,
      the alert, `promote-practice`'s refusal, released pages skipped for both kinds of
      check, and the admin tile and list, with tests. Its draw takes grown answers of
      the decider's chosen book only (`grown_answer.book`, `claims.chosen_book`), as
      `known.draw` does since serving by book (#182). G1 is per book already: each
      command takes `--book`.
      Tests cover: no plant and no `decision` row; the export and `certainty.json`
      unchanged; a payload no different from a real item's; never on a page the decider
      claimed, never twice, never to the maintainer on R0 pages; at most one check of
      either kind unanswered; nothing on home, in Results or in the miss window; a
      withdrawn or practice-page line never drawn; and the schema applied over a
      database holding work. It needs `init-db` after a backup, before its deploy, and
      it should be live before R2's invites so the first R2 decider is measured.
      **Built** (#190): `grown.pending`, `draw`, `make` and `answer`, mixed in by
      `adjudicate.next_item` (`_draw_check`), with `admin.grown` and the admin
      Overview's "Real errors on the pick screen" (`labeler_app/README.md`). Ruled
      (maintainer, 2026-12-23, on the choices this design left open):
      - **G2-D1:** the planted checks of the same weeks are those answered by the
        deciders with a grown check answered on the book, each from when their first
        grown check was drawn;
      - **G2-D2:** `labeler.cli withdraw-grown LINE --wrong` withdraws a loaded answer
        found wrong (refused unless the line's answer is loaded; it sets `withdrawn_at`
        and logs the ids), so the checks answered on it leave the count;
      - **G2-D3:** `grow-checks` ignores unanswered grown checks (1);
      - **G2-D4:** a grown check shows the line's machine text and the other wrong
        reading nearest the answer, so it stays blind against the public draft, where a
        real item's machine text is too. A line with no usable machine text, or no other
        wrong reading, makes no item. Planted checks have the same gap (their two
        readings needn't include the machine text): open, a follow-up the orchestrator
        has queued;
      - **G2-D5:** the tile reads `collect more` until *n* reaches 14, then `plants
        easier` or `not shown`.

      Built so in #190 too: a line counts as changed when its latest save of any status
      isn't the answer's, or a decision is on it, and then it is neither drawn nor served;
      `promote-practice` refuses on an unanswered grown check whose answer isn't
      withdrawn; `pending` skips practice and released pages. Not deployed: it needs
      `init-db` after a backup, before its deploy.

**Decided** (maintainer, 2026-12-23, #179; every item as recommended): the confirm stays
as built (Part 2(a)); the answers in `grown/page_<N>.json` with `verify_<N>.jsonl` and
`worn_<N>.jsonl` beside them; two tables of their own; a line with a single wrong
reading left out; `grown_share` 0.5; the person sees nothing, and a miss alerts the
maintainer as a `grown disagreement`; the rate set against the planted checks of the
same weeks, *n* counting answers, shown on the admin page and kept out of the bound;
released pages skipped, for planted checks too; the commands and route fields as listed,
without `--skip`; G1, then the live run, the check and `load-grown`, then G2.

### Cloud

```
 browser ──HTTPS──> ocr.andylitalo.com: Firebase Hosting (static frontend, managed TLS)
                        │  /api/** rewrite
                  Cloud Run: FastAPI (1 vCPU / 512 MiB, min 0, max 2 instances)
                   │              │                 │
          Cloud SQL Postgres   GCS, private     Secret Manager
          (accounts, claims,   (page images)    (DB password)
           submissions, ...)
     Firebase Auth / Identity Platform (email + password; sign-up off)
```

- **Project:** `grabar-ocr` on the lectionary's billing account, in us-central1. It keeps
  the org's Workspace-only IAM rule; Cloud Run is made public with
  `--no-invoker-iam-check` instead of an override (see the infrastructure smoke test).
- **Frontend:** Firebase Hosting serves the static files and rewrites `/api/**` to Cloud
  Run. Its custom domains are generally available and the certificate is managed. Firebase
  Hosting strips every cookie except `__session`, so the browser sends the Firebase ID
  token as an `Authorization` header instead of using a cookie session.
- **Cloud Run:** min 0 instances (maintainer, 2026-11-20), so an idle site costs nothing
  and the first request after a quiet spell waits for a cold start; max 2, so the bill is
  capped. If the cold start proves irritating in R0, set min 1 (about $10 a month more).
- **Cloud SQL:** smallest shared-core Postgres, with automated backups and point-in-time
  recovery. Reached from Cloud Run over its built-in connection, and from the Mac with
  the Cloud SQL Auth Proxy.
- **Alerts:** an uptime check on `/api/health` through Hosting (only `/api/**` reaches
  Cloud Run); a $50/month budget alert. With min 0, the check's requests can keep an
  instance alive between them (Cloud Run may keep an idle instance for up to about 15
  minutes) and so hide cold starts; R0 judges the cold start with the check running at
  its real interval. Labeler alerts: the app writes a structured log entry, and a
  log-based alert in Cloud Monitoring emails the maintainer a link to that person's
  report.
- **Cost:** roughly $10–20 a month, mostly Cloud SQL (with min 1 instance, about $10 more).
- **Not now: a load balancer + Cloud Armor** (~$25–30 a month more, plus setup). They
  protect against floods of junk requests; with max 2 instances such a flood would slow
  or stop the site, but can't reach the data, and the bill stays capped. Login attacks hit
  Google's sign-in servers, not this app. Per-user rate limits and the ability to disable
  an account cover a rogue account, which Cloud Armor wouldn't stop. Add Firebase App
  Check first, then the load balancer, if the logs show sustained junk traffic or
  labelers hit errors. Adding it is front-door work, not an app change.

### Deploy (maintainer, 2026-12-04)

How "Cloud" is built. The script is `labeler_app/deploy/deploy.py`; the commands to run
are in `labeler_app/README.md`, "Deploy".

- **The container:** `labeler_app/deploy/Dockerfile`, Python 3.12 (the labeler's tests
  and the smoke test ran on 3.12). It installs only the labeler and `grabar_shared` from
  the workspace lock (`uv sync --frozen --package grabar-labeler --no-editable`): a 62 MB
  environment, none of the repo's PDF, OpenCV or LLM packages. It runs
  `uvicorn labeler.app:create_app --factory --no-access-log`: Cloud Run logs each request
  itself. `deploy.py app` builds it from a folder made by `git archive` of the deployed
  commit (the root `pyproject.toml` and `uv.lock`, `grabar_shared/`,
  `labeler_app/pyproject.toml` and `src/`), with `gcloud run deploy --source`, so Cloud
  Build sees nothing else of the repo.
- **Only merged code is deployed:** the script runs from the main checkout, with a clean
  tree and HEAD equal to `origin/main`, and labels the revision with the commit.
- **Sign-ins:** every command first checks the `gcloud` and `firebase` logins it needs,
  which last about a day ("Infrastructure smoke test"). An expired one stops the command
  before it changes anything and names the login to run (exit 2). Every gcloud command
  names the project: the Mac's default gcloud project is another one.
- **Database credentials:** the database user `labeler` has a password kept in Secret
  Manager (`labeler-db-password`). Cloud Run mounts it as `PGPASSWORD`, which libpq reads
  when the URL has none, so `LABELER_DATABASE_URL` is a plain setting
  (`postgresql://labeler@/labeler?host=/cloudsql/grabar-ocr:us-central1:labeler-db`) and
  the app's code doesn't change. The settings: `LABELER_AUTH=firebase`,
  `LABELER_FIREBASE_PROJECT`, the URL and `LABELER_IMAGES_BUCKET`; never
  `LABELER_WEB_DIR`, so the `run.app` URL serves no screen.
- **Cloud SQL:** `labeler-db`, PostgreSQL 16 (what the tests run on), Enterprise edition
  (Postgres 16 and later default to Enterprise Plus, which has no shared-core tiers),
  `db-f1-micro`, 10 GB SSD growing automatically, zonal; backups daily at 08:00 UTC, 7
  kept, point-in-time recovery for 7 days; deletion protection on; a public IP with no
  authorized networks, so only the Cloud SQL Auth Proxy (Cloud Run's built-in connection,
  or the Mac's) reaches it, encrypted only.
- **The Mac's access:** `deploy.py db -- <labeler.cli command>` (`init-db`, `load`,
  `load-gold`, `add-contributor`, `export`) starts `cloud-sql-proxy` (from Homebrew) on
  127.0.0.1:5434 with the maintainer's own gcloud login (`--gcloud-auth`: Application
  Default Credentials impersonate the OCR outputs account, which has no Cloud SQL role),
  reads the password from Secret Manager, and runs `python -m labeler.cli`. It refuses
  `dev-db`, `--dev-seed` and `LABELER_AUTH=dev`: dev data in the cloud database would stop
  the service from starting (`refuse_dev_data`). It also refuses when 127.0.0.1:5434 is
  already taken, so the CLI never talks to another server there. The book seed's `load`
  waits for the maintainer's yes.
- **Schema changes:** the deploy applies none. `init-db` creates what is missing and
  changes nothing that exists. **Open:** how a schema change reaches the cloud database
  once it holds real work ("make a new database" won't do then), designed as its own task
  before R0's data matters.
- **The page images' bucket:** the renders the layout's line polygons are drawn on
  (`page_<N>/render.png`, PNG, about 2190×3280 pixels, about 0.91 MB each, about 167 MB
  for the 183 pages; MB = 10⁶ bytes) go in a private bucket `grabar-ocr-labeler-images`
  (uniform access, public access prevented), named exactly as each page's `image`.
  `deploy.py images BUNDLE IMAGES_DIR` uploads the ones a seed bundle names, create-only,
  then checks every object's md5 against its local render: a page image is frozen with the
  layout, so one that differs is an error, never overwritten. Each object gets
  `Cache-Control: private, max-age=3600` at upload. No manifest is committed: the renders
  aren't committed outputs. Uploading is publishing, so it runs from the main checkout
  after the maintainer's yes.
- **Serving the page images: V4 signed URLs** (maintainer, 2026-12-04). The maintainer
  plans to accept user PDFs later, and uploads that size need signed upload URLs anyway
  (Cloud Run refuses requests over 32 MiB), so this is one pattern; no app compute per
  image byte; a CDN or R2 could go in front of the bucket later without app changes; the
  images needn't be private, but the links go only to signed-in users and expire, which
  limits bandwidth abuse.
  - The image routes (`/api/claims/{id}/image`, `/api/pick/{id}/image`) keep their token
    and claim or lease checks, and answer `{url, expires}`: JSON, not a redirect, because
    the request carries the ID token in `Authorization`. A browser that kept that header
    across a cross-origin redirect (older ones did) would send it to GCS, which refuses
    a request with both a signature and an `Authorization` header. The screen then loads
    the URL as an image.
  - `labeler/images.py` builds the V4 canonical request itself (path style, only `host`
    signed; tested against GCS's published V4 test vectors), and Cloud Run, which has no
    private key, signs it through the IAM Credentials `signBlob` API as the service's own
    account (google-auth's `iam.Signer`). No new dependency.
  - The timestamp is rounded down to a 30-minute window and the URL is valid for an hour
    from it, so a page's URL is the same within a window (the browser's cache reuses the
    image) and has at least 30 minutes left when handed out. One `signBlob` call per page
    and window.
  - The canvas only draws the image and never reads its pixels, so the image loads
    without `crossOrigin` and the bucket needs no CORS. The CSP's `img-src` adds
    `https://storage.googleapis.com/grabar-ocr-labeler-images/` only; `connect-src` is
    unchanged. If the screen ever reads pixels, it sets `crossOrigin = "anonymous"` and
    the bucket gets CORS: `GET` from `https://ocr.andylitalo.com`, max-age 3600.
  - Locally, `LABELER_IMAGES_DIR` still sends the file.
  - Considered and not chosen: the app streaming the object through the API (every image
    byte through Cloud Run, which caps requests at 32 MiB, so PDF uploads would need
    signed URLs anyway); mounting the bucket as a Cloud Storage FUSE volume (no app code,
    but it needs the gen2 environment and mounts before every cold start).
- **Sign-in in the browser:** `web/auth.js`. On Hosting the web config comes from
  `/__/firebase/init.json` (its API key is public by design, but a committed one would
  trip GitHub's secret scanning), and the Firebase JS SDK, pinned, from gstatic (Hosting's
  own SDK URLs serve only version 8 and older). Email and password, with "Set or reset my
  password" sending Firebase's email; no popup or redirect, so no Google iframe loads. The
  ID token goes in `Authorization` on every call. A local run on localhost or 127.0.0.1
  has no `init.json`, and the dev stub signs in; anywhere else a missing `init.json` is an
  error, never the dev stub. `init.json` carries the web app's keys only once the Hosting
  site is linked to the `labeler-web` app (a console step in the setup); `smoke` checks
  for `apiKey` and `authDomain`. The agreement step after sign-in is built (2026-12-15,
  "Accounts and licence"); the rest of the sign-up page (first name, last name) and an
  invite command come before R2; for R0 the
  maintainer's account is made in the console and added with `add-contributor`.
- **Hosting:** `labeler_app/firebase.json` serves `web/` and rewrites `/api/**` to the
  service, without `pinTag`. `deploy.py hosting` deploys `web/`, `firebase.json` and
  `.firebaserc` as committed (`git archive` into a temporary folder), never the working
  tree. Our files are `no-cache` (there is no build step, so no hashed names), with a CSP
  (scripts from the site and the pinned SDK path; calls to the site, identitytoolkit and
  securetoken; images from the site, `blob:` and the images bucket's path; no framing),
  `nosniff` and `no-referrer`. The header rule matches only top-level paths not starting
  with `_` (`regex` `^/([^_/][^/]*)?$`; Hosting's regexes are RE2, which has no lookahead),
  so Firebase's own pages under `/__/` keep their own headers: among them the
  password-reset page `/__/auth/action`, whose scripts our CSP would block. The API's
  responses carry `Cache-Control: no-store` and `nosniff` from the app.
- **Service accounts:**
  - `labeler-run`, the service's: `roles/cloudsql.client` (project), secret accessor on
    `labeler-db-password` only, object viewer on the images bucket only, and Token
    Creator on its own account only (to sign the image URLs through `signBlob`);
  - `labeler-build`, Cloud Build's for `--source` deploys: Artifact Registry writer on
    `cloud-run-source-deploy` only, log writer, and object viewer on the source bucket
    `run-sources-grabar-ocr-us-central1` only (`roles/run.builder` would grant read on
    every bucket in the project);
  - then `roles/cloudbuild.builds.builder` comes off the compute default and legacy Cloud
    Build accounts, and Container Registry is disabled.
- **Alerts:** an email channel in `grabar-ocr` (alert policies take channels from their own
  project; the budget's channel lives in `armenian-lectionary`); the uptime check on
  `https://ocr.andylitalo.com/api/health` every 15 minutes from 3 US regions with a 30 s
  timeout, and a policy that fires when 2 regions fail for 10 minutes
  (`deploy/uptime_policy.json`); and a log-based policy on the labeler's alert lines
  (`jsonPayload.alert`, `deploy/alert_log_policy.json`: the app's `log.warning(json…)`
  reaches stderr as one JSON line, which Cloud Run parses). The line's `summary` (first
  name and id, never an email; maintainer, 2026-12-08) is the email's subject
  (`documentation.subject`, cut at 255 bytes), and the body links to the person's report
  (`admin.html#c<id>`). Cloud Monitoring treats each combination of extracted labels as
  its own alert, so each distinct summary is one, within its log-based caps
  (https://docs.cloud.google.com/monitoring/quotas: 20 alerts per policy per day, 20
  notifications per day, 2 new alerts per minute): the admin page's alert list is the
  complete record, not the email. A change to the file reaches the live policy with `gcloud monitoring
  policies update` (labeler README, "Deploy"). Three regions every 15
  minutes is a request about every 5 minutes, and Cloud Run keeps an idle instance up to
  about 15 minutes, so with min 0 the instance mostly stays warm, at almost no cost, and
  R0 will rarely see a cold start. The $50 budget already exists.
- **Artifact Registry** keeps the 5 newest labeler images (`deploy/ar_cleanup.json`).

#### One-time setup

Run by the maintainer from the main checkout, in order, once this is merged. Every
command creates or changes a resource; none is in the deploy script.

```sh
P=grabar-ocr R=us-central1 N=46107812726 I=labeler-db B=gs://grabar-ocr-labeler-images
RUN=labeler-run@$P.iam.gserviceaccount.com BUILD=labeler-build@$P.iam.gserviceaccount.com
gcloud config set project $P   # or add --project=$P to each command below

gcloud services enable sqladmin.googleapis.com secretmanager.googleapis.com \
  iamcredentials.googleapis.com
gcloud iam service-accounts create labeler-run --display-name="Labeler: Cloud Run service"
gcloud iam service-accounts create labeler-build --display-name="Labeler: source builds"
gcloud artifacts repositories add-iam-policy-binding cloud-run-source-deploy --location=$R \
  --member=serviceAccount:$BUILD --role=roles/artifactregistry.writer
gcloud projects add-iam-policy-binding $P --member=serviceAccount:$BUILD \
  --role=roles/logging.logWriter --condition=None
gcloud storage buckets add-iam-policy-binding gs://run-sources-$P-$R \
  --member=serviceAccount:$BUILD --role=roles/storage.objectViewer

gcloud sql instances create $I --region=$R --database-version=POSTGRES_16 \
  --edition=ENTERPRISE --tier=db-f1-micro --storage-type=SSD --storage-size=10GB \
  --storage-auto-increase --availability-type=ZONAL --backup-start-time=08:00 \
  --retained-backups-count=7 --enable-point-in-time-recovery \
  --retained-transaction-log-days=7 --maintenance-window-day=SUN \
  --maintenance-window-hour=9 --ssl-mode=ENCRYPTED_ONLY --deletion-protection
gcloud sql databases create labeler --instance=$I
# the password goes straight into the secret, never on a command line
openssl rand -base64 30 | tr -d '/+=\n' | gcloud secrets create labeler-db-password \
  --replication-policy=automatic --data-file=-
# Postgres needs the password when the user is created (`gcloud sql users create` without
# one fails with HTTP 400), so the Cloud SQL Admin API creates it, the password piped in
# from the secret: never in argv, on screen or on the clipboard. `-H @<(...)` needs zsh or
# bash; success prints a `sql#operation` object
gcloud secrets versions access latest --secret=labeler-db-password \
 | python3 -I -c 'import json,sys; sys.stdout.write(json.dumps({"name":"labeler","password":sys.stdin.read()}))' \
 | curl -sS --fail-with-body -X POST -H @<(printf 'Authorization: Bearer %s\n' "$(gcloud auth print-access-token)") \
     -H 'Content-Type: application/json' --data-binary @- \
     "https://sqladmin.googleapis.com/v1/projects/$P/instances/$I/users"
gcloud projects add-iam-policy-binding $P --member=serviceAccount:$RUN \
  --role=roles/cloudsql.client --condition=None
gcloud secrets add-iam-policy-binding labeler-db-password \
  --member=serviceAccount:$RUN --role=roles/secretmanager.secretAccessor

gcloud storage buckets create $B --location=$R --default-storage-class=STANDARD \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets add-iam-policy-binding $B \
  --member=serviceAccount:$RUN --role=roles/storage.objectViewer
# signed URLs: the service signs as itself through signBlob (on its own account only)
gcloud iam service-accounts add-iam-policy-binding $RUN \
  --member=serviceAccount:$RUN --role=roles/iam.serviceAccountTokenCreator

gcloud artifacts repositories set-cleanup-policies cloud-run-source-deploy --location=$R \
  --policy=labeler_app/deploy/ar_cleanup.json

# In the Firebase console: Project settings > Your apps > labeler-web > link it to the
# Hosting site grabar-ocr, so /__/firebase/init.json carries its apiKey and authDomain.

# `deploy.py db` needs cloud-sql-proxy on PATH: `brew install cloud-sql-proxy`
uv run --extra dev python -m labeler_app.deploy.deploy db -- init-db
# prints "schema applied", then a harmless "proxy server error: … use of closed network
# connection" as the proxy shuts down
# the maintainer's account: Firebase console > Authentication > Add user, then
# "Set or reset my password" on the sign-in page; its uid from the console:
uv run --extra dev python -m labeler_app.deploy.deploy db -- add-contributor UID Andy --role admin
uv run --extra dev python -m labeler_app.deploy.deploy all

# the email channel: the maintainer makes it in the console (Monitoring > Alerting > Edit
# notification channels > Email, display name "Maintainer"), then reads its name back. Two
# channels with that display name would put two names in CH: keep one
CH=$(gcloud beta monitoring channels list --filter='displayName="Maintainer"' --format='value(name)')
# or create it from the shell, which puts the email in argv and the shell history:
# gcloud beta monitoring channels create --type=email --display-name="Maintainer" \
#   --channel-labels=email_address=MAINTAINER_EMAIL
# GCP makes the check's id from its display name plus a random suffix
# (labeler-health-XXXXXXXXXXX), so it is read back; the policy filters on that id
CHECK=$(gcloud monitoring uptime create "labeler health" --resource-type=uptime-url \
  --resource-labels=host=ocr.andylitalo.com,project_id=$P --protocol=https \
  --path=/api/health --period=15 --timeout=30 --regions=usa-iowa,usa-oregon,usa-virginia \
  --matcher-type=contains-string --matcher-content='"ok":true' --format='value(name)')
sed "s#CHECK_ID#${CHECK##*/}#" labeler_app/deploy/uptime_policy.json > "$TMPDIR/uptime_policy.json"
gcloud monitoring policies create --policy-from-file="$TMPDIR/uptime_policy.json" \
  --notification-channels="$CH"
gcloud monitoring policies create --policy-from-file=labeler_app/deploy/alert_log_policy.json \
  --notification-channels="$CH"
```

**After the first deploy works** (the cleanup the smoke test left for it):

```sh
gcloud artifacts docker images delete \
  $R-docker.pkg.dev/$P/cloud-run-source-deploy/labeler-hello --delete-tags
gcloud projects remove-iam-policy-binding $P \
  --member=serviceAccount:$N-compute@developer.gserviceaccount.com \
  --role=roles/cloudbuild.builds.builder
gcloud projects remove-iam-policy-binding $P \
  --member=serviceAccount:$N@cloudbuild.gserviceaccount.com \
  --role=roles/cloudbuild.builds.builder
gcloud services disable containerregistry.googleapis.com
# disabling the API can leave its service agent's binding behind; if this shows it:
gcloud projects get-iam-policy $P | grep -n containerregistry
gcloud projects remove-iam-policy-binding $P \
  --member=serviceAccount:service-$N@containerregistry.iam.gserviceaccount.com \
  --role=roles/containerregistry.ServiceAgent --condition=None
uv run --extra dev python -m labeler_app.deploy.deploy app      # source deploys still work
```

**Page images and the seed**, each after the maintainer's yes: `deploy.py images BUNDLE
dev/kraken_review/data`, then `deploy.py db -- load BUNDLE --seed
../grabar-ocr-private/audit/review-2026/cycle1/seed.json` and `deploy.py db -- load-gold
../grabar-ocr-private/transcriptions`.

#### Cost a month

| resource | cost |
|---|---|
| Cloud SQL `db-f1-micro` | ~$8 (from a third-party price list; confirm in Google's calculator) |
| its 10 GB SSD; backups and the PITR logs | ~$1.70; under $0.50 |
| Cloud Run, min 0, max 2 | $0 within the free tier (min 1: about $10) |
| Cloud Build; Artifact Registry (5 images kept) | $0 (free minutes); under $0.10 |
| Secret Manager, Hosting, Firebase Auth (email and password) | $0 (free tiers) |
| the images bucket (~167 MB); its egress to browsers; the API's egress through Hosting | $0 (within Cloud Storage's free 5 GB and 100 GB egress in us-central1); $0; under $0.10 |
| `signBlob` calls (one per page and half hour) | $0 (IAM Credentials has no charge) |
| the uptime check; the two alert policies | $0 (free to 1M runs); $0 until September 2027 at the earliest, then ~$0.70 |
| **total** | **about $10–11 at min 0; about $20 at min 1** |

#### Checks after a deploy

`deploy.py all` ends with `smoke`, from outside: `/api/health` through Hosting answers
`{"ok": true}` with `Cache-Control: no-store`; `/api/me` without a token and with a bad
one is 401, through Hosting and on the `run.app` URL; `/` carries the CSP; every module
the pages import (found from the HTML, then each module's imports) is a 200 with a
JavaScript content type and `X-Content-Type-Options: nosniff`; and
`/__/firebase/init.json` names project `grabar-ocr` with an `apiKey` and `authDomain`.
`smoke` checks the gcloud login first and fails if the service has no URL. By hand, the
first time:
`gcloud run services describe labeler` shows the runtime account, the Cloud SQL
instance, the invoker check off, 1 CPU and 512 MiB, scale 0–2, the commit label, and no
password among the settings; the build log shows `labeler-build`; the service's logs
show a clean start (so `refuse_dev_data` passed) and no emails; the maintainer opens
the password email's link, sets a password on Firebase's page (`/__/auth/action`, outside
our CSP), signs in, and the home screen shows his name; the uptime check passes. A page
and its image are checked once the seed and the images are loaded: the image route
answers a signed URL, the page image shows, and the URL is refused once it has expired.

### Code layout

- `labeler_app/`: the hosted app, a uv workspace member with its own `pyproject.toml`
  (FastAPI, psycopg 3 with plain SQL, and google-auth, which verifies Firebase ID tokens
  without the Firebase Admin SDK), so the container doesn't carry the repo's PDF, OpenCV
  and LLM dependencies. The server is in `src/labeler/`, the static frontend in `web/`,
  the seed builder in `seed/`, the container and the deploy script in `deploy/`, and
  Hosting's config in `firebase.json` (`labeler_app/README.md`; see "Deploy").
- `layout_app/`: `dev/line_review` moved, local only, layout review only.
- **One shared module** for what both apps and the scoring use: the fold table, the
  allowlist, the record format and `line_crop`. Built as `grabar_shared/` (stdlib only)
  with the text rules, the audit draw (`audit_u`) and the stats; the record format and
  `line_crop` aren't in it yet.
- **The transcription UI moves to the hosted app.** Gold lines, the practice answer
  keys and Phase 10's test set are typed in its admin **blank mode** (no prefill, as
  Phase 10 decided). One transcription tool, writing straight to the database. The
  `/transcribe` page in `dev/line_review` retires once the region migration has moved
  its data. Until then it keeps a save race the labeler closes (#83): it checks the line's
  region against the layout (`_region`) before the save takes the task's lock, so a
  layout change between the two can store a line on a region just retired. The labeler's
  save locks the region row in the transaction that writes it.
- **`labeling_ui/` retires.** Its web UI is superseded, but `labeling_ui/storage.py` and
  `pipeline.py` are imported by `pipeline/` (orchestrator, corpus, scoring, stages),
  seven `data_prep/` scripts, `ml_vision/scripts/predict_lines.py` and two test files.
  Move that library code first (into `pipeline/`, `data_prep/` or the shared module),
  then delete the UI and update AGENTS.md, `pyproject.toml` and the docs.
- **When:** the moves happen after the layout review is done, so the review's PRs never
  rebase a rename.
- AGENTS.md's conventions put secrets in a gitignored `.env`; this app uses Secret
  Manager. Update the convention when the app is built.

### Lines and pages

- **Keyed by region**, as `docs/backlog/region_keyed_data.md` decides: each line is a
  region of layout `review-2026`, shown by its line id (`p520.013`). The layout is frozen
  when the lines are seeded.
- **A bad crop** goes to the admin queue. Fixing it gives the line a new region; the old
  region's submissions stay where they are, and the new region goes to the trusted
  queue to be typed. Nothing is renamed.

### Claims

- One page at a time per person, for the context. A claim is the page's **package**
  ("Progressive review"). Pages are offered as "the free page with the most expected wrong
  lines" in stage 1, at random in stage 3, and by certainty in pass B. Contributors can
  also search by page number or section title (`section_titles` in the verified lines) and
  pick a free page.
- A database constraint allows one active claim per page and pass. Consistency over
  availability: a second request waits or gets another page.
- **Lease:** a week, renewed by any activity.
- **Can't Finish** releases the page. It goes back to the front of its queue, so it's
  served next and fills the gap. It isn't served again automatically to the person who
  released it (they can still pick it in search). A page released twice alerts the
  maintainer.
- **Resume:** the claim and every submitted line are stored. After login, "Continue
  page N" opens at the first unfinished line.
- **Taken over:** if a lease lapses and someone else claims the page, they start fresh
  from the prefill, never seeing the earlier text. The earlier lines are kept for
  measuring how much readers differ. If the original labeler returns to their own lapsed
  page and nobody has claimed it, they resume with their lines. If someone else has
  claimed it, they see a warning that the page was released and is being labeled.
- **A finished page** stays editable by its claimant until a second contributor claims
  it (pass B) or a release including it is published (maintainer, 2026-12-04). The pass-B
  half is enforced since the server was built (`labeler_app/`, 2026-12-04). "A release
  including the page" means a release of the page's human-corrected text, not the
  machine draft, which is independent of human review (maintainer, 2026-12-04). The
  release half is enforced by PR E, the release export: no release is recorded yet.
- **Pass B** can't be claimed by the person who did pass A on that page, never sees pass
  A's text, and has its own plants.
- **A flagged-audit package** can't be claimed by the page's pass-A or pass-B reviewer.
- A page is served only once its gold lines are typed.

### The labeling screen

- Modelled on Phase 10's `/transcribe`: the line text box; Enter submits and advances;
  Back/Next; a strip of pills per line; the character palette. Each package line shows
  its readings above the box (the pick screen, below; maintainer, 2026-12-04).
- **Layout** (maintainer, 2026-12-05, after the first R0 session; 2026-12-06): a dark
  theme, the local tools' (`dev/line_review/static/styles.css`), for contrast with the
  white scans. Top to bottom: the line image, its readings with a caption above them
  (below), the box, the palette (left, labelled "Insert a character:") and Illegible /
  Bad crop / Unlisted character (right, under "Having trouble?"), Save as a large centred
  button between Back and Next, then the context view as a reference. There is no link
  to report a line outside the package (below). The line image is the line's box alone:
  its bbox and 6 px, the pixels outside its polygon white, as the engines' crops are cut
  (`dev/line_review/crops.py`). The readings and the box are set about the size of the
  line image's text, smaller when a reading wouldn't otherwise fit on one line, so they
  can be compared letter by letter, in Noto Sans Armenian bundled with the screen
  (`labeler_app/web/fonts/`, v2.008, OFL), with ligatures off, so `եւ` shows as two
  letters. A changed ՛ ՜ ՞ that opens a change is drawn on a see-through tint with a bar
  below, not a solid box, so the letter under it shows (2026-12-06). The screen and the
  admin page mark a change with the same code (`web/marks.js`).
  - **Words and colours on the screen** (maintainer, 2026-12-15), word for word:
    - the header's title, "Grabar OCR labeler", is a link home that goes as the Home
      button does (saves still queued stay queued); the bar shows "Line 8 of 64" (the
      line's place among the package's lines, as "N of M saved" counts them), the line id
      on hover;
    - the caption above the readings replaces the directions that stood under them ("Put
      the reading that matches the page in the box (its number), check the whole line
      against the page, then Enter saves it. Or type the line."), in small grey text,
      only when the line has readings, practice and the pick screen too: "**Machine
      readings.** Press 1 or 2 (or click one) to copy it into the box. Highlights show
      where the readings disagree, but mistakes can be anywhere. Check the whole line
      against the image before saving." The keys follow the readings shown ("Press 1, 2
      or 3"); on a touch screen, "Tap one to copy it into the box." instead of the first
      sentence. One reading has no highlights, so its caption is "**Machine reading.**
      Press 1 (or click it) to copy it into the box. Mistakes can be anywhere. Check the
      whole line against the image before saving." ("Tap it to copy it into the box." on
      a touch screen);
    - the box's placeholder: "Press 1 or 2, or type the line, then Enter to save" on a
      line with readings (its keys as the caption's), "Type the line, then Enter to save"
      on one without and on a touch screen (which has no number keys, so the "Press N"
      part is dropped); at the typed size, ending in an ellipsis where the box is too
      narrow;
    - each reading has one colour, by its number: 1 blue, 2 purple, 3 cyan, 4 pink, 5
      lime (never green, red or amber, which mean saved, an error and a difference), on
      its number badge, its prefill button, and its row and the box's border while it is
      in the box, unedited; the digit always shows. The row of the reading in the box is
      tinted in its colour, and the badges are filled with their colours while the
      readings list has the focus. Each is at least 5.6:1 on the panel (WCAG contrast;
      3:1 asked); there is no light theme;
    - the palette's label, "Insert a character:" ("Tap to insert a character:" on a touch
      screen);
    - "Having trouble?" before Illegible, Bad crop and Unlisted character, quiet grey
      outlines; one turns red only when the line's latest save has its status (Bad crop
      was always red before; like the others, it saves the line with its status). "Typo
      in print", a note about the book and not a problem, stands apart after them, in the
      same quiet grey and never red;
    - the readings are set at 0.8 of the box's size, at least 12 px (the box keeps its
      size, and the fit is measured at the box's size), so the line image, the readings
      and the box fit a laptop's screen: at 1280 × 800 px with two readings the box ends
      about 565 px down.
  - **Sizing, current tuning** (a first workable draft, not a decision; the maintainer
    doesn't commit to these numbers): on a claim's page no line is drawn larger than the
    scale that fits the page's typical (median) line to the screen's width, the label
    screen being up to 1800 px wide, nor above 3 times the page image's size; a wider
    line, or one over 200 px tall, is shrunk to fit. The box's size is 0.7 of the page's
    typical line height at that line's scale, rounded down to a 2 px step from 12 to 88
    px, so a shrunk line's box is smaller too, and lowered until the widest reading, at
    that size, fits on one line with 4% to spare ("better a little small than a little
    big", maintainer, 2026-12-07); the box types at that size, and at least 16 px on a
    phone, where iOS zooms into a smaller field. The readings are set at 0.8 of it, at
    least 12 px (maintainer, 2026-12-15). Empty, its prompt is ordinary text at the typed
    size (maintainer, 2026-12-11). It is recomputed for each line and when the window is
    resized, as is the context view: it opens on the whole line fitted to its width, and
    after + / − it keeps its zoom relative to that fit.
  - **Sign-in, home and the plant notice** (maintainer, 2026-12-06): sign-in is one card
    in the middle of the screen, "Welcome to the Grabar OCR Labeler"; email and password
    on the hosted labeler (a contributor id only in the local dev stub). Home greets the
    contributor by first name, then a dashboard (`GET /api/progress`): for trusted
    labelers and admins, the changes waiting to be decided (a count and the first line
    ids, never the readings or what kind of change it is), only when there are some; for
    admins, "Needs your attention", the lines whose latest save needs the maintainer,
    with who saved each (the admin needs to know; only the admin-only `/api/admin/queue`
    returns it), only when there are some; the page in progress with its lines saved;
    the pages finished and lines saved; and the book's pages done out of the pages with
    a package (e.g. "12 of 103"), with how many of the book's pages have a package (e.g.
    "103 of 183 pages in the book have lines to label"), so the tile shows how far
    through the book the work reaches (maintainer, 2026-12-06). The dashboard has its
    own route, `GET /api/progress`, not part of `/api/me` (maintainer, 2026-12-06). Then
    one "Continue labeling" button: the page in progress, else the next free page. The
    page search is gone from the screen. The notice that some pages hide planted
    mistakes shows as a pop-up before the first labeling, closed with ×, Got it or Esc;
    once dismissed it doesn't show again on that device (`localStorage`; confirmed,
    maintainer, 2026-12-06). While it shows, the page behind it is inert. Under the
    button, every page the contributor finished (`GET /api/progress`'s `finished`), in
    printed page order (maintainer, 2026-12-08), each with Results, which shows that page's end-of-page reveal again
    (maintainer, 2026-12-07). A page they can still correct opens from its name; one that
    can't be corrected any more (pass B started, or released) is shown closed, and only
    its reveal opens. For admins, home ends with a
    link to the admin page (`admin.html`, below under "Contributors"; maintainer,
    2026-12-07).
  - **Prefill** (maintainer, 2026-12-07): just above the box's left end, "Prefill with:"
    and a small numbered button per reading, on the label screen and the pick screen;
    none on a line shown blank. On a touch screen only, each button in its reading's
    colour (maintainer, 2026-12-15): with a keyboard, a number key or a click on a reading
    fills the box. A button puts that reading's text, as the readings show
    it, in the box, the cursor at its end, to fix a letter or two; the box shows nothing
    new until one is pressed. The button stays lit until the box is edited, and another
    button switches the text and the light, edited or not. Saved unedited, the line
    counts as that reading picked (sent as its `key`; the
    server stores the option's text and its key as `pick`, and scores a plant against
    it); edited, as typed text (`text`, scored against the closest reading). Alt (⌥) + a
    number prefills too, as a plain number key does since the whole-line confirm (#142,
    "R1 design", R1-3); in the box a number key types the digit unless the box holds an
    unedited reading with the caret at its end, when it switches the reading. The buttons
    stay out of the Tab order, so Enter and the number keys never land on one.
  - **Practice** (maintainer, 2026-12-07, and the sets of 2026-12-15; "Contributors"): a
    contributor in practice gets, on home, a card instead of the dashboard and Continue
    labeling: start or continue "practice page k of n" of their set. The page opens on
    the label screen (its readings, prefill buttons, box, palette and context view; a line
    shown blank has no readings) with a "Practice set N: page k of n" banner, and no Can't
    finish, Misprint in the book, Illegible, Bad crop or Unlisted character (every practice save
    is done; maintainer, 2026-12-15). Saves wait for the server. A first save judged right
    (it matches the key, no plant slipped by) goes straight on to the next line, or the
    page's result after the last, with a tick beside the progress that fades, no click
    (maintainer, 2026-12-08): "✓ Line 7 right", the line named by its place, as the
    header, the pills' tooltips and a refused save's banner name it (#153's review). Any
    other save keeps the line, with its feedback under the box, right or not, the save and
    the key with every difference marked (2026-12-08: a substitution on both sides, a
    letter left out as a caret ‸ at its place, a letter extra struck through, never a
    letter both have; from `practice.differences`, difflib's opcodes as the readings' marks
    use), a line listing them in words, each new error said so ("2 differences: word 2, ղ
    where the key has զ (a new error); word 3, ո missing."), the line's planted mistake,
    found or slipped by, with the change and its note, and "The key looks wrong" while it
    can be flagged. A line can be saved again; the screen says that save isn't judged. A
    pill is green when the first save was right, outlined red when not. "Next line", or
    Enter on the line left as it is, goes to the next line without a save. At the page's
    end: "N of M lines right the first time, K new errors; planted mistakes found X of Y",
    the plants as the reveal shows them, then where the set stands: its next page, with
    the plants it still needs; real pages ("real pages are open to you now"; Start
    labeling claims a page as Continue labeling does) once the set is passed; a failed
    set's reason and a new set; or the message that ends practice for now (waiting for a
    ruling, for pages, or blocked after 3 failed sets), which is then all home shows (and
    "paused" for a paused contributor). A page that ended before its result showed (a
    reload, say) is offered on home until its result is seen. A save refused because the
    page was stopped (a trust change) goes home and says why. Admins never see it,
    whatever their trust. The screen's texts, word for word (maintainer, 2026-12-15):
    - the home card, first set: "Before real pages, you'll label a set of 2 practice
      pages. After each line you save, you'll see whether it matches the answer key, with
      the differences marked, and any planted mistake on it." then the rule, "To pass:
      don't change any text that was already right, and type lines shown blank exactly.
      Find at least half of the planted mistakes across the set's pages. A mistake
      already in the text that slips past you won't fail you, but fix every one you
      see.", then
      "If a set isn't passed, you'll get new pages." and the poorly printed letter's
      convention (the count is the set's pages);
    - home between a set's pages: "Next: practice page 2 of 2." and the rule; after a
      failed set: "Your last practice set wasn't passed. Here are 2 new practice pages,
      with the same rules." and the rule;
    - no practice pages loaded: "The practice pages aren't ready yet: the maintainer
      will let you know."; none left the person hasn't practised: "No new practice pages
      are ready yet: the maintainer will let you know.";
    - waiting on a flag: "Your result waits on a key you flagged: the maintainer will
      check it and let you know.";
    - the banner: "Practice set 1: page 1 of 2", and "Your first save on each line is
      scored. Then you'll see the answer." (maintainer, 2026-12-15; before, "Each line's
      first save is judged against the answer key; after it you see the key.");
    - the feedback: "Right ✓ Your line matches the key.", "New error: you changed text
      that was already right." on a line with readings, "New error: a line shown blank
      must be typed exactly." on a line shown blank ("2 new errors: …" for more), or "Not right, but no new error: each
      difference was already in the text you started from."; a later save, "Saved again,
      not judged: it matches (differs from) the key. Your first save, the one that counts,
      was right (not right)."; and the hint "Only a line's first save counts. You can
      save the line again to try it, but that save isn't judged.";
    - the flag: "The key looks wrong"; once sent, "You flagged this key: the maintainer
      will check it. If the key is wrong, this line won't count against you.", then "You
      flagged this key; the maintainer checked it: the key is right." or "You flagged
      this key; the maintainer fixed it." once ruled;
    - a page's end within a set: "Next: practice page 2 of 2. To pass, find at least 2 of
      the planted mistakes over both pages, with no new errors."; a failed set's end:
      "This set had 1 new error: text that was already right was changed." or "Planted
      mistakes found: 1 of 4; at least 2 were needed.", then "You'll get 2 new practice
      pages." and the rule, with "Start the next set";
    - blocked: "Thank you for your work on the practice pages. The maintainer will be in
      touch about next steps.";
    - paused: "Your labeling is paused: the maintainer will be in touch.";
    - a result not yet seen, on home: "A practice page ended before its result showed.
      See the result".
    Walked through on the dev labeler with made-up keys in headless Chrome (2026-12-15):
    a set failed at a new error on its first page, a new set with a flagged key, its
    second page leaving the set pending, the ruling `key-right` failing it with no page
    left (waiting), and the admin page's sets and attempts; no console errors.
- **Context view:** below the actions, it opens on the full line, legible, with some page
  around it and the line's box drawn. Zoom with ctrl/⌘ + wheel, a trackpad pinch or ±
  (a plain wheel scrolls the page; maintainer, 2026-12-06), pan (drag), and one click
  (and a key) back to the opening view. The pinch is a ctrlKey wheel in Chromium, Edge
  and Firefox, tested in headless Chrome; Safari on macOS sends gesture events, handled
  too but not yet tried in Safari. The page image is loaded once per claim; the
  browser cuts the line image from it along the line's polygon, and the context view
  draws the page with the polygon outlined.
- **Moving between lines:** Back and Next, ↑ and ↓, and the pills. At either end Back,
  Next and the arrows do nothing, as does the current line's pill, so what is typed or
  prefilled in the box and not yet saved stays (before, they showed the same line again
  from its save, dropping it).
- **The end-of-page reveal** (and a practice page's result): each plant with its line
  id, its place on the page ("line 71 of 92", among the page's live lines in reading
  order) and the line's image, cut from the page image as the line image is, at most 56
  px tall, then whether it was found and, when it slipped by, the reading with the change
  and the note. The maintainer took p488.071's plant for p488.036's, the same word
  standing on both (2026-12-07). The reveal's plants carry `place` (`{n, of}`), `bbox`
  and `boundary`; a practice result's take them from the practice page's lines.
- **Text caps:** the box stops at 400 characters (a line's text on the label, practice
  and pick screens) and the admin page's trust note at 2000, the server's caps (#120,
  which refuses longer text with a 422); the numbers are kept in `web/limits.js`.
- Buttons: **Illegible**, **Bad crop**, and **Unlisted character** (saves the line as
  `invalid` instead of submitting), under "Having trouble?", quiet until the line is
  saved with one (maintainer, 2026-12-15).
- **Typo in print** (maintainer, 2026-12-08; on the screen "Misprint in the book", the
  panel below, maintainer, 2026-12-21): a true typo is typed as printed and marked on the
  line as it is saved. A line with no typo costs nothing more. What a mark is and where it
  goes: "Typos in the print". Built: the server side, then the screen and the admin queue.
  The first screen (2026-12-08, 2026-12-09) opened a one-field bar on the word at the
  text cursor; the cursor usually sits at the end of the box, so it opened on the last
  word, and the flow was hard to follow. An expert UX review proposed the panel, and the
  maintainer approved it (2026-12-21):
  - **The name and the trigger.** Everything the contributor sees says "misprint", not
    "typo" (the code and the API keep `typo`). "**Misprint in the book?**", a quiet link
    just under the box, right-aligned (the line's marks on its left), tooltip "Mark a
    word the printer set wrong (⌥T / Alt+T)", and ⌥/Alt+T (by `e.code`, `KeyT`) in the box or
    the readings open the panel.
  - **The panel**, under the box (on a phone the fields stack and the chips wrap): its
    title "Misprint in the book" with ✕; "Which word is misprinted? (drag or shift+click
    for several)"; the box's words as chips, by position, as the server counts them (a
    word of zero-width characters alone is skipped), the chosen ones amber and words
    already marked underlined with dots; "As printed (stays in the box)" ⇄ "Should be";
    "Mark misprint ⏎" and "Cancel (Esc)" (on a touch screen "(drag for several)", "Mark
    misprint", "Replace mark" and "Cancel", worded by device as the rest of the screen
    is; maintainer, 2026-12-21); and "Only for a wrong letter the printer set.
    A faded or broken letter isn't a misprint: type the letter meant in the box, with no
    mark." With the box empty it says, in the panel, "Put the line in the box first:
    press a reading's number, or type it."
  - **Where it opens:** the words a selection in the box touches; else the word the caret
    is in, unless the caret is at the very end of the box's text; else exactly one place
    where the box differs from another reading shown, when it has at most 3 words
    (maintainer, 2026-12-21; `TYPO_PLACE_MAX` in `labeler_app/web/app.js`); else nothing,
    both fields empty: the prompt reads "Tap the misprinted word", the fields are
    disabled, and the chips have the focus. A
    mark's chip opens the panel on that mark, with its reading.
  - **Prefills:** As printed, the chosen words; Should be, what another reading shown
    has there when exactly the chosen words differ from it (the correctors often fix a
    typo): the reading shares none of them and shares the words on either side, so a
    neighbouring word that differs never joins the guess (maintainer, 2026-12-21: the
    first build guessed "46․ զհոգի" for 46․ before a differing զհողի); else the chosen
    words with the caret at the end. Mark is disabled until Should be differs from As printed
    as the server reads them in the line (the fold, chapter numerals' case and the `՚ի`
    rule). Once Should be was changed from its prefill (so nothing is shown or read out
    as the panel opens), the panel says why: "Should be is the same as the print. If the
    print is right, cancel.", or, when As printed is still the box's words, "The box has
    the corrected word. Type the misprint, as the book has it, in As printed.", and Enter
    then takes the focus to As printed with its text selected.
  - **Choosing words:** a click or tap on a chip chooses that word; a drag across the
    chips, or shift+click, the words between; ←/→ move the choice and Shift+←/→ extend
    it. A new choice prefills both fields again. A choice that overlaps a mark makes the
    button "Replace mark ⏎". ⇄ swaps the two fields and is always shown. A touch chooses
    on lifting, or on its first sideways move (a drag), never on landing, so a scroll
    that starts on a chip changes nothing.
  - **Mark:** an edited As printed replaces the chosen words in the box; the checks (the
    text rules, the allowlist, the cap of 8); the mark `{word, count, printed, intended}`
    is kept, `count` the words of As printed; the panel closes and the box has the focus,
    the caret after the marked words. The mark shows under the box as "Misprint: X → Y
    ×": its text reopens the panel, × takes it off. Enter then saves the line as usual.
    To mark a reading that would be picked, prefill it (⌥ + its number) first: saved
    unedited, it is still that reading picked.
  - **Edits and limits:** the box edited while the panel is open shows its words again,
    the choice kept where its words still stand, else cleared. An edit of the box keeps a
    mark on its words where they still stand, or stand once in the line, and drops it
    otherwise: "The misprint mark on «X» was removed: that word changed. Mark it again if
    you need to." A save checks the marks again first, so a stale mark never gets the
    line refused. With 8 marks the panel says "This line has 8 misprints marked, the most
    a line can take. Remove one to add another.", and Mark waits for a choice that
    replaces a mark. A choice the rules would split or join: "The text rules would split
    or join words here: mark the words around it too." With As printed empty: "Type the
    word as the book has it in As printed."
  - **Keys and touch:** the fast path is ⌥T, the place chosen and Should be focused, Enter
    marks, Enter saves the line. Esc cancels and gives the box its caret back. Tab goes
    to the chips (one stop, the arrows inside), then As printed, ⇄, Should be and Mark.
    The chips are a listbox, each with an id, and the listbox names the end that moves
    (`aria-activedescendant`); a mark's "Misprint: X → Y" chip is in the Tab order.
    Chips are at least 44 px, and their row pans the page only vertically. On a touch
    screen no field takes the focus when the panel opens.
  - Marks wait in the offline queue with their save, stay with a refused one, and come
    back from the package; a reading picked with marks comes back prefilled. Practice and
    the pick screen take no marks and show no panel; the pick screen lists the words the
    change's contributor marked, and the readings that have them.
- **Optimistic submit:** the next line shows at once; the save runs in the background,
  is kept in browser storage and retried until the server confirms. A pill turns green
  only once the server confirms; until then it shows "unsaved". The end-of-page reveal
  waits until every line is confirmed. If the server rejects a save (the claim was lost,
  say), the warning shows.
- **Packages** ("Progressive review"): the whole page shows, as above. The package's lines
  show as "to do"; the other lines show their text in grey, marked "checked separately".
  Lines come in reading order: Enter saves the line and jumps to the next package line,
  skipping the others, and Back/Next do the same. The page is done when every package
  line is saved; then the end-of-page reveal shows. Contributors are told once that some
  lines are spot checks, as they are told about plants.
- **Report a line outside the package:** any grey line can be clicked and a correction
  reported. **The screen doesn't offer it** (maintainer, 2026-12-06): "don't see how you
  would spot a mistake on another line if the transcription is not shown". The server
  side stays (the report route, the `report` table, reports in adjudication and in the
  bound), so this text describes what a report does if the screen offers it again. The
  text isn't accepted: the line becomes `flagged` and goes to a second person (for the
  bound it stays in the consensus group: Phase 11, rule 2), since one person's edit on a
  line three models agree on is as likely to break it as fix it. A report never counts
  toward the audit (it wasn't drawn at random), but it counts as a fix when confirmed.
  Many confirmed reports against a clean audit is a warning that the audit is off.
  Optional later: once a trusted labeler's reports are almost always confirmed (say 19
  of their last 20), accept theirs directly.
- Desktop only.
- **Flagged capitals go with the body text** (maintainer, 2026-12-04, replacing the
  separate capital task of 2026-11-26). A drop-cap capital the readers disagree on
  (`docs/phase_11_ocr_comparison.md`, "Drop-cap capitals") is reviewed on its line: the
  line's options include a variant of the agreed reading for each reader's letter at the
  capital's place, and a line whose body the trio agree on, with only its capital
  flagged, joins the package as flagged. A change to the first letter counts as a
  capital fix. Built in `labeler_app/` (D2). **The capital field** (E, decided
  2026-12-04, kept simple so the rule carries to other texts): the seed gives
  each drop-cap line `capital: {pos, letters: {reader: letter|null}}` from the capital
  check's file (`data/drop_caps/capitals/review-2026.jsonl`, `dev/ocr_eval/capitals.py`).
  - The capital is the line's first letter after any leading non-letters (a day
    heading's sits after its numeral), and a reader's letter counts when it is uppercase
    (`grabar_shared.capitals`).
  - The readers are Tesseract on the plain crop, Paddle on the `scaled` crop, and the
    line's own prefill (`draft`), so agreeing engines against the draft also go to a
    person. A typed capital (the layout review's `initial`) is `{typed, draft}`. When
    the draft gives the same letter, the typed one wins: `load` puts it into the other
    readings, and it isn't flagged. When the draft gives another letter or none, the
    line is flagged and joins the package as flagged (maintainer, 2026-12-04): the typed
    letter is offered among the options, and nothing is written into the prefill, since
    the text around the capital may be wrong too (p519.065's draft reads the Ի as `1`;
    p550.003's lost it with its space). One rule, no special cases.
  - The status is derived: typed (the draft agrees), else agreed when every reader
    gives the same letter, else flagged.
  - A variant puts the reader's letter in place of the first letter when that is
    uppercase, and in front of it otherwise; the reviewer picks it or types the line.
    On a line whose typed capital the draft doesn't give (today p519.065 and p550.003),
    neither the trio reading nor the typed letter's variant is the printed text (`Ի Կ…`,
    `Ի յԱստ…`), so the reviewer types the line.
  - Book-wide: 120 typed, 279 agreed, 45 flagged of 444; 25 of the flagged are on
    frozen-consensus lines (`reports/phase11_capitals.md`).
- **The pick screen** (maintainer, 2026-12-02), from Phase 11's `/pick` page
  (`dev/line_review/static/pick.html`): the line crop, the page around it, and two or
  three readings, each with the places it differs from the others highlighted. A number
  key picks a reading and advances; if none is printed, the line is typed in the box
  (where number keys type digits) and Enter submits. Built with a highlight on every span
  that differs (`pick.html` marks only one span, between the common prefix and suffix).
  Which reading came from which pass or model isn't shown, and the order is shuffled.
  - **What the GPT check shows** (157 lines, two readings each; Phase 11, "Results on
    208 lines and the GPT check"): the screen is fast. One reading was picked on 156
    lines and 1 was typed; the median time between answers was 3 s (middle half 2–6 s),
    and the 157 took 14.5 minutes. It shows little about accuracy. The lines were chosen
    so that one reading was nearly always right: no line had both readings wrong, and
    the one typed line (`p561.029`) differed from a reading only by an ASCII `'` for
    `՚`. The only check against typed answers is the 4 ceiling lines on the list, all 4
    picked as typed. So whether a decider types when neither reading is printed is
    untested.
  - **Which readings** (at most three): for pass A against pass B, the two passes' text,
    plus E's reading when it differs from both; for every other item, two: the current
    text and the proposed change (E's reading, the change on an audit line, or the
    reported correction). The corrector readings aren't added: the passes started from
    them.
  - **The highlight draws attention to the differing span**, away from the part the
    readings share, which is where shared misses are: an error both passes missed sits in
    the shared part, and 3 s is enough to compare a span, not to read a line. So the
    adjudication queue carries **known-answer lines with both readings wrong**: gold
    lines whose two readings each carry the same plant in the shared part, plus a real
    difference elsewhere. They are scored like plants: by whether the plant was undone
    (typed out). Tested in R0 ("Risks to test in R0"): too few were typed, so every pick
    now needs a whole-line confirm (the pick fills the box, Enter accepts; "R1 design",
    Part 2(a), built in #142).

  It is used for:
  - **pass A's review** (below, "Readings in pass A");
  - **the adjudication queue** (R1): pass A against pass B, E's differences from the
    human-final text, changes on audit lines to confirm, and reports on lines outside a
    package to confirm. Only trusted labelers see it, so showing every reading hides
    nothing that must stay hidden. A change on an audit line, or a report, is confirmed
    by someone other than the person who made it and other than that page's pass-A and
    pass-B reviewers, for the same reason as the flagged audit ("Progressive review",
    stage 5): a confirmed change counts as a found error in the bound. Built in
    `labeler_app/` (D2) for changes on audit lines and reports, with 5-minute leases;
    pass A against pass B and E's differences come with pass B and E. Known-answer lines
    are D3.
- **Readings in pass A: the pick screen is pass A's review screen** (maintainer,
  2026-12-04). It replaces the prefilled box. Every package line goes through it with one
  rule:
  - **The options:** the trio's distinct readings; when that leaves fewer than two, one
    raw engine reading (tess-calfa-n or paddle-calfa-tiny) that differs from them. When
    both engines differ, the line's own draw picks one (sha256 of `seed:engine:region`).
    An engine reading with a character outside the allowlist isn't offered; a trio
    reading with one is, and picking it saves the line as "unlisted character". An
    engine reading is taken with the `՚ի` rule applied ("Text rules"), as the trio's
    are, so one that differs from the trio's only by that `՚` adds no option and the
    line shows one option (maintainer, 2026-12-06: a second option "will draw attention
    to the discrepancy (which will be normalized anyway) and away from the rest of the
    line that the reviewer should be looking at. The planted lines encourage reviewers
    to pay attention even to single-option labelings"). Tesseract never reads the `՚`:
    on the frozen run's seed bundle this takes 846 consensus and 51 flagged lines from
    two options to one. Claims made before the change keep the options they were given. So
    flagged lines show the trio's 2–3 readings, and audit lines the agreed reading plus an
    engine's, which keeps audit lines from standing out. A line with one option (the
    engines agree too, up to the `՚ի` rule) shows that option alone: key 1 fills the box and Enter
    confirms it, or the line is typed. Blank lines (3%) are still typed from scratch.
  - The options are shuffled, each with every span that differs from another marked; a
    number key or a click puts one in the box, and Enter saves it (the whole-line confirm,
    #142); otherwise the line is typed in the box and Enter saves it. The readings travel only as the shown, shuffled texts under opaque keys;
    the seed bundle (`labeler-seed` v3) carries both raw engine readings.
  - **Plants** go in the part every option shares, the same change in each; a line with
    no shared place gets none, and the skip is logged. The marks are those of the
    readings before the plant, so a plant never moves one. A plant is scored against the
    reading picked, or for a typed line the closest reading. *c* is measured apart for
    single-option and multi-option lines ("Audit").
  - **Attention** may still go to the highlight and away from the agreed part of the
    line, where most of v4's errors are; the catch rate per stratum measures it in R0
    ("Risks to test in R0"). R0's catch rate was too low ("R1 design", Part 2(a)), so a
    pick now fills the box and Enter confirms the whole line (#142, live 2026-12-11).
- **Pass B shows no readings** (maintainer, 2026-12-02): blind, from the prefill, as
  under "How 99.9% is reached".
- **Which screen each stage uses** (maintainer, 2026-12-04): the consensus audit's
  later rounds (C2 on) use the pick screen, like round 1. Pass B and the flagged audit
  show one text, the prefill, so their lines count in the `single` stratum of *c*.

### Text rules

**Allowlist:** Armenian capitals U+0531–U+0556 and small letters U+0561–U+0587 (with
`և`), `՚ ՛ ՜ ՝ ՞ ՟`, `։`, `֊`, `․`, `—`, `« »`, `( )`, `,`, `=`, ASCII digits, and space.
`+` is not in it.

- ASCII digits stay ASCII; numerals the book prints as letters (`Ղուկ. Բ. 8.`, chapter
  in letters and verse in digits; the year `ՌՅԿԴ`) are typed as letters.
- `=` is printed (p453.023, `ՌՅԿԴ =1364`).
- `,` is the Armenian comma and is never folded. `՝` (U+055D, the "but" mark) is a
  different printed mark.

**Folding** (one table, applied as the labeler types, at seeding, to the existing ground
truth before comparing, and in scoring). Armenian punctuation is canonical:

| typed or OCR'd | stored | why |
|---|---|---|
| `.` | `․` (U+2024) | every printed dot, including abbreviations (`Ս․`) and after digits (`8․`) |
| `:` | `։` | the Armenian full stop |
| `'`, `’` (U+2019) | `՚` | the apostrophe in `՚ի`. `’` is folded too (maintainer, 2026-12-04): it stands for no other mark in the Grabar; none of the typed answers or the ceiling outputs has one (2026-12-04), and every `'` there is the `՚` of `՚ի` |
| `-`, `‐` (U+2010), `֊` at line end, right after a letter | `֊` (U+058A) | the word break at a line end: all 43 line-end hyphens typed so far, ~2,200 in the OCR |
| `—`, `–`, `―` (U+2015), and a `-` after a space, punctuation or the line start | `—` (U+2014) | the printed punctuation dash: `Հիպերիքեանց, — և`, line-initial `— և`, the separator `- - -`. It was typed both as `—` and `–` for the same printed mark, and the OCR gives it as `-` about 120 times, and twice as `―` (p559; maintainer, 2026-12-03) |
| a `-` anywhere else (between letters, or a letter then a space mid-line) | not folded | the check blocks it: the four cases in the OCR are misreads (`ա-ա`, `Ե- զայլն` twice for `Ե․ զայլն`, `մինչե- ՚ի`). The Opus and GPT corrections add cases that look like abbreviations (p466 `թի-։`, p485 `աս-։`, p584 `Միջ-ց`, p478 `Այ-ր`), not yet checked against the page: perhaps a printed abbreviation sign read as `-` |

Also: Unicode NFC; zero-width characters removed (the soft hyphen, U+00AD, with them,
until a real case appears; maintainer, 2026-12-04); non-breaking spaces made plain spaces
(removing one would join two words); runs of spaces collapsed and the ends trimmed.

- The em dash was chosen as the one dash (it was typed more often). Phase 11 scoring
  folded `—` into `-`; scoring moves to this table, and the re-score records any change
  in the Phase 11 doc.
- The raw text is stored beside the folded text.
- **The `՚ի` rule on saves** (maintainer, 2026-12-06). The preposition ի standing alone
  is printed `՚ի` (Phase 11's rule, `grabar_shared.text.apostrophe_i`, which Phase 11's
  `+rules` files use too): at the line start or after a space, and before a space, the
  line end, `։`, `․` (or `.`), `,` or `՝`. Word-final ի (`զի`, `երկրի`), `ի֊` at a line
  end and capital `Ի` (the numeral 20, or a sentence-initial preposition) are untouched.
  It isn't part of the fold: a save, a decision and a report are stored folded *and*
  with the rule (`grabar_shared.text.normalize`), the raw text exactly as sent, and the
  engine readings on the pick screen get it too. Plants are scored on the save as given
  (folded, before the rule), so the rule never undoes a plant for the reviewer. Gold,
  adjudication and the export compare texts with the rule on both sides, and read a save
  made before the rule moved to saves with it (from its raw text: below). On the typed public refs (`reports/
  phase4_*.csv`, `phase5_*.csv`, 657 distinct refs) lowercase standalone ի is `՚ի` in 77 of 77 cases; no
  stored prefill or trio reading of the frozen run changes under it (14,127 prefills,
  42,381 trio readings). `՛ ՜ ՞ ) »` were considered for the lookahead and left out: none
  follows a standalone ի anywhere in the book's readings, and the preposition takes none.
  - **Labeling guidance, not a rule** (maintainer, 2026-12-06, checked on the scans):
    `զ՚ի ներքոյ` is printed with `՚` (p567.020, p612.061). There is no automatic rule
    for it: `զի` is a very common conjunction ("for", "that"), so rewriting it would be
    wrong. Those lines are left to the labeler's judgement. `մնայ ՚ի` (p489.089) is
    printed with `՚` and is covered by the rule (a standalone ի after a space).
- **Letter numerals in a citation are capitals** (maintainer, 2026-12-06;
  `docs/backlog/bible_verse_lookup.md`, decision 1). The fold upper-cases a chapter
  numeral in a citation (`grabar_shared.text.chapter_numerals`, the fold's last step):
  before `․ <verse>․` (`Զաքար․ ժԱ․ 11․` → `ԺԱ`), after `վ․` (`վ․ ժԴ․ 6։`), and a psalm's
  number after `Սաղ․` or `Սաղմոս`. The print doesn't tell the two cases apart there (the
  numeral's `Ժ` is the glyph of `ժ` inside a word), so the case is a transcription
  convention, like `.` → `․`. A numeral is one to four of the 28 letters with a value
  from `Ա` to `Ռ` (armenian-lectionary's `ARM_NUM_CHARS`; not `Ց`, so `Սաղ․ կց․` stays),
  a word of its own, written with falling decimal places (`ԺԱ`, `ՃԽԷ`; not `ժամ․ 3․` or
  `Համբ․ 43․`, nor a tone code's `բձ`). Ordinals (`բ․ Կորն․`), tone codes, years and Vol
  II's day numbers are left alone. The fold comes before the `՚ի` rule, so `ի․ 3․` is the
  chapter `Ի`, while a typed `՚ի․` keeps its ի.
  - **On the frozen run:** it changes 4 prefills (the 3 drafts with `ժԱ`, `ժԵ`, `ժԴ`, and
    the garbled p550 line's `մ․ 8․`), 25 trio readings (Gemini 1, Opus 7, GPT 17) and 73
    raw engine readings, all in Vol I and all chapter or psalm numerals (the backlog
    plan's tables). The 18 lines whose trio differed only in a numeral's case agree; with
    the `՚ի` rule on engine readings, 11 of them and 39 consensus lines now show one
    option (`SHOWN` recounted, Phase 11 "Plant count"). It changes no typed answer
    (`labeler_app/tests/test_labeler_numerals.py`, run against the private checkout),
    and the stage-0 estimates don't move.
  - **Only in the fold.** Phase 11's scoring and the frozen groups compare with
    `dev/ocr_eval/score.normalize` (`typed.same`), which the rule doesn't change.
  - **Saves are never rewritten.** The screen, the admin queue, gold, adjudication and
    the export read a save, a decision or a report from its raw text with today's rules
    (`claims.saved_text`), and the machine text and gold answers folded again, so a save
    made before a rule changed reads like one made after. `labeler.cli refold` folds the
    loaded prefills, readings and gold answers again from the seed bundle (a logged
    maintainer command; `labeler_app/README.md`; run on the live database for the
    chapter-numeral rule, 4 prefills and 74 readings (run 2026-12-07)). Claims made
    before it keep the options they showed.
  - **Plants:** none is a change of case alone, so the fold never undoes one; on every
    committed ceiling reading with a citation, each plant place scores the same with the
    rule as without (`test_the_rule_never_undoes_a_plant`). The fold can block a revert,
    though: a plant that makes a word a lower-case numeral before a verse (`Ճղզ․ 3․`) is
    upper-cased in a save that keeps it, so the export and adjudication can't put the
    original back. So no plant goes there: `plants.draw_shared` drops a place whose
    planted option `grabar_shared.text.fold` changes, and requires an exact restore,
    folded, to score as a catch (#108; "Audit: gold lines and plants").
- **A poorly printed letter is typed as intended** (maintainer, 2026-12-08). Where a
  letter is faded, poorly inked or blurred by the scan, so that on its own it looks like
  another letter, and the word makes the intended letter clear, type the intended letter.
  Such a letter is not a misprint: it doesn't look like a typo, only like a faded letter.
  Type a letter as printed only when the print clearly has a misprint: for ճոնաւորութիւն,
  type the ո, even though ճգնաւորութիւն is obviously meant. Misprints are listed in
  `corpus/TYPOS.md`.
  - **The practice keys** keep the intended letter, and each such letter is recorded in
    `practice/worn_<N>.jsonl` in the private transcriptions (`grabar_shared.practice`:
    the line, the letter's offset in the key as shown, the intended letter and the one it
    looks like), written by `dev/line_review/practice.py worn LINE --word W --letter L
    --looks X`, checked by `practice validate` and `load-practice` (each record must fit
    the key's current text), and loaded into `practice_key.worn`. The file is private:
    it names answer letters.
  - **The practice feedback** adds a note at each difference where the save has the
    look-alike at a recorded place (`practice.worn`): the key's word and letter, and the
    convention. The line still differs from the key, so it counts as not right for
    pass/fail; the practice intro on home states the convention before page 1 (maintainer,
    2026-12-08).
  - **Nothing on the book side for now** (maintainer, 2026-12-08): the book's text is
    right under the convention, so there is no public list of poorly printed letters.
- **A true typo is typed as printed, and marked** (maintainer, 2026-12-08): the
  contributor marks it on the line as they save it ("Typo in print", above), and the
  typos the maintainer confirms are listed with the export ("Typos in the print").
  - **Known limit: a standalone ի printed without its `՚`.** The `՚ի` rule puts the `՚`
    back in every save, so such a misprint can't be typed as printed or marked. The rule
    stands (77 of 77 standalone ի in the typed refs have it); such a case goes in
    `corpus/TYPOS.md` by hand.
- **The check:** a line with a character outside the allowlist can't be submitted. The
  error names the character; the escape hatch is **Unlisted character**.
- **Pativ (`՟`)** is allowed. A line containing one also goes to the maintainer's review
  queue: it appears nowhere in the OCR or in the lines typed so far, so either the book
  uses pativ and everyone has missed it (a gap across many lines), or the labeler
  mistook another mark for it.
- **Seeding report:** prefill lines that still fail the check after folding, for rule
  fixes. Tried on the ceiling output (v4 + rule, 8,500 lines, 2026-11-17): 65 fail. 60 are
  printed page numbers (`—(516)-`) on pages not yet reviewed; Phase 9 makes page numbers
  page elements, so they leave the lines at review. The other 5 are real: the four `-`
  misreads above and p604 `SoԵց` (Latin look-alikes). p453.023 (`=`) passes.
  - **Again with `grabar_shared.text`** (2026-12-03, the region-keyed ceiling outputs,
    8,556 lines each; `grabar_shared/tests/test_shared_text.py` pins the first two). The
    page numbers have left the lines.
    - argon (`corr-gemini-4-v4+rules`, the prefill for a flagged line with no majority):
      2 fail, p487 `*Աղօթք` and a Latin `o` on p520 (`ծoն`).
    - 3.1 Pro (`corr-gemini-3.1-pro-v4+rules`): 5 fail, all misreads: the four `-` cases
      and p520 `ծoն`. Two p559 lines had `―` (U+2015, horizontal bar) read for the
      punctuation dash (`, ― և`); the table folds it to `—` (maintainer, 2026-12-03).
    - `corr-opus-5.5-v4-all+rules` fails 12 (11 `-`, 1 `o`) and `corr-gpt-6.2-v4+rules` 9
      (7 `-`, 1 `*`, 1 `o`). Their `-` failures include cases that look like abbreviations
      (p466 `թի-։`, p485 `աս-։`, p584 `Միջ-ց`, p478 `Այ-ր`), not yet checked against the
      page: perhaps a printed abbreviation sign read as `-`.

### Typos in the print (maintainer, 2026-12-08)

A true typo in the print is typed as printed ("Text rules") and marked as the line is
saved ("The labeling screen", "Typo in print"). Decided (maintainer,
2026-12-08):

- **A mark is stored with its save** (`typo_mark`, `labeler.typos`): words `word` to
  `word + count − 1` of the line were printed where `intended` was meant (empty: the
  words shouldn't be there). Who, which claim and pass, and when come from the save; at
  most 8 on a line, and only on a line saved done. A later save of the line supersedes
  its marks with its own, as it supersedes the text.
  - **Anchored by word, not by character.** A save is read from its raw text with
    today's rules, which move characters (the fold collapses spaces and drops zero-width
    characters; the `՚ի` rule inserts a `՚`) but never split or join a word, so word *n*
    of the raw text is word *n* of the text as read, under any rules. The intended
    reading is folded in its line, so a chapter numeral's case and a standalone `՚ի` see
    their neighbours.
  - **A mark lives with the final text.** It counts on a line's final text, as the export
    computes it (pass B, a decision, a reverted plant), while its words stand there
    unchanged (difflib over the words); otherwise it is dropped. Two contributors who
    disagree: texts that differ go to adjudication as any do, and the mark follows the
    text; when only one marked a word they both typed, the mark stands; different
    intended readings both go to the maintainer.
- **The maintainer confirms** (`typo_verdict`, `labeler.typo_review`,
  `GET`/`POST /api/admin/typos`): the queue lists each marked place on the final texts,
  unjudged first, with each intended reading and who gave it. A line with a change
  awaiting a decision waits until it is decided. The verdicts: `typo`, with its class as
  `corpus/TYPOS.md` classes typos (`consequential`, `inconsequential`); `not-typo`
  (printed so, rightly); `misread` (the print has the intended reading), which corrects
  the line by a decision (a fix, never an audit find), on a reviewed line only, since on
  any other a decision would count an audit line as audited without its review. The
  maintainer may judge any live line, marked or not (the typos `corpus/TYPOS.md` already
  lists, a line outside a package), and lines they reviewed themselves: a `misread` on
  the maintainer's own page is a fix exempt from adjudication's rule that nobody decides
  their own change, and never an audit find. The latest verdict on a place stands,
  carried to the final text as a mark is. The verdict's note is public: it is published
  in `typos.jsonl`, and the admin page labels it so.
  - The admin page's **Typos marked** shows each place with its line cut from the page,
    the final text with the place marked, each intended reading with who gave it, and
    the verdict, with a form for one; any live line by its id
    (`GET /api/admin/typos/lines/{line_id}`), its words clicked to choose the place. A
    misread corrects the line, so its place leaves the list (the private list keeps
    it).
  - The queue shows the marks of each done claim's latest save on the line: a claim in
    progress, released or lapsed adds none (a released or lapsed claim's marks stay in the
    private list).
- **The output** ("Seed and export"): the export writes the confirmed typos that stand
  in the final texts to the public `typos.jsonl`, with their offsets in the final text,
  and every mark and verdict to the private `typo_marks.jsonl`. `corpus/typos.jsonl` and a
  per-line field come with step 11's corpus build ("Order of work"); `corpus/TYPOS.md`
  stays hand-written, with the reasoning behind each typo, and p.641's ԺԴ, which is
  outside the labeler.
- **Plants**: a mark never changes how a plant is scored (on the text alone). A
  planted change kept and marked as a typo is a miss: the contributor saw something odd
  and didn't check the page, which doesn't have the change. The export reverts the plant,
  which changes the word, so the mark is dropped and never reaches the queue or the list.
  The reveal and the admin page's plants say so (`typo_marked`), and the reveal adds a
  hint: check the page before marking a misprint.
- **Gold** stays private: the save's response, the reveal and the queue never compare a mark
  with a gold answer or say a line is gold. A gold answer typed with the intended form
  before the convention raises the gold-disagreement alert on a save typed as printed;
  the maintainer fixes the answer (`load-gold`).
- **Typo only**: poorly printed letters are typed as intended and need no mark
  ("Text rules"); the stored `kind` leaves room for more.

### Audit: gold lines and plants

- **Gold lines:** 1–2 per page, typed blank by the maintainer and verified by Claude,
  drawn from engine disagreements first. The ceiling and test-set lines already typed
  are reused as gold. A page with no disagreement line gets a plant instead.
  - **Gold can grow** (maintainer, 2026-12-04): more lines are typed blank as a task of
    their own in `grabar-ocr-private/transcriptions/` (say `gold/`, with the
    `/transcribe` page's records), then loaded with `labeler.cli load-gold
    --tasks ceiling,testset,gold`. A pick between machine readings (the GPT check's
    records) is never gold: it isn't independent of the OCR. `load-gold` leaves out lines
    whose ids appear beside answers in `reports/`, in test files and in `docs/`
    (maintainer, 2026-12-04: the `docs/` rule is decided; `--exclude-docs`, on by
    default): of the 218 typed ceiling and test-set lines, 46 are named there, leaving
    172 gold lines.
  - **Consensus gold:** ceiling lines in the `consensus` group whose reading is wrong
    (the three correctors give the same wrong string and no routing rule fires) go into
    audit packages on their pages, unmarked. They are real consensus errors with a known
    answer, so they measure the catch rate on the errors the audit is looking for. Lines
    both engines read wrong but a corrector fixed aren't consensus gold. Phase 11's
    counts suggest only about 0–3 such lines, so plants carry most of the measurement and
    consensus gold is a realism check, not a second *c*.
- **Audit lines** ("Progressive review"): plants go on audit lines at the same rate as on
  any checked line (below), of the same types. A planted line counts
  toward *c*, not toward the audit. *c* is the pooled catch rate on plants, and the bound
  uses its lower limit (Phase 11, "Catch rate"). A change on an audit line counts as a
  found error only once a trusted labeler confirms it. A missed plant on an audit line
  is put back before its change is judged, and the line goes to adjudication only if
  more changed, as a fix, not an audit find (maintainer, 2026-12-04). A change counts
  whether the audit line was shown blank or with options. Each decision records whether
  it is a fix or an audit find, and the line's stratum.
- **Strata of the catch rate** (maintainer, 2026-12-04): pass A shows each line's
  readings ("The labeling screen"), and a line with one option is read differently from
  a line with several, so *c* is measured apart for the two strata, each with its own
  lower limit. Plants go on both strata at 4% (`plant_rate` and `plant_rate_single`;
  maintainer, 2026-12-04, up from 1% on multi-option lines). **The audit correction per
  stratum** (maintainer, 2026-12-04; `grabar_shared.bound`): every bound uses the same
  limit for both groups: the lowest over all strata (`single`, `multi`), at the existing
  α_c, which needs no α split (every line's own *c* is at least the lowest stratum's);
  `none` (lines shown an empty box: a blank-typed line or one with no reading) has no
  plants and is covered by that minimum. The point estimates use each stratum's own ĉ,
  and finds on `none` lines the pooled ĉ. Lines drawn for a plant with no
  place in the shared part are
  counted per stratum, and the realized rate is reported beside *c*
  (`GET /api/admin/catch-rate?alpha=`, with `grabar_shared.stats.clopper_pearson_lower`).
- **Blank-typed lines** (maintainer, 2026-11-30): a small share of package lines show an
  empty box instead of the prefill, **under 5% of the lines any one reviewer gets**.
  - Each line gets a blank-mode random number from the same seed (drawn at `load`, D1),
    apart from its audit *u*. Blank lines are mostly audit lines, plus some flagged lines,
    so that a blank line doesn't give away an audit line. A flagged line typed blank is effectively a blind
    second reading.
  - The blank share is kept steady across packages, like the plant rate. If an empty box
    makes people more careful on the whole page, every page is affected the same way.
  - A typed line that differs from the consensus counts only once confirmed, like any
    other find, so the typist's own slips don't count as errors in the book.
  - In the bound, blank lines get the same catch rate as prefilled ones. Comparing their
    find rates is a realism check on the plants (Phase 11, "Catch rate").
- **Plants:** a realistic corruption of the prefill, drawn from the engines' actual
  errors (a tone-code letter, a confusable letter pair, a missing `։`, a letter dropped
  inside a word). Applied on the
  server, so the browser sees just "prefill". Scored by whether that change was undone,
  so a plant needs no typed answer and can go on any line. No plant goes where the fold
  ("Text rules") would change the planted text of any option, or an exact restore of one
  so that it no longer scores as a catch (a `։` dropped between spaces, or a change a
  fold rule added later would rewrite, such as a numeral's case). So the fold never
  changes a plant a contributor keeps or undoes.
  - **Scored by edit distance** (maintainer, 2026-12-06; `plants.caught`): a plant is
    caught iff the save is closer, in Levenshtein distance, to the shown text with the
    plant's original put back than to the shown text (`lev(save, unplanted) <
    lev(save, planted)`), for every type, on the save folded and before the `՚ի` rule,
    as before. A tie is a miss: such a save is no nearer the original than the plant,
    as a confusable or tone-code letter changed to a third letter is, and taking the
    miss keeps *c* from being overstated. This replaces difflib's span alignment, whose
    greedy matching scored a restore as a miss whenever the contributor also edited
    beside the plant. A plant is scored once, when its claim is first done, and keeps its
    stored result (`claims.score_plants`): the catch rate, the plant-miss alerts and the
    reveal read the stored `caught`.
    **The revert keeps judging with today's rule** (decided 2026-12-07, under the
    maintainer's 2026-12-06 decision to score by edit distance): `plants.revert` calls
    `caught` again. The export re-judges every plant: `plants.unplant` calls `revert`
    whatever is stored. A report's `current` option in adjudication, the line's latest
    done save, is reverted the same way (`adjudicate._current` calls `plants.unplant`).
    Adjudication's audit items once re-judged only plants stored as misses, so a plant
    that difflib stored as caught but edit distance calls a miss, or one on a line marked
    illegible when its page was first done (stored `caught` NULL) and fixed later with
    the plant kept, was reverted in the export but left in an audit item's change, and
    published once an admin confirmed it. A read-only count on the live DB after R0
    (2026-12-09): stored `caught` and today's edit-distance `caught` agree on all 11
    scored plants, so none was affected. Audit items now revert through
    `plants.unplant` too, as the export does (`adjudicate.items`; maintainer, 2026-12-08).
    The audit plan (`dev/ocr_eval/audit_plan.py`) simulates *c* as a rate and assumes
    nothing about how a plant is scored, so it is unchanged. A
    simulation on the cycle-1 seed (`runs/labeler_seed/cycle1`, one place per type per
    line, each save one edit from a restore or a kept plant): restores scored as misses
    though the save is nearer the original than the plant fall from 27,965 of 562,153
    (difflib) to 0, and kept plants scored as catches from 400 (all ties) to 0. With one
    edit that is so by construction: the only restores scored as misses are the ties,
    43,424, and 25,101 kept plants tie too, each save one edit from both texts (such as
    the letter beside a restored one deleted, which is also the plant kept with that
    letter changed).
    A missed confusable or tone-code plant (a letter for a letter) is swapped back in
    the export where the save reads as the plant and the swap brings the save closer, in
    edit distance, to the original and no closer to the shown text (approved by the
    maintainer 2026-12-07; `plants._swap_back`). The places tried are the span difflib
    aligns with the place, the edges of the edits that touch it, and three characters
    either side of the place and of where it maps to; of the places that qualify, the
    aligned span wins, then the nearest. One swap changes a distance by one at most, so
    each swap made brings the save exactly one closer to the original and changes only
    that letter. The alignment alone left a plant kept with an edit beside it in the
    export when difflib paired the planted letter with a typed one (`մատուցանէլոյ` saved
    as `մատուցանխէլոյ`): in the simulation above, 26,260 of 200,099 confusable and 4,531
    of 34,168 tone-code saves. Now 682 and 117 are left in, every one a tie, which no
    swap brings nearer (the original typed beside the kept plant: `զքէզ` saved as
    `զքեէզ`). The guard on the shown text keeps a planted letter the contributor typed
    near a partly fixed or deleted plant (`Մեսե` planted as `Մէսե`, saved as `Մծսէ`):
    swapping it would bring the save nearer the original only by undoing their edit. In
    a stress run (the plant changed to a third letter or deleted, then one edit within
    three characters that may type the planted or the original letter), the swap without
    the guard made such swaps; with it, none, as on `main`. Scoring and the other types'
    rows are unchanged.
  - **The dropped `՚` is retired** (maintainer, 2026-12-06): the `՚ի` rule on saves
    ("Text rules") would put most of them back by itself. No new one is placed; one
    placed before keeps scoring as it did (on the save before the rule) and keeps its
    reveal note. *c* pools every plant type placed, so R0's early dropped-apostrophe
    plants stay in its pool and the mix of types behind *c* shifts mid-R0; the type that
    replaces it is below.
  - **The replacement type: a letter dropped inside a word** (decided, maintainer,
    2026-12-06; built: `plants.py`, `dropped-letter`). It goes on a letter with a
    different letter on both sides: not the first or last letter of a word, not one of
    a doubled letter (`նն`: either drop gives the same word), not a tone code's
    letters, and not the letters of a letter numeral of up to four letters before a
    dot (`ՃԺԸ.`, a psalm, chapter or verse-end number; the numeral letters are Ա to Ռ,
    as in `docs/backlog/bible_verse_lookup.md`).
    The letters of `՚ի` are never inside a word (`՚` isn't a letter, and `ի` follows it).
    The place must pass these checks in every option shown; typing any option back
    exactly scores as a catch. Neither the fold nor the `՚ի` rule can
    put the letter back: the letters on both sides are letters, so no hyphen or dash
    rule changes, Armenian letters have no canonical composition, and the word keeps two
    letters or more, so no `ի` is left standing alone. A missed one, like a dropped
    `։`, is reverted in the export only if putting it back brings the save closer, in
    edit distance, to the shown text with the letter in it, or leaves it as close when
    the save has no such letter right beside the place. So the revert never leaves a
    save farther from the original, and a tie isn't given the letter twice when the
    letter sits beside the place. When no unchanged stretch of the save reaches the
    place (a line-end `։` with the line's last letter edited: `տէր` saved as `տէդ` or
    `տէ`), it is tried at each edge of the edits that start or end there and put back
    where that brings the save closest (#108's review, F5; in the simulation above,
    line-end `։` plants kept with an edit beside them and left in the export fall from
    7,310 to 0, and no save is left farther from the original). The reveal
    note: "A letter can go missing inside a word: check each word, letter by letter,
    against the page." Under the uniform mix the type applies to almost every line, so
    it becomes the most common type, ahead of the confusable letters. The candidates,
    from the engines' error kinds on
    the frozen run's 11,210 consensus lines (each engine's reading, folded and with the
    rule, against the agreed reading; lines with at least one, Tesseract / Paddle): a
    dropped letter inside a word 83 / 132 (the ceiling's p593 `եդեալքդ` → `եդեալդ` is one
    agreed-but-wrong), a dropped `․` 109 / 24 (on 6,234 lines with one), a comma read as
    `․` 7 / 13 (the ceiling's p543 is one agreed-but-wrong), `։` and `․` swapped 23 / 0, a
    dropped `՝` 6 / 0, a dropped line-end `֊` 2 / 6. For scale, the missing `։` type is
    1 / 0 and confusable letters 1,181 / 468. Keeping three types, with none added, was
    the other option.
  - **4% of checked lines** (maintainer, 2026-12-04; 1% from 2026-11-30): every
    line a reviewer is asked to check (flagged, audit, flagged-audit) carries a plant
    independently with probability 4%, about one per 25 lines, on both strata. A page may
    have none or several, so there is no count per page to rely on. A practice page has
    its own count, 2 (maintainer, 2026-12-15; "Practice pages"). Over the whole review (19,961 checked lines; Phase 11, "Catch rate *c*") that is
    ~775 plants, ~577 on single-option and ~198 on multi-option lines, and at a 90% catch
    rate the strata's limits reach 0.85 and 0.82 (0.74 and 0.76 by the first consensus
    bound; strata recounted 2026-12-06, Phase 11 "Plant count"). The rate may change later
    for workload, never because of what the plants showed.
  - Planted prefills are kept out of the engine's own error figures.
  - **Plant-miss alert** (maintainer, 2026-12-15; before, 2 or more of the last 20 from
    2026-12-04): 3 or more misses among a person's last 6 scored plants in real work
    (claims and known-answer items; practice plants left out, since a practice set is
    judged on its own plants) alert the maintainer, again on each new miss while the
    window holds 3 or more. A done save on a gold line that differs from its answer
    alerts too; the answer is never shown.
- **Every miss** sends that page for an extra pass, even during pass A. So the draft
  has some `verified` pages.
- **End-of-page reveal** (after the last line is confirmed): lines done, time taken, and
  "hidden errors: 1 found ✓" or "1 slipped by", with the planted change shown and a short
  "what to look for" note matched to its type. Encouraging in tone. Contributors are told
  up front, once, that some pages hide planted OCR mistakes, and that finding them
  measures how many errors are left in the book. Gold lines are never revealed (the
  reference could be wrong; disagreements go to the maintainer).

### Contributors

- **Practice first** (maintainer, 2026-12-15; before, two fixed pages each passed at 100%
  with one retry, from 2026-12-07): practice pages in **sets of two** ("Practice pages"),
  with 2 plants a page and feedback after every line. Every save is `done`: practice pages
  have no Illegible, Bad crop or Unlisted. **A set passes** with no new error and at least
  half its plants caught (caught × 2 ≥ scored, over the whole set), each line judged on
  its first save, as saves are stored (`text.normalize`). A **new error** is a difference
  from the key the contributor made: on a line shown blank, any; on a line with readings,
  one at a place where the save differs from every reading shown too, judged place by
  place in the save's own positions (orchestrator, 2026-12-15, from the maintainer's
  "only if a blank is wrong against the key or something different than the machine
  suggestion is typed in"). Picking or keeping a reading as shown is never one: an OCR
  error left in is a missed error, and only the plants test catching, so fixing one OCR
  error and missing another fails no one. **A set fails** as soon as a page ends with a new error (its untouched page
  leads the next set), or at its end with fewer than half its plants caught. Every
  failed set alerts the maintainer; the next set takes pages the contributor has never
  practised, never a page again. After 3 failed sets (`MAX_SETS`) the contributor is
  blocked, with an alert, and told the maintainer will be in touch; with no page left
  before that, they wait for new practice pages. **The key looks wrong:** a line whose
  first save differs from the key can be flagged; it counts for neither pass nor fail
  until the maintainer rules (`practice-dispute`): `key-right`, or `key-fixed` once the
  fixed key is loaded, which judges that line again. A set whose outcome turns on a flag
  waits (`pending`), judged on the flagged lines' best case (their new errors left out,
  their plants caught). A flag on a set that has already failed (and alerted) doesn't
  reopen it; the ruling re-scores it as if the key had been right from the start
  (maintainer, 2026-12-15: "if someone gets docked for a wrong key and it gets fixed,
  they end up getting their score updated to correct"). It may pass; or, failed before
  its other pages began, it reopens and the person carries on with its next page, with no
  new alert and no longer counted as a failed set, while a newer set they began
  meanwhile stops. It reopens only with no new error left even counting every flag
  still unruled as judged: a set whose result still turns on an unruled flag stays
  failed until that flag is ruled (#154 review). If that next page was practised in the newer set meanwhile, it is
  swapped for the next page they have never practised, and with none left they wait
  (decision 3: never a page again). Failing again alerts again. A set that ends stops its pages still
  open (#154 review). Practice work is kept for internal analysis only. Admins never
  practise (maintainer, 2026-12-07).
  - **Built** (#154; `labeler_app/src/labeler/practice.py`, `cli.py`
    `promote-practice` and `practice-dispute`, `schema.sql` "practice sets"): the sets,
    new errors, the 2 plants, the failed set's alert and the block after 3, the flag and
    its ruling, promoted pages; open attempts from before sets stopped by the schema
    (counted as no try), the trained untouched.
  - **The feedback** (maintainer, 2026-12-07), at once after each save: right or not,
    the key line with the spans where it differs from the save marked, and the line's
    plant, found or slipped by, with its "what to look for" note. Exact match fails
    mostly on conventions the store doesn't fold away (`֊` against `-` inside a line,
    say), which can't be learned without seeing the answer; the `՚ի` rule and a chapter
    numeral's case are folded on both sides, so they never fail it. A line can be saved again after its feedback; only the first save
    counts. So the key leaves the server, line by line, after each first save ("Private
    stays private"), and a retry's lines without a plant are partly a test of memory.
  - **Built** (P1a; `labeler_app/src/labeler/practice.py`, `labeler_app/README.md`,
    "Practice pages and trust"): the trust states and their gate, the attempts, the
    feedback, the practice plants, passing, the retry and the block, `load-practice`,
    the `trust` command and the admin routes, and the practice pages out of the queue and
    the bound. The practice screen and the trust control on the admin page are P1b.
  - **Built** (P1b; `labeler_app/web/`, "The labeling screen", **Practice**): the
    practice screen on home and the label screen, its feedback after each save, the end
    of each page with its outcome, and the trust control on the admin page: a person's
    trust with a change to practice, trained or paused and a required note, asking first
    when the change releases the page they hold (the practice report's `claim`, the one
    server addition, kept (maintainer, 2026-12-07); the question names the claim held when it opens, so a page claimed
    while it is open is released unnamed, accepted, #119 review), their trust changes and
    their practice attempts; no control on an admin's row (admins aren't gated). Walked through on
    the dev labeler with fake keys: a pass of both pages, a fail then its retry, and a
    second fail.
- **Practice keys** are the maintainer's corrections of those pages, typed blank in the
  local `/transcribe` (its `practice` set) and verified by Claude ("Practice pages").
  Each key also becomes its page's final text, as `resolved`.
- **Trust states:** practice → trained → back to practice or paused. Passing the
  practice pages makes a contributor trained; every other change is the maintainer's
  (`labeler.cli trust`, or the admin route, which the admin page's trust control uses),
  with a note, recorded in `trust_change`
  (maintainer, 2026-12-07). A new contributor starts in practice; those there when the
  states were added are trained. Only trained contributors and admins claim pages, save
  on them, report and decide. Leaving trained releases the person's active claim
  (not counted as a Can't Finish); setting practice again starts the practice pages
  afresh. The block after 3 failed sets is not a state of its own: the contributor stays
  in practice, blocked, until the maintainer sets their trust (which starts the sets
  afresh, on pages not yet practised). The maintainer makes
  contributors trusted labelers.
- **Trust per book** (second book, step 3; `docs/backlog/second_book.md`, section 4;
  maintainer, 2026-12-23). Built (#184; `practice.py`, `schema.sql` "trust per book"):
  - Trust is per book: the states above hold on each book on its own. The Տօնացոյց's is
    `contributor.trust` as before, and another book's is a `book_trust` row.
  - A contributor trained on one book starts the next with a **one-page set**. Passing it
    makes them `provisional` there, which does real pages. Their first 4 checked plants
    in real work on that book (claims' plants) then decide: half caught makes them
    trained; fewer, or 3 misses first, sets them back to practice on that book, with an
    alert (`provisional check failed`), and every later set there is the full two pages.
  - A first-time contributor's sets are the full two pages, as above. Only the practice
    result sets `provisional`; the maintainer sets practice, trained or paused, as before.
  - **Provisional rules** (maintainer, 2026-12-23; built in #187):
    only those trained on an item's book decide it, known-answer checks included; 6
    pages finished with the check still open alert the maintainer once; a failed check's
    alert lists the pages finished while provisional, and none is requeued
    automatically (the maintainer decides, and `labeler.cli requeue-provisional` sends
    them back: docs/backlog/second_book.md, step 5); home says a check is under way,
    without counts.
- **Recalibration** (dropped, maintainer, 2026-12-11; "R1 design", "Considered and not
  chosen"): a real page with ~3 extra plants (it counts as real work), after 25 pages,
  then 50, then 100 (capped at 100) while every plant is caught; a miss resets the
  interval to 25. These extra plants, like practice plants, would have counted for the
  person's alerts and schedule but not toward the bound's *c* (Phase 11, "Catch rate").
- **Alerts** (to the maintainer only; nothing happens automatically to the person):
  - 3 or more misses in the person's last 6 plants in real work (maintainer, 2026-12-15:
    half the window; practice plants left out). Before, 2 or more of the last 20, which
    with about 7 plants a person in pass A meant 2 misses at all;
  - any gold-line disagreement;
  - every failed practice set (`practice set failed`, saying whether a new set comes
    next, no page is left, or the person is blocked after 3 sets);
  - a practice key flagged as wrong (`practice key disputed`);
  - a page released twice.

  Each alert links to the person's report (pages, lines, time, catch rate, gold
  agreement, misses with their lines), so the maintainer can tell a borderline slip from
  something that needs a conversation. Thresholds are adjusted if they prove noisy.
  Each alert's email says what happened in its subject, one sentence naming the person
  by **first name and id, never an email** (maintainer, 2026-12-08), the page and the
  counts: "Andy (contributor 1) missed 3 of the last 6 plants — p521 (printed 517)"
  (`claims.alert_summary`; "Cloud", "Alerts").
  **Built** as the admin page (maintainer, 2026-12-07; `labeler_app/web/admin.html`,
  `GET /api/admin/stats`, `labeler.admin`): a row per contributor (pages done, Can't
  Finish, lines, time, plants scored, caught, missed and not checked with ĉ (practice
  plants included), misses in the alert's window of 6 (real work only), gold lines agreeing out of those saved, alerts), every alert
  newest first, every scored plant newest first as the reveal shows it, with its note on
  what to look for (2026-12-07), and the catch
  rate per stratum and pooled at the plan's α per look, with the lowest stratum's limit
  the bounds use. A name shows only that person's alerts and plants. Plant answers are
  shown; gold answers never leave the server, even to an admin.
  - **The admin's tools** (built, 2026-12-21; admins only, contributors see nothing new;
    `labeler_app/README.md`). *Open a page*, on home: a PDF page, a printed page number
    or a section title (`GET /api/pages?q=`), each match with its state, and a free one
    claimed for pass A through `POST /api/claims {page}`, whose refusals (a practice page,
    a page held or done, gold not ready, no lines to check) show as the server gives them.
    So the maintainer reaches a page out of the queue's priority order, such as a Volume
    II page that must finish R0 before it pairs with a Volume I page in a practice set
    (maintainer, 2026-12-21). The server still takes a chosen page from any worker: the
    screen offers it to admins only, and a chosen page biases nothing the bound rests on
    (the audit lines, blanks and plants are drawn per line, gold is hidden, practice
    pages are refused, and a page with a known-answer item drawn is done, so refused).
    *Correct a line*, on the admin page: a line by its id with its crop and final text,
    and the corrected text sent as a report with no claim of the admin's own
    (`POST /api/admin/lines/{line_id}/reports`, `adjudicate.admin_report`, with a
    report's checks: the line cap, the allowlist, not the current text, no identical
    open report), on any page, reviewed or not (maintainer, 2026-12-25: a known
    misreading on a page nobody has reached), but not on a practice page (any line
    there, keyed or left out of the key). The id is typed as the screen shows it: an
    unprefixed id names a line of the admin's chosen book (`claims.line_as_typed`). The admin then decides it on the pick screen:
    an admin may decide a correction report they filed, also on a page they reviewed
    (maintainer, 2026-12-21), since a report is a fix, never an audit find, as a typo
    verdict's misread corrects a line. Audit items, and items anyone else made, keep the
    rule that nobody decides an item they made. The admin's own open reports come first
    on their pick screen, after an item they hold (orchestrator, 2026-12-21). Once
    decided it is the line's final text, which the export and `promote-practice` read:
    the report-then-decision trail that fixes a practice key at its source before its
    page is promoted. A later save alone doesn't change it; a later audit change on the
    line is still an audit item, so the find counts, and offers the decided text beside
    the machine text and the change (`decided`); a lease written before the decision is
    written again, and a decision on a stale lease is refused. The report row
    names the page's latest done pass-A claim, or none on a page not reviewed yet
    (`report.claim` nullable since 2026-12-25). **Not text** beside it (maintainer,
    2026-12-25; `POST /api/admin/lines/{line_id}/not-text`, `claims.not_text`) takes a
    box with no text of its own out of the layout, such as an ornament or a second box
    over a line that has its own: the line is retired with no successor, so packages and
    the audit draw, which read live lines only, leave it out, and the export keeps it
    with no final text. Refused on a practice page, a gold line, a page being labeled
    (its package would keep the line), a line whose change waits for a decision
    (the item would vanish undecided) and a grown check's answer not withdrawn. It is the one control
    for a line that isn't text; a box that cuts a real line badly still waits for the
    bad-crop fix. A report's current text is now the line's latest
    decision when it has one, as the export's final text takes it, not the save that
    decision overruled. A typo in the print is entered as printed (the key keeps it as
    printed) and recorded as the maintainer's `typo` verdict under Typos marked, which
    changes no text. An admin's self-decided report would count as confirmed in report
    precision, when that is built.
- **Report precision:** the share of a person's reports a second person confirms, shown
  to the maintainer (for the optional shortcut under "The labeling screen").
- **Stats** (pages, lines, catches) are shown to the contributor and to the maintainer.
  Misses never reduce credit. There's no accuracy leaderboard.

### Accounts and licence

- **Invite-only.** Self sign-up is off. The maintainer creates each account, and Firebase
  emails a set-password link from its default `…firebaseapp.com` sender. The maintainer
  warns invitees about spam folders; a custom sender domain is for later.
- **At sign-up:** first name (required), last name (optional), the contributor agreement,
  and a privacy note on what is stored.
  - The agreement: corrections are licensed **CC BY-NC 4.0**, matching the corpus, and the
    project may relicense them within non-commercial terms (for example to BY-NC-SA later).
    Claude drafts the text; the maintainer reviews it. It isn't legal advice.
  - Both texts live in `docs/labeler/` and write the contact address as `{contact_email}`.
    The app fills it in from the `LABELER_CONTACT_EMAIL` environment variable, so the
    address is shown only to invited contributors, never published in this public repo.
  - **The agreement step: built** (maintainer, 2026-12-15; `labeler/agreement.py`), ahead of
    R2 because a new contributor joined. After sign-in, a contributor who hasn't accepted
    the current version sees both texts, the credit checkbox and "I agree"; every work
    route refuses them until then (403, `code` `agreement-required`), while `/api/me`,
    `GET`/`POST /api/agreement` and the admin routes still answer, so an admin is never
    locked out of the admin page (the labeling screen asks admins too). The version is the
    agreement's own "Version N" line: a new one asks everyone again. A privacy-note change
    doesn't by itself; for one that matters, raise the agreement's version too
    (maintainer, 2026-12-15). Each acceptance is a
    row of `agreement_acceptance` (contributor, version, time), kept per version because
    earlier work stays under the version accepted then ("If these terms change"); one log
    line each, id and first name only. The texts are served as committed, rendered by the
    module's own small Markdown renderer; without `LABELER_CONTACT_EMAIL` only a dev run
    starts, and `deploy.py app` stops first. The header's "Agreement and credit" reopens
    the screen to reread it and change the credit choice (the "settings" both texts
    name). The admin page's agreement column, that reopen link and the log line are kept
    (maintainer, 2026-12-15). The rest of the sign-up page (first name, last name) and invites still come
    before R2.
  - The grant runs to Andy Ylitalo as maintainer, and to anyone he passes the project to,
    so the relicensing right survives a handover.
  - **Collective attribution:** contributors agree that crediting "grabar-ocr, Andy
    Ylitalo, and contributors" (with Calfa for the OCR), plus the published credits list,
    meets CC BY's attribution requirement. Researchers copying a line can't name every
    contributor. When volunteer text first lands, `corpus/LICENSE`'s copyright line
    ("Andy Ylitalo, for the compilation, corrections …") gains "and contributors", and its
    reuse credit matches this wording.
- **Credit by name** is an opt-in checkbox at sign-up, changeable in settings. Otherwise
  the contributor is counted as an anonymous contributor.
- **Names never enter public git.** The credits list (names who opted in, plus a count of
  anonymous contributors) is published in each release's notes (a GitHub Release), not
  committed. It isn't keyed by the submission ids, so a name isn't linked to anyone's
  lines, timings or accuracy. Withdrawing credit or deleting an account removes the name
  from the next release and from earlier releases' notes; copies others already made
  can't be recalled.
- **Deleting an account** keeps the corrections, re-attributed to "anonymous contributor",
  and erases the name and email.

### Where the data lives

The repo is public on GitHub, so anything exported to it is world-readable.

| place | what |
|---|---|
| **Database** (live source of truth for all human work) | accounts and their trust, claims, every submission, line statuses, gold, plants, practice keys and attempts, alerts, typo marks and verdicts |
| **Public git** (`grabar-ocr`) | the layout and regions; the corrections export (opaque contributor ids, no names); `certainty.json`. The prefill comes from the book-wide outputs (GCS + manifest, AGENTS.md "Data storage") |
| **Private git** (`grabar-ocr-private`, a private GitHub repo cloned beside this one; maintainer, 2026-11-17) | answers: the ceiling and test-set transcriptions, gold lines, practice keys, the plant log, the audit seed and draw, alert history, and the opaque id → credit name map. Scripts find it through a configured path |
| **GCS, private** | page images for the app |
| **Firebase** | emails and passwords (Google's side) |

- **Private stays private:**
  - The server enforces it, never the browser. Gold answers never leave the server, and
    plants only in the end-of-page reveal, fetched after the page is done. A practice
    key leaves the server only in the feedback on its own line, after that line's first
    practice save (maintainer, 2026-12-07, "Contributors"), and, as the page's final text,
    in the releases (below). Admin endpoints check the role on the server. Logs never
    contain emails or answer text.
  - Buckets use uniform access control with no public access; only the Cloud Run service
    account reads them. Only the maintainer's Google account has roles on the project.
  - The export writes public and private parts to different destinations. A test checks
    that the public export contains no private fields, and `.gitignore` excludes the
    private paths.
- **The answers committed so far** (ceiling, test set, GPT check) left this repo at the region
  migration (step 4b) for `grabar-ocr-private`. Older commits still contain them; that
  risk is accepted, since contributors are people the maintainer knows.

#### What is public, and what we trust (maintainer, 2026-11-26)

- **Public from stage 0:** the machine draft's text, and each release's aggregate figures
  (per group: lines, audited lines, errors found, point estimate, bound; the bar passed).
- **Private until the final release:** each line's group and certainty score; the manifest
  shows unreviewed lines as `machine`. Either would mark the audit lines in a package.
- **Private always** (`grabar-ocr-private`): the seed for the audit numbers *u* and the
  draw itself, the plant log, gold answers. With the seed and the public code, anyone
  could recompute which lines are checks.
- **Practice keys: public from the first release** (maintainer, 2026-12-07). A key is
  its page's final text, `resolved`, so each release publishes it; the machine draft
  doesn't (it publishes machine text only). Contributors are trusted not to look it up
  before practising, as they are trusted with the draft and the plants (below).
- **Trusted, not enforced:** a plant changes the prefill on the server, so a planted line's
  prefill differs from the public draft, and comparing the two would reveal every plant.
  The same goes for gold answers in old commits. Contributors are invited, and are trusted
  not to consult the published draft or the repo history while labeling.

### Seed and export

Both are scripts the maintainer runs from the Mac; no scheduled jobs.

- **Seed:** the frozen layout's regions, the prefill, the risk signals per line (engines
  agree?, which reading v4 chose, did v4 change an agreed line, risk pattern hit?), the
  three correctors' readings, each line's group and certainty score, each line's audit
  number *u* (from a seed kept in `grabar-ocr-private`, never in this repo or the seeding
  report), gold lines and practice keys. It writes the seeding
  report.
  - It refuses to run while answer files are still in the public tree (the guard that
    the move in step 4b has happened).
  - Gold excludes every line whose answer was published beside its id: the lists of wrong
    lines in `reports/` written before step 5 (`phase11_ceiling.md`, `phase11_consensus.md`,
    `phase11_routing.md`, the `ref:` lines of `phase11_ocr_comparison.md`), test
    fixtures, and the line ids `docs/` names beside answers (maintainer, 2026-12-04; see
    "Gold can grow").
- **Export** (maintainer, 2026-12-04; built in E2, `labeler.cli export`, see
  `labeler_app/README.md`):
  - Public: `data/corrections/review-2026/page_<N>.jsonl`, a header and then one record
    per region (not under `data/transcriptions/`, which `.gitignore` excludes so that no
    answer file is committed): `{region, line_id, prefill {engine, text}, final {text,
    status}, submissions}`, with every submission `{contributor, pass, text, raw_text,
    status, at, seconds}` under the contributor's random public id. The geometry isn't
    repeated: the header names the page's file in `data/regions/` (`geometry`), with
    `notes` on the statuses and the plant reverts, the release (`name`, `kind`, `at`),
    and `dev` on a dev load's export. A retired region (a
    bad-crop fix) carries `successor` and no `final`. Submissions are the saves of every
    claim not in progress: a lapsed or released claim's saves are exported, but drop out
    of later exports while their claimant resumes it (it is active again), and return once
    it is done. The export replaces the folder whole, and only after every file is
    written, so a failed export leaves the last one intact. The database commit (the
    `release` row and its lock) runs after the public folder is swapped in: if that
    commit fails, the public headers name a release the database never recorded, and
    rerunning under the same name overwrites the folder.
  - The final text and status, in this order: `resolved` (a trusted labeler's decision),
    `verified` (pass A = pass B), `single` (one done save), else `machine` (the prefill).
    A line marked illegible, bad crop or unlisted is `invalid` until resolved. A change on
    an audit line, or a report, keeps the machine text until a decision confirms it.
    Missed plants are reverted in the final text, and in every public submission's
    `text` and `raw_text` that kept one; the header says so.
  - **`final.status` shows which past lines were audited** (accepted, maintainer,
    2026-12-04, "Seed and export"). The group isn't public, but two signs are: a line
    whose pass-A save differs from its prefill and still shows `machine` (an audit line's
    change awaiting its decision), and a line `resolved` after a pass-A save. That doesn't
    reveal the next package's audit lines: each line's *u* is drawn on its own, so the
    lines audited so far say nothing about which others fall below the next round's
    share.
  - Also `certainty.json`: counts per status, and per group the lines, audited lines,
    errors found, point estimate and 95% bound (`grabar_shared.bound`), with the release
    bar the book's bound passes. Beside them (accepted, maintainer, 2026-12-04, "Seed and
    export"): the catch rate per stratum (plants, caught, ĉ, *c*<sub>L</sub>); each
    look's share, effective share, due and planted lines, α, finds per stratum (*k*) and
    *c*<sub>L</sub>; the flagged group's lines reviewed, changes per stratum and the gold
    lines' rate of right lines changed (`broken_rate`); the plant rates; and the plan's
    stage-0 estimates. The effective share (maintainer, 2026-12-04, "Seed and export") is
    the look's share times the share of its due audit lines that carry no plant, counted
    in the database: planted lines count toward *c*, not the audit. A look counts only once its round is complete: every
    audit line of the round is in a done package and saved done (a line marked illegible,
    bad crop or unlisted isn't audited until it is resolved), and no change on one awaits
    a decision; until then the last complete look stands, or the stage-0 estimate. Its
    inputs come from the audit plan (`data/audit/review-2026-cycle1.json`: round shares,
    α per look = α ÷ looks, the stage-0 estimates): `load` copies its fixed inputs (round
    shares, α, strata) into `config`, and the export checks them against it, refuses a
    plan file with uncommitted changes, and pins its sha256 and commit at export time;
    the database's current audit share must be one of the plan's rounds. Every bound
    takes the lowest *c*<sub>L</sub> over all strata at α<sub>c</sub>, with no split.
    **The catch rate is pinned at each look** (maintainer, 2026-12-08, "Accuracy
    panel", DC2): a look's ĉ and *c*<sub>L</sub>, and so its point estimate and bound,
    count only the plants scored by the time its round was complete (the latest of its
    due lines' done pass-A claim ends and the decisions that gate the round; "Accuracy
    panel"), so the bound doesn't
    move between looks as later plants are scored. Each look records that moment and its
    plants per stratum (`look.at`, `look.plants`; both kept in `certainty.json`,
    maintainer, 2026-12-08); the top-level `catch_rate` is the rate
    at export time, which the flagged group's point estimate (no look yet) uses. The
    final release (`--final`) adds each line's group; the certainty score isn't built
    yet.
  - **A release locks its pages** (`--release NAME`; a `release` table of `{name, kind
    draft|release|final, at, pages}`): the pages whose human text it includes (a done
    claim) can't be saved again on that claim (409), and leave "my finished pages". An
    export without `--release` is a dry run and locks nothing.
  - The typos in the print (maintainer, 2026-12-08, "Typos in the print"): `typos.jsonl`
    beside the page files, a header and then each typo the maintainer confirmed that
    stands in a line's final text, in page and line order, `{region, line_id, page, at,
    end, printed, intended, class, note}`, `at` and `end` code points of the final text
    from 0 (as the practice keys' `worn` offsets count). The machine draft lists none.
  - Credits: the release-notes list (names who opted in with `add-contributor --credit`,
    anonymous ones as a count), written to a file the caller names (`--credits`), never
    committed and not keyed by contributor id.
  - Private, to `--private DIR` (e.g. `../grabar-ocr-private/labeler/<release>/`):
    plants (line, type, caught?), the draw (each package's audit and blank lines; public,
    it would show contributors which lines are checks), each line's group until the final
    release, gold answers, alert history, the public id → credit name map, the practice
    keys (`practice_keys.jsonl`), the practice attempts (`practice.jsonl`), and every typo
    mark on a save and every verdict (`typo_marks.jsonl`). **Who accepted the contributor
    agreement** (maintainer, 2026-12-15; built): `agreements.jsonl`, one record per
    acceptance, `{contributor, first_name, last_name, version, agreed_at}` under the public
    id, so the licence's provenance doesn't live only in the database and its backups. The
    names are filled only for contributors credited by name, as `contributors.json` carries
    them (maintainer, 2026-12-15: the private repo's history can't erase a name when an
    account is deleted). Its header's `work_before_acceptance` flags each contributor whose
    saves, decisions or reports on real pages include some made before their first
    acceptance of any version, or who has none on record (R0's work predates the agreement
    step): the count of each, the first and last, and when they first accepted. A flag,
    never a refusal; an admin's decisions are flagged too, until they accept. The machine
    draft writes the file too, with public ids only, since it names nobody (maintainer,
    2026-12-15). It never
    writes the audit seed (`audit/.../seed.json`). The certainty score joins it when it is
    built. Emails are never exported.

### Accuracy panel (maintainer, 2026-12-08)

The maintainer asked for the book's line accuracy, live, with its confidence bound, the
kinds of line in a pie chart, and the lines still to review to reach 99%, 99.5% and 99.9%.
Decided (DC1–DC10, maintainer, 2026-12-08):

- **Two panels** (DC1). Admins get the full panel on home (`GET /api/admin/accuracy`,
  `labeler.accuracy`), built first; then a slim contributor panel (PR 2).
- **The same numbers as the export.** The panel runs `export.certainty` on the database
  as it stands, so it and `certainty.json` never disagree. The 95% bound exists only at
  complete looks; nothing is estimated from a round in progress (Phase 11, "Rules that
  keep it honest", 1).
- **The catch rate is pinned at each look** (DC2), in the export and the panel alike
  ("Seed and export", `certainty.json`): otherwise the live bound would drift between
  looks as plants are scored, which is the peeking the planned looks exist to avoid.
- **When a look's round was complete** (maintainer, 2026-12-08; narrowed in review so
  that only the decisions that complete a round date it): the latest of its due
  lines' done pass-A claim ends and the decisions that gate the round, which are those
  on its audit items and, for a line whose latest pass-A save at its first decision isn't
  done, that first decision, which resolved it, even when the line was corrected to done
  later (`export.look_completed`; PR 2). Save times are left out, so correcting a
  finished page later never moves a look, and neither does a report decided after it.
- **The plan ships in the container** (DC3): `data/audit/` is in the build context and
  copied to `/plans` (`LABELER_AUDIT_PLANS`); the panel reads the plan the database was
  loaded with (`<layout>-<cycle>.json`) and refuses one whose fixed inputs differ.
- **"99% right" is the release bar** (DC4): the book's 95% upper bound on wrong lines ≤
  1%, 0.5% or 0.1% of its 14,127 lines, the bars the releases use; shown as "right at
  least" (one-sided, DC5), never a two-sided interval.
- **Lines to each bar** (`grabar_shared.projection.project_from`, a new shared module,
  DC10): the lines still to check along the plan's order of rounds until the book's
  projected bound first passes the bar, from where the review stands (lines checked per
  step, plants scored, looks complete). Its assumptions (DC6): the consensus group's
  wrong lines are its point estimate plus the errors found; the flagged lines left after pass B are (the reviewed lines' point
  estimate + the unreviewed lines' stage-0 estimate × (1 − *c*<sub>A</sub>)) ×
  (1 − *c*<sub>B</sub>) + the rate of right lines changed × the flagged lines, or the
  plan's scenario A (10) while any input is unknown; and each stratum's true catch rate
  is its ĉ once it has 30 plants, else 90%. A bar no step of the plan reaches shows as
  "not in this cycle".
- **The team's total only** (DC7, DC8 as changed): the remaining lines are assumed split
  evenly among the active contributors (trained or admin, a done claim in the last 14
  days), but only the team's total is shown, and only their count is returned. Nothing is
  itemized by contributor in either panel: aggregated line counts and the aggregated
  catch rate only.
- **The kinds of line** (the pie, a table beside it naming each slice with its count and
  share): consensus machine text not audited; flagged machine text not yet reviewed;
  consensus lines checked in the audit; flagged lines reviewed once; two passes agree or
  decided; waiting (a change awaiting a decision, passes that differ, or marked
  illegible, bad crop or unlisted); practice pages. Gold lines are inside these, not a
  slice; p.641 (582 lines) is outside the labeler and the 14,127.
- **Cost** (DC9): the panel reads every line and save, so it is reused for 60 seconds
  (`accuracy_ttl`); each request computes it on its own REPEATABLE READ, READ ONLY
  snapshot. The contributor panel holds its estimate, catch rate and bars per look, in
  `config` (PR 2, P1).
- **Why a number is missing** is said in counts: the round C1 lines audited of those due
  and awaiting a decision, no flagged bound before the flagged audit, the flagged point
  waiting for a gold line with a right prefill, a stratum short of 30 plants.
- **Built** (PR 1, #124; DC1: two PRs, the admin panel first): the admin panel, its route, the pin, `grabar_shared.projection`
  (moved from `dev/ocr_eval/audit_plan.py`, which re-exports it) and the plan in the
  container.
- **Built** (PR 2, #136): the contributors' panel on home (`GET /api/accuracy`,
  `accuracy.team_view`; trained contributors and admins, shown to those who aren't
  admins), aggregates only, naming and counting no contributor (DC7, DC8 as changed):
  - held from one look to the next (`accuracy.at_look`, `accuracy.held`): the book's
    point estimate and its "right at least" bound, the share of plants caught over all
    strata of those scored by the look's completion, and the team's lines to each
    release bar, rounded up to 100. Before any look, and while the book's point is
    missing at one, the estimate is the machine draft's rough one, marked "≈" and
    "rough", with no bound; the catch rate and the bars show from the first look;
  - the book's lines in three kinds, as one bar with a table: machine text not
    reviewed by people, reviewed by people, practice keys. They follow the admin
    panel's numbers (reused 60 seconds, one computation for both routes; while one
    request computes them, the others get the numbers before, but on an instance with
    none yet, a cold start, they wait for the first computation). They are bare counts
    of lines saved: a caught plant and a missed one count the same.

  Decided (maintainer, 2026-12-10):
  - **P1, the pin:** the held figures are stored per look in `config` (key
    `team_view_look`: the look's key and its figures; no schema change), so every
    instance and every cold start serves the same. The snapshot is written by the first
    contributor request at a look, from the admin panel's numbers it sees (the first
    writer wins; the admin route never writes it); the row is replaced only at a later
    look,
    and a round that falls incomplete again keeps the last snapshot rather than going
    back to the rough estimate. Before the first look nothing is stored: the rough
    estimate doesn't move.
  - **P2:** the bars are held with the estimate ("it's an estimate based on
    estimates"); before the first look they are left out.
  - **P3:** the panel's contents and payload as built, "fine for now". No catch rate
    before the first look; the kinds follow the admin panel's numbers.

**A rough estimate meanwhile** (maintainer, 2026-12-08, asking "Why is there no estimate
of the accuracy of the OCR of the book right now? Even a rough estimate is helpful."):
while the book's live point estimate is missing, the first tile shows the machine draft's
instead, marked "≈" and labelled rough: the machine text before review at the stage-0
rates (`export.certainty(..., machine=True)` on `export.machine_state`, as the machine
draft's `certainty.json` has it). Before round C1 the consensus group already has its
stage-0 point, so the live point goes missing only through the flagged group's: once
pass A changes flagged lines, until a gold line with a right prefill has been reviewed
(the rate of right lines changed) and every stratum with changes has plants (its ĉ), as
the panel's reasons say. At the plan's group sizes (`data/audit/review-2026-cycle1.json`:
11,210 consensus lines at 1.81%, 2,917 flagged at 9.52%) the rough estimate is about 481
of the 14,127 lines wrong, ≈96.6% right. The 95% bound tile has no rough value.
**Built** (#127).

### Download a snapshot (maintainer, 2026-12-15)

The maintainer asked for a way to download the current transcription with its
corrections. Decided:

- **The export's text, read only.** Each live line's final text as the export reads it
  (`export.read_state`, `export.finals_of`): missed plants reverted, a change on an audit
  line waiting for its decision kept back (the machine text). `final` and the export are
  unchanged. Nothing is written: no release is recorded and no page is locked. One
  REPEATABLE READ, READ ONLY transaction, so a download never holds up a save.
- **Two formats.** Text: the pages in printed order, each under a heading naming the page
  and its printed number, then one row per line in reading order. JSON lines: one record
  per line in reading order, with its line id and text. Both open with a header: "working
  snapshot as of <UTC time>, not a release, not certified", and the code it ran from when
  known.
- **Admins only** (`GET /api/admin/snapshot?format=txt|jsonl`): the JSON lines carry
  each line's `status` from `final` (machine, single, verified, resolved, invalid); the
  text file has none. Practice pages come out as their keys.
- **A button**: "Download current text", in both formats, on the admin page, served as a
  file download (`Content-Disposition: attachment`, the UTC date in the name). Reused
  for 60 s per instance (`snapshot_ttl`), as the accuracy view.
- **No contributor download for now** (maintainer, 2026-12-15). The design first gave contributors the text alone, with no status. But a
  contributor's file can be compared with what they see, and it would point to the plants
  and give away the known-answer checks' answers, which would make *c* and the checks
  meaningless:
  1. **Plants.** Every line not yet reviewed comes out as its machine text, without its
     plant: compared with a package's options, it shows each plant on the page. The
     published machine draft does the same, and contributors are trusted not to consult
     it while labeling ("What is public, and what we trust"); the snapshot would put it a
     click from the labeling screen, and with the corrections that the draft lacks.
  2. **Deciders.** A known-answer item's gold line usually comes out as its pass-A text,
     without the item's plant: copying it passes the check, and a line whose file text
     is the non-machine reading is likely a check (or a report), since a real audit
     item's line shows the machine text.
  3. **Their own audit lines.** A change of theirs on an audit line shows as the machine
     text until it is decided, which marks it as an audit line. The public export shows
     the same sign ("`final.status` shows which past lines were audited", accepted
     2026-12-04); the snapshot would show it as soon as the page is done.
  4. **Pass B** (step 12): the file would show pass A's text to a pass-B reviewer, whose
     pass is meant to be blind. Releases will publish the same, for released pages.

  The options weighed: (a) accept the file under the trust rule; (b) show each
  contributor their own latest saves, which closes 3 only; (c) admins only for now,
  chosen; (d) the last release's text only (none yet). The machine draft is already
  public (published during R0), and the checks' answers are still the reason to wait:
  when contributors get a download is the maintainer's to set (2026-12-15).

**Built** (#146; `labeler.snapshot`; `labeler_app/README.md`): the admin route and the admin
page's buttons; there is no contributor route. The header names the checkout's commit,
else the Cloud Run revision (`K_REVISION`), whose `commit` label names the commit.

### Non-functional

- About 12 people at once; one instance is plenty.
- Under 200 ms from Enter to the next line (optimistic submit, the page image already
  loaded).
- A line counts as saved only once it is committed to the database. At most the line in
  flight can be lost.
- No uptime guarantee; a short outage is fine if no data is lost.
- Per-user rate limits; an account can be disabled.

## Where this stands (pick-up note, 2026-11-21; updated 2026-12-23)

- **Deployed and loaded** (2026-12-05): A (#79), B (#83), C (#85), D1 (#88), D2 (#89),
  E1 (#94), E2 (#95), the deploy code (#98), its setup fixes (#100) and the draft-only
  export (#101) are merged. E1 is the capital check (Phase 11,
  drop-cap step 4), each drop-cap line's `capital` field ("Flagged capitals go with the
  body text"), the bound per stratum (`grabar_shared.bound`) and plants at 4%. E2 is the
  release export, the release lock, public ids and credit, and `certainty.json` ("Seed
  and export"). D3 is deferred. The deploy code ("Deploy") is the deploy script, the
  container, Hosting's config and Firebase sign-in, with page images through signed
  URLs. The one-time setup, the first deploy, the alerts and the cleanup after it are
  done, 2026-12-05. The site serves the frozen book-wide run: its 183 page images, the
  seed `load` with the audit seed (183 pages) and `load-gold` (172 gold lines). Phase
  11's audit-plan check and both stage-0 estimates are in (#97).
- **R0 under way** (2026-12-06 → 23). Merged since, most of it from the maintainer's
  first R0 sessions:
  - the screen: dark, with the line alone above its readings (#103); a changed ՛ ՜ ՞ no
    longer hides its letter (#107); readings on one line and a context view that fits
    the window (#111); prefill buttons, a page's reveal reopened, the admin link and
    shared marks (#115); the reveal shows each plant's line and place, results for every
    finished page in printed order, arrows that stop at the ends (#121);
  - text rules: the `՚ի` rule on engine readings and saves (#105); chapter numerals as
    capitals in the fold, `labeler.cli refold` and folded reads (#109; the live refold
    run 2026-12-07);
  - plants: the dropped `՚` retired (#105) and the dropped letter added (#108); scored by
    edit distance, a tie a miss, with the line-end `։` revert (#110); a missed swap put
    back by edit distance in the export (#118); a report's current option reverted
    (#120); a retired region's plant found again in the prefill as stored (#123);
  - the admin page (#112) and its accuracy panel, with each look's catch rate pinned
    (#124);
  - practice: the key tools (#114), the server and trust (P1a, #116), the screen and the
    trust control (P1b, #119);
  - text caps of 400 for a line and 2,000 for a note (maintainer, 2026-12-08), and the
    deploy's smoke check of the JS modules (#120);
  - plants stay uniform over the types a line allows, with no weights, and *c* pooled
    (#126); alert emails say who missed what, by first name and id, and the accuracy
    panel shows a rough estimate when the live point is missing (#127);
  - practice: a right line moves on without a click and the feedback shows every
    difference (#128); poorly printed letters are recorded in the keys and the feedback
    explains the convention (#129, "Practice pages");
  - typo marks: a true typo in the print is typed as printed and marked, with the
    maintainer's typo queue and the typo lists in the export (#131); the screen, the pick
    screen and the admin page's queue (#132), the button kept low-key for the rare clear
    typo (maintainer, 2026-12-09);
  - audit items revert a missed plant as the export does (#134); `practice check
    --hires` cuts each key line from the page PDF at the scan's resolution (#135); the
    contributors' accuracy panel on home, its figures held per look (#136, "Accuracy
    panel"); `remove-practice` and home's finished list capped (#138);
  - R1, designed and built ("R1 design", decided 2026-12-11; #139): trusted labelers set
    on the admin page, with the "Both readings wrong" tile (#140); blind known-answer
    checks in the trusted queue (#141); the whole-line confirm on the pick screen (#142,
    live 2026-12-11 21:09 UTC, the split point for measuring it);
  - the empty box's prompt at the typed size (#144);
  - the machine draft, published during R0 ahead of R2 ("Order of work", step 9; #145,
    #147, 2026-12-15): `machine-draft-1` as `corpus/book.grabar.draft.md`;
  - admins download a working snapshot of the text (#146, "Download a snapshot");
  - the contributor agreement at sign-in (#148), its refusal saying only the line is
    unsaved and what to do (#150), and who accepted it, in the private export (#151);
  - a polished labeling screen: the caption, reading colours, quiet trouble buttons
    (#153);
  - practice sets ("Practice pages"; #154): two pages a set, judged on new errors and
    half the set's plants, at most 3 sets, "The key looks wrong" for a disputed key line,
    and promoted pages (`promote-practice`), whose keys are written in the
    transcriptions' format (#165, `grabar_shared.jsonfmt`);
  - admins open a chosen page and correct a done line by a report (#164, "The admin's
    tools");
  - the misprint panel, a word picker for marking a typo in the print (#166, "Typo in
    print");
  - a second book in the labeler (`docs/backlog/second_book.md`, steps 1–3, 2026-12-23):
    the book key (#176, #177, #178), serving by book (#182), trust and practice per book
    (#184) and the provisional rules (#187); the Տօնացոյց's export is unchanged;
  - grown checks G1, their selection and loading (#183; "R1 design", Part 3): on the
    live database `grow-checks --check` found 10 candidates, 6 qualifying (2026-12-23),
    against the 14 G2 is served at; nothing written yet, waiting for p470 and p560 to
    become practice pages;
  - the accuracy panels answer, with a reason under "missing", at a look whose catch
    rate's lower limit is 0 or whose effective share is 0, and the looks after it still
    project (#186);
  - the UX redesign, phase 1 (#188; maintainer, 2026-12-23, D1–D10 as recommended): a
    shared top bar with Labeling | Admin, the admin page in views by hash, "Needs your
    attention" and the admins' accuracy panel on its Overview, folds remembered per
    device, one row per finished page latest first, and paging on the client.

  Practice pages live: p497 and p610, typed, verified and loaded (`load-practice`, 136
  keys, 2026-12-08; the poorly printed letters added 2026-12-09), and p517 and p616,
  promoted from R0 and loaded 2026-12-22, their keys checked line by line. Each practice
  set pairs one Volume I page with one Volume II page (pp.553–643; maintainer,
  2026-12-18). The live revision is `labeler-00042-s9c`, at `115fcc4` (#187), deployed
  2026-12-23, after, the same day, `labeler-00041-whs` at `7e1333f` (#188),
  `labeler-00040-fmm` at `ae56e9d` (#186), `labeler-00039-gpw` at `9ace5d3` (#183, with
  `grown_answer`'s `init-db` after a backup), `labeler-00038-84z` at `cc53582` (#182,
  #184), `labeler-00037-99v` at `3ae3dc3` (#178) and `labeler-00036-4sf` at `89c0cac`
  (the book key #176, and #177); the book key's, #184's and #187's `init-db` each ran
  after a backup and a dry run on a copy (second_book.md, step 1); earlier,
  `labeler-00035-4bn` at `6a6e614` (#166, 2026-12-21), `labeler-00033-wh2` at `4ed87f4` (#154) and
  `labeler-00034-wjl` at `3acdc6e` (#164, #165). Cloud SQL `init-db` runs, each after a backup,
  added the practice schema (2026-12-07), the practice keys' poorly printed letters and the
  typo tables (2026-12-09), `role_change`, and `known_item` with the lease tokens
  (2026-12-11), `agreement_acceptance` (2026-12-15, after #148; deployed as
  `labeler-00029-8qk` at `8cb8c55`), and `practice_set` and `practice_dispute`
  (2026-12-15, after #154; deployed as `labeler-00033-wh2` at `4ed87f4`). #151 changed
  the export only; #164, #165 and #166 changed no schema.
- **Next:** R0 goes on ("Order of work", step 6): the maintainer labels more pages,
  which gives the 14 verified corrections R9 needs ("R1 design"), now with the whole-line
  confirm. The next practice set is p470 (Volume I; key promoted and checked line by
  line, ready, 2026-12-22) with p560 (Volume II; labeled 2026-12-22 through *Open a page*,
  waiting on one open adjudication item before it can be promoted). Then the grown checks'
  files and `load-grown`, and G2, serving and the tile (being built). Then R2, invites. Step 3, the moves, is
  still not done.
- **Queued follow-ups:**
  - Audit items (`adjudicate.items`) revert through `plants.unplant`, as the export and a
    report's current option do, after the maintainer's R0 count ("Scored by edit
    distance"; maintainer, 2026-12-08). **Done** (#134): the R0 count found 0 of 11
    scored plants affected.
  - The contributor accuracy panel ("Accuracy panel", PR 2). **Done** (#136).
  - Remove `editable` from `GET /api/me`: the screen hasn't read it since #121. **Done**
    (#127): finished pages and whether each can be corrected are in
    `GET /api/progress` (`finished`) only.
  - `load-practice` can't remove a practice page. **Done** (#138): `remove-practice PAGE`
    takes out a page no one has tried, with its keys, and trains anyone in practice who
    has then passed every remaining page. A page with any attempt is refused: removing it
    would discard practice history or need a schema change, so the refusal stays
    (orchestrator, 2026-12-10). A practice line retired mid-attempt no longer holds the
    attempt open.
  - The corpus's public typo list (`corpus/typos.jsonl`), from the export's `typos.jsonl`.
    Owner: the `corpus/` build from the export ("Order of work", step 11).
  - Home's list of finished pages (`GET /api/progress`, `finished`) is unbounded.
    **Done** (#138): every page still correctable and the latest 50 others; home says how
    many earlier ones aren't listed.
  - The R1 confirm's measurement: time per line and catch rate on option lines saved after
    the confirm's deploy (2026-12-11 21:09 UTC) against before, once about 100 are saved;
    the "Both readings wrong" tile then splits at that time. Owner: the orchestrator.
  - R9's known-answer items from the maintainer's verified R0 corrections, designed once
    14 exist ("R1 design"). Owner: a labeler task after R0.
  - A possible cap on how far a check's wrong reading may be from its answer (a raw
    engine reading on a consensus gold line can be far off). Owner: a labeler task, if
    R2's checks show it matters.
  - `claims.py` logs a skipped plant at INFO, which uvicorn drops, so those lines likely
    never reach Cloud Run's logs. Owner: a labeler cleanup task.
- **Order of work:** steps 1, 2, 4 and 5 are done: Phase 9's gate and "After the gate"
  (#30, #41) and the Vol I season headings (#44), 2026-11-30; the region-keyed migration
  (#52, #75) and every line's volume and section (#63, `f75f27f`), 2026-12-03; the
  book-wide run (#90), 2026-12-04; the labeler, deployed 2026-12-05. Step 3, the moves,
  is not done; the labeler was started ahead of it (step 5). Step 6, R0, is under way.
  Step 11, the `corpus/` build from the export with p.641 merged in, was added
  2026-12-08 (maintainer).
- **The box fix is in** (#21, with its data in #22, 2026-11-19). This doc was rebased
  onto it and p497 re-checked (see Practice pages).
- **The fix reshapes line polygons,** so region ids, which hash the boundary polygon, will
  differ from ids hashed before it. That's harmless: the region migration hasn't run, and
  it hashes the polygons as they stand when it does.
- **Can run beside the layout review, if the maintainer wants:**
  - ~~create the empty private repo~~: done 2026-11-17 (`andylitalo/grabar-ocr-private`).
    No data moves before migration step 4b;
  - ~~draft the contributor agreement and privacy note~~: merged 2026-11-19 (PR #20,
    `docs/labeler/`);
  - ~~a throwaway "hello world" behind Firebase Hosting on `ocr.andylitalo.com`~~: done
    2026-11-21, see the infrastructure smoke test below. The project, domain, sign-in
    settings and budgets are in place for the real build.
- **Open, decided later:** the gold-agreement alert threshold
  (after pilot data); the design of a second audit cycle, if one is needed (fixed in
  Phase 11 before its random numbers are drawn); how a later review is set up, such as
  a machine draft from a better model: a new review with its own database and output
  folder, since `load` freezes the prefills (maintainer, 2026-12-05; not designed yet).
- **Audit numbers set:** the plant rate (4% on both strata), round shares and α were set
  at the book-wide run and recorded in Phase 11 (#93, "Fixed at the book-wide run").
- **Progressive review added 2026-11-25** (consensus and flagged lines, page packages,
  hidden audit lines, pass B by certainty; release bars and what is public added
  2026-11-26; bars on the book's total, stretch rounds for 0.1% and no bar before pass B
  decided 2026-11-30). Depends on Phase 11's trio (decided 2026-12-02: argon + Opus 5.5
  `v4-all` + GPT 6.2 Sol) and certainty score (planned in Phase 11, not built).

## Infrastructure smoke test (2026-11-20 → 21, passed)

A throwaway API (`/api/health`, `/api/echo`, `/api/me`, never committed) behind Firebase
Hosting, to find the cloud surprises before the real build. The project, billing link,
budget and domain are kept for the real build; the hello-world service is not.

**Set up, and kept for the real build:**

- **Project** `grabar-ocr` (number 46107812726), under the lectionary org, linked to
  "Armenian Lectionary Billing".
- **Budgets** on that billing account, each scoped to one project: "grabar-ocr monthly"
  ($50, alerts at 50/90/100%) and the existing "Free Tier Safeguard" ($1, now
  `armenian-lectionary` only; it had covered the whole account, so OCR spend would have
  set it off every month). Both email the billing admins and, through a Monitoring email
  channel, the maintainer's Gmail. The channel lives in `armenian-lectionary`, because
  Monitoring refused calls in the newly created project (`USER_PROJECT_DENIED`, although
  the caller was owner). It worked about an hour later, so probably the new project's
  permissions hadn't taken effect yet; the cause wasn't confirmed. Budgets can use a
  channel from any project.
- **Cloud Run** (test only, since deleted): service `labeler-hello`, deployed with
  `gcloud run deploy --source`.
- **Firebase** added in the console (2026-11-20). The CLI's `projects:addfirebase` failed
  with a bare 403 until the account accepted Firebase's terms there. Analytics off. Adding
  Firebase can't be undone and puts the project on the Blaze plan (same free allowances,
  same billing account). **Never delete the Firebase project:** that deletes the Cloud
  project with it. Clean up by deleting the Hosting site or the Cloud Run service.
- **Hosting** site `grabar-ocr` (`grabar-ocr.web.app`). During the test `/api/**` was
  rewritten to `labeler-hello`; afterwards it serves a static "not open yet" page.
- **Domain** `ocr.andylitalo.com`: Firebase's quick setup asked for one **CNAME**, `ocr` →
  `grabar-ocr.web.app`, in Squarespace DNS. The certificate was issued within minutes.
  Squarespace appends the domain to the host, so enter `ocr` (or `_acme-challenge.ocr`),
  never the full name: the first try published `….andylitalo.com.andylitalo.com`. HTTP
  redirects to HTTPS (301).

**Findings:**

- **No org-policy override.** The org lets IAM roles go only to Workspace accounts
  (`iam.allowedPolicyMemberDomains`), so `allUsers` can't be granted `run.invoker`.
  Firebase Hosting forwards `/api/**` as an ordinary anonymous request (there is no
  Hosting identity to grant invoker to), so the service must be public.
  `--no-invoker-iam-check` makes it public without any IAM grant, and the org rule stays
  in force: the service's IAM policy is empty. Contributors are Firebase Auth users, not
  IAM principals, and never need roles. The lectionary could switch the same way.
- **The `*.run.app` URL stays reachable,** bypassing Hosting. Ingress settings can't close
  it without also blocking Hosting, so the app's own token check guards every route.
- **Through the Hosting rewrite** (`grabar-ocr.web.app/api/echo`), the `Authorization`
  header arrives, and of the cookies `__session` and `other` only `__session` does, as
  expected. `X-Forwarded-Host` carries the public host. API responses come back
  `cache-control: private` with `x-cache: MISS`, so the CDN doesn't cache them; the real
  API should still set `Cache-Control` explicitly on every response.
- **Cold start ≈ 3.5 s** through `ocr.andylitalo.com` (a fresh instance, uptime 0.1 s);
  warm requests 0.16–0.17 s. For the hello-world image (python:3.12-slim + FastAPI); the
  real app, with a DB pool, will be slower to start. The maintainer chose min 0 anyway and
  will judge the wait in R0 (see Risks to test in R0).
- **Builds run as the default compute account.** New projects (since 2024) build as
  `<number>-compute@developer.gserviceaccount.com`, which needed
  `roles/cloudbuild.builds.builder` before `--source` deploys could read the uploaded
  source. The legacy Cloud Build account (`<number>@cloudbuild.gserviceaccount.com`) still
  holds that role but is used only if something selects it. **For the real build:** a
  dedicated build account with only the roles it needs (`--build-service-account`), and a
  dedicated runtime account for the service (Cloud SQL, its bucket, its secrets) instead of
  the compute default. Then remove the builder role from the compute account and the
  legacy account.
- **No Container Registry in the real build.** Enabling Cloud Build also turned on
  `containerregistry.googleapis.com` and added its service agent. Container Registry is
  retired; images go to Artifact Registry (`cloud-run-source-deploy`). Disable the API and
  confirm the agent's binding is gone, then check a `--source` deploy still works.
- **Sign-in with sign-up off works.** Authentication needed the Identity Platform upgrade
  (free for email and password at this scale; can't be undone) before "Enable create
  (sign-up)" could be unchecked; "Enable delete" is off too. A web app (`labeler-web`) is
  registered; its API key is public by design. Checked 2026-11-21:
  - a sign-up from outside, as a page would send it, is refused (`ADMIN_ONLY_OPERATION`);
    in the browser, `auth/admin-restricted-operation`;
  - an admin-created account (the invite path, via the Identity Toolkit admin API) signs
    in, from curl and from the browser at `ocr.andylitalo.com`;
  - the API verifies the ID token with `google.oauth2.id_token.verify_firebase_token`
    (audience `grabar-ocr`) and reads the uid and email; no token or a tampered one gets
    401.
- **Not adopted: App Check.** The console suggests it; on the web it means reCAPTCHA, which
  scores visitors with Google scripts and would need a line in the privacy note. With
  sign-up off and no SMS, the abuse it guards against mostly can't happen. It stays the
  first step if logs show sustained junk traffic (see Cloud).
- **CLI sign-ins expire.** Both `gcloud` and `firebase` needed a fresh login after about a
  day (the Workspace's session length), and fail non-interactively until then. Deploy
  scripts for the real build should expect it.
- **Cleanup:** the test account deleted; the hello-world service deleted; the hosting
  rewrite removed. Artifact Registry keeps the hello-world images (a few cents a month)
  until the real build's first deploy; delete them then.

## Considered and not chosen

So that later sessions don't reopen them:

- **Cloud Run domain mapping** (still Preview, certificates can stall) → Firebase Hosting.
- **A load balancer + Cloud Armor now** → later, only on the triggers under "Cloud".
- **Identity-Aware Proxy** (Google accounts only, needs a load balancer) and **building
  password handling in the app** → Firebase Auth.
- **Firestore** → Cloud SQL Postgres (the data is relational; SQL for exports and
  review).
- **One labeler per line**, and **packages of lines from across the book** → page claims,
  for context. A package of scattered lines hides audit lines and samples them more
  simply, but every line is a new page; page packages hide audit lines drawn from the same
  page, and the sample is valid once every page has been claimed.
- **A status per voting pattern** (e.g. two correctors agree, the third differs) → one
  certainty score per line: the cells would be too small to measure.
- **Accepting reports on lines outside the package** → a second person checks them.
- **Review mode for pass B** → blind pass B (about the same cost, independent).
- **The pick screen in pass B** (corrector readings shown) → no readings (maintainer,
  2026-12-02): if both passes see the same readings, they tend to pick the same wrong
  one, which makes their misses shared and the capture–recapture estimate too low.
- **D (pass B from a different prefill)** → deferred; raw engine output shares v4's
  agreed-line errors.
- **One pass + targeted second pass, with nothing checking the lines left out** → can't
  reach 99.9%: most remaining errors are on lines the engines agree on, which targeting
  misses. The progressive review (2026-11-25) targets too, but it checks the lines it
  leaves out with a random audit, routes risky agreed lines in anyway, and keeps
  auditing the group in rounds until its bound is low enough.
- **A strict miss cascade** (miss → redo the page → onboarding → suspension) → teaching
  on every miss, an extra pass for the page, and alerts to the maintainer. One miss is
  mostly chance at this plant rate, redoing your own page tests memory, and pass B
  protects the data.
- **An accuracy leaderboard** → private stats only.
- **Planted errors only from typed truth** → plants are scored by whether the planted
  change was undone, so they need no typed answer.
- **Retrying on extra practice pages** → the same pages with the plants moved, once;
  then the maintainer decides.
- **CC BY-NC-SA, CC BY-NC-ND** → CC BY-NC 4.0, with a grant to relicense within
  non-commercial terms.
- **Folding `,` to `՝`** → never: different marks.
- **One hyphen character for every dash** → two: the line-end word break `֊` and the
  punctuation dash `—`.
- **An `apps/` folder** → top-level `layout_app/` and `labeler_app/`, the labeler as a
  uv workspace member.
- **Keeping the answers in the public repo** → private repo at migration step 4b.
- **A public `contributors.json` mapping submission ids to names** → names in release
  notes only, unlinked to ids: the mapping would publish each credited person's lines,
  timings and effective accuracy, and git history can't forget a name.
- **A private GCS bucket or encrypted files for the answers** → a private GitHub repo
  (versioned, readable diffs, local scripts).
- **Recalibration pages** (a real page with ~3 extra plants after 25, 50, then every 100
  pages; "Contributors") → not built (maintainer, 2026-12-11; "R1 design"): at the 4%
  plant rate each person already gets about one plant per page, and recalibration would
  add only 3–12% more. Revisit if R2 shows drift that the plants miss.

## Practice pages

Both should have display lines and a drop cap, and no answers already in the public repo.
Decided 2026-12-07 (maintainer): p497 and p610, taken in that order.

- **Vol I: p497** (maintainer, 2026-11-17): 64 lines, 2 display lines (p497.001–002, by
  the 1.4× median-height rule in `dev/line_review/transcribe.py`), 1 drop cap (p497.003),
  no ceiling or test-set lines. Re-checked after the box fix (#21, #22) on 2026-11-19: the
  same counts and ids. The fix did reshape 41 of its boxes, so its line crops change.
- **Vol II: p610** (printed 606; maintainer, 2026-12-07): 72 lines (13 flagged), a
  section heading and month headings, 2 display lines by the 1.4× rule, 17 lines with
  tone codes, 4 with a commemoration list (`, — և`), and a day-heading capital
  (p610.003). Vol II's taregir pages have no true drop cap: of the 36 capitals there, all
  are day headings (`data/drop_caps/review-2026.jsonl`), so a day heading stands in.
  None of its lines is a ceiling, test-set or GPT-check line or is named in `docs/`,
  `reports/` or the tests. The others considered, with the same checks: p592 (70 lines,
  32 with tone codes, 23 flagged), p607 (72, 35, 19), p614 (68, 34, 21); p601 and p612
  have line ids named in `docs/` (p612.061 beside its text). Counts from the cycle-1 seed
  bundle's machine text.
- **The keys** (maintainer, 2026-12-07): typed blank by the maintainer in the local
  `/transcribe` (its `practice` set, `dev/line_review/practice.py`), into
  `grabar-ocr-private/transcriptions/practice/page_<N>.json`; then a Claude Code session
  on the Mac, allowed to read `transcriptions/practice/` and nothing else there, compares
  every key line with its crop and records a verdict per line in `verify_<N>.jsonl`
  (`grabar_shared.practice`). The maintainer settles each line not marked `agree` on the
  scan. About 136 lines for the two pages, typed blank: an estimate of 2–3 hours, not
  measured. A key keeps the intended letter where the print is poorly printed, and the
  maintainer records each such letter in `worn_<N>.jsonl` (`practice worn`; "Text
  rules", maintainer, 2026-12-08). `labeler.cli load-practice` loads a page only when
  every live line has a key typed blank and marked `agree` at the key's current text,
  every poorly printed letter recorded fits its key line, and no claim on the page is
  active.
  `practice check --hires` adds each line's crop cut from the page PDF at the scan's own
  resolution (the practice pages' scans are 600 DPI, 1-bit: twice the render's), for the
  faded letters the render blurs. Another book's keys are checked the same way, with
  `GRABAR_BOOK` naming it: `practice check` reads the book's v4 seed bundle by the
  labeler's own reader and shows the readers its header names (the Ճաշոց's: one corrector,
  `carbon`, and the two raw engines), and cuts the hires crops from the page PDFs under
  the book's data root (the Ճաշոց's are 600 DPI scans too).
- **Out of the queue and the bound** (maintainer, 2026-12-07): a practice page is never
  served for review, and its keyed lines leave the bound's groups: their final text is
  the key, so they add no wrong line, and since each line's *u* is drawn on its own, the
  audit stays a random sample of the lines that remain. `certainty.json` counts them under
  `practice`. The machine draft publishes their machine text, so there they stay in their
  groups. Adjudication raises no item on a keyed line.
- **Plants** (maintainer, 2026-12-15; 3 per attempt from 2026-12-07): 2 per page, not
  the rate, so 4 in a set of two, on distinct types where the page allows, the types the
  contributor's latest attempt didn't use first; each where every shown option and the
  key agree, so undoing it gives the key. Their count isn't told. They count for the set's
  pass (half of them caught) and in the admin page's totals; never in the plant-miss
  alert's window nor in *c*.
- **Sets** (maintainer, 2026-12-15): a contributor takes the pages in their order, two at
  a time, the first two they have never practised (a page saved on, ever), fewer when
  fewer are left. A set is judged once all its pages have ended, or at once when a page
  ends with a new error. A page is never practised twice by the same person, so the
  pages run out: p497 and p610 make one set, and promoted pages make the rest. The
  maintainer will promote 4 pages, giving 3 sets.
- **Promoted pages** (maintainer, 2026-12-15): a page reviewed in R0 becomes a practice
  page. `labeler.cli promote-practice N --transcriptions …` writes its key from each
  line's final text, as the export reads it (`--check` writes nothing); a gold line and a
  line marked other than done are left out of the key, and it refuses a page with an
  open adjudication item, an unanswered known-answer item, an active claim, or a line
  without final text. The key is then rechecked line by line on its crop (`practice
  check`, verdicts in `verify_<N>.jsonl`, and the maintainer's look) and loaded with
  `load-practice --add --rechecked NOTE`, which refuses a key no longer equal to the
  line's final text. The consequences, accepted: a promoted page leaves the review's
  groups and the bound as the typed pages do, its known-answer checks drop out with it,
  and home's count of pages done drops by one per page.
- **Lines left out of a key** (maintainer, 2026-12-15): with no Illegible, Bad crop or
  Unlisted on practice pages, a key line marked so is left out of the key by
  `load-practice`, as gold lines are, in the p497/p610 keys and in promoted pages alike.
  Such a line shows as machine text, outside the practice.

## Order of work

1. Phase 9's gate, then its "After the gate" steps, and the Vol I season headings marked
   (`docs/backlog/book_structure.md`). Done 2026-11-30.
2. The region-keyed migration (`docs/backlog/region_keyed_data.md`), including step 4b:
   the answers move to `grabar-ocr-private`. Then every line gets its volume and section
   (`book_structure.md`), which the page search uses.
3. The moves: `dev/line_review` → `layout_app/`; `labeling_ui/` retired.
4. The book-wide OCR run (Phase 11).
5. Build `labeler_app/`, then the seed, with the layout frozen. (The separate
   flagged-capital task is gone: capitals are reviewed with their line, "Flagged capitals
   go with the body text", 2026-12-04.)
   **Started 2026-12-03** (maintainer): `labeler_app/` is built now, ahead of steps 3
   and 4, against the region-keyed ceiling data with a local database; the seed from the
   book-wide outputs, the deploy, R0 and invites stay after step 4. Design approved
   2026-12-03, built as stacked PRs: A, the text rules in `grabar_shared/` (a stdlib-only
   uv workspace member); B, the server, schema and save-race tests (psycopg 3 and plain
   SQL, tested on a local Postgres); C, the labeling screen and the local seed from the
   ceiling data; D, packages, plants, the pick screen and flagged capitals. B is built
   (`labeler_app/`, see its README): sign-in (Firebase ID tokens through google-auth, or
   a local dev stub), claims, packages and saves, with the save race closed in the
   database (a save takes the region's and the claim's row locks in the transaction that
   writes it, and commits before the response). C is built: the labeling screen
   (`labeler_app/web/`) and the seed from the committed ceiling readings (103 pages,
   8,556 lines, every one prefilled), run locally end to end. Decided 2026-12-04
   (maintainer): the maintainer CLI (`labeler.cli`) and the seed builder; the seed
   bundle format `labeler-seed` v1 (`labeler.bundle`); slice 1 serves pages by their
   count of non-unanimous lines; sign-in in the browser is dev-only until the deploy
   brings Firebase. The seed and `load` refuse while answer files sit in the public tree,
   and the seed writes the seeding report: 8 ceiling prefills fail the check after
   folding (6 a mid-line `-`, one `*`, one Latin `o`). The screen keeps every unconfirmed
   save in the browser per contributor, retries on a network error, a 5xx or a 401, and
   keeps a refused save's text on its line until it is saved again. D is split into D1
   (packages, plants, the reveal, the gold gate, alerts, rate limits), D2 (the pick
   screen, the adjudication queue, reports on lines outside a package, flagged capitals)
   and E (the release export, with the capital reads and the per-stratum *c* added
   since: see the end of this step); decided 2026-12-04 (maintainer): groups from the frozen
   `signals-trio` (a labeled `--dev-groups` stand-in until the run is frozen); *u* drawn
   at `load` with `grabar_shared.audit.audit_u` and stored only in the database; round
   1's audit share 0.10 and `BLANK_RATE` 0.03, both in a `config` table with the plant
   rate 0.01 (0.04 since 2026-12-04, maintainer); plants of uniform type (kept, with
   no weights: maintainer, 2026-12-08, "Progressive review"); the reveal at
   `GET /api/claims/{id}/reveal`; the gold gate; alerts in a
   table and the log; `needs_review` stored per save, listed at `GET /api/admin/review`;
   rate limits of 10 saves a second (bursts of 30) and 1 claim a second; flagged
   capitals (D2) offer the readers' letters with none pre-selected. D1 is built
   (`labeler_app/`, see its README), with a contributor's way back to their finished
   pages until pass B. D2 is built (`labeler_app/`, see its README), as decided
   2026-12-04 (maintainer): the pick screen as pass A's review screen (the options, the
   highlight, plants in the shared part scored against the pick, the catch rate per
   stratum with `plant_rate_single` 0.04), capitals reviewed with their line, the seed
   bundle v3 with the raw engine readings, the adjudication queue (derived items,
   5-minute leases, changes on audit lines and reports), reports on lines outside a
   package, the admin queue, the catch-rate route, and the plant-miss and
   gold-disagreement alerts. Deferred to D3: gold picks (1–2 per page), admin blank
   typing, extra passes after a miss, contributor stats and known-answer traps.
   Step 4, the book-wide run, is done (2026-12-04, #90). Then E, which is the per-reader
   capital reads (Phase 11, drop-cap step 4, the `orig` read included; maintainer,
   2026-12-04) and the `capital` field ("Flagged capitals go with the body text"), the
   per-stratum *c* in the audit correction ("Audit: gold lines and plants"), and the
   release export. Its split into PRs comes with E's
   design. **E's design decided 2026-12-04** (maintainer): two stacked PRs.
   **E1 is built** (see its README and "Flagged capitals go with the body text"): the
   capital check (`dev/ocr_eval/capitals.py`, its file and `reports/phase11_capitals.md`;
   no engine re-run, `run_tesseract` and `run_paddle` unchanged), the `capital` field in
   the seed (a typed capital the draft gives is put into the other readings; one it
   doesn't give flags the line), `grabar_shared.capitals` and
   `grabar_shared.bound` (the bound with the lowest stratum's *c*<sub>L</sub>, point
   estimates per stratum), the stratum `none` for lines shown an empty box, and plants at
   4% on both strata. The bundle stays v3 (its header gains `capitals`). E2, the release
   export with the release lock and `certainty.json`, stacks on E1 and lands after
   Phase 11's audit numbers are recorded (`data/audit/review-2026-cycle1.json`).
   **E2 is built** (`labeler_app/src/labeler/export.py`, `labeler.cli export`; "Seed and
   export", maintainer, 2026-12-04): the public files per page, `certainty.json`, the
   private export, the credits list, the release lock, and each contributor's random
   public id and credit choice. No export of real data is committed yet: the machine
   draft's export is a data PR of its own. **Deployed** (#98, "Deploy"; setup fixes
   #100): the one-time setup and the first deploy are done, and the page images, the
   seed `load` and `load-gold` are in, 2026-12-05.
6. **R0:** the maintainer types the practice keys (p497, p610) and gold lines, labels
   real pages, and tries the practice flow with a test account. **Under way** since
   2026-12-05. Built for it, 2026-12-06 → 08: the practice pages and trust (P1a, #116),
   the practice screen and the admin page's trust control (P1b, #119), the tools to type
   and check the keys (#114, "Practice pages"), the admin page (#112, "Contributors") and
   its accuracy panel (#124, "Accuracy panel"); the screen and plant fixes from the first
   sessions are listed under "Where this stands". The practice schema is in the live
   database (`init-db`, 2026-12-07, after a backup). Done since:
   - the maintainer typed the practice keys in the local `/transcribe`; a Claude Code
     session verified each key line against its crop (allowed to read
     `transcriptions/practice/` and nothing else in the private repo; maintainer,
     2026-12-07), and the maintainer settled each line not marked `agree`, 2026-12-08;
   - `labeler.cli load-practice` (2 pages, 136 keys), 2026-12-08, and a trial of the
     practice flow with a test account;
   - the count of R0 plants that difflib stored as caught and edit distance calls a miss
     ("Scored by edit distance"): none of the 11 scored by 2026-12-09.

   Left: the maintainer labels real pages.
7. **R1:** the trusted queue. Design decided (maintainer, 2026-12-11; "R1 design", under
   "Releases"): recalibration dropped; three PRs, R1-1 trusted labelers, R1-2
   known-answer items, R1-3 the whole-line confirm. **Built and live** (#140, #141, #142,
   2026-12-11).
8. **R2:** invites.
9. The machine draft (text only) is published with its point estimate, through a
   draft-only export: the machine text only, exported as kind `draft`, locking no page
   (maintainer, 2026-12-04). **Moved ahead of R2 and done during R0** (maintainer,
   2026-12-15: the machine transcription should be readable while labelers correct it):
   `machine-draft-1`, exported to scratch, not committed (its per-page files feed nothing
   until a release), and published as one file for reading and for LLM agents,
   `corpus/book.grabar.draft.md` (`python -m pipeline.draft_book EXPORT OUT`), with the
   stage-0 point estimates in its intro and the export's `certainty.json` beside it as
   `corpus/book.grabar.draft.certainty.json`; p.641 waits for step 11. Showing labelers the
   text with the latest corrections is a separate feature, planned in a session the
   maintainer starts. The reason for the draft-only mode: a finished page stays editable
   by its reviewer until pass B or a release of human-corrected text ("A finished page",
   under "Claims"). E2 as built marks an export `release` once any page has human text,
   so the draft-only mode is a small labeler PR, built before this step (#101,
   `labeler.cli export OUT --private DIR --draft NAME`).
10. Pass A over the flagged lines with the round-1 audit lines, worst pages first → E and
    F → the first consensus bound once every page with a package has been claimed.
11. Build `corpus/` from the release export, with p.641 merged from
    `data/paschal_table/page_641.jsonl`: the two together cover every verified line
    exactly once (14,127 + 582 = 14,709 lines on 184 pages), and p.641's lines carry their
    `source` and no certainty status (maintainer, 2026-12-08; Phase 9, "The Great Paschal
    table (p.641)"). The Draft gate needs it. Not built yet.
12. Pass B by certainty, then the flagged audit's rounds.
13. Further consensus audit rounds, until the 0.1% bar or contributors run out, with a
    release at each bar passed (after pass B, the next round is the one projected to lower
    the book's bound most per line checked; the flagged stretch rounds come last).
14. If 0.1% is still short after every planned look and contributors remain: a second
    audit cycle over the corrected text (Phase 11, "Beyond the planned looks"). Its
    design is recorded in Phase 11 before its random numbers are drawn.

## Risks to test in R0

- **Operational setup.** The Firebase Hosting custom domain and certificate; the
  public Cloud Run service without an org-policy override; Cloud SQL's smallest tier (it
  has no SLA) and the connection from Cloud Run; alert emails arriving; invite emails
  landing in spam. Most of this was tried in the infrastructure smoke test.
- **The cold start with min 0.** How long the real app takes to start, and whether waiting
  for it on the first page load or save of a session is irritating, with the uptime check
  running (see Cloud). If it is, set min 1.
- **The fold table over the full book's prefill.** The seeding report should be short.
- **The labeling flow.** Context-view zoom and pan on a full page image; two browsers
  claiming the same page at once; optimistic submit while offline, then on
  reconnecting.
- **Plant realism.** The catch rate on plants against the catch rate on real errors in
  gold lines, and against the find rate on blank-typed audit lines.
- **The readings strip in pass A** ("The labeling screen", decided later). On ceiling
  lines with plants in the part the readings share, the catch rate with the strip
  against without it, and the time per line. Adopt it only if the catch rate outside the
  highlight doesn't drop; then decide how audit lines stay hidden.
- **Both readings wrong on the pick screen** ("The labeling screen", the pick screen).
  On known-answer lines whose readings share a planted error, how often the decider types
  the line instead of picking. If it is low, picks need a whole-line confirm, and the
  time per line with and without it is measured.

## Gate

- **Draft:** every `flagged` line has a human status (`invalid` lines resolved); every
  page has been claimed, so the audit covers the book; E and F have run and their queue is
  empty; the published estimate is recorded here with the consensus group's 95% bound;
  the export is committed and `corpus/` is built from it, with p.641 merged in ("Order of
  work", step 11).
- **Final:** the 0.1% release bar is passed (the book's 95% bound, consensus plus
  flagged, Phase 11), or contributors have run out and the last bar passed (1% or 0.5%)
  and bound are recorded here. Each line's group and certainty score are published.

## Out of scope

The review design beyond the trusted-labeler queue; a load balancer and Cloud Armor; D;
mobile and tablet layouts; a custom email sender; admin tools beyond the admin page and
its accuracy panel (#112, #124): accounts, settings and loads stay with `labeler.cli` and
the cloud consoles (the maintainer is the only admin); translation; a second book (the
Ճաշոց), designed in `docs/backlog/second_book.md`.
