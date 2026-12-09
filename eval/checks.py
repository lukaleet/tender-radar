"""Log the component checks to MLflow 3 (build plan 2.8, DR-72).

The checks of part 8 (fit scoring against blind labels, tool choice, extraction against the
labels, and the evaluation's judges against answers whose verdict is known) keep their rules in
eval/fit/score.py, eval/tools/run.py, eval/extraction/score.py and eval/judges/check.py. This
module runs the same rules as MLflow code scorers on the stored answers, with no model call:

- The labels become MLflow evaluation datasets in Unity Catalog (tender_radar_gold.eval:
  fit_labels, tool_questions, extraction_labels, judge_cases), merged from the repository's
  files on every run, so the datasets always hold what the scorers read.
- Each version of a scored thing is one run of mlflow.genai.evaluate() on its stored answers:
  each fit prompt, each model and tool description variant, each extraction version per input
  (SWZ or notice), each candidate judge model. The answers are the outputs; the labels are the
  expectations; a code scorer per check returns one assessment per rule and record.
- Each run also logs the counts with 95% Wilson intervals and the paired sign tests of DR-60 as
  metrics, and the check's own Markdown report as report.md, both computed by the scripts'
  functions, so the numbers are the ones the scripts print.
- A run is logged once: a run with the same check, version and digest of answers, labels and
  rules is skipped, so the job can run again after any change.
- An extraction version is scored only once every labelled document has an answer under it, so
  the headline (the first SWZ version, DR-60, DR-68) is scored on all 35 documents.

Run by the job tender-radar-checks on serverless compute (resources/checks_job.yml), which
reads the extraction answers from the silver logs with the queries in eval/extraction/; with
--dry-run it reads the exported answer files instead, needs neither Spark nor MLflow, and
prints what it would log.

    uv run python eval/checks.py --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

CHECKS = ("fit", "tools", "extraction", "judges")
DATASETS = {
    "fit": "fit_labels",
    "tools": "tool_questions",
    "extraction": "extraction_labels",
    "judges": "judge_cases",
}


def modules():
    """The three scripts, imported once the repository root is on the path."""
    from eval.extraction import score as extraction
    from eval.fit import score as fit
    from eval.tools import run as tools

    return fit, tools, extraction


def digest(*parts) -> str:
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def source_digest(*mods) -> str:
    """The rules' code and this module's, so a changed rule logs a new run. This file is found
    through the scripts, as a job runs it in IPython, where __file__ may be undefined."""
    this = Path(mods[0].__file__).resolve().parents[1] / "checks.py"
    return digest(*(Path(m.__file__).read_text() for m in mods), this.read_text())


def interval(prefix: str, k: int, n: int) -> dict[str, float]:
    """A count with its 95% Wilson interval, as metrics (DR-60)."""
    fit, _, _ = modules()
    lo, hi = fit.wilson(k, n)
    return {
        f"{prefix}_count": k,
        f"{prefix}_of": n,
        f"{prefix}_ci_low": round(lo, 4),
        f"{prefix}_ci_high": round(hi, 4),
    }


def paired(prefix: str, a: list[bool], b: list[bool]) -> dict[str, float]:
    """b against a on the same items: right where a is wrong, wrong where a is right, and the
    exact sign test."""
    fit, _, _ = modules()
    better = sum(y and not x for x, y in zip(a, b, strict=True))
    worse = sum(x and not y for x, y in zip(a, b, strict=True))
    return {
        f"{prefix}_better": better,
        f"{prefix}_worse": worse,
        f"{prefix}_sign_test_p": round(fit.sign_test(better, worse), 4),
    }


# --- Fit scoring against blind labels (eval/fit/score.py, DR-65) -----------------------------


def fit_assess(inputs: dict, outputs: dict, expectations: dict) -> dict[str, object]:
    fit, _, _ = modules()
    s, lab = outputs["fit"], expectations["fit"]
    side = (
        "higher"
        if fit.RANK[s] > fit.RANK[lab]
        else "lower"
        if fit.RANK[s] < fit.RANK[lab]
        else "same"
    )
    return {"same_level": s == lab, "within_one_level": fit.near(s, lab), "against_label": side}


def fit_runs(labels: list[dict], rows: list[dict]) -> list[dict]:
    fit, _, _ = modules()
    report = fit.report(labels, rows)
    prompts = fit.by_prompt(rows)
    first = prompts[fit.FIRST_PROMPT]
    labelled = {r["publication_number"]: r for r in labels}
    model = sorted({r["model"] for r in rows})
    profile = sorted({r["profile_version"] for r in rows})
    runs = []
    for version, answers in prompts.items():
        records = [
            {
                "inputs": {"publication_number": n, "set": r["set"]},
                "outputs": {"fit": answers[n]},
                "expectations": {"fit": r["fit"], "reason": r["reason"]},
            }
            for n, r in labelled.items()
            if n in answers
        ]
        metrics: dict[str, float] = {}
        for part in ("sample", "holdout"):
            pairs = [(answers[n], r["fit"]) for n, r in labelled.items() if r["set"] == part]
            short = [lab for s, lab in pairs if s in fit.SHORTLIST]
            worthy = [s for s, lab in pairs if lab in fit.SHORTLIST]
            metrics |= interval(f"{part}_same_level", sum(s == lab for s, lab in pairs), len(pairs))
            metrics |= interval(
                f"{part}_within_one_level", sum(fit.near(s, lab) for s, lab in pairs), len(pairs)
            )
            metrics |= interval(
                f"{part}_shortlist_label_agrees",
                sum(lab in fit.SHORTLIST for lab in short),
                len(short),
            )
            metrics |= interval(
                f"{part}_label_shortlist_found",
                sum(s in fit.SHORTLIST for s in worthy),
                len(worthy),
            )
            if version != fit.FIRST_PROMPT:
                numbers = [n for n, r in labelled.items() if r["set"] == part]
                metrics |= paired(
                    f"{part}_against_first",
                    [first[n] == labelled[n]["fit"] for n in numbers],
                    [answers[n] == labelled[n]["fit"] for n in numbers],
                )
        runs.append(
            {
                "check": "fit",
                "name": f"fit {version}",
                "version": version,
                "params": {
                    "prompt_version": version,
                    "model": ", ".join(model),
                    "profile_version": ", ".join(profile),
                    "first_prompt": fit.FIRST_PROMPT,
                },
                "tags": {"tuned_on": "" if version == fit.FIRST_PROMPT else "sample"},
                "records": records,
                "metrics": metrics,
                "report": report,
            }
        )
    return runs


# --- Tool choice (eval/tools/run.py, DR-66) --------------------------------------------------


def tools_assess(inputs: dict, outputs: dict, expectations: dict) -> dict[str, object]:
    _, tools, _ = modules()
    tool_ok, args_ok = tools.grade(expectations, outputs)
    return {"right_tool": tool_ok, "right_tool_and_arguments": tool_ok and args_ok}


def tools_runs(questions: list[dict], answers: list[dict]) -> list[dict]:
    _, tools, _ = modules()
    report = tools.report(questions, answers)
    qs = {q["id"]: q for q in questions}
    expect_keys = ("accept", "checks", "checks_dynamic")
    groups: dict[tuple[str, str], dict[str, dict]] = {}
    for a in answers:
        groups.setdefault((a["model"], a["variant"]), {})[a["id"]] = a
    grades = {
        key: {i: tools.grade(qs[i], a) for i, a in group.items()} for key, group in groups.items()
    }
    runs = []
    for (model, variant), group in sorted(groups.items()):
        g = grades[(model, variant)]
        records = [
            {
                "inputs": {"id": i, "question": qs[i]["question"], "kind": qs[i]["kind"]},
                "outputs": {
                    "calls": a["calls"],
                    "text": a["text"],
                    "search_format": a["search_format"],
                },
                "expectations": {k: qs[i][k] for k in expect_keys if k in qs[i]},
            }
            for i, a in sorted(group.items())
        ]
        metrics = interval("right_tool", sum(t for t, _ in g.values()), len(g))
        metrics |= interval("right_tool_and_arguments", sum(t and x for t, x in g.values()), len(g))
        for first, second in tools.COMPARE:
            if variant != second or (model, first) not in grades:
                continue
            ids = sorted(set(g) & set(grades[(model, first)]))
            metrics |= paired(
                f"against_{first}",
                [all(grades[(model, first)][i]) for i in ids],
                [all(g[i]) for i in ids],
            )
        search = sorted({a["search_format"] for a in group.values()})
        runs.append(
            {
                "check": "tools",
                "name": f"tools {model.removeprefix('system.ai.')} {variant}",
                "version": f"{model} {variant}",
                "params": {"model": model, "variant": variant, "search_format": ", ".join(search)},
                "tags": {},
                "records": records,
                "metrics": metrics,
                "report": report,
            }
        )
    return runs


# --- Extraction against the labels (eval/extraction/score.py, DR-67, DR-68) ------------------


def extraction_assess(inputs: dict, outputs: dict, expectations: dict) -> dict[str, object]:
    _, _, extraction = modules()
    response = None if outputs.get("error") else outputs.get("response")
    out: dict[str, object] = {}
    for f in extraction.FIELDS:
        r = extraction.score_field(f, expectations["fields"][f], response, outputs.get("lot_count"))
        out[f] = bool(r["right"])
        if f in extraction.FLAGS:
            out[f"{f}_flag"] = bool(r["flag"])
    return out


def extraction_metrics(labels: list[dict], results: dict) -> dict[str, float]:
    """The field table of score.py, as counts with intervals."""
    _, _, extraction = modules()
    numbers = [d["publication_number"] for d in labels]
    fields = {d["publication_number"]: d["fields"] for d in labels}
    metrics: dict[str, float] = {}
    for f in extraction.FIELDS:
        rs = [results[n][f] for n in numbers]
        with_value = [n for n in numbers if extraction.expected_flag(f, fields[n][f])]
        metrics |= interval(f"{f}_right", sum(r["right"] for r in rs), len(rs))
        metrics |= interval(
            f"{f}_right_with_value",
            sum(results[n][f]["right"] for n in with_value),
            len(with_value),
        )
        if f in extraction.LISTS:
            found = sum(len(r["pairs"]) for r in rs)
            metrics |= interval(f"{f}_items_found", found, sum(r["labelled"] for r in rs))
            metrics |= interval(
                f"{f}_items_matching", found, found + sum(len(r["extra"]) for r in rs)
            )
        if f in extraction.FLAGS:
            metrics |= interval(f"{f}_flag_right", sum(bool(r["flag"]) for r in rs), len(rs))
    gate = [results[n][f]["right"] for n in numbers for f in extraction.GATE]
    return metrics | interval("gate_fields_right", sum(gate), len(gate))


def extraction_runs(labels: list[dict], rows: list[dict], source: str) -> list[dict]:
    _, _, extraction = modules()
    report = extraction.report(labels, rows)
    numbers = [d["publication_number"] for d in labels]
    versions: dict[str, dict[str, dict]] = {}
    started: dict[str, str] = {}
    for row in sorted(rows, key=lambda r: r.get("extracted_at") or ""):
        versions.setdefault(row["version"], {})[row["publication_number"]] = row
        started.setdefault(row["version"], row.get("extracted_at") or "")
    runs = []
    first_result = None
    for i, (version, answers) in enumerate(versions.items()):
        missing = [n for n in numbers if n not in answers]
        if missing:
            print(
                f"extraction {source} {version}: {len(numbers) - len(missing)} of "
                f"{len(numbers)} labelled documents answered, not scored until all are"
            )
            break
        results = extraction.score_version(labels, answers)
        metrics = extraction_metrics(labels, results)
        if first_result is None:
            first_result = results
        else:
            for f in extraction.GATE:
                metrics |= paired(
                    f"{f}_against_headline",
                    [first_result[n][f]["right"] for n in numbers],
                    [results[n][f]["right"] for n in numbers],
                )
        records = [
            {
                "inputs": {"publication_number": d["publication_number"]},
                "outputs": {
                    k: answers[d["publication_number"]].get(k)
                    for k in ("file", "lot_count", "error", "response", "confidence")
                },
                "expectations": {"fields": d["fields"]},
            }
            for d in labels
        ]
        headline = source == "swz" and i == 0
        runs.append(
            {
                "check": "extraction",
                "name": f"extraction {source} {version}" + (" headline" if headline else ""),
                "version": f"{source} {version}",
                "params": {
                    "source": source,
                    "extraction_version": version,
                    "first_extracted_at": started[version],
                },
                "tags": {
                    "headline": str(headline).lower(),
                    "tuned_on": "" if i == 0 else "these documents",
                },
                "records": records,
                "metrics": metrics,
                "report": report,
            }
        )
    return runs


# --- The evaluation's judges against known verdicts (eval/judges/check.py, DR-83) -------------


def judges_module():
    from eval.judges import check as judges

    return judges


def scorers_module():
    from eval import scorers

    return scorers


def judges_assess(inputs: dict, outputs: dict, expectations: dict) -> dict[str, object]:
    return {"agrees": outputs["value"] == expectations["verdict"]}


def judges_runs(cases: list[dict], results: list[dict]) -> list[dict]:
    """One run per candidate model: its verdicts on every case in every run of the check."""
    judges = judges_module()
    report, chosen = judges.report(results)
    by_id = {c["id"]: c for c in cases}
    runs = []
    for model in sorted({r["model"] for r in results}):
        mine = [r for r in results if r["model"] == model]
        records = [
            {
                "inputs": {k: by_id[r["id"]][k] for k in ("id", "judge", "row", "answer")},
                "outputs": {"run": r["run"], "value": r["value"], "rationale": r["rationale"]},
                "expectations": {k: by_id[r["id"]][k] for k in ("verdict", "why")},
            }
            for r in mine
        ]
        metrics: dict[str, float] = {}
        for run in sorted({r["run"] for r in mine}):
            for kind in judges.BAR:
                rows = [r for r in mine if r["run"] == run and r["judge"] == kind]
                metrics |= interval(
                    f"run{run}_{kind}_agrees", sum(r["agree"] for r in rows), len(rows)
                )
        values: dict[str, set] = {}
        for r in mine:
            values.setdefault(r["id"], set()).add(r["value"])
        metrics["changed_between_runs"] = sum(len(v) > 1 for v in values.values())
        runs.append(
            {
                "check": "judges",
                "name": f"judges {model}",
                "version": model,
                "params": {"model": f"system.ai.{model}", "runs": len({r["run"] for r in mine})},
                "tags": {"chosen": str(model == chosen).lower()},
                "records": records,
                "metrics": metrics,
                "report": report,
            }
        )
    return runs


ASSESS = {
    "fit": fit_assess,
    "tools": tools_assess,
    "extraction": extraction_assess,
    "judges": judges_assess,
}


# --- Loading -----------------------------------------------------------------------------------


def load_extraction_rows(spark, source: str, answers_file: Path | None) -> list[dict]:
    """The extraction answers: from the silver logs with the export's own query, or from the
    exported file."""
    _, _, extraction = modules()
    here = Path(extraction.__file__).resolve().parent
    suffix = "" if source == "swz" else "_notice"
    if spark is None:
        path = answers_file or here / f"answers{suffix}.jsonl"
        return extraction.load_answers(path) if path.exists() else []
    sql = (here / f"answers{suffix}.sql").read_text().strip().rstrip(";")
    rows = []
    for r in spark.sql(sql).collect():
        row = r.asDict()
        row["lot_count"] = int(row["lot_count"]) if row.get("lot_count") else None
        row["response"] = json.loads(row["response"]) if row.get("response") else None
        rows.append(extraction.prepare(row))
    return rows


def plan(checks: list[str], spark=None, answers: dict[str, Path] | None = None) -> list[dict]:
    """Every run the checks would log, each with its records, metrics and report."""
    fit, tools, extraction = modules()
    answers = answers or {}
    runs: list[dict] = []
    if "fit" in checks:
        runs += fit_runs(*fit.load())
    if "tools" in checks:
        questions = [
            json.loads(line)
            for name in tools.QUESTIONS
            for line in (tools.HERE / name).read_text().splitlines()
        ]
        saved = [json.loads(x) for x in tools.ANSWERS.read_text().splitlines()]
        runs += tools_runs(questions, saved)
    if "extraction" in checks:
        root = Path(extraction.__file__).resolve().parents[2]
        labels = [
            json.loads(line)
            for line in (root / "eval/labels/extraction.jsonl").read_text().splitlines()
        ]
        for source in ("swz", "notice"):
            rows = load_extraction_rows(spark, source, answers.get(source))
            runs += extraction_runs(labels, rows, source)
    if "judges" in checks:
        judges = judges_module()
        results = judges.HERE / "results.jsonl"
        if results.exists():
            runs += judges_runs(judges.load(judges.HERE / "cases.jsonl"), judges.load(results))
    rules = {
        "fit": source_digest(fit),
        "tools": source_digest(tools),
        "extraction": source_digest(extraction),
        # The judges are built by eval/scorers.py, so its code is part of their rules.
        "judges": source_digest(judges_module(), scorers_module()),
    }
    for run in runs:
        run["digest"] = digest(run["records"], rules[run["check"]])
    return runs


# --- MLflow ----------------------------------------------------------------------------------


def make_scorer(check: str):
    """The check's rules as one MLflow code scorer, one assessment per rule."""
    from mlflow.entities import Feedback
    from mlflow.genai.scorers import scorer

    assess = ASSESS[check]

    def rules(inputs, outputs, expectations):
        return [Feedback(name=k, value=v) for k, v in assess(inputs, outputs, expectations).items()]

    rules.__name__ = f"{check}_rules"
    return scorer(rules)


def merge_dataset(table: str, records: list[dict]):
    """Create the evaluation dataset if it does not exist, and merge the labels into it."""
    from mlflow.genai import datasets

    try:
        ds = datasets.get_dataset(name=table)
    except Exception as e:  # the first run creates it
        print(f"{table}: {type(e).__name__}, creating it")
        ds = datasets.create_dataset(name=table)
    unique = {digest(r["inputs"]): r for r in records}
    ds.merge_records(
        [{"inputs": r["inputs"], "expectations": r["expectations"]} for r in unique.values()]
    )
    return ds


def logged_filter(run: dict) -> str:
    """The MLflow search for a run logged before: same check, version and digest. The tag keys
    are in backticks, as `check` is an SQL keyword the tracking server will not parse bare
    (2.8a)."""
    keys = ("check", "version", "digest")
    return " AND ".join(f"tags.`{key}` = '{run[key]}'" for key in keys)


def log_runs(runs: list[dict], experiment: str, eval_schema: str) -> None:
    import mlflow

    exp = mlflow.set_experiment(experiment)
    for check in sorted({r["check"] for r in runs}):
        records = [rec for r in runs if r["check"] == check for rec in r["records"]]
        merge_dataset(f"{eval_schema}.{DATASETS[check]}", records)
    for run in runs:
        found = mlflow.search_runs(
            experiment_ids=[exp.experiment_id], filter_string=logged_filter(run)
        )
        if len(found):
            print(f"{run['name']}: logged before, skipped")
            continue
        with mlflow.start_run(run_name=run["name"]):
            mlflow.set_tags(
                {
                    "check": run["check"],
                    "version": run["version"],
                    "digest": run["digest"],
                    "dataset": f"{eval_schema}.{DATASETS[run['check']]}",
                    **{k: v for k, v in run["tags"].items() if v},
                }
            )
            mlflow.log_params(run["params"])
            mlflow.genai.evaluate(data=run["records"], scorers=[make_scorer(run["check"])])
            mlflow.log_metrics(run["metrics"])
            mlflow.log_text(run["report"], "report.md")
        print(f"{run['name']}: logged, {len(run['records'])} records")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--checks", default=",".join(CHECKS), help="comma-separated: fit,tools,...")
    ap.add_argument("--root", help="the repository's root (the bundle's file path in a job)")
    ap.add_argument("--experiment", help="the MLflow experiment's workspace path")
    ap.add_argument("--eval-schema", default="tender_radar_gold.eval")
    ap.add_argument("--dry-run", action="store_true", help="print the runs, log nothing")
    ap.add_argument("--swz-answers", type=Path, help="with --dry-run: the SWZ answers file")
    ap.add_argument("--notice-answers", type=Path, help="with --dry-run: the notice answers file")
    args = ap.parse_args(argv)

    root = Path(args.root) if args.root else Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    checks = [c.strip() for c in args.checks.split(",") if c.strip()]
    unknown = set(checks) - set(CHECKS)
    if unknown:
        raise ValueError(f"Unknown checks: {', '.join(sorted(unknown))}")

    if args.dry_run:
        runs = plan(checks, answers={"swz": args.swz_answers, "notice": args.notice_answers})
        for run in runs:
            shown = {k: v for k, v in run["metrics"].items() if k.endswith(("_count", "_of", "_p"))}
            print(f"{run['name']} ({len(run['records'])} records, digest {run['digest']}): {shown}")
        return 0

    if not args.experiment:
        raise ValueError("--experiment is needed to log")
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.getOrCreate()
    log_runs(plan(checks, spark=spark), args.experiment, args.eval_schema)
    return 0


if __name__ == "__main__":
    main()
