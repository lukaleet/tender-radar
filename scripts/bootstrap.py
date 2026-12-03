#!/usr/bin/env python3
"""Run scripts/bootstrap.sql once, as the workspace owner, before the first bundle deploy.

Usage: python3 scripts/bootstrap.py --profile <profile>

Looks up the application IDs of the service principals tender-radar-ci and
tender-radar-ingest and fills them into the SQL, so the IDs never land in the repo.
Finds the SQL warehouse by name and runs the statements one at a time through the
Statement Execution API, stopping at the first failure. Prints each statement with
the placeholders, not the IDs. Only the standard library and the Databricks CLI are
needed.
"""

import argparse
import json
import pathlib
import subprocess
import sys
import time

WAREHOUSE_NAME = "Serverless Starter Warehouse"
# Placeholder in bootstrap.sql -> display name of the service principal it stands for.
PRINCIPALS = {"${ci_principal}": "tender-radar-ci", "${ingest_principal}": "tender-radar-ingest"}
SQL_FILE = pathlib.Path(__file__).with_name("bootstrap.sql")


def cli(profile: str, *args: str) -> object:
    """Run a Databricks CLI command and return its JSON output; exit on failure."""
    cmd = ["databricks", *args, "--profile", profile]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        sys.exit(f"Failed: databricks {args[0]} {args[1]}\n{result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def statements(text: str) -> list[str]:
    """Split the SQL file into statements, dropping comment lines."""
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("--")]
    return [part.strip() for part in "\n".join(lines).split(";") if part.strip()]


def application_id(profile: str, name: str) -> str:
    found = cli(
        profile,
        "service-principals",
        "list",
        "--filter",
        f'displayName eq "{name}"',
        "-o",
        "json",
    )
    if len(found) != 1:
        sys.exit(f"Expected one service principal named {name}, found {len(found)}.")
    return found[0]["applicationId"]


def warehouse_id(profile: str) -> str:
    found = [
        w
        for w in cli(profile, "warehouses", "list", "-o", "json")
        if w.get("name") == WAREHOUSE_NAME
    ]
    if len(found) != 1:
        sys.exit(f"Expected one SQL warehouse named {WAREHOUSE_NAME}, found {len(found)}.")
    return found[0]["id"]


def run(profile: str, warehouse: str, statement: str) -> None:
    body = {
        "warehouse_id": warehouse,
        "statement": statement,
        "wait_timeout": "50s",
        "on_wait_timeout": "CONTINUE",
    }
    response = cli(profile, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body))
    while response["status"]["state"] in ("PENDING", "RUNNING"):
        time.sleep(2)
        response = cli(profile, "api", "get", f"/api/2.0/sql/statements/{response['statement_id']}")
    state = response["status"]["state"]
    if state != "SUCCEEDED":
        error = response["status"].get("error", {}).get("message", "no message")
        sys.exit(f"Statement ended {state}: {error}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", required=True, help="Databricks CLI profile of the owner")
    args = parser.parse_args()

    text = SQL_FILE.read_text(encoding="utf-8")
    missing = [placeholder for placeholder in PRINCIPALS if placeholder not in text]
    if missing:
        sys.exit(f"{SQL_FILE.name} lacks the placeholders {missing}.")
    ids = {
        placeholder: application_id(args.profile, name) for placeholder, name in PRINCIPALS.items()
    }
    warehouse = warehouse_id(args.profile)

    for number, statement in enumerate(statements(text), start=1):
        print(f"[{number}] {' '.join(statement.split())}")
        for placeholder, app_id in ids.items():
            statement = statement.replace(placeholder, app_id)
        run(args.profile, warehouse, statement)
        print("    done")


if __name__ == "__main__":
    main()
