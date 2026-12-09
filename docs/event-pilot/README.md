# AI commercial event pilot

## What changed

The new signal records dated commercial news instead of annual-filing mention density. This pilot uses seven identifiable announcements from five issuers in the existing watchlist. The event ledger distinguishes named agreements, launch or commercial deployment, and reported AI monetization. A capacity agreement, annual run rate, and realized revenue are different measures and are not pooled as dollar amounts. The sample is handpicked retrospectively to exercise the pipeline and cannot establish incremental returns.

## Clock and benchmark

Use the source publication date and enter at the first trading session close strictly after that date. Estimate beta to QQQ, 126-session momentum, and trailing 20-session dollar ADV using market data strictly before the public date. Match three names in the same broad AI segment by standardized feature distance. Exclude a known listed counterparty identified in the event ledger. Peer identities are frozen at entry. Compute issuer minus equal-weight peer buy-and-hold returns plus a linear adjustment for the beta mismatch to QQQ. Deduct a flat 20 bps round-trip stress from the event leg only. This is a diagnostic of event timing and cannot be interpreted as a capital-constrained monthly portfolio result.

Incomplete 21- or 63-session exits remain in the output as pending or missing. Research prices stop November 30, 2026. Earlier same-issuer reference dates at 84, 126 and 168 sessions back provide descriptive negative-time controls. They can overlap each other, can coincide with other news, and are not independent controls. Some disclosures coincide with earnings. The peer residual cannot separate the AI headline from simultaneous earnings or other issuer information.

## Results

| Sample | Complete events | Issuers | Average net adjusted return | Median | Positive |
| --- | ---: | ---: | ---: | ---: | ---: |
| 21 sessions | 6 | 5 | +5.34% | +4.70% | 4/6 |
| 63 sessions | 5 | 4 | +11.57% | +11.51% | 3/5 |

The earlier same-issuer dates average −7.39% and −15.45% respectively. The gap is exploratory given the selected events and nearby windows. At 63 sessions, the AMD–Meta disclosure has a +54.44% adjusted return. Excluding **all AMD events** reduces the average to +3.18%, with only three events remaining. Excluding all AMD events at 21 sessions leaves +2.65%. Full sample issuer-equal averages are +4.26% and +8.43%. These sensitivity checks show concentration and do not support a statistical significance claim.

The results support further study of this signal family. The next validation should freeze source coverage and event definitions before loading returns, build a complete dated stream including weak, negative, and duplicate outcomes, and use an independently specified point-in-time stock universe. Use issuer and calendar clustering for inference once coverage supports it. Compare the resulting net portfolio with the recent-filing control on untouched data and with realized simulated execution costs before a promotion decision.

```sh
python evaluate_events.py --input inputs/public --events docs/event-pilot/events.csv --output docs/event-pilot
```

[Event sources](events.csv) · [Event and peer returns](event_returns.csv) · [Summary](summary.csv) · [Leave-one-issuer-out](leave_one_issuer_out.csv)
