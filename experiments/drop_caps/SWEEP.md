# Drop-cap lines: the sweep for missed ones (2026-12-02)

Phase 11, "Drop-cap work before the book-wide run", step 1: run the detector over the whole
book on the final line boxes (the `review-2026` layout, `data/verified_lines/` at `main`
b5fb2d9), look for the drop caps it misses, and tune it until a pass turns up no new ones.

**Result: 444 drop-cap lines, 73 more than the 371 `run.py` finds.** The list, by line id,
region and kind, is `data/drop_caps/review-2026.jsonl` (`common.DROP_CAPS`; it was
`drop_cap_lines.jsonl` here until the OCR step took it up, which added each capital's
box on the page, `cap_box_page`, and where it came from, `cap_from`). Every typed capital is now found (122 of 122,
was 113). No line in the list was found to be a false one by eye (one found in review, `p460.069`, is
fixed: see "How it was checked"), and a last pass with
every threshold loosened found no new ones.

## What was missed

| kind | new | why `run.py` missed it |
|---|--:|---|
| Vol II day headings, `6. ԵՐԿՈՒՇԱԲԱԹ.` | 31 (36 in all) | mostly a capital under 3 of the line's own text bands (the small capitals after it make the band large); a few boxes under 1.5 page lines |
| heading capitals (`Շաբաթ. Տօն է …`, `Ուրբաթ. Հարց …`) | 33 | the line's box is under 1.5 page lines, which `run.py` skips |
| Հ drop caps | 6 | Հ is a dot and a short slanting bar: no single blob reaches 3 bands |
| other drop caps | 3 | p463.010 and p480.058 (small Ե, 2.4–2.6 bands); p459.077 (a damaged Զ in pieces) |

The engines' readings of today's crop (committed book-wide `tess-calfa-n` and
`paddle-calfa-tiny`) say how much the capital costs on each kind:

| lines | n | lines read differently | characters |
|---|--:|--:|--:|
| `run.py`'s 371 | 371 | 85.4% | 13.9% |
| new drop caps | 9 | 77.8% | 26.2% |
| new day headings | 31 | 74.2% | 6.6% |
| new heading capitals | 33 | 54.5% | 3.4% |
| other lines | 13,683 | 33.9% | 2.0% |

The heading capitals cost the least: the line's box is short (under 1.5 page lines), so
the text shrinks less. `run.py` already counted 3 lines of these two
heading kinds (`p486.056`, `p595.003`, `p599.028`) and called them "headings, not drop
caps"; the 4 lines v4 fell back on (`p508.011` …) are of the same kind. Here every line
with an enlarged first capital counts, since the `scaled` crop is meant for exactly that.
They take the `scaled` crop too (decided below).

## The rules

`sweep.py features` measures every line's crop (`crops.line_crop`); `sweep.py detect`
applies `rule()`. A line is a drop-cap line if any rule holds (bands are the line's own text
band, about the x-height; page bands the page's median band; page lines its median line
height):

- **A** — `run.py`'s detector, unchanged: the tallest blob in the left quarter ≥ 3 bands, the
  box ≥ 1.5 page lines (or a line with an `initial` review op). 371 lines.
- **B** — a capital grown (by `run.py`'s own rule) from any of the left quarter's 3 tallest
  blobs, not only the tallest, ≥ 4 bands, with the crop ≥ 1.6 times the body text's rows
  and ≥ 1.4 page lines. Finds Հ (the bar grows to take in the dot) and heading capitals.
  39 lines.
- **C** — the crop ≥ 1.55 page lines, the grown capital ≥ 2 bands and ≥ 0.6 of the crop's
  height, the crop ≥ 1.45 times the body text. Smaller drop caps and day headings. 28 lines.
- **E** — the crop ≥ 1.55 page lines, the capital starting 60–150 px in (after the
  numeral), ≥ 3 page bands and ≥ 1.75 bands. Day headings whose own band the small capitals
  inflate. 5 lines.
- **D** — the crop ≥ 1.9 page lines and the left quarter's ink ≥ 3 bands tall: a capital in
  pieces (p547.045's broken Հ). 1 line.

`run.py`'s `find_cap` was split into `blobs_of` + `grow_cap` so B–E can grow from another
seed; `find_cap` itself is unchanged. `run.line_op` and `run.too_short` are the crops step's
op lookup and height gate, shared by both scripts.

## How it was checked

All by eye on contact sheets (`sweep.py sheets`), in passes:

1. Lines `run.py` skips that look like misses: a tall left blob in a short box (407), crops
   tall for their text (37 at ≥ 6 bands), crops tall for the page (203 at ≥ 1.6 page
   lines). Found the Հ, the heading capitals and the day headings; the rest were ordinary
   lines with a tall letter (ր, Ի, Ջ), all-caps titles (`ԿԱՆՈՆ`, `ՏՕՆԱՑՈՅՑ`) and month
   names.
2. Candidates from the grown capital (161 lines at ≥ 2 bands and crop ≥ 1.7 times the body
   text), then the rules above.
3. The day headings cross-checked against the engines' readings: every line whose reading
   starts `<number>. <capitals>` (38; 36 day headings and 2 title-page lines). That found
   the 4 that B and C missed (`p562.003`, `p624.025`, `p630.003`, `p635.022`): rule E.
4. A last pass: every threshold loosened by 12%, plus every line of pass 1 not yet looked at
   (233 lines). No new drop caps.

The rule-A lines were not looked at again: `run.py`'s README checked the 166 without an op,
and none of the 205 with an op is a legacy `grow` op. Review found one false line
among them: `p460.069`, an ordinary right-column line. A layout split handed old
`line_069`'s key to both parts, and the op came with it; `run.line_op` now takes an op
through a split only if the op's box overlaps the line, which drops it (rule A had 372).
Of the 217 op matches, it and `p460.084` (too short to pass) were the only ones whose op
box missed the line.

## Limits

- The thresholds were set on these sheets, so the 444 aren't an independent count. Their
  margins are thin in places: day headings sit at 1.58–2.4 page lines, the ordinary lines
  closest to them at 1.51–1.55.
- `cap_box` is in the line crop's pixels: `run.py`'s box for rule A, the grown capital's
  for the others; a capital touching the next letter stops at its last column outside the
  band, as in `run.py`. Rule D's line (p547.045) has a partial box: its bar is
  in pieces. Step 2 cuts the `scaled` crop from these boxes; check them there.
- `p459.077` is found by rule E only because its damaged Զ starts 75 px in; D would find it
  too.
- Lines the engines never read (not in the committed predictions: 582 lines, mostly the
  Paschal table) are measured like the rest; none of them is in the list.

## Decided: heading capitals take the `scaled` crop (2026-12-02)

The 33 heading capitals (34 with `p486.056`, which `run.py` already had) are read from the
`scaled` crop like the drop caps, so every line in the list is. Their gain is smaller: they
disagree on 3.4% of characters against 2.0% for other lines, where the day headings are at
6.6% and the drop caps at 26.2%. The `scaled` crop's own costs (a stray letter, a letter cut
with the capital) are the same for them. They were included anyway: v4's 4 fallback lines
are headings of this kind.

## Reproducing it

```
uv run python experiments/drop_caps/sweep.py features    # ~30 s, needs the page renders
uv run python experiments/drop_caps/sweep.py detect      # the list, and the tables above
```

Each line's `kind` comes from `kinds.txt`, sorted by hand on the contact sheets: the day
headings and heading capitals by id, every other line a drop cap. The 6 Հ lines count as
drop caps, though 2 of them (`p468.075`, `p547.045`) open a weekday heading: they were missed
for the Հ's shape, not the box's height. `detect` stops if `kinds.txt` names a line the
rules no longer find. To look at them again:
`sweep.py sheets experiments/drop_caps/kinds.txt kinds`.
