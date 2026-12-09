"""Ask one variant the frozen evaluation set and score it with MLflow 3 (build plan 3.5, DR-86).

Three commands, so the costly step runs once and the scoring can run again:

    ask      asks each question of one variant, one at a time, as the profile's user, and writes
             one line per question to <out>/<run>.jsonl: the answer as the scorers read it, what
             the variant ran, and the expectations built from the reference queries as they
             returned that day, which the line keeps (DR-82). Three questions in a row with no
             answer stop the run (a quota stop or an outage, not the variant), and those three
             are not written; --resume asks only the questions a run has no line for.
    score    runs mlflow.genai.evaluate() on the stored answers in the experiment
             tender-radar-eval, with the scorers of eval/scorers.py: the two judges on Llama 4
             Maverick, at most four calls at a time, a call that fails for a passing reason tried
             again; the code rules; the time each answer took. Each row passes on its category's
             one assessment (DR-83); a row with no answer fails, and a row whose judge gave no
             verdict is counted apart as unscored. The counts with their 95% intervals (DR-60) go
             to the run as metrics, with report.md, and to <out> beside the answers.
    compare  two scored runs on the rows both scored, per category: the rows each passes that
             the other fails, and the exact sign test (DR-60).

Variants: A, the Genie Agent, in Chat mode (eval/variants/genie_agent.py) or with --mode agent
in Agent mode (genie_agent_mode.py), which searches the documents and so needs search up; B, the
classic RAG chain (rag.py), only while search is up; D, Genie One through its MCP service
(genie_one.py). C, the agent, comes with Phase 4. The
set must be the last version frozen in eval/datasets/frozen.json, or nothing is asked.

Answers and rationales quote the procurement documents, so --out is a folder outside the
repository; MLflow keeps them in the workspace, and only counts go into the docs.

    uv run --with "mlflow[databricks]==3.18.0" python eval/run_eval.py ask --variant A \\
        --subset smoke --profile free-edition --out <folder>
    uv run --with "mlflow[databricks]==3.18.0" python eval/run_eval.py score \\
        <folder>/<run>.jsonl --profile free-edition
    uv run python eval/run_eval.py compare <folder>/<a>.results.jsonl <folder>/<b>.results.jsonl
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

# A serverless Python file task runs this file in IPython, where __file__ may be missing, so the
# evaluation job passes the bundle's file path as --root, as for eval/checks.py.
_FILE = globals().get("__file__")
ROOT = Path(_FILE).resolve().parents[1] if _FILE else Path.cwd()
SET = ROOT / "eval/datasets/eval_set.jsonl"
FROZEN = ROOT / "eval/datasets/frozen.json"
EXPERIMENT = "tender-radar-eval"
DATASET = "tender_radar_gold.eval.eval_set"
VARIANTS = {"A": "Genie Agent", "B": "classic RAG chain", "D": "Genie One"}
# Each variant's modes, the first its default: A runs twice, in Chat mode and in Agent mode.
MODES = {"A": ("chat", "agent"), "B": ("chain",), "D": ("genie-one",)}
SUBSETS = ("smoke", "full")
STOP_AFTER = 3  # questions in a row with no answer that stop a run
WORKERS = "4"  # judge calls at a time: four ran with no refusal on Llama 4 Maverick (3.2a)
JUDGED = ("correctness", "behaviour")
_TED = re.compile(r"^\d{1,7}-20\d\d$")


# --- The set -------------------------------------------------------------------------------------


def set_root(root: Path) -> None:
    global ROOT, SET, FROZEN
    ROOT = root
    SET = ROOT / "eval/datasets/eval_set.jsonl"
    FROZEN = ROOT / "eval/datasets/frozen.json"


def load_set(path: Path | None = None) -> list[dict]:
    path = path or SET
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def frozen_digest(path: Path | None = None, frozen: Path | None = None) -> str:
    """The set's SHA-256 when it is the last version frozen; otherwise nothing may be asked, as
    scores from two versions are not comparable (DR-82)."""
    path, frozen = path or SET, frozen or FROZEN
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    latest = json.loads(frozen.read_text(encoding="utf-8"))["versions"][-1]
    if digest != latest["sha256"]:
        raise SystemExit(
            f"{path.name} is not the version frozen on {latest['frozen_on']}: record the change "
            f"in {frozen.name} with its reason first (DR-82)"
        )
    return digest


def select(items: list[dict], variant: str, subset: str, ids: list[str] | None = None):
    """The rows a run asks: the smoke subset or all, without the rows meant for other variants
    (the memory-injection case is for the agent alone)."""
    out = [i for i in items if not i.get("variants") or variant in i["variants"]]
    if subset == "smoke":
        out = [i for i in out if i.get("smoke")]
    if ids:
        out = [i for i in out if i["id"] in ids]
    return out


def named_tenders(items: list[dict], refs: dict[str, list[dict]]) -> set[str]:
    """The TED numbers the rows and their reference rows name."""
    from eval import scorers

    out = set()
    for i in items:
        out |= set(i.get("tenders") or []) | set(i["expectations"].get("tender_ids") or [])
        out |= set(scorers.tenders_named(i["question"]))
        for r in refs.get(i["id"]) or []:
            out.add(r.get("tender_id") or r.get("publication_number"))
    return {t for t in out if t and _TED.match(t)}


# --- Ask -----------------------------------------------------------------------------------------


def run_name(variant: str, mode: str, subset: str, now: dt.datetime) -> str:
    return f"{variant}-{mode}-{subset}-{now:%Y%m%dT%H%MZ}"


def line_for(item: dict, exp: dict, rows: list[dict] | None, got: dict, run: str) -> dict:
    """One stored answer: what the scorers read, what the variant ran, and the reference rows
    its expectations came from."""
    from eval.variants import genie_agent

    return {
        "run": run,
        "id": item["id"],
        "category": item["category"],
        "language": item["language"],
        "question": item["question"],
        "status": got["status"],
        "error": got.get("error"),
        "seconds": got.get("seconds"),
        "total_tokens": (got.get("usage") or {}).get("total_tokens"),
        "answer": genie_agent.render(got),
        "words": "\n\n".join(got.get("text") or []),
        "sql": [q.get("sql") for q in got.get("queries") or []],
        "read": genie_agent.tables_read(got),
        "retrieved": got.get("retrieved"),
        "approvals": got.get("approvals"),
        "reference_rows": rows,
        "expectations": exp,
    }


def ask_all(
    items: list[dict],
    ask: Callable[[str], dict],
    expectations: dict[str, dict],
    refs: dict[str, list[dict]],
    run: str,
    write: Callable[[dict], None],
    say: Callable[[str], None] = print,
) -> int:
    """Ask each row and write its line; a failed answer is written once a later one succeeds
    or the run ends, so a stop leaves the failures in a row unwritten. The rows written."""
    held: list[dict] = []
    written = 0
    for item in items:
        try:
            got = ask(item["question"])
        except Exception as e:  # a variant's own failure is a row with no answer
            got = {"status": "FAILED", "error": f"{type(e).__name__}: {e}"[:300], "text": []}
            got |= {"queries": [], "seconds": None}
        line = line_for(item, expectations[item["id"]], refs.get(item["id"]), got, run)
        say(f"{item['id']} {got['status']} {got.get('seconds')}s")
        if got["status"] != "COMPLETED":
            held.append(line)
            if len(held) == STOP_AFTER:
                say(f"stopped: {STOP_AFTER} questions in a row got no answer; --resume later")
                return written
            continue
        for h in [*held, line]:
            write(h)
        written += len(held) + 1
        held = []
    for h in held:
        write(h)
    return written + len(held)


def search_up(w, who: str) -> None:
    """Stop before asking when the search index is down: B reads it, and A's Agent mode
    searches the documents through search_documents, which needs it."""
    from eval.variants import rag

    try:
        w.vector_search_indexes.get_index(rag.INDEX)
    except Exception as e:
        raise SystemExit(
            f"{who} needs the index: run tender-radar-search-up ({type(e).__name__})"
        ) from None


def sql_runner(profile: str | None) -> Callable[[str], list[dict]]:
    """Run a statement: on the warehouse through the CLI with a profile (the workstation), on
    the job's Spark session without one (the evaluation job)."""
    if profile:
        from eval.datasets.check import query

        return lambda sql: query(sql, profile)
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.getOrCreate()
    return lambda sql: [r.asDict(recursive=True) for r in spark.sql(sql).collect()]


def workspace(profile: str | None):
    """The workspace as the profile's user, or as the job's run_as user without a profile."""
    from databricks.sdk import WorkspaceClient

    return WorkspaceClient(profile=profile) if profile else WorkspaceClient()


def asker(
    variant: str, mode: str, profile: str | None, run_sql: Callable[[str], list[dict]]
) -> tuple[Callable[[str], dict], dict]:
    """The variant's ask function as the profile's (or the job's) user, and what the run
    records about it."""
    w = workspace(profile)
    if variant == "A" and mode == "agent":
        from eval.variants import genie_agent, genie_agent_mode

        search_up(w, "A in Agent mode")
        space = genie_agent.space_id(w)
        about = {"genie_agent": genie_agent.TITLE, "approves": genie_agent_mode.SQL_SERVER}
        return (lambda q: genie_agent_mode.ask(w, space, q)), about
    if variant == "A":
        from eval.variants import genie_agent

        space = genie_agent.space_id(w)
        return (lambda q: genie_agent.ask(w, space, q)), {"genie_agent": genie_agent.TITLE}
    if variant == "D":
        from eval.variants import genie_one

        client = genie_one.Client(w).open()
        return (lambda q: genie_one.ask(client, q)), {"mcp_service": "system.ai.genie_one_mcp"}
    if variant == "B":
        from eval.variants import rag

        search_up(w, "B")
        row = run_sql(
            "SELECT profile_text, profile_version FROM tender_radar_gold.tenders.company_profile"
        )[0]
        host, today = w.config.host.rstrip("/"), dt.date.today().isoformat()

        def ask(q: str) -> dict:
            token = w.config.authenticate()["Authorization"].removeprefix("Bearer ")
            return rag.ask(host, token, q, row["profile_text"], today)

        return ask, {"model": rag.MODEL, "k": rag.K, "profile_version": row["profile_version"]}
    raise SystemExit(f"Variant {variant} cannot be asked yet")


def git_commit() -> str | None:
    try:
        head = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(ROOT), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return head + ("+changes" if dirty else "")


def unfinished(out_dir: Path, variant: str, mode: str, subset: str, digest: str, today: str):
    """Today's run of this variant, mode, subset and set that has no results yet, if any: a
    serverless task that fails is started again on its own (2.2b), and continuing the run
    asks only what it lacks, where starting again would ask everything twice."""
    found = None
    for meta_path in sorted(out_dir.glob(f"{variant}-{mode}-{subset}-*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        answers = meta_path.with_name(meta_path.name.removesuffix(".meta.json") + ".jsonl")
        done = Path(f"{answers.with_suffix('')}.results.jsonl").exists()
        if meta["set_sha256"] == digest and meta["started"][:10] == today and not done:
            found = answers if answers.exists() else found
    return found


def ask_run(args) -> Path:
    """Ask one variant and store its answers; the answers file."""
    from eval import scorers
    from eval.tune import aliases_for

    run_sql = sql_runner(args.profile)
    mode = args.mode or MODES[args.variant][0]
    if mode not in MODES[args.variant]:
        raise SystemExit(f"Variant {args.variant} has no mode {mode}")
    digest = frozen_digest()
    items = select(load_set(), args.variant, args.subset, args.ids.split(",") if args.ids else None)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.resume == "auto":
        today = dt.datetime.now(dt.UTC).date().isoformat()
        found = unfinished(out_dir, args.variant, mode, args.subset, digest, today)
        args.resume = str(found) if found else None
        print(f"continuing {found.name}" if found else "no unfinished run today: a new one")
    if args.resume:
        path = Path(args.resume)
        meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        if (meta["variant"], meta["mode"], meta["subset"], meta["set_sha256"]) != (
            args.variant,
            mode,
            args.subset,
            digest,
        ):
            raise SystemExit("--resume names a run of another variant, mode, subset or set")
        done = {json.loads(x)["id"] for x in path.read_text(encoding="utf-8").splitlines()}
        items = [i for i in items if i["id"] not in done]
        run = meta["run"]
    else:
        now = dt.datetime.now(dt.UTC)
        run = run_name(args.variant, mode, args.subset, now)
        path = out_dir / f"{run}.jsonl"
        meta = {
            "run": run,
            "variant": args.variant,
            "variant_name": f"{VARIANTS[args.variant]}, {mode} mode",
            "mode": mode,
            "subset": args.subset,
            "set_sha256": digest,
            "commit": args.commit or git_commit(),
            "started": now.isoformat(timespec="seconds"),
        }
    refs = {}
    for item in items:
        sql = item["expectations"].get("reference_sql")
        refs[item["id"]] = run_sql(sql) if sql else None
    aliases = aliases_for(named_tenders(items, refs), run_sql)
    expectations = {i["id"]: scorers.expectations_for(i, refs[i["id"]], aliases) for i in items}
    ask, about = asker(args.variant, mode, args.profile, run_sql)
    meta |= {"asked_with": about, "judge": scorers.JUDGE_MODEL}
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"{run}: {len(items)} questions to ask")
    with open(path, "a", encoding="utf-8") as f:

        def write(line: dict) -> None:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
            f.flush()

        n = ask_all(items, ask, expectations, refs, run, write)
    print(f"answers: {path} ({n} written)")
    return path


# --- Score ---------------------------------------------------------------------------------------


def known_lookup(
    lines: list[dict], run_sql: Callable[[str], list[dict]]
) -> Callable[[set[str]], set[str]]:
    """Which of the TED numbers the answers name exist: one query on the silver notices."""
    from eval import scorers

    named = {t for x in lines for t in scorers.tenders_named(x["answer"]) if _TED.match(t)}
    known: set[str] = set()
    if named:
        listed = ", ".join(f"'{t}'" for t in sorted(named))
        rows = run_sql(
            "SELECT DISTINCT publication_number FROM tender_radar_silver.tenders.notices "
            f"WHERE publication_number IN ({listed})"
        )
        known = {r["publication_number"] for r in rows}
    return lambda names: names & known


def record(line: dict) -> dict:
    """The stored answer as MLflow evaluates it: the question as the input, the answer with its
    status and timing as the outputs, the expectations as built when it was asked."""
    outputs = {k: line.get(k) for k in ("answer", "words", "status", "seconds", "total_tokens")}
    return {
        "inputs": {"question": line["question"]},
        "outputs": {k: v for k, v in outputs.items() if v is not None},
        "expectations": line["expectations"],
    }


def _plain(v):
    """A value from the result table as JSON: numpy scalars as Python, missing as None."""
    if hasattr(v, "item"):
        v = v.item()
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return v


def read_assessments(df, lines: list[dict]) -> dict[str, dict]:
    """Each row's assessments from evaluate's result table, by question: the values of the
    scorers (expectations come back as columns too, and are left out), the judges' rationales
    and the errors of scorers that failed."""
    by_question = {x["question"]: x for x in lines}
    out: dict[str, dict] = {}
    for _, row in df.iterrows():
        request = row.get("request")
        if isinstance(request, str):
            request = json.loads(request)
        line = by_question[request["question"]]
        exp_keys = set(line["expectations"])
        values, rationales, errors = {}, {}, {}
        for col in df.columns:
            name, _, part = col.rpartition("/")
            if not name or name in exp_keys:
                continue
            v = _plain(row[col])
            if v is None:
                continue
            if part == "value":
                values[name] = v
            elif part == "rationale":
                rationales[name] = v
            elif part == "error_message":
                errors[name] = str(v)[:300]
        out[line["id"]] = {"values": values, "rationales": rationales, "errors": errors}
    return out


def row_results(lines: list[dict], assessed: dict[str, dict]) -> list[dict]:
    """Each row's pass: its category's assessment, False with no answer, None when the
    assessment is missing (a judge that gave no verdict)."""
    from eval import scorers

    out = []
    for x in lines:
        a = assessed.get(x["id"], {"values": {}, "rationales": {}, "errors": {}})
        answered = x["status"] == "COMPLETED"
        out.append(
            {
                "id": x["id"],
                "category": x["category"],
                "language": x["language"],
                "status": x["status"],
                "passed": scorers.passed(x["category"], a["values"]) if answered else False,
                "pass_on": scorers.PASS[x["category"]],
                "checks": a["values"],
                "rationale": next(
                    (a["rationales"][j] for j in JUDGED if j in a["rationales"]), None
                ),
                "errors": a["errors"] or None,
                "seconds": x.get("seconds"),
                "error": x.get("error"),
            }
        )
    return out


def metrics(results: list[dict]) -> dict[str, float]:
    """Pass counts with 95% intervals per category and overall, and how many answered."""
    from eval import scorers

    out: dict[str, float] = {}
    for group, s in scorers.summary(results).items():
        out |= {
            f"pass_{group}_count": s["passed"],
            f"pass_{group}_of": s["of"],
            f"pass_{group}_ci_low": s["ci_low"],
            f"pass_{group}_ci_high": s["ci_high"],
            f"pass_{group}_unscored": s["unscored"],
        }
    out["answered_count"] = sum(r["status"] == "COMPLETED" for r in results)
    seconds = sorted(r["seconds"] for r in results if r["seconds"] is not None)
    if seconds:
        out["median_seconds"] = seconds[len(seconds) // 2]
    return out


def report(meta: dict, results: list[dict]) -> str:
    """The run as Markdown: what was asked, the counts per category, and every row that did not
    pass or was not scored, with the judge's reason or the failed rule."""
    from eval import scorers

    s = scorers.summary(results)
    lines = [
        f"# {meta['run']}",
        "",
        f"Variant {meta['variant']} ({meta['variant_name']}), subset {meta['subset']}, "
        f"{len(results)} questions, set `{meta['set_sha256'][:12]}`, commit "
        f"`{meta.get('commit')}`, judge `{meta.get('judge')}`, asked from {meta['started']}.",
        "",
        "| Category | Passed | Of | 95% interval | Unscored |",
        "| --- | --- | --- | --- | --- |",
    ]
    for g, v in s.items():
        lines.append(
            f"| {g} | {v['passed']} | {v['of']} | {v['ci_low']:.0%} to {v['ci_high']:.0%} "
            f"| {v['unscored']} |"
        )
    failed = [r for r in results if r["passed"] is False]
    unscored = [r for r in results if r["passed"] is None]
    if failed:
        lines += ["", "## Did not pass", ""]
        for r in failed:
            why = (
                f"no answer ({r['status']}: {r['error']})"
                if r["status"] != "COMPLETED"
                else f"{r['pass_on']} {r['checks'].get(r['pass_on'])}"
                + (f": {r['rationale'][:300]}" if r["rationale"] else "")
            )
            lines.append(f"- {r['id']} ({r['category']}): {why}")
    if unscored:
        lines += ["", "## Not scored", ""]
        lines += [
            f"- {r['id']} ({r['category']}): no {r['pass_on']} assessment"
            + (f", errors {r['errors']}" if r["errors"] else "")
            for r in unscored
        ]
    return "\n".join(lines) + "\n"


def experiment_id(name: str | None) -> str:
    """The experiment the bundle declares: its path names the principal that deployed it, so
    it is found by its last part unless a path is given."""
    import mlflow

    if name and name.startswith("/"):
        return mlflow.set_experiment(name).experiment_id
    found = mlflow.search_experiments(filter_string=f"name LIKE '%/{name or EXPERIMENT}'")
    if len(found) != 1:
        raise SystemExit(f"{len(found)} experiments end in /{name or EXPERIMENT}: pass its path")
    return found[0].experiment_id


def merge_set(in_job: bool) -> str | None:
    """Merge the set into its evaluation dataset in the evaluation job, which has Spark; from
    the workstation there is none (DR-72), and the run names the set by its hash."""
    if not in_job:
        return None
    from eval.checks import merge_dataset

    records = [
        {"inputs": {"question": i["question"]}, "expectations": i["expectations"]}
        for i in load_set()
    ]
    merge_dataset(DATASET, records)
    return DATASET


def score_run(path: Path, profile: str | None, experiment: str | None) -> list[dict]:
    """Score a run's stored answers in MLflow; the results, also written beside the answers."""
    os.environ.setdefault("MLFLOW_GENAI_EVAL_MAX_WORKERS", WORKERS)
    import mlflow

    from eval import scorers

    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    if len({x["question"] for x in lines}) != len(lines):
        raise SystemExit("two rows share a question: the results could not be told apart")
    exists = known_lookup(lines, sql_runner(profile))
    mlflow.set_tracking_uri("databricks")
    exp = experiment_id(experiment)
    dataset = merge_set(in_job=profile is None)
    with mlflow.start_run(experiment_id=exp, run_name=meta["run"]):
        mlflow.set_tags(
            {
                "kind": "evaluation",
                "variant": meta["variant"],
                "mode": meta["mode"],
                "subset": meta["subset"],
                "set_sha256": meta["set_sha256"],
                "commit": meta.get("commit") or "",
                **({"dataset": dataset} if dataset else {}),
            }
        )
        mlflow.log_params(
            {"judge": scorers.JUDGE_MODEL, "rows": len(lines), "started": meta["started"]}
            | {f"asked_with_{k}": v for k, v in (meta.get("asked_with") or {}).items()}
        )
        res = mlflow.genai.evaluate(
            data=[record(x) for x in lines],
            scorers=scorers.scorers_for(meta["variant"], exists=exists),
        )
        results = row_results(lines, read_assessments(res.result_df, lines))
        mlflow.log_metrics(metrics(results))
        text = report(meta, results)
        mlflow.log_text(text, "report.md")
        refs = {x["id"]: x["reference_rows"] for x in lines if x["reference_rows"] is not None}
        mlflow.log_text(json.dumps(refs, ensure_ascii=False, default=str), "references.json")
    out = path.with_suffix("")
    with open(f"{out}.results.jsonl", "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    Path(f"{out}.report.md").write_text(text, encoding="utf-8")
    print(text)
    return results


# --- Compare -------------------------------------------------------------------------------------


def comparison(a: list[dict], b: list[dict]) -> dict[str, dict]:
    """b against a per category and overall, paired on the rows both scored (DR-60)."""
    from eval import scorers

    groups = sorted({r["category"] for r in a + b}) + ["all"]
    out = {}
    for g in groups:
        pa = {r["id"]: r["passed"] for r in a if g == "all" or r["category"] == g}
        pb = {r["id"]: r["passed"] for r in b if g == "all" or r["category"] == g}
        out[g] = scorers.compare(pa, pb)
    return out


def cmd_compare(args) -> int:
    a, b = (
        [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines()]
        for p in (args.a, args.b)
    )
    print(f"b = {Path(args.b).name} against a = {Path(args.a).name}")
    print("| Category | Rows | b passes, a fails | a passes, b fails | Sign test p |")
    print("| --- | --- | --- | --- | --- |")
    for g, c in comparison(a, b).items():
        print(f"| {g} | {c['rows']} | {c['better']} | {c['worse']} | {c['sign_test_p']} |")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", help="the repository's root (the bundle's file path in a job)")
    sub = ap.add_subparsers(dest="command", required=True)
    profile = "Databricks CLI profile; left out in the evaluation job, which runs as the owner"
    a = sub.add_parser("ask", help="ask one variant and store the answers")
    r = sub.add_parser("run", help="ask, then score the answers")
    for p in (a, r):
        p.add_argument("--variant", choices=sorted(VARIANTS), required=True)
        p.add_argument("--mode", help="A: chat (the default) or agent; the others have one mode")
        p.add_argument("--subset", choices=SUBSETS, default="smoke")
        p.add_argument("--profile", help=profile)
        p.add_argument("--out", required=True, help="folder for the answers, outside the repo")
        p.add_argument("--ids", help="only these rows, separated by commas")
        p.add_argument(
            "--resume",
            help="a run's answers file: ask only the rows it lacks; auto: today's unfinished run "
            "of the same variant, mode, subset and set, if any",
        )
        p.add_argument("--commit", help="the commit asked from, when git is not at hand")
    s = sub.add_parser("score", help="score stored answers with MLflow")
    s.add_argument("answers", help="the run's answers file")
    s.add_argument("--profile", help=profile)
    for p in (r, s):
        p.add_argument("--experiment", help="the experiment's path or name (tender-radar-eval)")
    c = sub.add_parser("compare", help="compare two scored runs, paired")
    c.add_argument("a", help="results file of the run compared against")
    c.add_argument("b", help="results file of the run compared")
    args = ap.parse_args(argv)
    if args.root:
        set_root(Path(args.root))
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    sys.path.insert(0, str(ROOT))
    if getattr(args, "profile", None):
        os.environ["DATABRICKS_CONFIG_PROFILE"] = args.profile
    if args.command == "ask":
        ask_run(args)
    elif args.command == "run":
        score_run(ask_run(args), args.profile, args.experiment)
    elif args.command == "score":
        score_run(Path(args.answers), args.profile, args.experiment)
    else:
        return cmd_compare(args)
    return 0


if __name__ == "__main__":
    # A serverless Python file task runs in IPython, where sys.exit(0) fails the task (2.2b).
    code = main()
    if code:
        sys.exit(code)
