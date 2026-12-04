"""Build a monthly, long-only AI equity index from point-in-time CSVs."""
import argparse
import csv
from datetime import date
from itertools import groupby
import json
from math import isclose, isfinite, sqrt
from pathlib import Path
from statistics import mean, stdev

BENCHMARKS = ("SPY", "QQQ")


def read_csv(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows, fields):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def number(value):
    result = float(value)
    if not isfinite(result):
        raise ValueError("All numeric inputs must be finite")
    return result


def allocate(selected, cap):
    if len(selected) * cap < 1 - 1e-12:
        raise ValueError("Too few eligible names for the single-name cap")
    weights = {}
    remaining = 1.0
    pool = {row["ticker"]: row["score"] for row in selected}
    while pool:
        total = sum(pool.values())
        proposed = {ticker: remaining * score / total for ticker, score in pool.items()}
        capped = [ticker for ticker, weight in proposed.items() if weight > cap + 1e-12]
        if not capped:
            weights.update(proposed)
            break
        for ticker in capped:
            weights[ticker] = cap
            remaining -= cap
            del pool[ticker]
    if not isclose(sum(weights.values()), 1.0):
        raise ValueError("Weights must sum to one")
    return weights


def run(prices, signals, through, size=8, cap=.18, min_adv=20_000_000, cost_bps=10,
        max_signal_age=100, min_exposure=.35, min_price=5, cash_fallback=False):
    if size < 1 or not 0 < cap <= 1 or min_adv < 0 or not 0 <= cost_bps < 5_000:
        raise ValueError("Invalid portfolio parameters")
    market = {}
    for row in prices:
        day = date.fromisoformat(row["date"])
        if day > through:
            continue
        ticker = row["ticker"]
        values = tuple(number(row[col]) for col in ("adjusted_close", "close", "volume"))
        book = market.setdefault(day, {})
        if ticker in book or min(values[:2]) <= 0 or values[2] < 0:
            raise ValueError(f"Invalid or duplicate market row for {day} {ticker}")
        book[ticker] = values

    scored = []
    seen = set()
    for row in signals:
        available = date.fromisoformat(row["available_date"])
        ticker = row["ticker"]
        components = [number(row[key]) for key in ("exposure", "attention", "acceleration")]
        key = (available, ticker)
        if key in seen or not all(0 <= value <= 1 for value in components):
            raise ValueError(f"Invalid or duplicate signal for {available} {ticker}")
        seen.add(key)
        scored.append((available, ticker, row["segment"], *components))
    scored.sort()

    days = sorted(market)
    if not days or days[-1] != through:
        raise ValueError("Provide the closing data for the requested last session")
    month_ends = {
        list(sessions)[-1]
        for _, sessions in groupby(days, key=lambda day: (day.year, day.month))
    }
    # The last month may be incomplete. The caller supplies the actual final
    # session when requesting a month-end target for the final input date.
    latest = {}
    signal_index = 0
    holdings = {}
    pending = None
    nav, gross = 100.0, 100.0
    series, rebalances, targets, holdings_history = [], [], [], []
    benchmark_base = {}
    previous = None
    for i, day in enumerate(days):
        book = market[day]
        if not all(ticker in book for ticker in BENCHMARKS):
            raise ValueError(f"Missing benchmark on {day}")
        if holdings:
            grown = {}
            for ticker, weight in holdings.items():
                if ticker not in book:
                    raise ValueError(f"Missing held-name mark on {day} for {ticker}")
                grown[ticker] = weight * book[ticker][0] / market[previous][ticker][0]
            move = sum(grown.values())
            nav *= move
            gross *= move
            holdings = {ticker: value / move for ticker, value in grown.items()}

        if pending is not None:
            reference, new_weights = pending
            missing = new_weights.keys() - book.keys()
            if missing:
                raise ValueError(f"Missing execution close on {day} for {sorted(missing)}")
            traded = sum(abs(new_weights.get(ticker, 0) - holdings.get(ticker, 0))
                         for ticker in new_weights.keys() | holdings.keys())
            nav *= 1 - traded * cost_bps / 10_000
            rebalances.append(dict(reference_date=str(reference), execution_date=str(day),
                                   traded_notional=traded, constituents=len(new_weights)))
            holdings = new_weights
            pending = None

        if rebalances:
            for ticker in BENCHMARKS:
                benchmark_base.setdefault(ticker, book[ticker][0])
            series.append(dict(date=str(day), net=nav, gross=gross,
                               **{ticker: 100 * book[ticker][0] / benchmark_base[ticker]
                                  for ticker in BENCHMARKS}))

        while signal_index < len(scored) and scored[signal_index][0] < day:
            signal = scored[signal_index]
            latest[signal[1]] = signal
            signal_index += 1

        if day in month_ends and i >= 19:
            candidates = []
            for available, ticker, segment, exposure, attention, acceleration in latest.values():
                if ticker in BENCHMARKS or exposure < min_exposure or (day - available).days > max_signal_age:
                    continue
                history = [market[session].get(ticker) for session in days[i-19:i+1]]
                if any(bar is None for bar in history) or book[ticker][1] < min_price:
                    continue
                adv = mean(bar[1] * bar[2] for bar in history)
                if adv < min_adv or exposure + attention <= 0:
                    continue
                score = .55 * exposure + .25 * attention + .20 * acceleration
                candidates.append(dict(ticker=ticker, segment=segment, score=score,
                                       exposure=exposure, attention=attention,
                                       acceleration=acceleration, adv20=round(adv),
                                       available_date=str(available)))
            selected = sorted(candidates, key=lambda row: (-row["score"], row["ticker"]))[:size]
            if cash_fallback and len(selected) * cap < 1 - 1e-12:
                weights = {}
                targets = [dict(reference_date=str(day), target_weight=1.0, ticker="CASH",
                                segment="Cash", score=0, exposure=0, attention=0,
                                acceleration=0, adv20=0, available_date="")]
            else:
                weights = allocate(selected, cap)
                targets = [dict(reference_date=str(day), target_weight=weights[row["ticker"]], **row)
                           for row in selected]
            holdings_history.extend(targets)
            pending = (day, weights)
        previous = day

    if len(series) < 3 or not targets:
        raise ValueError("Provide enough history for an executed rebalance and performance metrics")
    return {"series": series, "rebalances": rebalances, "targets": targets,
            "holdings_history": holdings_history, "cost_bps": cost_bps, "metrics": metrics(series)}


def metrics(series):
    result = {}
    for key in ("net", "gross", *BENCHMARKS):
        values = [100.0] + [row[key] for row in series]
        returns = [end / start - 1 for start, end in zip(values, values[1:])]
        # The first observation is launch close. Only entry costs occur there.
        annual = returns[1:]
        peak, drawdown = 100.0, 0.0
        for value in values:
            peak = max(peak, value)
            drawdown = min(drawdown, value / peak - 1)
        volatility = stdev(annual)
        result[key] = dict(total_return=values[-1] / 100 - 1, drawdown=drawdown,
                           vol=volatility * sqrt(252),
                           sharpe=mean(annual) / volatility * sqrt(252) if volatility else None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--month-end", type=date.fromisoformat, required=True,
                        help="Verified exchange month-end date with complete input coverage")
    parser.add_argument("--data-label", required=True)
    parser.add_argument("--cost-bps", type=float, default=10)
    parser.add_argument("--annual-filings", action="store_true",
                        help="Use a 460-day signal age, cash fallback and no nominal price floor")
    args = parser.parse_args()
    settings = dict(max_signal_age=460, min_exposure=.18, min_price=0,
                    cash_fallback=True) if args.annual_filings else {}
    result = run(read_csv(args.input / "prices.csv"), read_csv(args.input / "signals.csv"),
                 args.month_end, cost_bps=args.cost_bps, **settings)
    result["label"] = args.data_label
    result["first_equity_execution"] = next(
        (row["execution_date"] for row in result["rebalances"] if row["constituents"]), None)
    coverage = args.input / "coverage.json"
    if args.annual_filings and coverage.exists():
        result["coverage"] = json.loads(coverage.read_text())
    audit = args.input / "filing_audit.csv"
    if args.annual_filings and audit.exists():
        filings = {}
        for row in sorted(read_csv(audit), key=lambda row: row["form_accession"]):
            filings[row["ticker"], row["available_date"]] = row["filing_url"]
        for row in result["holdings_history"]:
            row["source_filing"] = filings.get((row["ticker"], row["available_date"]), "")
    args.output.mkdir(parents=True, exist_ok=True)
    for key in ("series", "rebalances", "targets"):
        write_csv(args.output / f"{key}.csv", result[key], list(result[key][0]))
    history = result.pop("holdings_history")
    write_csv(args.output / "holdings_history.csv", history, list(history[0]))
    payload = json.dumps(result, allow_nan=False)
    (args.output / "research.json").write_text(payload)
    template = Path(__file__).with_name("dashboard.html").read_text()
    (args.output / "index.html").write_text(template.replace("$payload", payload.replace("<", "\\u003c")))


if __name__ == "__main__":
    main()
