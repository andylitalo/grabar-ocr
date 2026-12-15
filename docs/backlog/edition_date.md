# Which edition is this, and how old is its text?

Researched 2026-12-15. **1915 is the date of the printing, not of the text.** The book we
digitize is the fourth Jerusalem printing (August 1915) of a combined volume: the Psalter,
the *Ժամագիրք Ատենի* and the *Տօնացոյց*. Its Տօնացոյց is the arrangement of Catholicos
Simeon I of Yerevan (Սիմէոն Երեւանցի, catholicos 1763–1780). That arrangement was printed at
Etchmiadzin in 1774–75 and made binding from the start of 1777. The 1915 editors say they
kept it unchanged and list their own changes, which are editorial. Simeon in turn reworked
a calendar tradition that is much older; this note does not date that older layer.

Each claim below carries its source. "Established" means a primary source (the book
itself) or a high-trust secondary one (Ormanian's *Azgapatum*) says it. "Open" means we
could not find it.

## What the book says about itself

The scan is `data/Ժամագիրք ԱՏԵՆԻ.pdf`, split into `data/pages/N.pdf` (`cut_pdf.py`; not
committed). The Grabar below was read from the page images, and the first corpus has the
OCR of pp.453–643 (`corpus/pages/`).

- **Title page of the whole volume (scan p.5, before the digitized range).**
  *Ժամակարգութիւն Հայաստանեայց Սուրբ Եկեղեցւոյ, յորում պարունակին Սաղմոս Դաւթի,
  Ժամագիրք Ատենի եւ Տօնացոյց. Դ. տպագրութիւն. Տպարան Առաքելական Աթոռոյ Սրբոց
  Յակոբեանց, Յերուսաղէմ, ՌՅԿԴ = 1364, 1915.* That is: "The Order of Hours of the Holy
  Armenian Church, containing the Psalms of David, the Ateni Book of Hours and the
  Tōnacʻoycʻ. **Fourth printing.** Press of the Apostolic See of St James, Jerusalem, 1364
  [Armenian Era] = 1915."
- **Dedication page (scan p.6; p.454 repeats it).** The book is dated by the pontificate
  of Catholicos Gēorg V, by "the late" Patriarch Yarutʻiwn of Jerusalem (*հանգուցեալ*), and
  by Patriarch Zawēn of Constantinople. It was printed "by order of the Directing Council
  of this Holy See" (*Հրամանաւ Տնօրէն Ժողովոյ Սրբոց Աթոռոյս*, scan p.6 only). The see of
  Jerusalem was vacant from 1910 to 1921, after Yarutʻiwn (Harutiun Vehabedian, patriarch
  1889–1910) died ([list of patriarchs][wp-jer]). That fits a 1915 printing ordered by the
  council and not by a patriarch.
- **Title page of the Տօնացոյց, Volume I (p.453).** The feasts, fasts, readings and rites
  were "established by our holy Illuminator at the beginning of the enlightenment of the
  Armenian nation, and arranged by Saint Sahak Partʻew and our blessed patriarchs Giwt and
  Yovhannēs Mandakuni, and finally by St Nersēs Šnorhali, and in later times at the Holy
  See of Etchmiadzin by Lord Simēon, Catholicos of the Armenians." It is dated *ՌՅԿԴ =
  1364, 1915*.
- **Title page of Volume II (p.553).** Volume II is "the canon and guide of the first
  volume, composed in 36 *khorans* on our 36 alphabet letters … by the labour of Lord
  Simēon of Yerevan, of blessed memory, Catholicos of All Armenians", Jerusalem, 1364 =
  1915.
- **The colophon (pp.642–643), headed "Memorial of this fourth Jerusalem printing"**
  (*Յիշատակարան երուսաղեմական չորրորդ տպագրութեանս*):
  - "this fourth publication of the Ժամագիրք and Տօնացոյց of the Armenian Church" was
    completed "in a twin printing of the Ատենի and Ձեռաց volumes";
  - "whatever has been in common use in all the Orthodox churches of the Armenians since
    the days of Lord Simēon of Yerevan … has been kept unchanged";
  - the editors made some changes "in letters and words, or in the form of the rubrics and
    explanations";
  - they replaced Armenian letter-numerals with Arabic numerals in the extracts of the
    perpetual calendar (*պարզատումար*) and in the 500-year table;
  - in reading references they removed the Euthalian chapters, put chapter and verse
    before the incipit and explicit, and shortened them. Their example: `Ղուկ. ԻԲ. 1.
    Մերձեցաւ. վ. 30. իսրայելի`;
  - they corrected the spelling of saints' names (Ղուկիանոս for Ղունկիանոս, and so on);
  - they set Volume II's *taregir* lists as plain prose instead of crowded tables and
    columns, and separated saints' feasts that had been merged;
  - they newly prepared the succession of catholicoi at the end of the Ձեռաց Ժամագիրք,
    "in place of the incomplete list of the previous printings";
  - signed "Jerusalem, Apostolic See of St James, 1915 August, ՌՅԿԴ" (p.643). The editors
    are not named.

The volume has 646 scan pages: front matter (pp.1–6), the Psalter (pp.7–178, title page
*Գիրք Սաղմոսաց Դաւթի* on p.7), the Ժամագիրք (pp.179–452, with its own 1915 title page on
p.179), the Տօնացոյց (pp.453–643) and three blank pages. Phases 0–7 measured on this
same volume, not on another book (the source PDF's name, `Ժամագիրք ԱՏԵՆԻ.pdf`, suggested
otherwise). Part of their data is Տօնացոյց pages. In the frozen 100-line test set, 41 lines
come from pp.499, 543 and 559, and the others from the Psalter (p.51) and the Ժամագիրք
(pp.200, 251, 300, 335, 451). The Phase 4 scaling splits use the same nine pages, and the
Phase 2 and Phase 5 evals used page_0499. Sources: `data/frozen_test_set/manifest.json` and
`data/phase4_scaling/splits_*.json` (local, gitignored); `docs/phase_2_alternatives.md`;
`reports/phase5_correction_summary.md`.

## Simeon's Տօնացոյց (1774–75)

From Maghakʻia Ōrmanean, *Ազգապատում* (*Azgapatum*), vol. 2 (Constantinople, 1914),
§§2124–2128 ([online, AUA Digital Library][azg]). Ormanian cites the 1774 book itself as
"ՍԻՄ".

- **§2124.** Printing began in 1774 and ended on 7 April 1775 (*որ 1774-ին սկսած է
  տպագրուիլ … եւ աւարտած 1775 ապրիլ 7-ին*), at the Etchmiadzin press that Simeon founded.
  Simeon aimed it against the yearly calendars of the Venetian Mekhitarist Yakobos
  Čʻamčʻean (from 1757). As early as 1761 he had announced a "mother Tōnacʻoycʻ composed on
  36 letters".
- **§2125.** The work is in two volumes. The second gives every yearly arrangement through
  36 *taregirs*, one for each Easter date from 22 March to 25 April. The first, "the
  Tōnacʻoycʻ proper", is where Simeon brought in changes: he moved some feasts and moved
  national saints' days to Saturdays.
- **§2128.** Simeon sent the book out in 1776 and ordered that from the start of the year,
  that is from 1777, the old calendar be dropped and this one used. "From the beginning of
  1777 the Simeonian Tōnacʻoycʻ came into use in Constantinople too." Catholic-leaning
  communities kept the old calendar (§2127).
- **Ormanian's list of works cited** ([online][azg-index]) gives the 1774 imprint as
  *Տօնացոյց նախապէս կարգեալ Սրբոյն Սահակայ, արդէն վերստին նորոգմամբ յերկուս հատորս
  բաժանեցեալ*, Simeon Catholicos of Yerevan, Etchmiadzin, St Gregory the Illuminator press,
  1774, 16°, 564 pp. The title means "the Tōnacʻoycʻ first arranged by Saint Sahak, now
  renewed and divided into two volumes".

Simeon's dates as catholicos (1763–1780): Ormanian §2124 for 1763; [Wikipedia][wp-sim]
for both.

## Earlier Jerusalem printings

- **1868, established.** Ormanian's list of works cited has *Տօնացոյց ըստ կարգադրութեան
  Սիմէոն կաթողիկոսի* ("the Tōnacʻoycʻ as arranged by Catholicos Simeon"), Jerusalem, St
  James press, 1868, 16°, 2 vols, 534 pp. ([online][azg-index]). A scan is on the Internet
  Archive ([`Tonatsoyts`][ia-1868], Google scans compiled by Robert Bedrosian). Its OCR
  shows Jerusalem and 1868 on both volumes' title pages, and its Volume I title has the
  same attribution chain as 1915 (Sahak, Giwt, Mandakuni, Šnorhali, Simeon).
- **Which printing is 1868?** Open. The 1915 title page and colophon count four Jerusalem
  printings, apparently of the Ժամագիրք and Տօնացոյց together. We have not found the
  other two, or whether the 1868 Տօնացոյց, printed on its own, is counted among them.

## How old is the text?

- **Established.** The arrangement of the year (which feast falls where, the movable
  feasts, the 36 *taregir* tables of Volume II) is Simeon's, printed in 1774–75 and in
  force from 1777 (Ormanian §§2124–2128). The 1915 printing says it keeps that arrangement
  unchanged (colophon, p.642).
- **Established, and limited.** The 1915 wording is not Simeon's word for word. The
  colophon lists changes to spelling, rubrics, numerals, reading references, the layout of
  Volume II's tables, and split saints' feasts. A reading reference in this corpus is
  therefore in the 1915 form, not the 1774 form.
- **Older than Simeon, not dated here.** The book attributes the tradition to Gregory the
  Illuminator, Sahak Partʻew, Giwt, Yovhannēs Mandakuni and Nersēs Šnorhali (p.453). That
  is the book's own traditional attribution, which we have not tested against
  scholarship. Printed Տօնացոյցs before Simeon exist: Ormanian's list cites an *Ատեան
  Ժամագիրք, Սաղմոս եւ Տօնացոյց* (New Julfa, 1642). So do manuscripts: it cites a pocket
  Տօնացոյց on parchment by Stepʻanos Goynericʻancʻ from the end of the 13th century. Which
  parts of the 1915 text go back to them, and how far, is open.

## Where sources disagree or are unverified

- **A second printing of Simeon's text.** The Armenian Wikipedia article on Simeon
  ([hy.wikipedia][hywp-sim]) footnotes the 1774 book as "vols 1–2, Etchmiadzin, 1774–75,
  564 pp." and adds "second printing, St Petersburg, 1786". We did not verify the 1786
  printing. Ormanian's list has a Constantinople *Գիրք որ կոչի Տօնացոյց* of 1785 (16°, 389
  pp.) and does not say whose arrangement it follows.
- **1774 or 1775.** These sources agree: the book is dated 1774 and its printing ended in
  April 1775 (Ormanian §2124). "1774" in a catalogue and "1774–75" here mean the same book.

## Open questions

1. Which are the first three Jerusalem printings, and is the 1868 Տօնացոյց one of them?
   A catalogue of St James press imprints would settle it, e.g. the National Library of
   Armenia's *Հայ գիրքը* bibliographies, whose online catalogue refused our requests.
2. Who edited the 1915 printing? The colophon says only "we".
3. Is the scanned copy a 1915 original? Its cover and half-title (scan pp.1 and 3) are
   modern, in a modern typeface, and the title page (p.5) is the 1915 one. The copy could
   be an original that was rebound, or a later facsimile. Either way, the text is the
   1915 printing.
4. How far does the 1915 text differ from Simeon's 1774 text beyond what the colophon
   lists? This needs a collation against a copy of 1774. The British Library's Endangered
   Archives Programme lists one ([EAP180/1/1/139][eap], "Տօնացոյց, 1774"); we did not
   open it.

## In the corpus

Two date readings in the first corpus's English are wrong:

- p.453's English gives `1350 [= 1901]`; the page reads *ՌՅԿԴ = 1364, 1915*.
- p.643's English gives "August 15"; the page reads *1915 Օգոստոս. ՌՅԿԴ.*, August 1915
  with no day.

Both are logged in `corpus/ERRATA.md` as E5 and E6; the machine-written files stay as
they are.

[azg]: https://digilib.aua.am/book/3201/3751/24409/%D4%B1%D5%A6%D5%A3%D5%A1%D5%BA%D5%A1%D5%BF%D5%B8%D6%82%D5%B4.%20%D5%B0%D5%A1%D5%BF%D5%B8%D6%80%20%D4%B2
[azg-index]: https://digilib.aua.am/book/3252/3802/24548/
[ia-1868]: https://archive.org/details/Tonatsoyts
[eap]: https://eap.bl.uk/archive-file/EAP180-1-1-139
[wp-jer]: https://en.wikipedia.org/wiki/List_of_Armenian_Patriarchs_of_Jerusalem
[wp-sim]: https://en.wikipedia.org/wiki/Simeon_I_of_Yerevan
[hywp-sim]: https://hy.wikipedia.org/wiki/%D5%8D%D5%AB%D5%B4%D5%A5%D5%B8%D5%B6_%D4%B1_%D4%B5%D6%80%D6%87%D5%A1%D5%B6%D6%81%D5%AB
