# labeler_app — the hosted labeler

Contributors correct the book-wide OCR at `ocr.andylitalo.com`
(`docs/phase_12_hosted_labeler.md`). This folder is a uv workspace member with its own
dependencies (FastAPI, psycopg 3, google-auth), so the container carries none of the
repo's PDF, OpenCV or LLM packages. The text rules come from `grabar_shared/`.

```
src/labeler/
  app.py       the API (create_app); every route but health and text-rules checks the caller
  auth.py      Firebase ID tokens (google-auth's verify_firebase_token), or a local dev stub
  claims.py    claims, packages, saves, Can't Finish, retiring a region: the save race;
               the reveal, my finished pages, alerts, the admin queue
  readings.py  what a package line shows: its options, and where each differs
  adjudicate.py  the adjudication queue (derived items, leases, decisions), reports,
               the catch rate
  admin.py     the admin page's numbers: per contributor, alerts, plant history, the
               catch rate pooled, both readings wrong (never a gold answer); the role
               control (trusted labelers)
  accuracy.py  the accuracy panel on home: the export's estimate now, the kinds of line,
               the team's lines to each release bar (aggregates only)
  snapshot.py  the working snapshot admins download: the export's final text now, read
               only, as text or JSON lines (with each line's status)
  plants.py    plants: their types, drawing one in the shared part, whether a save
               undid it
  export.py    the release export: public corrections, certainty.json, the private
               export, the credits list, the release lock; the machine draft
  limits.py    per-contributor rate limits (token buckets)
  bundle.py    the seed bundle's format (labeler-seed v3, the Տօնացոյց's; v4 names its
               book)
  schema.sql   the database (plain SQL, idempotent); pages keyed by (book, page), region
               and line ids by grabar_shared.ids (docs/backlog/second_book.md, step 1)
  db.py        the connection pool and the schema
  config.py    settings from the environment
  images.py    signed URLs (V4, signed through IAM signBlob) for the page images in the bucket
  agreement.py the contributor agreement: the texts rendered with the contact address, the
               gate on work routes, each acceptance recorded
  practice.py  practice pages and trust: the gate on real work, sets and attempts,
               feedback with new errors, the practice plants, passing, a failed set and
               the block, "the key looks wrong" and its ruling; the admin's report
  typos.py     typo marks: made from a save, anchored by word, carried to the final
               text; the public and private typo lists
  typo_review.py  the maintainer's typo queue and verdicts
  grown.py     grown checks: the lines whose admin's save matched no reading shown,
               written to the private transcriptions and loaded once verified (G1), and
               served on the pick screen beside the known-answer items (G2)
  cli.py       dev-db, init-db, load (a seed bundle), load-gold, load-practice,
               promote-practice, grow-checks, load-grown, withdraw-grown,
               practice-dispute,
               remove-practice, add-contributor, trust, requeue-provisional, export
  requeue.py   requeue-provisional: the pages a failed provisional check lists, sent back
seed/build.py  the seed bundle, built in the root env from the layout and the readings
web/           the labeling screen (plain JS), the admin page (admin.html); auth.js:
               Firebase sign-in, or the dev stub; marks.js: the changed-span marks both
               pages share; lines.js: a line cut from its page image, both pages;
               limits.js: the text caps, as the server's
deploy/        the container (Dockerfile), deploy.py, the alert and image-cleanup policies
firebase.json  Firebase Hosting: web/, and /api/** rewritten to Cloud Run
tests/         API and save-race tests on a real Postgres; the deploy's commands
```

The server reads and writes only its database and never imports `dev/`: the seed
(`labeler_app/seed/build.py`, which does import `dev/line_review/layout.py`) reads the
layout and the readings in the root env, and `labeler.cli load` puts them in the
database. The bundle format is `labeler.bundle`.

## The API

**The agreement gate** (`agreement.py`; maintainer, 2026-12-15). Every route below that
checks who is asking also refuses a contributor who hasn't accepted the current
contributor agreement: 403 with `{"detail": …, "code": "agreement-required"}`, which the
screen acts on. Not refused: `/api/health`, `/api/text-rules`, `/api/me`,
`/api/agreement` and every `/api/admin/` route but the admin's report (which records
work), so an admin always reaches the admin page (the labeling screen asks admins to
accept too). The version is the agreement's own
`**Version N · date**` line: committing a new version asks everyone again.

**One book at a time** (`docs/backlog/second_book.md`, step 3; `claims.py`, "the book"): a
contributor works on their chosen book (`contributor.book`, chosen with `POST /api/me/book`;
none chosen: the Տօնացոյց while it is loaded). The books offered are those with a page
loaded. A request naming a page names its book (`book`), else it means my chosen one; the
queue, the page search, home's book tile, the pick screen's items and known-answer checks
are the chosen book's. The admin routes and both accuracy panels read the book named
(`?book=`), else the admin's chosen one; a book not loaded is a 404. A screen that names no
book (the Տօնացոյց alone) works as it did.

| route | what |
|---|---|
| `GET /api/health` | the database answers |
| `GET /api/text-rules` | `CHAR_MAP` and the allowlist, for the browser; the server's fold is authoritative |
| `GET /api/me` | name, role, `book` (my chosen book) and `books` (`[{id, title, parts?}]`, the books served to me: those with pages loaded whose registry status is `live`, and for an admin `loaded` too, never one the registry doesn't name (`claims.served_books`; `docs/backlog/book_catalogue.md`, decision 5 and BA-11). A book that leaves those hands out no new page or practice set, but the page I hold stays mine until its lease runs out, unrenewed: I can still save and finish it, and `POST /api/claims` with no page, or with its page and book, goes on with it. My open practice page on it pauses once I choose, or start practice on, another book (`claims.pause_unserved_practice`): its attempt is `paused`, kept as it was (its lines, plants and saves; the same try, counted only once it ends), its set stays open, and it takes no save (409) and no flag, and holds up nothing; at most one per book. A practice start counts as choosing its book: it becomes my chosen one. When the book is served again and I choose it, its `practice` shows the page `active` with `paused` true, and `POST /api/practice` picks it up; a trust change, a ruling that reopens an older set (which stops the newer set's pages), or its own set's verdict stops it, as each stops an open page; home's *Working on* line and the catalogue, for two or more; `title` the registry's, as printed; `parts`, `[[first, last, name]]` PDF pages, for a book with two paginations, the Ճաշոց's, whose printed number the screen names with its part: the registry's `parts`), `trust` (on my chosen book), `practice` (for a contributor in practice there: `{book, state: todo\|active\|pending\|waiting\|blocked\|passed\|none, attempt, paused, next, set: {id, n}\|null, pages: [{page, page_number, done}], failed_sets, max_sets, set_pages, short, plants, last: {n, state, new_errors, plants, caught, pages}\|null}`: `pages` the open set's, or the next set's; `short` a one-page set; `last` the latest set judged; `paused`, the open page paused while the book wasn't served, which a start picks up; else null), `paused_practice` (my practice pages kept on other books, home's line for each: `[{book, title, parts?, page, page_number, served}]`, those `paused`, and one still open on a book no longer served to me, which pauses at my next choice or start; `served`, whether the book is served to me again, so that choosing it offers the page's pick-up button on its practice card (choosing alone resumes nothing); `title` the book's id for one the registry no longer names), `verification` (provisional there: `{book}`, a check under way after a one-page set, without its counts, which the admin report has; else null), my active claim, a notice if my lapsed page was taken over, and `agreement` `{version, date, accepted, agreed_at, agreed, credit}` (the current agreement's version, the latest I accepted and when, whether that is the current one, my credit choice). Answers before the agreement is accepted. My finished pages, and which I can still correct, are in `GET /api/progress` (`finished`) |
| `POST /api/me/book` `{book}` | choose the book I work on (`claims.choose`): 404 for a book not served to me (not loaded, or its registry status not `live`, nor `loaded` for an admin), 409 while I hold a page of another, or have a practice page of another open; returns `{book, books}` |
| `GET /api/books` | the book catalogue (`bookshelf.shelf`; `docs/backlog/book_catalogue.md`, BA-6): `book` (my chosen one) and `books`, each with the registry's `title`, `title_en`, `description`, `edition` `{place, year, press}`, `language`, `script`, `pages`, `parts` and `keywords`, its pages `loaded`, its `progress` (`claims.book_progress`: `{pages_done, pages, total}`, as home's tile; null with no page loaded), my `trust` on it and whether it is `served` to me. Contributors get the books served to them; admins get every book in the registry, each with its `status`, and `unregistered`: `[{id, loaded}]`, the books with pages the registry doesn't name (BA-11) |
| `GET /api/agreement` | the contributor agreement and privacy note (`docs/labeler/`, as committed) as HTML, `agreement_html` and `privacy_html`, with `{contact_email}` filled in from `LABELER_CONTACT_EMAIL`; `GET /api/me`'s `agreement` fields, and `credit_name` (my name as the credits list would show it). Signed in, agreement or not (`agreement.py`; maintainer, 2026-12-15) |
| `POST /api/agreement` `{version, credit}` | I accept the agreement's version the screen showed, with my credit choice (`contributor.credit`): a row of `agreement_acceptance` and one log line `{agreement, contributor, first_name}`. Again later, it keeps the first time and only sets the credit choice. 409 if `version` isn't the current one (the text changed: reload). Returns `GET /api/me`'s `agreement` |
| `GET /api/progress` | home's dashboard, read-only: `mine {pages_done, lines_saved}` (my done claims, the distinct lines I saved), `current {page, page_number, saved, lines}` (my page in progress: its package lines saved, of all) or null, `book {pages_done, pages, total}` (pages whose pass A is done, and for anyone but an admin those with a check of theirs on it, which look done to them, of the pages with a package, of every loaded page), and `decide` (trusted and admins: `{count, checks: {found, of}}`, how many items I may decide, not leased to someone else, real items only, with no line named, so nothing marks a check (orchestrator, 2026-12-11); and the known-answer items I answered with the plants I undid among them; null for others), and `finished` (`[{id, book, page, page_number, ended_at, editable}]`: my done claims, the latest first (`ended_at` when I finished it, ISO 8601): every one still `editable` and the latest 50 others, of the `mine.pages_done` there are; `editable` until pass B claims the page or a release locks it). Never a line's kind, plants, gold, *u* or the readings. Its own route rather than part of `/api/me` (maintainer, 2026-12-06) |
| `GET /api/pages?q=&book=` | the book's pages (default: my chosen book), each with its `book`, by PDF page, printed number or section title, each with its `state` (`free`, `claimed`, `done`, `practice`, or `closed`: free, but a claim of it by me would be refused, its gold not typed, no line to check this round or requeued from me; to an admin, with `why`, its reasons, `claims.CLOSED_WHY`, a check of theirs on it among them; a page with a check of mine on it is `done` to anyone but an admin, as while its pass A was done, which it always is when the check is drawn, so a requeue that frees it never shows it apart: `claims.search_pages`), at most 50; home's Open a page (admins) |
| `POST /api/claims` `{page?, book?}` | claim that page of `book` (default: my chosen book), or the next free one of my chosen book (never a page with a known-answer item drawn for me, `claims.CHECKED_PAGE`); returns the package. A chosen `page` is refused (409, with the reason) unless my page search shows it `free` (`claims.page_state`, `claims.refusal`): a practice page, being labeled or done, a check of mine on it (refused as "page N is done", as while its pass A was done, so a check is never told apart), requeued from me (`requeue-provisional`), its gold lines not ready ("isn't ready yet"), or no lines to check; an admin is told every reason, a check included ("page N isn't open to you: …", `claims.CLOSED_WHY`); any worker may send one, but only admins get the control (home's Open a page) |
| `GET /api/claims/current` | my active claim |
| `GET /api/claims/{id}` | the package: page, lines in reading order, each package line's options `[{key, text, marks}]`, my saves (each with its `typos`) |
| `PUT /api/claims/{id}/lines/{p520}/{geom}` | save a line: an option picked `{client_id, key, seconds}` or typed `{client_id, text, status, seconds}`, either with `typos` (at most 8 typos in the print, `[{word, printed, intended}]`: words `word`.. from 0, as the box has them, and what was meant; `labeler.typos`): 200 (the save, its `typos` read back `[{word, count, printed, intended}]`), 409 (reload), 422 (unlisted character, an unknown key, a typo that doesn't fit the line or on a line not saved as done), 429 (rate limit) |
| `POST /api/claims/{id}/reports` `{region, text}` | report a correction on a line of the page outside the package: it goes to adjudication. Not offered by the screen (maintainer, 2026-12-06) |
| `GET /api/claims/{id}/reveal` | once the page is done (any done claim of mine, a closed page too): lines, time, and each plant found or slipped by, with the change and a note, where its line is (`place {n, of}` among the page's live lines, `bbox`, `boundary`), and `typo_marked` (it slipped by on a word I marked as a typo in the print); 409 before |
| `GET /api/pick/next?queue=adjudication` | trusted labelers `trained` on my chosen book, and admins (`practice.gate_decide`; a provisional one is refused): the next item, leased to me for 5 minutes (`{item: null}` if none); its `id` is the lease's random token (32 hex digits), so neither it nor its order tells a known-answer item from a real one; each option `{key, text, marks, typos}`, `typos` the change's typo marks that hold on its text `[{at, end, printed, intended}]` (code points of `text`; `adjudicate._typos`) |
| `GET /api/pick/checks` | my answered known-answer items, newest first (`known.checks`; R1 design), each as the reveal shows a plant (`claims.plant_view` without `line_id`: `found`, `status` `done`, `shown`, `original`, `pos`, `planted`, `was`, `note`) with `at`; no line image. No line is named, since that would mark it as gold. `shown` is the reading picked, or the one a typed line is closest to, and `original` is it with the plant undone, which may be the gold answer: nothing says whether it is, and the decider saw both readings |
| `GET /api/pick/{id}/image` | the item's page image, to its lease holder (as the claim's image route); `id` the item's token |
| `POST /api/pick/{id}` `{client_id, key\|text, seconds}` | decide the item: 409 once the lease ran out or it is decided |
| `GET /api/admin/queue` | admins: lines whose latest save needs the maintainer (a pativ, bad crop, unlisted character) |
| `GET /api/admin/typos` | admins: the typo queue (`typo_review.queue`): each place of a line's final text (as the export computes it) marked as a typo or judged, `{region, line_id, page, page_number, bbox, boundary, text, status, word, count, printed, at, end, intended [{text, marks [{by, pass, at}]}], verdict, waiting}`, unjudged first; `waiting`: the line has a change awaiting a decision. Only each done claim's latest save on a line adds marks (a page in progress waits; a released or lapsed claim adds none). Never a gold answer, nor whether a line is gold |
| `GET /api/admin/typos/lines/{line_id}` | admins: a live line for a verdict on a place nobody marked, or for Correct a line (`typo_review.line`; `line_id` as typed, `claims.line_as_typed`: an unprefixed id names a line of my chosen book, `p653.088` the Ճաշոց's `ch:p653.088` while I work on it; a prefixed id stands as it is): `{region, line_id, page, page_number, bbox, boundary, text, status, waiting, places}`, `places` its rows of the queue; 404 for no live line |
| `POST /api/admin/lines/{line_id}/reports` `{text}` | admins, past the agreement: report a correction of a line, with no claim (`adjudicate.admin_report`): the live line `line_id` (as typed, as above) on any page, reviewed or not (maintainer, 2026-12-25). It goes to adjudication as a report (recorded under the page's latest done pass-A claim, or none on a page not reviewed yet; a later audit change on the line offers the decided text too, as `decided`, `adjudicate.items`), which the admin who filed it may decide themselves, also on a page they reviewed (maintainer, 2026-12-21): a report is a fix, never an audit find. Once decided, the line's final text is the decision's. Returns `{line_id, id, region, text, at}` (`text` stored folded). 404 for no live line; 409 for a line on a practice page (a keyed line's final text is its key; a line left out of the key, gold or marked invalid, too) or the same correction already open; 422 for the line's current text, an empty text, a character outside the allowlist, or over 400 characters. Shares the saves' rate limit |
| `POST /api/admin/lines/{line_id}/not-text` | admins, past the agreement: **Not text** (`claims.not_text`; maintainer, 2026-12-25): the live line `line_id` (as typed, as above) holds no text, such as an ornament or a second box over a line that has its own, so it leaves the layout, retired with no successor (`claims.retire_region`): packages and the audit draw read live lines only, the export keeps it with `successor` null and no `final`, and `check_loaded` counts it as `not_text`. Returns `{line_id, region, retired_at}`. 404 for no live line; 409 for a line of a practice page (its key is its final text), a gold line (its answer is typed text), a page someone is labeling (their package would keep the line: mark it once the page is done), a line with an open adjudication item (decide it first), or a grown check's answer not withdrawn (verified text). Shares the saves' rate limit |
| `GET /api/admin/pages/{page}/image` | admins: the page image, as the claim's image route sends it, for the line images on the admin page; 404 for no page |
| `POST /api/admin/typos` `{line_id, text, word, printed, intended, verdict, class?, note?}` | admins (`note`: public note, published in `typos.jsonl`): a verdict on words `word`.. of the line's final text `text` (`typo_review.judge`), marked or not: `typo` (with `class` `consequential` or `inconsequential`: the public list), `not-typo`, or `misread` (the print has the intended reading: a decision corrects the line, a fix, never an audit find; on a reviewed line only, the maintainer's own pages included). 409 when the line changed, is marked illegible, bad crop or unlisted, or waits for a decision; 422 for a verdict, class or typo that doesn't fit, or a correction that leaves the line empty |
| `GET /api/admin/catch-rate?alpha=` | admins: *c* per stratum with its one-sided Clopper–Pearson lower limit at `alpha` (required) |
| `POST /api/admin/contributors/{id}/trust?book=` `{trust, note?}` | admins: set a contributor's trust on `book` (default: my chosen book), `practice`, `trained` or `paused` (`practice.set_trust`): recorded in `trust_change` with the book; leaving real work releases their active claim of the book (not counted as a Can't Finish) and lets go any pick item of it they hold; any change stops an open practice page and set of the book; 422 for another value (`provisional` too: only a one-page set makes it). Returns `{contributor, book, trust, trust_at}` |
| `POST /api/admin/contributors/{id}/role` `{role, note}` | admins: make a contributor a trusted labeler (`trusted`) or set them back (`contributor`), with a required note (`admin.set_role`; R1, maintainer 2026-12-11): recorded in `role_change` and logged as one JSON line `{role_change, contributor, role, admin}` (ids only, never the note); set back, an item they hold on the pick screen is let go at once. Returns `{contributor, role}`. 422 for an empty note or another role (`admin` included), 409 on an admin's row (admins are set by `add-contributor`), 404 for no contributor |
| `GET /api/admin/contributors/{id}/practice?book=` | admins, of `book` (default: my chosen book; `book`, `book_title`): their trust, its changes, `claim` (their active claim of the book `{id, page, page_number}`, which a change away from real work releases, or null), `verification` (as `/api/me`'s), their practice `sets` (`{id, n, pages, state, verdict, short, started_at, ended_at}`), every practice attempt (with its `set`) with each line's key, first save, whether it matched, its `new_errors`, whether it was flagged and the ruling, and its plants; their flagged keys (`disputes`); and their `role` with its changes, `role_changes [{role, admin, note, at}]`, oldest first |
| `POST /api/practice` | a contributor in `practice`: my open practice page (a paused one picked up, as it was), else the next page of my open set, else the first of a new set (403 when blocked or not in practice, 404 with no practice pages loaded or none left I haven't practised, 409 while my set waits for a ruling); returns its package: every keyed line of the page, with its options, and its `set {id, n, pages}`. An open page whose every remaining line has a first save (its last unsaved line retired by a bad-crop fix) ends here, and its package comes back with the attempt `ended` |
| `GET /api/practice/{id}` | my practice page's package; each saved line carries its latest save with its feedback |
| `PUT /api/practice/{id}/lines/{p530}/{geom}` | save a practice line as a claim's line is saved (an option `key`, or `text`), always `done` (another `status` is 422: practice pages have no Illegible, Bad crop or Unlisted, nor a reading with a character outside the allowlist picked); answers with `judged` (the line's first save, the one judged) and `feedback {correct, first_correct, key, diffs, new_errors, plant, dispute, can_dispute}` (`diffs`: every place the save differs from the key, `[{saved: [start, end], key: [start, end], words: [first, last], new, worn}]`, an empty span a gap on that side; `practice.differences`; `new` whether it is a new error, `practice.marked`; `worn` is `{intended, looks_like}` where the save has the look-alike at one of the key's poorly printed letters, else null: `practice.worn`; `dispute` `{ruling}` once flagged; `can_dispute` whether "the key looks wrong" can still be sent): the key shows only here, after the save, and in `GET /api/practice/{id}`, which returns it for every line already saved; 409 once the page has ended, while it is paused (BA-11: picked up from its book's practice card), or for a line a bad-crop fix has retired ("replaced: reload") |
| `POST /api/practice/{id}/lines/{p530}/{geom}/dispute` | the key looks wrong: flag a line whose first save differs from the key, while its set is my latest and not passed (`practice.dispute`; 422 for a line right on its first save, 409 once a newer set began); alerts the maintainer (`practice key disputed`), judges the set again, and answers with the line's latest save and feedback; again, the same answer |
| `GET /api/practice/{id}/result` | once the page has ended: lines right on their first save, its `new_errors`, time, its plants, its `set {id, n, state, pages, new_errors, plants, caught, needed}` (`needed`: plants to catch for half the set's), and my trust and practice state now |
| `GET /api/practice/{id}/image` | the practice page's image, as the claim's image route |
| `GET /api/admin/stats?alpha=` | admins: the admin page's numbers (`admin.py`), with the book's `parts` when it has two paginations (as `/api/me`'s `books`): the catch rate (`catch-rate`'s strata, plus both pooled with its own lower limit, and `c_lower_min`, the lowest stratum's limit every bound uses) at `alpha`, by default the audit plan's α per look from `config` (`alpha_from` `plan`; 422 without one); each contributor's trust (and when it was set), done pages, pages requeued (`requeued`: `requeue-provisional`; the admin page shows them beside the done pages), Can't Finish count, lines saved, time (every save's seconds), plants of every source (practice plants and known-answer items included) scored, caught, missed and not checked with ĉ, the plant-miss alert's window (`recent {window, plants, misses, alert_at}`: real work only, no practice plants), gold `{lines, agree}` (the latest done save of each gold line per claim against the answer, as the alert compares), `decisions` (their decisions on the adjudication queue, `audit:` and `report:` items; a typo verdict's correction is not one), `checks {found, of}` (their known-answer items answered, and the plants undone among them), and alert count; `both_wrong` (`admin.both_wrong`; R1 design, Part 2(a)): pass A's plants on lines shown with several options, among those the catch rate counts (`adjudicate.counted_plants`), checked, and the known-answer items answered, `plants`, `undone`, `kept`, `typed_first` and `picked_first` (how the first done save of an undone plant's line was made; a known-answer item is undone only typed), `kept_pages` of `pages` (done pass-A pages), `known {plants, undone}` (the known-answer items among them), `single {plants, undone}` (one-option lines, outside the rule), and the rule's one-sided 95% Clopper–Pearson `lower` and `upper` with its `reading`: `needed` (upper below 0.90), `not needed` (lower at least 0.75) or `collect more` (`admin.confirm_reading`); `grown` (`admin.grown`; R1 design, Part 3): real errors on the pick screen, the grown checks answered, `answered` (*n*, leaving out answers withdrawn as `wrong`, counted in `left_out`), `matched` (*k*), the distinct `lines`, *k*'s one-sided 95% Clopper–Pearson `upper` limit (`alpha`), `planted {deciders, checks, undone, c}` (the known-answer items answered and checked by the deciders with a grown check answered, each from when their first was drawn), `pass_a_c` (pass A's pooled ĉ), the `reading`, `collect more` while `answered` is below `target` (14), then `plants easier` (`upper` below `planted.c`) or `not shown`, and `items`, every answer newest first `{at, contributor, first_name, line_id, page, page_number, picked, save, answer, matched, distance, nearest, seconds, withdrawn}`: a grown answer is shown here, as a check's answer is to admins; no bound reads it; every alert newest first, with the person, the printed page and the line id when it names a region; every scored plant newest first, as the reveal shows it (`claims.plant_view`, and `typo_marked`) with who, where, type, stratum, source and pass; a practice plant has `source` `practice` and its `attempt`, and no claim, pass or stratum; a known-answer item has `source` `known`, status `done`, and no claim, attempt, pass or stratum. Plant answers are shown; a gold answer is never shown as one, but a known-answer item's row shows the reading it was scored against with the plant undone, which may be the gold answer: admins can see checks' answers that way (orchestrator, 2026-12-11; revisit if a second admin is added) |
| `GET /api/admin/accuracy` | admins: the accuracy panel on home (`accuracy.py`; maintainer, 2026-12-08): `as_of`, `lines`, `plan {path, sha256, stage0}`, `certainty` (`export.certainty` on the database as it stands: what `certainty.json` would hold now), `machine {lines, point}` (the machine draft's book estimate: the machine text before review at the stage-0 rates, as its `certainty.json` has it), `categories [{key, group, lines}]` (every live line in one kind: `consensus_machine`, `flagged_machine`, `consensus_audited`, `flagged_reviewed`, `settled`, `waiting`, `practice`), `missing` (why a number isn't there yet, in counts) and `projection {inputs, checked, active, bars [{bar, at_step, lines}]}` (the team's lines to each release bar, `grabar_shared.projection.project_from`). For a book whose release bar counts letters (the Ճաշոց's), `certainty` is the letters estimate (`accuracy.counted`: its groups, book and catch rate) with `counted_on: "letters"` and the exact text's `exact {groups, book, catch_rate}`, `machine` has `exact {point}`, the projection's fallback is the plan's letters-only stage 0 (none: no `bars`, and `missing` says why), and its plants to come are the plant rate × each stratum's share of letter-changing plants, `inputs.letters_share` (`letters_share_from`: `plants` once a stratum has 30, else `bundle`, `plants.LETTER_SHARE`); a book without one has none of these keys. `/api/admin/stats` counts every plant either way. Aggregates only: nothing per line or per contributor. Reused for `accuracy_ttl` seconds (60); read from its own read-only snapshot. Reads the audit plan from `LABELER_AUDIT_PLANS` (in a checkout, `data/audit/`) |
| `GET /api/accuracy` | trained contributors and admins: the slim accuracy panel on home (`accuracy.team_view`; Phase 12, "Accuracy panel", PR 2): `as_of`, `lines`, `slices {machine, reviewed, practice}` (the book's lines in three kinds, from the admin panel's numbers), and, held from one look to the next in `config` (`team_view_look`, `accuracy.held`: written by the first contributor request at the latest look, from the admin panel's numbers it sees; the admin route never writes it; the same on every instance), `estimate {basis, point, bound, look}`, `catch_rate {plants, caught}` (the look's, pooled over the strata) and `bars [{bar, lines}]` (the team's lines to each release bar, rounded up to 100). Before the first look: the machine draft's rough estimate, `basis: "rough"`, with no bound, and no catch rate or bars. For a book whose release bar counts letters, `estimate` is counted on letters, with `counted_on: "letters"` and the exact text's `exact {point, bound}`. Aggregates only: no contributor is named or counted |
| `GET /api/admin/snapshot?format=txt\|jsonl` | admins: the working snapshot (`snapshot.py`; Phase 12, "Download a snapshot"; maintainer, 2026-12-15), a download (`Content-Disposition: attachment`, `grabar-ocr-snapshot-<UTC date>.<format>`): every live line's final text as the export reads it (`export.read_state`, `export.finals_of`: missed plants reverted, an audit change waiting for its decision kept back), the practice pages with their keys. `txt`: a header ("Working snapshot as of <UTC time>, not a release, not certified.", and the code: the checkout's commit, else the Cloud Run revision), then each page in printed order under `== Page <N> (printed <n>) ==`, its lines in reading order, one per row. `jsonl`: a header `{format: "grabar-ocr snapshot", version: 1, note, as_of, code}`, then `{page, line_id, text, status}` per line in reading order. One REPEATABLE READ, READ ONLY transaction: no release, no lock, never in a save's way. Reused for 60 s per instance (`snapshot_ttl`, beside `accuracy_ttl`); 422 for another format, after the admin check. Contributors have no snapshot route for now (maintainer, 2026-12-15): their file would point to the plants and give away the known-answer checks' answers |
| `POST /api/claims/{id}/release` | Can't Finish |
| `GET /api/claims/{id}/image` | the page image: in the cloud `{url, expires}`, a V4 signed URL for its object in `LABELER_IMAGES_BUCKET`, the same for half an hour and valid an hour from then (`images.py`); locally the file from `LABELER_IMAGES_DIR` |

Every `/api/` response is `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
Saves are limited to 10 a second per contributor (bursts of 30) and claims to 1 a second
(bursts of 3), per instance: 429. Reports and the pick routes share the saves' limit.
A line's text (a save, a practice save, a decision, a report) is at most 400 characters
and a trust note at most 2,000 (`app.LINE_MAX`, `NOTE_MAX`): 422 over them. 400 is 4×
the longest seed line (82), rounded up; the cap keeps the quadratic comparisons
(`plants.lev`, difflib) short.

A save's `text` (and a decision's or a report's) is stored folded with the `՚ի` rule
(`grabar_shared.text.normalize`: a standalone ի gets its `՚`, and the fold upper-cases a
chapter numeral in a citation; maintainer, 2026-12-06), and `raw_text` exactly as sent.
Saves are never rewritten: the screen, the admin queue, gold, adjudication and the export
read each one from its `raw_text` with today's rules (`claims.saved_text`), and the
machine text and gold answers folded again, so a save made before a rule changed reads
like one made after. Plants are scored on the save as given (folded, before the `՚ի`
rule).

**Packages** (Phase 12, "Progressive review"). A pass-A claim's package is the page's
`flagged` lines and its audit lines: `consensus` lines whose *u* (stream
`consensus-audit`) is below the round's share, 0.10 for round 1. A package line whose *u*
for `blank` is below 0.03 is typed in an empty box and carries no plant.

**The pick screen** is pass A's review screen (maintainer, 2026-12-04; `readings.py`).
Every other package line shows its options: the trio's distinct readings, plus one raw
engine reading that differs when that leaves fewer than two (tess-calfa-n or
paddle-calfa-tiny; when both differ, the line's draw *u* in stream `engine` picks; an
engine reading with an unlisted character isn't offered, and picking a trio reading with
one saves the line as `invalid`). An engine reading is taken with the `՚ի` rule applied
(`grabar_shared.text.apostrophe_i`), so one that differs from the trio's only by that `՚`
adds no option (maintainer, 2026-12-06). A
drop-cap capital the readers disagree on adds a variant of the agreed reading for each
reader's letter (in place of its first letter when that is uppercase, else in front of
it: `grabar_shared.capitals`), and makes the line flagged. A typed capital the draft
gives is put into the other readings at `load` and isn't flagged; one the draft doesn't
give (another letter, or none) flags the line and is offered as a variant, with nothing
written into the prefill. A line with one option shows it alone; a
line with no reading is typed. The options are shuffled under opaque keys, each marked
wherever it differs from another (difflib's spans, merged, computed before any plant).
A number key (or a click) puts one in the
box, and Enter confirms the whole line (R1 design, the whole-line confirm; maintainer,
2026-12-11): saved unedited it is that option picked (`key`), edited it is typed text;
otherwise the line is typed in the box. Which option came from where never leaves the
server.

**Plants** go in the part every option shares, the same change in each (`plants.py`: a
tone-code letter, a confusable letter, a missing `։` or a letter dropped inside a word,
uniform over the types that apply; the dropped `՚` is retired, since the `՚ի` rule on
saves would undo it, and one placed before keeps scoring and its reveal note; a dropped
letter goes on a letter with a different letter on both sides, not in a tone code or a
letter numeral before a dot, and neither the fold nor the `՚ի` rule can put it back;
no plant goes where the fold would change the planted text of any option; maintainer,
2026-12-06), on a line with probability 0.04, on lines with several options
(`plant_rate`) and with one (`plant_rate_single`) alike (maintainer, 2026-12-04, Phase
12 "Audit: gold lines and plants"; it was 0.01 on lines with several); these have
`source` `rate`, and only they count in the catch rate. A line drawn for a plant with no
shared place gets none, and the skip is logged and counted (`plant_skip`). The rates are
in the `config` table, with the audit share and the blank rate. A plant is scored once,
when the claim is first done, by whether the line's save undid it, against the option
picked, or for a typed line the option it is closest to: caught iff the save is closer,
in edit distance, to that option with the plant's original put back than to the option
as shown, for every type; a tie is a miss (maintainer, 2026-12-06). The reveal then shows
it, with the changed span marked. A plant on a line marked illegible, bad crop or unlisted isn't
checked: it is scored with `caught` null and left out of the catch rate. `GET
/api/admin/catch-rate` reports *c* per stratum (`single`, `multi`) with its lower limit,
the lines that could carry a plant, the plants placed (the realized rate) and the skips.
Every bound takes the same limit, the lowest over all strata (`single`, `multi`), and
the point estimates each stratum's *c* (`grabar_shared.bound`; maintainer, 2026-12-04,
Phase 12 "Audit: gold lines and plants"). Three or more misses among a person's last 6
scored plants in real work (half of them; claims and known-answer items, not practice
plants: `claims.MISS_WINDOW`, `MISS_ALERT`; maintainer, 2026-12-15) alert the maintainer,
again on each new miss while that holds.

**Adjudication** (`adjudicate.py`). Items are derived from the latest saves: an audit
line whose done pass-A save differs from the machine text (a missed plant put back
first, as the export reverts it; a planted line's change is a fix, not an audit find),
and a report against the
line's current text (its latest decision, as the export's final text takes it; else its
latest done save, a missed plant reverted as the export reverts it). A trusted labeler or admin takes one with a 5-minute lease (`FOR
UPDATE SKIP LOCKED`), sees the two texts shuffled and marked, and picks or types. Nobody
decides an item they made, or one on a page whose pass-A or pass-B claim they hold or
held (released or lapsed claims included). The first decision settles it, if the item
is still open (409 otherwise), and records whether it is a fix or an audit find, the
line's stratum (`single`, `multi`, or `none` for a line shown an empty box), and whether
it touches a drop cap's letter (`capital`). An audit change
counts whether the line was shown blank or with options. A report identical to an open
one on the same line is refused (409). There is no override for an admin's own pages: a
confirmed audit change counts as a find, so it needs a second person. The one exception
(maintainer, 2026-12-21): an admin may decide a correction report they filed themselves,
also on a page they reviewed, since a report is a fix, never an audit find
(`adjudicate._mine`; the admin's report, `POST /api/admin/lines/{line_id}/reports`).
Audit items, and items anyone else made, keep the rule. Items come in the order they were
first listed, after an item I hold; an admin's own open reports come before the rest
(`adjudicate._own_report`; orchestrator, 2026-12-21). A contributor
becomes a trusted labeler on the admin page (`admin.set_role`, `role_change`), not by a
CLI command: `add-contributor` sets only `contributor` or `admin` (`--role trusted` is
refused), and an existing row keeps its role unless `--role` is given.

**Known-answer items** (`known.py`; Phase 12, "R1 design", maintainer 2026-12-11). A gold
line on the pick screen: its answer and its nearest wrong reading (of the trio's and the
engines' readings, read with today's rules, by edit distance; the trio's first on a tie;
one with an unlisted character passed over), both carrying the same plant in the part
they share (`plants.draw_shared`). When a decider asks for the next item and a real item
is open to them (not one they hold already), their unanswered known-answer item comes
first, else a new one with probability `known_rate` (`config`, 0.10): at most one
unanswered at a time, and none while no real item is open. A check comes only from a
gold line on a page whose pass A someone else has done, as a real item's line does
(orchestrator, 2026-12-11); never on a page the decider has claimed (any pass or state),
on a practice page, or on a line they decided; and each gold line at most once per
decider. Afterwards the line never comes to them as a real item, its page is never
served to them for review (`claims.CHECKED_PAGE`: pass A has done it already, and pass
B's serving must use it), and Results name no line. Checks are blind: home shows only the
count of real items, the item `id` is a random token, and the payload's fields and their
kinds are a real item's. `known_item.side` records which reading the answer was scored
against (`answer` or `wrong`). A claim, the next item and a decision each lock the
person's contributor row first (`claims.lock_person`), so a retry that raced its first
request returns it, and two requests never draw two checks. Its lease
(`pick_lease`, item `known:<id>`), payload and response are those of any item. The answer
is stored in `known_item`, never in `decision`, so the export and `certainty.json` don't
read it. It is scored like a plant (`plants.caught`) against the option picked or the one
a typed line is closest to: a pick keeps the plant, typing the line can undo it, a tie is
a miss. A miss counts in the plant-miss window (`claims.PERSON_PLANTS`) and may alert
(`plant misses`, detail `known_item`); never in *c*. Home shows "Checks in the queue:
found X of Y" with Results (`GET /api/pick/checks`); its count of items to decide shows
real items only. No check, of either kind, is drawn or served on a page a release has
published (`claims.RELEASED`, `release.pages`): its final texts, the checks' answers among
them, are public in the export ("R1 design", Part 3).

**Grown checks** (`grown.py`; Phase 12, "R1 design", Part 3, G2; maintainer 2026-12-23). A
line every reading of which was wrong, its answer an admin's R0 save verified on the crop
(`grown_answer`, loaded by `load-grown`), served beside the known-answer items: when a
check is drawn (at `known_rate`, only while a real item is open, at most one unanswered
of either kind), it is a grown one with probability `grown_share` (`config`, 0.5) if one
is open to the decider, else a planted one, and a grown one when no planted one can be
made. It is drawn as a known-answer item is (the chosen book's, a page whose pass A
someone else did, never a page the decider claimed, a practice page or a released page,
never a line among their open real items, each line once per decider), on an answer not
withdrawn whose line's latest save is still the one it grew from, with no decision on
the line; an unanswered one is never served once its answer is withdrawn, its line
changes that way, or its page is claimed by the decider, made a practice page or
released. It shows the line's machine text, as every real item does and the public draft has it,
and the other wrong reading nearest the answer (`known.wrong_readings`), shuffled, with
no plant (maintainer, 2026-12-23); a line with no usable machine text or no other wrong
reading makes no item; its lease (`pick_lease`, item
`grown:<id>`), payload and response are a real item's. Afterwards the line never comes to
the decider as a real item and its page is never served to them for review
(`claims.CHECKED_PAGE` reads both kinds). The answer is stored in `grown_item` (`pick`,
`raw_text`, `seconds`, `matched`: the save read with today's rules is the answer,
`distance`: the save's edit distance to the answer, `nearest`: the nearer reading's),
never in `decision`, so the export and `certainty.json` don't read it. Nothing shows it to
the person: not home's checks, not Results, not the plant-miss window. A save that isn't
the answer alerts the maintainer (`grown disagreement`, detail `{grown_item, region}`,
never a text).

**Typos in the print** (Phase 12, "Typos in the print"; maintainer, 2026-12-08;
`typos.py`, `typo_review.py`). A true typo is typed as printed, and a save may mark it:
words `word`.. of the line and what was meant, stored with the save (`typo_mark`) and
superseded with it. A mark is anchored by word on the save's raw text, never by
character: the fold and the `՚ի` rule move characters but never split or join a word.
The intended reading is folded in its line. A mark counts on a line's final text, as the
export computes it, while its words stand there unchanged (difflib over the words), so a
mark on a planted change is dropped when the export reverts the plant: marking a plant
as a typo is a miss, and the reveal says so (`typo_marked`). The maintainer's verdicts
(`typo_verdict`) put a typo on the public list or correct a misread line.

A line's kind, blank draw, readings' sources and plant never leave the server, and gold
answers are never shown. A done save on a gold line that differs from the answer alerts
the maintainer. A page with a gold line not yet typed (`gold.answer` null) isn't served.
A page released twice (by anyone, the same person included) writes an `alert` row and a
log line.

**The contributor agreement** (Phase 12, "Accounts and licence"; maintainer, 2026-12-15;
`agreement.py`; its admin column, the header's reopen link and the log line kept by the
maintainer, 2026-12-15). Before any work, each contributor, admins included, accepts the current
version of `docs/labeler/contributor_agreement.md` on the screen after sign-in, with the
privacy note beside it and their credit choice. What an admin does:
- a new contributor needs nothing extra: `add-contributor` as before; they see the
  agreement at their first sign-in, and the credit checkbox starts from `--credit`;
- the admin page's **agreement** column shows each person's latest accepted version and
  when, and their credit choice ("not yet" before any); `agreement_acceptance` keeps every
  version each person accepted;
- a new version: edit the text and raise its `**Version N · date**` line in the same PR.
  Once deployed, everyone sees it at their next request and accepts again; work they did
  before stays under the version they had accepted. Admins reach the admin page
  meanwhile; the labeling screen waits for them too;
- a privacy-note change doesn't ask anyone again by itself: for one that matters, raise
  the agreement's version too (maintainer, 2026-12-15);
- the deploy needs `LABELER_CONTACT_EMAIL` in the shell (see "Deploy"); the address
  never goes in the repo.

**Practice pages and trust** (Phase 12, "Contributors" and "Practice pages"; maintainer,
2026-12-07, and the rules of 2026-12-15; per book, docs/backlog/second_book.md, section 4,
2026-12-23; `practice.py`). A contributor's `trust` is per book: `practice` (new on the
book), `provisional`, `trained` or `paused`. The Տօնացոյց's is on the contributor's row;
another book's is a `book_trust` row (none: `practice`). Trust doesn't carry over between
books. Only contributors `trained` or `provisional` on a book, and admins, do real work on
it (403 otherwise; `practice.gate` on `practice.on_book`): a claim is gated by the book it
names (else my chosen one), and a save or a report by the book of its claim, whichever
book I have chosen since (`claims.gate_on`); admins never practise. Deciding is for
admins and trusted labelers `trained` on the book (maintainer, 2026-12-23;
`practice.gate_decide`): the next pick item by my chosen book, a decision or a
known-answer item's answer by the item's book. A provisional labeler does real pages but
decides nothing, and home offers them no items (`decide` null). A contributor in practice on the chosen book
takes its practice pages (`practice_page`, loaded by `load-practice --book`) in **sets**
of `SET_PAGES` (2): the first pages in the book's order they have never practised (an
attempt with a save, ever), fewer when fewer are left. **The short set**: someone
`trained` on another book, whose trust on this one was never set, takes a first set of
one page (`SHORT_SET_PAGES`); passing it makes them `provisional`, which does real work,
and their first `VERIFY_PLANTS` (4) checked plants in real work on the book (claims'
plants: they get no known-answer items) decide at the set's bar: 2 of 4 caught makes them
`trained` (source `verification`); fewer, or 3 misses before the fourth, sends them back
to `practice` on the book, releases their page of it, alerts the maintainer
(`provisional check failed`, its detail listing the pages they finished while
provisional, `practice.provisional_pages`), and their next set is the full one, as is
every later set on the book. Those pages are not requeued automatically: the maintainer
decides, and `requeue-provisional` sends them back (below; docs/backlog/second_book.md,
"Order of work", step 5); a page others have built on is corrected through the admin's
reports instead. Pass-B
pages, once pass B is built, would count toward the bound below and be listed: to be
decided then. While the check
is open, once they have finished `PROVISIONAL_PAGES` (6) pages of the book, the
maintainer is alerted once per person and book (`provisional check open`, with the
pages, checked and caught counts); nothing else changes. Home says only that a check is
under way (`/api/me`'s `verification`), never its counts; the admin report has them, and
the pages finished since. A book can't be chosen
while a practice page of another is open; each book has its own open set. An attempt is
one page: every keyed line, as pass A shows a package line (its options; an empty box at
the blank rate), with `PLANTS` (2) plants, on distinct types where the page allows, each
where the options and the key agree. Every save is `done`: practice pages have no
Illegible, Bad crop or Unlisted. Each save is answered at once with the feedback: right or
not against the key (both read with `grabar_shared.text.normalize`), the key with the
differing spans marked, each a **new error** or not, and the plant. Only a line's first
save is judged. A new error is a difference from the key that the contributor's own text
made: on a line shown blank, every difference; on a line with readings, each at a place
where the save differs from every reading shown too, in the save's own positions; a
reading picked as shown never makes one (`practice.marked`).
When every line has a first save the attempt ends (`ended`) and its set is judged: it
**passes** with no new error and at least half its plants caught (caught × 2 ≥ scored),
over all its pages, and makes the contributor `trained` on its book (`provisional` after
a short set); it **fails** as soon as a page
ends with a new error (its pages not started lead the next set), or at its end with fewer
than half the plants caught. Each failed set alerts the maintainer (`practice set
failed`); after `MAX_SETS` (3) failed sets since the trust was last set the contributor is
blocked until the maintainer sets their trust, and with no page left before then they
wait. **The key looks wrong**: a line whose first save differs from the key can be
flagged (`practice key disputed`); it counts for neither pass nor fail until the
maintainer rules (`practice-dispute`), and a set whose outcome turns on it waits
(`pending`; judged on the flagged lines' best case, their plants caught). A flag doesn't
reopen a set that has failed; the ruling re-scores it as if the key had been right from
the start: it may pass, or, with no new error left counting every flag still unruled as
judged, reopen (no new alert, no longer a failed set; a newer set the
person began stops; a page of it practised meanwhile is swapped for a fresh one, or with
none left they wait), and failing again alerts again. A set that ends stops its pages
still open. A new set is numbered after the highest since the trust was last set. Practice plants count neither in the plant-miss window nor in *c*. Practice
work stays out of the public export; the private export has it (`practice.jsonl`) and the
keys (`practice_keys.jsonl`). A practice page is never served for review, and its keyed
lines are in no group of the bound: their final text is the key, `resolved`
(`certainty.json`'s `practice` counts them). The machine draft keeps their machine text,
in their groups. A line counts in an attempt only while its region is live and keyed: one
a bad-crop fix retires mid-attempt drops out (its saves and plant kept, no longer judged,
and a save on it refused, 409), and the attempt ends once every remaining line has a first
save, on that save or on the next `POST /api/practice`.

## Run locally

From the repo root, against the committed ceiling readings. `--python 3.12` because
`pgserver` has no wheels for newer Pythons:

```sh
export LABELER_AUTH=dev  # dev groups, a dev seed and dev sign-in
# a database made before slice 2 (D1) has no groups, u or config: make a new one
# a database made before E1 keeps the old stratum check (no `none`) and plant_rate 0.01:
# make a new one
export LABELER_DATABASE_URL=$(uv run --python 3.12 --extra dev python -m labeler.cli dev-db runs/labeler_db)
uv run --python 3.12 --extra dev python -m labeler.cli init-db
uv run --python 3.12 --extra dev python -m labeler_app.seed.build runs/labeler_seed/ceiling \
  --readings argon=data/ocr_predictions/ceiling/corr-gemini-4-v4+rules.json \
  --readings opus=data/ocr_predictions/ceiling/corr-opus-5.5-v4-all+rules.json \
  --readings gpt=data/ocr_predictions/ceiling/corr-gpt-6.2-v4+rules.json --dev-groups
uv run --python 3.12 --extra dev python -m labeler.cli load runs/labeler_seed/ceiling --dev-seed
uv run --python 3.12 --extra dev python -m labeler.cli load-gold ../grabar-ocr-private/transcriptions
uv run --python 3.12 --extra dev python -m labeler.cli add-contributor maintainer Andy --role admin
LABELER_IMAGES_DIR=dev/kraken_review/data \
  uv run --python 3.12 --extra dev uvicorn labeler.app:create_app --factory --port 8093
# then open http://localhost:8093/ and sign in as "maintainer"
uv run --python 3.12 --extra dev python -m labeler.cli dev-db runs/labeler_db --stop
```

- **The seed bundle** (`labeler_app/seed/build.py`, root env; scratch under `runs/`):
  one `page_<N>.jsonl` per page with lines, a header and then one record per line of the
  layout (region, line id, order, boundary, bbox, the prefill, every corrector's reading
  and the raw engines': `--raw`, by default the ceiling's `tess-calfa-n` and
  `paddle-calfa-tiny`). The prefill is the majority reading, compared folded, else argon's. Pages
  with no lines are skipped. `seeding_report.jsonl` lists the prefills that still fail
  the check after folding (8 of the ceiling's), for text-rule fixes. Like `load`, it
  refuses while answer files sit in `data/transcriptions/`. It reads the layout through
  `dev/line_review/layout.py` and never reads `grabar-ocr-private`. Each line has a
  `group`, from the book-wide run's frozen `signals-trio` (`bookwide freeze`). Until the
  run is frozen, `--dev-groups` makes a line `consensus` when the three readings agree
  (no routing rules); it is labeled in the bundle and needs `LABELER_AUTH=dev`. A v1
  or v2 bundle (no groups, or no raw engine readings) is refused: rebuild it. A
  drop-cap line carries `capital` `{pos, letters: {reader: letter|null}}` from the
  capital check's file (`--capitals`, by default `data/drop_caps/capitals/review-2026.jsonl`,
  `dev/ocr_eval/capitals.py`; `--no-capitals` for none): `pos` is where the capital sits
  in the prefill, `letters` the typed letter (`typed`), or else Tesseract's and Paddle's
  letters, each beside the prefill's own (`draft`). The header names the file and its
  sha256 (`capitals`).
- **`--book BOOK`** (`load`, `load-gold`, `load-practice`, `promote-practice`,
  `grow-checks`, `load-grown`, `refold`, `export`; `docs/backlog/second_book.md`, step 2)
  names the book a command works on, the Տօնացոյց (`tonatsoyts`) by default; the app serves one book until step 3. Each book has
  its layout (the registry's, `books/books.toml`, which the image carries:
  `grabar_shared.catalogue`, `export.layout_of`), its own audit seed,
  groups and plan in `config` (the Տօնացոյց's keys as they were, another's as
  `chashots:seed`; `export.config_key`), and another book's audit plan is named with
  `--plan`; `load` and `export` refuse a plan for another layout. The bundle of another book is v4
  (`labeler.bundle`): its header names its `book` and `layout`, `groups.from` the rule
  that made the groups (`freeze` or `gemini-engine`) with the file's sha256, and
  `engines` and `raw` the readings' engines; its ids carry the book's prefix, and `load`
  refuses a page of another book, layout or page. The private transcriptions write a
  book's ids unprefixed: `load-gold` and `load-practice` give them its prefix
  (`ids.in_book`) and refuse a file whose ids carry one, and `promote-practice` writes
  them without it (`ids.own`). The export
  reads that book alone (its pages, work, plants, gold, alerts, practice and catch rate,
  and the work done before accepting the agreement); contributors and their acceptances
  are the database's. A database holding the
  Տօնացոյց alone exports as before, byte for byte.
- **Adding a book** is its entry in `books/books.toml` (`docs/backlog/book_catalogue.md`):
  its prefix, layout, status and catalogue fields, which `grabar_shared.catalogue` checks.
  Its row in the `book` table is added by `init-db` or its first `load`
  (`db.add_books`), so the schema needs no change. The table holds every book's id and
  prefix; a region's prefix is computed from its id (`region.prefix`) and its key to
  `book` refuses one that isn't its book's, and every book column is a key to `book`. A
  book's row is never deleted, nor its prefix changed. `labeler_app/deploy/book_table_dry_run.py`
  checks the change on a local copy of live before it is deployed (its docstring has the
  command; it refuses live itself).
  `--book` takes any book there. A book whose status is `research` isn't loaded (`load`
  refuses it); once `loaded` it is served to admins alone, and once `live` to contributors.
  The image carries the registry, so an entry reaches the app with `$D app`, before the
  book's first `load`.
- **`load`** adds a bundle's pages. A page already loaded is left alone if it matches the
  bundle (its fields, and each seeded region's line id, order, prefill, group, readings
  and capital), and refused
  otherwise with the differences listed: the layout and prefill are frozen once seeded.
  A region added since by a bad-crop fix doesn't count as a difference. Pages are served
  most-disagreed first (slice 1's stand-in for expected wrong lines). It draws each line's
  *u* (`grabar_shared.audit.audit_u`, streams `consensus-audit`, `blank` and `engine`)
  from the audit seed, `--seed
  ../grabar-ocr-private/audit/review-2026/cycle1/seed.json`, which must be the seed the
  frozen groups were made with; *u* is stored only in the database. `--dev-seed` uses a
  fixed one. A dev seed or dev groups are recorded in `config`, need `LABELER_AUTH=dev`
  to load, and the app then refuses to start without dev sign-in. A database keeps the
  seed and the groups it was first loaded with.
- **`load-gold`** adds the lines typed blank in the private transcriptions' tasks
  (`--tasks`, default `ceiling,testset`; more gold is typed as another task and added
  here) as gold, folded. A pick between machine readings (a record with a `choice`) or a
  line typed over a prefill is never gold. It leaves out the lines whose ids appear in
  the reports that published answers (`reports/phase11_ceiling.md`, `_consensus`,
  `_routing`, `_ocr_comparison`), in test files, and in `docs/` (`--exclude-docs`, on by
  default; maintainer, 2026-12-04): of the 218 typed lines, 46 are named there, leaving
  172. Gold rows the exclusion leaves out (say, from an earlier `--no-exclude-docs` run)
  are removed, and counted.

  **Gold and practice keys.** The Տօնացոյց's gold wins: a gold line on one of its
  practice pages stays gold, and `load-practice` leaves it out of the key (the key's
  `left_out`). Another book's key wins: a line its page's key (`practice/page_N.json`)
  names is never gold, since the lines typed there start the key (the Ճաշոց's p.101 and
  p.520; maintainer, 2026-12-22). Those lines are counted as `practice` (always 0 for the
  Տօնացոյց), and a gold row a key now names is removed. So for another book, write its
  keys before `load-gold`, or run it again after. A line a key file names but leaves out of
  the key (marked bad crop or illegible) is then in neither gold nor the key.
- **`refold`** folds a loaded database again after a change to the fold (chapter
  numerals, 2026-12-06): each seeded region's `prefill` and `readings` become what `load`
  stores from the bundle today, a bad-crop fix's successor's are folded again from what
  it holds, and gold answers are folded again. Saves, decisions, reports and the options
  a claim already showed are never rewritten. It refuses a bundle frozen from other
  groups, one that lacks a loaded page or differs from what was loaded (the readings
  aside), and one whose capital (the draft's letter) today's fold would read differently:
  that stops for the maintainer. A dry run unless `--apply`, which needs `--log`, a new
  file in an existing folder outside this repo, checked before anything is folded. The
  log (the counts, then each changed region's prefill and readings before and after; a
  gold answer's text is never logged) is written and synced before the database commits,
  and its last line, `{"committed": …}`, is appended after; a log without it records a
  refold that may not have been applied, which a dry run tells. Afterwards `load` accepts
  the same bundle as unchanged.

  **The live re-fold**, in this order, from the main checkout (`D` as under "Deploy"):
  1. `$D app`, from a main pulled with #108 and #109 merged: deploy the code with the new
     fold first. The old app compares the stored `submission.text` with the machine text
     as stored, so against re-folded prefills it would raise false audit items; the new
     one reads both with today's rules.
  2. `mkdir -p ../grabar-ocr-private/labeler`: the log's folder.
  3. `$D db -- refold runs/labeler_seed/cycle1`: the dry run.
  4. Compare its counts with the expected ones (for the chapter-numeral fold: pages 183,
     regions 14,127, prefill 4, readings 74, gold 0, plus any bad-crop successors); stop
     on a difference or a refusal.
  5. `$D db -- refold runs/labeler_seed/cycle1 --apply --log
     ../grabar-ocr-private/labeler/refold-DATE.jsonl`, then commit the log there.
  6. `$D db -- refold runs/labeler_seed/cycle1` again: prefill and readings 0.

  If an apply dies before its log's `committed` line, keep that unmarked log and run the
  dry run: it shows whether the refold was applied. Retry under a new `--log` name; a log
  is never overwritten.

  Checking with `load` that the bundle is accepted as unchanged needs the audit seed, so
  that is the maintainer's step (`$D db -- load runs/labeler_seed/cycle1 --seed …`).
- **`load-practice TRANSCRIPTIONS --pages 497,610 [--add] [--rechecked NOTE]`** loads the
  practice pages, in that order (`--add`: after the ones loaded, a page already loaded
  keeping its place), with their keys: `TRANSCRIPTIONS/practice/page_<N>.json` (the
  `/transcribe` records, typed blank, or `promote-practice`'s), their verdicts
  `verify_<N>.jsonl` and their poorly printed letters `worn_<N>.jsonl` (optional; into
  `practice_key.worn`), checked with `grabar_shared.practice` (`parse`, `unverified`,
  `parse_worn`, `worn_problems`) as the layout tools check them. A line marked other than
  `done` (illegible, bad crop, unlisted) and a gold line are left out of the key
  (`left_out`). It refuses, loading nothing, a page with another live line whose key is
  missing, typed with a prefill (a typed key), empty, or with a character outside the
  allowlist, or not marked `agree` at the key's current text (no verdict, stale,
  `key-wrong` or `unsure`); a promoted key without `--rechecked`, or, on the page's first
  load, one that is no longer the line's final text (a reload, say of a key fixed after a
  flag, rests on the verdicts); a poorly printed letter that doesn't fit its key line (stale, or
  the key has another letter at its offset); a verify or worn file with a format error; a
  page with an active claim; a reload that would drop a key from a page someone has tried;
  and a folder inside this repo. Loading again updates the keys.
- **`promote-practice PAGES --transcriptions TRANSCRIPTIONS`** (or **`[PAGES] --check`**)
  promotes pages reviewed in R0 (maintainer, 2026-12-15): it writes each page's key,
  `practice/page_<N>.json`, from its lines' final text as the export reads it, with
  `promoted: {final_status}`, in the transcriptions' one-record-per-line format
  (`grabar_shared.jsonfmt`), and writes nothing to the database. Gold lines get no record
  and a line whose final text is `invalid` keeps the status it was marked: both are left
  out of the key. It refuses a page that is a practice page already, has no done pass-A
  claim, an active claim, an open adjudication item, an unanswered known-answer item or an
  unanswered grown check whose answer isn't withdrawn, a line with no final text or with a character outside the allowlist, or a key file typed
  blank. `--check` (every page with a done pass-A claim, by default) prints what each page
  would give and writes nothing. Then the key is rechecked line by line (`uv run python
  -m dev.line_review.practice check N`, its verdicts in `verify_<N>.jsonl`, and the
  maintainer's look; a wrong line is fixed where it came from, by the admin's report and
  its decision (the admin page's Correct a line), and the page promoted again), and
  loaded with `load-practice --pages N --add --rechecked "NOTE"`. A line typed with a
  typo in the print keeps the printed letters in its final text, so in its key; the typo
  is recorded as the maintainer's `typo` verdict (Typos marked), which changes no text.
- **`grow-checks --check`** (or **`--transcriptions TRANSCRIPTIONS`**) finds the grown
  checks (`grown.py`; Phase 12, "R1 design", Part 3; maintainer, 2026-12-23): every live
  line whose latest done pass-A save (a missed plant reverted, read with today's rules)
  matches none of the options it was shown, each with its plant undone (a line shown
  blank: none of its readings). It prints one JSON line per such line, `{page, line_id,
  problems}`, never its text, then `{candidates, qualify, written}`. A line qualifies when
  none of these holds: the save isn't an admin's; the line's final text isn't that save
  (`single`); a report, an open adjudication item or an unanswered known-answer item on
  the line; a character outside the allowlist; gold; a practice page; a typo mark on the
  save; no item it can make (`grown.item_problems`, as `make` shows one: no machine text,
  a machine text outside the allowlist or the answer itself, or fewer than two distinct
  wrong readings, the machine text one of them; `known.wrong_readings`). With
  `--transcriptions` it also writes `grown/page_<N>.json` for each page with a qualifying
  line (those lines only, in the `/transcribe` records' shape with `grown: {submission,
  final_status}`, ids unprefixed, through `grabar_shared.jsonfmt`), and an empty one for
  a page whose file is there but whose lines no longer qualify. It writes nothing to the
  database, but reads `grown_answer`, so even `--check` needs the table (`init-db`, after
  a backup). Each line is then checked on its crop (`uv run python -m
  dev.line_review.practice check --task grown`, `verdict … --task grown`, `worn … --task
  grown`, `validate --task grown`) and by the maintainer.
- **`load-grown TRANSCRIPTIONS`** loads the verified answers into `grown_answer` (`{region,
  book, page, answer, raw, submission, source, verified, loaded_at, withdrawn,
  withdrawn_at}`; `answer` folded, `raw` the text as verified). It refuses the whole set
  unless every record is marked `agree` at its current text, every poorly printed letter
  fits (a letter on a line with no record is passed over, as its verdicts are), every line
  still qualifies with its save and its final text the record's, no line's loaded answer
  grew from another save, and no line was withdrawn as `wrong`; and it refuses a folder
  inside this repo. Loading again replaces the set: a loaded line no longer in the files
  is withdrawn (`practice` when its page is a practice page now, else `changed`) and
  kept, for G2's checks answered on it. Prints `{pages, answers, withdrawn}`. Needs the
  schema's `grown_answer` (`init-db`, after a backup).

  The order: load a practice set before `grow-checks`, so its pages' lines never enter
  the files. A line that stops qualifying later (its page promoted, its save changed) is
  refused by `load-grown`, which says so; run `grow-checks --transcriptions` again to drop
  it from the files, then `load-grown`, which withdraws it. `grow-checks` keeps a record's
  `at` while its text and save are unchanged, and refuses a `grown/` file that holds a
  line of another book. The practice tool's `check` and `validate --task grown` exit 2
  when there is no `grown/` folder, and `worn --drop --task grown` on a line a rerun
  dropped removes its records.
- **`withdraw-grown LINE --wrong [--book B]`** withdraws a loaded grown answer the
  maintainer found wrong on the crop, after a `grown disagreement` (`grown.withdraw`;
  Phase 12, "R1 design", Part 3; maintainer, 2026-12-23): `LINE` is the line id as the
  admin page and the alerts name it. Refused unless the line's answer is loaded (404) and
  not withdrawn as `wrong` already (409); one withdrawn as `practice` or `changed` becomes
  `wrong`. It sets `withdrawn_at`, logs one JSON line with the ids (never a text) and
  prints `{line_id, region, withdrawn, was}`. The checks answered on it leave the admin
  page's count, and `load-grown` refuses its record from then on. Correct the line too
  (Correct a line, then decide the report).
- **`practice-dispute list [--all] [--book B]`** prints the book's practice keys flagged
  as wrong and not yet ruled on (`--all`: every one), with `key_changed` once the key has
  been reloaded; **`practice-dispute rule ID key-right|key-fixed [--note …] [--book B]`**
  rules on one (`practice.rule`), refused unless it is of the book named: `key-fixed`
  only once the fixed key is loaded, judging the line's saves in that attempt again; then
  the set is judged again. `--book` defaults to the Տօնացոյց.
- **`remove-practice PAGE [--book B]`** takes the book's practice page out of its practice pages, with its
  keys (`practice.remove`): its lines are ordinary lines again, served for review and in
  their groups. It refuses a page anyone has tried (an attempt in any state), so no
  practice history is discarded, and a page in an open set.
- **`trust UID practice|trained|paused [--note …] [--book B]`** sets a contributor's
  trust on the book (default the Տօնացոյց), as the admin route does. A new contributor
  starts in `practice` on every book; the contributors there when the column arrived were
  made `trained` on the Տօնացոյց.
- **`requeue-provisional --alert ID | --contributor UID [--book B] --by UID [--note …]
  [--execute]`** sends back the pages a failed provisional check lists
  (`labeler.requeue`; docs/backlog/second_book.md, section 4, "Provisional rules", and
  step 5; maintainer, 2026-12-23): the alert's `detail.pages` (`--alert`, a
  `provisional check failed` alert's id from the admin page), or those of every failed
  check of the contributor on `--book` (default the Տօնացոյց). A dry run unless
  `--execute`. Each page's done claim by the person becomes `requeued`, recorded in
  `requeue` (the claim, the alert, the admin `--by` names, who must be one, the note,
  when), and the page goes to the front of its queue, as Can't Finish puts it, never
  given to that person again, served or by number (409). Nothing is deleted. Their saves
  leave the public page files and stay in the private export (`requeued_saves.jsonl`,
  beside `requeue.jsonl`), and give no line its text, nor a report's or a decider's
  current text (`adjudicate._current`). Their plants stay in their own record (the
  failed check, the miss window, their admin row) but leave the book's catch rate. The
  page's audit lines are drawn again from the same audit numbers by its next claim. The
  adjudication items opened from their saves close (a decider holding one gets 409), and
  their saves leave the admin's queue. A page someone has built on since is refused and
  listed, with its reasons: a pass-B claim on it, a release that locked it, a decision or
  a typo verdict on one of its lines; correct it through the admin's reports. So **run it
  before correcting the person's lines** through the admin's reports: a decided report
  refuses the page. A requeued page takes no admin report until its pass A is done again.
  A pass-B page is refused too, until pass B is built. It locks the person's row, then
  each page (`FOR NO KEY UPDATE`), a dry run too, until its transaction ends; a decision
  and a typo verdict take their page shared first, so each runs before or after it. **Run it with `--execute` only once the revision that has it serves all
  traffic**: the revision before it would resume a requeued claim claimed again by number,
  and serve the page back to its person. It prints one
  JSON line per page listed, `{alert, page, page_number, pass, claim, outcome}`,
  `outcome` `to requeue` (dry run; with `open_items`, the items it would close, and
  `open_reports`, the undecided reports on its lines, which stay open), `requeued`,
  `already requeued`, `refused` (with `reasons`) or `no done claim`, then
  `{alerts, contributor, book, executed, counts}`. A second run changes nothing.
- **`add-contributor`** gives each new contributor a random `public_id` (12 hex digits),
  the only id the public export shows, and `--credit` / `--no-credit` sets whether they
  are named in the release notes' credits (off for a new contributor; an update without
  either leaves it as it is). `--role contributor|admin` sets the role (a new contributor
  is `contributor`; an update without it keeps theirs); a trusted labeler is made on the
  admin page, so `trusted` is refused.
- **`export OUT --private DIR [--release NAME] [--final] [--credits FILE]`**, or
  **`export OUT --private DIR --draft NAME`** (Phase 12,
  "Seed and export"; `labeler/export.py`) reads one snapshot of the database and writes:
  - to `OUT` (`data/corrections/review-2026/`), `page_<N>.jsonl` per page: a header (the
    release, the region store's page file for the geometry, and what `final.status` and
    the plant reverts mean), then one record per region, `{region, line_id, prefill
    {engine, text}, final {text, status}, submissions [{contributor, pass, text,
    raw_text, status, at, seconds}]}`, `successor` and no `final` for a retired region,
    and `group` in the final release. Submissions are those of every claim not in
    progress (a resumed lapsed or released claim's saves drop out until it is done) and
    not requeued (`requeue-provisional`: the private export keeps those). The
    files are written to a folder beside `OUT` and swapped in whole once complete; `OUT`
    may hold nothing else. The final status is `resolved` > `verified` (A = B) > `single` > `machine`;
    a line marked illegible, bad crop or unlisted is `invalid` until resolved, and a
    change on an audit line keeps the machine text until it is decided. A missed plant is
    reverted in the final text and in every submission that kept it, `text` and
    `raw_text` alike; `text` is written with the `՚ի` rule, a save made before it was
    too;
  - `OUT/certainty.json`: counts per status; per group the lines, audited lines, errors
    found, the look (the last audit round complete: every line of the group with *u*
    below its share in a done package and saved done or decided, and no change on one
    awaiting a decision), point estimate and bound; the book's point,
    bound and the bar passed; *c* per stratum; and the plan's inputs with its path,
    sha256 and commit, pinned at export (a plan file with uncommitted changes is
    refused). The bound is `bound.wrong_left_upper` at the group's α per
    look, the lowest *c*<sub>L</sub> over all strata at the catch rate's α per look (for
    every bound), and the effective share: the look's share times the share of its due
    audit lines that carry no plant (`due`, `planted`; planted lines count toward *c*, not
    the audit). A look's catch rate is pinned at the moment its round was complete
    (maintainer, 2026-12-08; `export.look_completed`: the latest of its due lines' done
    pass-A claim ends and the decisions that gate the round): its ĉ and *c*<sub>L</sub>
    count only the plants scored by then, recorded as `look.at` and `look.plants`
    (`{stratum: {plants, caught}}`; both kept, maintainer, 2026-12-08), so the bound
    doesn't move between looks; the
    top-level *c* is the rate at export time. The flagged group has a point
    estimate only (pass A's changes × (1 − ĉ)/ĉ, plus the gold lines' rate of right lines
    changed times the lines reviewed) until its audit is built; and `practice`, the
    practice pages and their count of lines, which are resolved by their key and left
    out of every group (the machine draft keeps them in their groups). With a plan whose
    `release_bar` counts letters (the Ճաշոց's: `{bar, counted_on: "letters"}`), it adds
    `letters`, the same `groups` and `book` with a line counted wrong only when its
    letters differ (`grabar_shared.text.letters`: letters and digits only, so spaces
    and hyphens are dropped too, and a word divided in the wrong place isn't counted), at
    the plan's letters-only stage-0 rates, and its own `catch_rate`, of the plants that
    change letters only (`plants.LETTER_TYPES`: no missing full stop), and
    `release_bar {bar, counted_on, passes}`,
    whether that book bound passes. The bar is one of the plan's fixed inputs, pinned in
    `config` at load; a plan with none (the Տօնացոյց's) adds neither, and its pinned
    inputs are as they were;
  - `OUT/typos.jsonl`: a header, then each typo in the print the maintainer confirmed
    that stands in a line's final text, in page and line order, `{region, line_id, page,
    at, end, printed, intended, class, note}` (`at`, `end`: code points of the final
    text, from 0). The machine draft lists none;
  - to `DIR` (outside this repo: refused inside it), `release.json`, `plants.jsonl`,
    `audit.jsonl` (each package's audit and blank lines; each row of both with its
    claim's `state`), `requeue.jsonl` (each claim requeued: claim, page, pass,
    contributor, alert, admin, note, at), `requeued_saves.jsonl` (their saves, as saved,
    a missed plant kept), `groups.jsonl` (until the final
    release), `gold.jsonl`, `alerts.jsonl`, `typo_marks.jsonl` (every typo mark on a save
    of a claim not in progress, released, lapsed and requeued claims' too, then every
    verdict),
    `agreements.jsonl` (one record per acceptance of the contributor agreement,
    `{contributor, first_name, last_name, version, agreed_at}`, names only for those
    credited; its header's `work_before_acceptance` lists each contributor with saves,
    decisions or reports made before their first acceptance or with none, counted by kind,
    a flag and not a refusal)
    and `contributors.json` (public id → credit name, null for those not credited). It
    never writes the audit seed or an email;
  - with `--credits FILE` (outside this repo), the credits list: the names of those who
    opted in and a count of the anonymous ones, among the contributors in the export.

  `--release NAME` records a `release` (`draft` if no page has human text yet, else
  `release`, or `final` with `--final`) with the pages that have a done claim, and locks
  them: a save on such a page's done claim is refused (409), and the page leaves "my
  finished pages". The export takes the `release` table first, so saves in flight finish before
  its snapshot and later ones wait for it and are refused. A dev load makes no release.
  Without `--release` the export is a dry run and locks nothing.

  `--draft NAME` writes the **machine draft** instead (Phase 12, "Order of work", step 9;
  maintainer, 2026-12-04): every line's machine text, as if nobody had reviewed it, even
  once pages have human text. Each record's `final` is its prefill with status `machine`
  and it has no submissions; `certainty.json` has the counts, the stage-0 point estimates
  and no plant, look or review counts (`catch_rate` with no plants). It records a
  `release` of kind `draft` that locks no page, so finished pages stay editable. The
  private export is written as usual without `contributors.json` (an earlier one in `DIR`
  is removed) and with no names in `agreements.jsonl`, and there is no credits list. It
  is refused with `--release`, `--final` or `--credits`, on a dev load, when `OUT` holds
  human text (a release, or a dry run with a submission or a reviewed line), and when
  `DIR` holds a release's private export (an earlier draft's or dry run's is replaced).
  It is refused once the database has a `release` or `final` row, whatever `OUT` holds
  (maintainer, 2026-12-05).
  A later model's machine draft is a new review, with its own database (`load` freezes
  the prefills) and output folder, so this check doesn't block it.

  `load` copies the audit plan's fixed inputs (`--plan`, default
  `data/audit/review-2026-cycle1.json`: round shares, alphas, strata, and the release bar
  of a plan that has one; skipped on a dev
  load when the file is absent) into `config`.
  The export reads the plan at that path, refuses it if those inputs differ from
  `config`'s or if `audit_share` isn't one of its rounds (copying them if a dev load skipped them), and takes the stage-0 estimates
  from it, so the group sizes and estimates can be filled in after `load`. A database made
  before E2 has no `release` table or public ids: make a new one.
- **`LABELER_CONTACT_EMAIL`**: the maintainer's address, filled in where the agreement and
  privacy note say `{contact_email}` (`agreement.py`). Never committed, logged or stored;
  shown only to signed-in contributors. Without it the app refuses to start, except with
  `LABELER_AUTH=dev`, where the texts say it isn't set. `LABELER_TEXTS` points at the
  texts' folder (in a checkout `docs/labeler/`; `/texts` in the container).
- **`LABELER_AUTH=dev`** takes the user id from the `X-Dev-User` header (the screen asks
  for it) and refuses to start on Cloud Run. The app serves the screen
  (`labeler_app/web/`) only with dev sign-in or `LABELER_WEB_DIR` set; Firebase Hosting
  serves it in the cloud.

## The screen

`labeler_app/web/` is plain JS with no build step:
- sign in: on Firebase Hosting with email and password (`auth.js`, the web config from
  `/__/firebase/init.json`, "Set or reset my password" for the invite email); on
  localhost or 127.0.0.1, where there is no `init.json`, with a contributor id (the dev
  stub; nowhere else). An account that isn't a contributor (403), or a sign-in the server
  refuses (401), is told so and signed out; any other failure keeps the sign-in and says
  the server didn't answer;
- **the book catalogue** (`#books`; `docs/backlog/book_catalogue.md`, BA-6): from the top
  bar's Books link or home's "Working on: ‹title› · Change book ›" (shown once two or
  more books are served to me, so a screen with one book is as it was). `GET /api/books`'
  cards, searched on the client (a case-folded substring match, Armenian included, on
  the titles, description, edition, language, script and keywords) and paged with
  `chrome.js`'s `Pager`, 12 to a page: each card has the Armenian and English titles,
  the edition, the description, chips for the PDF pages, the parts and the script, how
  far its pass A is done, my trust on it, and "Work on this book" (`POST /api/me/book`,
  then home) or "Current". Admins see each book's status, `research` books greyed out
  (a dashed frame and the "research only" status chip, the text at full contrast) with no button,
  "admin" where a contributor's card has their trust, the current book's Admin view link,
  and a warning naming any unregistered book. The view opens at its heading, with the
  focus there. Back, Labeling or the title go home, and any screen but the catalogue
  clears `#books`, so the link opens it again; the admin page's top bar has Books too;
- the agreement (maintainer, 2026-12-15): until the current version is accepted
  (`GET /api/me`'s `agreement.agreed`), the screen after sign-in is the contributor
  agreement and privacy note, a "Credit me by name" checkbox (ticked if `credit` is on
  already) and "I agree"; nothing else opens. A refusal with code `agreement-required`
  (a new version committed since sign-in) opens it too, and saves it refused stay queued
  until "I agree" sends them. The account menu's "Agreement and credit" opens it again
  later, with "Save" for the credit choice alone (the "settings" the texts name); on the
  admin page it links `/#agreement`, which opens it;
- **the top bar** (the UX redesign; maintainer, 2026-12-23, D1), the same on both pages
  (`web/chrome.css`, `chrome.js`, shared as `marks.js` is): "Grabar OCR labeler", which
  goes home (as the label screen's Home button does); **Labeling | Books · ‹the current
  book› | Admin**, the page shown marked (`aria-current="page"` and an underline): Books
  once two or more books are served to me, or for an admin; Admin for admins only, with a
  badge counting the lines that need an admin (`GET /api/admin/queue`); a contributor
  with one book, and one destination, has no nav. The nav hides on the label screen (focus mode: its Home is the
  way out) and the agreement. The account menu under my name (a `<details>`: Esc or a
  click outside closes it) has Agreement and credit, and Sign out. **Sections that
  fold** (D4) are `<details class="fold">` whose summary keeps their key numbers, and
  each remembers whether it is open per person and device (`localStorage`
  `labeler.fold.<uid>.<id>`); action items start open, reference panels closed. **One
  pager** (D6, phase 1: on the client) pages every long list: Newer / Older (Previous /
  Next in page order) named for their list, "11–20 of 300" in a polite live region, and a
  page change moves the focus to the list's heading. Contrast (D8, WCAG 2.2 on the dark
  theme): blue text `#7aa9ff`, the primary button `#3a70d4` (white on it 4.7:1), the
  danger text `#f07a73`, control outlines `#787e8d` (3.4:1 on a panel); targets at least 44 px (24 px
  where tight);
- home (maintainer, 2026-12-06; the UX redesign, 2026-12-23: D3, D5), from
  `GET /api/progress`: "Hi <first name>", then the one way on first, a card with my page
  in progress ("8 of 24 lines saved"), "Continue labeling", which resumes it or claims the
  next free one, and "Last finished: Page 566 (printed 562), its results"; then one line
  each for the changes waiting for a decider (with the checks found) and, for admins, how
  many lines need their attention with a link to the admin page, which lists them; three
  small tiles, my pages finished and lines saved and the book's pages done of the pages
  to label (e.g. "12 of 103"), with how many of the book's pages have lines to label
  (e.g. "103 of 183"); then my finished pages. The tiles show once their numbers arrive,
  and a failure says so in one line. Contributors have no page search. For
  contributors, the accuracy panel folded, its summary the estimate and the catch rate.
  Admins get **Open a page**, folded, to reach a page out
  of the queue's priority order, such as a Volume II page for a practice set (sets pair a
  Volume I page with a Volume II page; maintainer, 2026-12-21): a PDF page, a printed page number or a section title
  (`GET /api/pages?q=`), each match (20 at most) with its section and its state (a page
  closed to me says "not open to you", with its reasons, `claims.CLOSED_WHY`: requeued
  from me, a check of mine on it, its gold not typed, nothing to check this round); a free one has Open, which claims it (`POST /api/claims {page}`), and a refusal shows the
  server's reason beside the search;
- the page image is loaded once per claim, and two canvases are cut from it: the line
  image on top (the line's box alone, cut like the engines' crops), and below the actions
  the page around the line, with its box drawn: ctrl/⌘ + wheel or a trackpad pinch to
  zoom (a plain wheel scrolls the page), ± too, drag to pan, Esc or "line" to return to
  the opening view. The pinch arrives as a ctrlKey wheel in Chromium, Edge and Firefox;
  Safari's gesture events are handled too, not yet tried in Safari;
- the top bar's name goes home, as the Home button does; the bar shows "Line 8 of 64",
  the line id on hover (maintainer, 2026-12-15);
- each line's readings show above the box, numbered and shuffled, every differing span
  marked, under the caption "Machine readings. Press 1 or 2 (or click one) to copy it
  into the box. Highlights show …" (its keys following the readings shown; "Tap one" on
  a touch screen; for one reading, "Machine reading. Press 1 (or click it) to copy it
  into the box. Mistakes can be anywhere. …"), at 0.8 of the box's size; the box's
  placeholder is "Press 1 or 2, or type the line, then Enter to save" ("Type the line,
  then Enter to save" without readings or on a touch screen). Each reading has a colour
  (1 to 5 blue, purple, cyan, pink, lime) on its badge, its prefill button, and its row
  and the box's border while it is in the box (maintainer, 2026-12-15).
  **The whole-line confirm** (R1 design; maintainer, 2026-12-11; the rule of Part 2(a)
  said it is needed): a number key, a click on a reading, a prefill button (on a touch
  screen only) or ⌥/Alt + its number puts that reading in the box and saves nothing; the
  reading is lit in the list and its prefill button until the box is edited, and Enter
  (or Save) saves the line. Saved unedited it is that reading picked (`key`); edited, it
  is typed `text` (scored as any typed line). Enter on the readings saves the box too, and
  with the box empty says to put a reading there first. Any other key on the readings goes
  to the box, where the line is typed and Enter saves it. In the box a number key types its
  digit, except that a plain 1..n switches the reading in the box, as a click would,
  while the box holds a reading unedited, the caret at its end and nothing selected
  (maintainer, 2026-12-11): so `1`, `2`, Enter saves reading 2. An edited box, the caret
  elsewhere, a selection, or a digit above n types the digit. After
  a save on a package's last line, which stays on screen, the box is cleared, and on the
  queue a decision on its way holds off another until the next item shows, so a second
  Enter sends nothing more. The same confirm
  holds on pass A's lines, practice pages and the adjudication queue (a known-answer
  item and a real item alike). A save's `seconds` runs from the line shown to the save,
  so with the confirm it includes the reading of the box up to Enter;
- `CHAR_MAP` applies as you type, with a hint naming
  what the server would refuse after its fold (a mirror of `grabar_shared.text.fold`).
  Enter is blocked while the hint lists anything. The palette offers the Armenian marks
  ("Insert a character:");
- Enter saves and shows the next line at once. The save is queued in `localStorage`,
  per contributor, and retried on a network error, a 5xx or a 401; a pill turns green
  only when the server confirms. A refused save (403, 404, 409, 422) keeps its text and
  the reason on its line, red, until the line is saved again. Saves are never dropped:
  signing out with saves pending asks first and keeps them for the next sign-in. Two tabs
  share the queue under a Web Lock, and each redraws on the other's changes;
- **Misprint in the book** (Phase 12, "Typo in print"; maintainer, 2026-12-08; the panel
  2026-12-21): the screen says "misprint", the code and the API `typo`. "Misprint in the
  book?", a quiet link just under the box on the right, or ⌥/Alt+T (by `e.code`) opens a
  panel under the box: the box's words as chips, as `typos.tokens` counts them (a word
  of zero-width characters alone is skipped), then *As printed (stays in the box)* ⇄
  *Should be*, Mark and Cancel. It opens on the words a selection in the box touches,
  else the word the caret is in (not at the box's very end, where it sits after a
  prefill), else the one place where the box differs from the readings shown when it has
  at most `TYPO_PLACE_MAX` (3) words, else none, both fields empty ("Tap the misprinted
  word"); a mark's chip opens it on that mark. A click or tap on a chip chooses a word,
  a drag or shift+click several, ←/→ move and Shift+←/→ extend; a change prefills both
  fields again, *Should be* with what another reading has there when exactly the chosen
  words differ from it (a neighbouring word that differs never joins the guess), else
  the words. Mark is disabled while *Should be* reads as the print under the text rules
  (the fold, chapter numerals' case, the `՚ի` rule; said only once *Should be* was
  changed from its prefill), past the cap of 8 (unless the choice replaces a mark,
  "Replace mark ⏎"), across a split or join, or with a character outside the allowlist.
  An edited *As printed* replaces the chosen words in the box. Enter marks, Esc cancels
  (the caret comes back); marked, the focus is back in the box after the word, and Enter
  saves the line. Each mark shows as a chip, "Misprint: X → Y ×": its text reopens the
  panel, × takes it off. An edit of the box keeps a mark on its words where they still
  stand, or stand once, and drops it otherwise with a notice naming the word, and an
  open panel shows the new words, its choice kept where they still stand; a save checks
  the marks again first, so a stale mark never gets the line refused. Marks ride with a
  line saved done, in the queue and a refused save, and come back from the package (a
  reading picked with marks comes back prefilled). A reading is marked from the box:
  prefill it (⌥ + its number) first. A line with no mark sends nothing more; practice
  and the pick screen take no marks. On a touch screen no field takes the focus when the
  panel opens, its words name no shift+click, Enter or Esc ("(drag for several)", "Mark
  misprint", "Cancel"), the chips are at least 44 px, and a touch chooses on lifting or
  on its first sideways move (a drag), never on landing, so a scroll that starts on a
  chip changes nothing. The chips are a listbox with `aria-activedescendant` on the end
  that moves, and a mark's chip is in the Tab order;
- ↑/↓ move between lines; at either end they (and Back/Next) do nothing, so unsaved
  text in the box stays. Illegible, Bad crop and Unlisted character, under "Having
  trouble?", save the line with that status, and are grey until the line's latest save
  has theirs, then red (maintainer, 2026-12-15); Can't finish waits for pending saves,
  then releases the page. A 429 is retried like a 5xx;
- the end-of-page reveal waits until every line is confirmed: lines done, time taken, and
  each hidden error found or slipped by, with its line's place on the page ("line 71 of
  92") and image, the planted change and what to look for; on one I marked as a misprint
  in the book, a hint: check the page before marking a misprint;
- home lists every page I finished that I can still correct, and the 50 others I finished
  most recently, and says how many earlier ones aren't listed (D5, D6): the latest first,
  the first tagged "Last finished", or **Page order** (by the printed number, then the PDF
  page); a find box takes a PDF or printed page number; ten to a page. Each row is one
  button, "Page 583 · printed 579 · finished today, 12:15 PM · ● can correct" (or
  "○ closed"), named in full for a screen reader, to the page's results (its reveal
  again), which have **Correct this page** while I can still correct it (it opens the
  page) and otherwise say it is closed. Before my first labeling on a device, a pop-up tells me
  once that pages hold planted errors (closed with ×, Got it or Esc; `labeler.told` in
  `localStorage`). While it shows, the page behind it is `inert`, so Tab can't reach the
  readings;
- there is no link to report a correction on one of the page's other lines (outside the
  package; maintainer, 2026-12-06): "don't see how you would spot a mistake on another
  line if the transcription is not shown". The report route stays on the server; admins
  correct any line from the admin page (Correct a line), or mark it Not text;
- trusted labelers get "Decide changes" (the adjudication queue on the same screen, with
  the same confirm, and a decision's `seconds` from the item shown to Enter), which
  lists the words the change's contributor marked as a misprint in the book, and the
  readings that have them. Set back to contributor mid-queue, a decision or the next item
  is refused (403) and the screen goes home saying why.
- **Practice** (Phase 12, "Contributors"; maintainer, 2026-12-07): a contributor whose
  `/api/me` has `practice` (trust `practice`; never an admin) gets a practice card on
  home instead of the dashboard and Continue labeling: start, continue or retry
  "practice page k of n" (`POST /api/practice`). The page opens on the label screen with
  its readings, prefill buttons, box, palette and context view, a "Practice page 1 of 2"
  banner (and "second try" on a retry) with "Your first save on each line is scored. Then
  you'll see the answer.", and no Can't finish. A line shown blank has no
  readings. A save waits for the server (no queue; one that may not have arrived is
  sent again with the same `client_id`). A first save that is right (it matches the key
  and no plant slipped by) goes straight on to the next line, or to the result after the
  last, with "✓ p530.007 right" beside the progress for a moment. Any other save keeps
  the line, with its feedback under the box: right or not, the save and the key with
  every difference marked (`marks.js`, `withMarks`: a substitution on both sides, a
  letter left out as a caret ‸ at its place in the save, a letter the save has extra
  struck through, with a caret in the key), a line listing them in words ("2
  differences: word 2, ե where the key has է; word 3, ո missing."), and the line's
  planted mistake, found or slipped by, with the change and its note. Only a line's
  first save is judged; a later one is allowed and says it isn't judged. A pill is green
  when the first save was right, outlined red when not. "Next line" (or Enter on the
  line left unchanged) goes to the next line without a save; once every line has one,
  "See the result": "N of M lines right the
  first time; planted mistakes found X of Y" (Y: the page's scored plants), the plants as
  the reveal shows them, and the way on: real pages after the last page is passed (Start
  labeling claims one), the next practice page, one retry of a failed page with the
  plants moved, or after a second fail "the maintainer will be in touch", which is then
  all home shows. A page that ended before its result showed (a reload) is offered on
  home until it is seen (`labeler.practice.result.<uid>` in `localStorage`). A save
  refused with 409 (the page stopped by a trust change) goes home and says why. A paused
  contributor's home shows only "Your labeling is paused"; an admin's home is never the
  practice card, whatever their trust;
- **The accuracy panel** (admins, on the admin page's Overview since 2026-12-23, D3,
  `web/accuracy.js`; maintainer, 2026-12-08) shows
  `GET /api/admin/accuracy`: the book's lines right (point estimate; while it is missing,
  the machine draft's, marked "≈" and labelled rough) and right at least
  (the 95% bound, at complete looks only), the catch rate, a pie of the kinds of line with
  a table naming each slice, the estimate per group, the team's lines to each release
  bar with what the projection assumes, and why any number is missing. Plain SVG, no
  library; the slices take the dark categorical palette's first seven colours in a fixed
  order;
- **The admin page** (`web/admin.html`, `admin.js`, `admin.css`; maintainer, 2026-12-07;
  the UX redesign, 2026-12-23: D2, D7, D9, D10) shows one view at a time by the URL's
  hash, under a sticky section nav with counts (the one shown `aria-current`, the title
  naming it, the focus on its heading after a change): **Overview** (`#overview`: a few
  key numbers, then folded sections, "Needs your attention" open (`GET
  /api/admin/queue`: each line with when, why, who saved it and its text, newest first),
  the catch rate, Both readings wrong and the accuracy panel), **People** (`#people`;
  `#people/<id>` one person), **Alerts**, **Plants**, **Typos** (loaded when the view
  first opens) and **Tools** (the snapshot, Correct a line). The numbers still come from
  one `GET /api/admin/stats`: the catch rate per stratum and pooled with α editable
  (the plan's α per look by default), the **Both readings wrong** tile (R1 design, Part
  2(a): the shared plants undone of those scored, the limits and the rule's reading), a
  row per contributor with their trust, the agreement version they accepted (with when
  and their credit choice) and decisions (a table that scrolls sideways, the name column
  staying put), every
  alert and every scored plant with the planted change marked as the reveal marks it (a
  practice plant shows "practice, attempt N"). Alerts are grouped by person and kind, on
  by default ("plant misses ×19, since …"; untick Group repeats for each), with Who and
  Kind filters; plants have Who, Result and Source filters; both page 25 at a time (plants
  10 on a phone), and on a phone Alerts, Plants and Needs your attention show one card per
  row. A name (in the table, an alert or a plant) opens that person (`#people/<id>`; the
  old `#c<id>`, which the alert emails link, becomes it): every number of theirs as a
  list, links to their alerts and plants (the views filtered to them), and their trust: the state
  and since when, a control to set practice, trained or paused with a required note
  (`POST /api/admin/contributors/{id}/trust`), which asks first when the person holds a
  page the change would release (the question names the claim held when it opens: a page
  claimed while it is open is released unnamed), and no control on an admin's row; beside
  it the role control (R1, maintainer 2026-12-11): contributor or trusted labeler, with a
  required note (`POST …/{id}/role`), what the maintainer judges by (pages done, plants
  caught, gold agreement, decisions; not a gate), and none on an admin's row; the
  trust changes and the role changes, who made each and their notes; and
  their practice attempts, each with its lines not right the first time beside their key
  and its plants (`GET …/{id}/practice`). Below, **Correct a line** (the way a practice
  key is fixed at its source, by a report and then a decision, before its page is
  promoted): a line by its id (`GET /api/admin/typos/lines/{line_id}`) with its crop, status and final
  text, and a box with that text to correct; "Report the correction" sends it
  (`POST /api/admin/lines/{line_id}/reports`), and the admin decides it on the pick
  screen (Decide changes). A typo in the print is entered as printed, then judged a typo
  under Typos marked. Then **Typos marked** (`GET /api/admin/typos`; those not yet
  judged ten to a page, the judged in a folded section below them):
  each place with its line cut from the page (`GET /api/admin/pages/{page}/image`,
  `lines.js`), the final text with the place marked, each intended reading and who gave
  it, and the verdict; a form gives one (what was meant, the class of a typo, a "Public
  note (published in typos.jsonl)", and Typo, Not a typo or Misread, which asks first).
  A line with a change waiting for a decision has its form disabled. Any live line can be judged
  by its id (`GET /api/admin/typos/lines/{line_id}`): click a word, shift + click to take
  the words up to another. It signs in through `auth.js` like the
  screen: Firebase keeps the sign-in per origin, so sign in on `/` first (locally, the
  dev stub's id); a non-admin is told the page is for admins (403). The top bar links it
  for admins.
- **The font** (maintainer, 2026-12-06): Noto Sans Armenian v2.008, bundled as
  `web/fonts/NotoSansArmenian-v2.008.woff2` (the variable `wght` 400–700 font,
  14,544 bytes) with its licence `web/fonts/OFL.txt`, so every reader sees the same
  letters. Source: <https://github.com/notofonts/armenian/releases/tag/NotoSansArmenian-v2.008>,
  `NotoSansArmenian-v2.008.zip` (sha256 `eab89b99e134177ca6a3f9f0412a7cb812aafceb13175d686b4c45cb237f64ac`
  as downloaded; the release publishes no checksum), its
  `NotoSansArmenian/unhinted/slim-variable-ttf/NotoSansArmenian[wght].ttf` converted with
  fontTools (`TTFont(path)`, `flavor = "woff2"`, `save`). It covers the Armenian block
  only (`unicode-range`); digits and Latin punctuation come from the system font.
  Firebase Hosting serves `/fonts/**` with `Cache-Control: public, max-age=31536000,
  immutable` (the file name carries the version) and the CSP has `font-src 'self'`.

## Deploy

Cloud Run behind Firebase Hosting at `ocr.andylitalo.com` (`docs/phase_12_hosted_labeler.md`,
"Cloud" and "Deploy"; the one-time setup is there). From the main checkout, at
`origin/main`, with a clean tree:

```sh
D="uv run --extra dev python -m labeler_app.deploy.deploy"
export LABELER_CONTACT_EMAIL=…   # the maintainer's address (app and all need it; never committed)
$D check                  # the gcloud and firebase logins, and each resource the deploy reads
$D all                    # app (Cloud Run), hosting, then the smoke checks
$D app --dry-run          # print the gcloud command and build the folder; deploy nothing
$D smoke                  # health, 401s (/api/me, /api/admin/stats, /api/agreement), the CSP on / and /admin.html, their JS modules (200, a JS type, nosniff), the web config
$D images BUNDLE dev/kraken_review/data   # the bundle's page images, create-only, md5-checked
$D db -- init-db          # any labeler.cli command on the cloud database
$D db -- add-contributor UID Andy --role admin
$D db -- load-practice ../grabar-ocr-private/transcriptions --pages 497,610
$D db -- trust UID trained --note "…"
```

- **A schema change** reaches the cloud database through `$D db -- init-db`, before
  `$D app`, so the revision still running must work on the new schema until `app`
  replaces it. The schema is idempotent and, since practice and trust, only adds (new
  tables, new columns with defaults; `test_the_schema_applies_over_a_database_holding_work`
  applies the be9e295 schema with work in it, then today's, twice). The book key
  (`docs/backlog/second_book.md`, step 1) also changes keys: `page` and `practice_page`
  become `(book, page)` and the foreign keys follow, and the new `book` columns tag the
  rows already there `tonatsoyts`, then lose their default: every insert names its book.
  A revision from before the book key names none, so its inserts are refused on this
  schema, a page-less alert's too (`alert.book` is `NOT NULL`;
  `test_the_revision_before_the_book_key_can_no_longer_insert`). So the deploy
  that drops the defaults comes after the book key's own: that one kept them for the
  revision it replaced, and this one runs only once the book key's revision is the one
  running, never in the same deploy. The schema takes its locks with `lock_timeout` 5 s,
  so an `init-db` behind live claims fails and changes nothing rather than stalling the
  app; run it again. The order: `init-db`, then `app`, then `hosting`.
- **A paused practice page and a rollback.** The `paused` attempt state (BA-11) comes with
  the book table's `init-db`. A revision from before it never writes `paused`, but it
  reads a paused page as done and never judged, so its set would wait with no verdict.
  Once the old revision is the one serving, stop them, as no try, so that a page paused
  until the moment it took over is caught too:
  `UPDATE practice_attempt SET state = 'stopped', ended_at = now() WHERE state = 'paused'`
  (psql through the Cloud SQL proxy). Run before the rollback as well, it only stops them
  sooner; the run after it is the one that counts.

- Every command checks its logins first. `gcloud` and `firebase` sign-ins last about a
  day; an expired one stops the command before it changes anything, names the login to
  run (`gcloud auth login`, `firebase login --reauth`) and exits 2.
- `app` builds the container (`deploy/Dockerfile`: only the labeler and `grabar_shared`)
  from `git archive` of HEAD with `gcloud run deploy --source`, as the build account
  `labeler-build`, and runs it as `labeler-run`: 1 vCPU, 512 MiB, 0–2 instances, the
  Cloud SQL connection, `PGPASSWORD` from the secret `labeler-db-password`, and the
  revision labeled with the commit. A failed deploy leaves the old revision serving.
  It passes `LABELER_CONTACT_EMAIL` from the deploying shell to the service (in the
  env-vars file, written to a temporary folder and never printed), and stops before
  anything else when it is unset or not an address: the service wouldn't start without it.
- `hosting` deploys `web/`, `firebase.json` and `.firebaserc` as committed at HEAD
  (`git archive` into a temporary folder, never the working tree); it needs the service
  to exist.
- `db` runs `python -m labeler.cli` through the Cloud SQL Auth Proxy (`brew install
  cloud-sql-proxy`; it signs in with your gcloud login, not Application Default
  Credentials) with the password from Secret Manager. It refuses `dev-db`, `--dev-seed`,
  `LABELER_AUTH=dev`, and a taken 127.0.0.1:5434. The book seed's `load` needs the
  maintainer's yes.
- **The alert policy** (`deploy/alert_log_policy.json`) is not part of `all`. Its email's
  subject is the alert's `summary` ("labeler: Andy (contributor 1) missed 3 of the last
  6 plants — p521 (printed 517)"; `claims.alert_summary`), and its body links to the
  person's report on the admin page (`admin.html#c<id>`). A change to the file reaches the
  live policy with `update`, which replaces the whole policy with the file's, so the
  channel is set again on the same command:

  ```sh
  P=grabar-ocr
  POLICY=$(gcloud monitoring policies list --project=$P \
    --filter='displayName="labeler: an alert for the maintainer"' --format='value(name)')
  CH=$(gcloud beta monitoring channels list --project=$P \
    --filter='displayName="Maintainer"' --format='value(name)')
  echo "$POLICY" "$CH"      # check: one name each, before the update
  gcloud monitoring policies update "$POLICY" --project=$P \
    --policy-from-file=labeler_app/deploy/alert_log_policy.json --set-notification-channels="$CH"
  gcloud monitoring policies describe "$POLICY" --project=$P \
    --format='value(documentation.subject,notificationChannels)'   # the subject and the channel
  ```

  Deploy the app (`$D app`) before applying the policy: until the running revision writes
  `summary`, subjects come out as a bare "labeler: ". The subject is cut at 255 bytes
  after the variables are filled in; a summary is one sentence of about 70–130
  characters, the first name capped at 24 characters. Each distinct summary is its own
  alert, within Cloud Monitoring's log-based caps
  (https://docs.cloud.google.com/monitoring/quotas: 20 alerts per policy per day, 20
  notifications per day, 2 new alerts per minute), so the admin page's alert list, not
  the email, is the complete record.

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

**Recommended:** `postgresql-binaries` with a ~20-line fixture in `conftest.py`. From Python
3.12 it replaces `pgserver`: one dev dependency, no Docker, no system install, a real
server, so the race tests run as now. Tried 2026-12-04 on Python 3.13 (macOS arm64):
`initdb`, `pg_ctl start` and a psycopg connection to PostgreSQL 18.6 worked. Its risk is
a single maintainer. The fallback is the same fixture pointed at a `pg_ctl` on PATH,
which `pytest-postgresql` also uses. Not switched yet. The plan (maintainer, 2026-12-04;
issue #86): `postgresql-binaries` needs Python 3.12 or later while the main checkout's
`.venv` is 3.11, so until the project moves to 3.12 both sit behind environment markers
with the same fixture: `pgserver` below Python 3.12, `postgresql-binaries` from 3.12.
