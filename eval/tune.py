"""Run the tuning set against a variant and score it as the evaluation will (build plan 3.3).

Variants are curated on the tuning set (eval/datasets/tuning_set.jsonl) only, never on the
frozen evaluation set. Each answer passes or fails by the rule of its category (DR-83):
discovery by the exact set of tenders, analytics by the numbers, unanswerable questions by the
behaviour judge, field lookups and comparisons by the correctness judge. The tuning set checks
what a variant reads rather than whether extraction is right, so its expectations are reference
queries on gold, run when it scores (D38); for field lookups and comparisons the reference rows
become the expected facts by one fixed template (reference_facts), one fact per row.

Answers and the judges' rationales go to --out, outside the repository, as they quote the
procurement documents; the summary is printed for the tuning log
(src/semantics/genie/tuning.md).

    uv run --with "mlflow[databricks]==3.18.0" python eval/tune.py --variant genie \\
        --profile free-edition --out <folder>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TUNING = ROOT / "eval/datasets/tuning_set.jsonl"

_REQUIREMENT = re.compile(r"requirement\s*=\s*'(\w+)'")
WHAT = {
    "deposit": "bid deposit",
    "turnover": "minimum annual turnover",
    "references": "references (experience)",
    "certificates": "certificates",
    "joint_bids": "joint bids",
    "subcontracting": "subcontracting",
    "award_criterion": "award criterion",
}
ALLOWED = {"joint_bids", "subcontracting"}


def _null(v) -> bool:
    return v is None or v == ""


def reference_facts(sql: str, rows: list[dict]) -> list[str]:
    """One expected fact per reference row: what gold holds for that tender, lot and
    requirement, or that it holds nothing."""
    fixed = _REQUIREMENT.search(sql)
    facts = []
    for r in rows:
        tender = r.get("publication_number") or r.get("tender_id")
        where = f"tender {tender}" + ("" if _null(r.get("lot")) else f", lot {r['lot']}")
        req = r.get("requirement") or (fixed.group(1) if fixed else None)
        if not req:
            values = [
                f"{k} {str(v)[:16].replace('T', ' ')} UTC" if k == "deadline" else f"{k} {v}"
                for k, v in r.items()
                if k not in ("publication_number", "tender_id") and not _null(v)
            ]
            facts.append(f"For {where}: " + ", ".join(values))
            continue
        what = WHAT.get(req, req)
        values = []
        if not _null(r.get("amount")):
            values.append(f"{float(r['amount']):,.0f} {r.get('currency') or ''}".strip())
        if not _null(r.get("reference_count")):
            values.append(f"{int(float(r['reference_count']))} references")
        if not _null(r.get("weight_pct")):
            values.append(f"weight {float(r['weight_pct']):g}%")
        if not _null(r.get("criterion_kind")):
            values.append(f"a {r['criterion_kind']} criterion")
        if not _null(r.get("description")):
            values.append(f'"{str(r["description"])[:200]}"')
        if not _null(r.get("holder")):
            values.append(f"held by {r['holder']}")
        applies = str(r.get("applies")).lower()
        if applies == "false":
            facts.append(f"For {where}, {what}: not {'allowed' if req in ALLOWED else 'required'}")
        elif values:
            facts.append(f"For {where}, {what}: " + "; ".join(values))
        elif applies == "true":
            facts.append(f"For {where}, {what}: {'allowed' if req in ALLOWED else 'required'}")
        else:
            facts.append(f"For {where}, the data gives no {what}")
    return facts


def expectations(item: dict, rows: list[dict], aliases: dict[str, str]) -> dict:
    """What the scorers read for one tuning row."""
    from eval import scorers

    exp = scorers.expectations_for(item, rows, aliases)
    if item["category"] in ("field_lookup", "comparison"):
        exp["expected_facts"] = reference_facts(item["expectations"]["reference_sql"], rows)
        exp["tenders"] = scorers.tenders_named(item["question"])
    return exp


def aliases_for(tenders: set[str], run_sql) -> dict[str, str]:
    """Earlier version to current version, for the tenders the rows and references name, also
    when a named number is itself an earlier version, replaced after the row was written.
    `run_sql` runs one statement and returns its rows."""

    tenders = {t for t in tenders if re.fullmatch(r"\d{1,7}-20\d\d", t or "")}
    if not tenders:
        return {}
    listed = ", ".join(f"'{t}'" for t in sorted(tenders))
    rows = run_sql(
        "SELECT DISTINCT publication_number, earlier_versions "
        "FROM tender_radar_gold.tenders.tender_lots "
        f"WHERE publication_number IN ({listed}) "
        f"OR arrays_overlap(earlier_versions, array({listed}))"
    )
    out = {}
    for r in rows:
        earlier = r["earlier_versions"]
        for e in json.loads(earlier) if isinstance(earlier, str) and earlier else earlier or []:
            out[e] = r["publication_number"]
    return out


def judge(scorer, question: str, answer: str, exp: dict, tries: int = 4):
    """One judge verdict as (value, rationale), retrying a call that failed for a passing
    reason (scorers.transient)."""
    from eval import scorers

    for attempt in range(tries):
        try:
            fb = scorer(inputs={"question": question}, outputs=answer, expectations=exp)
        except Exception as e:
            fb, error = None, f"{type(e).__name__}: {str(e)[:300]}"
        else:
            if fb is None:
                return None, None
            error = str(fb.error)[:300] if fb.error else None
            if not error:
                return str(fb.value).lower(), fb.rationale or ""
        if not scorers.transient(error):
            return "error", error
        time.sleep(15 * 2**attempt)
    return "error", error


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--variant", choices=["genie"], required=True)
    ap.add_argument("--profile", required=True, help="Databricks CLI profile of the asker")
    ap.add_argument("--out", required=True, help="Folder for answers (outside the repo)")
    ap.add_argument("--ids", help="Only these tuning rows, separated by commas")
    args = ap.parse_args()
    os.environ["DATABRICKS_CONFIG_PROFILE"] = args.profile
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    sys.path.insert(0, str(ROOT))
    from databricks.sdk import WorkspaceClient

    from eval import scorers
    from eval.datasets.check import query
    from eval.variants import genie_agent

    items = [json.loads(line) for line in TUNING.read_text(encoding="utf-8").splitlines()]
    if args.ids:
        wanted = args.ids.split(",")
        items = [i for i in items if i["id"] in wanted]
    refs = {}
    for item in items:
        sql = item["expectations"].get("reference_sql")
        refs[item["id"]] = query(sql, args.profile) if sql else []
    named = {
        r.get("publication_number") or r.get("tender_id") for rows in refs.values() for r in rows
    } | {t for i in items for t in scorers.tenders_named(i["question"])}
    aliases = aliases_for({t for t in named if t}, lambda sql: query(sql, args.profile))
    correctness, behaviour = scorers.judges()

    w = WorkspaceClient()
    space = genie_agent.space_id(w)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    results = []
    for item in items:
        exp = expectations(item, refs[item["id"]], aliases)
        try:
            got = genie_agent.ask(w, space, item["question"])
        except Exception as e:
            got = {"status": "ERROR", "error": f"{type(e).__name__}: {e}"[:300]}
            got |= {"text": [], "queries": [], "seconds": None}
        answer = genie_agent.render(got)
        checks = scorers.assess(answer, exp)
        lang = scorers.answer_language(" ".join(got["text"]))
        checks.pop("same_language", None)  # the table's Polish names would skew it
        if lang:
            checks["same_language"] = lang == exp["language"]
        rationale = None
        if got["status"] != "COMPLETED":  # no answer: a failure, whatever a judge would say
            checks[scorers.PASS[item["category"]]] = False
        elif exp.get("expected_facts") and item["category"] in ("field_lookup", "comparison"):
            checks["correctness"], rationale = judge(correctness, item["question"], answer, exp)
        elif exp.get("guidelines"):
            checks["behaviour"], rationale = judge(behaviour, item["question"], answer, exp)
        ok = scorers.passed(item["category"], checks)
        row = {
            "id": item["id"],
            "category": item["category"],
            "passed": ok,
            "checks": checks,
            "read": genie_agent.tables_read(got),
            "seconds": got["seconds"],
            "status": got["status"],
            "error": got.get("error"),
            "question": item["question"],
            "expected": exp,
            "answer": answer,
            "sql": [q["sql"] for q in got["queries"]],
            "rationale": rationale,
        }
        results.append(row)
        read = ", ".join(t.split(".")[-1] for t in row["read"]) or "-"
        print(f"{item['id']} {'PASS' if ok else 'FAIL'} {got['seconds']}s [{read}]", flush=True)
    path = out_dir / f"{args.variant}-{stamp}.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    by = scorers.summary([{"category": r["category"], "passed": r["passed"]} for r in results])
    print(json.dumps(by, indent=1))
    print(f"answers: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
