# Region-keyed data: plan for the book-wide OCR run

**Status:** planned, not built (maintainer, 2026-11-13) · **Blocked by:** the Phase 9 layout
review and the one-time `migrate repair` after it · **Do before:** the book-wide OCR run
(`docs/phase_11_ocr_comparison.md`, "Where this stands")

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
regions                             region id -> {page, boundary}   (the boundary is in the
                                    layout files; a region is only an index over them)
crops/<region>.png                  one crop per region
predictions/<engine>.json           {"lines": {region: text}, "settings": ...}
transcriptions/<task>/page_520.json {region: {text, status, by, at, typed_as: "p520.013", prefill}}
```

- **Region id** = `p<page>/` + `transcribe.geometry(line)`: the sha256 of the boundary
  rounded to whole pixels, first 16 hex characters. Transcriptions already store this
  fingerprint as `geometry` (the shape they were typed against), so they convert with no
  loss. A region never changes and is never renamed.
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
  pixels) and record the render's resolution in the layout file; if the renders are ever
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
   - **sample picks**: `{"region": …, "id": …}`.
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
   `ceiling.py`, `correct.py` and the transcription endpoints look lines up through
   `layout.lines(page)` and read and write by region. The book-wide outputs go to GCS
   with a manifest of path, sha256, layout id, engine settings and date
   (AGENTS.md, "Data storage"); set that up first ("Book-wide outputs: GCS and a
   manifest", below).
6. **Retire the renaming in `migrate.py`.** Keep only the pick follow-up from step 3's
   design and the stale prefill below.

## Book-wide outputs: GCS and a manifest (set up before the run)

Decided (AGENTS.md, "Data storage"): the test-set and ceiling files stay in git (from step
4b, in the private repo `grabar-ocr-private`). The
book-wide outputs (about 14k lines × every engine and prompt version) go to GCS, tracked
with DVC or with GCS plus a committed manifest of path, sha256, settings and date (step 5
above adds the layout id). Set this up before the run starts.

The rest of this section is a proposal (2026-11-16), to settle before building it:

- **Tool:** DVC, or a committed manifest written by our own code. A manifest is less
  machinery: one more writer beside `common._write`, and no new dependency. DVC adds
  pull/push and caching.
- **Bucket and paths:** one bucket, with objects at
  `<layout_id>/<engine>/<settings id>/page_<N>.json` (or per-engine files), so a re-run
  with other settings writes beside the old one instead of over it. Turn on object
  versioning, so an overwrite is never a loss.
- **Manifest** (committed, one record per line): `path, sha256, layout_id, engine,
  settings id, lines, generated_at`, plus the code commit that wrote it. The engine
  settings themselves go in a committed table keyed by settings id, like `stale_settings`.
- **Writers and readers:** a run writes locally, uploads, then appends its manifest
  record. `score` and `correct` read through the manifest and refuse a file whose sha256
  doesn't match it.
- **Same rules as in git:** no reading is ever deleted (a re-run writes a new object; the
  old one stays, listed as superseded), and the locks in `common.py` still guard the local
  copy.
- **Credentials:** a service account for the Mac, never in git. The paid calls keep their
  usage log.
- **Check before the run:** a dry run on a few pages uploads, writes the manifest,
  re-downloads into a clean checkout and scores the same as locally.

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
boundary kept (in its layout file), and the `prefill` field.

## Fixes deferred from the PR #2 review (make them with step 5)

Step 5 rewrites the OCR tools anyway; these only matter once OCR runs again.

- **`correct.py` drift guard** accepts swapped or shifted lines that look alike (refrains,
  short codes such as `ԲՁ.`/`ԳՁ.`), and a reply with dropped and renumbered rows. Check the
  row numbers are exactly 1..N first (else align rows to lines by edit distance); flag
  only patterns (two rows each closer to the other's line, or a run of rows each matching
  the next line), not one near-match. Before adopting it, replay it over the accepted lines
  of every committed `corr-*` file and read each line it would reject. Save raw replies
  under `runs/` so later checks can replay them.
- **`correct.py` fallback pages:** a reply that is empty, truncated or in the wrong format
  is saved as all-Paddle "corrector output" and never retried. Keep the attempt with fewer
  fallbacks, record `fallback: [keys]` in the predictions file, leave a page with
  fallbacks undone so the next run retries it, and report fallback lines apart in the score.
- **Usage log:** count every billed call as it returns (including one that bills, then
  raises, such as a refusal), so a failed page still counts; write the log in a `finally`;
  count timed-out calls as `unmetered_calls`.
- **`ceiling.score`:** a paired bootstrap (one resample of the typed lines per iteration,
  every engine scored on it) instead of one shared random stream across engines; score the
  table on lines every engine covers and report coverage apart.
- **Empty replies** (`run_gemini.py`): raise instead of storing `""`, so the next run
  retries; record repeat failures as `failures: {key: reason}`, and count a missing line
  as wrong (or report coverage) in the score.
- **Locking:** predictions files are done. Since #12, `common.lock` and `common.hold` allow
  one writer per file, and `migrate repair` holds them all, so a run that rewrites its
  file from memory no longer races another writer. Still to do: transcription and sample
  writers save atomically but take no lock across processes, so they need the same
  `fcntl.flock`.
- **Transcribe page banner:** build its pool from every page with a verified file, so
  picks on a page back under review aren't listed as missing.
