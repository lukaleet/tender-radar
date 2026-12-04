"""ECB euro reference rates, for the EUR and PLN measures (docs/plan.md, Ingestion).

One request for a fixed list of currencies: asking for all of them (`D..EUR.SP00.A`) did
not answer within five minutes on 3 December 2026, while a list of ten covering January
2024 to December 2026 took seconds (1.2d). The list covers what Polish notices use (PLN,
EUR, then rarely HUF, USD, RON, GBP; PEN has no ECB rate) and the neighbouring currencies.
An empty window (a weekend) comes back as an empty 200, and a currency the ECB does not
publish is simply absent, so the manifest records both. The CSV is kept as fetched.
"""

import csv
import datetime as dt
import io
from pathlib import Path

from ingest import __version__
from ingest.http import Http
from ingest.landing import utc_now, write_bytes, write_manifest

ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.{currencies}.EUR.SP00.A"
CURRENCIES = ("PLN", "USD", "GBP", "CHF", "CZK", "HUF", "RON", "SEK", "NOK", "DKK")
REQUIRED_COLUMNS = ("KEY", "CURRENCY", "CURRENCY_DENOM", "TIME_PERIOD", "OBS_VALUE")


def rates_url(start: dt.date, end: dt.date, currencies: tuple[str, ...] = CURRENCIES) -> str:
    base = ECB_URL.format(currencies="+".join(currencies))
    return f"{base}?startPeriod={start.isoformat()}&endPeriod={end.isoformat()}&format=csvdata"


def summarise(data: bytes, currencies: tuple[str, ...]) -> dict:
    """Rows, dates and currencies in an ECB CSV; raises if it is not the expected shape."""
    text = data.decode("utf-8")
    if not text.strip():
        return {
            "rows": 0,
            "first_date": None,
            "last_date": None,
            "dates": 0,
            "currencies": [],
            "missing_currencies": list(currencies),
        }
    reader = csv.DictReader(io.StringIO(text))
    missing_columns = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing_columns:
        raise ValueError(f"ECB CSV lacks columns {missing_columns}")
    rows, dates, seen = 0, set(), set()
    for row in reader:
        if row["CURRENCY_DENOM"] != "EUR":
            raise ValueError(f"unexpected denominator {row['CURRENCY_DENOM']!r} in {row['KEY']}")
        dt.date.fromisoformat(row["TIME_PERIOD"])
        if row["OBS_VALUE"] and float(row["OBS_VALUE"]) <= 0:
            raise ValueError(f"non-positive rate in {row['KEY']} on {row['TIME_PERIOD']}")
        rows += 1
        dates.add(row["TIME_PERIOD"])
        seen.add(row["CURRENCY"])
    return {
        "rows": rows,
        "first_date": min(dates) if dates else None,
        "last_date": max(dates) if dates else None,
        "dates": len(dates),
        "currencies": sorted(seen),
        "missing_currencies": [c for c in currencies if c not in seen],
    }


def fetch_rates(
    http: Http,
    start: dt.date,
    end: dt.date,
    out: Path,
    run_date: dt.date,
    currencies: tuple[str, ...] = CURRENCIES,
) -> dict:
    """Fetch the rates for start..end into `<out>/fx/<run_date>/`, with a manifest."""
    started_at = utc_now()
    url = rates_url(start, end, currencies)
    data = http.get_bytes(url)
    summary = summarise(data, currencies)
    folder = out / "fx" / run_date.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    if summary["rows"]:
        name = f"ecb_exr_{start.isoformat()}_{end.isoformat()}.csv"
        files.append(write_bytes(folder / name, data))
    manifest = {
        "source": "ecb",
        "fetcher_version": __version__,
        "started_at": started_at,
        "finished_at": utc_now(),
        "url": url,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "requested_currencies": list(currencies),
        **summary,
        "complete": not summary["missing_currencies"] or not summary["rows"],
        "files": files,
    }
    write_manifest(folder, manifest)
    return manifest
