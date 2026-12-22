# Տօնացոյց (Tōnatsooyts) — Source Typos & Errata

A registry of **typographical errors in the printed Տօնացոյց** (*Tōnatsooyts*, the Armenian
Church Calendar/Typikon) discovered while digitizing and validating this corpus. The
digitization is **faithful** — the transcription in `corpus/` reproduces what the page
actually prints, typos included — so this file records where the *printed source itself* is
wrong, with the evidence, so downstream consumers (e.g. the `armenian-lectionary` engine)
can correct it deliberately rather than silently.

Errata are grouped into two classes:

- **Consequential** — the typo would change a *reading or scripture citation*. A downstream
  consumer should ship the corrected value; the fix is testable against external ground
  truth (e.g. sacredtradition.am).
- **Inconsequential** — an orthographic slip in *quoted liturgical text* (a hymn incipit, a
  psalm tag, a spelling), or a slip in the *calendar apparatus* (the Paschal table and its
  explanation) that no lookup depends on, with no effect on any reading or citation.
  Recorded for transcription fidelity only; nothing downstream depends on them.

A misprint is distinct from a *poorly printed letter*: a letter faded, poorly inked or
blurred in the scan, so that on its own it looks like another letter, where the word makes
the intended letter clear. Such a letter is typed as intended and is not listed here.
Type a letter as printed only when the print clearly has a misprint: for ճոնաւորութիւն, type
the ո, even though ճգնաւորութիւն is obviously meant (maintainer, 2026-12-08;
`docs/phase_12_hosted_labeler.md`, "Text rules").

A misprint is also distinct from a *versification-convention* difference (the same
pericope numbered on a different scale), which is not an error; those are handled by the
consuming engine's `source_corrections` registry, not here.

---

## Consequential typos (affect a reading or citation)

### 1. Proverbs 8 endpoint — Eve of the Presentation of the Lord (Feb 13), First Volume p. 462

*Location:* `corpus/pages/page_0462.md:95` — «Առակ. Ը. 22. Տէր ստացաւ զիս. **վ. 24.** որ
զճանապարհս իմ պահիցէ։»

| | |
|---|---|
| **Source prints** | `Առակ. Ը. 22 … վ. 24` — "Proverbs 8:22 … to verse 24", endpoint quoted «որ զճանապարհս իմ պահիցէ» |
| **Correct** | **`Proverbs 8:22-34`** |
| **Classification** | Transposed digit — printed `24`, should be `34` |

**Why it is a typo, not a versification variant.** The Տօնացոյց cites the reading's endpoint
by quoting its closing words: «...որ զճանապարհս իմ **պահիցէ**» ("...who keeps my ways"). In
the Grabar (Classical Armenian) Proverbs, that phrase is verbatim the close of **verse 34**,
not verse 24:

- **8:24** — «Նախ քան զանդունդս գործել, նախ քան զբղխել աղբերաց ջրոց» — *"When there were no
  depths, I was brought forth; when there were no fountains abounding with water"* — has
  nothing to do with "keeping [my] ways".
- **8:32** — «Արդ, որդեակ, լուր ինձ. եւ երանելի են՝ որ զճանապարհս իմ **պահեսցեն**» — *"Now
  therefore hearken unto me... blessed are they that keep my ways"* — near-identical, but
  uses the **plural** «պահեսցեն».
- **8:34** — «Երանելի է այր որ լուիցէ ինձ, եւ մարդ որ զճանապարհս իմ **պահիցէ**, տքնիցի առ
  դրունս իմ հանապազ...» — *"Blessed is the man that heareth me... that keepeth my ways,
  watching daily at my gates..."* — the **singular** «պահիցէ» matches the Տօնացոյց's quoted
  endpoint **exactly**.

The singular verb form «պահիցէ» disambiguates against the 8:32 twin and fixes the endpoint at
**8:34**. So the pericope is `8:22-34`; the printed verse number "24" is a `3`→`2`
transposition.

**Independent cross-check.** sacredtradition.am renders this reading `Proverbs 8:22-34`
unanimously — **23/23** Feb-13 eve years and **26/26** Feb-14 (Presentation feast) years in
the `armenian-lectionary` reference cache. The Grabar Proverbs 8 source consulted:
<https://arak29.org/bible/book/tProv_8.htm>.

**Downstream handling.** The `armenian-lectionary` engine ships the corrected
`Proverbs 8.22-34` (in `_PRESENTATION_EVE_BLOCK`), which the cache already matches, so no
override is required there.

---

## Inconsequential typos (orthographic or calendar apparatus; no effect on readings or citations)

### i1. `երեւեցաւ` spelled with a doubled ե — First Volume p. 462

*Location:* `corpus/pages/page_0462.md:82` — «Տէր աստուած մեր **երեեւեցաւ**։»

| | |
|---|---|
| **Source prints** | «երեեւեցաւ» (doubled initial ե) |
| **Correct** | «երեւեցաւ» — *"[he] appeared"* (aorist of երեւիմ) |
| **Classification** | Doubled letter — spurious extra `ե` |

Occurs in the **Mesedi of the Coming** (Feb-13 eve of the Presentation), quoting Ps 118:26-27:
«Օրհնեալ եկեալ անուամբ տեառն. Տէր աստուած մեր երեւեցաւ» — *"Blessed is he that cometh in the
name of the Lord; the Lord our God hath appeared unto us."* Pure spelling slip in a hymn
incipit; it names no reading and changes no citation. Recorded for transcription fidelity
only.

### i2. The Paschal table's last letter named «ՈՉ» — explanation of the Great Paschal table, p. 640 (printed 636)

*Location:* p. 640, line `p640.050` — «…յորում է Տարե-/գիրն **ՈՉ**, եւ թուականն լինի 2440,»

| | |
|---|---|
| **Source prints** | «ՈՉ» as the taregir of 2440, the table's last cell |
| **Correct** | «ՈՇ» |
| **Classification** | Wrong letter — `Չ` for `Շ` |

The table itself (p. 641, cell `p641.582`) prints ՈՇ, and the closed form of the year
letters gives ՈՇ for 2440 (`grabar_shared.paschal`: a leap year, Julian Easter April 13 = Շ,
led by the next letter Ո). «ՈՉ» isn't a possible taregir: a leap pair is the next letter
then the Easter letter, and Չ follows Ո. The table, which is what a reader looks up, is
right; the slip is only in the explanation's prose. Docs: Phase 9, "The Great Paschal table
(p.641)".

### i3. A veradir off the epact sequence (probable) — Great Paschal table header, p. 641 (printed 637)

*Location:* p. 641, header cell `p641.017` (the column of 1922, 1941, …)

| | |
|---|---|
| **Source prints** | «ԺԴ» (14) |
| **Probably correct** | «ԺԳ» (13) |
| **Classification** | Probable wrong numeral — `Դ` for `Գ` |

The header's veradirs step by 11 (mod 30) from column to column: … Բ (2), **ԺԴ** (14),
ԻԴ (24) …. ԺԴ makes the steps +12 and +10; ԺԳ restores +11 on both sides, and it is what the
Julian epact sequence gives (25 − *d* mod 30, *d* the Paschal full moon's days after
March 21). Recorded as probable only: the book's other off-sequence value, Թ over 1919's
column (the sequence gives Ժ), keeps +11 before it and +12 after, which may be the book's own
placement of the lunar leap, so the book's rule for veradirs isn't settled here. The
veradirs change no taregir (p. 640: they "were not as necessary as the taregirs"). The
transcription keeps ԺԴ as printed.
