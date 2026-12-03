# Phase 11: ceiling of the Calfa engines, and LLM correction (provisional)

Generated 2026-12-03T16:00:33+00:00 by `dev/ocr_eval/ceiling.py`. A line counts as wrong if any character differs after normalization (look-alike punctuation folded, spaces ignored), or if a corrector was asked for it and gave no reading. Rates are weighted back to the whole book from the two strata, each engine's on the typed lines it covers (a line it wasn't run on is left out: see coverage). The 95% intervals are a paired bootstrap: every engine is scored on the same resamples of the typed lines.

Book: 14127 lines; the OCR engines disagree on 5079 (36.0%). Typed so far: 97 of 274 sampled disagreements, 111 of 218 agreements.

| engine | coverage (answered / typed) | wrong on disagree | wrong on agree | **error-free lines** | 95% interval | ≈ lines per error | broke (agreed & right → wrong) |
|---|--:|--:|--:|--:|--:|--:|--:|
| `corr-gemini-4-v4+rules` | 208/208 | 1/97 | 4/111 | **97.3%** | 94.8%–99.4% | 37 | 1 |
| `corr-opus-5.5-v4-all+rules` | 208/208 | 3/97 | 4/111 | **96.6%** | 93.9%–98.9% | 29 | 0 |
| `corr-gemini-3.1-pro-v3+rules` | 51/208 | 1/21 | 1/30 | **96.2%** | 90.1%–100.0% | 26 | 1 |
| `corr-gemini-3.1-pro-v5+rules` | 51/208 | 1/21 | 1/30 | **96.2%** | 90.1%–100.0% | 26 | 1 |
| `corr-gemini-3.1-pro-v4-json+rules` | 208/208 | 4/97 | 5/111 | **95.6%** | 92.4%–98.3% | 23 | 1 |
| `corr-gpt-6.2-v4+rules` | 208/208 | 4/97 | 5/111 | **95.6%** | 92.6%–98.3% | 23 | 1 |
| `corr-opus-5.5-v4-all` | 208/208 | 3/97 | 6/111 | **95.4%** | 92.2%–98.1% | 22 | 0 |
| `corr-opus-5.5-v4+rules` | 208/208 | 5/97 | 5/111 | **95.3%** | 92.0%–97.9% | 21 | 0 |
| `corr-gemini-3.1-pro-v4+rules` | 208/208 | 4/97 | 6/111 | **95.1%** | 91.8%–97.9% | 20 | 0 |
| `corr-gemini-3.1-pro+rules` | 51/208 | 2/21 | 1/30 | **94.4%** | 87.5%–100.0% | 18 | 1 |
| `corr-gemini-4-v4` | 208/208 | 7/97 | 16/111 | **88.2%** | 83.6%–92.7% | 8 | 1 |
| `corr-gemini-3.1-pro-v4-json` | 208/208 | 6/97 | 17/111 | **88.0%** | 83.4%–92.6% | 8 | 1 |
| `corr-gemini-3.1-pro-v3` | 51/208 | 1/21 | 5/30 | **87.6%** | 78.0%–96.0% | 8 | 1 |
| `corr-gemini-3.1-pro-v5` | 51/208 | 1/21 | 5/30 | **87.6%** | 78.0%–96.0% | 8 | 1 |
| `corr-gpt-6.2-v4` | 208/208 | 7/97 | 17/111 | **87.6%** | 82.7%–92.4% | 8 | 1 |
| `corr-opus-5.5-v4` | 208/208 | 8/97 | 17/111 | **87.2%** | 82.6%–91.8% | 8 | 0 |
| `corr-gemini-3.1-pro-v4` | 208/208 | 7/97 | 18/111 | **87.0%** | 82.3%–92.0% | 8 | 0 |
| `corr-gemini-3.1-pro` | 51/208 | 2/21 | 5/30 | **85.9%** | 75.9%–95.3% | 7 | 1 |
| `paddle-calfa-tiny+rules` | 208/208 | 41/97 | 8/111 | **80.2%** | 75.2%–84.9% | 5 | 0 |
| `paddle-calfa-tiny` | 208/208 | 44/97 | 20/111 | **72.2%** | 66.1%–78.0% | 4 | – |
| `tess-calfa-n+rules` | 208/208 | 77/97 | 8/111 | **66.8%** | 62.5%–71.2% | 3 | 0 |
| `corr-opus-5.5-image-only+rules` | 204/208 + 4 no reading | 44/97 | 30/111 | **66.4%** | 60.2%–72.7% | 3 | 22 |
| `corr-opus-5.5-image-only` | 204/208 + 4 no reading | 44/97 | 30/111 | **66.4%** | 60.2%–72.7% | 3 | 22 |
| `tess-calfa-n` | 208/208 | 82/97 | 20/111 | **58.1%** | 52.9%–63.5% | 2 | – |

## On the lines every engine covers

The 18 engines that cover all 208 typed lines (answered, or asked and given no reading), each scored on those same lines, so the rows compare like with like. Left out: `corr-gemini-3.1-pro+rules`, `corr-gemini-3.1-pro-v3+rules`, `corr-gemini-3.1-pro-v3`, `corr-gemini-3.1-pro-v5+rules`, `corr-gemini-3.1-pro-v5`, `corr-gemini-3.1-pro` (run on part of the sample). The rows repeat those engines' rows above: an engine that covers every typed line is scored on the same lines and resamples there too.

| engine | wrong on disagree | wrong on agree | **error-free lines** | 95% interval | ≈ lines per error | broke (agreed & right → wrong) |
|---|--:|--:|--:|--:|--:|--:|
| `corr-gemini-4-v4+rules` | 1/97 | 4/111 | **97.3%** | 94.8%–99.4% | 37 | 1 |
| `corr-opus-5.5-v4-all+rules` | 3/97 | 4/111 | **96.6%** | 93.9%–98.9% | 29 | 0 |
| `corr-gemini-3.1-pro-v4-json+rules` | 4/97 | 5/111 | **95.6%** | 92.4%–98.3% | 23 | 1 |
| `corr-gpt-6.2-v4+rules` | 4/97 | 5/111 | **95.6%** | 92.6%–98.3% | 23 | 1 |
| `corr-opus-5.5-v4-all` | 3/97 | 6/111 | **95.4%** | 92.2%–98.1% | 22 | 0 |
| `corr-opus-5.5-v4+rules` | 5/97 | 5/111 | **95.3%** | 92.0%–97.9% | 21 | 0 |
| `corr-gemini-3.1-pro-v4+rules` | 4/97 | 6/111 | **95.1%** | 91.8%–97.9% | 20 | 0 |
| `corr-gemini-4-v4` | 7/97 | 16/111 | **88.2%** | 83.6%–92.7% | 8 | 1 |
| `corr-gemini-3.1-pro-v4-json` | 6/97 | 17/111 | **88.0%** | 83.4%–92.6% | 8 | 1 |
| `corr-gpt-6.2-v4` | 7/97 | 17/111 | **87.6%** | 82.7%–92.4% | 8 | 1 |
| `corr-opus-5.5-v4` | 8/97 | 17/111 | **87.2%** | 82.6%–91.8% | 8 | 0 |
| `corr-gemini-3.1-pro-v4` | 7/97 | 18/111 | **87.0%** | 82.3%–92.0% | 8 | 0 |
| `paddle-calfa-tiny+rules` | 41/97 | 8/111 | **80.2%** | 75.2%–84.9% | 5 | 0 |
| `paddle-calfa-tiny` | 44/97 | 20/111 | **72.2%** | 66.1%–78.0% | 4 | – |
| `tess-calfa-n+rules` | 77/97 | 8/111 | **66.8%** | 62.5%–71.2% | 3 | 0 |
| `corr-opus-5.5-image-only+rules` | 44/97 | 30/111 | **66.4%** | 60.2%–72.7% | 3 | 22 |
| `corr-opus-5.5-image-only` | 44/97 | 30/111 | **66.4%** | 60.2%–72.7% | 3 | 22 |
| `tess-calfa-n` | 82/97 | 20/111 | **58.1%** | 52.9%–63.5% | 2 | – |

## Agreed but wrong (both OCR engines made the same mistake)

- `p563.008`: ref `ռաջին հատորն տես մինչեւ ՚ի տաս-`, both `ռաջին հատորն տես մինչեւ ի տաս-`
- `p596.077`: ref `՚ի վերդ ես։`, both `ի վերդ ես։`
- `p533.028`: ref `՚ի խաղաղութեան. այս նշանաւ սուրբ`, both `ի խաղաղութեան. այս նշանաւ սուրբ`
- `p640.079`: ref `՚ի յԵրկրորդ հատորին գտեալ զխորան`, both `ի յԵրկրորդ հատորին գտեալ զխորան`
- `p632.057`: ref `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`, both `Պարսամայ, եւ Ոնոփրիոսի ճըդ-`
- `p547.062`: ref `յիւրայնոցն։ Ալէ. ՚ի ձայնէն։ Աւետարան`, both `յիւրայնոցն։ Ալէ. ի ձայնէն։ Աւետարան`
- `p491.046`: ref `պարտաւորեսցիս։ Մեսե. Աստուած աս-`, both `պարտաւորեսցիս։ Մեսե. Աոտուած աս-`
- `p561.061`: ref `սուրբ Կուսին ՚ի յԱննայէ։`, both `սուրբ Կուսին ի յԱննայէ։`
- `p478.091`: ref `վ. 28. հաւատովք ՚ի փրկութիւն։ Երգ՝`, both `վ. 28. հաւատովք ի փրկութիւն։ Երգ՝`
- `p543.047`: ref `և միջոցդ իբրու անշարժք, սակայն ոմանք տօնք շար-`, both `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-`
- `p638.027`: ref `աձ. Ըզքեզ արդար եւ ուղիղ դա-`, both `այ. Ըզքեզ արդար եւ ուղիղ դա-`
- `p457.006`: ref `Եւ առաւօտու օրհնութիւն. դկ. Խոր-`, both `Եւ առաւօտու օրհնութիւն. գկ. Խոր-`
- `p475.019`: ref `որպէս ՚ի վերոյ։`, both `որպէս ի վերոյ։`
- `p504.061`: ref `նման հօր եւ. զերկուսն ՚ի միասին ասա։ Ա-`, both `նման հօր եւ. զերկուսն ի միասին ասա։ Ա-`
- `p505.015`: ref `իւր սարօքն։ Ալէ. սաղ. Առաքես զոգի`, both `իւր սարօքն։ Ալէ. սաղ. Առաքես զողի`
- `p538.036`: ref `կեցցէ ՚ի նոսին։ Ալէ. ՚ի ձայնէն։ Աւե-`, both `կեցցէ ի նոսին։ Ալէ. ի ձայնէն։ Աւե-`
- `p623.041`: ref `Ծննդեան Ս. Կուսին ՚ի յԱննայէ։`, both `Ծննդեան Ս. Կուսին ի յԱննայէ։`
- `p634.012`: ref `Աստուածածնի ՚ի յԱննայէ։`, both `Աստուածածնի ի յԱննայէ։`
- `p560.051`: ref `Քրիստոսի Աստուծոյ մերոյ։ Եւ`, both `Քրիստոսի Աստուծոյ մերոյ։ Ե-`
- `p461.062`: ref `գերազանցեալ, իւր սարօքն։ Ճաշու Սաղ.`, both `գերաղանցեալ, իւր սարօքն։ Ճաչու Սաղ.`
