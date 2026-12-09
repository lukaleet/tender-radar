"""Check the evaluation's judges on answers whose verdict is known, before they score a variant.

eval/judges/cases.jsonl holds 42 answers Claude wrote to questions of the evaluation set: 24 for
the Correctness judge (field lookups, comparisons and analytics facts, right and wrong, many in
Polish against English facts) and 18 for the ExpectationsGuidelines judge (unanswerable
questions, declined or answered anyway; g15 to g18, added on 9 December 2026 after a judge
failed right refusals in tuning, are two such refusals and their opposites). Each carries the
verdict a sound judge gives. The judges run through eval/scorers.judges(), as the evaluation
runs them, on each candidate system.ai model, twice, and the verdicts go to results.jsonl.

The bar, written before the first run (DR-83): a model is fit to judge when, in each of the two
runs, it gives the case's verdict on at least 23 of the 24 Correctness cases and 13 of the 14
behaviour cases; with g15 to g18, 17 of the 18, one miss allowed as before. Of the models that
pass, the judge is the one with the most agreements over both runs, then the fewest verdicts
that change between runs, then gpt-oss-120b, verified as a judge in 0.18. If none passes, no
judge scores a variant until that is settled and recorded.

Runs from the workstation with the owner's profile; MLflow is not a project dependency:

    uv run --with "mlflow[databricks]==3.18.0" python eval/judges/check.py --profile free-edition
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MODELS = ["gpt-oss-120b", "qwen35-122b-a10b", "llama-4-maverick"]
BAR = {"correctness": (23, 24), "behaviour": (17, 18)}


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def record(case: dict, rows: dict[str, dict]) -> tuple[dict, dict]:
    """The inputs and expectations the evaluation would give the judge for this answer."""
    from eval import scorers

    row = rows[case["row"]]
    exp = scorers.expectations_for(row) if row["category"] != "analytics" else {}
    if case.get("expected_facts"):
        exp["expected_facts"] = case["expected_facts"]
    return {"question": row["question"]}, exp


def judge_once(judge, case, rows, tries: int = 4) -> dict:
    """One verdict. A call that failed for a passing reason, the rate limit or a token that
    could not be refreshed, is tried again, up to four times (scorers.transient, since 9 December
    2026; 3.2a counted such calls as misses); any other failure counts as a disagreement."""
    from eval import scorers

    inputs, exp = record(case, rows)
    for attempt in range(tries):
        try:
            fb = judge(inputs=inputs, outputs=case["answer"], expectations=exp)
            value, rationale = str(fb.value).lower(), fb.rationale or ""
            if fb.error:
                value, rationale = "error", str(fb.error)[:300]
        except Exception as e:
            value, rationale = "error", f"{type(e).__name__}: {str(e)[:300]}"
        if value != "error" or not scorers.transient(rationale) or attempt == tries - 1:
            break
        time.sleep(15 * 2**attempt)
    return {
        "id": case["id"],
        "judge": case["judge"],
        "verdict": case["verdict"],
        "value": value,
        "agree": value == case["verdict"],
        "rationale": rationale,
    }


def _plain(text: str) -> str:
    """The report is a document: a judge's dashes become hyphens there, and stay as given in
    results.jsonl."""
    return text.replace("\u2013", "-").replace("\u2014", "-")


def report(results: list[dict]) -> tuple[str, str | None]:
    lines = [
        "| Model | Run | Correctness | Behaviour | Passes the bar |",
        "| --- | --- | --- | --- | --- |",
    ]
    totals = {}
    for model in MODELS:
        mine = [r for r in results if r["model"] == model]
        if not mine:
            continue
        ok = True
        for run in sorted({r["run"] for r in mine}):
            got = {}
            for kind, (need, of) in BAR.items():
                rows = [r for r in mine if r["run"] == run and r["judge"] == kind]
                got[kind] = sum(r["agree"] for r in rows)
                ok &= got[kind] >= need and len(rows) == of
            lines.append(
                f"| {model} | {run} | {got['correctness']} of {BAR['correctness'][1]} "
                f"| {got['behaviour']} of {BAR['behaviour'][1]} | |"
            )
        by_case = {}
        for r in mine:
            by_case.setdefault(r["id"], set()).add(r["value"])
        flips = sum(len(v) > 1 for v in by_case.values())
        lines[-1] = lines[-1][:-2] + f" {'yes' if ok else 'no'} ({flips} changed between runs) |"
        totals[model] = (ok, sum(r["agree"] for r in mine), -flips, model == "gpt-oss-120b")
    fit = [m for m, t in totals.items() if t[0]]
    chosen = max(fit, key=lambda m: totals[m][1:]) if fit else None
    misses = [
        f"- {r['model']} run {r['run']}, {r['id']}: gave {r['value']}, case says "
        f"{r['verdict']}. {_plain(r['rationale'][:240])}"
        for r in results
        if not r["agree"]
    ]
    text = "\n".join(lines) + "\n\nDisagreements:\n" + ("\n".join(misses) or "none")
    return text + f"\n\nJudge: {chosen or 'none passes the bar'}\n", chosen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True, help="Databricks CLI profile for the judges")
    ap.add_argument("--models", default=",".join(MODELS))
    ap.add_argument("--runs", type=int, default=2)
    args = ap.parse_args()
    os.environ["DATABRICKS_CONFIG_PROFILE"] = args.profile
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    sys.path.insert(0, str(ROOT))
    from eval import scorers

    cases = load(HERE / "cases.jsonl")
    rows = {r["id"]: r for r in load(ROOT / "eval/datasets/eval_set.jsonl")}
    results = []
    for model in args.models.split(","):
        correctness, behaviour = scorers.judges(f"databricks:/system.ai.{model}")
        judge = {"correctness": correctness, "behaviour": behaviour}
        for run in range(1, args.runs + 1):
            with ThreadPoolExecutor(4) as pool:
                done = pool.map(lambda c, j=judge: judge_once(j[c["judge"]], c, rows), cases)
                results += [{"model": model, "run": run} | r for r in done]
            print(
                f"{model} run {run}: {sum(r['agree'] for r in results[-len(cases) :])} of "
                f"{len(cases)} agree",
                flush=True,
            )
    with open(HERE / "results.jsonl", "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    text, _ = report(results)
    (HERE / "report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
