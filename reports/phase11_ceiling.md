# Phase 11: ceiling of the Calfa engines, and LLM correction (provisional)

Generated 2026-12-02T19:02:20+00:00 by `dev/ocr_eval/ceiling.py`. A line counts as wrong if any character differs after normalization (look-alike punctuation folded, spaces ignored), or if a corrector was asked for it and gave no reading. Rates are weighted back to the whole book from the two strata, each engine's on the typed lines it covers (a line it wasn't run on is left out: see coverage). The 95% intervals are a paired bootstrap: every engine is scored on the same resamples of the typed lines.

Book: 14127 lines; the OCR engines disagree on 5079 (36.0%). Typed so far: 63 of 274 sampled disagreements, 100 of 218 agreements.

| engine | coverage (answered / typed) | wrong on disagree | wrong on agree | **error-free lines** | 95% interval | ≈ lines per error | broke (agreed & right → wrong) |
|---|--:|--:|--:|--:|--:|--:|--:|
| `corr-gemini-4-v4+rules` | 163/163 | 1/63 | 4/100 | **96.9%** | 94.2%–99.4% | 32 | 1 |
| `corr-opus-5.5-v4-all+rules` | 163/163 | 3/63 | 3/100 | **96.4%** | 93.3%–98.9% | 28 | 0 |
| `corr-gemini-3.1-pro-v4+rules` | 163/163 | 2/63 | 4/100 | **96.3%** | 93.2%–98.8% | 27 | 0 |
| `corr-gemini-3.1-pro-v4-json+rules` | 163/163 | 3/63 | 4/100 | **95.7%** | 92.5%–98.7% | 23 | 1 |
| `corr-gpt-6.2-v4+rules` | 163/163 | 4/63 | 4/100 | **95.2%** | 91.5%–98.2% | 21 | 1 |
| `corr-opus-5.5-v4-all` | 163/163 | 3/63 | 5/100 | **95.1%** | 91.5%–98.2% | 20 | 0 |
| `corr-gemini-3.1-pro-v3+rules` | 41/163 | 1/13 | 1/28 | **94.9%** | 87.2%–100.0% | 20 | 1 |
| `corr-gemini-3.1-pro-v5+rules` | 41/163 | 1/13 | 1/28 | **94.9%** | 87.2%–100.0% | 20 | 1 |
| `corr-opus-5.5-v4+rules` | 163/163 | 5/63 | 4/100 | **94.6%** | 91.0%–97.6% | 18 | 0 |
| `corr-gemini-3.1-pro+rules` | 41/163 | 2/13 | 1/28 | **92.2%** | 83.0%–100.0% | 13 | 1 |
| `corr-gemini-3.1-pro-v4-json` | 163/163 | 4/63 | 16/100 | **87.5%** | 82.3%–92.1% | 8 | 1 |
| `corr-gemini-3.1-pro-v4` | 163/163 | 4/63 | 16/100 | **87.5%** | 82.0%–92.0% | 8 | 0 |
| `corr-gpt-6.2-v4` | 163/163 | 5/63 | 16/100 | **86.9%** | 81.5%–91.8% | 8 | 1 |
| `corr-gemini-4-v4` | 163/163 | 6/63 | 16/100 | **86.3%** | 80.9%–91.4% | 7 | 1 |
| `corr-gemini-3.1-pro-v3` | 41/163 | 1/13 | 5/28 | **85.8%** | 75.0%–95.6% | 7 | 1 |
| `corr-gemini-3.1-pro-v5` | 41/163 | 1/13 | 5/28 | **85.8%** | 75.0%–95.6% | 7 | 1 |
| `corr-opus-5.5-v4` | 163/163 | 7/63 | 16/100 | **85.8%** | 80.3%–90.7% | 7 | 0 |
| `corr-gemini-3.1-pro` | 41/163 | 2/13 | 5/28 | **83.0%** | 71.2%–93.9% | 6 | 1 |
| `paddle-calfa-tiny+rules` | 163/163 | 27/63 | 6/100 | **80.7%** | 75.4%–85.7% | 5 | 0 |
| `paddle-calfa-tiny` | 163/163 | 29/63 | 18/100 | **71.9%** | 65.1%–78.1% | 4 | – |
| `tess-calfa-n+rules` | 163/163 | 48/63 | 6/100 | **68.8%** | 64.1%–73.5% | 3 | 0 |
| `corr-opus-5.5-image-only+rules` | 160/163 + 3 no reading | 29/63 | 24/100 | **68.1%** | 61.2%–74.6% | 3 | 18 |
| `corr-opus-5.5-image-only` | 160/163 + 3 no reading | 29/63 | 24/100 | **68.1%** | 61.2%–74.6% | 3 | 18 |
| `tess-calfa-n` | 163/163 | 52/63 | 18/100 | **58.8%** | 52.8%–64.6% | 2 | – |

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
