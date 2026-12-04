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
```

**Where it stands (2026-12-04).** The book-wide OCR run is done and published
(`docs/phase_11_ocr_comparison.md`, "Where this stands"; #90). Its audit numbers are
recorded (#93, Phase 11 "Fixed at the book-wide run"), and labeler E is merged: E1, the
capital check and the per-stratum bound (#94), and E2, the release export (#95).
`dev/ocr_eval` takes its bound from `grabar_shared.stats` (#92). Next, in order:

1. The audit plan's follow-up: `dev/ocr_eval/audit_plan.py`, which reproduces the audit
   numbers and checks `data/audit/review-2026-cycle1.json`, and the flagged group's
   stage-0 estimate (Phase 11, "Fixed at the book-wide run"), before the machine draft
   is published.
2. The rest of Phase 12's step 5 before R0 (`docs/phase_12_hosted_labeler.md`, "Order of
   work"): the seed and `load` from the frozen run, the machine draft's export as a data
   PR of its own, and the deploy. Step 3, the moves (`dev/line_review` → `layout_app/`,
   `labeling_ui/` retired), is not done either.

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
- Rerun the ceiling's Gemini (argon) correction on the drop-cap crops as #87 made them
  final (~$0.60), so the ceiling comparison uses the same crops as the book-wide run.
  Parked in #82's review.

| Item | What it is | Blocked by | Notes |
|---|---|---|---|
| **Line / page / section index** | Every verified line gets a volume and a section (taregir for Vol II, a season's display heading for Vol I) | Phase 9 (verified lines); the assignment waits for the region migration | Done 2026-12-03 (#63): every verified line has a volume and a section (`data/sections/sections.csv`, `dev/line_review/sections.py`). Plan: [`book_structure.md`](book_structure.md). Vol I season headings are marked by hand with the Title tool (Shift-click) right after the gate. Vol II's taregir letters are already marked, checked against `armenian-lectionary/docs/sources/second_volume_index.csv`. Roadmap §5 W1. |
| **Entry enumeration + entry → line links** | The citation unit (one day's rubric), with a content hash and a link to its lines; each Vol II entry's month and day | OCR re-run on verified lines | Plan: [`book_structure.md`](book_structure.md) (months from the raw engine output: each header must match the expected next month and the weekdays the taregir's Easter fixes; only sections with an unverified header are reviewed). Roadmap §5 W1, maintainer ruling. Includes the dehyphenated entry-level text. |
| **Transcription ground truth** | 300–500 hand-verified lines from *this* book, stratified by volume and typeface | Phase 9 (lines to transcribe) | Roadmap §5 W2. Gives the first real CER number for this book. |
| **`docs/ocr_approach_comparison.md`** | Fill in the `_TBD_` CER cells | Transcription ground truth | Cannot be filled honestly before then. |
| **Region-keyed data** | Key crops, predictions and transcriptions by the page area read (a hash of the line's boundary), with line ids as an attribute of a layout | Phase 9 review + `migrate repair` | Do before the book-wide OCR run. Plan and one-time migration: [`region_keyed_data.md`](region_keyed_data.md); steps 1–6 on `main` 2026-12-03 (#52, #75): done. Leaves room for a later layout model (prefill by overlap). |
| **OCR engine choice + re-OCR** | `hye-open-ocr` baseline (probably); `paddle-calfa-tiny`, `hye-grabar`, a Qwen-VL fine-tune as comparisons | Verified lines + ground truth | Roadmap §4, §5 W4/W5. Done: Phase 11 chose `hye-calfa-n` + `paddle-calfa-tiny` with a consensus of three correctors (2026-12-02), and the book-wide run read the book on 2026-12-04 (#90). |
| **`hye-grabar` registry entry** | Add the fine-tuned Tesseract model to `pipeline/registry.py` as a selectable OCR stage | OCR engine choice | Built 2026-06-20, gate passed (see `docs/phase_2_alternatives.md`). Not worth wiring in until engines are compared on verified lines. |
| **Phase 7 vision correction** | Gemini vision pass over line crops | OCR engine choice | `docs/phase_7_gemini_vision_correction.md`. Keep as an option if local engines leave a gap on display faces. |
| **Closed-vocabulary normalizer** | Deterministic fixes for tone codes, weekdays, book abbreviations (`գ3→գձ`, `Բչ→Բշ`) | Not blocked. Deprioritized. | Roadmap §5 W3. The fixes would be overwritten by the re-OCR. Its vocabulary tables are more useful later as the token-grammar check for scoring OCR engines. |
| **ERRATA backlog** | Adjudicate the "Candidate defects" list in `corpus/ERRATA.md` | Re-OCR (most items) | Frozen. Most candidates are OCR, column-order or bleed defects that re-segmentation and re-OCR will change. Hand-patching them now is work that gets thrown away. |
| **Derivation layer** | Vol I reading extractor, diff against `lectionary_data.json`, `citations` on engine rules | Entries | Built in `armenian-lectionary`. Roadmap §5 W6. |
