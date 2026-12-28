# Backlog — good work that is deliberately not in the current phase

Items land here when they are worth doing but not now. Each one names what blocks it, so it
can come back when the blocker clears. The full research record behind most of these is
[`citable_corpus_roadmap.md`](citable_corpus_roadmap.md).

**The staged order all of this hangs on (set 2026-09-30):**

```
Phase 8  clean-up + line-segmentation survey → pick a baseline segmenter
Phase 9  human review / correction UI      → verified line segments, stable line ids
   ↓
cite     enumerate pages · lines · sections (every line citable)
   ↓
OCR      compare engines on verified lines, choose, re-OCR   (book-wide run done 2026-12-04)
   ↓
correct  → enumerate entries, link entry → [line ids]   (the hosted labeler, Phase 12)
   ↓
derive   armenian-lectionary cites entries (by reference + content hash)
edition  beside derive: a normalized reading text linked to the scans, rebuilt from each
         labeler export (Phase 13, decided 2026-12-16)
```

**Where it stands (2026-12-22).** The book-wide OCR run is done and published
(`docs/phase_11_ocr_comparison.md`, "Where this stands"; #90). Its audit numbers are
recorded (#93, Phase 11 "Fixed at the book-wide run"), and labeler E is merged: E1, the
capital check and the per-stratum bound (#94), and E2, the release export (#95).
`dev/ocr_eval` takes its bound from `grabar_shared.stats` (#92).
`dev/ocr_eval/audit_plan.py` checks the plan file and prints the audit tables, with both
stage-0 estimates from the frozen run (#97). The labeler is deployed at
`ocr.andylitalo.com` (#98; setup fixes #100) and loaded with the frozen run's 183 pages
and the gold lines, 2026-12-05. The draft-only export is merged (#101). R0 is under way:
the practice pages, the admin page and its accuracy panel are built, with the screen,
text-rule and plant fixes from the first sessions, typo marks, the contributors' accuracy panel and R1's trusted queue (#103–#142; Phase 12,
"Where this stands"). The practice keys are typed, verified and loaded (2026-12-08). p.641's text is complete (#113, #117) and reaches the published text through
the corpus build (#122). The machine draft is published, moved ahead of R2 so the text can
be read while labelers correct it (maintainer, 2026-12-15; Phase 12's step 9): release
`machine-draft-1`, recorded in the labeler as a `draft` release that locks no page, and
published as `corpus/book.grabar.draft.md` (183 pages, 14,127 lines; no p.641) with its
`certainty.json` (#145, #147). Showing labelers the text with the latest corrections is a
separate feature: to be planned (maintainer). Since 2026-12-15 the labeler has gained the
contributor agreement at sign-in (#148, #150, #151), an admin's snapshot of the text
(#146), the polished screen (#153), practice sets with promoted pages (#154, #165), an
admin's *Open a page* and line correction (#164) and the misprint panel (#166), and on
2026-12-23 a second book's serving, trust and practice (#176–#178, #182, #184, #187),
grown checks G1 (#183), the accuracy panels' fix (#186) and the UX redesign, phase 1
(#188); since, grown checks G2's serving (#190), the Ճաշոց's step 4 and its live load
(#192–#199, 2026-12-24), and the labeler built for many books (`book_catalogue.md`,
#202–#206: the registry as its one source, a `book` table, paused practice, the
catalogue), with the Ժամագիրք registered as a research book (#207, its licence cleared
#214), and any line correctable by an admin (#210); live as `labeler-00049-2qq`
(2026-12-25). Four practice pages are live (p497, p610, p517, p616),
each set one Volume I page with one Volume II page (maintainer, 2026-12-18). Phase 13, the
reading edition, is decided (#156, 2026-12-16), with its backbone (#157) and joins (#159)
built; its reader, step 4, is open (#160). Gemini batch jobs and the line-image resolution
setting are in the corrector (#161), and a fresh layout review attaches drop capitals to
their lines (#162). A second book, the Ճաշոց, has steps 1–4 done and is open to contributors
(`second_book.md`). Books live in three repos (`multi_book_repo.md`, option D, #209):
this code repo, the public `grabar-books` (one folder per book, behind a check on every
push: #211, #212), and `grabar-ocr-private`. The Ճաշոց is published there since
2026-12-28 (#213), its line groups and engine readings withheld until its final release.
Next, in order (`docs/phase_12_hosted_labeler.md`, "Order of work"):

1. R0, step 6: the maintainer labels real pages (Phase 12, "R1 design", R9), with the next
   practice set, p470 and p560, promoted from them; grown checks G2 (being built) is served
   once 14 verified lines qualify.
2. R1 is built (#139–#142, 2026-12-11); next R2 (invites).
3. Pass A over the flagged lines with the round-1 audit lines → E and F → the first
   consensus bound (step 10).
4. Build `corpus/` from the release export, with p.641 merged from
   `data/paschal_table/page_641.jsonl`, covering every verified line exactly once
   (14,127 + 582 = 14,709 lines on 184 pages; maintainer, 2026-12-08): step 11, which
   the Draft gate needs.

Beside them, Phase 13: step 4, the reader (#160), then step 3's join rulings and gate
sample (`docs/phase_13_reading_edition.md`, "Order of work").

Step 3 of Phase 12's order of work, the moves (`dev/line_review` → `layout_app/`,
`labeling_ui/` retired), is still not done.

Low-priority follow-ups:

- Make `bookwide.signals(out, *, partial=False, seed=None)` keyword-only, so a seed path
  passed positionally (`signals(out, seed)`) can't land in `partial` and turn a real run
  into a partial one. Each `signals` re-run on changed inputs adds 183 records, about
  76 KB, to `data/ocr_outputs/manifest.jsonl`.
- Issue #86: move the labeler's tests from `pgserver` to `postgresql-binaries` for
  Python ≥ 3.12 (`labeler_app/README.md`).

Parked:

- `migrate repair` doesn't restore a `stale/` entry whose region is live again (the line
  restored to its old shape). Maintainer, 2026-12-03: fix when appropriate. Owner: the
  next `migrate.py` task.
- The transcribe app (`dev/line_review/transcribe.py`): `save_line` and `save_recheck`
  look the line up in the layout before they take the task's lock, so a save racing a
  re-verify and `migrate repair` can leave a record on a region that is no longer live.
  Known, not fixed. Owner: the next `dev/line_review` (Phase 9 tools) task.
- Rerun the ceiling's Gemini (argon) correction on the drop-cap crops as #87 made them
  final (~$0.60), so the ceiling comparison uses the same crops as the book-wide run.
  Parked in #82's review.

| Item | What it is | Blocked by | Notes |
|---|---|---|---|
| **Line / page / section index** | Every verified line gets a volume and a section (taregir for Vol II, a season's display heading for Vol I) | Phase 9 (verified lines); the assignment waits for the region migration | Done 2026-12-03 (#63): every verified line has a volume and a section (`data/sections/sections.csv`, `dev/line_review/sections.py`). Plan: [`book_structure.md`](book_structure.md). Vol I season headings are marked by hand with the Title tool (Shift-click) right after the gate. Vol II's taregir letters are already marked, checked against `armenian-lectionary/docs/sources/second_volume_index.csv`. Roadmap §5 W1. |
| **Entry enumeration + entry → line links** | The citation unit (one day's rubric), with a content hash and a link to its lines; each Vol II entry's month and day | OCR re-run on verified lines | Plan: [`book_structure.md`](book_structure.md) (months from the raw engine output: each header must match the expected next month and the weekdays the taregir's Easter fixes; only sections with an unverified header are reviewed). Roadmap §5 W1, maintainer ruling. Includes the dehyphenated entry-level text: Phase 13 builds it ([`phase_13_reading_edition.md`](../phase_13_reading_edition.md); entries as its units at step 9). |
| **Transcription ground truth** | 300–500 hand-verified lines from the Տօնացոյց (pp.453–643), stratified by volume and typeface | Phase 9 (lines to transcribe) | Roadmap §5 W2. The early CER numbers were measured on lines from this same volume, 41 of the frozen 100 from Տօնացոյց pages. |
| **Bible verse lookup** | Settle splits in Bible verse snippets by looking up the cited verse (arak29); chapter numerals as capitals | R0 (`bible_verse_lookup.md`, "Do after") | Plan: [`bible_verse_lookup.md`](bible_verse_lookup.md) (#104). Stage 1, chapter numerals as capitals in the fold, is built (#109); the lookup and every use of a match are out of scope for now (maintainer, 2026-12-06). |
| **`docs/ocr_approach_comparison.md`** | Fill in the `_TBD_` CER cells | Transcription ground truth | Cannot be filled honestly before then. |
| **Region-keyed data** | Key crops, predictions and transcriptions by the page area read (a hash of the line's boundary), with line ids as an attribute of a layout | Phase 9 review + `migrate repair` | Do before the book-wide OCR run. Plan and one-time migration: [`region_keyed_data.md`](region_keyed_data.md); steps 1–6 on `main` 2026-12-03 (#52, #75): done. Leaves room for a later layout model (prefill by overlap). |
| **OCR engine choice + re-OCR** | `hye-open-ocr` baseline (probably); `paddle-calfa-tiny`, `hye-grabar`, a Qwen-VL fine-tune as comparisons | Verified lines + ground truth | Roadmap §4, §5 W4/W5. Done: Phase 11 chose `hye-calfa-n` + `paddle-calfa-tiny` with a consensus of three correctors (2026-12-02), and the book-wide run read the book on 2026-12-04 (#90). |
| **`hye-grabar` registry entry** | Add the fine-tuned Tesseract model to `pipeline/registry.py` as a selectable OCR stage | OCR engine choice | Built 2026-06-20, gate passed (see `docs/phase_2_alternatives.md`). Not worth wiring in until engines are compared on verified lines. |
| **Phase 7 vision correction** | Gemini vision pass over line crops | OCR engine choice | `docs/phase_7_gemini_vision_correction.md`. Keep as an option if local engines leave a gap on display faces. |
| **Closed-vocabulary normalizer** | Deterministic fixes for tone codes, weekdays, book abbreviations (`գ3→գձ`, `Բչ→Բշ`) | Not blocked. Deprioritized. | Roadmap §5 W3. The fixes would be overwritten by the re-OCR. Its vocabulary tables are more useful later as the token-grammar check for scoring OCR engines. |
| **ERRATA backlog** | Adjudicate the "Candidate defects" list in `corpus/ERRATA.md` | Re-OCR (most items) | Frozen. Most candidates are OCR, column-order or bleed defects that re-segmentation and re-OCR will change. Hand-patching them now is work that gets thrown away. |
| **Derivation layer** | Vol I reading extractor, diff against `lectionary_data.json`, `citations` on engine rules | Entries | Built in `armenian-lectionary`. Roadmap §5 W6. |
| **Ճաշոց: a passage-aware Claude pass** | An offline test: can Opus 5.5, shown the page's readings and optionally the printed passage from a Grabar Bible, lower the Ճաշոց machine text's letter errors? Under $12 | The maintainer's decisions, then the runner's code PR | Plan: [`chashots_context_test.md`](chashots_context_test.md) (2026-12-24). Results feed a later pass or cycle, never cycle 1's groups. |
| **Edition and date of the text** | Which printings preceded the 1915 one, who edited it, and how old its text is (1915 dates the printing; the text is Simeon of Yerevan's 1774–75 arrangement) | Not blocked: library catalogues | Findings and open questions: [`edition_date.md`](edition_date.md) (2026-12-15). |
