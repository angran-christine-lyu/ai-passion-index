# AI Passion Index

A rules-based US-listed equity basket ranked by **AI disclosure intensity** in SEC filings. The project takes annual filings and daily prices through signal scoring, monthly portfolio construction, transaction-cost simulation, and an interactive dashboard.

[Dashboard file](docs/index.html) · [Latest targets](docs/targets.csv) · [Holdings history](docs/holdings_history.csv) · [Filing audit](docs/filing_audit.csv)

**View the interactive dashboard** by downloading `docs/index.html` and opening it in a browser. The file includes its own data and charts.

![Historical index levels against SPY and QQQ, and the November 2026 portfolio weights](docs/readme-overview.png)

## Research snapshot

| Data | Coverage |
| --- | ---: |
| Daily price history | Jan 2011–Nov 2026 |
| Daily price records | 195,709 |
| Securities | 54 equities + SPY and QQQ |
| Annual SEC filings | 719 |
| First equity allocation | Sep 1, 2017 |
| Latest target basket | 8 stocks as of Nov 30, 2026 |

| Full replay | Annualized Sharpe | Maximum drawdown |
| --- | ---: | ---: |
| AI Passion Index, net | 0.59 | −41.8% |
| SPY | 0.83 | −33.7% |
| QQQ | 0.88 | −35.1% |

The strategy held zero-return cash before its first equity allocation because too few stocks met the eligibility rules. The full-replay comparison includes that cash period and uses zero as the Sharpe reference rate. The historical universe is a present-day watchlist, so the results carry look-ahead in universe selection and survivorship bias. There is no independent holdout.

## How it works

```mermaid
flowchart LR
    A["SEC annual filings"] --> B["Dated AI scores"]
    C["Daily prices and volume"] --> D["Month-end selection"]
    B --> D
    D --> E["Next-close simulation and exports"]
```

The public replay ranks eligible stocks on **55% commercial AI exposure, 25% AI mention intensity, and 20% change in intensity**. It uses the latest available filing strictly before the reference close, a 460-day signal age limit, a 0.18 minimum exposure score, and a $20 million trailing 20-session average dollar-volume floor. It selects up to eight stocks and weights them by score, with an 18% cap per name. The simulation rebalances at the next session’s close and deducts 10 bps per dollar traded by default.

## Reproduce the public-data replay

Requires Python 3.10+ and network access to SEC EDGAR and Yahoo Finance.

```sh
python -m pip install -r requirements-public.txt
export SEC_USER_AGENT='Your research project your-email@example.com'
python public_data.py --start 2011-01-01 --end 2026-11-30 --output inputs/public
python index_engine.py --input inputs/public --output docs --month-end 2026-11-30 --annual-filings --data-label 'Real data · SEC EDGAR + Yahoo Finance'
```

Open the generated `docs/index.html` in a browser. The raw source cache sits under `inputs/public`.

## Data and methodology notes

- **Prices.** Yahoo Finance daily close, adjusted close and reported volume. Adjusted close feeds return calculations. Close times reported volume is a liquidity proxy. The annual-filings replay disables the $5 nominal floor because the source close is split-adjusted. SPY's dates define the session calendar and QQQ must have the same coverage. [Yahoo adjusted-close documentation](https://help.yahoo.com/kb/SLN28256.html)
- **Text.** SEC EDGAR annual 10-K, 20-F and 40-F filings. The pipeline caches source responses and records the accession, filing date, URL, word count and mention counts. It uses the SEC filing date with a conservative strict-before-reference rule. [SEC fair-access documentation](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)
- **Signals.** Counts per 10,000 words. Exposure = `1 − exp(−business_mentions_density/3)`, where business mentions are AI phrases within 140 characters of a commercial keyword. Attention = `1 − exp(−ai_mentions_density/5)`. Acceleration = `0.5 + 0.5 × delta/(3 + abs(delta))`, where delta is the change in mention density since the last observed filing. The first filing uses neutral acceleration. Annual snapshots expire after 460 calendar days, with a minimum exposure score of 0.18. These scores proxy disclosure intensity and commercial context. They do not measure AI revenue or contemporaneous news attention.
- **Investability.** The watchlist is selected today and includes compute, infrastructure and application businesses, including US-listed foreign issuers. Each security must have a dated filing and a 20-session liquidity history. If the 18% cap cannot be met, the model holds cash at zero return. The dashboard reports the first date of equity exposure. Everpure is fetched under its current symbol P, whose history covers its previous PSTG ticker. [Issuer notice](https://www.everpuredata.com/company/newsroom/press-releases/everpure-to-change-ticker-symbol.html)
- **Interpretation.** This is a historical replay of a present-day watchlist with dated signals. The watchlist embeds survivorship and hindsight bias, and threshold selection has no independent holdout. Missing provider records are recorded in `download_errors.csv`, and missing held-name marks halt the backtest. The raw provider data stays out of Git. The replay can be reproduced by running the two commands above.

## Offline smoke test

Requires Python 3.10+ and a modern browser. It has no external Python dependencies.

```sh
python demo_data.py
python index_engine.py --input demo --output outputs/demo --month-end 2025-12-31 --data-label "Synthetic demo · fictional holdings"
```

Open `outputs/demo/index.html` to inspect the synthetic run.
