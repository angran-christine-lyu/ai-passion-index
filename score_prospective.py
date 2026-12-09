"""Score locked prospective SEC events using the frozen peer methodology."""
import argparse
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
import json
from math import isfinite
from pathlib import Path
import sqlite3
from statistics import mean

import exchange_calendars

from evaluate_events import evaluate
from index_engine import read_csv
from prospective_events import instant, new_york_day

HORIZONS = (21, 63)


def score(event, prices, groups, calendar):
    dates = [d.date().isoformat() for d in calendar.sessions]
    i = bisect_right(dates, event["public_date"])
    if i + max(HORIZONS) >= len(dates):
        raise ValueError("Extend the exchange calendar to cover both exits")
    if instant(event["locked_at"]) >= calendar.session_close(dates[i]):
        raise ValueError(f"Late decision in ledger: {event['event_id']}")
    prior = [d for d in dates[:i] if d < event["public_date"]][-127:]
    earliest = prior[0] if len(prior) == 127 else dates[0]
    qqq = prices.get("QQQ", {})
    last = max(qqq, default="")
    evaluation = {}
    if len(prior) == 127 and all(d in qqq for d in prior) and dates[i] in qqq:
        # Preserve session offsets, even when a price row is missing.
        complete_exits = [h for h in HORIZONS if dates[i + h] in qqq]
        if complete_exits:
            through = i + max(complete_exits)
            evaluation = {r["horizon"]: r for r in
                          evaluate(event, prices, groups, dates[:through + 1], "prospective")}
    for horizon in HORIZONS:
        exit_date = dates[i + horizon]
        row = dict(event_id=event["event_id"], ticker=event["ticker"], horizon=horizon,
                   execution_date=dates[i], exit_date=exit_date, lookback_start=earliest,
                   status="missing_price_or_match", net_active_cost_stress=None)
        if exit_date in qqq and evaluation.get(horizon, {}).get("status") == "complete":
            row.update(evaluation[horizon])
        elif dates[i] > last:
            row["status"] = "pending_entry"
        elif exit_date > last:
            row["status"] = "pending_exit"
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        events = [dict(r) for r in db.execute("""
            SELECT f.accession AS event_id, f.ticker, f.public_date,
                   d.locked_at, d.counterparty, 'binding_ai_purchase' AS event_type
            FROM filings f JOIN decisions d USING(accession)
            WHERE d.disposition='qualifies' AND f.scan_source='live'
            ORDER BY f.accepted, f.accession
        """)]
    if any(new_york_day(instant(r["locked_at"])) != r["public_date"] for r in events):
        raise ValueError("Registry contains an out-of-window lock")
    prices = defaultdict(dict)
    groups = {}
    if events:
        groups = {r["ticker"]: r["segment"] for r in read_csv(args.input / "signals.csv")}
        seen = set()
        for row in read_csv(args.input / "prices.csv"):
            key = row["ticker"], row["date"]
            if key in seen:
                raise ValueError(f"Duplicate price: {key}")
            seen.add(key)
            values = tuple(float(row[k]) for k in ("adjusted_close", "close", "volume"))
            if all(isfinite(v) and v > 0 for v in values):
                prices[key[0]][key[1]] = values
    calendar = exchange_calendars.get_calendar("XNYS")
    rows = [row for event in events for row in score(event, prices, groups, calendar)]
    summaries = []
    for horizon in HORIZONS:
        complete = [r for r in rows if r["horizon"] == horizon and r["status"] == "complete"]
        by_issuer = defaultdict(list)
        for row in complete:
            by_issuer[row["ticker"]].append(row["net_active_cost_stress"])
        summaries.append(dict(horizon=horizon, complete=len(complete), issuers=len(by_issuer),
                              issuer_equal_mean=mean(map(mean, by_issuer.values())) if by_issuer else None,
                              leave_one_issuer_out={
                                  issuer: mean(r["net_active_cost_stress"] for r in complete
                                               if r["ticker"] != issuer)
                                  for issuer in sorted(by_issuer) if len(by_issuer) > 1
                              }))
    print(json.dumps(dict(events=rows, summary=summaries), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
