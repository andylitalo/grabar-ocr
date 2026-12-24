# Ճաշոց: can a passage-aware Claude pass lower the machine text's letter errors? (an offline test)

**Status: decided 2026-12-24 (all 10 decisions as recommended); the runner, guard and
scorer are built (`experiments/chashots_context/`, #200); run and scored 2026-12-24 for $3.20:
no letter fixed or broken by either arm, C fixes 7 exact lines (marks), result no follow-up
(`experiments/chashots_context/README.md`, "Results").** Budget
for the run: **under $12 in all, retries included** (maintainer, 2026-12-24). Writing this plan made no paid call and
downloaded nothing. Its figures come from logged runs and from a free local count on files
already on disk (below, "What is known already").

## The question

The Ճաշոց's machine text is Gemini carbon's `jv4` reading (low-res line images, batch),
with the book's rules applied (`dev/ocr_eval/gemini_engine.py`, `ruled`). It is the draft
in `grabar-chashots/draft/` and the labeler's prefill. Can Claude Opus 5.5
(`claude-opus-5-5`) lower its letter error rate when it is shown:

- each line's image, the page's current readings and the engines' readings (arm B)?
- the same, plus the passage the page prints, from a public-domain Grabar Bible (arm C)?

And does C make the model write the familiar Bible text over what this book prints?

**Offline.** The test reads the decided cycle-1 files in `grabar-chashots`: the plan
(`data/audit/chashots-2026-cycle1.json`), the groups (`data/freezes/chashots-2026-cycle1.jsonl`)
and the predictions. It changes none of them, and it changes nothing in the labeler, its
bundle or seed, or GCS. It writes only new files (section 5).

## What is known already

Counted on 2026-12-24 at 09:20, locally and free, from the typed lines in
`grabar-ocr-private` (section 1) and the predictions on disk. Counts only; no text.

| on the scored set's 268 lines (209 consensus, 59 flagged) | letters wrong | exact wrong |
|---|--:|--:|
| **A**, the machine text | 6 (2 consensus, 4 flagged); 6 letter edits in 6,473 letters (0.09%) | 24 (15 + 9) |
| **B0**, the pilot's Opus 5.5 `jv4-all` (no Gemini reading shown), on the 257 lines it read | 16 (2 + 14); fixed 1 of A's, broke 11 (1 + 10) | 36 (13 + 23) |

- **B0 is a warning, not an arm.** Opus corrected the engines alone, before Gemini's reading
  existed (the pilot, 2026-12-15, on the pilot's own layout; 870 of its 906 regions are
  unchanged). It read the flagged lines much worse than Gemini (14 wrong against 4). So B
  must show Opus Gemini's reading, and the test must count the lines an arm breaks, not
  only the ones it fixes.
- **The lesson of `jv5`** (the pilot's README, "Prompt A/B"): telling Gemini to "transcribe
  what is printed, even where it differs from the Bible text you know" fixed none of the
  typed lines and broke 2. A rule in the prompt doesn't prevent the risk C adds; only the
  scoring can show it.
- **The print often differs from the 1895 Bible.** The pilot's Bible check found 100 of
  690 matched lines (14%) where all five readings agree with each other and not with the
  1895 text: mostly this printing's spelling and wording. Those lines are where C can do
  harm.

## 1. The scored set

**Which lines.** Every Ճաշոց line typed blank by the maintainer whose record is `done`:

- **the pilot's typed lines** (`books/chashots/transcriptions/ceiling/`): 148 done on the
  10 pilot pages (PDF 13, 101, 180, 260, 340, 428, 520, 610, 701, 790), drawn by
  `sample.py` in two strata. One bad crop is left out, and so are the lines set aside in
  `stale/`;
- **the practice keys** (`books/chashots/transcriptions/practice/`), p.101 and p.520, typed
  line by line. They include the pilot's 28 typed lines on those pages, which are counted
  once.

**How many, on 2026-12-24 at 09:20** (the private checkout's working copy, with the p.520
key being typed): p.101's key 90 of 90 lines, p.520's 58 of 89. That makes **268 lines**:
p.101 90, p.520 58, and 13, 19, 19, 17, 12, 15, 9 and 16 on the other eight pages. When
p.520's key is finished, the set is about **299 lines** on the same 10 pages.

**Which count.** A line counts once its record is `done` in a **committed** revision of
`grabar-ocr-private`. The runner reads a commit the maintainer names and records its sha.
Left out: bad crops (`bad-crop`, and any a later check marks), lines typed `illegible`, lines whose region is no
longer in the layout (reported as a count), and lines typed `done` only in a working copy.

**The group** of each line is its cycle-1 group from the freeze file: `consensus` (Gemini
equals an engine) or `flagged`. Unread and fallback lines are flagged, as the freeze has
them (none of them is typed today).

**Lines finished later.** B and C correct whole pages: every line of the 10 pages (904 in
all) gets a reading from each arm. So a line typed later on these pages joins the set when
the free scorer is run again at a newer commit, at no cost. A line typed on another page
needs that page run, about $0.53 for both arms at the upper estimate (section 4), within
the same guard.

**When the result is read.** To avoid stopping when the numbers look good, the decision is
taken once, on the commit where p.520's key is finished (decision 6). Earlier scores may be
run, and are labelled interim.

The ceiling lines are a stratified sample and the key lines a census of two pages, so the
set's rates are not the book's. The comparisons are paired, line by line, and don't need
the book's weights.

## 2. The arms

All three are scored on the same lines. B and C run page by page, one page at a time, both
arms for each page before the next, so a stop leaves complete pairs.

### A: the machine text (baseline)

`corr-gemini-4-carbon-jv4-lowres` with `gemini_engine.RULES` applied (`ruled`): the
prefill, exactly as the labeler shows it. No call.

### B: Opus 5.5 with the line images and every reading

One request a page, built as the Ճաշոց's `jv4-all` is (`books/chashots.py`,
`corrector_prompts`; `dev/ocr_eval/correct.py`):

- **images:** every line's crop as the engines read it, with drop-capital lines'
  `scaled` crops (`--drop-caps`, as the book-wide run);
- **text:** each line numbered in reading order with its current reading, and the two
  engines' readings where they differ from it:
  `<n>\t<current> ‖ A: <tesseract> ‖ B: <paddle>`, or `<n>\t<current>` where both equal it
  (`typed.same` after the `՚ի` rule). This is `correct.py`'s label form, so its echo check
  and label stripping apply. The engines' readings get the book's rules (`engines_ruled`),
  so the abbreviation mark reads `՛՛` throughout;
- **the task:** return every line corrected to exactly what is printed:
  - keep pativ `՟`, and every abbreviation as printed with its mark; never expand one;
  - no spelling fixes, no standard or modern forms;
  - keep punctuation and the accents `՛ ՜ ՞` where the image shows them;
  - where the image clearly shows a different letter, mark or case, write it, even where
    all three readings agree (`v4-all`'s rule);
  - when unsure, keep the current reading.

The page image instead of the line crops is decision 2. Line crops are what `jv4-all`
measured. A page render shrunk to fit the API's image size limit keeps well under half its
scan resolution, small for the marks this test is about. Phase 11's `v5` (each line shown
between its neighbours) didn't help on the Տօնացոյց.

The answer is parsed and aligned as `correct.py` does (`parse`, `align_rows`, `patterns`,
one second ask of a misaligned page, `reask` of the lines still misaligned). The drift
guard (`drifted`) is widened to the current reading: a line `parse_reasons` judges too far,
shifted or swapped from the engines is taken when it is within `drifted`'s bound of its own
current reading and no nearer a neighbour's (`run.judge`). A line that falls back keeps A's reading and is counted apart.

### C: B plus the printed passage

C's request is B's, plus one block after the lines: the passage of the Bible the page
prints, with chapter and verse numbers. The instructions say:

- it comes from another printing;
- its spelling, wording and verse division differ from this book in places;
- the model may use it to read a letter the image leaves unclear, never to change what the
  image shows.

They name the known differences of the 1895 text: `ի` without `՚`, `:` for `։`, verse
starts not always capitalized.

**Finding the passage, from the printed citation.** A reading's heading names the book and
gives the chapter as a letter-numeral and the first verse in digits (the form
`books/chashots.py`'s prompt quotes). A page that continues a reading takes the last
heading before it. The citation is read from the **machine text** of the book-wide run,
never from the typed answers:

1. parse the heading: the book's name (a hand-made table from this book's forms to the
   source's book codes, checked book by book), the chapter (the letter-numeral parser) and
   the verse;
2. the window runs over the verses whose letters align with the page's lines
   (`bible_check.fit`, letters only), from the cited verse onward. It starts one verse
   before the first aligned line and ends one verse past the last. Where a reading jumps
   (the book prints excerpts), the alignment picks up at the next matching verse;
3. a stretch whose best fit is off by more than `bible_check.MATCH_SHARE` (a quarter of its
   letters) gets no passage. So do rubrics and headings;
4. where no heading parses, the passage is found by the text (`bible_check.locate` on the
   machine text) and marked so.

The windows are written to a file (`passages.jsonl`: page, verse ranges, how each was
found and from which citation, and which lines each range covers) before any call, and the run records its sha256. Each page's
reference is fixed before the call and can be checked. On pages with no passage, C's
request equals B's, and the report gives coverage: the share of scored lines inside a
window.

**Where the reference text could come from** (decision 1). The bahk Nor Ejmiatsin Bible is
modern Armenian, so it is out. The candidates:

- **a. arak29.org's 1895 Constantinople text** (Zohrab's text; find.bible lists it as
  public domain). **It is on disk already**:
  - `church/docs/versification-tools/arak29_raw/` holds its 1,333 chapter pages, fetched
    on 2026-08-13 for the lectionary's versification work, with `parse_arak29.py` beside
    them;
  - the Ճաշոց pilot's `bible_check.py` reads that cache;
  - it is the whole Bible, with the Septuagint's numbering of the Kingdoms and the Psalms;
  - the site's digitization states "Copyright (C) 2023" and no licence
    (`bible_verse_lookup.md`, "The arak29 source"; its decision 3 is the same question,
    out of scope since 2026-12-06). Here the text would go to the API as prompt context,
    stay outside every repo, and never be published.
- **b. shavigh.am's Grabar (`/gl/`)**, in Zohrab-type spelling.
  - In at least one case its wording is the Ճաշոց's where 1895's isn't
    (`church/docs/versification-discrepancies.md`).
  - Only 14 books are on disk (`versification-tools/shavigh_raw/`, 2026-12-20, through the
    site's WordPress API). The rest would have to be fetched, at least 10 s apart.
  - Its terms are unknown.
- **c. Zohrab 1805**: scans (archive.org, read page by page in the versification work),
  with no text layer known. It would need OCR first, so it isn't a reference text yet.
- **d. none:** run A and B only.

**The risk: the familiar text written over the print.** C sees a text that is usually
right, so it may copy it where this printing differs. Opus may also write the Bible it
remembers with no reference shown, so B is the control. For each scored line on a
page C was shown a passage for (fitted to its own window, or to the whole passage when no
window holds it; the lines a window holds are reported apart from the rest, which include
headings and rubrics), with every comparison on `letters`:

- *ref* is the reference window. *d(x)* is the edit distance from *x* to its best-fitting
  stretch of *ref* (`fit`, free ends);
- **print ≠ reference**: *d*(typed) > 0. The print differs from the reference here, or the
  window misses it. The pilot's 14% suggests about 30–40 such lines in the set;
- **strict overwrite**: the arm is wrong in letters, and *d*(arm) = 0. Its line is a
  stretch of the reference; the print's isn't. **This is the count the plan asks for: the
  lines where C matches the reference but not the print**;
- **broad overwrite**: the arm is wrong in letters, *d*(arm) < *d*(typed), and *d*(arm) <
  *d*(A). It moved from the print toward the reference;
- **kept the print**: a print ≠ reference line the arm gets right.

Each is reported for B and C, and paired (C − B). On ~35 print ≠ reference lines, 0
strict overwrites still leave a 95% upper bound of about 8%.

## 3. Scoring

**Measures.** Per arm, per group (consensus, flagged) and in all, on the scored set:

- **letter errors** (`grabar_shared.text.letters`): wrong lines (letters differ) and
  letter edits (`score.edits` on the letters) over the typed lines' letters;
- **exact-line errors** (`typed.same`, the Phase 11 comparison) as a second measure. Every
  arm's reading gets the book's rules (`ruled`) first, as A's has;
- **fallbacks** (lines where the arm's answer was rejected and A's reading kept), and
  coverage of C's windows;
- also split by in a window / not, since C differs from B only inside one.

**Intervals.** A line rate gets its two-sided 95% Clopper–Pearson interval
(`grabar_shared.stats`, α = 0.025 each side). A letter-edit rate gets a 95% bootstrap over
lines within each group (10,000 resamples, seeded, as `ceiling.py`'s `_resamples`). A
bootstrap by page is given beside it as a check: the lines cluster on 10 pages.

**Paired comparisons,** B − A, C − A and C − B, on the same lines:

- **fixed** (the first arm wrong, the second right) and **broken** (the reverse), in
  letters and exact, with the exact two-sided sign test on fixed against broken;
- the difference in letter edits, with a paired bootstrap 95% interval;
- the **break rate**, broken ÷ the lines the first arm had right, with its one-sided 95%
  upper bound.

**The lines each arm makes worse:** the lines with more letter edits than A, and those
right in A and wrong in the arm, exact and in letters. Counted per group in the report;
listed by line in the private results (section 5).

**What 299 lines can and can't show.** A has about 6 or 7 letter-wrong lines on the set.

- **No arm can show a letters gain at 95%** unless it fixes nearly all of them and breaks
  none: 6 fixed and 0 broken gives p = 0.031 (two-sided sign test); 5 and 0 gives 0.063.
  The letters result is descriptive: which of A's errors an arm fixes, and what it breaks.
- **Harm can be bounded:** 0 broken of ~290 lines A has right bounds the break rate at
  1.0% (one-sided 95%); 1 broken, at 1.6%.
- **Exact lines** (about 24–27 wrong in A) leave room for a significant change.
- **The flag share,** how many right consensus lines an arm disagrees with, is measured
  well: 10 of 200 is 5%, with an interval of 2.4–9.0%.
- **The overwrite rate,** as above.

**The gain needed to be worth it** (decision 7; fixed before the run). An arm is worth a
follow-up (section 6) when all of these hold on the decision commit's set:

1. **Harm:** letters broken ≤ 1 on consensus lines, and broken < fixed overall. Consensus
   lines skip review, and their letters error is about 1% (stage 0: 1 of 110, upper
   4.2%), so an arm that breaks 1% of them doubles it.
2. **Gain:** it fixes at least half of A's letter-wrong lines (4 of about 7), or it lowers
   exact-line errors with p < 0.05 and no letters harm.
3. **For a second vote on consensus lines** (use 1, section 6): it disagrees with A in
   letters on at most 5% of the consensus lines A has right. Over the book, 5% of 60,430 is
   about 3,000 more lines to review, a quarter more than today's 12,373 flagged.
4. **For C over B:** C fixes a line B doesn't, makes no strict overwrite, and makes no more
   broad overwrites than B.

The result is "follow up" or "no", and why. "Follow up" means stage 2 or a cycle-2 design,
never a change to cycle 1.

## 4. Cost

Prices: Opus 5.5 at **$4 / $20 per M** tokens in / out, batch half ($2 / $10). Output
includes thinking (`effort: medium`, as `correct.py` asks).

**Per page, from measured runs:**

| measured | pages | in / page | out / page | $ / page |
|---|--:|--:|--:|--:|
| Phase 11, Opus `v4-all`, Տօնացոյց (1.27M / 0.38M) | 103 | 12.3k | 3.7k | 0.12 |
| the pilot, Opus `jv4-all`, Ճաշոց (167,366 / 51,445; largest page 18.3k / 7.1k) | 10 | 16.7k | 5.1k | 0.17 |

The estimate starts from the Ճաշոց's figure, the larger. It adds:

- **B:** each line's current reading. That is about 90 lines × 30 characters, at Phase 11's
  ~0.9 tokens a character, ~2.5k tokens, plus ~0.5k of instructions;
- **C:** the passage. A page's Scripture is about 2.7k characters. The window adds a verse
  either side and sometimes a reading's start from the page before, so about twice that,
  ~5k tokens.

| arm | in / page, central (upper) | out / page, central (upper) | $ / page, central (upper) |
|---|--:|--:|--:|
| B | 20k (23k) | 5.1k (7.5k) | 0.18 (0.24) |
| C | 25k (30k) | 5.6k (8.5k) | 0.21 (0.29) |

The upper column takes the pilot's largest page plus the additions, and output above the
largest answer seen.

**The run, itemised:**

| item | requests | central | upper |
|---|--:|--:|--:|
| smoke test on p.102 (no typed lines), B and C | 2 | $0.39 | $0.53 |
| B on the 10 pages | 10 | $1.82 | $2.42 |
| C on the 10 pages | 10 | $2.12 | $2.90 |
| second asks of misaligned pages: 1 page per arm central, 3 upper | 2 (6) | $0.39 | $1.60 |
| re-asks of the lines still misaligned (a few lines each) | a few | $0.10 | $0.30 |
| **total** | | **$4.82** | **$7.75** |

With the first asks on the batch API (decision 4), the total is about $2.66 central and
$4.83 upper. The upper estimate at standard prices, **$7.75, leaves $3.25 under the
guard's cap of $11.00 and $4.25 under the $12 budget.**

**Stage 2** (optional, decision 8) is sized from what the ledger leaves after stage 1:
pages = ⌊($11.00 − spent − $0.60) ÷ $0.29⌋ for one arm. That is about 19 pages if stage 1
costs its central estimate, and 9 at its upper.

**The cost guard,** in the runner, stops spending before $12:

- **A hard cap of $11.00** (`CAP`), with the prices in one table (`PRICES`).
- **A ledger across runs and stages,** append-only, at one fixed path apart from every
  checkout and data root (`~/.config/grabar-ocr/context_test/ledger.jsonl`; maintainer,
  2026-12-24), so no moved root, scratch copy or `git clean` starts a fresh cap. A paid
  run refuses `GRABAR_BOOK_ROOT`, and a book root other than the registry's. A
  *reservation* is written before each request and *settled* with its usage after. Every start reads the ledger: the spend is the settled costs plus every open
  reservation, so a run killed mid-call still counts that call in full.
- **Before each request,** its input tokens are counted: the exact request, by
  Anthropic's token-counting endpoint, which isn't billed. The reservation is input × $4/M
  plus `max_tokens` × $20/M. `max_tokens` is 16,000 (the pilot's largest answer was 7.1k),
  so a reservation is at most about $0.44. **If spend + reservation > CAP, nothing is
  sent**: the run stops and prints what was done and what's left.
- **After each request,** the reservation is settled with the reply's input and output
  tokens. The test asks for no server-side fallback (a fallback's answer is no vote, and its
  usage would leave the refused attempt out) and turns off the SDK's own retries, so every
  send is reserved first. A refused request (`Declined`) is settled with its usage; one
  rejected before answering (a 4xx) at nothing, and only a 429 is sent again. A timeout, a
  dropped connection or a 5xx stays at its full reservation until settled by hand from the
  Console's figures (`run ledger --open`, `run ledger --settle <id> --usd <x> --note <why>`;
  below the reservation's own amount only with `--below-reservation`). Once a page's first
  answer is in, a later ask that is refused, rejected, fails after its retries or would pass
  the cap keeps that answer, skips the page's remaining asks and marks it `incomplete`. A page that hits
  `max_tokens` is a misaligned page, and its second ask goes through the guard like any
  request.
- **One request at a time,** so no two reservations race.
- **A dry run** (the default; `--execute` sends) builds every planned request, estimates
  its tokens offline (`--count-tokens`: counted by the free endpoint), prints the central
  and worst-case cost, and sends nothing. The real run refuses to start when the worst
  case of its first asks exceeds what the cap leaves. The offline dry run on 2026-12-24:
  20 first asks, $3.68 central, $7.94 at most.
- **A second wall,** outside the code (decision 5): a key of its own for the test, with a
  spend limit of $12 on its workspace in the Anthropic Console, if the account offers one.

## 5. Reuse, and what's new

**Reused:**

- `dev/ocr_eval/correct.py`:
  - `call_anthropic` (streaming, effort, `Declined` for refusals), given three optional
    arguments: `max_tokens`, `fallbacks` (none for this test) and `max_retries` (0 here);
    its request content, factored out as `anthropic_content`, which the token count shares;
  - `page_images` with every line imaged, and `common.drop_cap_crops` for the `scaled` crops;
  - `parse_reasons` (`keep_answer`), with `align_rows` and `patterns` inside it,
    `misaligned`, `reask_windows` with `REASK_CONTEXT`, and `drifted`'s bounds
    (`MAX_CHANGE`, `SHIFT_REACH`) for the widened guard;
  - `save_reply`, given an optional `extra` (what was asked, the arm, the settings' hash
    and the code commit), so the runner's own `replay` rebuilds a run's predictions;
  - `layout_lines`, `ENGINES`, `CALL_SETTINGS`' effort, `HTTP_TIMEOUT_S`, `_load_env`.
- `books/chashots.py`: the book's `DESCRIPTION` (made public). B's prompt is its own, with
  `jv4-all`'s look-alike-letter guidance, not `corrector_prompts`' text.
- `dev/ocr_eval/gemini_engine.py`: `CORRECTOR`, `ENGINES`, `load_inputs` (so `ruled` and
  `engines_ruled`), `ruled` for the arms' answers, `RULES`, and `read` for the groups.
- `dev/ocr_eval/common.py`: `use_set`, `drop_caps_settings`, and `hold` for the run's lock.
- `grabar_shared.text.letters` and `apostrophe_i`; `dev/ocr_eval/typed.same`;
  `dev/ocr_eval/score.edits` and `normalize`; `grabar_shared.stats`' Clopper–Pearson
  bounds. The bootstraps are the scorer's own, seeded.
- `experiments/chashots_pilot/bible_check.py`: `letters`, `fit`, `MATCH_SHARE` and
  `MIN_LETTERS`. The cache is read through `parse_arak29` directly, and lines are placed by
  word pairs as `locate` does, within the cited book.
- The answers through `transcribe.transcriptions_dir()`, which refuses without the private
  checkout, read at a commit with `git show`; the rows under `transcribe.PRIVATE_ROOT`.
- The letter-numeral parser of `armenian-lectionary` (`dev/volume_one_readings.py`,
  `arm_to_int`), copied with a note of its source, as `bible_verse_lookup.md`'s decision 7
  recommends.

**New,** under `experiments/chashots_context/` (built 2026-12-24; `book.py` holds what it
reads from the book, `guard.py` the cap and ledger):

- `passages.py`: the citations from the machine text, the table from book names to the
  source's codes (checked book by book), the windows, `passages.jsonl`, and the chapter
  hashes that pin the cache (`check`);
- `run.py`: the two prompts (B's, and C's with the reference rules), the page loop, every
  request through the guard, and `replay`. Each arm's settings pin the system prompt and a
  sample request's hash; each page records the code commit and, for C, its passage's
  sha256. It writes predictions files (`ctx-opus-5.5-b`, `ctx-opus-5.5-c`) and raw answers
  under `grabar-chashots/runs/context_test/` (gitignored). It never imports the answers;
- `score.py`: the measures, intervals, pairs, worse lines, overwrites and bars. It refuses
  C's predictions unless the passages file and each page's passage are the ones C was
  sent. It prints counts and writes per-line rows to
  `grabar-ocr-private/books/chashots/context_test/<commit[:12]>/`;
- tests, with fake clients and no paid call: the guard and ledger, every error path of a
  send and of a page's later asks, the run's lock and refusals, `replay`, the passage
  windows on a made-up Bible, the pins, and the scorer on synthetic lines;
- a README: how to run, and the results as counts.

**Privacy.** No typed text, line text or reference text goes into this public repo: the
results here are counts and rates, as the pilot's README gives. The per-line rows hold
answers and go to `grabar-ocr-private`. The reference text stays in its cache, outside
every repo.

## 6. How a result would be used

The Ճաշոց's cycle-1 plan is decided, and its groups, seed and bundle are frozen. **No
result of this test moves a line between cycle 1's groups, changes a prefill, or touches
the plan, its release bar or its audit.** Nothing from it is loaded into the labeler.
A result feeds later work, each with its own plan and the maintainer's decision:

1. **A second vote, in cycle 2.** Cycle 2's routing rule could require the arm to agree with
   the current reading for a line to stay consensus, pre-registered in that cycle's plan.
   Bar 3 above is what makes this pay. Its cost, about 815 pages × $0.18–0.21 (about
   $150–175, half that on batch), is decided then.
2. **A later pass over cycle 1's output:** a consensus line where the arm's letters differ
   from the released text becomes a report for a person. As with `bible_verse_lookup.md`'s
   use a, a confirmed report counts as a fix, never as an audit find, so the bound's
   arithmetic is untouched.
3. **A better draft for a later pass over flagged lines,** if B or C fixes more than it
   breaks there. A reviewer still sees the image.
4. **The choice of corrector for a third book.**
5. **A null result,** recorded as such. C's overwrite rate also tells whether any
   Bible-based tool should ever write text, or only raise flags.

In no case does C's reference text become the text of a line that skips review.

## 7. Decisions

1. **The reference text for C.** a) arak29's 1895 text, already on disk; b) shavigh.am's
   Grabar, 14 books on disk, the rest fetched; c) Zohrab 1805, scans with no text; d) no C.
   **Recommend a:** nothing to download, the whole Bible, and the pilot reads it already.
   It stays in its cache and goes to the API only as context. This settles
   `bible_verse_lookup.md`'s decision 3 for this private test only, not for any published
   use.
2. **B's image.** a) every line's crop, as `jv4-all`; b) the page image; c) both.
   **Recommend a:** it is what was measured, and a page image shrunk to the API's limit
   loses the marks at issue.
3. **Run both B and C.** **Recommend yes:** B is the control for C (C − B is the
   reference's effect) and for the model's own memory of the Bible.
4. **Standard calls or Anthropic's batch API.** **Recommend standard:** about 22 requests,
   upper $7.75. `correct.py`'s `--batch` is Gemini's only, so batch would need new code to
   save $2–3.
5. **The guard:** a hard cap of $11.00, one ledger across stages, `max_tokens` 16,000, and a
   key of its own with a $12 workspace spend limit if the Console offers one.
   **Recommend as written.**
6. **The scored set and when it is read:** done ceiling and key lines at a named commit,
   bad crops out, the decision taken once at the commit where p.520's key is finished
   (about 299 lines). **Recommend as written.**
7. **The bars** (section 3, "The gain needed to be worth it"), fixed before the run.
   **Recommend as written.**
8. **Stage 2:** run the better arm on unseen pages sized from the ledger (9–19 pages). The
   maintainer then rules on each line where its letters differ from A's. The pilot's Opus
   differed from Gemini in letters on 44 of 906 lines (4.9%), so that is roughly 4 lines a
   page, fewer with Gemini's reading shown. This measures how often the arm's changes are
   right on lines it wasn't tuned on. **Recommend deciding after stage 1,** and only if
   bar 1 holds.
9. **Where results go:** counts in `experiments/chashots_context/README.md`; per-line rows
   in `grabar-ocr-private`; raw answers under `grabar-chashots/runs/` (gitignored).
   **Recommend as written.**
10. **The smoke page:** p.102, with no typed lines. Parsing, alignment and its passage
    windows are checked there by eye, and no prompt changes after a scored line is seen.
    **Recommend as written.**

**Decided with the runner** (maintainer, 2026-12-24):

- **Bar 4's overwrites** are counted over every line of a page C was shown a passage for,
  the lines a window holds reported apart from the rest (headings and rubrics among them),
  since C sees the whole passage. Bar 4 uses the totals.
- **Bar 2's exact-line route** holds only with no letter line broken (the strict reading
  of "no letters harm").
- **Lines typed illegible** are left out of the scored set, as bad crops are.
- **The ledger** is kept at `~/.config/grabar-ocr/context_test/ledger.jsonl`, apart from
  every checkout and data root.

## Order of work

1. This plan, and the maintainer's decisions.
2. The code PR: `experiments/chashots_context/` and its tests (section 5), reviewed before
   any spend. A dry run prints the projected cost.
3. The maintainer's go-ahead for the spend. Then, from the main checkout (its `.env`): the
   smoke page, checked; then the 10 pages, both arms page by page, under the guard.
4. Scoring at the decision commit (decision 6); the counts written up in the
   experiment's README; the result against the bars.
5. Stage 2, if decided (decision 8), within what the ledger leaves.
