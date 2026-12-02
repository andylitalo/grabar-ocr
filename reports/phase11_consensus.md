# Phase 11: corrector comparison and consensus

Generated 2026-12-02T18:43:24+00:00 by `uv run python -m dev.ocr_eval.consensus`. Plan and findings: `docs/phase_11_ocr_comparison.md`, "Planned: corrector comparison for a consensus first pass".

Typed ceiling lines: 163 (100 agree, 63 disagree stratum), weighted back to the book by the strata. Every corrector is scored with the `՚ի` rule. A line a corrector gave no reading for counts as not error-free and never agrees.

## Correctors, and the trio by the rule fixed in advance

| maker | corrector + rule | error-free | wrong | no reading | broke | run (in / out tokens) | cost per page | picked |
|---|---|--:|--:|--:|--:|--:|--:|---|
| Google | `corr-gemini-3.1-pro-v4+rules` | 96.3% | 6 | 0 | 0 | 13.30M / 0.75M | $0.099 |  |
| Google | `corr-gemini-4-v4+rules` | 96.9% | 5 | 0 | 1 | 11.09M / 0.61M | $0.184 | **yes** |
| Anthropic | `corr-opus-5.5-v4+rules` | 94.6% | 9 | 0 | 0 | 0.81M / 0.38M | $0.105 |  |
| Anthropic | `corr-opus-5.5-v4-all+rules` | 96.4% | 6 | 0 | 0 | 1.27M / 0.38M | $0.123 | **yes** |
| Anthropic | `corr-opus-5.5-image-only+rules` | 68.1% | 53 | 3 | 17 | 0.90M / 0.48M | $0.127 |  |
| OpenAI | `corr-gpt-6.2-v4+rules` | 95.2% | 8 | 0 | 1 | 0.57M / 0.16M | $0.026 | **yes** |

Token totals sum every logged run of that predictions file (fills and smoke tests included); cost per page is those tokens at the listed price (`PRICE`) over the pages those runs corrected, the tie-break's cost.

## Coverage and residual

**Coverage** is the book's share of lines skipped (weighted typed lines); *on pages* is the share of all 8,556 lines on the 103 corrected pages skipped (unweighted, every line). **Residual** is the book's share skipped *and* wrong, with a one-sided 95% upper bound on that share (Fay–Feuer gamma method over the two strata). **Error rate in skipped** is the share of the skipped typed lines that are wrong (unweighted: a typed line's book weight differs by ~12% between the strata), with a one-sided 95% Clopper–Pearson upper bound.

| first pass skips | coverage | on pages | skipped typed | wrong among them | residual | 95% upper (residual) | error rate in skipped | 95% upper (rate) | wrong lines |
|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| baseline: engines agree, 3.1 Pro v4 unchanged | 62.8% | 63.0% | 98 | 4 | 2.56% | 5.9% | 4.08% | 9.1% | `p632.057`, `p543.047`, `p638.027`, `p457.006` |
| **trio**: `corr-gemini-4-v4` + `corr-opus-5.5-v4-all` + `corr-gpt-6.2-v4` | 93.3% | 94.1% | 152 | 2 | 1.21% | 3.9% | 1.32% | 4.1% | `p593.055`, `p543.047` |
| pair: `corr-gemini-4-v4` + `corr-opus-5.5-v4-all` | 95.7% | 96.0% | 156 | 2 | 1.21% | 3.9% | 1.28% | 4.0% | `p593.055`, `p543.047` |
| pair: `corr-gemini-4-v4` + `corr-gpt-6.2-v4` | 95.7% | 96.3% | 156 | 3 | 1.85% | 4.8% | 1.92% | 4.9% | `p593.055`, `p543.047`, `p457.006` |
| pair: `corr-opus-5.5-v4-all` + `corr-gpt-6.2-v4` | 95.2% | 95.6% | 155 | 3 | 1.85% | 4.8% | 1.94% | 4.9% | `p593.055`, `p543.047`, `p638.027` |
| baseline + adopted routing rules | 56.4% | 56.6% | 88 | 1 | 0.64% | 3.0% | 1.14% | 5.3% | `p543.047` |
| **trio + adopted routing rules** | 81.4% | 79.7% | 132 | 2 | 1.21% | 3.9% | 1.52% | 4.7% | `p593.055`, `p543.047` |

The routing rules read the text each first pass would publish: 3.1 Pro v4 + the rule for the baseline; for the trio, its shared reading where all three agree and `corr-gemini-4-v4`'s elsewhere; Paddle + the rule off the corrected pages. Hymn tone codes read Paddle.

For information only (not a pick: the rule above chose the trio):

| first pass skips | coverage | on pages | skipped typed | wrong among them | residual | 95% upper (residual) | error rate in skipped | 95% upper (rate) | wrong lines |
|---|--:|--:|--:|--:|--:|--:|--:|--:|---|
| trio with `corr-opus-5.5-v4` | 93.9% | 94.2% | 153 | 3 | 1.85% | 4.8% | 1.96% | 5.0% | `p593.055`, `p543.047`, `p457.006` |
| trio with `corr-opus-5.5-image-only` | 65.0% | 63.8% | 105 | 0 | 0.00% | 1.9% | 0.00% | 2.8% | – |
| all five correctors | 64.4% | 62.2% | 104 | 0 | 0.00% | 1.9% | 0.00% | 2.8% | – |
| trio, `corr-opus-5.5-image-only` vetoing on punctuation or case only | 87.7% | 89.3% | 143 | 1 | 0.57% | 2.9% | 0.70% | 3.3% | `p593.055` |

The veto (set down 2026-12-02, after `p543.047` suggested it) sends to review a skipped line where `corr-opus-5.5-image-only` reads it differently only in punctuation or case. It routes 409 of the 8,053 lines the trio skips on the corrected pages, 9 of them typed: 1 the trio has wrong (`p543.047`), 8 it has right. Lines typed after 2026-12-02 test it.

## The trio's wrong lines

Every typed line at least one trio member gets wrong; *skipped* marks the ones all three agree on (the residual).

- `p457.006` (agree): typed `Եւ առաւօտու օրհնութիւն. դկ. Խոր-`; gemini-4-v4 `Եւ առաւօտու օրհնութիւն. գկ. Խոր-`; opus-5.5-v4-all `Եւ առաւօտու օրհնութիւն. դկ. Խոր-`; gpt-6.2-v4 `Եւ առաւօտու օրհնութիւն. գկ. Խոր-`
- `p467.061` (disagree): typed `Երկրորդ կիւրակէ մեծի պահոց. ահ.`; gemini-4-v4 `Երկրորդ կիւրակէ մեծի պահոց. ահ.`; opus-5.5-v4-all `Երկրորդ կիւրակէ մեծի պահոց. ահ.`; gpt-6.2-v4 `Երկրորդ կիրակէ մեծի պահոց. ահ.`
- `p478.063` (agree): typed `սանել զնան. փոխ, Երանի որ խորհի։`; gemini-4-v4 `սանել զնան. փոխ, Երանի որ խորհի։`; opus-5.5-v4-all `սանել զնան. փոխ, Երանի որ խորհի։`; gpt-6.2-v4 `սանել զնա. փոխ, Երանի որ խորհի։`
- `p489.078` (disagree): typed `Երեքշաբաթ ահ. աձ Երգեսցուք։ Հարց`; gemini-4-v4 `Երեքշաբաթ ահ. աձ Երգեսցուք։ Հարց`; opus-5.5-v4-all `Երեքշաբաթ ահ. աձ Երգեսցուք։ Հարց`; gpt-6.2-v4 `Երեքշաբաթ. ահ. աձ. Երգեսցուք։ Հարց`
- `p499.006` (disagree): typed `դկ. Որ զամենազօր։ Առաւօտու աւետա-`; gemini-4-v4 `դկ. Որ զամենազօր։ Առաւօտու աւետա-`; opus-5.5-v4-all `դկ. Որ զամենազոր։ Առաւօտու աւետա-`; gpt-6.2-v4 `դկ. Որ զամենազօր։ Առաւօտու աւետա-`
- `p505.015` (agree): typed `իւր սարօքն։ Ալէ. սաղ. Առաքես զոգի`; gemini-4-v4 `իւր սարօքն։ Ալէ. սաղ. Առաքես զհոգի`; opus-5.5-v4-all `իւր սարօքն։ Ալէ. սաղ. Առաքես զոգի`; gpt-6.2-v4 `իւր սարօքն։ Ալէ. սաղ. Առաքես զոգի`
- `p519.032` (disagree): typed `վ. 14. ձեօք հանդերձ։ Ալէ. Կացցէ դըշ-`; gemini-4-v4 `վ. 14. ձեօք հանդերձ։ Ալէ. Կացցէ դըշ-`; opus-5.5-v4-all `վ. 14. ձեօք հանդերձ։ Ալէ Կացցէ դըշ-`; gpt-6.2-v4 `վ. 14. ձեօք հանդերձ։ Ալէ. Կացցէ դըշ-`
- `p523.034` (disagree): typed `Աւետարան Յովհ. ԺԱ. 1. Եւ էր ոմն`; gemini-4-v4 `Աւետարան Յովհ. ԺԱ. 1. Եւ էր ոմն`; opus-5.5-v4-all `Աւետարան Յովհ. ԺԱ. 1. Եւ էր ոմն`; gpt-6.2-v4 `Աւետարան Յովհ. ժԱ. 1. Եւ էր ոմն`
- `p543.047` (agree) **skipped**: typed `և միջոցդ իբրու անշարժք, սակայն ոմանք տօնք շար-`; gemini-4-v4 `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-`; opus-5.5-v4-all `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-`; gpt-6.2-v4 `և միջոցդ իբրու անշարժք. սակայն ոմանք տօնք շար-`
- `p593.055` (disagree) **skipped**: typed `Իսկ յայլ տարիսն որպէս եդեալքդ են`; gemini-4-v4 `Իսկ յայլ տարիսն որպէս եդեալդ են`; opus-5.5-v4-all `Իսկ յայլ տարիսն որպէս եդեալդ են`; gpt-6.2-v4 `Իսկ յայլ տարիսն որպէս եդեալդ են`
- `p617.002` (agree): typed `րեկենդան Ծննդեան պահոցն։ Ե-`; gemini-4-v4 `րեկենդան Ծննդեան պահոցն։ Եւ`; opus-5.5-v4-all `րեկենդան Ծննդեան պահոցն։ Ե-`; gpt-6.2-v4 `րեկենդան Ծննդեան պահոցն։ Ե-`
- `p632.057` (agree): typed `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`; gemini-4-v4 `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`; opus-5.5-v4-all `Պարսամայ, եւ Ոնոփրիոսի ճըդ-`; gpt-6.2-v4 `Պարսամայ, եւ Ոնոփրիոսի ճըգ-`
- `p638.027` (agree): typed `աձ. Ըզքեզ արդար եւ ուղիղ դա-`; gemini-4-v4 `աձ. Ըզքեզ արդար եւ ուղիղ դա-`; opus-5.5-v4-all `այ. Ըզքեզ արդար եւ ուղիղ դա-`; gpt-6.2-v4 `այ. Ըզքեզ արդար եւ ուղիղ դա-`
