"""Run every reference query of the evaluation and tuning sets and report what each returns.

Discovery and analytics expectations are queries, not values, because gold changes every day
(D38): the evaluation runs them when it scores and records what they gave. This script runs them
from the workstation to show that each one works and returns an answer of a sensible size, and
writes the answers to references.jsonl, the record of what they gave on the day it ran. Queries
on tender_requirements return text read from the procurement documents, which stays out of the
repository, so for those the record keeps the number of rows only.

    uv run python eval/datasets/check.py --profile free-edition
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETS = ["eval_set.jsonl", "tuning_set.jsonl"]


def load(name: str) -> list[dict]:
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines()]


def query(sql: str, profile: str) -> list[dict]:
    """Rows of one statement on the warehouse, through the CLI (no secret in this script)."""
    out = subprocess.run(
        ["databricks", "experimental", "aitools", "tools", "query", sql]
        + ["--profile", profile, "--output", "json"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    data = json.loads(out)
    return data if isinstance(data, list) else data.get("rows", [])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True, help="Databricks CLI profile")
    args = ap.parse_args()
    record = []
    problems = 0
    for name in SETS:
        for row in load(name):
            sql = row["expectations"].get("reference_sql")
            if not sql:
                continue
            try:
                result = query(sql, args.profile)
            except subprocess.CalledProcessError as e:
                problems += 1
                print(f"{row['id']}: FAILED {e.stderr.strip().splitlines()[-1][:200]}")
                continue
            empty = not result
            problems += empty
            print(f"{row['id']}: {len(result)} rows{' (EMPTY)' if empty else ''}")
            kept = {"rows": result}
            if "tender_requirements" in sql:
                kept = {"row_count": len(result)}
            record.append({"set": name, "id": row["id"]} | kept)
    day = datetime.date.today().isoformat()
    with open(HERE / "references.jsonl", "w", encoding="utf-8") as f:
        for r in record:
            f.write(json.dumps({"checked_on": day} | r, ensure_ascii=False, default=str) + "\n")
    print(f"{len(record)} queries ran, {problems} failed or empty")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
