# Phase 11: routing rules beyond consensus

Generated 2026-11-30T22:59:35+00:00 by `uv run python -m dev.ocr_eval.routing`. Plan and findings: `docs/phase_11_ocr_comparison.md`, "Routing rules beyond consensus".

**Text the rules read.** There is no consensus-trio text yet. The stand-in is 3.1 Pro v4 + the `՚ի` rule (`corr-gemini-3.1-pro-v4+rules`) on the 103 pages it corrected (8,556 lines) and Paddle + the rule elsewhere (14,127 lines in all). Book counts (lines printed 3+ times, word-form counts) are taken over it. The risk patterns read Paddle's text, as fixed in advance.

## Day rows

- **Paddle**: 1,679 strict day rows, 1,945 loose; 266 start like a day row but don't parse; 1,233 pairs 1–7 days apart, **55 break** (34 weekday, 44 tone); 337 lines routed.
- **stand-in**: 1,809 strict day rows, 1,947 loose; 138 start like a day row but don't parse; 1,369 pairs 1–7 days apart, **66 break** (40 weekday, 50 tone); 219 lines routed.

Breaking pairs on Paddle's reading, by kind (`classify_breaks`): out of cycle 26, weekday 26, tone 3.

**Rows off alone** (both neighbours fit one cycle across them): 13, on pp. 557, 565, 570, 589, 591, 611, 612, 614, 622, 624, 632, 639. Expected (from the neighbours) → printed: tone ԳԿ → ԴԿ ×5, weekday Գշ → Դշ ×4, tone ԴՁ → ԳՁ ×2, tone ԴԿ → ԳԿ ×1, tone ԳԿ → ԱԿ ×1.

Tesseract's reading and the stand-in's are shown beside Paddle's.

| page | Paddle | Tesseract | stand-in | expected |
|---|---|---|---|---|
| 557 | `16. Ուր. ԴԿ. Յիշատակ Յովնանու ` | `16. Ուր. ԴԿ. Յ` | `16. Ուր. ԴԿ. Յ` | Ուր. ԳԿ. |
| 565 | `6. Եշ. ԴԿ. Աբրահամու եւ Խորենա` | `6. Եշ. ԳԿ. Աբր` | `6. Եշ. ԴԿ. Աբր` | Եշ. ԳԿ. |
| 565 | `16. Կիր. ԳԿ. Խաչվերաց։ Մինչե- ` | `16. Կիր. ԳԿ. Խ` | `16. Կիր. ԳԿ. Խ` | Կիր. ԴԿ. |
| 570 | `5. Բշ. ԴԿ. Գենարիոսի եպիսկոպոս` | `5. Բշ. ԴԿ. Գեն` | `5. Բշ. ԴԿ. Գեն` | Բշ. ԳԿ. |
| 589 | `27. Գշ. ԱԿ. Հիպերիքեանց, - և Ս` | `27. Գշ. ԱԿ. Հի` | `27. Գշ. ԱԿ. Հի` | Գշ. ԳԿ. |
| 591 | `9. Շբ. ԴԿ. Եփեսոսի սուրբ Ժողով` | `9. Շբ. ԴԿ. Եփե` | `9. Շբ. ԴԿ. Եփե` | Շբ. ԳԿ. |
| 611 | `30. Դշ. ԴՁ. Հիպերիքեանց,-և Սեւ` | `30. Դշ. ԴՉ. Հի` | `30. Դշ. ԴՁ. Հի` | Գշ. ԴՁ. |
| 612 | `4. Դշ. ԱԿ. Աբգարու թագաւորին։` | `4. Դշ. ԱԿ. Աբգ` | `4. Դշ. ԱԿ. Աբգ` | Գշ. ԱԿ. |
| 614 | `9. Շբ. ԴԿ. Տօն Յղութեան սրբոյ ` | `9. Շբ. ԴԿ. Տօն` | `9. Շբ. ԴԿ. Տօն` | Շբ. ԳԿ. |
| 622 | `21. Դշ. ԱՁ. Կիրակոսի եւ Յուղիտ` | `21. Գչշ. ԱՁ. Կ` | `21. Դշ. ԱՁ. Կի` | Գշ. ԱՁ. |
| 624 | `5. Դշ. ԴՁ. Երկոտասան մարգարէից` | `5. Գշ. ԴՉ. Երկ` | `5. Դշ. ԴՁ. Երկ` | Գշ. ԴՁ. |
| 632 | `9. Շբ. ԳՁ. Տօն Յղութեան սրբոյ ` | `9. Շբ. ԳՉ. Տօն` | `9. Շբ. ԳՁ. Տօն` | Շբ. ԴՁ. |
| 639 | `10. Գշ. ԳՁ. Երկոտասան մարգարէի` | `10. Գշ. ԳՁ. Եր` | `10. Գշ. ԳՁ. Եր` | Գշ. ԴՁ. |

On the stand-in: 17 rows off alone, 11 of them on pages 3.1 Pro v4 corrected: `29. Դշ. ԲՁ. Յա` (expected Գշ. ԲՁ.), `5. Բշ. ԴԿ. Գեն` (expected Բշ. ԳԿ.), `8. Դշ. ԴԿ. Պահ` (expected Դշ. ԳԿ.), `27. Գշ. ԱԿ. Հի` (expected Գշ. ԳԿ.), `9. Շբ. ԴԿ. Եփե` (expected Շբ. ԳԿ.), `30. Դշ. ԴՁ. Հի` (expected Գշ. ԴՁ.), `21. Դշ. ԱՁ. Կի` (expected Գշ. ԱՁ.), `5. Դշ. ԴՁ. Երկ` (expected Գշ. ԴՁ.), `11. Բշ. ԴՁ. Պա` (expected Բշ. ԳՁ.), `9. Շբ. ԳՁ. Տօն` (expected Շբ. ԴՁ.), `14. Գշ. ԲՁ. Պա` (expected Դշ. ԲՁ.).

All breaking pairs (tone expected from the row before → printed):

| page | before | after | gap | weekday | tone | kind |
|---|---|---|--:|---|---|---|
| 557 | `15. Եշ. ԳՁ. պահոց։ Հարց. աղց` | `16. Ուր. ԴԿ. Յիշատակ Յովնանո` | 1 | ok | ԳԿ → ԴԿ | out of cycle |
| 557 | `16. Ուր. ԴԿ. Յիշատակ Յովնանո` | `17. Շբ. ԴՁ. Տօն ծննդեան սրբո` | 1 | ok | ԱՁ → ԴՁ | out of cycle |
| 560 | `27. Կիր. ԱՁ. Վեցերորդ։ Հարց ` | `29. Դշ. ԲՁ. Յակոբայ եւ Յովհա` | 2 | breaks | ok | weekday |
| 560 | `5. Գշ. ԱԿ. Ճրագալոյց Ծննդեան` | `12. Կիր. ԱՁ. Բարեկենդան Առաջ` | 7 | breaks | ok | weekday |
| 561 | `14. Կիր. ԴԿ. Խաչվերաց։ Մինչէ` | `16. Կիր. ԴՁ. Տասներորդ։ Բարե` | 2 | breaks | ԱԿ → ԴՁ | weekday |
| 565 | `2. Կիր. ԱԿ. Չորրորդ։ Հարց գ.` | `6. Եշ. ԴԿ. Աբրահամու եւ Խորե` | 4 | ok | ԳԿ → ԴԿ | out of cycle |
| 565 | `6. Եշ. ԴԿ. Աբրահամու եւ Խորե` | `8. Շբ. ԴԿ. Տօն Ծննդեանն սուր` | 2 | ok | ԱԿ → ԴԿ | out of cycle |
| 565 | `10. Բշ. ԱԿ. Պահք սուրբ Խաչին` | `16. Կիր. ԳԿ. Խաչվերաց։ Մինչե` | 6 | ok | ԴԿ → ԳԿ | out of cycle |
| 565 | `16. Կիր. ԳԿ. Խաչվերաց։ Մինչե` | `23. Կիր. ԴՁ. Երկրորդ։ Հմբ. դ` | 7 | ok | ԳՁ → ԴՁ | out of cycle |
| 567 | `7. Ուր. ԳՁ. Տօն Աւետեաց սրբո` | `14. Կիր. ԱԿ. Գալուստ Հոգւոյն` | 7 | breaks | ԲԿ → ԱԿ | weekday |
| 568 | `17. Կիր. ԴԿ. Խաչվերոց։ Մինչե` | `19. Կիր. ԴՁ. Տասներորդ։ Բարե` | 2 | breaks | ԱԿ → ԴՁ | weekday |
| 570 | `4. Կիր. ԳՁ. Երկրորդ։ Հարց բկ` | `5. Բշ. ԴԿ. Գենարիոսի եպիսկոպ` | 1 | ok | ԳԿ → ԴԿ | out of cycle |
| 570 | `5. Բշ. ԴԿ. Գենարիոսի եպիսկոպ` | `6. Գշ. ԴՁ. Աբգարու թագաւորին` | 1 | ok | ԱՁ → ԴՁ | out of cycle |
| 578 | `7. Կիր. ԴԿ. Նոր։ - Տօն Աւետե` | `9. Եշ. ԴԿ. Տօն Համբարձման Քր` | 2 | breaks | ԱԿ → ԴԿ | weekday |
| 583 | `17. Կիր. ԱՁ. Խաչվերաց։ Մինչե` | `19. Կիր. ԴԿ. Տասներորդ։ Համբ` | 2 | breaks | ԲՁ → ԴԿ | weekday |
| 584 | `7. Եշ. ԳՁ. Տօն Աւետեաց սրբու` | `12. Եշ. ԴԿ. Համբարձումն Քրիս` | 5 | breaks | ԱԿ → ԴԿ | weekday |
| 588 | `7. Գշ. ԲՁ. Տօն Աւետեաց որբու` | `14. Եշ. ԴԿ. Համբարձումն Քրիս` | 7 | breaks | ԱԿ → ԴԿ | weekday |
| 589 | `9. Կիր. ԴՁ. Հինգերորդ։ Հարց.` | `16. Կիր. ԴԿ. Վերափոխումն սու` | 7 | ok | ԳԿ → ԴԿ | tone |
| 589 | `25. Կիր. ԲԿ. Եօթներորդ. Գիւտ` | `27. Գշ. ԱԿ. Հիպերիքեանց, - և` | 2 | ok | ԳԿ → ԱԿ | out of cycle |
| 589 | `27. Գշ. ԱԿ. Հիպերիքեանց, - և` | `31. Շբ. ԱԿ. Ամենայն սրբոց՝ հ` | 4 | ok | ԳԿ → ԱԿ | out of cycle |
| 590 | `3. Կիր. ԱԿ. Եօթներորդ։ Պահք։` | `5. Գշ. ԱԿ. Ճրագալոյց Ծննդեան` | 2 | ok | ԲԿ → ԱԿ | tone |
| 591 | `7. Եշ. ԲԿ. Ադրիանոսի եւ կնոջ` | `9. Շբ. ԴԿ. Եփեսոսի սուրբ Ժող` | 2 | ok | ԳԿ → ԴԿ | out of cycle |
| 591 | `9. Շբ. ԴԿ. Եփեսոսի սուրբ Ժող` | `10. Կիր. ԴՁ. Հինգերորդ։ Հարց` | 1 | ok | ԱՁ → ԴՁ | out of cycle |
| 591 | `14. Կիր. ԱԿ. Խաչվերաց։ Տես յ` | `16. Կիր. ԱՁ. Տասներորդ։ Համբ` | 2 | breaks | ԲԿ → ԱՁ | weekday |
| 598 | `17. Կիր. ԱԿ. Խաչվերաց։ Տես մ` | `20. Բշ. ԱԿ. Պահք Յիսնակաց։ Հ` | 3 | breaks | ԳՁ → ԱԿ | weekday |
| 607 | `14. Կիր. ԲՁ. Խաչվերաց։ Տես մ` | `17. Բշ. ԲՁ. Պահք Յիսնակաց։ Հ` | 3 | breaks | ԳԿ → ԲՁ | weekday |
| 608 | `9. Կիր. ԱՁ. Առաջին։ Սկիզբն Յ` | `14. Կիր. ԲԿ. Վեցերորդ։ Հարց ` | 5 | breaks | ԳԿ → ԲԿ | weekday |
| 611 | `2. Շբ. ԲՁ. Տօն Ծննդեան սուրբ` | `9. Կիր. ԲԿ. Հինդերորդ։ Հարց ` | 7 | breaks | ԱԿ → ԲԿ | weekday |
| 611 | `28. Կիր. ԳՁ. Եօթներորդ։ Գիւտ` | `30. Դշ. ԴՁ. Հիպերիքեանց,-և Ս` | 2 | breaks | ok | out of cycle |
| 611 | `30. Դշ. ԴՁ. Հիպերիքեանց,-և Ս` | `31. Դշ. ԴԿ. Հարց գկ. Սուրբ ա` | 1 | breaks | ok | out of cycle |
| 612 | `3. Բշ. ԱՁ. Գենարիոսի եպիսկոպ` | `4. Դշ. ԱԿ. Աբգարու թագաւորին` | 1 | breaks | ok | out of cycle |
| 612 | `4. Դշ. ԱԿ. Աբգարու թագաւորին` | `9. Կիր. ԴՁ. Երրորդ. Տօն Յղու` | 5 | breaks | ok | out of cycle |
| 613 | `17. Կիր. ԲՁ. Խաչվերաց։ Տես յ` | `19. Կիր. ԱԿ. Տասներորդ։ Համբ` | 2 | breaks | ԳՁ → ԱԿ | weekday |
| 614 | `4. Բշ. ԱՁ. Գենարիոսի, եւ Մեր` | `9. Շբ. ԴԿ. Տօն Յղութեան սրբո` | 5 | ok | ԳԿ → ԴԿ | out of cycle |
| 614 | `9. Շբ. ԴԿ. Տօն Յղութեան սրբո` | `10. Կիր. ԴՁ. Երրորդ։ Հարց բկ` | 1 | ok | ԱՁ → ԴՁ | out of cycle |
| 615 | `12. Կիր. ԱՁ. Առաջին։ Սկիզբն ` | `17. Կիր. ԲԿ. Վեցերորդ։ Հարց ` | 5 | breaks | ԳԿ → ԲԿ | weekday |
| 617 | `5. Եշ. ԴԿ. Ճրագալոյց Ծննդեան` | `7. Դշ. ԳԿ. Պահոց։ Տօն Աւետեա` | 2 | breaks | ԱԿ → ԳԿ | weekday |
| 618 | `13. Կիր. ԱՁ. Առաջին։ Սկիզբն ` | `18. Կիր. ԲԿ. Վեցերորդ։ Հարց ` | 5 | breaks | ԳԿ → ԲԿ | weekday |
| 622 | `20. Բշ. ԴԿ. Թէոդոսի թագաւորի` | `21. Դշ. ԱՁ. Կիրակոսի եւ Յուղ` | 1 | breaks | ok | out of cycle |
| 622 | `21. Դշ. ԱՁ. Կիրակոսի եւ Յուղ` | `23. Եշ. ԲՁ. Վահանայ Գողթնացւ` | 2 | breaks | ok | out of cycle |
| 623 | `15. Կիր. ԱՁ. Առաջին։ Սկիզբն ` | `20. Կիր. ԲԿ. Վեցերորդ։ Հարց ` | 5 | breaks | ԳԿ → ԲԿ | weekday |
| 623 | `14. Կիր. ԲԿ. Խաչվերաց։ Տես յ` | `16. Կիր. ԲՁ. Տասներորդ։ Համբ` | 2 | breaks | ԳԿ → ԲՁ | weekday |
| 624 | `29. Բշ. ԳԿ. Որդւոցն Որոտման։` | `30. Դշ. ԴՁ. Պահք Ծննդեան Քրի` | 1 | breaks | ok | weekday |
| 624 | `4. Բշ. ԳԿ. Մակաբայեցւոցն, Եղ` | `5. Դշ. ԴՁ. Երկոտասան մարգարէ` | 1 | breaks | ok | out of cycle |
| 625 | `5. Դշ. ԴՁ. Երկոտասան մարգարէ` | `9. Շբ. ԲՁ. Որդւոց եւ թոռանց ` | 4 | breaks | ok | out of cycle |
| 625 | `3. Կիր. ԴԿ. Բուն բարեկենդան։` | `7. Կիր. ԲՁ. Վեցերորդ։ Տօն Աւ` | 4 | breaks | ԲԿ → ԲՁ | weekday |
| 628 | `4. Կիր. ԴԿ. Բուն բարեկենդան։` | `7. Շբ. ԳՁ. Կիւրղի Երուսաղեմա` | 3 | breaks | ԲՁ → ԳՁ | weekday |
| 631 | `5. Կիր. ԴԿ. Բուն բարեկենդան։` | `7. Ուր. ԱՁ. Տօն Աւետեաց Ս. Կ` | 2 | breaks | ԱԿ → ԱՁ | weekday |
| 631 | `17. Կիր. ԲԿ. Խաչվերաց։ Տես յ` | `19. Կիր. ԲՁ. Տասներորդ։ Համբ` | 2 | breaks | ԳԿ → ԲՁ | weekday |
| 632 | `6. Դշ. ԲԿ. Հարց դձ. Ճշմարտապ` | `9. Շբ. ԳՁ. Տօն Յղութեան սրբո` | 3 | ok | ԴՁ → ԳՁ | out of cycle |
| 632 | `9. Շբ. ԳՁ. Տօն Յղութեան սրբո` | `10. Կիր. ԴԿ. Երրորդ։ Հարց բկ` | 1 | ok | ԳԿ → ԴԿ | out of cycle |
| 633 | `6. Կիր. ԴԿ. Բուն բարեկենդան։` | `7. Եշ. ԴԿ. Պահոց. Տօն Աւետեա` | 1 | breaks | ԱՁ → ԴԿ | weekday |
| 635 | `14. Եշ. ԴՁ. Յովհաննու Կարապե` | `16. Շբ. ԴՁ. Պետրոսի հայրապետ` | 2 | ok | ԱՁ → ԴՁ | tone |
| 639 | `8. Կիր. ԳՁ. Չորրորդ։ Հարց գ.` | `10. Գշ. ԳՁ. Երկոտասան մարգար` | 2 | ok | ԴՁ → ԳՁ | out of cycle |
| 639 | `10. Գշ. ԳՁ. Երկոտասան մարգար` | `14. Շբ. ԲՁ. Տեառնընդառաջ։` | 4 | ok | ԱՁ → ԲՁ | out of cycle |

Unparseable day-row starts on Paddle (weekday + tone token, top 15): `Կիր Բկ` ×17, `Բչ ԱԿ` ×10, `Դչ ԱՁ` ×10, `Բչ ԲՁ` ×9, `Դչ ԱԿ` ×9, `Դչ ԴԿ` ×8, `Դչ ԳՁ` ×8, `Դչ ԲՁ` ×8, `Բչ ԴԿ` ×7, `Գչ ԱՁ` ×7, `Կիր ԱՁ` ×6, `Գչ ԱԿ` ×6, `Բչ ԱՁ` ×6, `Դչ ԳԿ` ×6, `Գչ ԴՁ` ×6.

## Near-duplicate lines

Paddle alone: **181 lines** (1.3%), 76 where both engines agree. Stand-in: 144.

## Rare word forms: the check fixed in advance

Words of the typed lines' text, aligned to the typed reference; a word is wrong when it falls outside the matching blocks. Counted per word, unweighted.

| text of the typed lines | counts over | rule | wrong words rare | right words rare | ratio |
|---|---|---|--:|--:|--:|
| v4+rules (stand-in) | the same text, book-wide | (a) | 0/1 = 0.0% | 27/580 = 4.7% | 0.0× |
| v4+rules (stand-in) | the same text, book-wide | (b) | 0/1 = 0.0% | 10/580 = 1.7% | 0.0× |
| Paddle | the same text, book-wide | (a) | 11/24 = 45.8% | 27/557 = 4.8% | 9.5× |
| Paddle | the same text, book-wide | (b) | 6/24 = 25.0% | 10/557 = 1.8% | 13.9× |
| Tesseract | the same text, book-wide | (a) | 10/34 = 29.4% | 26/546 = 4.8% | 6.2× |
| Tesseract | the same text, book-wide | (b) | 6/34 = 17.6% | 9/546 = 1.6% | 10.7× |

## Coverage and residual against the baseline

Typed ceiling lines: 163 (103 agree, 60 disagree stratum), weighted back to the book by the sample's strata (the strata recount, Phase 9 step 4, is pending). The baseline skips a line when the engines agree and 3.1 Pro v4 left it unchanged; a rule takes the lines it routes out of the skipped set. **Coverage** = the book's share of lines skipped; **residual** = the book's share of lines skipped *and* wrong (v4+rules against the typed text); the upper bound is one-sided 95% Clopper–Pearson on the error rate among the skipped typed lines. *Routes* = the share of the 5,353 baseline-skipped lines on the 103 corrected pages the rule routes.

| rule | coverage | skipped typed | wrong among them | residual | 95% upper (rate in skipped) | routes | baseline misses caught |
|---|--:|--:|--:|--:|--:|--:|---|
| baseline | 60.3% | 98 | 4 | 2.46% | 9.1% | 0.0% | – |
| risk patterns (tone + weekday) | 50.5% | 82 | 2 | 1.23% | 7.5% | 16.2% | `p638.027`, `p457.006` |
| day rows | 60.3% | 98 | 4 | 2.46% | 9.1% | 0.4% | – |
| near-duplicates | 59.7% | 97 | 3 | 1.85% | 7.8% | 0.7% | `p632.057` |
| rare forms (a) once | 49.8% | 81 | 3 | 1.85% | 9.3% | 14.4% | `p543.047` |
| rare forms (b) once, 1 edit from 5+ | 54.8% | 89 | 3 | 1.85% | 8.5% | 3.8% | `p543.047` |
| day rows + near-dups + rare (b) | 54.2% | 88 | 2 | 1.23% | 7.0% | 4.9% | `p632.057`, `p543.047` |
| … + risk patterns | 44.3% | 72 | 0 | 0.00% | 4.1% | 20.4% | `p632.057`, `p543.047`, `p638.027`, `p457.006` |

Baseline misses (skipped and wrong) and what each rule says about them:

- `p632.057`: typed `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`, v4+rules `Պարսամայ, եւ Ոնոփրիոսի ճըդ-` — near-duplicates: one edit from «Պարսամայ, եւ Ոնոփրիոսի ճըգ-» (×4)
- `p543.047`: typed `և միջոցդ իբրու անշարժք, սակայն ոմանք տօնք շար-`, v4+rules `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-` — rare forms (a) once: rare: միջոցդ; rare forms (b) once, 1 edit from 5+: rare: միջոցդ
- `p638.027`: typed `աձ. Ըզքեզ արդար եւ ուղիղ դա-`, v4+rules `այ. Ըզքեզ արդար եւ ուղիղ դա-` — risk patterns (tone + weekday): tone code
- `p457.006`: typed `Եւ առաւօտու օրհնութիւն. դկ. Խոր-`, v4+rules `Եւ առաւօտու օրհնութիւն. գկ. Խոր-` — risk patterns (tone + weekday): tone code
