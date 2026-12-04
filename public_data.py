"""Download public daily prices and build dated AI signals from EDGAR 10-Ks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from functools import partial
import json
from math import exp
import os
from pathlib import Path
import re
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from lxml import etree, html

from index_engine import BENCHMARKS, write_csv

GROUPS = {
    "Compute": "NVDA AMD INTC AVGO QCOM TXN MU ADI AMAT LRCX KLAC MRVL ON MPWR TER MCHP NXPI ARM",
    "Infrastructure": "MSFT AMZN GOOGL META ORCL IBM HPE DELL ANET CSCO VRT SMCI EQIX DLR AKAM NTAP P WDC",
    "Applications": "CRM NOW ADBE INTU ADSK SNPS CDNS PLTR SNOW DDOG NET MDB HUBS SHOP ZS PANW FTNT PATH",
}
TICKERS = {ticker: group for group, symbols in GROUPS.items() for ticker in symbols.split()}
AI = re.compile(r"\bartificial intelligence\b|\bmachine learning\b|\bdeep learning\b|"
                r"\bgenerative AI\b|\blarge language models?\b|\bneural networks?\b|\bAI\b", re.I)
PRODUCT = re.compile(r"\b(products?|platforms?|services?|customers?|sales|revenues?|"
                     r"workloads?|accelerators?|cloud|solutions?|applications?)\b", re.I)
AI_SHORT = re.compile(r"\bai\b", re.I)
NY = ZoneInfo("America/New_York")
LOCK = Lock()
LAST_SEC = 0.0


def fetch(url, cache, key, agent, sec=False):
    global LAST_SEC
    path = cache / key
    if not path.exists():
        for attempt in range(3):
            try:
                if sec:
                    with LOCK:
                        sleep(max(0, LAST_SEC + .22 - monotonic()))
                        LAST_SEC = monotonic()
                request = Request(url, headers={"User-Agent": agent if sec else "Mozilla/5.0"})
                with urlopen(request, timeout=25) as response:
                    content = response.read()
                temp = path.with_suffix(path.suffix + ".tmp")
                temp.write_bytes(content)
                temp.replace(path)
                break
            except (OSError, TimeoutError) as exc:
                if (isinstance(exc, HTTPError) and exc.code in (403, 404)) or attempt == 2:
                    raise
                sleep(2 ** attempt)
    return path.read_bytes()


def price_rows(ticker, start, end, cache, agent):
    def timestamp(day):
        return int(datetime.combine(day, datetime.min.time(), timezone.utc).timestamp())
    query = urlencode(dict(period1=timestamp(start), period2=timestamp(end + timedelta(days=1)),
                           interval="1d", events="splits", includeAdjustedClose="true"))
    response = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?{query}",
                                cache, f"price-{ticker}-{start}-{end}.json", agent))
    chart = response["chart"]["result"][0]
    if chart["meta"]["currency"] != "USD":
        raise ValueError(f"{ticker} has non-USD prices")
    quote = chart["indicators"]["quote"][0]
    adjusted = chart["indicators"]["adjclose"][0]["adjclose"]
    return [dict(date=str(day), ticker=ticker, adjusted_close=adj, close=close, volume=volume)
            for ts, adj, close, volume in zip(chart["timestamp"], adjusted, quote["close"], quote["volume"])
            if start <= (day := datetime.fromtimestamp(ts, NY).date()) <= end
            and adj is not None and close is not None and volume is not None
            and adj > 0 and close > 0 and volume > 0]


def filing_jobs(ticker, cik, start, end, cache, agent):
    sec = "https://data.sec.gov/submissions/"
    padded = f"CIK{cik:010}"
    submission = json.loads(fetch(sec + padded + ".json", cache, padded + ".json", agent, True))
    tables = [submission["filings"]["recent"]]
    for archive in submission["filings"]["files"]:
        if archive["filingTo"] >= str(start) and archive["filingFrom"] <= str(end):
            name = archive["name"]
            tables.append(json.loads(fetch(sec + name, cache, name, agent, True)))
    jobs = {}
    for table in tables:
        for form, filed, accession, document in zip(*(table[k] for k in
                ("form", "filingDate", "accessionNumber", "primaryDocument"))):
            if form in ("10-K", "20-F", "40-F") and str(start) <= filed <= str(end) and document:
                url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}"
                jobs[accession] = (ticker, filed, accession, url)
    return list(jobs.values())


def measure(job, cache, agent):
    ticker, filed, accession, url = job
    doc = html.fromstring(fetch(url, cache, f"{accession}.htm", agent, True))
    for node in doc.xpath("//script|//style|//head|//*[name()='ix:header']|//*[name()='ix:hidden']"):
        if node.getparent() is not None:
            node.drop_tree()
    text = " ".join(" ".join(doc.itertext()).split())
    words = len(text.split())
    if words < 1000:
        raise ValueError(f"Insufficient extractable filing text ({words} words)")
    mentions = 0
    commercial = 0
    for match in AI.finditer(text):
        if AI_SHORT.fullmatch(match.group()) and match.group() != "AI":
            continue
        mentions += 1
        context = text[max(0, match.start()-140):match.end()+140]
        commercial += bool(PRODUCT.search(context))
    return dict(ticker=ticker, available_date=filed, form_accession=accession, filing_url=url,
                words=words, ai_mentions=mentions, commercial_mentions=commercial)


def build_signals(audit):
    snapshots = {}
    last = {}
    for row in sorted(audit, key=lambda item: (item["available_date"], item["form_accession"])):
        ticker = row["ticker"]
        density = 10_000 * row["ai_mentions"] / row["words"]
        business = 10_000 * row["commercial_mentions"] / row["words"]
        previous = last.get(ticker, density)
        snapshots[(ticker, row["available_date"])] = dict(
            available_date=row["available_date"], ticker=ticker, segment=TICKERS[ticker],
            exposure=round(1 - exp(-business / 3), 8),
            attention=round(1 - exp(-density / 5), 8),
            acceleration=round(.5 + .5 * (density - previous) / (3 + abs(density - previous)), 8))
        last[ticker] = density
    return list(snapshots.values())


def collect(pool, function, items, failures, stage):
    futures = [(item, pool.submit(function, item)) for item in items]
    for item, future in futures:
        try:
            yield future.result()
        except (OSError, ValueError, KeyError, IndexError, TypeError, etree.LxmlError) as exc:
            failures.append(dict(stage=stage, item=str(item), error=str(exc)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2011, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    agent = os.environ.get("SEC_USER_AGENT", "").strip()
    if "@" not in agent:
        parser.error("Set SEC_USER_AGENT to a descriptive identifier and contact email")
    out = args.output
    cache = out / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    mapping = json.loads(fetch("https://www.sec.gov/files/company_tickers.json", cache,
                               "company_tickers.json", agent, True))
    ciks = {row["ticker"]: row["cik_str"] for row in mapping.values()}
    errors = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        get_price = partial(price_rows, start=args.start, end=args.end, cache=cache, agent=agent)
        bars = [row for result in collect(pool, get_price, (*BENCHMARKS, *TICKERS), errors, "prices")
                for row in result]
        sessions = {row["date"] for row in bars if row["ticker"] == "SPY"}
        if not sessions or sessions != {row["date"] for row in bars if row["ticker"] == "QQQ"}:
            raise ValueError("Benchmark sessions do not match")
        bars = [row for row in bars if row["date"] in sessions]
        write_csv(out / "prices.csv", bars, list(bars[0]))
        print(f"{len(bars):,} daily price rows for {len({b['ticker'] for b in bars})} symbols", flush=True)
        get_jobs = lambda ticker: filing_jobs(ticker, ciks[ticker], args.start, args.end, cache, agent)
        jobs = [job for result in collect(pool, get_jobs, TICKERS, errors, "filing index") for job in result]
        print(f"{len(jobs):,} dated filings found", flush=True)
        audit = list(collect(pool, partial(measure, cache=cache, agent=agent), jobs, errors, "filing text"))
    if not audit:
        raise ValueError("No filings could be parsed")
    signals = build_signals(audit)
    write_csv(out / "signals.csv", signals, list(signals[0]))
    write_csv(out / "filing_audit.csv", audit, list(audit[0]))
    write_csv(out / "download_errors.csv", errors, ["stage", "item", "error"])
    coverage = dict(start=min(sessions), end=max(sessions), daily_rows=len(bars),
                    price_symbols=len({b["ticker"] for b in bars}), sessions=len(sessions),
                    filings_found=len(jobs), filings_parsed=len(audit), signal_rows=len(signals),
                    signal_tickers=len({row["ticker"] for row in signals}), errors=len(errors))
    (out / "coverage.json").write_text(json.dumps(coverage, indent=2))
    print(json.dumps(coverage), flush=True)


if __name__ == "__main__":
    main()
