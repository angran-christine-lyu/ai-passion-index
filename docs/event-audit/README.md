# What did the SEC event screen actually pick up?

We reviewed all 79 eligible 8-K filings from eight issuers, January 2025 through November 2026. [Frozen labels](labels.csv) record the accession, document, excerpt and rationale. Labels were committed before this round's return analysis. The cohort and aggregate results from the previous study were already known.

## Classifier audit

| Original screen | Audited direction agrees | Opposite direction | No confirmed commercial evidence | Total |
| --- | ---: | ---: | ---: | ---: |
| Directional | 17 | 2 | 21 | 40 |
| No direction | — | — | 35 | 39 |

Four of the 39 no-direction filings contained commercial evidence. The screen found evidence in 19 of 23 qualifying filings and agreed on direction in 17. For example, it classified NVIDIA's August 27, 2025 filing as positive, while the audit prioritized its explicit $4 billion reduction in H20 sales. [Accession-level comparison](classifier_comparison.csv).

## Returns after earnings matching

| Sample | 21-session net mean | 63-session net mean |
| --- | ---: | ---: |
| Earnings with same-issuer control | −11.83% (5 pairs) | +0.47% (5 pairs) |
| All audited earnings events vs risk-matched peers | −4.13% (21 events) | +5.06% (18 events) |
| Standalone binding purchase commitments vs peers | +10.72% (2 events) | +24.15% (2 events) |

The strict comparison only found three distinct control dates for five pairs. At 21 sessions, dropping Oracle moves the matched mean to +3.87%. At 63 sessions, weighting issuers equally moves it to −3.15%. Both standalone commitments are from AMD. These results do not establish an incremental trading edge. [Pairs](earnings_pairs.csv) · [Sensitivity](leave_one_issuer_out.csv).

## Prospective test

The narrow hypothesis is that a first-public, binding AI purchase commitment predicts positive 21-session signed peer-adjusted returns after costs. Start a dated forward log after December 9, 2026. Apply the same SEC universe and filing-item scope, log every eligible filing, and require a publicly verifiable first-disclosure timestamp, an identifiable counterparty and a binding minimum purchase or capacity commitment. Record equity warrants or contingent financing alongside the order. Log standalone earnings and prior announcements separately. Freeze each label before its execution close and retain no-signal and pending rows. Use 63 sessions as a secondary diagnostic.

The earnings version requires wider coverage of comparable dates and an earnings-surprise control. Reserve any new signal for paper research until results extend beyond one issuer and can plausibly absorb costs. For a portfolio test, compare a frozen 25% within-segment tilt against the same recent-filing equal-weight portfolio and report net active return, turnover and leave-one-issuer-out concentration. The archived sample remains exploratory.

## Reproduce

```sh
python evaluate_filing_audit.py --input inputs/public
```

See the [audit protocol](PROTOCOL.md) for timing and cost assumptions.

[Run the prospective purchase-commitment registry](PROSPECTIVE.md).
