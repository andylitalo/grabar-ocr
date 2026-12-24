# Practice key, page 530: review sheet

Made 2026-12-24T00:00:00+00:00 from the key in `<tmp>/private/transcriptions/practice` and the seed bundle `<tmp>/bundle`.

You are verifying a practice answer key: the maintainer typed every line of this page
blank, and the key becomes both the page's final text and the answer contributors are
scored against. Check **every** line against its crop, not only the ones marked for
attention: the OCR readings are there to point at likely slips, and they can be wrong
where the key is right.

- Literal, as printed: keep pativ abbreviations with ՟, punctuation as printed. The fold
  makes look-alikes the same (`.` and `․`, `:` and `։`, `-` and `֊` at a line end), so
  they never make a key wrong. A standalone ի is stored as `՚ի` (the ՚ի rule).
- A poorly printed letter (faded, poorly inked, or blurred by the scan, so that on its
  own it looks like another letter) is keyed as the letter the context makes clear: mark
  the line `agree` and tell the maintainer, who records it with `practice worn`. Type a
  letter as printed only when the print clearly has a misprint: for ճոնաւորութիւն, type the
  ո, even though ճգնաւորութիւն is obviously meant. Mark `key-wrong` if the key corrected
  one.
- Open `context/<id>.png` (the page around the line) when the crop alone doesn't settle
  a letter.
- Record each verdict with the command under the line (it names the key version you
  saw): `agree`; `key-wrong --note "<the reading the print shows>; <why>"`; or
  `unsure --note "<what is unclear>"`. A retyped key line needs a new verdict: rerun
  `check` for a fresh sheet.

## Summary

- lines: 4; typed: 3; not typed: 1 (p530.001)
- the key is the three correctors' reading after the fold on 2 of 3 typed lines
- marked for attention (1): p530.003
- verified (typed, and agree at the current key): 1 of 4 lines
- poorly printed letters recorded: 1

## Lines

### p530.001 · display · NOT TYPED

![p530.001](crops/p530.001.png)

The key has no `done` text for this line: type it in `/transcribe?set=practice`, then rerun `check`.

### p530.002 · drop-cap

![p530.002](crops/p530.002.png)  
[the page around it](context/p530.002.png) · region `p530/eba9da7a15b3bab4` · key version `fee12d227424`

| reader | reading | = key after the fold |
|---|---|---|
| **key** | `Հոգւոյն` | |
| argon | `Հոգւոյն` | yes |
| opus | `Հոգւոյն` | yes |
| gpt | `Հոգւոյն` | yes |
| tess-calfa-n | `Հոգւոյն` | yes |
| paddle-calfa-tiny | `Հոգւոյն` | yes |

- correctors agree with each other: yes; the key is their reading: yes; seed group: consensus
- key flags: none
- capital: key Հ; typed Հ, draft Հ: agree
- verdict: **agree** (current, 2026-12-24T00:00:00+00:00)
- record: `uv run python -m dev.line_review.practice verdict p530.002 agree --key fee12d227424`

### p530.003 · vol1-body · attention

![p530.003](crops/p530.003.png)  
[the page around it](context/p530.003.png) · region `p530/649e91a4d0f454f3` · key version `5f5d2e36f8da`

| reader | reading | = key after the fold |
|---|---|---|
| **key** | `օր 'ի Զատկէն:` | |
| key as stored | `օր ՚ի Զատկէն։` | |
| argon | `օր ՚ի Զատկէն։` | yes |
| opus | `օր ՚ի Զատկէն։` | yes |
| gpt | `օր ՚ի Զատկէն` | **no** |
| tess-calfa-n | `օր ի Զատկէն։` | **no** |
| paddle-calfa-tiny | `օր ՚ի Զատկէն։` | yes |

- correctors agree with each other: no; the key is their reading: **no**; seed group: consensus
- key flags: none
- poorly printed: `Զ` at 6 looks like `Ջ` (current)
- verdict: none yet
- record: `uv run python -m dev.line_review.practice verdict p530.003 agree --key 5f5d2e36f8da`

### p530.004 · vol1-body

![p530.004](crops/p530.004.png)  
[the page around it](context/p530.004.png) · region `p530/da417d47c18bb412` · key version `2f827dca0bdd`

| reader | reading | = key after the fold |
|---|---|---|
| **key** | `րական դձ. տէրն` | |
| key as stored | `րական դձ․ տէրն` | |
| argon | `րական դձ. տէրն` | yes |
| opus | `րական դձ. տէրն` | yes |
| gpt | `րական դձ. տէրն` | yes |
| tess-calfa-n | `րական դձ. տէրն` | yes |
| paddle-calfa-tiny | `րական դձ. տէրն` | yes |

- correctors agree with each other: yes; the key is their reading: yes; seed group: consensus
- key flags: none
- verdict: **key-wrong** (stale: made on another key text, 2026-12-24T00:00:00+00:00): the print: րական
- record: `uv run python -m dev.line_review.practice verdict p530.004 agree --key 2f827dca0bdd`
