"""The Phase 1 gate's count check: gold against TED search for sampled publication days.

For each day, TED search lists the notices of Polish buyers, with the query the daily upload
uses (`ingest.ted.day_query`), and this script accounts for every one of them in the
lakehouse: bronze, then silver or quarantine, then gold. Gold holds the lots of the latest
version of each notice, not notices, so a count of gold rows cannot equal TED's count. A TED
notice is accounted for when it is

- in gold: a current contract notice with its lots in `tender_lots`, or a current result
  notice with its won lots in `awarded_lots`;
- replaced by a later notice (a change notice or corrigendum), so gold holds the later one;
- a current notice that gold leaves out by design: another form (planning, change, contract
  modification), a contract notice with no lot, a result notice with no won lot, or a result
  notice whose every won lot gold counts in a later result notice of the same procedure, with
  the same value and contract date (the same award published again, DR-75);
- in quarantine (the parser refused it).

The check passes when TED's list and bronze's are the same set and no notice is left
unaccounted, which includes a current notice that should be in gold and is not.

Usage (the owner's profile; reads TED search at one request a second):

    uv run python scripts/gate_counts.py --profile free-edition 2024-01-16 2025-06-17 2026-12-04
"""

import argparse
import collections
import datetime as dt
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ingest.http import Http  # noqa: E402
from ingest.ted import day_query, search_all  # noqa: E402

# The workspace's only SQL warehouse, by the name databricks.yml looks it up by.
WAREHOUSE = "Serverless Starter Warehouse"

# One row per notice that bronze holds for the day. The statement takes the day as a named
# parameter marker.
SQL = """
WITH bronze AS (
  SELECT DISTINCT publication_number
  FROM tender_radar_bronze.ted.notices_raw WHERE landing_date = :day
),
quarantine AS (
  SELECT DISTINCT publication_number
  FROM tender_radar_silver.tenders.quarantine WHERE landing_date = :day
),
silver AS (
  SELECT publication_number, notice_uuid, form_type
  FROM tender_radar_silver.tenders.notices WHERE landing_date = :day
),
by_number AS (
  SELECT DISTINCT changed_publication_number AS publication_number
  FROM tender_radar_silver.tenders.notices WHERE changed_publication_number IS NOT NULL
),
by_uuid AS (
  SELECT DISTINCT changed_notice_uuid AS notice_uuid
  FROM tender_radar_silver.tenders.notices WHERE changed_notice_uuid IS NOT NULL
),
lots AS (
  SELECT publication_number, max(result_code = 'selec-w') AS has_won_lot
  FROM tender_radar_silver.tenders.lots
  WHERE publication_number IN (SELECT publication_number FROM silver)
  GROUP BY publication_number
),
tender_lots AS (
  SELECT DISTINCT publication_number FROM tender_radar_gold.tenders.tender_lots
  WHERE publication_number IN (SELECT publication_number FROM silver)
),
awarded_lots AS (
  SELECT DISTINCT publication_number FROM tender_radar_gold.tenders.awarded_lots
  WHERE publication_number IN (SELECT publication_number FROM silver)
),
won AS (
  SELECT l.publication_number, l.lot_id, l.awarded_value, l.contract_date, n.procedure_id,
    n.publication_date
  FROM tender_radar_silver.tenders.lots AS l
  JOIN tender_radar_silver.tenders.notices AS n ON n.publication_number = l.publication_number
  WHERE l.result_code = 'selec-w'
    AND l.publication_number IN (SELECT publication_number FROM silver)
),
counted AS (
  SELECT a.publication_number, a.lot_id, a.tenders_value, a.contract_date, n.procedure_id,
    a.publication_date
  FROM tender_radar_gold.tenders.awarded_lots AS a
  JOIN tender_radar_silver.tenders.notices AS n ON n.publication_number = a.publication_number
  WHERE n.procedure_id IN (SELECT procedure_id FROM won)
),
-- Whether gold counts every won lot of the notice in a later notice of the same procedure.
copied AS (
  SELECT w.publication_number, bool_and(c.publication_number IS NOT NULL) AS all_copied
  FROM won AS w
  LEFT JOIN counted AS c
    ON c.procedure_id = w.procedure_id AND c.lot_id = w.lot_id
    AND c.tenders_value = w.awarded_value AND c.contract_date = w.contract_date
    AND (c.publication_date > w.publication_date OR (
      c.publication_date = w.publication_date AND c.publication_number > w.publication_number
    ))
  GROUP BY w.publication_number
)
SELECT
  b.publication_number,
  q.publication_number IS NOT NULL AS quarantined,
  s.publication_number IS NOT NULL AS in_silver,
  s.form_type,
  n.publication_number IS NOT NULL OR u.notice_uuid IS NOT NULL AS replaced,
  l.publication_number IS NOT NULL AS has_lots,
  coalesce(l.has_won_lot, false) AS has_won_lot,
  t.publication_number IS NOT NULL AS in_tender_lots,
  a.publication_number IS NOT NULL AS in_awarded_lots,
  coalesce(k.all_copied, false) AS copied_later
FROM bronze AS b
LEFT JOIN quarantine AS q ON q.publication_number = b.publication_number
LEFT JOIN silver AS s ON s.publication_number = b.publication_number
LEFT JOIN by_number AS n ON n.publication_number = s.publication_number
LEFT JOIN by_uuid AS u ON u.notice_uuid = s.notice_uuid
LEFT JOIN lots AS l ON l.publication_number = s.publication_number
LEFT JOIN tender_lots AS t ON t.publication_number = s.publication_number
LEFT JOIN awarded_lots AS a ON a.publication_number = s.publication_number
LEFT JOIN copied AS k ON k.publication_number = s.publication_number
"""

# Where a notice ends up, in the order the report lists them. The last two fail the check.
PLACES = [
    "gold tender_lots",
    "gold awarded_lots",
    "replaced by a later notice",
    "left out: another form",
    "left out: contract notice with no lot",
    "left out: result notice with no won lot",
    "left out: same award in a later notice",
    "quarantine",
    "unaccounted",
    "not in bronze",
]
FAILED = {"unaccounted", "not in bronze"}


def place(row: dict) -> str:
    """Where one bronze notice of the day ends up, by the rules gold is built with."""
    in_gold = row["in_tender_lots"] or row["in_awarded_lots"]
    if row["quarantined"] and not row["in_silver"]:
        return "quarantine"
    if not row["in_silver"]:
        return "unaccounted"
    if row["replaced"]:
        return "unaccounted" if in_gold else "replaced by a later notice"
    form = row["form_type"]
    if form == "competition":
        if row["in_tender_lots"] and not row["in_awarded_lots"]:
            return "gold tender_lots"
        return (
            "unaccounted" if row["has_lots"] or in_gold else "left out: contract notice with no lot"
        )
    if form == "result":
        if row["copied_later"]:
            # Every won lot is counted in a later notice: here as well would count it twice.
            return "unaccounted" if in_gold else "left out: same award in a later notice"
        if row["in_awarded_lots"] and not row["in_tender_lots"]:
            return "gold awarded_lots"
        return (
            "unaccounted"
            if row["has_won_lot"] or in_gold
            else "left out: result notice with no won lot"
        )
    return "unaccounted" if in_gold else "left out: another form"


def tally(ted: set[str], rows: list[dict]) -> tuple[collections.Counter, list[str]]:
    """Count each place for one day; list the publication numbers that fail the check."""
    places = {row["publication_number"]: place(row) for row in rows}
    for number in ted - places.keys():
        places[number] = "not in bronze"
    extra = sorted(places.keys() - ted)
    failed = sorted(n for n, p in places.items() if p in FAILED) + [
        f"{n} (not in TED)" for n in extra
    ]
    return collections.Counter(places.values()), failed


def cli(profile: str, *args: str) -> dict | list:
    cmd = ["databricks", *args, "--profile", profile, "-o", "json"]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        sys.exit(f"Failed: databricks {' '.join(args[:2])}\n{result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def warehouse_id(profile: str) -> str:
    for warehouse in cli(profile, "warehouses", "list"):
        if warehouse["name"] == WAREHOUSE:
            return warehouse["id"]
    sys.exit(f"No SQL warehouse named {WAREHOUSE}")


def query(profile: str, warehouse: str, day: dt.date) -> list[dict]:
    """Run SQL for one day through the Statement Execution API and return its rows."""
    body = {
        "statement": SQL,
        "warehouse_id": warehouse,
        "parameters": [{"name": "day", "value": day.isoformat(), "type": "DATE"}],
        "wait_timeout": "50s",
        "on_wait_timeout": "CONTINUE",
        "format": "JSON_ARRAY",
        "disposition": "INLINE",
    }
    response = cli(profile, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body))
    while response["status"]["state"] in ("PENDING", "RUNNING"):
        time.sleep(5)
        response = cli(profile, "api", "get", f"/api/2.0/sql/statements/{response['statement_id']}")
    if response["status"]["state"] != "SUCCEEDED":
        status = response["status"]
        sys.exit(f"{day}: the query ended {status['state']}: {status.get('error')}")
    if (
        response["manifest"].get("truncated")
        or response["manifest"].get("total_chunk_count", 1) > 1
    ):
        sys.exit(f"{day}: the result did not come in one chunk")
    columns = [c["name"] for c in response["manifest"]["schema"]["columns"]]
    booleans = {
        "quarantined",
        "in_silver",
        "replaced",
        "has_lots",
        "has_won_lot",
        "in_tender_lots",
        "in_awarded_lots",
        "copied_later",
    }
    rows = []
    for values in response["result"].get("data_array") or []:
        row = dict(zip(columns, values, strict=True))
        rows.append({k: (v == "true") if k in booleans else v for k, v in row.items()})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--profile", required=True, help="Databricks CLI profile")
    parser.add_argument("days", nargs="+", type=dt.date.fromisoformat, help="publication days")
    args = parser.parse_args(argv)

    http = Http()
    warehouse = warehouse_id(args.profile)
    results = {}
    for day in args.days:
        total, notices = search_all(http, day_query(day), ["publication-number"])
        ted = {n["publication-number"] for n in notices}
        if len(ted) != total:
            sys.exit(f"{day}: TED search listed {len(ted)} distinct notices of {total}")
        results[day] = (total, *tally(ted, query(args.profile, warehouse, day)))

    print("| Where the notice is | " + " | ".join(str(d) for d in results) + " |")
    print("| --- |" + " ---: |" * len(results))
    print("| TED search | " + " | ".join(str(r[0]) for r in results.values()) + " |")
    for name in PLACES:
        print(f"| {name} | " + " | ".join(str(r[1][name]) for r in results.values()) + " |")
    failures = [(day, n) for day, r in results.items() for n in r[2]]
    for day, number in failures[:20]:
        print(f"{day}: {number}", file=sys.stderr)
    print(
        "Passed: every TED notice is accounted for."
        if not failures
        else f"Failed: {len(failures)} notices."
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
