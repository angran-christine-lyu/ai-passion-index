"""Register and freeze prospective AI purchase commitments from SEC 8-Ks."""
import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ISSUERS = {"AMD": 2488, "AVGO": 1730168, "DLR": 1297996, "MSFT": 789019,
           "NOW": 1373715, "NVDA": 1045810, "ORCL": 1341439, "PLTR": 1321655}
NEW_YORK = ZoneInfo("America/New_York")
START = "2026-12-10"
SEC = "https://data.sec.gov/submissions/"
SCHEMA = """
CREATE TABLE IF NOT EXISTS filings (
    accession TEXT PRIMARY KEY, ticker TEXT NOT NULL, accepted TEXT NOT NULL,
    public_date TEXT NOT NULL, items TEXT NOT NULL, source TEXT NOT NULL,
    observed_at TEXT NOT NULL, scan_source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    accession TEXT PRIMARY KEY REFERENCES filings(accession),
    disposition TEXT NOT NULL, locked_at TEXT NOT NULL, rationale TEXT NOT NULL,
    quote TEXT NOT NULL, counterparty TEXT NOT NULL, minimum TEXT NOT NULL,
    first_public_at TEXT NOT NULL, first_public_source TEXT NOT NULL
);
"""


def instant(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Timestamp must include a UTC offset")
    return stamp.astimezone(timezone.utc)


def current_time():
    return datetime.now(timezone.utc)


def new_york_day(stamp):
    return stamp.astimezone(NEW_YORK).date().isoformat()


def catalog(ticker, cik, load, now):
    root = load(f"CIK{cik:010}.json")["filings"]
    tables = [root["recent"]]
    for archive in root["files"]:
        if archive["filingTo"] >= START:
            tables.append(load(archive["name"]))

    results = {}
    for table in tables:
        fields = ("form", "acceptanceDateTime", "accessionNumber", "items")
        for form, stamp, accession, items in zip(*(table[f] for f in fields), strict=True):
            if form != "8-K" or not {"1.01", "2.02"}.intersection(items.split(",")):
                continue
            accepted = instant(stamp)
            day = new_york_day(accepted)
            if day < START or accepted > now:
                continue
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
                raise ValueError(f"Invalid SEC accession: {accession}")
            base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}"
            results[accession] = (accession, ticker, accepted.isoformat(), day, items,
                                  f"{base}/{accession}.txt")
    return results.values()


def scan(db, snapshots):
    agent = os.environ.get("SEC_USER_AGENT")
    if not snapshots and not agent:
        raise ValueError("Set SEC_USER_AGENT to a project name and contact email")

    def load(name):
        if not re.fullmatch(r"[A-Za-z0-9-]+\.json", name):
            raise ValueError("Invalid SEC submissions filename")
        if snapshots:
            return json.loads((snapshots / name).read_bytes())
        sleep(0.22)
        request = Request(SEC + name, headers={"User-Agent": agent})
        with urlopen(request, timeout=20) as response:
            return json.load(response)

    now = current_time()
    records = [row for ticker, cik in ISSUERS.items() for row in catalog(ticker, cik, load, now)]
    origin = "snapshot" if snapshots else "live"
    observed = current_time().isoformat()
    with db:
        db.executemany(
            """INSERT INTO filings VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(accession) DO UPDATE SET observed_at=excluded.observed_at, scan_source='live'
               WHERE filings.scan_source='snapshot' AND excluded.scan_source='live'""",
            [(*row, observed, origin) for row in records],
        )
    print(f"{origin} scan: {len(ISSUERS)} issuers, {len(records)} eligible filings since {START}")


def lock(db, args):
    now = current_time()
    with db:
        row = db.execute("SELECT * FROM filings WHERE accession=?", (args.accession,)).fetchone()
        if row is None:
            raise ValueError("Scan the filing before locking a decision")
        if row["scan_source"] != "live":
            raise ValueError("A live SEC scan must confirm the filing before locking")
        if args.disposition == "qualifies":
            if "2.02" in row["items"].split(","):
                raise ValueError("Earnings disclosures are outside the standalone signal")
            if new_york_day(now) != row["public_date"]:
                raise ValueError("Qualifying decisions must lock on the filing's New York date")
            if not all(x.strip() for x in (args.quote, args.counterparty, args.minimum,
                                            args.first_public_at, args.first_public_source)):
                raise ValueError("Provide a quote, buyer, binding minimum and first-public timestamp/source")
            first_public = instant(args.first_public_at)
            if first_public > instant(row["accepted"]) or new_york_day(first_public) != row["public_date"]:
                raise ValueError("First-public timestamp must be on the same New York date and no later than acceptance")
            source = urlsplit(args.first_public_source)
            if source.scheme != "https" or not source.hostname or source.username or source.password:
                raise ValueError("First-public source must be a public HTTPS URL")
        db.execute("INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (args.accession, args.disposition, now.isoformat(), args.rationale,
                    args.quote, args.counterparty, args.minimum, args.first_public_at,
                    args.first_public_source))
    print(f"Locked {args.accession}: {args.disposition} at {now.isoformat()}")


def report(db):
    rows = db.execute("""
        SELECT f.*, COALESCE(d.disposition, 'unreviewed') AS disposition,
               d.locked_at, d.rationale, d.quote, d.counterparty, d.minimum,
               d.first_public_at, d.first_public_source
        FROM filings f LEFT JOIN decisions d USING(accession)
        ORDER BY f.accepted, f.accession
    """)
    print(json.dumps([dict(r) for r in rows], indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("scan")
    collect.add_argument("--snapshots", type=Path)
    decide = commands.add_parser("lock")
    decide.add_argument("accession")
    decide.add_argument("disposition", choices=("qualifies", "no_signal", "earnings", "repeat", "unclear"))
    decide.add_argument("--rationale", required=True)
    for field in ("quote", "counterparty", "minimum", "first-public-at", "first-public-source"):
        decide.add_argument("--" + field, default="")
    commands.add_parser("report")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        try:
            if args.command == "scan":
                scan(db, args.snapshots)
            elif args.command == "lock":
                lock(db, args)
            else:
                report(db)
        except (OSError, ValueError, sqlite3.IntegrityError) as exc:
            parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
