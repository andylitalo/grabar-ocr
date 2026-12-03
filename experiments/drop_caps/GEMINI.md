# Drop capitals: Gemini 4 argon as a reader and as a confirmer (2026-12-03)

Phase 11, "Drop-cap work before the book-wide run", step 3. Does argon, the trio's Gemini
corrector, read a drop capital from its crop well enough to confirm the engines'
capitals, and on which ones?

**Answer: no, not as a reader or as a tie-breaker; decided below that argon confirms no
capitals.** Argon reads 74 of the 113 typed
capitals the engines also read (65.5%), against Tesseract's 103 (`orig`) and Paddle's 86
(`scaled`). Requiring all three readers to agree accepts no wrong capitals, but it sends
50 of the 113 to a person instead of 30. As a tie-breaker on the capitals the engines
disagree on, it adds 4 wrong ones.

## What was run

`gemini_capitals.py` here. The capitals are the 122 lines of `drop_cap_lines.jsonl` with a
typed `initial`: the 113 that `run.py` finds and 9 that the sweep added. Each capital's crop is
the line crop (`crops.line_crop`) cut to the list's `cap_box`, with 6 px around it. Each crop
goes alone to `gemini-4-argon`, with `correct.py`'s Gemini settings (thinking budget 512),
asking for the one letter or `?`. The answers are in `gemini_capitals.jsonl` (committed). The
run took 122 calls, 147,187 tokens in and 610 out (no thinking tokens were reported), so
$0.60 at $4 / $20 per MTok.

The engines' capital is the first letter of their reading, as `run.py score` counts it:
Tesseract on `orig` and Paddle on `scaled` (`runs/drop_caps/`, which `run.py` makes for its
lines only, so the 9 new lines have no engine readings).

## Results

**As a reader** (the answer is the typed capital):

| reader | on the 113 | on all 122 |
|---|--:|--:|
| argon | 74 (65.5%) | 77 (63.1%); no letter (`?`) on 14 |
| Tesseract `orig` | 103 (91.2%) | – |
| Paddle `scaled` | 86 (76.1%) | – |

Argon gets 5 of the 5 day headings and 72 of the 117 drop caps. On the 9 new lines it gets
3. They hold 7 Հ (5 drop caps and the day headings `p614.051` and `p632.048`). It misses 4
of the 7 Հ (3 `?`, 1 read as Լ), the damaged Զ (`p459.077`, `?`) and one Ե (`p463.010`,
read as Է).

**As a confirmer**, on the 113. The engines agree on 83 and differ on 30:

- **On the 83 they agree on**, the engines are right on 81. Argon agrees on 63 of the 81 and
  dissents on 18. The 2 the engines get "wrong" are day headings (`p568.070`, `p584.019`),
  where their first letter is the numeral `6`. Their capital sits after `6. `, so this is
  an artefact of counting the first letter; step 4 reads the capital at its position.
  Argon reads both right (Հ).
- **On the 30 they differ on**, argon is right on 9. It sides with Tesseract on 7 and with
  Paddle on 6, and matches neither on 17.

| policy | accepted without a person | wrong among them (95% upper) | to a person |
|---|--:|--:|--:|
| none: the engines agree | 83 | 2, both the day-heading artefact (7.4%) | 30 |
| flagged only: argon breaks the tie | 96 | 6 (12.0%) | 17 |
| every: all three agree | 63 | 0 (4.6%) | 50 |
| every + tie-break | 76 | 4 (11.6%) | 37 |
| argon alone | 103 | 29 (36.3%) | 10 |

Leave out the 2 day headings, and the engines' agreement has accepted no wrong capital:
0 of 81 (95% upper 3.6%, one-sided Clopper–Pearson, as in `dev/ocr_eval/typed.py`).

## Where argon goes wrong

Judged by eye on a contact sheet of its 45 misses. Most are misreadings of whole glyphs:
- Շ read as Հ (`p508.011`, `p510.054`, `p520.023`). The box holds the whole letter, the
  C-stroke and the detached tail.
- Չ read as Զ (6 lines).
- Ա read as Ս (4 lines, all on pp.460–461).

Only 1 of the 45 misses (`p547.045`) is on a rule-D box, which holds part of the capital.
Boxes that hold little more than the stem explain some Ե misses (`p535.075`), but not all of
them (`p509.076` has the bowl too).

## Decided: argon confirms no capitals (maintainer, 2026-12-03)

"Argon doesn't seem to be good enough to review capitals." The capital check (step 4) uses
the engines only. A capital they disagree on, or can't read, goes to a person. Step 4 must
read a day heading's capital at its position (after `6. `), not as the line's first letter:
that is the source of the 2 "wrong" agreements above.

## Limits

- One answer per capital, at one setting. Argon isn't deterministic, so a rerun could move
  a few capitals.
- Argon was shown the capital alone. Shown the line or its neighbours, it might do better,
  but that would be a different design (the line corrector already sees the line).
- The 113 are `run.py`'s typed lines; the engines didn't read the sweep's 9.

## Reproducing it

```
uv run python experiments/drop_caps/gemini_capitals.py crops     # needs the page renders
uv run python experiments/drop_caps/gemini_capitals.py score     # needs run.py's readings in runs/drop_caps/
```

`read` (paid) sends only capitals that have no answer yet, so a rerun of it sends nothing.
