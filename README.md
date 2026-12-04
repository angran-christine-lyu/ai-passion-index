# AI Passion Index

An end-of-day research prototype for a rules-based US equity index. It converts AI business exposure, AI-specific attention and changes in attention into a monthly target basket. The dashboard builds from a public-data replay or a deterministic synthetic fixture with fictional securities and simulated benchmark prices.

## 1. Run the synthetic smoke test

Requires Python 3.10+ and a modern browser. It has no external Python dependencies.

```sh
python demo_data.py
python index_engine.py --input demo --output outputs/demo --month-end 2025-12-31 --data-label "Synthetic demo · fictional holdings"
```

Open `outputs/demo/index.html` locally. The dashboard is self-contained and supports chart windows, benchmark toggles, segment filtering and full-basket CSV export. On GitHub Pages, select the main branch and the `/docs` folder as the publishing source when the repository's visibility and plan support Pages.

## 2. Build point-in-time inputs

| File | Required columns | Research data contract |
| --- | --- | --- |
| prices.csv | date,ticker,adjusted_close,close,volume | One USD row per ticker and exchange session. Supply SPY and QQQ on every session. Adjusted close represents total-return pricing. Use unadjusted close and raw share volume for liquidity. Include the full exchange calendar in the coverage period and provide held-name marks through exits or corporate actions. |
| signals.csv | available_date,ticker,segment,exposure,attention,acceleration | One snapshot per ticker per availability date. The date is when all three component values were available in New York time. Signal values must be in [0, 1]. Segment classifies a company by its primary AI exposure. |

Use a historically eligible US common-stock universe with delisted names, stable identifiers mapped to tickers, and proper treatment of corporate actions. The engine assumes these eligibility and identifier checks happened upstream. Use distinct series keys when historical ticker reuse would collide. The synthetic generator uses weekdays as simulated sessions.

A reproducible starting design for the signal input:

1. **Exposure.** Score filing or earnings evidence by stage, from no identified AI business to material AI revenue or contracts. Freeze the rubric before evaluating returns. Store citation, publication timestamp and the segment (compute, infrastructure or applications) used for every snapshot. SEC EDGAR submissions can provide filing dates and document references. [SEC API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
2. **Attention.** Use the trailing 20-session share of a company's deduplicated coverage linked to verified AI products, revenue or capex. Cross-sectionally percentile-rank it using only the contemporaneous eligible universe. Treat no coverage as unavailable.
3. **Acceleration.** Subtract the preceding 20-session AI coverage share from the current 20-session share. Percentile-rank the change using the same point-in-time universe.
4. **Availability.** Export a snapshot only after all source data and transformations are available. Retain the raw evidence and source versions upstream. This repository consumes scored snapshots. It has no bundled news-feed downloader or text classifier.

## 3. Select and weight the basket

At each month-end close, use the latest snapshot strictly earlier than the reference date and at most 100 calendar days old. Apply exposure ≥ 0.35, close ≥ $5, and trailing 20-session average dollar volume ≥ $20 million. Reject incomplete lookback histories. Rank on **55% exposure + 25% attention + 20% acceleration** and select up to eight names. Break ties by ticker. Allocate proportional to score, cap each name at 18%, and redistribute the excess proportionally. Stop when eligible names are too few to meet the cap. Weights drift between rebalances. Segment weight is reported for monitoring.

Pass a verified final exchange month-end via `--month-end`. The engine infers earlier reference sessions from the last input date in each completed month. Missing exchange sessions in the input can change this inference.

## 4. Evaluate and export

A portfolio selected at the reference close enters at the next supplied session's close. New weights earn returns from that close onward. Gross NAV uses zero explicit costs. Net NAV deducts 10 bps by default on each dollar bought or sold, including initial entry. The traded-notional ratio sums absolute weight changes versus drifted pre-trade weights. Benchmark NAVs start at 100 on the initial execution close. Sharpe uses daily excess returns against zero, annualizes by √252 and excludes the entry-only cost observation. Total return and drawdown include launch costs.

| Output | Use |
| --- | --- |
| `targets.csv` | Proposed next-close weights, score inputs, signal dates and liquidity |
| `holdings_history.csv` | Every historical monthly target, including cash periods, scores and source filings |
| `rebalances.csv` | Historical reference and execution dates, traded notional and constituent counts |
| `series.csv` | Gross and net portfolio and benchmark levels |
| `research.json` | Structured snapshot with metrics and source label |
| `index.html` | Offline dashboard |

To evaluate a real dataset, freeze the methodology, compare a held-out walk-forward period against SPY, QQQ and an eligible-universe equal-weight baseline, and test exposure-only versus full scores. Compare cost scenarios and use historical ADV to test capacity at the intended AUM. Confirm signal dates, execution calendar, delisting treatment and portfolio reconciliation before paper trading. The CSV exports target weights. Order sizing, live market-data refresh, cash, broker integration, tax and market-impact models remain outside this prototype.

```sh
python index_engine.py --input inputs --output outputs --month-end YYYY-MM-DD --data-label "Provider and dataset as-of" --cost-bps 20
```

## Public-data replay

```sh
python -m pip install -r requirements-public.txt
export SEC_USER_AGENT='Your research project your-email@example.com'
python public_data.py --start 2011-01-01 --end 2026-11-30 --output inputs/public
python index_engine.py --input inputs/public --output docs --month-end 2026-11-30 --annual-filings --data-label 'Real data · SEC EDGAR + Yahoo Finance'
```

- **Prices.** Yahoo Finance daily close, adjusted close and reported volume. Adjusted close feeds return calculations. Close times reported volume is a liquidity proxy. The annual-filings replay disables the $5 nominal floor because the source close is split-adjusted. SPY's dates define the session calendar and QQQ must have the same coverage. [Yahoo adjusted-close documentation](https://help.yahoo.com/kb/SLN28256.html)
- **Text.** SEC EDGAR annual 10-K, 20-F and 40-F filings. The pipeline caches source responses and records the accession, filing date, URL, word count and mention counts. It uses the SEC filing date with a conservative strict-before-reference rule. [SEC fair-access documentation](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)
- **Signals.** Counts per 10,000 words. Exposure = `1 − exp(−business_mentions_density/3)`, where business mentions are AI phrases within 140 characters of a commercial keyword. Attention = `1 − exp(−ai_mentions_density/5)`. Acceleration = `0.5 + 0.5 × delta/(3 + abs(delta))`, where delta is the change in mention density since the last observed filing. The first filing uses neutral acceleration. Annual snapshots expire after 460 calendar days, with a minimum exposure score of 0.18. These scores proxy disclosure intensity and commercial context. They do not measure AI revenue or contemporaneous news attention.
- **Investability.** The watchlist is selected today and includes compute, infrastructure and application businesses, including US-listed foreign issuers. Each security must have a dated filing and a 20-session liquidity history. If the 18% cap cannot be met, the model holds cash at zero return. The dashboard reports the first date of equity exposure. Everpure is fetched under its current symbol P, whose history covers its previous PSTG ticker. [Issuer notice](https://www.everpuredata.com/company/newsroom/press-releases/everpure-to-change-ticker-symbol.html)
- **Interpretation.** This is a historical replay of a present-day watchlist with dated signals. The watchlist embeds survivorship and hindsight bias, and threshold selection has no independent holdout. Missing provider records are recorded in `download_errors.csv`, and missing held-name marks halt the backtest. The raw provider data stays out of Git. The replay can be reproduced by running the two commands above.
