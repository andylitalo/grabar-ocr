# Region-keyed data: plan for the book-wide OCR run

**Status:** planned 2026-11-13 (maintainer); migration steps 1–5 on `main` 2026-12-03
(code #51 and #59; #52, merge commit `da7ca21`: the converted data, step 4b's move of the
answers to `grabar-ocr-private` and step 5); step 6 on `main` (#75, 2026-12-03); the
book-wide run done 2026-12-04 (#90; "The book-wide run's driver" below)
· **Do before:** the book-wide OCR run (`docs/phase_11_ocr_comparison.md`, "Where this stands")

## Why

Today every crop, prediction, transcription and sample pick is keyed by a line's *name*:
a baseline key (`p520~line_013`) before the page is verified, a line id (`p520.013`)
after. Names change when a page is verified or re-verified, so `dev/line_review/migrate.py`
has to rename every file that uses them, judge which lines changed shape, and delete what
no longer fits. That code is the riskiest in the line-review tool (the PR #2 reviews found
data left behind or moved onto the wrong line).

The book-wide run multiplies the data (about 14k lines × every engine and prompt version,
stored in GCS with a manifest, where a rename is a copy), and a later layout model would
add a second layout of the same book. Both are simpler if the data is keyed by **what
was read**, the exact area of the page image, instead of by a name.

## The design

```
layouts/<layout_id>/page_520.json   the lines of one segmentation, in reading order:
                                    [{"id": "p520.013", "region": "p520/5ca6df5c851878ef", ...}]
regions/page_520.json               region id -> boundary, every region ever made, append-only
                                    (data on a reshaped line's old region keeps its shape)
crops/<region>.png                  one crop per region
predictions/<engine>.json           {"lines": {region: text}, "settings": ...}
transcriptions/<task>/page_520.json {region: {text, status, by, at, typed_as: "p520.013", prefill}}
```

- **Region id** = `p<page>/` + `layout.geometry(boundary)`: the sha256 of the boundary
  with every coordinate exactly as stored (nothing rounded; maintainer, 2026-12-01:
  14% of the coordinates have fractions, many at `.5`; only `-0.0` is read as `0.0`, so
  one shape never gets two ids), first 16 hex characters. A
  region never changes and is never renamed. It is computed in Python only, when a line
  is materialized; the stored `region` is authoritative and is never recomputed
  elsewhere. Transcriptions store a coarser fingerprint (`geometry`, rounded to whole
  pixels), so the migration finds each one's exact shape before keying it.
- **Region store** (`data/regions/page_<N>.json`, maintainer, 2026-12-01): the boundary
  of every region ever made, append-only, written when a page is verified
  (`storage.write_verified`) and by the migration. A layout file is rewritten when its
  page is re-verified, so a reshaped line's old boundary would otherwise survive only in
  git history; the store keeps it, so data on an old region can still be cropped and
  matched by overlap. It duplicates the current layout's boundaries (about 4 MB) so that
  "every region named anywhere is in the store" is one lookup and one test
  (`tests/test_region_store.py`).
- **Layout** = one complete segmentation of the book: the reviewed one (`review-2026`,
  today's `data/verified_lines/`), or a later model's. It owns reading order and line
  numbers, so `p520.013` is an attribute of a line in a layout, not a key of the data.
- **Data is looked up through the layout:** `layout.lines(page) -> [(id, region)]`, then by
  region. A line whose shape didn't change keeps its region, and its data is found with
  nothing moved. A reshaped, split or merged line has a new region with no data yet: it
  shows as untyped and un-OCR'd, which is what migrate does today by hand.
- **Correctors** (`corr-*`) read a whole page, but a line's own readings are their input,
  so their output is keyed by region like any engine's: an unchanged line keeps its
  correction when a neighbour changes, and a new region is corrected when it has none.
  Each correction also records the page's region list it was made with (the hash of its
  regions in reading order), so a later analysis can tell which corrections saw a different
  page; existing corrections are never replaced or deleted (maintainer, 2026-11-13: the
  scores must not move).
- **Nothing is overwritten.** The same line in two shapes is two regions and two crops;
  the same shape under two names (`p520~line_013` and `p520.013`) is one region.

Settle before building:

- **Hash input.** Hash the boundary in the coordinates the verified lines use (render
  pixels, exactly as stored) and record the render's resolution in the layout file and
  the region store; if the renders are ever
  remade at another resolution, scale to the recorded one before hashing, or every region
  changes. The hash depends on the polygon's vertex order, which the materializer fixes;
  if that ever changes, version the id (`p520/g2:…`).
- **One-pixel edits** make a new region. That's correct (the crop changed); the prefill
  below carries a transcription over.
- **Unused regions** (from old shapes) stay in the files. They're small; prune them only if
  it ever matters, by dropping regions no kept layout uses.
- **Sample picks** say which line was sampled, so they need to follow an edited line:
  key them by region with `id` as an attribute, and map a pick on a retired region to its
  successor by overlap (as below). This is all that's left of `migrate.py`.

## Migration (one-time, at the start of the book-wide run)

Starting state: the layout review is done, and every step of Phase 9's "After the gate"
has run: `migrate repair`, retyping, the re-run, and the strata. All data is keyed by
line id.

1. **Score first.** `uv run python -m dev.ocr_eval.ceiling score`; keep
   `reports/phase11_ceiling.md` as the reference (v4 + `՚ի` rule: 96.3% on 163 lines, the after-gate
   re-score on the recomputed strata, committed 2026-11-30; the score here must match it). Also record every reading in
   every predictions file, from `lines` and `stale`, as the reading inventory for step 4.
2. **Give every verified line its region.** A script adds `region` to each line of
   `data/verified_lines/page_*.json` (computed from the boundary; no review), and
   `materialize.verified_record` writes it from then on. These files become layout
   `review-2026`.

   **2b. Fill the region store** with every line of the layout and the shape every
   transcription was typed on (found among the page's baseline and every committed
   version of its verified file, by its rounded `geometry`; refuse if one is found
   nowhere or twice).
3. **Convert the data, offline, rename only** (one script, one data commit):
   - **predictions** (`data/ocr_predictions/`, test set and ceiling): id → its line's region.
     `repair` already set aside predictions of lines whose shape changed (each file's
     `stale` section), so each remaining one is of its line's current region. Stale
     entries carry no shape, so they convert to `{old key: …}` history and stay unscored.
     Every stale entry keeps all its fields (`text`, `reason`, `replaced_by`, `at`,
     `predicted_before`, and `settings` where present), along with the file's
     `stale_settings`. A file's `no_reading` section (lines an image-only corrector was
     asked for and gave no usable reading, `correct.py`) converts like `lines`: id → its
     line's region, each entry kept whole (`reason`, `text`). Left on old ids, the
     consensus would read those lines as not run.
   - **transcriptions**: each record is keyed by its own `geometry`, not by the line's
     current one, and keeps the id as `typed_as`. A record typed on a shape edited since
     keeps its true region, so the current layout doesn't find it; it becomes a prefill
     candidate instead of a silent mismatch. Stale records (`stale/`) convert the same way.
   - **sample picks**: `{"region": …, "id": …}`, and the same for `selected` (picks a
     rule chose, left out of estimates by `ceiling.random_picks`). `dropped` keeps its
     ids: those lines were removed.
   - **pick lists** (`data/transcriptions/<task>/lines.jsonl`, the `/pick` page, e.g.
     `gpt-check`): `key` → `region`, the line's region in the layout.
   - **confidence records** (`data/ocr_predictions/<set>/confidence/*.jsonl`, since
     2026-11-30): id → region, like the predictions. They sit in a subfolder, so
     `migrate repair` and the `*.json` readers don't see them. Each record carries the
     `text` it was read as, so a record whose line changed shape is found by comparing it
     with the predictions file (`confidence.mismatches`), not by its key. Convert only the
     matching records and drop the rest; they can be re-read for free (deterministic,
     local engines).
   - **crops**: not converted; re-export them under region names (they cost nothing).
   - Refuse to finish if any key maps to no region or two keys map to one region with
     different values.
   - **File format.** Every file is rewritten here anyway, so this is the cheapest moment
     to move committed outputs to AGENTS.md's one-record-per-line text format (today
     each prediction file is indented JSON, and a stale entry or transcription spans
     several lines). Decide before writing the script. If the format changes, change
     only how the files are written, not any value, so step 4's checks still compare like
     with like.
4. **Check the conversion** before committing it, and before anything in step 5 changes:
   - **Scores:** re-run the score through the new lookup. Every number in the reference
     report must come out the same (same lines, same results). A difference means the
     conversion is wrong; nothing else changed. Do this with today's scorer: the paired
     bootstrap (deferred fixes, below) moves every interval and would hide a conversion
     error, so it comes after.
   - **Readings:** every reading in step 1's inventory is still present after the
     conversion, live or in `stale`, with the same text. Scores don't read `stale`, so
     only this check covers it.

   **4b. Move the answers to private storage** (maintainer, 2026-11-17;
   `docs/phase_12_hosted_labeler.md`, "Where the data lives"). The repo is public, and the
   hosted labeler reuses these lines as gold. After step 4's checks pass, move the converted
   `transcriptions/` (ceiling, test set, `stale/`, sample picks) to the private repo
   `grabar-ocr-private`, cloned beside this one, and make the transcriptions path
   configurable. Re-run step 4's score from the new path: it must match. Commit the removal
   from this repo on its own; older commits keep the files (accepted). Not before this step:
   during the review, `migrate repair` rewrites these files in place. Not much after it: the
   labeler's seed script refuses to run while answers are still in the public tree.
5. **Switch the readers and writers.** Runners (`run_*.py`, `common.py`), `score.py`,
   `ceiling.py`, `correct.py`, `consensus.py`, `routing.py`, `rules.py`, `confidence.py`,
   `export_crops.py` (crops named by region), the transcription endpoints and the `/pick`
   page with its pick lists look lines up through
   `layout.lines(page)` and read and write by region. The book-wide outputs go to GCS
   with a manifest of path, sha256, layout id, engine settings and date
   (AGENTS.md, "Data storage"); set that up first ("Book-wide outputs: GCS and a
   manifest", below).
6. **Retire the renaming in `migrate.py`.** Keep only the pick follow-up from step 3's
   design and the stale prefill below, and take the transcription lock in its writes.

### Where the migration stands (pick-up note, 2026-12-03)

Steps 1–5 are on `main` (#52, `da7ca21`, 2026-12-03). Of the items under **Next**, at the
end of this note, step 6 (#75) and the fallback lines (#74) are done, and the book's crops
were re-exported at the book-wide run (2026-12-04). The test set's crops (`export_crops`)
are still to re-export before its runners run again. The step notes below record each branch as it was built; all of it
merged in #52. The one-time commands, from the repo root (all done; `inventory` refuses
region-keyed files, so don't run them again):

```
uv run python -m dev.line_review.rewrite_verified   # step 2 (done: format-only, added region)
uv run python -m dev.ocr_eval.region_keys inventory # step 1: runs/region_keys/inventory.jsonl
uv run python -m dev.ocr_eval.region_keys regions   # step 2b: layout + typed-on shapes into the store
uv run python -m dev.ocr_eval.region_keys convert   # step 3 (idempotent)
uv run python -m dev.ocr_eval.region_keys check     # step 4: exit 0 only if all three checks pass
```

- **Step 1.** `ceiling score` reproduced `reports/phase11_ceiling.md` exactly (only the
  `Generated` line differs). The inventory holds 212,038 readings (`lines` and `stale`)
  from 24 predictions files; it is scratch (`runs/`, ignored), remade before each
  conversion.
- **Step 2.** `materialize.verified_record` writes each line's `region` and the page's
  `render` size (`{"width", "height"}` from the baseline: the pixels regions are hashed
  in). `rewrite_verified` rewrote all 191 pages, format only (ids, order and geometry
  unchanged), and `test_verified_lines_reproduce` passes. The rewrite ships with the code
  PR, since the reproduce test needs the two together, and so does the region store of
  the layout's lines (`data/regions/`), which `tests/test_region_store.py` checks
  against the layout. That rewrite filled the store because it rewrote every page:
  `rewrite_verified` adds a page's regions only when it rewrites the page's file, and
  skips a file that is already current. Since every page is current now, it adds
  nothing; to refill a missing or partial store, run `region_keys regions`, which adds
  every line of the layout and every typed-on shape and is safe to repeat. `dev/line_review/layout.py`
  holds the region id, the store, `layout.lines(page) -> [(id, region)]` and the
  `review-2026` layout.
- **File format (maintainer, 2026-12-01).** JSON, one record per line, the same as
  `data/verified_lines/`: every file stays one JSON document, so readers keep `json.loads`
  and values and nesting are unchanged (not JSONL; the GCS outputs needn't match).
  Transcription records drop `geometry`, which the region key holds after the slash.
  Every writer of these files (the runners, `confidence.write`, the transcribe page,
  `migrate`, `materialize` and `region_keys`) goes through `dev/line_review/jsonfmt.py`,
  so the next write of a converted file changes only the records that changed
  (`tests/test_jsonfmt.py` checks the writers and every converted committed file).
- **Step 2b.** `region_keys regions` stored the 14,709 lines of the layout and found the
  exact shape of all 127 stale transcriptions outside it, each exactly once (122 on the
  paddle-filled baseline, 5 in an earlier version of the page's verified file); every
  live transcription's shape is its line's current one.
- **Step 3.** `region_keys convert` works over every predictions file it finds, so new
  `corr-*` files convert the same way. The rebuild on `main` `3bed653` (#52, 2026-12-02)
  converted 32 predictions files (24 ceiling, 8 test set), 375 transcriptions (206
  ceiling, 12 test set, 157 `gpt-check`), 127 stale transcriptions, 524 picks (492
  ceiling, 32 test set) plus the 8 `selected`, the 157-line `gpt-check` pick list (#59)
  and 984 confidence records (none dropped: all match their predictions file). No key lacked a
  region and no two keys shared one: `migrate repair` had already set aside every reading
  and transcription of a reshaped line, so each live transcription's `geometry` was its
  line's current shape. Some stale transcriptions are on baseline keys
  (`p467~line_061`); their shapes are in the same render pixels, so their regions are
  real ones. Stale predictions keep their old keys, as planned. `no_reading` (image-only
  correctors) is renamed, inventoried and checked like `lines`.
- **Step 4.** `region_keys check` scores the converted ceiling data through the layout
  with today's scorer (`ceiling.report`, split out of `ceiling.score`): every line of the
  reference report matches (v4 + `՚ի` rule 96.3% on 163). Every reading of the inventory
  is present, live or in `stale`, with the same text, every stale entry with all its
  fields, and no reading was added. Every region named anywhere (the layout, predictions,
  confidence records, transcriptions, stale transcriptions and picks) is in the region
  store under its own boundary's id. An independent comparison found the transcriptions,
  stale transcriptions, picks and readings equal to the earlier conversion apart from the
  region keys.
- **The tools switched with the data.** `ceiling`, `score.py`, the runners
  and `correct.py`, `confidence.py`, `routing.py`, `rules.py`, `consensus.py`,
  `export_crops.py`, the transcribe page and `/pick` read and write by region since #52,
  which merged the data with step 5, so `main` never held files its tools couldn't read.
  `migrate repair` is still id-keyed (step 6).
- **The data PR (#52).** Built by rebuilding, never rebasing (`inventory` refuses
  region-keyed files): `ceiling score` first (it must reproduce the committed report
  apart from `Generated`), then `inventory`, `regions`, `convert` and `check` (exit 0).
  Built on #59 (`3bed653`): data commit `3a5c417`. `reports/phase11_consensus.md`,
  which `check` doesn't cover, was compared by hand through the layout and matched (its
  token columns need the same local token log on both sides). A rebuild on `c3e1a9e`
  came out byte for byte the same, so `main` was merged into the branch rather than
  rewriting the branch that step 4b and the step 5 PRs were stacked on. On the merged head (`e4d2a31`)
  with step 5's tools: `check` exit 0, and `phase11_ceiling.md`, `phase11_consensus.md`
  and `phase11_routing.md` regenerate unchanged apart from `Generated`.
- **Step 4b.** The answers (ceiling, test set, `gpt-check`, with `stale/`, sample picks and
  pick lists: 281 files) are byte for byte in `grabar-ocr-private/transcriptions/`, and
  `data/transcriptions/` is gone from this repo (its own commit; `.gitignore` now excludes
  it). `tr.TRANSCRIPTIONS_DIR` is `<private>/transcriptions`, `<private>` being
  `GRABAR_OCR_PRIVATE` (a relative path is taken from the repo root) or
  `../grabar-ocr-private`; `region_keys`, `confidence`, `migrate` and the `/pick` page use it.
  When the private checkout is missing, the tools refuse (`tr.transcriptions_dir()`)
  instead of seeing no answers and writing a fresh tree outside the repo.
  From the new path `region_keys check` gives the same output (exit 0, the score through the
  layout matches the reference), and the id-keyed `ceiling score` writes the same report as
  from the old path (it matches no typed line until step 5). The answer files' format tests
  skip when the private checkout is absent, and the region-store test then checks only the
  regions the public data names. The private answers are the converted files of data
  commit 3a5c417, byte for byte.
- **Step 5a, the readers (branch `feat/region-readers`, 2026-12-02).** The seam:
  `layout.region_of` resolves a line id to its region through `layout.lines(page)`;
  `transcribe` looks transcriptions up by region (a line id through the layout; `save_line`
  stores `typed_as` and refuses a key the layout lacks, so a line reshaped since it was
  shown can't be saved onto); `common._write` stores `lines` and `no_reading` by region
  (refusing any other key), `common.by_id` reads a section back by line id, and crops are
  `<crops>/p520/<geometry>.png` (`common.crop_path`). A crop named by line id is never
  read as a region: it shows the line as it was when exported (307 of the ceiling set's
  Oct 8 crops no longer match their line's shape), so the runners refuse a crops dir of
  only those. `ceiling` (score, sample, restrata, export), `score.py`, `consensus` and
  `routing` read through the layout by line id; `typed` and `rules` needed no change.
  Regenerated on the region-keyed data, `reports/phase11_ceiling.md`,
  `phase11_consensus.md` (same token log on both sides) and `phase11_routing.md` match
  the committed ones apart from `Generated`, and `restrata` changes nothing.
  `reports/phase11_ocr_comparison.md` (the test set, 2026-10-05) is stale: the scorer
  finds 3 common lines now, not 12, and the id-keyed scorer on `main` gives the same
  report, so the layout review moved it, not the conversion; it isn't regenerated here.
  Still id-keyed here: `app.py` (switched in step 5c, below),
  `migrate.py` (step 6), and the runners, `correct.py`, `confidence.py` (its crop tests
  are strict xfails until it names records by region) and `export_crops.py`, which other
  sessions switch from this seam. Then, as its own commit, the deferred common-lines table
  in `ceiling.score` (below, "Fixes deferred"); the main table is unchanged. #52 and this
  branch reach `main` only with the `app.py` switch.
- **Step 5b, the writers (branch `feat/region-writers`, off `feat/region-readers`,
  2026-12-03).** `confidence.py` keys its records by `region` (as the converted files
  already are; its crop tests run on a temp layout, the xfails are gone); `export_crops`
  writes the test set's crops by region through the layout; `correct.py` takes a page's
  lines from the layout, keyed by region, and its raw answers record the regions, ids and
  layout; `outputs.publish` stores readings by region and refuses a region that isn't a
  line of the page in `review-2026`. Read through the layout, the seven corrector files run on
  the whole sample are complete (resumed, they would send no page); the three partial
  3.1 Pro runs (base, v3, v5: 51 lines) would send all 103 pages, as before the switch. The runners already went through
  `common.run`. The deferred fixes below are done apart from showing fallback lines apart
  in the score. Still id-keyed then: `app.py` (step 5c, next) and `migrate.py` (step 6).
- **Step 5c, the app (branch `feat/region-app`, on `feat/region-readers`, 2026-12-03).**
  The transcribe page serves a line by id with the region the layout gives it
  (`GET /api/lines/{id}`), and a save or recheck sends that region back: a line reshaped
  since it was shown is refused (409, reload) instead of saved onto its new shape. New
  test-set picks name their region beside their id (ranked by id, as before), and a pick is
  missing when its region is no longer a line of the layout (reshaped, split or merged).
  `/pick` reads its list by region, shows the region's own crop from the region store
  (`/api/regions/p<page>/<geometry>/crop.png`, the shape its readings were made on) and
  stores the choice in the same write as the text; a region the layout no longer has is
  shown but can't be answered (409). Served through this branch, every pick's status,
  recheck flags and typed text (test set 32, ceiling 492) and every `/pick` answer (157)
  are the same as `main`'s id-keyed app on the id-keyed data. With it, the two deferred
  fixes below (the lock and the banner's pool). `ceiling restrata` holds the lock from
  reading the sample to saving it. `migrate.py`'s writes still take no lock (step 6).
- **Next** (none blocks anything today; do them before the book-wide run):
  1. **Step 6:** retire the renaming in `migrate.py` (keep the pick follow-up and the
     stale prefill), and take the transcription lock in its writes. Done when `migrate
     repair` on the committed data and the private answers changes no file, and tests
     cover the kept paths and the lock.
     **Built** (#75, 2026-12-03). `repair` renames nothing and touches no predictions or
     crops; `backfill` and `--previous` are gone (both judged shapes of id-keyed data).
     What it keeps, on pages whose layout record is current (not `resumed_at`): a sample
     pick on a region the layout no longer has follows its line id, to the id's new
     region or, for a retired id, the first live line in reading order reached through
     `superseded_by` (every level), recording `moved_from` (`{region, id}`, a new pick
     field); with no live successor, or onto a picked line, it goes to `dropped`. Its
     `selected` entry follows it, or goes with it. A transcription on such a region is
     set aside in `stale/` in the converted form (`region`, `typed_as`, `reason`,
     `replaced_by`, `at`, `record`), kept as a prefill candidate (nothing reads it yet);
     tasks with a pick list (`gpt-check`) keep their answers on their regions. Each
     task's pass reads the layout and its files under `transcribe.locked(task)`. On
     `main` `b07c0cc` with the private answers, `repair` prints nothing and changes no
     file. Decided (maintainer, 2026-12-03): the successor is found by line id and
     `superseded_by`, not by overlap (no IoU threshold); `moved_from` is added as
     `{region, id}` and `was` kept; pick-list answers stay on their own regions.
  2. **The last deferred fix:** show a corrector's fallback lines (OCR kept in place of an
     answer, the predictions file's `fallback` section) apart in the `ceiling` score.
     Done when `ceiling score` regenerates `reports/phase11_ceiling.md` with every
     existing number unchanged (no committed file has a `fallback` section yet), and a
     test shows fallback lines reported apart.
     **Built** (#74, 2026-12-03): a fallback line is
     scored on the OCR it holds, counted apart in coverage (`answered/typed + N fallback`),
     and listed in a "Fallback lines" section written only when a file has a `fallback`
     section. `ceiling score` on the committed data changes only the `Generated` line;
     `test_fallback_lines_are_scored_on_the_ocr_they_hold_and_reported_apart` covers it.
  3. **Before any runner or corrector runs again:** re-export the crops under region
     names (`common.crop_path`): `uv run python -m dev.ocr_eval.ceiling export` (every line
     of the book) and `uv run python -m dev.ocr_eval.export_crops` (the test set). The
     runners refuse a crops dir of only id-named crops. Local, free. The book's crops were
     re-exported at the book-wide run (2026-12-04, `dev/ocr_eval/README.md`, "The book-wide
     run"); the test set's are still to do.

## Book-wide outputs: GCS and a manifest (set up before the run)

**Decided** (maintainer, 2026-12-01; built in `dev/ocr_eval/outputs.py`; the book-wide
run publishes through it with `dev/ocr_eval/bookwide.py`, "The book-wide run's driver"
below). The test-set and ceiling files stay in git (from step 4b, in the private repo
`grabar-ocr-private`). The book-wide outputs (about 14k lines × every engine and prompt
version) go to a GCS bucket, tracked by a committed manifest that our own code writes.

- **Tool: our own manifest, not DVC.** It needs one module beside `common._write` and no
  new package (it uses `google-auth` and `requests`, already installed through
  `google-genai`; `pyproject.toml` now names `google-auth` directly). DVC's pull/push and cache would have to be bent to keep superseded
  readings, which are the point here.
- **Bucket:** `gs://grabar-ocr-outputs`, in project `grabar-ocr`, `us-central1`, Standard
  class. Uniform access control, public access prevention on, object versioning on. There
  is no lifecycle rule, so nothing expires. Soft delete keeps a deleted object
  recoverable (and billed) for 7 days, the default. Private, like the Phase 12 buckets:
  what is public goes out through releases.
- **Object paths:** `<layout>/<engine>/<settings id>/page_<N>/<sha256[:16]>.jsonl`, one
  page of one engine's readings. The file name is the content's hash, so a re-run with
  other settings, or with the same settings but new readings, writes beside the old file
  and never over it. Uploads are create-only (`ifGenerationMatch=0`), and the writer's
  service account has no delete permission. Versioning is a second net.
- **Page file:** a header line (`format`, `version`, `layout`, `engine`, `settings_id`,
  `settings`, `page`, plus any extra fields a writer adds, such as a corrector's region-list
  hash), then one `{"region", "text"}` per line, sorted by region. There is no timestamp in
  it, so the same readings always hash to the same path.
- **Manifest:** `data/ocr_outputs/manifest.jsonl`, committed and append-only. The first
  line is a header naming the bucket, then one record per line:

  ```
  {"bytes": 2113, "commit": "<git sha>", "dirty": false, "engine": "paddle-calfa-tiny",
   "generated_at": "2026-12-02T10:00:00+00:00", "layout": "review-2026", "lines": 31,
   "page": 520, "path": "review-2026/paddle-calfa-tiny/1a2b3c4d5e6f/page_520/….jsonl",
   "settings": "1a2b3c4d5e6f", "sha256": "<64 hex>", "supersedes": null}
  ```

  (Each record is written on one line; it's wrapped here.) `commit` is the code that wrote
  the file, read once per process; `dirty` says the working tree had changed or new files
  (the manifest's own files and gitignored ones don't count).
  **Superseded, not overwritten:** the newest record for a (layout, engine, page) is
  current. A newer one names the path it replaced in `supersedes`, and the old file stays
  in the bucket, listed and readable. Publishing readings identical to the current ones
  adds nothing.
- **Settings table:** `data/ocr_outputs/settings.jsonl`, committed: a header, then
  `{"id", "settings"}` per line, keyed by `common.settings_id` (the same 12-hex id
  `stale_settings` uses). An id is written once; the same id with other settings is refused.
- **Writers and readers:** `Outputs.publish` writes the page under `runs/ocr_outputs/`
  (gitignored), uploads it, then appends the manifest record, so a record always means the
  file is in the bucket. `Outputs.read` (and `fetch`, `verify`, `pull`) check the sha256
  of the local copy and of every download against the manifest, and refuse a mismatch.
  A bad download is never kept.
- **A failed upload doesn't stop a run.** The gcloud login lasts about a day, and a long
  run can outlive it. If an upload fails (an expired login, no network), the page stays
  in its local copy, is queued in `runs/ocr_outputs/pending.jsonl`, and the run goes on;
  later pages of the same engine and page number queue behind it, so records stay in
  order. `push` uploads the queue in order and appends the records (each `supersedes`
  the page's record current at that moment), and keeps whatever still fails. No record
  is written for a page until its file is in the bucket.
- **Locks:** one writer per (layout, engine) at a time: `common.lock` on that engine's
  local folder, which works like the lock on a predictions file today, so a runner can
  `common.hold` it for the whole run. Runs of different engines append to the one manifest
  at once: appends take an exclusive `flock` and wait for each other, and readers take a
  shared one. `common.py` is unchanged. These locks, the manifest and the local copy all
  live in one checkout, so **the book-wide run publishes from the main checkout only**,
  never from a worktree: two checkouts could each publish the same (layout, engine), and
  their manifests would fork (two records superseding the same one). Its manifest
  commits go straight to a data PR.
- **Credentials:** a service account `ocr-outputs@grabar-ocr.iam.gserviceaccount.com`
  with `roles/storage.objectCreator` and `roles/storage.objectViewer` on this bucket only
  (create and read, never delete or overwrite). The maintainer's gcloud login impersonates
  it through Application Default Credentials, so no key file exists. The login lasts about
  a day (see the Phase 12 smoke test). The paid calls keep their usage log as today.
- **Commands** (`python -m dev.ocr_eval.outputs`): `list` (current pages and lines per
  layout and engine, and the queue), `verify` (every record: known settings id, path matches hash,
  `supersedes` chain, file present and matching; `--no-download` skips the bucket),
  `pull <layout> <engine>` (download the current files), `push` (upload the queue). `OCR_OUTPUTS_BUCKET`
  (`gs://…` or `file:///…`), `OCR_OUTPUTS_DIR` and `OCR_OUTPUTS_CACHE` point a dry run
  away from the real bucket and `data/`.

### Cloud setup (done 2026-12-01)

```sh
P=grabar-ocr; B=gs://grabar-ocr-outputs; SA=ocr-outputs@$P.iam.gserviceaccount.com
gcloud storage buckets create $B --project=$P --location=us-central1 \
  --default-storage-class=STANDARD --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update $B --versioning
gcloud iam service-accounts create ocr-outputs --project=$P \
  --display-name="Book-wide OCR outputs (Mac runs)"
gcloud storage buckets add-iam-policy-binding $B \
  --member=serviceAccount:$SA --role=roles/storage.objectCreator
gcloud storage buckets add-iam-policy-binding $B \
  --member=serviceAccount:$SA --role=roles/storage.objectViewer
gcloud iam service-accounts add-iam-policy-binding $SA --project=$P \
  --member="user:$(gcloud config get-value account)" \
  --role=roles/iam.serviceAccountTokenCreator
gcloud auth application-default login --impersonate-service-account=$SA
```

The bucket's storage is pennies a month at this size (page files are a few kB) and falls
under the existing "grabar-ocr monthly" budget. If the name is taken (bucket names are
global), choose another and change `outputs.BUCKET`.

### Check before the run

A dry run on a few pages uploads, writes a manifest, re-downloads into a clean checkout
and scores the same as locally. It uses committed ceiling predictions copied to a tmp
dir, a manifest outside `data/`, and a layout id `dry-run`, so it leaves no record in the
committed manifest; the test objects stay in the bucket under `dry-run/`.

- **Rehearsed locally (2026-12-01),** with a folder standing in for the bucket: the 16
  committed ceiling predictions files, split into 1,960 page files over 183 pages, were
  published, re-read from an empty cache with only the manifest (`verify` clean, every
  line identical), and `ceiling score` reproduced `reports/phase11_ceiling.md` exactly.
  Publishing took about 1 ms a page.
- **Against GCS (2026-12-01),** as the service account: the 5 pages with the most typed
  ceiling lines (458, 485, 574, 632, 640; 16 typed lines), 80 page files over the 16
  engines. `verify` from an empty cache was clean, every line was identical, and the
  ceiling score of those pages read back from GCS matched the score of the same pages
  read from the local copy. Replacing an object (an upload without the create-only
  precondition) and deleting one were both refused (403), and `verify` stayed clean.
  The test objects are under `dry-run/` in the bucket; the maintainer deletes them
  with their own login when no longer needed:
  `gcloud storage rm -r --all-versions gs://grabar-ocr-outputs/dry-run/`.

### The book-wide run's driver (designed and built 2026-12-03, #81)

**Decided** (maintainer, 2026-12-03). `dev/ocr_eval/bookwide.py` publishes the run per page
and fixes the groups; the commands are in `dev/ocr_eval/README.md`.

- **Streams** (the manifest's `engine`), all in layout `review-2026`, 183 pages (every
  page with lines but p641):
  - `tess-calfa-n` and `paddle-calfa-tiny`, read with `--drop-caps`;
  - `conf-tess-calfa-n` and `conf-paddle-calfa-tiny`: the confidence records, from the
    same crops;
  - the trio, `corr-gemini-4-v4`, `corr-opus-5.5-v4-all` and `corr-gpt-6.2-v4`, each also
    with `+rules`;
  - `signals-trio`.

  The engines and the trio read the `book` set: the ceiling crops, with predictions as
  scratch under `runs/bookwide/predictions/`.
- **Page files stay version 1.** A row may carry extra fields beside `region` and `text`
  (`parse_rows`), and `text` may be null.
  - A corrector page's header holds `regions_sha256` (the page's regions in reading
    order), `fallback` (`{region: {reason, asked}}`, the row holding the OCR) and
    `no_reading` (no row).
  - A `+rules` page names its `source` page file.
  - A page with a `failures` entry, or a line without a reading, isn't published.
- **Signals and groups.**
  - **Consensus:** the trio's `+rules` readings agree, no member fell back or gave no
    reading (B5, maintainer, 2026-12-03), and no adopted routing rule fires. Every other
    line is flagged.
  - **Draft text:** the shared reading, else one that two members give, else argon's.
  - **A row also holds:** `voters`, `engines_agree`, edit distances between the members,
    `fallback`, `routes` and `drop_cap`.
  - **Always over the whole book.** Day rows run across pages and near-duplicates are
    counted book-wide, so `signals` computes every page and takes no `--pages`: a page left
    out could keep a route that a re-read elsewhere has changed. Pages are published one
    by one, though, so a run stopped part-way leaves pages of the old run whose sources
    still look current. Each page's header therefore carries the run's `inputs_sha256`:
    sha256 over the sorted (stream, page, path) of every source book-wide, and
    `seed_sha256`. A changed input anywhere moves it on every page, so every page is
    republished; a run on unchanged inputs adds nothing.
  - **Stale inputs are refused:** `signals` refuses engine, confidence or corrector pages
    read with another drop-cap list or cut (a changed `list_sha256`; C2's widening will
    change it), and a `+rules` page not made from its member's current page. `publish`
    already refuses a `+rules` page whose lines aren't `apply_rules` of that page's.
  - `--partial` (a dry run) accepts missing member pages and other drop-cap settings, and
    marks the signals' settings `partial`, so they can't be frozen.
- **Check and freeze.** `bookwide check` lists what stops a freeze: no audit seed, or
  signals made with another one; a page without signals, or with partial or out-of-date
  ones; signals that didn't read both engines and the three `+rules` members, or read a
  page superseded since; pages whose `inputs_sha256` differ, or don't match a
  recomputation from the current records (an interrupted run, or inputs changed since); a
  `+rules` page not made from its member's current page; any
  stream read with other drop-cap settings; a page without confidence records, or whose
  records don't read as its engine's current page; uploads still queued. `check --pages`
  checks a smoke run's pages, and accepts their `--partial` signals. `bookwide
  freeze` runs only when `check` finds nothing, over the whole book, once per cycle, and
  writes `data/ocr_outputs/freezes/review-2026-cycle1.json`. Only cycle1 exists, so
  `seed`, `freeze` and `status` take no `--cycle`; the paths keep the cycle in them, and a
  second audit cycle adds the flag:
  - the manifest's record count, and the sha256 of the manifest at that moment;
  - each page's signals file, path and sha256 (maintainer, 2026-12-04);
  - the signals' settings and each group's size;
  - `seed_sha256`, the commitment to the audit seed (below).

  A later re-read supersedes readings in the manifest but not the frozen groups (Phase 11,
  rule 2). `status` checks that the manifest still begins with the frozen records and
  still lists every frozen signals file.
- **Audit numbers** (maintainer, 2026-12-03 and 2026-12-04).
  - *u* is drawn by the labeler's seed, not by the run, with
    `bookwide.audit_u(seed, stream, region)`: the first 13 hex digits of
    sha256(`seed:stream:region`), divided by 16¹³. It moves to
    `grabar_shared.audit.audit_u` (same signature) once that package exists; its values
    are pinned by a test.
  - The seed is `secrets.token_hex(32)`, made by `bookwide seed` **before `signals` runs**,
    in `grabar-ocr-private/audit/review-2026/cycle1/seed.json` (mode 0600). The draw
    (`draw.jsonl`, written by the labeler's seed) goes beside it.
  - Only sha256 of the seed's hex string goes public: the freeze file's `seed_sha256`.
    No seed value is printed, logged or committed to this repo.
  - **Decided** (maintainer, 2026-12-04): `seed_sha256` stays local until the freeze;
    nothing is committed publicly before `signals` ("no need to be extremely clean to
    prove the randomness of the audit").
  - `signals` refuses to run without the seed (but for `--partial`) and writes its
    `seed_sha256` into every signals page's header, so a new seed means new signals.
    `check` and `freeze` require every page's `seed_sha256` to be the current seed's
    (nothing trusts the seed file's own timestamp). The seed's path comes from `--seed` or
    the private checkout, refused when the checkout is missing (as
    `tr.transcriptions_dir()`) or when it resolves inside this repo.
- **Costs** (`bookwide estimate`, from the measured tokens in Phase 11's "Book-wide cost
  of the trio", scaled to 14,127 lines, at `consensus.PRICE`):

  | member | list price |
  |---|--:|
  | argon | $32.85 |
  | Opus | $20.87 |
  | GPT | $4.52 |
  | **trio** | **$58.24** |

  The trio is $66.98 with a 15% margin for retries and re-asks (a working figure for
  topping up credits, not a decided one). Argon's figure includes
  its thought tokens (512 a call), which `correct.call_gemini` now counts in `out`
  (#81, 2026-12-03). There is no Gemini batch: `correct.py` doesn't support it
  (Phase 11, "Results on 208 lines and the GPT check").
- **Dry run (2026-12-03, `file://` bucket, no API calls).** It published the committed
  ceiling files: 183 pages of each engine and 103 of each corrector and its `+rules`.
  `signals --partial` then reproduced `reports/phase11_consensus.md` on the 8,556 lines of
  the 103 pages:
  - the trio agrees on 8,053 (94.1%);
  - 6,822 remain consensus after the routing rules (79.7%).

  `outputs verify` from an empty cache found 1,167 records and 0 problems. `check` lists
  634 problems on the dry run (partial signals, inputs read without `--drop-caps`, no
  confidence pages), and `freeze` refuses it, as it should.
- **Before the paid run** (maintainer, 2026-12-03):
  - the run waits for the capital-box widening (C2), not for the capital check (E), whose
    capitals are published later as their own streams;
  - a paid smoke run of 2 pages × the trio (about $0.70) from the main checkout comes after
    the `file://` dry run.

## Later: a new layout model (not built; the design keeps room for it)

A new segmenter's output becomes a second layout beside `review-2026`; its regions start
with no data. To carry transcriptions over:

- For each new region, find the old regions on the same page that overlap it strongly
  (polygon IoU with shapely, already a dependency; start around IoU ≥ 0.8, tuned on a few
  pages). Lines are horizontal bands, so most matches are clear.
- **One strong match:** copy its text into `prefill = {"source": <old region>, "iou": 0.93,
  "text": …}`, the field transcriptions already have, and show the line for a quick check.
- **Several old regions inside one new one** (a merge): join their texts in reading order
  as the prefill.
- **A split** (one old region over several new ones): no prefill; the lines are typed.
- The old layout and its data stay, so both layouts can be scored on the same lines
  before switching.

What this needs from today's data, and has: transcriptions keyed by region, each region's
boundary kept (in the region store, `data/regions/`), and the `prefill` field.

## Fixes deferred from the PR #2 review (make them with step 5)

Step 5 rewrites the OCR tools anyway; these only matter once OCR runs again.

- ~~**`correct.py` drift guard** accepts swapped or shifted lines that look alike (refrains,
  short codes such as `ԲՁ.`/`ԳՁ.`), and a reply with dropped and renumbered rows.~~ done
  (step 5b, `feat/region-writers`): rows are taken by number only when numbered exactly
  1..N, else aligned to lines by edit distance (`align_rows`); among accepted rows, two
  rows each closer to the other's line fall back as `swapped`, and a run of two or more
  each closer to the next (or previous) line as `shifted`; one near-match passes.
  `correct --replay` replays the guard over the raw answers under `runs/correct/` (no
  model called) and lists each accepted line it would now reject. Replayed 2026-12-03 over
  the 618 saved answers (argon, GPT 6.2 and the three Opus arms; the Gemini 3.1 Pro runs
  predate raw answers): 51,074 accepted lines, **none rejected** (the replay also prints
  each guard's rejects: 184 and 184, none rejected by the old guard only). Every answer was numbered
  exactly 1..N, no accepted row read more like a neighbour than its own line, and both
  guards reject the same 184 lines, so the committed files and scores don't change.
- **`correct.py` fallback pages:** ~~a reply that is empty, truncated or in the wrong format
  is saved as all-Paddle "corrector output" and never retried. Keep the attempt with fewer
  fallbacks, record `fallback: [keys]` in the predictions file, leave a page with
  fallbacks undone so the next run retries it~~ done (step 5b): the predictions file's
  `fallback` section is `{region: {"reason", "asked"}}` of the lines that hold the OCR in
  place of an answer (image-only versions already record theirs in `no_reading`, which
  gains the same `asked`). The next run asks again for a page with a misaligned fallback
  (`missing`, `echoed`, `shifted`, `swapped`), and an answer that passes then replaces
  the OCR (the old text goes to `stale`). A line is asked at most `MAX_ASKED` (2) times,
  since each time sends its whole page; then, like a `too_far` line (which comes back the
  same and isn't asked again), it is left to a person (`needs_review`). The committed files have no `fallback` section (their fallbacks are only in the
  local token log), and their 160 `no_reading` lines are all `too_far`, so no committed
  page is sent again. ~~Still to do: report fallback lines apart in the score (`ceiling`).~~ done (#74).
- ~~**Usage log:** count every billed call as it returns (including one that bills, then
  raises, such as a refusal), so a failed page still counts; write the log in a `finally`;
  count timed-out calls as `unmetered_calls`.~~ done (step 5b): `correct.Meter` counts each
  call's tokens as it returns (a refused or fallback-model answer carries its usage on
  `Declined`), so a failed page's calls count; a timed-out call counts in
  `unmetered_calls`. Each run's entry adds `calls`, `unmetered_calls` and `pages_failed`;
  `pages` is still the pages saved, which `consensus.run_cost` divides by. Written in a
  `finally`.
- **`ceiling.score`:** ~~a paired bootstrap (one resample of the typed lines per
  iteration, every engine scored on it); report coverage apart~~ done (#54): a corrector's
  `no_reading` lines count as wrong, lines it never ran on are left out and shown in a
  coverage column. ~~Also score the table on the lines every engine covers~~ done
  (step 5a): "On the lines every engine covers" lists the engines that cover every typed
  line (208 now; a no-reading line counts as covered), on the same lines and resamples;
  the files run on part of the sample (51 lines: base, v3, v5) are left out.
- ~~**Empty replies** (`run_gemini.py`): raise instead of storing `""`, so the next run
  retries; record repeat failures as `failures: {key: reason}`~~ done (step 5b): an empty
  reply raises `EmptyReply` inside the retry loop; a line still failing gets no reading,
  and `common.run` records it in the file's `failures` (`{region: last error}`) until a
  run with the same settings reads it. The score already reports coverage (#54: a line an
  engine never read is left out and shown in the coverage column), which covers a failed
  line.
- **Locking:** predictions files are done. Since #12, `common.lock` and `common.hold` allow
  one writer per file, and `migrate repair` holds them all, so a run that rewrites its
  file from memory no longer races another writer. Still to do: transcription and sample
  writers save atomically but take no lock across processes, so they need the same
  `fcntl.flock`. Done (step 5c): every write of a task's page files and sample holds
  `transcribe.locked(task)`, an exclusive `fcntl.flock` on `<task>/.lock` (re-entrant in
  a thread), held across the read-modify-write; the app's top-up holds it across load
  and save. `ceiling restrata` holds it from reading the sample to saving it (step 5c), and
  `migrate.py` takes it in its writes (step 6, #75).
- **Transcribe page banner:** ~~build its pool from every page with a verified file, so
  picks on a page back under review aren't listed as missing~~ done (step 5c); top-up
  and the "available" counts still draw only from pages currently verified.
- **Answers in public reports** (found reviewing step 4b): `ceiling score`, `consensus`
  and `routing` print each wrong line's typed text beside its id in `reports/` (and
  `reports/phase11_ocr_comparison.md` holds `ref:` lines), so the reports publish answers
  the private repo is there to keep. Print ids only, or write the per-line lists to
  `grabar-ocr-private`, and regenerate the reports. Lines already published this way can't
  serve as gold (`docs/phase_12_hosted_labeler.md`, "Seed and export").
- **Answers' version in the manifest:** `outputs.git_commit` records this repo's HEAD only;
  anything scored against the answers should also record `grabar-ocr-private`'s commit.
