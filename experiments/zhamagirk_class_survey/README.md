# Ժամագիրք class survey

Which elements of the hours change with a commemoration's class (martyrs, patriarchs,
prophets, virgins…), and which classes does the Ժամագիրք Ատենի use? The maintainer's brief
asks this so the lectionary's saints can be given the classes the hours actually choose by.
This is a free first pass. The book is scan pp.179–452 of the 1915 volume that also holds the Տօնացոյց
(the repo `README.md`, its table), and printed page = scan page − 4 throughout.

The pages went through the Ճաշոց pilot's layout and engine steps: kraken, paddle and surya
lines, `paddle-filled`, the layout with no review, drop capitals attached by `initials.py`,
and the drop-cap crops. Then the two Calfa engines (`hye-calfa-n`, `paddle-calfa-tiny`) read
the lines. There was no layout review, no LLM correction and no paid call. `survey.py`
searched the rough text for the brief's class stems and element words. I read every class
rubric below from the print: the line strips `survey.py sheets` cuts, or the page itself.

Line references are **scan page.line of this survey's unreviewed layout** (`300.012` is scan
p.300, printed 296, line 12). They are not stable ids: a layout review would renumber them.

## Findings

**The Ժամագիրք picks much more by class than the Տօնացոյց does.** Litanies, proclamations
and prayers have class-specific forms, and so do the Midday Hour's psalm, hymn and Alleluia,
the morning Հարց, and the Ninth Hour's ժամամուտ. The evening Mesedi has one class set, the
martyrs'. The litanies and prayers name the day's saint, or his class, in a slot: «այս
անուն» ("N."), or the class name set in small type to be replaced (288.013).

**The Trisagion does not change by class.** One form serves every saints' feast.

### Element × class × page.line

Transcriptions follow the print. Abbreviations are expanded in [ ]. "Read" says how a row
was checked: *print* means I read the line strip; *OCR* means both engines read the line
the same way, and its strip was not opened.

| element | class | line (printed p.) | rubric as printed | gloss | read |
|---|---|---|---|---|---|
| Litany (Մաղթանք), night | saints | 233.001 (229) | Մաղթանք ՚ի տօնս սրբոց։ | Litany on saints' feasts. The other two are 232.053 «Տէրունական տօնից» (dominical feasts) and 233.013 «Պահոց» (fasts) | print |
| Litany, morning, after the Հարց | martyrs | 274.001 (270) | Մաղթանք մարտիրոսաց։ | Litany of the martyrs. Beside it: 273.052 Sundays and dominical feasts, 274.016 fasts | print |
| Litany, morning, after the Ողորմեա | saints; the class as a slot | 288.011–014 (284) | Մաղթանք տօնից սրբոց։ Բարեխօսութեամբ եւ աղօթիւք սրբոց *մարտիրոսացն*՝ որոց այսօր է յիշատակ… | Litany of saints' feasts: "by the intercession and prayers of the holy *martyrs* whose memory is today". The class word is set in small type, to be replaced. Beside it: 287.060 dominical feasts, 288.001 fasts | print |
| Litany, morning, after the saints' psalm | saints | 312.042 (308) | Մաղթանք՝ ՚ի տօնս Սրբոց։ | Litany on saints' feasts | print |
| Proclamation (Քարոզ), morning | Hripsimians; apostles; prophets | 298.033–036 (294) | Քարոզ ՚ի սրբոյն Գրիգորէ Լուսաւորչէն մերմէ ասացեալ վասն սրբոց Հռիփսիմեանց. այլ եւ վասն առաքելոց եւ մարգարէից։ | Proclamation by our holy Gregory the Illuminator, for the holy Hripsimians, and also for apostles and prophets | print |
| Proclamation, morning | patriarchs = vardapets | 299.041 (295) | Քարոզ՝ հայրապետաց, որ եւ վարդապետաց։ | Proclamation of the patriarchs, which is also that of the vardapets (doctors) | print |
| Proclamation, morning | martyrs; hermits | 300.012 (296) | Քարոզ՝ մարտիրոսաց եւ ճգնաւորաց։ | Proclamation of the martyrs and hermits. Incipit «Զճգնութիւն սրբոց մարտիրոսացն» | print |
| Proclamation, evening | saints (together with fasts) | 404.014 (400) | Քարոզ ՚ի տօնս սրբոց եւ յաւուրս պահոց։ | Proclamation on saints' feasts and fast days. Beside it: 403.001 Saturday evenings and all dominical days | print |
| Prayer (Աղօթք), morning | apostles; prophets; patriarchs; vardapets | 313.016–017 (309) | Աղօթք ՚ի տօնի առաքելոց, եւ մարգարէից, եւ հայրապետաց, եւ վարդապետաց։ | Prayer on the feast of apostles, prophets, patriarchs and vardapets. Incipit «Որ ընտրեցեր եւ ընկալար զերանելի զվկայսն քո այս անուն» ("who chose and received thy blessed witnesses N.") | print |
| Prayer, morning | martyrs; hermits; virgins | 313.046–047 (309) | Աղօթք մարտիրոսաց, ճգնաւորաց եւ կուսանաց։ | Prayer of martyrs, hermits and virgins. Incipit «Պսակիչ սրբոց, Քրիստոս» | print |
| Proclamation, morning, after the saints' litany | none: a fixed text naming the hermits | 313.005–006 (309) | Քարոզ։ Սուրբ ճգնաւորօքն աղաչեսցուք զտէր, որք զչարսն պարտեցին… | A proclamation: "With the holy hermits let us beseech the Lord, who overcame the evil ones…". A bare «Քարոզ» heads it. It follows the saints'-feast litany (312.042) and comes before the class prayers (313.016, 313.046). So on every saints' feast it is the same text, whatever the class | print |
| Proclamation, Sunrise | none: the same fixed text | 328.011–012 (324) | Քարոզ. Սուրբ ճգնաւորօքն աղաչեսցուք զտէր… | The same proclamation in the Sunrise hour's fixed order: song (327.017), litany (328.005), proclamation, prayer (328.022). No condition is printed around it | print |
| Mesedi, evening | martyrs | 400.034 (396) | Մարտիրոսաց։ | The martyrs' set of the evening Mesedi (heading «ՄԵՍԵԴԻՔ», 399.011). The other sets are dominical and Marian feasts, Resurrection, Advent, Church, Cross, Saturday evening, Repentance and Lent (399.012–401.065) | print |
| Trisagion (Սուրբ Աստուած), morning | all saints alike | 303.006–010 (299) | Ուրբաթու ճաշուն՝ եւ յամենայն տօնս սրբոց, Խաչի եւ Եկեղեցւոյ, այլ եւ յաւուրս պահոց։ Սուրբ աստուած… որ խաչեցար վասն մեր | On Friday at midday, on all saints' feasts, the Cross and the Church, and on fast days: "…who wast crucified for us". The evening Trisagion refers back here (405.031–032) | print |
| Lord of Heaven (Տէր յերկնից), morning | by margin label | 289.052–292 (285–288) | Տէր յերկնից շարականք։ Stanzas labelled in the margin, from «յար», «հրշ», «ապշ», «մրգ», «առք», «հնգ», «մրտ» | The Lord of Heaven hymns by Resurrection, archangels, repentance, prophets, apostles, Pentecost and martyrs, each with its tone | print (page) |
| Dismissal, evening | martyrs (together with fasts) | 408.011–015 (404) | Իսկ յայլ աւուրս պահոց, եւ ՚ի տօնս մարտիրոսաց՝ ասի միայն Որ բնակեալն։ Եւ ՚ի կիրակամուտս՝ Աստ օրհնեցէքն։ Արձակման փոխ։ Սաղմոս Ղ։ | On other fast days and on martyrs' feasts only «Որ բնակեալն» (Ps 90) is said, and on Saturday evenings «Աստ օրհնեցէք» (Ps 133). The dismissal responsory, Ps 90 | print |
| Blessing (Օրհնութիւն), night | none named | 232.049–050 (228) | Ապա ասի Օրհնութիւն ըստ պատշաճի աւուրն կամ ՚ի ձայնէն։ | Then the Blessing is said as fits the day, or from the tone. No class list | print |

**Elements beyond the brief's list that also follow the class:**

| element | class | line (printed p.) | rubric as printed | gloss | read |
|---|---|---|---|---|---|
| "Lord, have mercy" count, night | saints | 193.056–059 (189) | Եւ ասի տէր ողորմեա ըստ պատշաճի աւուրն։ Ի կիւրակէս եւ ՚ի տօնս տէրունականս՝ երեք[?] տէր ողորմեա. իսկ ՚ի տօնս սրբոց՝ յիսուն տէր ողորմեա. եւ յաւուրս պահոց՝ հարիւր տէր ողորմեա։ | "Lord, have mercy" as fits the day: on Sundays and dominical feasts [three?], on saints' feasts fifty, on fast days a hundred. The first number is unclear in the print | print |
| Թագաւոր hymns, night | martyrs | 243.046 (239) | Թագաւորք մարտիրոսաց։ | The "Թագաւոր" hymns of the martyrs. 238.049 «Ապաշխարութեան» (Repentance) comes before them | print |
| Թագաւոր, night | apostles and prophets; St Stephen | 246.011, 246.049 (242) | Առաքելոց եւ մարգարէից այս է. … Սրբոյն Ստեփանոսի։ | "For apostles and prophets, this one." "Of St Stephen." | print |
| Alleluia and Թագաւոր, night | archangels | 261.042–043 (257) | Ալէլուք եւ Թագաւոր ՚ի տօնի Հրեշտակապետաց։ | Alleluias and Թագաւոր on the feast of the archangels. The other night Alleluias are for dominical feasts (247.042–264.047) | print |
| Հարց hymns, morning | archangels; prophets; apostles; departed; martyrs | 270.043, 271.015, 272.011, 272.037, 273.004 (266–269) | Սրբոց Հրեշտակապետաց։ · Սրբոց Մարգարէից։ · Համօրէն Առաքելոց։ · Համօրէն ննջեցելոց։ · Համօրէն Մարտիրոսաց | The Հարց ("of the fathers") hymns of the archangels, the prophets, all the apostles, all the departed and all the martyrs. Resurrection (270.019) and Repentance (271.050) are also among them | print |
| Ողորմեա and Մանկունք hymns, morning | by margin label | 285.059–287, 309.021–310 | Margin labels «յար», «հրշ», «ապշ», «մրգ», «առք», «հնգ», «մրտ» | Resurrection, archangels, repentance, prophets, apostles, Pentecost, martyrs | print (page) |
| Psalm on saints' feasts, morning | saints | 311.022 (307) | Իսկ ՚ի տօնս Սրբոց ասի սաղմոսս այս։ | On saints' feasts this psalm is said (Ps 114, «Սիրեցի») | print |
| Hymn, Ninth Hour | martyrs | 350.059 (346) | Շարական տէրունեաց եւ մարտիրոսաց։ | Hymn of dominical days and of martyrs | print |
| Ժամամուտ, Ninth Hour | by margin label (see below) | 354.016 (350) | Եւ ասի ժամամուտ ըստ կարգի աւուրց պահոց եւ տօնից տէրունականաց, եւ ամենայն սրբոց։ | The hour's entry prayer is said in the order of fast days, dominical feasts and all saints | print |
| Midday responsory (ճաշու փոխ) | saints | 364.012 (360) | Ամենայն Սրբոց տօնից՝ ճաշու փոխն այս է։ | The midday responsory for all saints' feasts (Ps 114) | print |
| Midday hymn (ճաշու շարական) | archangels; prophets; apostles; martyrs; patriarchs | 364.045, 364.060, 365.026, 366.014, 370.016 (360–366) | Հրեշտակապետաց։ · Մարգարէից։ · Առաքելոց։ · Մարտիրոսաց։ · Հայրապետաց։ | Under «Եւ ապա ասի ճաշու շարական ըստ պատշաճի տօնից» (364.028, "then the midday hymn as fits the feast"), among the dominical feasts and the fast days | print / OCR |
| Midday psalm | Sundays; archangels; apostles and prophets; patriarchs and vardapets; martyrs | 373.001, 373.052, 373.059, 373.068, 374.008 (369–370) | Հասարակ կիւրակէից՝ ճաշու սաղմոս ԿԴ։ · Հրեշտակապետաց՝ … ՃԳ։ · Առաքելոց եւ մարգարէից … ԺԸ։ · Հայրապետաց եւ վարդապետաց՝ … ՃԼԱ։ · Համօրէն մարտիրոսաց՝ … ՃԺԵ։ | The midday psalm: ordinary Sundays Ps 64, archangels Ps 103, apostles and prophets Ps 18, patriarchs and vardapets Ps 131, all martyrs Ps 115. The feasts' own psalms come before them (371.021–372.062) | print |
| Midday Alleluia | archangels; John the Forerunner; his beheading; prophets; apostles; David and James; forefathers; the Illuminator; patriarchs and vardapets; hermits; virgins; kings; the Forty and the Two Myriads; martyrs | 384.001–385.007 (380–381) | Ալէլուիա ճաշու Հրեշտակապետաց։ · Յովհաննու Կարապետին։ · Յովհաննու գլխատման։ · Համօրէն մարգարէից։ · Ամենայն առաքելոց։ · Դաւթի եւ Յակոբայ։ · Նախահարցն։ · Գրիգորի Լուսաւորչին։ · Հայրապետաց եւ վարդապետաց։ · Ճգնաւորաց։ · Կուսանաց։ · Թագաւորաց։ · Քառասնից եւ Երկուց բիւրուցն։ · Ալէլուիայք ճաշու մարտիրոսաց։ | The midday Alleluia verses by commemoration. This is the book's fullest class list | print |

**The Ninth Hour's ժամամուտ, read from the margins (scan pp.354–363).** Each stanza has
a tiny boxed abbreviation in the margin. I read them from the page images:
- days: պահ (fasts), բշ, գշ, դշ, եշ, ուր, կիր (Monday to Friday, Sunday);
- dominical feasts, among others: ծնն (Nativity), տնդ (Presentation), ղազ (Lazarus),
  ծաղ (Palm Sunday), զատ (Easter), խաչ (Cross), եկղ (Church);
- saints and classes, in order:

| label | class |
|---|---|
| յով | John the Baptist |
| ստփ | Stephen |
| առք | apostles |
| մրգ | prophets |
| հայ | patriarchs |
| թդ | Thaddeus (the Armenian apostles)? |
| մրտ | martyrs |
| ճգն | hermits |
| հռի | Hripsimians |
| գայ | Gayanians |
| կուս | virgins |
| վար | Vardanants |
| ղնց | Ghevondians |
| զին | soldier saints (the stanza names Theodore)? |
| քառ մնկն | the Forty |
| հրշ | archangels |
| երից ման | the Three Youths |
| ամ սրբ | All Saints |

A label marked ? is read from its stanza; it is not spelled out in the print.

### The classes the Ժամագիրք uses

| class, as printed | English | where it selects something |
|---|---|---|
| Հրեշտակապետաց | archangels | Հարց; night Alleluia and Թագաւոր; midday hymn, psalm and Alleluia; Lord of Heaven, Ողորմեա and Մանկունք (margin); ժամամուտ |
| Մարգարէից (often with Առաքելոց) | prophets | Հարց; proclamation; prayer; midday hymn, psalm and Alleluia; margins; ժամամուտ |
| Առաքելոց | apostles | Հարց; proclamation; prayer; night Թագաւոր; midday hymn, psalm and Alleluia; margins; ժամամուտ |
| Հայրապետաց (with Վարդապետաց) | patriarchs, with doctors | proclamation; prayer; midday hymn, psalm and Alleluia; ժամամուտ |
| Մարտիրոսաց | martyrs | litany; proclamation (with hermits); prayer (with hermits and virgins); evening Mesedi; Հարց; night Թագաւոր; Ninth Hour hymn; midday hymn, psalm and Alleluia; evening dismissal psalm; margins; ժամամուտ |
| Ճգնաւորաց | hermits | proclamation; prayer; midday Alleluia; ժամամուտ |
| Կուսանաց | virgins | prayer; midday Alleluia; ժամամուտ |
| Ննջեցելոց | the departed | Հարց; Nerses's song for the departed (225.001–002) |
| Նախահարցն | forefathers | midday Alleluia |
| Թագաւորաց | kings | midday Alleluia |
| Գրիգորի Լուսաւորչին | the Illuminator | midday Alleluia |
| Հռիփսիմեանց; Գայեանեանց | Hripsimians; Gayanians | proclamation (Hripsimians); ժամամուտ (both) |
| Յովհաննու Կարապետին; Ստեփանոսի; Դաւթի եւ Յակոբայ | the Forerunner; Stephen; David and James | midday Alleluia; night Թագաւոր (Stephen); ժամամուտ |
| Քառասնից (եւ Երկուց բիւրուցն) | the Forty (and the Two Myriads) | midday Alleluia; ժամամուտ |
| Վարդանանց; Ղեւոնդեանց; Երից մանկանց | Vardanants; Ghevondians; the Three Youths | ժամամուտ (margin) |
| Սրբոց (տօնք սրբոց) | saints in general | night litany; "Lord, have mercy" count; morning litanies, psalm and Trisagion; evening proclamation; midday responsory |

### Where the hours sit

| hour | scan pages |
|---|---|
| Night | 187–266 |
| Morning | 267–324 |
| Sunrise | 325–333 |
| Third | 334–338 |
| Sixth | 339–344 |
| Ninth (with the ժամամուտ, pp.354–363) | 345–363 |
| Midday (ճաշու), from the responsory | 364–389 |
| Blessing of the table («ՕՐՀՆՈՒԹԻՒՆ ՍԵՂԱՆՈՅ») | 390–394 |
| Evening | 395–413 |
| Peace | 414–436 |
| Rest | 437–444 |
| Litanies and prayers against night terrors and demons, to the Mother of God, of each believer | 444–452 |

Each hour from Night to Rest starts at its «ԿԱՐԳԱՒՈՐՈՒԹԻՒՆ ՀԱՍԱՐԱԿԱՑ ԱՂՕԹԻՑ» heading (scan 187.001, 267.001, 325.001, 334.001, 339.029, 345.012, 395.001, 414.003, 437.001). Scan pages; printed = scan − 4.

## What was not found

- **No class form of the Trisagion.** Saints' feasts share one form with the Cross, the
  Church, the fasts and Friday midday (303.006).
- **No class form of the Blessing (Օրհնութիւն).** It goes "as fits the day, or from the
  tone" (232.050).
- **The dismissal has no class form of its own.** Martyrs' feasts change only the psalm
  before it in the evening (408.011).
- **No class rubric in the Sunrise, Third, Sixth, Peace or Rest hours.** Their litanies,
  proclamations and prayers are by fast or feast, or fixed. The Sunrise hour names hermits
  and martyrs every day, in its fixed song, litany and proclamation (327.017–328.036). It does
  not choose by the day's class.
- **Classes with no rubric:**
  - bishops (եպիսկոպոս). The hits are:
    - the dedication to two archbishops (180.007, 180.011);
    - petitions for the living bishops in the proclamations, «Վասն ամենայն սուրբ եւ
      ուղղափառ եպիսկոպոսաց» (297.024, 370.049, 403.011);
    - Meletius the bishop, named in the saints'-feast litany (312.065);
  - translators (թարգմանչ): the title page only, «…ԱՐԱՐԵԱԼ ՍՐԲՈՑ ԹԱՐԳՄԱՆՉԱՑՆ ՄԵՐՈՑ ՍԱՀԱԿԱՅ
    ԵՒ ՄԵՍՐՈՊԱՅ» (179.007), an attribution. The other two hits (276.034, 283.002) are misreads;
  - hermits under the other words (միայնակեաց, անապատական);
  - the righteous (արդար: "righteousness" in the text only);
  - forefathers as նահապետ. They appear only in hymn text and in litany lists
    («նահապետաց եւ միանձանց», 363.009). The one rubric is «Նախահարցն», 384.028;
  - women (կանանց), unmercenaries (անարծաթ), councils (ժողով: an attribution at 292.029,
    not a class).
- **Abbreviated class words were not checked.** `survey.py` lists rubric words under the
  abbreviation mark (՟), but neither engine wrote the mark once in the 17,469 lines.

### Coverage: how far "not found" goes

- **Stem recall, on three pages.** The class and element stems were tested against the
  Phase 4 transcriptions of this book (`survey.py recall`; the main checkout's gitignored
  `data/phase4_dataset/`, pp.200, 251, 300, 335, 451).
  - Only pp.300, 335 and 451 have any stem; pp.200 and 251 have none.
  - The search found 31 of the 31 occurrences, on each engine alone and on both (95% lower
    bound 90.8%).
  - Most are body text: 7 sit in rubrics (p.300's two «Քարոզ» rubrics; p.451's «Մաղթանք»,
    «Քարոզ», «Աղօթք»), 18 in body lines, 6 across a line break.
  - So this is the stems' recall on these pages, not the rubrics' recall across the book.
- **The rubric filter.** It keeps small type and short headings.
  - I read from the print a seeded random 60 of the 612 body-text lines with a class hit. None
    was a rubric. One-sided Clopper-Pearson 95% upper bound: 4.9%.
  - The sample leans on two stems. 27 of the 60 are արդար forms ("righteous",
    "righteousness"), which head no rubric in this book. Only 6 are martyr lines. The sample
    was not redrawn.
- **The classes listed as not found were read in full.** Every hit of these four was read
  from the print: bishop 6, translator 3, forefather 7, hermit 16. None is a class rubric
  beyond those in the tables (300.012, 313.046, 384.028, 384.040).
- **Segmentation was not reviewed.** Missed, merged or clipped lines are not measured; the
  Ճաշոց pilot's unreviewed layout had 7 bad crops in 150 typed lines (4.7%; `experiments/chashots_pilot/README.md`).
  - The margin labels fare worst: the layout boxes some of them as lines and misses others.
    So the margin tables above come from my reading of the page images of the hymn sections
    (pp.285–297, 309–310, 354–363), not from the search.
  - Margins on pages outside those ranges were not read.
- **Rubrics that name no class word are out of reach of the search.** One example is a
  saint's name alone, as in the midday Alleluia's «Դաւթի եւ Յակոբայ». They were found only
  where they sit beside class rubrics.

## The book in the registry

The survey runs the Ժամագիրք as its own book, `zhamagirk` (`books/books.toml`,
`books/zhamagirk.py`):
- prefix `zh`, kept for good once ids carry it;
- status `research`, which the labeler's `load` refuses and serves to no one;
- licence `pending`: not decided, since nothing is published;
- pages 179–452, printed = scan − 4 throughout (p.179 is the title page);
- root `runs/zhamagirk_survey/root`, the survey's run root, gitignored.

## Files and rebuild

- `survey.py`: `hits`, `sheets`, `recall` and `sample` (its docstring).
- `hits.tsv`: every hit line (906 lines, 124 KB, machine-written):
  - 699 class hits: 67 in rubrics, 6 in headings, 626 in body text;
  - 165 element words in rubrics and headings;
  - 40 of the extra words (saints, common, kings…).
- `run_survey.sh`: the whole pass. It took 2 h 25 min on this Mac: kraken 47 min, paddle
  lines 73 min, surya 9 min, the rest 16 min.
  - It made 17,469 lines (179 drop-cap lines) and 550 MB in the run root, gitignored.
  - Each engine's readings are 1.2 MB; they stay out of git, as the rest of the root does.

The run root stays in `runs/` while the book is `research`. It is not committed and never
deleted. After this PR merges, the orchestrator moves it into the main checkout:

```bash
mv /Users/andylitalo/church/grabar-ocr-zhamagirk/runs/zhamagirk_survey /Users/andylitalo/church/grabar-ocr/runs/
```

A sibling data repo like `../grabar-chashots` can come later, if the book goes beyond
research. This is provisional: the maintainer has yet to confirm it.

To rebuild the root and `hits.tsv`, from a worktree with the main checkout's
`ml_vision/tessdata` linked in:

```bash
experiments/zhamagirk_class_survey/run_survey.sh ../grabar-ocr runs/zhamagirk_survey/root
```

Then, with `GRABAR_BOOK=zhamagirk PYTHONPATH=.` (the registry's root is the default):

```bash
python experiments/zhamagirk_class_survey/survey.py recall ../grabar-ocr/data/phase4_dataset
python experiments/zhamagirk_class_survey/survey.py sample <ids file>   # seed 20261224
python experiments/zhamagirk_class_survey/survey.py sheets <ids file> <dir>
```
