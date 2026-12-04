"""Create deterministic synthetic inputs with fictional constituents."""
from datetime import date, timedelta
from math import exp
from pathlib import Path
from random import Random
import sys

from index_engine import write_csv

root = Path(sys.argv[1] if len(sys.argv) > 1 else "demo")
root.mkdir(parents=True, exist_ok=True)
rng = Random(73)
names = {f"DEMO{i:02}": ("Compute", "Infrastructure", "Applications")[i % 3]
         for i in range(1, 19)}
closes = {ticker: 100.0 for ticker in (*names, "SPY", "QQQ")}
prices, signals = [], []
day = date(2023, 1, 2)
while day <= date(2025, 12, 31):
    if day.day == 2:
        for i, (ticker, segment) in enumerate(names.items()):
            signals.append(dict(available_date=str(day), ticker=ticker, segment=segment,
                                exposure=round(.4 + .55 * rng.random(), 3),
                                attention=round(rng.random(), 3),
                                acceleration=round(rng.random(), 3)))
    if day.weekday() < 5:
        market = rng.gauss(.00035, .009)
        tech = rng.gauss(.00015, .005)
        for ticker in closes:
            move = market
            if ticker != "SPY":
                move += tech
            if ticker in names:
                move += rng.gauss(0, .014)
            closes[ticker] *= exp(move)
            prices.append(dict(date=str(day), ticker=ticker,
                               adjusted_close=round(closes[ticker], 5),
                               close=round(closes[ticker], 5),
                               volume=rng.randint(250_000, 2_000_000)))
    day += timedelta(days=1)

write_csv(root / "prices.csv", prices, list(prices[0]))
write_csv(root / "signals.csv", signals, list(signals[0]))
