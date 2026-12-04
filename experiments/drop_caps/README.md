# Drop-cap lines: the capital shrinks the text the engines read (2026-11-26)

**Question.** On the 371 lines found to open with a drop capital, the two OCR engines
disagree on 13.9% of characters (20.8% on the 205 of them marked with an `initial` op),
against 2.0% on other lines. v4 fell back on 4 such lines in the ceiling run (`p483.003`,
`p508.011`, `p510.054`, `p520.023`, each a heading that opens with a drop capital),
keeping Paddle's reading, because its answer was too far from both readings to accept. Is
the capital the cause? A line crop holds the whole capital, about 5 x-heights tall, and
both recognizers scale every crop to a fixed height, so the text is read smaller than it
would be on its own: at about 60% of its size for the median line, and at a quarter to a
half in the tallest quarter of crops.

**Answer: yes, through the crop's height.** With the capital taken out and the crop cut to
the body text, the engines' disagreement falls from 13.9% of characters to 2.9%, near the
2.0% of other lines (13.1% to 2.9% when the capital is left out of every reading, so both
sides cover the same text). Whitening the capital but keeping the crop as tall leaves it
at 12.9%,
so it is the height the capital adds, not the capital's shape, that the engines stumble on.
On the 4 fallback lines both engines then agree on the body text, apart from one
letter-numeral.

## What was run

`run.py` here, on the 14,709 verified lines (pp.453–643). The engines read the crops as of
`main` 1914080 (2026-11-26); the tables were rescored on 2026-12-03, after `line_op`
stopped counting one ordinary line (`p460.069`) as a drop cap. The 371 remaining crops are
the same, pixel for pixel, as the ones read then.

1. **Finding drop caps from the ink**, not from review ops. A line's drop cap is the
   tallest blob in the left quarter of its crop, at least 3 times the text band (median
   blob top to median blob bottom, about the x-height). The capital's other pieces join it:
   blobs off the text band beside it (a Շ's hook and foot, a swash) and a second stroke
   nearly as tall (Ա). A capital touching the first letters is one blob with them; it is
   capital only up to its last column that reaches outside the band.
2. **Four crops of each line:**
   - `orig`: `crops.line_crop`, what the engines read today.
   - `blank`: `orig` with the capital whitened, the crop otherwise unchanged (as tall, as
     wide). This separates the capital's height from its shape.
   - `body`: the capital whitened, its empty columns closed up, the crop cut to the body
     text's rows.
   - `scaled`: `body` with the capital shrunk to the body's capital height and set in
     front, so the line keeps its first letter. This keeps the capital in the reading, so
     it checks that `body` doesn't score better only by leaving out a hard letter.
3. **Both engines on all four**, with the Phase 11 settings: Tesseract `hye-calfa-n`
   (`--psm 13`, whitelist) and `paddle-calfa-tiny` (recognition only).

The `orig` readings match the committed ceiling predictions on 361 (Tesseract) and 363
(Paddle) of the 371 lines. Every mismatch is on one of 15 lines, all on pp.457–462, where
boxes were edited after the committed predictions were read from them; on the other 356
lines both engines read the crop exactly as committed. The
comparison row, "other lines", comes from the committed predictions, not a re-run.

Nothing is typed for this: the measure is how far the two engines' readings are apart
(after the scorer's normalization, edits over Tesseract's length; over the longer reading
it is 13.5% / 2.9% / 3.4% for `orig` / `body` / `scaled`), checked against v4's corrected
text and the few typed lines.

**Like for like.** `blank` and `body` readings lack the capital; `orig` and `scaled` have
it, so they also pay for disagreeing on it. Each comparison is therefore also given with
the capital left out everywhere: the first character dropped from the `orig` and `scaled`
readings (and from v4's text). That is the capital when an engine read it as one letter;
when it read it as none or two, the cut is off by one, which costs at most an edit or two
on that line.

## Results

**Drop caps found: 371.** 205 of the 215 lines with an `initial` op, and 166 lines without
one. All 166 were checked by eye on contact sheets: 163 are real drop caps that the line
boxes took in by themselves (the 2026-11-17 rule that grows a box over the letters it cuts,
`unclip.py`, takes in a capital the box already touches, so review didn't need the Initial
tool for it), and 3 are headings with an enlarged capital (`p486.056`, and Vol II's day
headings `p595.003` and `p599.028`). The 205 with an op weren't checked by eye: review had
already marked each as a drop cap. (The first run counted 206 of 217: a layout split had
handed one line's op to every part, so `p460.069`, an ordinary line, was taken. `line_op`
now takes an op through a split only where its box overlaps the line, which also takes the
op off `p460.084`, a line too short to read that had counted as a miss.) Most day headings
(`6. ԵՐԿՈՒՇԱԲԱԹ.`) have a capital under 3 bands, among small capitals, and aren't found: a
different layout. Of the 10 `initial`-op lines not found, 7 are Հ, whose slanting stroke
is shorter than 3 bands.

**The engines' disagreement** (share of lines where the readings differ; edits as a share
of characters):

| lines | crop | lines | characters |
|---|---|--:|--:|
| all 371 | `orig` | 85.7% | 13.9% |
| | `blank` | 83.0% | 12.9% |
| | `body` | 49.3% | **2.9%** |
| | `scaled` | 54.7% | 3.4% |
| 205 with an `initial` op | `orig` | 90.7% | 20.8% |
| | `blank` | 90.2% | 19.0% |
| | `body` | 57.1% | 3.6% |
| | `scaled` | 65.4% | 4.3% |
| 166 without | `orig` | 79.5% | 6.1% |
| | `blank` | 74.1% | 6.0% |
| | `body` | 39.8% | 2.0% |
| | `scaled` | 41.6% | 2.3% |
| other lines (13,756) | `orig` | 34.1% | 2.0% |

Three checks on this:

- **It isn't the capital letter itself.** With the capital left out of every reading
  (characters; lines in brackets):

  | `orig` | `blank` | `body` | `scaled` |
  |--:|--:|--:|--:|
  | 13.1% (80.1%) | 12.9% (83.0%) | 2.9% (49.3%) | 3.1% (52.3%) |

  So disagreeing on the capital adds under a point to `orig`, and the drop to `body` is in
  the body text.
- **It isn't lost text.** The `body` readings are as long as the `orig` ones (26.8 against
  26.5 characters, Tesseract) though they lack the capital.
- **It grows with the crop's height.** By how much taller the `orig` crop is than the
  `body` crop, in quarters of the 371 lines (characters):

  | `orig` height / `body` height | `orig` | `blank` | `body` |
  |---|--:|--:|--:|
  | 1.10–1.61 | 8.5% | 8.4% | 3.6% |
  | 1.61–1.70 | 6.9% | 6.9% | 2.4% |
  | 1.70–1.86 | 6.9% | 6.5% | 2.5% |
  | 1.86–3.93 | 37.1% | 32.8% | 3.1% |

  Every quarter reads better from `body`, but the tallest quarter holds most of the
  disagreement: it is a threshold more than a slope. This is also why the marked lines
  read so much worse than the unmarked ones (20.8% against 6.1%): their capitals are
  larger (median 5.27 bands against 4.87) and their crops taller (1.78 against 1.67 times
  the body).

**Against v4's corrected text** (the 232 drop-cap lines on the 103 corrected pages). As
read: `blank` and `body` against v4's text without its first letter, `orig` and `scaled`
against all of it. Like for like: the capital left out of every reading and of v4.

| crop | Tesseract, as read | Paddle, as read | Tesseract, like for like | Paddle, like for like |
|---|--:|--:|--:|--:|
| `orig` | 11.7% | 4.9% | 11.8% | 4.1% |
| `blank` | 11.3% | 4.9% | 11.3% | 4.9% |
| `body` | 3.9% | 2.4% | 3.9% | 2.4% |
| `scaled` | 4.2% | 2.7% | **3.8%** | **2.4%** |

This favours `orig`: v4 was made from the `orig` readings, and on the 4 fallback lines its
text *is* Paddle's `orig` reading. It also counts some differences no crop could remove:
of the 28 lines where both engines agree on `body` but differ from v4, the ones looked at
include v4's punctuation and the `՚` its `՚ի` rule adds, along with real misreadings (դ for
գ) and one letter lost with the capital (`p458.063`, `րրորդ` for `րկրորդ`).

**The 4 fallback lines**, `body` crop (both engines agree on each, except the
letter-numeral on p510):

| line | `orig`, Paddle | `body`, both engines |
|---|---|---|
| `p483.003` | `(ԱՏԻ ԿՐԿ. Ի ԳԻՇԵՐԻՆ` | `ԱՏԿԻ ԿԻՒՐԱԿԷ. Ի ԳԻՇԵՐԻՆ` |
| `p508.011` | `աթ, տն էսրոյն րիդորիԼու` | `աբաթ. տօն է սրբոյն Գրիգորի Լու-` |
| `p510.054` | `արթ 3 Տօնէ րոյն Գիորի` | `աբաթ գ3. Տօն է սրբոյն Գրիգորի` (Paddle `գձ.`) |
| `p520.023` | `արաթ. ծoն էՇակթինորոյ` | `աբաթ. Տօն է Շողակաթին սրբոյ` |

**The capital itself.** On the 113 found lines with a typed `initial`, the reading's first
letter is the typed capital:

| crop | Tesseract | Paddle |
|---|--:|--:|
| `orig` | **103** | 68 |
| `scaled` | 80 | 86 |

Shrinking the capital helps Paddle read it and hurts Tesseract. `scaled` also picks up an
extra letter now and then from a decorated capital's leftover piece (`Ենրկրորդ`).

**The 12 typed drop-cap lines** (the ceiling lines typed as of 2026-12-03; edits from the
typed line; `blank` and `body` lack the capital, so they start 1 behind): `scaled`
Tesseract is exact on 8 and 1 edit off on 4; `body` Tesseract, less the missing capital, is
exact on 5, 1 off on 6 and 2 off on 1; `orig` Tesseract was 9 edits off on `p460.031`.
Paddle, less the missing capital, does better from `body` (4 edits in all) than from
`scaled` (8).

| line | `orig` T / P | `blank` T / P | `body` T / P | `scaled` T / P |
|---|---|---|---|---|
| `p457.006` | 1 / 1 | 3 / 2 | 2 / 2 | 1 / 1 |
| `p458.051` | 0 / 0 | 1 / 1 | 1 / 1 | 0 / 0 |
| `p460.020` | 0 / 1 | 1 / 1 | 2 / 1 | 0 / 1 |
| `p460.031` | 9 / 3 | 6 / 3 | 1 / 1 | 1 / 1 |
| `p460.040` | 1 / 0 | 2 / 1 | 2 / 1 | 1 / 0 |
| `p460.075` | 1 / 0 | 1 / 1 | 1 / 1 | 0 / 0 |
| `p462.038` | 0 / 0 | 1 / 1 | 1 / 1 | 0 / 0 |
| `p467.028` | 4 / 1 | 5 / 2 | 2 / 2 | 0 / 1 |
| `p467.061` | 6 / 1 | 3 / 3 | 1 / 1 | 1 / 1 |
| `p489.078` | 2 / 2 | 2 / 3 | 2 / 2 | 0 / 1 |
| `p505.075` | 3 / 1 | 4 / 2 | 3 / 1 | 0 / 0 |
| `p516.072` | 1 / 2 | 2 / 3 | 2 / 2 | 0 / 2 |

## What it means

- The capital is the problem through the crop's height, not its shape: whitened in place
  it still costs nearly as much (`blank`), and with the crop cut to the body these lines
  are about as easy as any other.
- For the body text, `body` and `scaled` are about equal. Like for like, `scaled` is a
  shade closer to v4 by Tesseract (3.8% against 3.9%; Paddle 2.4% on both) and better by
  Tesseract on the 12 typed lines (worse by Paddle), while the engines agree a shade more on `body` (2.9% against
  3.1%). Neither is separated from the other; either crop fixes the body text. (Read as is,
  `scaled` looked worse than `body` against v4, 4.2% against 3.9%, only because it was
  also scored on the capital.)
- The capital reads best from `orig` by Tesseract (103 of 113), and worse once shrunk
  (80), so a design that wants Tesseract's capital reads it from `orig` and the body
  apart.
- Drop-cap lines still disagree a little more than other lines (2.9% against 2.0% of
  characters, 49% against 34% of lines). Leftover pieces of decorated capitals account for
  some of it.
- Marked drop caps undercount them: 166 of the 371 have no `initial` op.

## Limits

- The measure is mostly the engines' agreement, not accuracy: only 12 drop-cap lines are
  typed. Agreement tracks accuracy here (the comparison with v4 and the typed lines move
  the same way), but a drop-cap stratum of typed lines is what will score it.
- The detector was tuned by eye on contact sheets of these lines, so its 371 aren't an
  independent count. Drop caps under 3 bands (most Հ) are missed, and 3 of the 371 are
  headings, not drop caps; they stay in the tables. Where the capital touches the next
  letter, the cut can take a letter of body text with it (`p458.063`).
- **Swept since (2026-12-02, `SWEEP.md`):** over the whole book on the final boxes, the
  detector widened in `sweep.py` finds 444 drop-cap lines, 73 more than here (31 Vol II day
  headings, 33 heading capitals, 9 drop caps, 6 of them Հ), and every typed capital. It
  also found one false line among the 372 of the first run, `p460.069`: an ordinary line
  that a layout split gave another line's `initial` op. It is left out of the tables above
  (rescored 2026-12-03 on the 371).

## The list's lines on the `scaled` crop (2026-12-03)

Phase 11, "Drop-cap work before the book-wide run", step 2. The OCR step reads every line of
the sweep's list (`data/drop_caps/review-2026.jsonl`, 444 lines; `SWEEP.md`) from its
`scaled` crop, cut by `dev/ocr_eval/drop_caps.py`, which took the cut over from `run.py` and
reproduces its 371 `scaled` crops pixel for pixel. One line is read from today's crop:
`p547.045`, rule D's broken Հ, whose capital is found only in part, so its `scaled` crop kept
the capital's dot and bar in place and added a stray stroke (checked by eye). `run.py --list`
reads the other 443 as the OCR step cuts them (`score --list`; character rates, and lines
read differently with a 95% Wilson interval):

| lines | n | crop | engines disagree, lines | characters | against v4 + rule, Tesseract / Paddle |
|---|--:|---|--:|--:|--:|
| heading capitals | 34 | `orig` | 19 (55.9%, 39.5–71.1) | 3.6% | 3.7% / 1.6% (16 lines) |
| | | `scaled` | 13 (38.2%, 23.9–55.0) | **1.6%** | 1.9% / 0.7% |
| day headings | 36 | `orig` | 28 (77.8%, 61.9–88.3) | 9.6% | 7.2% / 2.8% (18 lines) |
| | | `scaled` | 22 (61.1%, 44.9–75.2) | **3.4%** | 3.7% / 1.5% |
| drop caps | 373 | `orig` | 318 (85.3%, 81.3–88.5) | 14.0% | 11.8% / 5.0% (231 lines) |
| | | `scaled` | 202 (54.2%, 49.1–59.1) | **3.4%** | 4.2% / 2.7% |

With the capital left out of both readings the heading capitals go from 3.1% to 1.7%. The
capital itself reads worse from `scaled` for Tesseract and better for Paddle: the first
letter matches the typed initial on 105 of the 116 typed drop caps from `orig` against 84
from `scaled` (Paddle: 69 and 90), and on 106 against 84 of all 121 typed lines. On the
3 typed heading-capital lines (83 characters) Tesseract makes 4 edits on `orig` and 1 on
`scaled`, Paddle none on either. The `orig` readings match the committed ceiling readings on
427 of the 443 lines (the rest on boxes edited after the committed run, as above).

The cost is the one already known, more often on the larger capitals: a capital's leftover
piece read as a letter. By eye on contact sheets, about 22 of the 36 day headings keep a
piece of their capital (Ե's bowl, Ո's right stroke, Կ's bar) beside the shrunk one, and 4
of the 34 heading capitals (`p467.041` `Շրաբաթ`, `p518.061` `Եւր ուշաբաթ`, `p527.048`
`Շքաբաթ`, `p549.025`). The engines still disagree less on every kind; the capital check
(step 4) and the corrector have to catch the stray letter.

A second cost comes from the detector's box, not the cut: where the grown capital is only
part of the letter, the rest stays at full size beside the shrunk part, or is cut apart from
it. The list itself shows how often, on the 215 lines whose capital review boxed with an
`initial` op: on 43 the op's box (`cap_box_page`) is at least 1.4 times as wide or 1.3 times
as tall as the detector's (`cap_box`). They are 11 Ի, 9 Ե, 5 Հ, 2 Ա, 2 Վ, a Զ, a Ն, an Ո and 11
untyped capitals. That is a lower bound: a line with no op has no second box to check it
against. 11 of the 12 typed Ի have a detector box only as wide as the stem (22–28 px; only
`p463.001` is whole), and the bowl stays full size after the shrunk stem. On a contact sheet
of 14 such lines, Ե keeps its middle and foot strokes in place, the foot below the line,
`p459.077`'s Զ keeps its right half and foot, and 3 Վ (`p494.004`, `p512.072`, `p538.057`)
leave the tail below the line. All of these lines are in the list, so the `scaled`
measurements here and above include them. The next section tries two fixes; neither was adopted.

## The capital's whole letter: two fixes measured, not adopted (2026-12-04)

Two ways to take in the pieces of a capital the grow rule leaves out, each scored against
today's rule (`drop_caps.capital`) on the same 443 lines (`run.py --list --cap
list|op|widened`). **Neither was adopted** (maintainer, 2026-12-04): a simple rule that
never takes body ink is worth more than the best score, because its failures are easy to
understand. Missing part of a capital is easier to debug than missing a letter of the body.
All the numbers here were measured on the cut at c340019: the grow rule's stroke bar at 0.5,
before #87.

- **The op cut** (`run.py`'s `op_cap`). Where review drew an `initial` op (214 of the lines
  read from `scaled`), the capital also takes every blob that box holds at least half of.
  On a day heading it takes only blobs from the grown capital's left edge onward, because
  the box can hold the `6.` in front of the capital. Without that limit the cut took the
  `6.` of 3 day headings (day headings 3.4% to 4.1%). With the limit on every line, it left
  Զ's left half and Ն's hook at full size.
- **A widened mask** (`run.py`'s `widen_cap`, on every line). A blob joins the capital if
  it starts within 0.75 of the capital's width past its right edge, overlaps its rows, and
  is either off the text band or holds at least twice the line's median blob in ink.

| `scaled` crop, characters the engines disagree on | today's rule | op cut | widened |
|---|--:|--:|--:|
| heading capitals (34) | 1.6% | 1.6% | 2.2% |
| day headings (36) | 3.4% | 3.4% | 5.0% |
| drop caps (373) | 3.4% | 2.7% | 4.4% |
| drop caps, lines read differently (95% CI) | 202 (49.1–59.1%) | 174 (41.6–51.7%) | 208 (50.7–60.7%) |
| all 443, against v4 + rule (265 lines), Tesseract / Paddle | 4.0% / 2.5% | 3.5% / 2.3% | 5.0% / 3.5% |
| first letter = the typed initial (121), Tesseract / Paddle | 84 / 90 | 102 / 109 | 94 / 102 |
| typed ceiling lines (15, 421 characters), edits Tesseract / Paddle | 5 / 8 | 3 / 6 | 5 / 9 |

The op cut scores best on the drop caps. The tie on the headings holds by construction: no
heading capital has an op, and on the 5 day headings that do, the cut adds nothing. All
121 typed lines have an op, so its gain is measured only where it acts. The widened mask
is worse than today's rule everywhere: the body letters it takes cost more than the pieces
it adds.

**Why the op cut wasn't adopted: it takes body ink.** It changes the capital on 52 lines.
On a contact sheet of every blob it adds (58), 12 aren't the capital's (21%, 95% CI
12–33%). One is a speck (`p459.077`). The other 11 are the body's first letter or its first
stroke, on `p457.003`, `p459.020`, `p460.056`, `p479.078`, `p506.051`, `p508.011`,
`p510.054`, `p512.072`, `p520.023`, `p544.014` and `p548.028`. On those 11 lines both
engines now drop or misread that letter: Առաջին → Աաջին, Շաբաթ → Շսբաթ, Աւագ → Աագ,
Վեցերորդ → Վցերորդ. Review's box reaches into the body, mostly beside a Շ, Ռ or Ա whose
own box already spans it, so no simple setting separates the pieces from the body letters:

- **≥80% inside instead of 50%:** loses 4 real pieces (`p463.010`, `p498.051`, `p508.037`,
  `p534.083`) and keeps 5 wrong blobs.
- **Gap from the grown capital:** 0 px for 8 of the 12 wrong blobs.
- **Blob area:** the ranges overlap (wrong 77–560 px, right 168–1,173 px).

The 50% threshold decides 7 blobs that are 40–60% inside the box: it takes 3 (`p498.051` and
`p508.037` rightly, `p510.054` wrongly) and leaves out 4 body letters. (A day heading's `.`,
`p614.051`, 53% inside, is kept out by the left-edge limit, not the threshold.) The cut
would also act only where a person drew an `initial` box, so on a document without review it
does nothing.

`run.py boxes` measures each way against review's boxes on the 214 lines that have one.
It counts the lines where review's box is still at least 1.4 times as wide or 1.3 times as
tall as the capital found (cut in part), and those where the capital found reaches more
than 8 px past review's box on the right:

| capital | cut in part | past review's box |
|---|--:|--:|
| today's rule | 42 | 23 |
| op cut | 13 | 27 |
| widened, gap 0.75 × width, ink 2× median (the setting scored above) | 22 | 60 |
| widened, the other 5 settings (gap 0.5 or 0.75, ink 2, 2.5 or 3×) | 31–40 | 31–53 |

**Today's rule against the same test.** Most of the 23 lines past review's box are the
capital's own pieces that review's box left out: Ա's foot, Ի's bowl, Ե's lower bowl. On
contact sheets of every blob in today's capital that lies mostly outside review's box (19
lines), 7 are body letters: `p458.063`, `p463.001`, `p470.057`, `p494.031`, `p499.005`,
`p545.036` and `p640.003`. Six are a tall letter (կ, ի) that the grow rule's `stroke`
clause takes as a capital stroke; `p545.036` also takes an accent above the body. The
`stroke` clause takes the same kind of letter on 2 lines without an op, `p518.061` and
`p539.083`, so it takes body ink on 9 of the 443 lines. The 229 lines without an op have no
box to check other body ink against.

## Reproducing it

```
uv run python experiments/drop_caps/run.py crops                       # needs the page renders
.venv_ml/bin/python experiments/drop_caps/run.py tess
dev/lineseg_survey/.venv-hyocr/bin/python experiments/drop_caps/run.py paddle
uv run python experiments/drop_caps/run.py score
```

The same four steps with `--list` cut and read the list's lines into `runs/drop_caps/list/`;
add `--cap op` or `--cap widened` for the two ways of finding the capital that were tried and
not adopted
(`runs/drop_caps/list-<cap>/`).

The tables were rescored from the 2026-11-26 readings after `p460.069` was dropped: `crops`
on the current boxes makes the same 371 crops, so the engine steps needn't be rerun.

Outputs go to `runs/drop_caps/` (git-ignored): the crops, `lines.json` (each line found,
its capital's box and whether it has an `initial` op) and each engine's readings. Both
engines are deterministic: a rerun reproduces the tables, as long as the verified boxes
are the same.
