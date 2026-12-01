# Phase 11: corrector comparison and consensus

Generated 2026-12-01T19:21:24+00:00 by `uv run python -m dev.ocr_eval.consensus`. Plan and findings: `docs/phase_11_ocr_comparison.md`, "Planned: corrector comparison for a consensus first pass".

Typed ceiling lines: 163 (100 agree, 63 disagree stratum), weighted back to the book by the strata. Every corrector is scored with the `՚ի` rule. A line a corrector gave no reading for counts as not error-free and never agrees.

## Correctors, and the trio by the rule fixed in advance

| maker | corrector + rule | error-free | wrong | no reading | broke | run (in / out tokens) | picked |
|---|---|--:|--:|--:|--:|--:|---|
| Google | `corr-gemini-3.1-pro-v4+rules` | 96.3% | 6 | 0 | 0 | 13.30M / 0.75M |  |
| Google | `corr-gemini-4-v4+rules` | 96.9% | 5 | 0 | 1 | 7.41M / 0.41M | **yes** |
| Anthropic | `corr-opus-5.5-v4-all+rules` | 96.4% | 6 | 0 | 0 | 1.27M / 0.38M | **yes** |
| Anthropic | `corr-opus-5.5-image-only+rules` | 68.1% | 53 | 3 | 17 | 0.90M / 0.48M |  |
| OpenAI | `corr-gpt-6.2-v4+rules` | 95.2% | 8 | 0 | 1 | 0.57M / 0.16M | **yes** |

Token totals sum every logged run of that predictions file (fills and smoke tests included).

## Coverage and residual

**Coverage** is the book's share of lines skipped (weighted typed lines); *on pages* is the share of all 8,556 lines on the 103 corrected pages skipped (unweighted, every line). **Residual** is the book's share skipped *and* wrong; the upper bound is one-sided 95% Clopper–Pearson on the error rate among the skipped typed lines.

| first pass skips | coverage | on pages | skipped typed | wrong among them | residual | 95% upper (rate in skipped) | wrong lines |
|---|--:|--:|--:|--:|--:|--:|---|
| baseline: engines agree, 3.1 Pro v4 unchanged | 62.8% | 63.0% | 98 | 4 | 2.56% | 9.1% | `p632.057`, `p543.047`, `p638.027`, `p457.006` |
| **trio**: `corr-gemini-4-v4` + `corr-opus-5.5-v4-all` + `corr-gpt-6.2-v4` | 93.4% | 94.2% | 152 | 2 | 1.21% | 4.1% | `p593.055`, `p543.047` |
| pair: `corr-gemini-4-v4` + `corr-opus-5.5-v4-all` | 95.7% | 96.0% | 156 | 2 | 1.21% | 4.0% | `p593.055`, `p543.047` |
| pair: `corr-gemini-4-v4` + `corr-gpt-6.2-v4` | 95.8% | 96.4% | 156 | 3 | 1.85% | 4.9% | `p593.055`, `p543.047`, `p457.006` |
| pair: `corr-opus-5.5-v4-all` + `corr-gpt-6.2-v4` | 95.2% | 95.6% | 155 | 3 | 1.85% | 4.9% | `p593.055`, `p543.047`, `p638.027` |
| baseline + adopted routing rules | 56.4% | 56.6% | 88 | 1 | 0.64% | 5.3% | `p543.047` |
| **trio + adopted routing rules** | 82.0% | 79.7% | 133 | 2 | 1.21% | 4.7% | `p593.055`, `p543.047` |

For information only (not a pick: the rule above chose the trio):

| first pass skips | coverage | on pages | skipped typed | wrong among them | residual | 95% upper (rate in skipped) | wrong lines |
|---|--:|--:|--:|--:|--:|--:|---|
| trio with `corr-opus-5.5-image-only` | 65.0% | 63.9% | 105 | 0 | 0.00% | 2.8% | – |
| all five correctors | 64.4% | 62.4% | 104 | 0 | 0.00% | 2.8% | – |

## The trio's wrong lines

Every typed line at least one trio member gets wrong; *skipped* marks the ones all three agree on (the residual).

- `p457.006` (agree): typed `Եւ առաւօտու օրհնութիւն. դկ. Խոր-`; gemini-4-v4 `Եւ առաւօտու օրհնութիւն. գկ. Խոր-`; opus-5.5-v4-all `Եւ առաւօտու օրհնութիւն. դկ. Խոր-`; gpt-6.2-v4 `Եւ առաւօտու օրհնութիւն. գկ. Խոր-`
- `p467.061` (disagree): typed `Երկրորդ կիւրակէ մեծի պահոց. ահ.`; gemini-4-v4 `Երկրորդ կիւրակէ մեծի պահոց. ահ.`; opus-5.5-v4-all `Երկրորդ կիւրակէ մեծի պահոց. ահ.`; gpt-6.2-v4 `Երկրորդ կիրակէ մեծի պահոց. ահ.`
- `p478.063` (agree): typed `սանել զնան. փոխ, Երանի որ խորհի։`; gemini-4-v4 `սանել զնան. փոխ, Երանի որ խորհի։`; opus-5.5-v4-all `սանել զնան. փոխ, Երանի որ խորհի։`; gpt-6.2-v4 `սանել զնա. փոխ, Երանի որ խորհի։`
- `p489.078` (disagree): typed `Երեքշաբաթ ահ. աձ Երգեսցուք։ Հարց`; gemini-4-v4 `Երեքշաբաթ ահ. աձ Երգեսցուք։ Հարց`; opus-5.5-v4-all `Երեքշաբաթ ահ. աձ Երգեսցուք։ Հարց`; gpt-6.2-v4 `Երեքշաբաթ. ահ. աձ. Երգեսցուք։ Հարց`
- `p499.006` (disagree): typed `դկ. Որ զամենազօր։ Առաւօտու աւետա-`; gemini-4-v4 `դկ. Որ զամենազօր։ Առաւօտու աւետա-`; opus-5.5-v4-all `դկ. Որ զամենազոր։ Առաւօտու աւետա-`; gpt-6.2-v4 `դկ. Որ զամենազօր։ Առաւօտու աւետա-`
- `p519.032` (disagree): typed `վ. 14. ձեօք հանդերձ։ Ալէ. Կացցէ դըշ-`; gemini-4-v4 `վ. 14. ձեօք հանդերձ։ Ալէ. Կացցէ դըշ-`; opus-5.5-v4-all `վ. 14. ձեօք հանդերձ։ Ալէ Կացցէ դըշ-`; gpt-6.2-v4 `վ. 14. ձեօք հանդերձ։ Ալէ. Կացցէ դըշ-`
- `p523.017` (disagree): typed `դձ. Այսօր ժողովեալ։ Զկնի՝ սաղ. ՃԼԱ.`; gemini-4-v4 `գձ. Այսօր ժողովեալ։ Զկնի՝ սաղ. ՃԼԱ.`; opus-5.5-v4-all `դձ. Այսօր ժողովեալ։ Զկնի՝ սաղ. ՃԼԱ.`; gpt-6.2-v4 `դձ. Այսօր ժողովեալ։ Զկնի՝ սաղ. ՃԼԱ.`
- `p523.034` (disagree): typed `Աւետարան Յովհ. ԺԱ. 1. Եւ էր ոմն`; gemini-4-v4 `Աւետարան Յովհ. ԺԱ. 1. Եւ էր ոմն`; opus-5.5-v4-all `Աւետարան Յովհ. ԺԱ. 1. Եւ էր ոմն`; gpt-6.2-v4 `Աւետարան Յովհ. ժԱ. 1. Եւ էր ոմն`
- `p543.047` (agree) **skipped**: typed `և միջոցդ իբրու անշարժք, սակայն ոմանք տօնք շար-`; gemini-4-v4 `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-`; opus-5.5-v4-all `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-`; gpt-6.2-v4 `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-`
- `p593.055` (disagree) **skipped**: typed `Իսկ յայլ տարիսն որպէս եդեալքդ են`; gemini-4-v4 `Իսկ յայլ տարիսն որպէս եդեալդ են`; opus-5.5-v4-all `Իսկ յայլ տարիսն որպէս եդեալդ են`; gpt-6.2-v4 `Իսկ յայլ տարիսն որպէս եդեալդ են`
- `p617.002` (agree): typed `րեկենդան Ծննդեան պահոցն։ Ե-`; gemini-4-v4 `րեկենդան Ծննդեան պահոցն։ Եւ`; opus-5.5-v4-all `րեկենդան Ծննդեան պահոցն։ Ե-`; gpt-6.2-v4 `րեկենդան Ծննդեան պահոցն։ Ե-`
- `p632.057` (agree): typed `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`; gemini-4-v4 `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`; opus-5.5-v4-all `Պարսամայ, եւ Ոնոփրիոսի ճըդ-`; gpt-6.2-v4 `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`
- `p638.027` (agree): typed `աձ. Ըզքեզ արդար եւ ուղիղ դա-`; gemini-4-v4 `աձ. Ըզքեզ արդար եւ ուղիղ դա-`; opus-5.5-v4-all `այ. Ըզքեզ արդար եւ ուղիղ դա-`; gpt-6.2-v4 `այ. Ըզքեզ արդար եւ ուղիղ դա-`
