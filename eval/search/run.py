"""The search gate and the reranker test (build plan 2.4; DR-21, DR-22, DR-77).

Sends each known-item query in known_items.jsonl to the AI Search index twice, as a hybrid query
and as a hybrid query with the built-in reranker (refused on this workspace, 2.4d), and records
where the query's tender first appears: among the passages, and among the tenders the search
tool returns, the best passage of each (tender_radar.search, D33). The Phase 2 gate wants every
query's tender in the top 5 tenders. The queries were written from the labels and the notice
titles before the index existed, and are not changed after a run.

With --filters it also tries the filter forms the search tool will send (DR-22): a list of
tender IDs, CPV prefixes as lists, a deadline range given as date strings, and the source, and
checks that every passage returned passes the filter.

Results go to results.jsonl (IDs, ranks, scores and timings, no passage text); --report reads
them again without querying.

    uv run python eval/search/run.py --profile free-edition
    uv run python eval/search/run.py --profile free-edition --filters
    uv run python eval/search/run.py --report
"""

from __future__ import annotations

import argparse
import configparser
import datetime as dt
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from tender_radar import search

HERE = Path(__file__).resolve().parent
QUERIES = HERE / "known_items.jsonl"
RESULTS = HERE / "results.jsonl"
INDEX = "tender_radar_gold.search.passages_index"
COLUMNS = [
    "passage_id",
    "tender_id",
    "source",
    "file",
    "first_page",
    "deadline",
    "cpv_division",
    "cpv_group",
]
NUM_RESULTS = search.FETCH
TOP = 5
RUN = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M")
RERANKER = {
    "model": "databricks_reranker",
    "parameters": {"columns_to_rerank": ["notice_title", "text"]},
}


def credentials(profile: str) -> tuple[str, str]:
    """Host from the profile, token from the CLI; neither is printed."""
    cfg = configparser.ConfigParser()
    cfg.read(os.path.expanduser("~/.databrickscfg"))
    host = cfg[profile]["host"].rstrip("/")
    out = subprocess.run(
        ["databricks", "auth", "token", "--profile", profile],
        capture_output=True,
        text=True,
        check=True,
    )
    return host, json.loads(out.stdout)["access_token"]


def query(host: str, token: str, body: dict) -> tuple[list[dict], dict, float]:
    """The passages a query returns, in order, with the response's other fields and the time
    it took."""
    url = f"{host}/api/2.0/vector-search/indexes/{INDEX}/query"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    for attempt in range(4):
        req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise RuntimeError(f"{e.code}: {e.read().decode()[:500]}") from e
            time.sleep(5 * 2**attempt)
    took = time.monotonic() - start
    names = [c["name"] for c in raw.get("manifest", {}).get("columns", [])]
    rows = [
        dict(zip(names, row, strict=True)) for row in raw.get("result", {}).get("data_array") or []
    ]
    return rows, {k: v for k, v in raw.items() if k not in ("manifest", "result")}, took


def first_rank(rows: list[dict], tender_id: str) -> int | None:
    for n, row in enumerate(rows, 1):
        if row["tender_id"] == tender_id:
            return n
    return None


def run_known_items(host: str, token: str) -> list[dict]:
    out = []
    refused = None  # the reranker's refusal, once seen: not asked again in this run
    for q in (json.loads(line) for line in QUERIES.read_text(encoding="utf-8").splitlines()):
        for mode in ("hybrid", "reranked"):
            body = {
                "query_text": q["query"],
                "query_type": "HYBRID",
                "columns": COLUMNS,
                "num_results": NUM_RESULTS,
            }
            row = {
                "id": q["id"],
                "language": q["language"],
                "mode": mode,
                "tender_id": q["tender_id"],
                "run_on": dt.date.today().isoformat(),
                "run": RUN,
            }
            if mode == "reranked":
                if refused:
                    out.append(row | {"rank": None, "error": refused})
                    continue
                body["reranker"] = RERANKER
            try:
                rows, extra, took = query(host, token, body)
            except RuntimeError as e:
                if mode != "reranked":
                    raise
                # The message only: the response also carries a request ID.
                m = re.search(r'"message":"([^"]*)"', str(e))
                refused = m.group(1) if m else str(e)[:300]
                out.append(row | {"rank": None, "error": refused})
                print(f"{q['id']} reranked refused: {refused}")
                continue
            rank = first_rank(rows, q["tender_id"])
            tenders = search.best_per_tender(rows, len(rows))
            out.append(
                row
                | {
                    "rank": rank,
                    "tender_rank": first_rank(tenders, q["tender_id"]),
                    "source_at_rank": rows[rank - 1]["source"] if rank else None,
                    "top": [[r["tender_id"], r["passage_id"], r.get("score")] for r in rows[:TOP]],
                    "seconds": round(took, 2),
                    "warnings": extra.get("debug_info") or extra.get("warnings"),
                    "error": None,
                }
            )
            print(
                f"{q['id']} {mode:8} passage rank {rank}, tender rank "
                f"{out[-1]['tender_rank']} ({took:.2f} s)"
            )
    return out


FILTERS = [
    ("tender_id list", {"tender_id": ["833977-2026", "829940-2026"]}, "system"),
    ("CPV divisions", {"cpv_division": ["72", "48"]}, "wsparcie techniczne"),
    ("CPV group", {"cpv_group": ["722"]}, "oprogramowanie"),
    ("source", {"source": "document"}, "wadium"),
    (
        "deadline range as dates",
        {"deadline >=": "2026-12-15", "deadline <=": "2026-12-20"},
        "dostawa",
    ),
    ("deadline from now", {"deadline >=": dt.date.today().isoformat()}, "serwis"),
]


def passes(row: dict, filters: dict) -> bool:
    for key, value in filters.items():
        column, _, op = key.partition(" ")
        got = row.get(column)
        if op == "":
            if (got not in value) if isinstance(value, list) else (got != value):
                return False
        elif got is None:
            return False
        else:
            day = str(got)[:10]
            if (op == ">=" and day < value) or (op == "<=" and day > value):
                return False
    return True


def run_filters(host: str, token: str) -> list[dict]:
    out = []
    for name, filters, text in FILTERS:
        body = {
            "query_text": text,
            "query_type": "HYBRID",
            "columns": COLUMNS,
            "num_results": NUM_RESULTS,
            "filters_json": json.dumps(filters),
        }
        try:
            rows, _, took = query(host, token, body)
            wrong = [r["passage_id"] for r in rows if not passes(r, filters)]
            result = {"returned": len(rows), "failing_the_filter": wrong, "error": None}
        except RuntimeError as e:
            took, result = 0.0, {"returned": 0, "failing_the_filter": [], "error": str(e)}
        out.append(
            {"filter": name, "filters": filters, "query": text, **result, "seconds": round(took, 2)}
        )
        print(
            f"{name}: {result['returned']} returned, {len(result['failing_the_filter'])} wrong, "
            f"error {result['error']}"
        )
    return out


def report(rows: list[dict]) -> None:
    """Each run on its own: the gate counts tenders in the top 5 (D33); passages are shown
    beside them. The first run, of 8 December 2026, recorded passage ranks only."""
    runs: dict[str, list[dict]] = {}
    for r in rows:
        if "mode" in r:
            runs.setdefault(r.get("run") or r["run_on"], []).append(r)
    for run, run_rows in runs.items():
        for mode in ("hybrid", "reranked"):
            done = [r for r in run_rows if r["mode"] == mode and not r.get("error")]
            refused = [r for r in run_rows if r["mode"] == mode and r.get("error")]
            if refused:
                print(f"{run} {mode}: refused {len(refused)} times: {refused[-1]['error'][:160]}")
            if not done:
                continue

            def top(key, rows=done):
                return sum(1 for r in rows if r.get(key) and r[key] <= TOP)

            tenders = (
                f"{top('tender_rank')} of {len(done)} tenders in the top {TOP}"
                if all("tender_rank" in r for r in done)
                else "tender ranks not recorded"
            )
            mrr = sum(1 / r["rank"] for r in done if r["rank"]) / len(done)
            seconds = sorted(r["seconds"] for r in done)
            median = seconds[len(seconds) // 2]
            print(
                f"{run} {mode}: {tenders}; {top('rank')} of {len(done)} by passage, "
                f"mean reciprocal rank by passage {mrr:.2f}, median {median:.2f} s"
            )
            for r in done:
                print(
                    f"  {r['id']} {r['language']} tender rank {r.get('tender_rank')}, "
                    f"passage rank {r['rank']} ({r['source_at_rank']})"
                )
    for r in (r for r in rows if "filter" in r):
        print(
            f"filter {r['filter']}: {r['returned']} returned, "
            f"{len(r['failing_the_filter'])} failing it, error {r['error']}"
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile")
    ap.add_argument("--filters", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if not args.report:
        host, token = credentials(args.profile)
        rows = run_filters(host, token) if args.filters else run_known_items(host, token)
        with RESULTS.open("a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    report([json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines()])


if __name__ == "__main__":
    main()
