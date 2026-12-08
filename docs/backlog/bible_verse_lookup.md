# Bible verse lookup and capitalized chapter numerals

**Status: scoped 2026-12-06; stage 1 built 2026-12-06.** The maintainer's answers
(2026-12-06): decision 1 a, decision 2 a, decision 8 a, and of decision 5 the re-fold
command and the folded reads (the prefill replacement is out of scope with use b).
Decisions 3, 4, 6 and 7, the arak29 source, the verse lookup and every use of a match
(stages 0, 1b and 2 to 4) are out of scope for now (maintainer, 2026-12-06).

- **Stage 1, built:** the rule is in `grabar_shared.text.fold` (`chapter_numerals`;
  Phase 12, "Text rules"), with `labeler.cli refold` and the folded reads. Its gate
  holds on the frozen run: it changes only chapter and psalm numerals' case, in 4
  prefills (the 3 drafts and the garbled p550 line), 25 trio readings and 73 engine
  readings, all in Vol I; the 18 case-only trio splits agree; and it changes no typed
  record in the private checkout (`test_the_rule_changes_no_typed_answer`, counts only).
  With the `՚ի` rule on engine readings, 11 of the 18 and 39 consensus lines show one
  option (`audit_plan.count_strata` over the bundle). The other counts come from a
  scratch scan of the `cycle1` bundle, like this plan's (stage 0 commits the scan). The
  rule asks a little more than the scan's regexes: the numeral is a word of its own with
  falling decimal places, which leaves `Համբ․ 43․` and misreads like `ժէԷ` alone. The re-fold on the live
  database is the maintainer's, after the merge (`labeler_app/README.md`, `refold`): done
  (run 2026-12-07), by the README's steps 1–6 on revision `labeler-00006-xkr` (`8f81627`).
  The dry run found 183 pages and 14,127 regions; the apply changed 4 prefills and 74
  readings, and its log is committed in the private repo; a second dry run found 0 and
  0.
- **No rebuilt bundle (decided 2026-12-06).** Decision 5 expected `load` to refuse the
  original bundle after a re-fold. It doesn't: the bundle holds the raw readings and
  `load` folds them when it compares, so after `refold` the original bundle is accepted
  as unchanged, and before it, refused. So the original bundle stays the one `load` is
  checked against. Only a line's `capital` (its position and the draft's letter) is read
  off the folded prefill at build time; `refold` refuses a bundle where today's fold
  would read one differently (none on the frozen run). That case stops for the
  maintainer: a bundle rebuilt from the predictions wouldn't load either, since the
  prefill's majority (its engine and raw text) can change with the fold.
- **Naming examples in docs** (decision 8 a, the convention): a line is named by region
  id only after a private check that it has no record typed blank, as here.

The request (maintainer, 2026-12-06): many
disagreements seem to be in Bible verse snippets. Could they be resolved by looking up
the verse's wording on arak29 (`https://arak29.org/bible/book/index.htm`) from the chapter
and verse the line cites? And chapter numerals should be normalized to capitals (`ԺԱ`, not
`ժԱ`). This plan scopes both as a future investigation. Every open choice is under
"Decisions for the maintainer".

**Do after:** R0 (`docs/phase_12_hosted_labeler.md`, "Order of work"). Stage 0 and the
request to the site in stage 2 can start any time. The plan's last column places each
stage.

**Examples are named by region id** (`p478/9a43fd2931364752`), not by line id. `labeler.cli
load-gold` leaves out of gold every line whose line id appears anywhere in `docs/` (Phase
12, "Gold can grow"). Its `LINE_ID` pattern doesn't match region ids. But a region id next
to commentary that settles the line would leak the answer just the same. So the seven
regions named here were checked privately, and none has a record typed blank, the kind
that can become gold (decision 8). Two of the p478 regions have GPT-check pick records.
Picks count as answers under AGENTS.md, but a pick is never gold.
The readings quoted are machine readings, not answers. "The print" below means a line
crop looked at for this plan, with no answer file read.

## What the frozen run shows

All counts come from the frozen `cycle1` run, read in place: the trio's `+rules` readings
and the two engines' readings in `runs/bookwide/predictions/`, and the `signals-trio` page
files (group, draft, `agree`, routes) in `runs/ocr_outputs/review-2026/signals-trio/`.
Lines are in `data/verified_lines/` reading order. The scan was a scratch script, not
committed. Stage 0 commits it, so the numbers can be rebuilt.

- **Comparisons:** every reading was folded with `grabar_shared.text.fold` before it was
  compared.
- **Volumes:** the split is `book_structure.md`'s: Vol I pp.453–551, Vol II pp.553–639,
  the back matter pp.640–643. It is not `routing.SECOND_VOLUME`.
- **Groups:** the frozen ones, before `load` moved 25 lines.
- **Pick-screen counts depend on the engine draw.** When both engine readings differ from
  the trio's, the line's draw `u_engine` picks the one shown. Those counts are given as a
  range over the two draws. No *u* was computed for this plan.
- **No intervals:** every rate below counts the whole book, not a sample. The exception
  is the detector's precision.

### How citations and snippets were found

The book prints a reading as `<book>. <chapter>. <verse>. <incipit>. վ. [<chapter>.]
<verse>. <explicit>։`, for example `Եսայ. ԽԵ. 1. Այսպէս ասէ տէր. վ. 13.`. The chapter is in
letter numerals, the verse in digits. The incipit and explicit are the first and last
few words of the passage, usually 2–5 words each. Psalms are cited by number only
(`Սաղ. ԻԶ. Լուր`). `armenian-lectionary/dev/volume_one_readings.py` already parses this
form (below, "Reusable work").

The letter numerals are the lectionary's `ARM_NUM_CHARS`: the 28 letters with a value
from Ա (1) to Ռ (1000), in upper or lower case. `Ց` is left out because it has no value
there; including it would match the abbreviation `կց` in `Սաղ. կց.` (5 drafts). The
stage-1 rule uses the same letters for the same reason. Each character of the draft text
was tagged:

- **numeral:** a chapter-and-verse match `([letter numerals]{1,4})[.․] *(\d{1,3})[.․]`;
  a verse end `վ[.․] *([letter numerals]{1,4}[.․] *)?\d{1,3}`; a psalm number
  `Սաղ(մոս)?[.․]? *[letter numerals]{1,4}[.․]`;
- **book:** the abbreviation before a chapter match (`Եսայ.`, `բ. Կորն.`);
- **snippet:** the text after a citation, up to `վ.` or `։` and at most 14 words. It is
  carried across lines in reading order, so the incipit or explicit on the next line is
  counted;
- **rubric:** everything else.

**Precision:** in 30 random lines with a tagged span, every tagged span was citation or
snippet text: 30/30, a one-sided 95% lower bound of 90.5% (Clopper–Pearson). **Recall
was not measured.** One known miss is a verse number at the start of a line whose
chapter ends the line before, as in `17. Գան առ նա սադուկեցիքն.`. The counts below are
therefore a little low.

### How big it is

| | lines | share |
|---|--:|--:|
| the book (frozen run) | 14,127 | |
| Vol I | 7,354 | |
| lines with a citation numeral or a snippet | 3,295 | 23% of the book |
| … in Vol I | 3,294 | 45% of Vol I |
| … in Vol II (6,647 lines) | 0 | |
| … in the back matter (126 lines) | 1 | the colophon's note, p.642 |

By characters, 13.3% of the draft text is snippet (54,457 of 408,866), 4.0% citation
numerals and 1.8% book abbreviations. Vol II has no citations. Its lists name saints and
days, not readings.

Over the drafts, the lectionary's parser finds **1,347 citations**: 1,340 with a book it
knows and 1,299 with a verse end. Of the 1,340, 14 have a misread book abbreviation that it
corrects (`Եղեկ`→`Եզեկ`), and 7 more have an abbreviation it doesn't know. They make
1,036 distinct readings over 54 books and 434 distinct chapters, plus 284
psalm-number citations. A full lookup needs those chapters, roughly 434 chapter pages
plus the cited psalms.

### Are snippets where the disagreements are?

**Not more than other text, by the trio's readings.** Of the 2,892 frozen flagged lines,
769 are flagged because the trio disagree. The other 2,123 have the trio agreeing: 2,120
were sent by a routing rule (1,959 by hymn tone codes alone) and 3 by a fallback. All
the citation lines are in Vol I:

| Vol I | lines | trio disagree | rate |
|---|--:|--:|--:|
| lines with a citation or snippet | 3,294 | 146 | 4.4% |
| other lines | 4,060 | 299 | 7.4% |

So a citation line is *less* likely than other Vol I lines to split the trio. Of the 445
Vol I lines where the trio disagree, **113 (25%) have a marked difference inside a
citation or snippet**. In 111 of them, every difference is there. By part: snippet 79,
numeral 28, book abbreviation 8 (a line can count in more than one).

**Why it looks like more.** Pass A shows every package line on the pick screen. When the
trio agree, the screen shows the trio's reading plus one differing raw engine reading
(Phase 12, "Readings in pass A"; `readings.compose`, which skips an engine reading with a
character outside the allowlist). Audit lines are such lines.

- 2,167 Vol I consensus lines have a differing engine reading. Whether a line has one
  doesn't depend on the draw.
- On **713–737 of them, depending on each line's engine draw, the difference shown is
  inside a citation or snippet** (720 or 730 if every line drew the same engine).
- On 245–278 of those (253 or 270 if every line drew the same engine), the only
  difference is `՚ի` against `ի`, because the raw engine reading lacks the apostrophe-i
  rule.

So on a Vol I page, about a third of the audit lines that show two options mark a
difference in a snippet. Most of these are engine misreads the trio already fixed. This
probably explains the impression.

### Examples (machine readings: Gemini || Opus || GPT)

| region | readings | what a lookup could say |
|---|---|---|
| `p478/9a43fd2931364752` | `Զաքար. ԺԱ. 11.` &#124;&#124; `Զաքար. ժԱ. 11.` &#124;&#124; `Զաքար. ժԱ. 11.` | nothing: a case question (the numeral case section) |
| `p458/583f0ee1dd9310be` | `Գիրք Յեսուայ։ Դ. 14. Եւ` &#124;&#124; `… Գ. 14. Եւ` &#124;&#124; `… Գ. 14. Եւ` | the incipit, which continues on the next line (`եղեւ իբրեւ չուեաց`), settles chapter Գ or Դ |
| `p491/98057b8b1ad82a18` | `Գործք. ԺԳ. 44. Եւ` &#124;&#124; `Գործք. ԺԴ. 41. Եւ` &#124;&#124; `Գործք. ԺԴ. 41. Եւ` | Acts 14 has 28 verses, so `ԺԴ. 41` is impossible. A verse-count table catches this with no Bible text. The next line ends the reading at `վ. ԺԴ. 6.`, and the book prints an end chapter only when the reading starts in an earlier one, so that also points to `ԺԳ` |
| `p527/982143c3dbcdd66a` | `վ. 41. հինգ հազարք։` &#124;&#124; `վ. 44. հինգ հաղարք։` &#124;&#124; `վ. 41. հինգ հազարք։` | on arak29, Mark 6:41 ends `բաշխեաց ամենեցուն`, and 6:44 ends `իբրեւ արք հինգ հազար`. The explicit fits verse 44, so the majority's 41 is suspect. All three readings end in `ք`, which the 1895 text lacks: either they all misread it, or the book's wording differs. A lookup can't tell which |
| `p464/b86ceca77d6f15b0` | `վ. 19. զոգիս ձեր։` &#124;&#124; `վ. 19. զոզիս ձեր։` &#124;&#124; `վ. 19. զոգիս ձեր։` | Luke 21:19 on arak29 ends `զոգիս ձեր`. The line before cites `Ղուկ։ ԻԱ. 10.` |
| `p461/9bb252be6497a893` | `Մարգարէ Եզեկ. ԺԲ. 17.` &#124;&#124; `Մարգարէ Եղեկ. ԺԲ. 17.` &#124;&#124; `Մարգարէ Եզեկ. ԺԲ. 17.` | the book table alone settles it (`Եղեկ` is a known misreading of `Եզեկ`), with no Bible text |

## The arak29 source

Eight requests to arak29 on 2026-12-06, with no identifying details:

- the index twice: one `curl` request that got HTTP 406 (its headers weren't recorded),
  and one through a fetch tool;
- through the fetch tool: the `/bible/` page, Matthew 6, Psalm 50, Mark 6 and Luke 21;
- Mark 6 again with a plain `curl`, which got 200 and the raw bytes.

Also two find.bible pages and one web search. A plain `curl` also gets the index with a
200. `robots.txt` blocks only `/wp-admin/`.

- **Edition:** "Classical Armenian Bible [1895 Constantinople] - English Concordance
  [KJV]". find.bible (the Forum of Bible Agencies' directory, `find.bible/bibles/XCLZHR/`)
  lists the same site as "Zohrab Bible, Classical Armenian", 1805, "Public Domain". This
  plan doesn't check whether the 1895 Constantinople edition reprints Zohrab's text.
- **Orthography:** classical, the same system as the book (`եւ` as a digraph, `-ութիւն`).
  The differences that matter for matching:
  - the preposition is `ի` without the book's `՚`;
  - the full stop is an ASCII `:` in the raw bytes, never `։` (Mark 6:44 reads `հինգ
    հազար:`);
  - verse starts are not always capitalized (Matthew 6:10 begins `եկեսցէ`).
- **Wording:** in the verses fetched, the incipits on the book's lines match word for word:
  Luke 21:10 `Յայնժամ ասէ ցնոսա`, Luke 21:12 `Բայց յառաջ քան զայս`, Mark 6:30
  `Ժողովեցան առաքեալքն`. In one case the book's readings differ from the 1895 text
  (`հազարք` against `հազար`, above), so the lectionary's wording may not always be this
  edition's.
- **URL scheme:** deterministic. Chapters are at
  `https://arak29.org/bible/book/t<Book>_<n>.htm`
  (`tMt_6`, `tMk_6`, `tLk_21`, `tPs_50`, `tGen_1`, `tRev_1`), and footnotes at
  `tFootnotes_<Book>.htm`. The index has about 1,300 chapter links. The codes follow the
  Septuagint's numbering of the Kingdoms: "Թագաւորութիւններ Ա / 1 Samuel" links to
  `t1Kings_*` (1 Kingdoms). Only the Գ heading appears twice. So the map from the book's
  abbreviations to arak29's codes (`Մատթ`→`Mt`, `ա. Թագ`→`1Kings`) is written and checked
  by hand, book by book.
- **Page structure:** the header reads `Գրք. Mt, Գլ. 6 [(1895)]`. Each verse is numbered
  `6:1` in bold Western digits, and its KJV verse follows it. Every Armenian word links
  to a word-study page (`w12875.htm`) with a grammar tooltip and an English gloss.
  Footnote markers look like `[15]`, and some verses carry stray backticks. A parser
  strips the links, footnote markers and KJV blocks, and keys verses by `c:v`.
- **Psalms:** Septuagint numbering (Psalm 50 is the KJV's 51), and the superscription is
  verse 1 (`Ողորմեա ինձ, Աստուած` is 50:3). The book's psalm citations give the number
  only, so a psalm incipit is matched against the first verse after the superscription.
- **Encoding:** UTF-8 (`<meta charset=utf8>`; the file is UTF-8 with CRLF line ends),
  served by nginx. Confirmed on the raw bytes of Mark 6.
- **Terms:** "Copyright (C) 2023", with no holder named, no licence, no terms of use, no
  contact and no download. find.bible lists the text as Zohrab 1805, Public Domain. The
  digitization (the typed text, the word links, the glosses) is the site's own work, so
  fetching it in bulk is a question of courtesy and of that work's licence, not of access
  (decision 3).
- **Alternatives found:** none with a download. Phase 11 ("Rare word forms") already
  recorded that there is no Grabar Bible on disk. `bahk`'s `hub/data/bible_hy` is modern
  Eastern Armenian. A Zohrab New Testament PDF is listed in the AWOL index
  (`rbedrosian.com/Downloads/Zohrab_NT.pdf`), New Testament only and not opened.
  TITUS, Wikisource and SWORD turned up no Grabar Bible in one search. Print reprints
  exist.

**So:** a lookup by book, chapter and verse is easy once the text is on disk. Getting it
there means up to about 580 page requests to a site that states no terms for its
digitization (decision 3).

## Reusable work in `armenian-lectionary`

Read only, at its `HEAD` (`568d7b8`):

- `dev/volume_one_readings.py` parses the citation form over the old `corpus/` text: the
  letter-numeral parser (`arm_to_int`); the book abbreviations with ordinals (`BOOK_MAP`,
  84 forms naming 61 books); misread abbreviations (`OCR_VARIANTS`, 13);
  abbreviations that need an ordinal (`NEEDS_ORDINAL`); misread ordinals (`ORDINAL_NORM`);
  the citation and verse-end regexes; and the reading slots (Gospel, Apostle, Prophet,
  Psalm, Alleluia). Run unchanged over this run's drafts, it gives the 1,347 citations
  above. Its regexes accept upper-case chapter numerals only, so a `ժԱ` drops out of its
  extraction.
- `reports/volume_one_vs_engine.md`: the Vol I readings against its engine table (75%
  match exactly; most of the rest differ in verse span).
- `armenian_lectionary/data/book_names_hy.json`: English to Armenian book names, from
  sacredtradition.am. Neither repo holds any Bible text.

## Matching (stage 3)

1. **Parse** the drafts joined in reading order per page, with line-end `֊` breaks
   rejoined, using the lectionary's grammar and tables. Each citation keeps the lines
   and character spans of its numerals, its incipit and its explicit. A citation on a
   heading line and its snippet on the next lines are one record. A cross-chapter end
   (`վ. ԺԴ. 6.`) means the reading starts in an earlier chapter, which checks the start
   chapter.
2. **Normalize both sides for comparison only:** `grabar_shared.text.fold`; lower case;
   `՚` dropped (so `՚ի` = `ի`); `և` → `եւ`; punctuation removed; spaces collapsed. The
   stored text never changes.
3. **Align.** The incipit should be a prefix of verse *v*, and the explicit a suffix of
   the last verse, word by word, allowing a small edit distance per word. Each citation
   gets one outcome:
   - `ok`: both ends fit;
   - `letters`: the words fit, with *k* letters different. This gives a candidate letter
     and its position;
   - `number`: the text fits another verse or chapter better, a candidate numeral;
   - `none`: no fit, which is expected where the book's wording or versification differs.
4. **Psalms:** the incipit is matched against the psalm's first verse after the
   superscription. Psalm verses quoted with no number (`փոխ` antiphons, 166 lines; `Ալէ.`
   lines, 371, many of them only a tone reference) would need a full-text search of the
   Psalter. They are left out of this plan.

**Gate for stage 3** (to set; decision 6). It has to be met before step 9, when there
are no pass-A saves yet (pass A is step 10). Before then there are only R0's saves and
gold, too few to show that a citation's reading is right. A 95% lower bound of 0.9 needs at
least 29 right suggestions with no wrong one.

- On consensus citations: the share `ok`, `letters`, `number` and `none`. That shows how
  often the book really differs from the 1895 text.
- **A maintainer-checked sample:** a random sample of the `letters` and `number`
  suggestions on flagged lines, checked against the page crops. With 29 of 29 right, the
  lower bound reaches 0.9. One wrong in about 46 keeps it at 0.9.

## How a match could be used

| use | what it changes | risk | in cycle 1? |
|---|---|---|---|
| **a. F-check reports** (Phase 12, "How 99.9% is reached", F already names "the Grabar Bible texts") | a consensus line whose agreed snippet or numeral conflicts with the lookup is reported, like a contributor's report on a line outside the package | none to the bound: under Phase 11 rule 2 it stays in the consensus group, and a confirmed report counts as a fix, never as an audit find. It runs on stored text, which never holds a plant (plants are applied per claim and reverted in exports), and reads no gold answer | yes, at step 10 with E and F |
| **b. the draft of a flagged line** | where the trio disagree and exactly one existing reading fits the lookup on the differing span, that reading becomes the flagged line's draft (the machine draft at step 9, pass B's prefill) | it picks among the existing readings only, never new text, and never on a consensus line. Pass A's options are unchanged. It is wrong where the book departs from the 1895 text, which the stage-3 gate measures. It changes the draft rule frozen in the signals ("shared, else two of three, else corr-gemini-4-v4+rules"), so step 9's per-group point estimate is recomputed with the new rule. It also departs from "pass B corrects from the same prefill" as pass A (Phase 12, "How 99.9% is reached"). The labeler needs a way to replace a loaded prefill (decision 5) | yes, before step 9 |
| **c. a hint on the pick screen** (the verse beside the line, not an option) | what reviewers see on every citation line, audit lines included | a plant inside a snippet becomes easy to spot against the hint, while real errors elsewhere don't, so *c* would be measured too high. It would need plants kept out of snippet spans, or a stratum of its own | no: a measured trial in a later cycle |
| **d. a routing tie-breaker** | the groups | the groups are fixed at the freeze (Phase 11 rule 2). A new rule changes nothing in cycle 1's bound | no: a second cycle only, recorded before its *u* is drawn |
| **e. auto-resolution** (write the Bible's wording into the text) | the text | the book's wording can differ (`՚ի`, `հազարք`, liturgical openers), so it would add errors. On consensus lines it would also change the audited text outside the audit | never |

## Capitalized chapter numerals (stage 1)

**How often.** Chapter numerals were counted where they stand before `. <verse>.`, after
`վ.`, and after `Սաղ.`. Counts are occurrences, all-capital out of all:

| reading | all capitals | lines with a lower-case or mixed numeral |
|---|--:|--:|
| Gemini 4 v4 | 1,827 of 1,828 | 1 |
| Opus 5.5 v4-all | 1,818 of 1,825 | 7 |
| GPT 6.2 v4 | 1,809 of 1,826 | 17 |
| tess-calfa-n | 1,729 of 1,825 | 96 |
| paddle-calfa-tiny | 1,799 of 1,805 | 6 |
| the draft | 1,821 of 1,825 | 4 |

- **The draft:** 3 lines carry a lower-case chapter numeral (`ժԱ`, `ժԵ`, `ժԴ`; for
  example `p478/9a43fd2931364752` and `p478/a4339210579882e6`, where two of the trio give
  `ժ`). The fourth is a garbled line (`… եմ. մ. 8. ոոօ.եոո։`, page 550), where `մ` is
  probably not a numeral. A rule must leave such a line alone or accept the change; it
  is flagged either way.
- **Flagged for nothing else:** on 18 lines the trio's readings differ only in a chapter
  numeral's case, and 17 of them hit no routing rule. Those 17 are flagged only because
  of case, and the pick screen shows the case split as two options. Groups are fixed
  (Phase 11 rule 2), so they stay flagged in cycle 1.
- **Book ordinals are already consistent:** `բ. Կորն.` and the like are lower case in
  176 of 177 drafts. A numeral rule must not touch them. Nor may it touch tone codes,
  whose first letter is lower case by rule and whose second may be a capital
  (`TONE_SECOND` in `labeler_app/src/labeler/plants.py` includes `ՁԿՉԶ`).
- **The incipit's first letter is not uniform** (1,171 capital, 184 lower case after a
  citation in the drafts), so no rule there.

**Is a capital always right?** The print can't settle it. On four Vol I line crops (two
where the trio split `ԺԱ`/`ժԱ`, two where all three give `Ժ`), the numeral's `Ժ` is the
same glyph as the small `ժ` inside a word on the same line (`ժամանակին`). This Bolorgir
type doesn't distinguish the two in this position. So the case of a numeral is a
transcription convention, not a reading, and a reviewer can't decide it from the image.
The convention is capitals:

- Phase 12's text rules give `Ղուկ. Բ. 8.` and `ՌՅԿԴ`;
- 1,821 of the draft's 1,825 numerals are capitals;
- the lectionary's parser reads capitals only.

The typed answers were not consulted. Before the rule ships, the maintainer checks in
the private checkout that it changes no typed answer (decision 1), reporting the count
only.

**Where it goes.** A convention the print doesn't show is what the fold is for: two
typings of one printed mark, like `.` → `․`.

| place | covers | interactions |
|---|---|---|
| **a. a fold rule** in `grabar_shared.text.fold` only: a run of letter numerals in a chapter position is upper-cased | typing (on the server, like the hyphen rule; the browser's `CHAR_MAP` is context-free), seeding, gold before comparing, the labeler's scoring of plants and gold | Phase 11's scores don't move. Its scoring and consensus use `dev/ocr_eval/score.normalize` through `typed.same`, not `fold`. The rule stays out of `normalize`, because changing it would change `same`, which defines the frozen groups. The database holds prefills and options folded at `load`, so they stay split until they are folded again (decision 2). Saves are never rewritten: they keep their raw text and would be folded again on read and in the export (a change to the read and export paths; decision 5). A plant must never be a case-only change in a numeral, or the fold would undo it and score it as caught. Today's plant types (tone-code letters, confusable pairs, `՚`, `։`) aren't, which is to be checked |
| b. at seeding only | prefills and options | typed `ժԱ` stays. Gold comparison and scoring disagree with the prefill. Needs a fresh `load` |
| c. at export only | the published text (the draft at step 9, every release) | the pick screen keeps showing the split, and reviewers keep deciding it by hand |

**Recommended: a.** It also makes the lectionary's extraction see every citation.

## Plan

| stage | what | gate | effort | where it sits |
|---|---|---|---|---|
| 0 | commit the scan (`dev/ocr_eval/scripture.py` and `reports/scripture_scan.md`: the tables above, examples by region id) so the numbers can be rebuilt; recall measured on a few hand-checked pages | none: a measurement | ½ day | any time; no labeler change |
| 1 | the numeral case rule as a fold rule and its tests; the re-fold command and its run (if decided; decision 5) | the rule changes only numeral case in a chapter position on the frozen run (the 3 drafts and the 18 trio splits above, plus the one garbled line or not), and no typed answer (counted privately) | ½–1 day | after R0, before R2 invites, so contributors never see the split |
| 1b | a verse-count check: a citation whose verse is past the chapter's last verse (`ԺԴ. 41` in Acts) goes on the stage-0 report. It needs a verse-count table, not Bible text. The table's versification is checked against the book's (the Psalms differ) | the check flags no citation that a hand look finds possible | ½ day | any time, before stage 2 |
| 2 | the Bible text: the site's answer or another source; fetch the cited chapters into a cache, with a manifest of hashes; parse to `{book: {c: {v: text}}}`; the abbreviation-to-code table checked by hand | every cited chapter parses; the verse counts match the site's | ½ day after permission | ask now; build when answered |
| 3 | the matcher ("Matching") over the frozen run | decision 6: the maintainer-checked sample | 1–2 days, plus the maintainer's sample | after stage 2, before step 9 |
| 4b | the flagged-line draft choice (use b), with step 9's point estimate recomputed under the new draft rule | stage 3's gate | ½ day, plus the labeler's prefill update | before step 9's machine draft |
| 4a | F-check reports on consensus lines (use a) | confirmed reports counted as fixes; a high confirm rate against a clean audit is Phase 12's warning sign | 1 day | step 10, with E and F |

## Decisions for the maintainer

1. **Numeral case: scope and convention.** The scope is chapter numerals in a citation:
   before `. <verse>.`, after `վ.`, and after `Սաղ.`. The rule leaves ordinals, tone
   codes, years and Vol II's day numbers alone. Record "letter numerals in a citation are
   capitals" in Phase 12's text rules. The maintainer checks it against the typed answers
   privately. Options: a) chapter numerals only; b) every letter numeral, ordinals and
   tone codes aside. Recommend a: the other numerals show no case problem in this run.
2. **Where the case rule goes, and when the database is folded again.** Options:
   a) a fold rule, with the loaded prefills and options folded again before R2 (the
   command is in decision 5);
   b) a fold rule, with the database left as loaded until cycle 2;
   c) export only.

   Under a, the 18 split lines lose their case split before invites. 8 of the 18 are
   left with one option; the other 10 still show a differing engine reading, which
   `compose` adds when fewer than two options are left. That count doesn't depend on the
   engine draw, which picks which engine reading is shown, not whether one is. It
   assumes the engine readings are folded with the rule too.

   A separate investigation (with the maintainer) proposes applying the `՚ի` rule to
   engine readings in `readings.compose`. That changes nothing about the numeral case,
   but with both rules 11 of the 18 are left with one option. Lines with one option
   move from the multi-option stratum of *c* to the single one.

   Recommend a: the split is a convention no reviewer can see, and it is cheapest to fix
   before contributors arrive.
3. **The Bible source: courtesy and the licence of the site's own digitization.**
   arak29 answers plain requests, `robots.txt` blocks only `/wp-admin/`, and the text is
   Zohrab's (public domain). The typed text and its markup are the site's work, though,
   under "Copyright (C) 2023" with no licence. Options:
   a) a polite, rate-limited fetch of the cited chapters (up to about 580) into a
   gitignored cache with a committed manifest;
   b) ask the site first;
   c) another source.

   Recommend b, then a if there is no answer within N days (the maintainer sets N). Who
   writes to the site is the maintainer's call. Until a licence is clear, the text stays
   out of this public repo (a gitignored cache, or `grabar-ocr-private`).
4. **Which uses.** Recommend:
   - a (F-check reports) after its gate;
   - b (flagged drafts) after its gate. It changes the frozen draft rule, so step 9's
     per-group point estimate is recomputed, and it departs from "pass B corrects from
     the same prefill" as pass A;
   - c (a pick-screen hint) only as a measured trial in a later cycle;
   - d (routing) only in a second cycle;
   - e (auto-resolution) never.
5. **Two new maintainer commands in the labeler** (new interfaces, so they are listed
   here):
   - **for use b:** replace a flagged line's prefill from a file, logged, before step 9;
   - **for decision 2a:** fold the loaded prefills and readings (`region.prefill` and
     `readings`) again with the current fold, logged. It never rewrites saves:
     submissions are never updated or deleted (`labeler_app/src/labeler/schema.sql`);
   - **with it, for decision 2a:** a change to the read and export paths, so that saves
     are folded again from `raw_text` when read and in the export. Today both read the
     stored `submission.text` (`export.py`, `claims.py`). This is part of the same
     interface change.

   Re-folding is a new operation. Afterwards `load_page` refuses the original seed bundle,
   because `_differences` compares the prefill and the readings. So the command also
   rebuilds the bundle with the new fold, and the rebuilt bundle becomes the one `load`
   is checked against. Replacing a prefill (use b) raises the same question, answered
   the same way.
6. **Stage 3's gate**, before use b. The maintainer checks a random sample of the
   `letters` and `number` suggestions against the page crops, and use b goes ahead when
   the precision's 95% lower bound is at least 0.9: 29 of 29 right, or about 1 wrong in
   46. Pass-A saves come too late (step 10). Use a needs no bar, since a person confirms
   every report.
7. **Where the parser lives.** Options: a) copy the lectionary's tables into
   `dev/ocr_eval/` with a note of their source; b) a shared package both repos use.
   Recommend a for now: only the dev tools need it.
8. **Naming examples in docs.** Options:
   a) name a line by region id only after a private check that it has no record typed
   blank (none that can become gold), as this plan does. A GPT-check pick is allowed:
   picks count as answers, but are never gold;
   b) extend `published_line_ids` to region ids, so that a named region leaves gold like a
   named line id.

   Recommend a: it keeps examples usable without shrinking gold.

The `՚ի` difference on the pick screen's engine option is outside this plan. A separate
investigation (with the maintainer) proposes applying the `՚ի` rule to engine readings
in `readings.compose`.
