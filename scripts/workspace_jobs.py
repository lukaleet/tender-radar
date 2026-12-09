"""Start the project's jobs by name and wait for the day's update, for GitHub workflows (eval.yml).

Uses the Databricks CLI, signed in from the environment (DATABRICKS_HOST, DATABRICKS_CLIENT_ID,
DATABRICKS_CLIENT_SECRET), as ingest.yml does; no SDK on the runner.

    python scripts/workspace_jobs.py wait-daily --hours 3
    python scripts/workspace_jobs.py run tender-radar-eval --param variant=A --timeout 300m

wait-daily returns once the day's tender-radar-daily update has ended and the two jobs it
triggers (tender-radar-fit-scoring, tender-radar-documents) have ended after it, or 45 minutes
after the update ended if they did not start. Heavy runs go after them, never before, so a
quota stop cannot take the day's update with it (CLAUDE.md). With no update by the deadline it
warns and returns, as the quota is then not the update's.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time

DAILY = "tender-radar-daily"
TRIGGERED = ("tender-radar-fit-scoring", "tender-radar-documents")
ENDED = {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}
QUIET_MINUTES = 45  # after the update ended, with no triggered run started


def cli(*args: str) -> object:
    out = subprocess.run(
        ["databricks", *args, "--output", "json"], capture_output=True, text=True, check=True
    ).stdout
    return json.loads(out) if out.strip() else None


def job_id(name: str) -> int:
    jobs = cli("jobs", "list", "--name", name) or []
    if len(jobs) != 1:
        raise SystemExit(f"Job {name} not found, or not exactly once")
    return jobs[0]["job_id"]


def last_run(name: str) -> dict | None:
    runs = cli("jobs", "list-runs", "--job-id", str(job_id(name)), "--limit", "1") or []
    return runs[0] if runs else None


def daily_ready(daily: dict | None, triggered: list[dict | None], now: dt.datetime) -> bool:
    """Whether today's update and the jobs it triggers have ended (times in milliseconds)."""
    if not daily:
        return False
    started = dt.datetime.fromtimestamp(daily["start_time"] / 1000, dt.UTC)
    if started.date() != now.date() or daily["state"]["life_cycle_state"] not in ENDED:
        return False
    after = [r for r in triggered if r and r["start_time"] >= daily["start_time"]]
    if any(r["state"]["life_cycle_state"] not in ENDED for r in after):
        return False
    if len(after) == len(triggered):
        return True
    ended = dt.datetime.fromtimestamp((daily.get("end_time") or 0) / 1000, dt.UTC)
    return now - ended > dt.timedelta(minutes=QUIET_MINUTES)


def wait_daily(hours: float, poll: int = 300) -> int:
    deadline = time.monotonic() + hours * 3600
    while True:
        now = dt.datetime.now(dt.UTC)
        if daily_ready(last_run(DAILY), [last_run(n) for n in TRIGGERED], now):
            print(f"{now:%H:%M} UTC: the day's update and its jobs have ended")
            return 0
        if time.monotonic() > deadline:
            print(f"::warning::No ended update of {DAILY} today after {hours} hours; going on")
            return 0
        print(f"{now:%H:%M} UTC: waiting for the day's update and its jobs", flush=True)
        time.sleep(poll)


def run_job(name: str, params: list[str], timeout: str) -> int:
    body = {"job_id": job_id(name)}
    if params:
        body["job_parameters"] = dict(p.split("=", 1) for p in params)
    run = cli("jobs", "run-now", "--json", json.dumps(body), "--timeout", timeout) or {}
    state = run.get("state") or {}
    result = state.get("result_state")
    print(f"{name}: {state.get('life_cycle_state')} {result}")
    return 0 if result == "SUCCESS" else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    w = sub.add_parser("wait-daily", help="wait for the day's update and its jobs")
    w.add_argument("--hours", type=float, default=3)
    r = sub.add_parser("run", help="run a job by name and wait for it")
    r.add_argument("name")
    r.add_argument("--param", action="append", default=[], help="a job parameter, name=value")
    r.add_argument("--timeout", default="60m")
    args = ap.parse_args(argv)
    if args.command == "wait-daily":
        return wait_daily(args.hours)
    return run_job(args.name, args.param, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
