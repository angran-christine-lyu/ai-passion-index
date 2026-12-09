"""Compare frozen filing labels with classifier and earnings-matched outcomes."""
import argparse
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from statistics import mean

from evaluate_events import evaluate
from index_engine import read_csv, write_csv

DIRECTION = dict(binding_order=1, live_deployment=1, ai_kpi=1, ai_backlog=1, adverse=-1)
COST = 0.002


def key(row):
    return row["ticker"], row["public_date"]


def is_earnings(row):
    return "2.02" in row["items"].split(",")


def average(values):
    return mean(values) if values else None


def save(path, rows):
    write_csv(path, rows, list(rows[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--cohort", type=Path, default=Path("docs/event-cohort"))
    parser.add_argument("--audit", type=Path, default=Path("docs/event-audit"))
    args = parser.parse_args()
    labels = read_csv(args.audit / "labels.csv")
    classifier = {r["accession"]: r for r in read_csv(args.cohort / "filings.csv")}
    if {r["accession"] for r in labels} != classifier.keys() or len(labels) != len(classifier):
        raise ValueError("Audit must cover each cohort filing exactly once")

    comparisons = []
    for row in labels:
        predicted = int(classifier[row["accession"]]["sign"])
        audited = DIRECTION.get(row["label"], 0)
        if predicted and audited:
            result = "direction_agreement" if predicted == audited else "wrong_direction"
        elif predicted:
            result = "unsupported_or_unclear_hit"
        else:
            result = "missed_evidence" if audited else "no_direction"
        comparisons.append(dict(accession=row["accession"], ticker=row["ticker"],
                                public_date=row["public_date"], label=row["label"],
                                audited_sign=audited, classifier_sign=predicted, result=result))
    save(args.audit / "classifier_comparison.csv", comparisons)

    prices = defaultdict(dict)
    for row in read_csv(args.input / "prices.csv"):
        prices[row["ticker"]][row["date"]] = tuple(
            float(row[field]) for field in ("adjusted_close", "close", "volume")
        )
    groups = {r["ticker"]: r["segment"] for r in read_csv(args.input / "signals.csv")}
    days = sorted(prices["QQQ"])
    earnings_keys = {key(r) for r in labels if is_earnings(r)}
    controls = defaultdict(list)
    treatments = {}
    for row in labels:
        ticker, day = key(row)
        if row["label"] == "generic" and is_earnings(row):
            controls[ticker].append(day)
        if row["label"] in DIRECTION:
            if key(row) in treatments:
                raise ValueError(f"Duplicate treated issuer-date {key(row)}")
            treatments[key(row)] = row

    def outcome(ticker, day):
        event = dict(event_id=f"{ticker}_{day}", public_date=day, ticker=ticker,
                     event_type="audited_filing", counterparty="")
        return {r["horizon"]: r for r in evaluate(event, prices, groups, days, "audit")}

    pairs = []
    for (ticker, day), row in sorted(treatments.items()):
        earnings = (ticker, day) in earnings_keys
        eligible = [old for old in controls[ticker]
                    if 0 < (date.fromisoformat(day) - date.fromisoformat(old)).days <= 370
                    and (ticker, old) not in treatments]
        control = max(eligible, default="") if earnings else ""
        event_returns = outcome(ticker, day)
        control_returns = outcome(ticker, control) if control else {}
        sign = DIRECTION[row["label"]]
        for horizon in (21, 63):
            event = event_returns.get(horizon, {})
            baseline = control_returns.get(horizon, {})
            event_active = event.get("beta_adjusted_active", "")
            control_active = baseline.get("beta_adjusted_active", "")
            event_net = sign * event_active - COST if event_active != "" else ""
            delta = event_net - sign * control_active if event_net != "" and control_active != "" else ""
            pairs.append(dict(ticker=ticker, public_date=day, label=row["label"], sign=sign,
                              earnings=int(earnings), horizon=horizon, control_date=control,
                              event_status=event.get("status", "unavailable"),
                              control_status=baseline.get("status", "unavailable" if control else "unmatched"),
                              event_peers=event.get("peers", ""), control_peers=baseline.get("peers", ""),
                              event_active=event_active, control_active=control_active,
                              event_net=event_net, matched_net=delta))
    save(args.audit / "earnings_pairs.csv", pairs)

    summaries, sensitivity = [], []
    for horizon in (21, 63):
        for sample, predicate, column in (
            ("earnings_matched", lambda r: r["earnings"], "matched_net"),
            ("earnings_all", lambda r: r["earnings"], "event_net"),
            ("standalone_orders", lambda r: not r["earnings"] and r["label"] == "binding_order", "event_net"),
        ):
            eligible = [r for r in pairs if r["horizon"] == horizon and predicate(r)]
            complete = [r for r in eligible if r[column] != ""]
            issuers = defaultdict(list)
            for r in complete:
                issuers[r["ticker"]].append(r[column])
            summaries.append(dict(sample=sample, horizon=horizon, eligible=len(eligible),
                                  complete=len(complete), issuers=len(issuers),
                                  unique_controls=len({(r["ticker"], r["control_date"]) for r in complete
                                                       if r["control_date"]}),
                                  mean=average([r[column] for r in complete]),
                                  issuer_equal_mean=average([mean(xs) for xs in issuers.values()])))
            for excluded in sorted(issuers):
                keep = [r[column] for r in complete if r["ticker"] != excluded]
                sensitivity.append(dict(sample=sample, horizon=horizon, excluded_issuer=excluded,
                                        complete=len(keep), mean=average(keep)))
    save(args.audit / "summary.csv", summaries)
    save(args.audit / "leave_one_issuer_out.csv", sensitivity)
    print(dict(Counter(r["result"] for r in comparisons)))


if __name__ == "__main__":
    main()
