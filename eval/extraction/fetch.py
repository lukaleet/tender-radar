"""Fetch the extraction answers for the scorer (build plan 2.2, DR-68, DR-70).

Runs eval/extraction/answers.sql (SWZ files) or answers_notice.sql (notice texts) on the SQL
warehouse with the Databricks CLI and writes one JSON line per answer to
eval/extraction/answers.jsonl or answers_notice.jsonl, the files eval/extraction/score.py reads
(--answers). They are copies of the silver logs, which keep every answer, so git ignores them.

    uv run python eval/extraction/fetch.py --profile free-edition [--source notice]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile", required=True, help="Databricks CLI profile of the owner")
    ap.add_argument("--source", choices=["swz", "notice"], default="swz")
    ap.add_argument("--out", type=Path, help="default: answers.jsonl or answers_notice.jsonl")
    args = ap.parse_args()
    suffix = "" if args.source == "swz" else "_notice"
    out_path = args.out or HERE / f"answers{suffix}.jsonl"
    out = subprocess.run(
        [
            "databricks",
            "experimental",
            "aitools",
            "tools",
            "query",
            "--file",
            str(HERE / f"answers{suffix}.sql"),
            "--output",
            "json",
            "--profile",
            args.profile,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode != 0:
        print(out.stderr, file=sys.stderr)
        return 1
    rows = json.loads(out.stdout)
    with out_path.open("w") as f:
        for row in rows:
            row["lot_count"] = int(row["lot_count"]) if row.get("lot_count") else None
            row["response"] = json.loads(row["response"]) if row.get("response") else None
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{len(rows)} answers written to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
