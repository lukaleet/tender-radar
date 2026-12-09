"""Bring the AI Search endpoint and index up, or take them down (build plan 2.4; DR-21, DR-77).

The endpoint bills a flat 4 DBU an hour whether or not it is queried (about 96 DBU a day,
2.4c), so it runs only while something needs search: an evaluation run, a demo, the agent
being tried. The job tender-radar-search-up runs this with `up`, which creates the STANDARD
endpoint, waits until it is online, creates the HYBRID Delta Sync index on gold
search.passages and waits until its first sync has embedded every passage. The job
tender-radar-search-down runs it with `down`, which deletes the index and the endpoint, by
hand after use and every night as a guard. Gold search.passages stays, and the documents job
keeps it current, so bringing search up again embeds the passages of that day.

They are created here, not declared in the bundle: a bundle resource exists after every
deploy, and a deploy cannot leave one out. Every call goes through the REST API: the SDK in a
job's environment may predate index_subtype, a Beta field, and its typed methods want enums
(create_endpoint failed on the string STANDARD, 8 December 2026).

    search_endpoint.py up --gold-catalog <c>
    search_endpoint.py down --gold-catalog <c>
"""

from __future__ import annotations

import argparse
import time

ENDPOINT = "tender-radar-search"
EMBEDDING_MODEL = "databricks-qwen3-embedding-0-6b"
WAIT_SECONDS = 50 * 60
POLL_SECONDS = 30


def index_name(gold: str) -> str:
    return f"{gold}.search.passages_index"


def index_spec(gold: str) -> dict:
    """The index: hybrid search over text_to_embed with Databricks-managed Qwen3 embeddings,
    synced when the documents job's passages task asks (TRIGGERED). No columns_to_sync: every
    column of the table is synced, as the search tool filters on several and returns others."""
    return {
        "name": index_name(gold),
        "endpoint_name": ENDPOINT,
        "primary_key": "passage_id",
        "index_type": "DELTA_SYNC",
        "index_subtype": "HYBRID",
        "delta_sync_index_spec": {
            "source_table": f"{gold}.search.passages",
            "pipeline_type": "TRIGGERED",
            "embedding_source_columns": [
                {"name": "text_to_embed", "embedding_model_endpoint_name": EMBEDDING_MODEL}
            ],
        },
    }


def wait(what: str, check, seconds: int = WAIT_SECONDS) -> float:
    """Poll `check` until it returns True; the minutes it took. A string from `check` is a
    failure."""
    start = time.monotonic()
    while True:
        done = check()
        if done is True:
            return (time.monotonic() - start) / 60
        if isinstance(done, str):
            raise RuntimeError(f"{what}: {done}")
        if time.monotonic() - start > seconds:
            raise TimeoutError(f"{what}: not ready after {seconds // 60} minutes")
        time.sleep(POLL_SECONDS)


ENDPOINTS = "/api/2.0/vector-search/endpoints"
INDEXES = "/api/2.0/vector-search/indexes"


def not_found() -> type[Exception]:
    """The SDK's error for a 404, which both APIs return for a missing endpoint or index."""
    from databricks.sdk.errors import NotFound

    return NotFound


def get(w, path: str) -> dict | None:
    try:
        return w.api_client.do("GET", path)
    except not_found():
        return None


def gone(w, path: str) -> bool:
    """True once a deleted endpoint or index is no longer found."""
    try:
        return get(w, path) is None
    except Exception as e:  # an error while it is being deleted means not yet
        if "being deleted" in str(e):
            return False
        raise


def endpoint_state(w) -> str | None:
    raw = get(w, f"{ENDPOINTS}/{ENDPOINT}")
    return None if raw is None else raw.get("endpoint_status", {}).get("state", "UNKNOWN")


def index_status(w, name: str) -> dict | None:
    raw = get(w, f"{INDEXES}/{name}")
    return None if raw is None else raw.get("status", {})


def up(w, gold: str) -> None:
    name = index_name(gold)
    if endpoint_state(w) is None:
        w.api_client.do("POST", ENDPOINTS, body={"name": ENDPOINT, "endpoint_type": "STANDARD"})
        print(f"Endpoint {ENDPOINT} created")

    def online():
        state = endpoint_state(w)
        return True if state == "ONLINE" else (state if state == "OFFLINE" else False)

    print(f"Endpoint online after {wait('endpoint', online):.1f} minutes")
    if index_status(w, name) is None:
        w.api_client.do("POST", INDEXES, body=index_spec(gold))
        print(f"Index {name} created")
    else:
        w.api_client.do("POST", f"{INDEXES}/{name}/sync")
        print(f"Index {name} exists: sync started")

    def ready():
        s = index_status(w, name) or {}
        state = s.get("detailed_state", "")
        if "FAILED" in state:
            return f"{state} {s.get('message', '')[:300]}"
        return bool(s.get("ready")) and "ONLINE" in state and "PROVISIONING" not in state

    minutes = wait("index", ready)
    rows = (index_status(w, name) or {}).get("indexed_row_count")
    print(f"Index ready after {minutes:.1f} more minutes, {rows} passages")


EVAL_JOB = "tender-radar-eval"


def evaluating(w) -> bool:
    """Whether a run of the evaluation job is active: it may be reading the index (DR-86)."""
    for job in w.jobs.list(name=EVAL_JOB):
        for _ in w.jobs.list_runs(job_id=job.job_id, active_only=True):
            return True
    return False


def down(w, gold: str) -> None:
    name = index_name(gold)
    if index_status(w, name) is not None:
        w.api_client.do("DELETE", f"{INDEXES}/{name}")
        print(f"Index {name} deleted")
        wait("index deletion", lambda: gone(w, f"{INDEXES}/{name}"), 15 * 60)
    else:
        print(f"No index {name}")
    if endpoint_state(w) is not None:
        w.api_client.do("DELETE", f"{ENDPOINTS}/{ENDPOINT}")
        print(f"Endpoint {ENDPOINT} deleted")
        wait("endpoint deletion", lambda: gone(w, f"{ENDPOINTS}/{ENDPOINT}"), 15 * 60)
    else:
        print(f"No endpoint {ENDPOINT}")


def main(argv: list[str] | None = None, w=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=["up", "down"])
    ap.add_argument("--gold-catalog", required=True)
    ap.add_argument(
        "--unless-evaluating",
        choices=["yes", "no"],
        default="no",
        help="down: keep the index while an evaluation run is active (the nightly guard)",
    )
    args = ap.parse_args(argv)

    if w is None:
        from databricks.sdk import WorkspaceClient

        w = WorkspaceClient()
    if args.action == "down" and args.unless_evaluating == "yes" and evaluating(w):
        # The evaluation workflow takes search down itself when its run ends.
        print(f"A {EVAL_JOB} run is active: the index stays")
        return 0
    (up if args.action == "up" else down)(w, args.gold_catalog)
    return 0


if __name__ == "__main__":
    main()
