# Prospective AI purchase commitment registry

The forward sample starts December 10, 2026, New York time. It uses the same eight issuers and original SEC 8-K filings with Item 1.01 or 2.02. Scan all eight issuers before deciding which filings qualify. Review the SEC document and relevant public announcements before recording the decision. Each accession has one final decision. Filings with no decision stay visible as unreviewed.

```sh
export SEC_USER_AGENT='AI Passion Index Research research-contact@example.com'
python prospective_events.py --db forward.sqlite scan
python prospective_events.py --db forward.sqlite report > forward.json
```

Replace the example contact with a real email. Each live scan downloads fresh SEC submissions metadata and writes only after the full universe responds. For historical smoke tests, `scan --snapshots PATH` reads SEC submissions JSON from disk. Snapshot rows require confirmation by a live scan before a decision can be locked.

A filing qualifies only when the reviewer can verify a named buyer, an enforceable minimum purchase or capacity, and first public disclosure on the SEC filing's New York date. Record dilution, warrants, conditions and financing in the rationale. Earnings, repeats, non-binding plans and unresolved cases stay in the registry with a disposition and reason. The program checks the presence and timing of evidence fields. The reviewer verifies the evidence itself.

```sh
python prospective_events.py --db forward.sqlite lock ACCESSION qualifies \
  --rationale 'Why this is new and binding; record relevant terms' \
  --quote 'Exact short excerpt' --counterparty BUYER --minimum 'Binding minimum' \
  --first-public-at 'ISO-8601 timestamp with UTC offset' \
  --first-public-source 'https://issuer.example/disclosure'
```

The lock deadline is midnight New York time on the SEC acceptance date. This conservative cutoff guarantees the label precedes next-session entry, including holidays and shortened market sessions, while excluding valid late-reviewed disclosures. Late arrivals can be logged as unclear with the timing reason. Lock timestamps come from the execution clock. Keep dated exports in a trusted, timestamped repository if independent evidence of when labels were frozen is needed.

Use the next trading session close as the simulated entry, 21 sessions as the primary horizon, 63 as secondary and the prior same-segment peer methodology with 20 bps deducted from the event leg. The registry runs independently of returns. The prices and scoring step should consume only locked qualifying rows, leave open horizons pending and check issuer concentration before any portfolio test.
