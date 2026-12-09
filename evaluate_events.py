"""Replay dated AI events with next-close execution and matched peer returns."""
import argparse
from bisect import bisect_right
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean, median

import numpy as np

from index_engine import read_csv, write_csv


def characteristics(bars, dates, benchmark):
    if any(d not in bars for d in dates):
        return None
    sample = [bars[d] for d in dates]
    values = np.array([r[0] for r in sample])
    ret = values[1:] / values[:-1] - 1
    beta = np.cov(ret, benchmark)[0, 1] / np.var(benchmark, ddof=1)
    adv = mean(row[1] * row[2] for row in sample[-20:])
    return np.array([beta, values[-1] / values[0] - 1, np.log(adv)])


def evaluate(event, prices, groups, dates, window):
    announcement = event["public_date"]
    ticker = event["ticker"]
    i = bisect_right(dates, announcement)
    if i >= len(dates) or i < 128:
        return []
    # Exclude disclosure day from peer construction, including after-hours releases.
    prior = [d for d in dates[:i] if d < announcement][-127:]
    if len(prior) != 127:
        return []
    q = np.array([prices["QQQ"][d][0] for d in prior])
    benchmark = q[1:] / q[:-1] - 1
    candidates = {}
    excluded = {event["counterparty"]}
    for peer, segment in sorted(groups.items()):
        if segment != groups[ticker] or peer in excluded:
            continue
        features = characteristics(prices.get(peer, {}), prior, benchmark)
        if features is not None and dates[i] in prices[peer]:
            candidates[peer] = features
    if ticker not in candidates or len(candidates) < 4:
        return []
    features = candidates.pop(ticker)
    scales = np.maximum(np.std([features, *candidates.values()], axis=0), 1e-8)
    distances = {name: float(np.linalg.norm((row - features) / scales))
                 for name, row in candidates.items()}
    peers = sorted(distances, key=lambda name: (distances[name], name))[:3]
    beta_gap = float(features[0] - mean(candidates[p][0] for p in peers))
    results = []
    for horizon in (21, 63):
        row = dict(event_id=event["event_id"], kind=window, public_date=announcement,
                   ticker=ticker, event_type=event["event_type"], execution_date=dates[i],
                   horizon=horizon, peers="|".join(peers), peer_mean_distance=mean(distances[p] for p in peers),
                   beta_gap=beta_gap)
        if i + horizon >= len(dates) or any(dates[i+horizon] not in prices[t]
                                            for t in [ticker, "QQQ", *peers]):
            results.append(dict(row, exit_date="", status="pending_or_missing_exit", issuer_return="",
                                peer_return="", qqq_return="", beta_adjusted_active="", net_active_cost_stress=""))
            continue
        entry, end = dates[i], dates[i+horizon]
        def period_return(name):
            return prices[name][end][0] / prices[name][entry][0] - 1
        issuer = period_return(ticker)
        peer_return = mean(period_return(p) for p in peers)
        market = period_return("QQQ")
        active = issuer - peer_return - beta_gap * market
        # Conservative 10 bps per side charged to the event leg alone.
        results.append(dict(row, exit_date=end, status="complete", issuer_return=issuer,
                            peer_return=peer_return, qqq_return=market, beta_adjusted_active=active,
                            net_active_cost_stress=active - .002))
    return results


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input", type=Path, required=True)
    cli.add_argument("--events", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    prices = defaultdict(dict)
    for row in read_csv(a.input / "prices.csv"):
        key = row["date"]
        bars = prices[row["ticker"]]
        if key in bars:
            raise ValueError(f"Duplicate price for {row['ticker']} {key}")
        bars[key] = tuple(float(row[k]) for k in ("adjusted_close", "close", "volume"))
    groups = {r["ticker"]: r["segment"] for r in read_csv(a.input / "signals.csv")}
    days = sorted(prices["QQQ"])
    events = read_csv(a.events)
    keys = set()
    results = []
    for row in events:
        date.fromisoformat(row["public_date"])
        key = row["ticker"], row["public_date"]
        if key in keys or not row["source"].startswith("https://"):
            raise ValueError(f"Duplicate or unsourced event {key}")
        keys.add(key)
        actual = evaluate(row, prices, groups, days, "event")
        if not actual:
            raise ValueError(f"No eligible event comparison for {key}")
        results.extend(actual)
        start = bisect_right(days, row["public_date"])
        # Negative time controls for the same issuer, fixed by horizon spacing.
        for lag in (84, 126, 168):
            if start > lag:
                placebo = dict(row, public_date=days[start-lag-1])
                results.extend(evaluate(placebo, prices, groups, days, f"prior_{lag}"))
    summaries, concentration = [], []
    for kind in ("event", "prior"):
        for horizon in (21, 63):
            complete = [r for r in results if r["kind"].startswith(kind) and r["horizon"] == horizon
                        and r["status"] == "complete"]
            values = [r["net_active_cost_stress"] for r in complete]
            by_issuer = defaultdict(list)
            for r in complete:
                by_issuer[r["ticker"]].append(r["net_active_cost_stress"])
            if kind == "event":
                for excluded in sorted(by_issuer):
                    remaining = [r["net_active_cost_stress"] for r in complete if r["ticker"] != excluded]
                    concentration.append(dict(horizon=horizon, excluded_issuer=excluded,
                                              observations=len(remaining),
                                              mean=mean(remaining) if remaining else None))
            summaries.append(dict(kind=kind, horizon=horizon, observations=len(values),
                                  issuers=len(by_issuer), mean=mean(values) if values else None,
                                  median=median(values) if values else None,
                                  issuer_equal_mean=mean(mean(x) for x in by_issuer.values()) if values else None,
                                  hit_rate=mean(v > 0 for v in values) if values else None))
    a.output.mkdir(parents=True, exist_ok=True)
    write_csv(a.output / "event_returns.csv", results, list(results[0]))
    write_csv(a.output / "summary.csv", summaries, list(summaries[0]))
    if concentration:
        write_csv(a.output / "leave_one_issuer_out.csv", concentration, list(concentration[0]))


if __name__ == "__main__":
    main()
