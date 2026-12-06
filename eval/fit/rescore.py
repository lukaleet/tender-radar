"""Score the labelled notices with the fit instructions in the working tree (DR-65).

Sends the input each labelled notice was first scored with (silver fit_score_log) to the model with
the instructions now in src/jobs/fit_scoring.sql, through ai_query on the SQL warehouse, and adds
the answers to eval/fit/answers.csv under the new prompt version. Nothing is written to the log or
to gold, so a prompt is measured before the job runs it. The prompt CTE and the ai_query settings
are taken from the job's SQL file, so both send the same request.

    uv run python eval/fit/rescore.py --profile free-edition
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JOB_SQL = ROOT / "src/jobs/fit_scoring.sql"
LABELS = ROOT / "eval/labels/fit.jsonl"
ANSWERS = ROOT / "eval/fit/answers.csv"
FIRST_PROMPT = "7d6643dfe2fc"
FIELDS = ["publication_number", "fit", "profile_version", "prompt_version", "model"]


def build_sql(job_sql: str, numbers: list[str], model: str) -> str:
    prompt = re.search(r"\nprompt AS \(\n(.*?)\n\),\nopen_target AS \(", job_sql, re.S)
    response_format = re.search(r"^\s*responseFormat => '.*',$", job_sql, re.M)
    parameters = re.search(r"^\s*modelParameters => .*,$", job_sql, re.M)
    if not (prompt and response_format and parameters):
        raise SystemExit("fit_scoring.sql has changed shape: update rescore.py")
    if not re.fullmatch(r"[\w.-]+", model) or not all(
        re.fullmatch(r"\d+-\d{4}", n) for n in numbers
    ):
        raise SystemExit("unexpected model name or publication number")
    in_list = ", ".join(f"'{n}'" for n in numbers)
    return f"""WITH profile AS (
  SELECT profile_text, profile_version FROM tender_radar_gold.tenders.company_profile
),
prompt AS (
{prompt.group(1)}
),
inputs AS (
  SELECT publication_number, max_by(input_text, scored_at) AS notice_text
  FROM tender_radar_silver.tenders.fit_score_log
  WHERE error IS NULL AND prompt_version = '{FIRST_PROMPT}' AND publication_number IN ({in_list})
  GROUP BY publication_number
),
answers AS (
  SELECT i.publication_number, p.profile_version, q.prompt_version,
    ai_query(
      '{model}',
      concat(q.instructions, '\\n\\n# Company profile\\n', p.profile_text,
        '\\n\\n# Tender notice\\n', i.notice_text),
{response_format.group(0)}
{parameters.group(0)}
      failOnError => false
    ) AS r
  FROM inputs i CROSS JOIN profile p CROSS JOIN prompt q
)
SELECT publication_number,
  from_json(r.result, 'STRUCT<fit STRING, reason STRING>').fit AS fit,
  from_json(r.result, 'STRUCT<fit STRING, reason STRING>').reason AS reason,
  r.errorMessage AS error, profile_version, prompt_version, '{model}' AS model
FROM answers
ORDER BY publication_number
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True, help="Databricks CLI profile")
    ap.add_argument("--model", default="system.ai.qwen35-122b-a10b")
    ap.add_argument("--reasons", type=Path, help="also write the answers with reasons to this file")
    ap.add_argument("--only", nargs="+", help="score only these notices, for example a failed one")
    args = ap.parse_args()

    labels = [json.loads(line) for line in LABELS.read_text().splitlines()]
    numbers = sorted({row["publication_number"] for row in labels})
    if args.only:
        numbers = sorted(set(numbers) & set(args.only))
    sql = build_sql(JOB_SQL.read_text(), numbers, args.model)
    with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as f:
        f.write(sql)
    out = subprocess.run(
        [
            "databricks",
            "experimental",
            "aitools",
            "tools",
            "query",
            "--file",
            f.name,
            "--output",
            "json",
            "--profile",
            args.profile,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    Path(f.name).unlink()
    if out.returncode != 0:
        print(out.stderr, file=sys.stderr)
        return 1
    rows = json.loads(out.stdout)
    if args.reasons:
        args.reasons.write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    good = [
        r
        for r in rows
        if not r.get("error") and r.get("fit") in ("strong", "possible", "weak", "none")
    ]
    versions = {(r["profile_version"], r["prompt_version"]) for r in rows}
    if len(versions) != 1 or {v[0] for v in versions} != {labels[0]["profile_version"]}:
        print(f"The profile changed since labelling: {versions}", file=sys.stderr)
        return 1

    # Keep every good answer, one per notice and prompt version, so a failed call is retried alone.
    with ANSWERS.open() as f:
        merged = {(r["publication_number"], r["prompt_version"]): r for r in csv.DictReader(f)}
    for r in good:
        merged[(r["publication_number"], r["prompt_version"])] = r
    with ANSWERS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        for key in sorted(merged, key=lambda k: (k[1] != FIRST_PROMPT, k[1], k[0])):
            w.writerow({k: merged[key][k] for k in FIELDS})
    failed = sorted(
        {r["publication_number"] for r in rows} - {r["publication_number"] for r in good}
    )
    missing = sorted(set(numbers) - {r["publication_number"] for r in rows})
    print(f"{len(good)} answers with prompt {rows[0]['prompt_version']} saved to {ANSWERS.name}")
    if failed or missing:
        print(f"Failed: {failed}, no input: {missing}. Run again with --only.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
