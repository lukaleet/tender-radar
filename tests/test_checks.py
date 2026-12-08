"""The component checks as MLflow scorers (eval/checks.py, DR-72): the scorers' assessments must
add up to the metrics, and the metrics must be the numbers the scripts' own reports print."""

import json
import re

import pytest

from eval import checks
from eval.extraction import score as extraction
from eval.fit import score as fit
from tests.test_extraction_score import as_extraction, labels, row, wrapped


def summed(run: dict, name: str, where=lambda rec: True) -> int:
    assess = checks.ASSESS[run["check"]]
    return sum(
        assess(r["inputs"], r["outputs"], r["expectations"])[name] is True
        for r in run["records"]
        if where(r)
    )


def test_fit_assessments_match_the_metrics_and_the_report():
    runs = checks.plan(["fit"])
    assert [r["version"] for r in runs] == list(fit.by_prompt(fit.load()[1]))
    for run in runs:
        assert len(run["records"]) == 60
        for part in ("sample", "holdout"):
            m = run["metrics"]
            in_part = lambda r, p=part: r["inputs"]["set"] == p  # noqa: E731
            assert summed(run, "same_level", in_part) == m[f"{part}_same_level_count"]
            assert summed(run, "within_one_level", in_part) == m[f"{part}_within_one_level_count"]
            line = (
                f"- Same level as the label: {m[f'{part}_same_level_count']} of "
                f"{m[f'{part}_same_level_of']} ("
            )
            assert line in run["report"], (run["version"], part)


def test_fit_later_prompt_is_paired_against_the_first():
    first, later = checks.plan(["fit"])
    assert "holdout_against_first_sign_test_p" not in first["metrics"]
    m = later["metrics"]
    p = f"exact sign test p = {m['holdout_against_first_sign_test_p']:.3f}"
    assert p in later["report"]
    assert later["tags"]["tuned_on"] == "sample"


def test_tools_assessments_match_the_metrics_and_the_report():
    runs = checks.plan(["tools"])
    # One run per model and description variant in the saved answers.
    _, tools, _ = checks.modules()
    answers = tools.ANSWERS.read_text().splitlines()
    pairs = {(a["model"], a["variant"]) for a in map(json.loads, answers)}
    assert len(runs) == len(pairs) >= 12
    for run in runs:
        m = run["metrics"]
        assert summed(run, "right_tool") == m["right_tool_count"]
        assert summed(run, "right_tool_and_arguments") == m["right_tool_and_arguments_count"]
        model, variant = run["params"]["model"], run["params"]["variant"]
        cells = re.search(
            rf"\| {re.escape(model)} \| {variant} \| (\d+) of (\d+).*?\| (\d+) of", run["report"]
        )
        assert cells, run["name"]
        assert int(cells.group(1)) == m["right_tool_count"]
        assert int(cells.group(2)) == m["right_tool_of"]
        assert int(cells.group(3)) == m["right_tool_and_arguments_count"]


def perfect_rows(docs, version="v1", at="2026-12-08T09:00:00Z"):
    return [
        extraction.prepare(row(d, wrapped(as_extraction(d)), version=version, at=at)) for d in docs
    ]


def test_a_perfect_extraction_scores_every_rule_right():
    docs = labels()
    (run,) = checks.extraction_runs(docs, perfect_rows(docs), "swz")
    assert run["tags"]["headline"] == "true"
    for rec in run["records"]:
        assessed = checks.extraction_assess(rec["inputs"], rec["outputs"], rec["expectations"])
        assert all(assessed.values()), rec["inputs"]
    m = run["metrics"]
    assert m["gate_fields_right_count"] == m["gate_fields_right_of"] == 35 * len(extraction.GATE)


def test_extraction_metrics_match_the_report():
    docs = labels()
    rows = perfect_rows(docs)
    broken = json.loads(json.dumps(rows[0]))
    broken["error"] = "made up"
    rows[0] = broken
    (run,) = checks.extraction_runs(docs, rows, "notice")
    assert run["tags"]["headline"] == "false"
    for f in extraction.FIELDS:
        right = summed(run, f)
        assert right == run["metrics"][f"{f}_right_count"]
        assert f"| {f}" in run["report"]
        assert f"{right} of 35 (" in run["report"].split(f"| {f}", 1)[1].split("\n", 1)[0]


def test_an_incomplete_extraction_version_waits_for_every_document():
    docs = labels()
    rows = perfect_rows(docs)[:-1]
    assert checks.extraction_runs(docs, rows, "swz") == []


def test_a_later_version_is_paired_against_the_headline():
    docs = labels()
    rows = perfect_rows(docs) + perfect_rows(docs, version="v2", at="2026-12-09T09:00:00Z")
    first, later = checks.extraction_runs(docs, rows, "swz")
    assert first["tags"]["headline"] == "true" and later["tags"]["headline"] == "false"
    assert later["metrics"]["award_criteria_against_headline_better"] == 0
    assert "award_criteria_against_headline_sign_test_p" not in first["metrics"]


def test_the_digest_follows_the_answers():
    a = checks.plan(["fit"])
    b = checks.plan(["fit"])
    assert [r["digest"] for r in a] == [r["digest"] for r in b]
    changed = json.loads(json.dumps(a[0]["records"]))
    changed[0]["outputs"]["fit"] = "none" if changed[0]["outputs"]["fit"] != "none" else "weak"
    assert checks.digest(changed, "x") != checks.digest(a[0]["records"], "x")


def test_unknown_checks_are_refused():
    with pytest.raises(ValueError):
        checks.main(["--checks", "fit,typo", "--dry-run"])


def test_the_search_for_a_logged_run_quotes_its_tag_keys():
    # The tracking server refuses tags.check bare: "Could not parse search filter" (2.8a).
    run = {"check": "fit", "version": "7d6643dfe2fc", "digest": "223d88106f57"}
    assert checks.logged_filter(run) == (
        "tags.`check` = 'fit' AND tags.`version` = '7d6643dfe2fc' "
        "AND tags.`digest` = '223d88106f57'"
    )


# --- The evaluation's judges against known verdicts (eval/judges, DR-83) ----------------------


def judge_cases():
    judges = checks.judges_module()
    return judges, judges.load(judges.HERE / "cases.jsonl")


def test_judge_cases_fit_the_bar_and_the_set():
    judges, cases = judge_cases()
    rows = {
        json.loads(line)["id"]: json.loads(line)
        for line in (judges.ROOT / "eval/datasets/eval_set.jsonl").read_text().splitlines()
    }
    assert len({c["id"] for c in cases}) == len(cases)
    for kind, (_, of) in judges.BAR.items():
        mine = [c for c in cases if c["judge"] == kind]
        assert len(mine) == of
        assert {c["verdict"] for c in mine} == {"yes", "no"}
    for c in cases:
        category = rows[c["row"]]["category"]
        if c["judge"] == "behaviour":
            assert category == "unanswerable", c["id"]
        else:
            assert category in ("field_lookup", "comparison", "analytics"), c["id"]
            assert (category == "analytics") == bool(c.get("expected_facts")), c["id"]


def fake_results(cases, model, wrong=()):
    flip = {"yes": "no", "no": "yes"}
    out = []
    for run in (1, 2):
        for c in cases:
            value = flip[c["verdict"]] if c["id"] in wrong else c["verdict"]
            out.append(
                {
                    "model": model,
                    "run": run,
                    "id": c["id"],
                    "judge": c["judge"],
                    "verdict": c["verdict"],
                    "value": value,
                    "agree": value == c["verdict"],
                    "rationale": "",
                }
            )
    return out


def test_judge_runs_add_up_and_the_bar_chooses():
    judges, cases = judge_cases()
    results = fake_results(cases, "gpt-oss-120b", wrong={"j01", "j02"})
    results += fake_results(cases, "qwen35-122b-a10b", wrong={"j01"})
    runs = checks.judges_runs(cases, results)
    assert [r["version"] for r in runs] == ["gpt-oss-120b", "qwen35-122b-a10b"]
    for run in runs:
        for n in (1, 2):

            def where(rec, n=n):
                return rec["outputs"]["run"] == n and rec["inputs"]["judge"] == "correctness"

            assert (
                summed(run, "agrees", where) == run["metrics"][f"run{n}_correctness_agrees_count"]
            )
    # Two misses of 24 fail the bar; one passes, so qwen is chosen.
    assert {r["version"]: r["tags"]["chosen"] for r in runs} == {
        "gpt-oss-120b": "false",
        "qwen35-122b-a10b": "true",
    }
    _, chosen = judges.report(
        fake_results(cases, "gpt-oss-120b") + fake_results(cases, "llama-4-maverick")
    )
    assert chosen == "gpt-oss-120b"  # a tie goes to the judge verified in 0.18
