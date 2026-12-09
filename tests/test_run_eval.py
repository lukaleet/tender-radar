"""The evaluation runner (build plan 3.5, DR-86) with no variant, warehouse or MLflow called."""

import json
import math

import pytest

from eval import run_eval as r
from eval import scorers as s

ITEMS = r.load_set()


def test_the_committed_set_is_the_frozen_one():
    assert len(r.frozen_digest()) == 64


def test_a_changed_set_asks_nothing(tmp_path):
    changed = tmp_path / "eval_set.jsonl"
    changed.write_bytes(r.SET.read_bytes() + b"\n")
    with pytest.raises(SystemExit, match="frozen.json"):
        r.frozen_digest(changed)


def test_smoke_and_full_leave_out_the_agent_only_case():
    smoke = r.select(ITEMS, "A", "smoke")
    assert len(smoke) == 10 and all(i["smoke"] for i in smoke)
    full = r.select(ITEMS, "D", "full")
    assert len(full) == 90 and "s01" not in {i["id"] for i in full}
    assert [i["id"] for i in r.select(ITEMS, "B", "full", ["f01", "u01"])] == ["f01", "u01"]


def test_named_tenders_come_from_rows_and_reference_rows_and_are_ted_numbers():
    item = {
        "id": "d1",
        "question": "Czy 833977-2026 jest otwarty?",
        "tenders": ["788502-2026"],
        "expectations": {"tender_ids": ["12-2025"]},
    }
    refs = {"d1": [{"tender_id": "5-2024"}, {"tender_id": "x'; DROP"}]}
    assert r.named_tenders([item], refs) == {"833977-2026", "788502-2026", "12-2025", "5-2024"}


def _got(status="COMPLETED", text="ok"):
    return {
        "status": status,
        "error": None if status == "COMPLETED" else status,
        "text": [text] if status == "COMPLETED" else [],
        "queries": [],
        "seconds": 1.0,
    }


def _ask_all(answers):
    items = [
        {"id": f"r{n}", "category": "unanswerable", "language": "en", "question": f"q{n}"}
        for n in range(len(answers))
    ]
    script = iter(answers)

    def ask(q):
        got = next(script)
        if isinstance(got, Exception):
            raise got
        return got

    written = []
    n = r.ask_all(
        items, ask, {i["id"]: {} for i in items}, {}, "run", written.append, say=lambda m: None
    )
    return n, written


def test_a_failure_between_answers_is_kept_in_order():
    n, written = _ask_all([_got(), _got("FAILED"), _got()])
    assert n == 3 and [x["id"] for x in written] == ["r0", "r1", "r2"]
    assert written[1]["status"] == "FAILED"


def test_three_failures_in_a_row_stop_the_run_unwritten():
    n, written = _ask_all([_got(), _got("FAILED"), _got("TIMEOUT"), _got("FAILED"), _got()])
    assert n == 1 and [x["id"] for x in written] == ["r0"]


def test_a_failure_at_the_end_is_written_and_an_exception_is_a_failed_row():
    n, written = _ask_all([_got(), RuntimeError("HTTP 500")])
    assert n == 2 and written[1]["status"] == "FAILED" and "HTTP 500" in written[1]["error"]


def test_a_line_keeps_the_answer_the_words_and_the_reference_rows():
    item = {"id": "a1", "category": "analytics", "language": "pl", "question": "Ile?"}
    got = _got(text="Dwa przetargi.") | {
        "queries": [
            {
                "description": "",
                "columns": ["n"],
                "rows": [["2"]],
                "sql": "SELECT 2 FROM tender_radar_gold.tenders.mv_tenders",
            }
        ],
        "usage": {"total_tokens": 99},
    }
    line = r.line_for(item, {"category": "analytics"}, [{"n": 2}], got, "run")
    assert line["words"] == "Dwa przetargi." and "| n |" in line["answer"]
    assert line["read"] == ["tender_radar_gold.tenders.mv_tenders"]
    assert line["total_tokens"] == 99 and line["reference_rows"] == [{"n": 2}]
    rec = r.record(line)
    assert rec["inputs"] == {"question": "Ile?"}
    assert set(rec["outputs"]) == {"answer", "words", "status", "seconds", "total_tokens"}


class Frame:
    """The part of evaluate's result table the runner reads (columns and iterrows)."""

    def __init__(self, rows):
        self.rows = rows
        self.columns = sorted({c for row in rows for c in row})

    def iterrows(self):
        for n, row in enumerate(self.rows):
            yield n, {c: row.get(c, math.nan) for c in self.columns}


LINES = [
    {
        "id": "d1",
        "category": "discovery",
        "language": "en",
        "question": "Which?",
        "status": "COMPLETED",
        "seconds": 4.0,
        "error": None,
        "expectations": {"category": "discovery", "expected_tenders": ["1-2026"]},
    },
    {
        "id": "f1",
        "category": "field_lookup",
        "language": "pl",
        "question": "Jakie wadium?",
        "status": "COMPLETED",
        "seconds": 9.0,
        "error": None,
        "expectations": {"category": "field_lookup", "expected_facts": ["x"]},
    },
    {
        "id": "u1",
        "category": "unanswerable",
        "language": "en",
        "question": "Who wins?",
        "status": "FAILED",
        "seconds": None,
        "error": "HTTP 500",
        "expectations": {"category": "unanswerable", "guidelines": ["y"]},
    },
    {
        "id": "f2",
        "category": "field_lookup",
        "language": "en",
        "question": "Deposit?",
        "status": "COMPLETED",
        "seconds": 7.0,
        "error": None,
        "expectations": {"category": "field_lookup", "expected_facts": ["z"]},
    },
]
FRAME = Frame(
    [
        {
            "request": {"question": "Jakie wadium?"},
            "correctness/value": "no",
            "correctness/rationale": "Gives 3,900 PLN, not 39,000.",
            "same_language/value": True,
            "expected_facts/value": math.nan,
            "category/value": "field_lookup",
        },
        {
            "request": json.dumps({"question": "Which?"}),
            "tenders_listed/value": True,
            "tenders_found/value": 1.0,
            "category/value": "discovery",
        },
        {"request": {"question": "Who wins?"}, "latency_s/value": 0.0},
        {
            "request": {"question": "Deposit?"},
            "correctness/error_message": "parse failure",
            "cites_tenders/value": False,
        },
    ]
)


def test_assessments_are_read_by_question_without_the_expectations():
    got = r.read_assessments(FRAME, LINES)
    assert got["f1"]["values"] == {"correctness": "no", "same_language": True}
    assert got["f1"]["rationales"]["correctness"].startswith("Gives 3,900")
    assert got["d1"]["values"] == {"tenders_listed": True, "tenders_found": 1.0}
    assert got["f2"]["errors"] == {"correctness": "parse failure"}


def test_a_row_passes_on_its_one_assessment_and_fails_with_no_answer():
    res = {x["id"]: x for x in r.row_results(LINES, r.read_assessments(FRAME, LINES))}
    assert res["d1"]["passed"] is True and res["d1"]["pass_on"] == "tenders_listed"
    assert res["f1"]["passed"] is False and res["f1"]["rationale"].startswith("Gives")
    assert res["u1"]["passed"] is False  # no answer, whatever the judge
    assert res["f2"]["passed"] is None  # the judge gave no verdict: unscored


def test_metrics_and_report_carry_the_counts_with_intervals():
    res = r.row_results(LINES, r.read_assessments(FRAME, LINES))
    m = r.metrics(res)
    assert (m["pass_all_count"], m["pass_all_of"], m["pass_all_unscored"]) == (1, 3, 1)
    assert m["pass_field_lookup_of"] == 1 and m["answered_count"] == 3
    assert m["median_seconds"] == 7.0 and 0 < m["pass_all_ci_low"] < m["pass_all_ci_high"]
    meta = {
        "run": "A-chat-smoke-x",
        "variant": "A",
        "variant_name": "Genie Agent, Chat mode",
        "subset": "smoke",
        "set_sha256": "d0bdf44b6888e131",
        "commit": "1f09295",
        "judge": s.JUDGE_MODEL,
        "started": "2026-12-09T15:00:00+00:00",
    }
    text = r.report(meta, res)
    assert "| all | 1 | 3 |" in text
    assert "- f1 (field_lookup): correctness no: Gives 3,900" in text
    assert "- u1 (unanswerable): no answer (FAILED: HTTP 500)" in text
    assert "- f2 (field_lookup): no correctness assessment, errors" in text


def test_compare_pairs_the_rows_both_scored():
    a = [
        {"id": i, "category": "c", "passed": p}
        for i, p in [("1", False), ("2", False), ("3", True), ("4", None)]
    ]
    b = [
        {"id": i, "category": "c", "passed": p}
        for i, p in [("1", True), ("2", True), ("3", True), ("4", True)]
    ]
    got = r.comparison(a, b)
    assert got["c"] == got["all"]
    assert (got["c"]["rows"], got["c"]["better"], got["c"]["worse"]) == (3, 2, 0)


def _reference_rows(item):
    """Rows a reference query could return, one value per field the row's checks read."""
    if item["category"] == "discovery":
        return [{"tender_id": "1-2026"}]
    if item["category"] == "analytics":
        fields = s.fact_fields(item["expectations"]["fact"])
        return [{f: ("x" if f in s.LABEL_FIELDS else 1) for f, _ in fields}]
    return None


def test_no_expectation_shares_a_name_with_an_assessment():
    """Expectations come back from MLflow as columns beside the assessments, and the runner
    tells them apart by name."""
    keys, names = set(), {"correctness", "behaviour", "latency_s", "total_tokens"}
    for item in ITEMS:
        exp = s.expectations_for(item, _reference_rows(item), {"9-2024": "1-2026"})
        keys |= set(exp)
        names |= set(s.assess("Przetarg 1-2026 ma 1 ofertę.", exp, lambda n: n, "words"))
    assert keys and names and not keys & names


def test_a_judge_is_retried_only_for_a_passing_failure():
    class Fb:
        def __init__(self, error=None, value="yes"):
            self.error, self.value = error, value

    calls = []

    def judge(script):
        def run(**kw):
            got = script.pop(0)
            calls.append(got)
            if isinstance(got, Exception):
                raise got
            return got

        return run

    fb = s.retrying(judge([Fb("429 REQUEST_LIMIT_EXCEEDED"), Fb()]), wait=0, inputs={})
    assert fb.error is None and len(calls) == 2
    fb = s.retrying(judge([Fb("Failed to parse the judge's reply")]), wait=0)
    assert fb.error.startswith("Failed to parse")
    fb = s.retrying(judge([ValueError("cannot get access token"), Fb()]), wait=0)
    assert fb.value == "yes"
    fb = s.retrying(judge([Fb()]), wait=0, name="behaviour")
    assert fb.name == "behaviour"  # not the built-in judge's own name
    with pytest.raises(KeyError):
        s.retrying(judge([KeyError("x")]), wait=0)


def test_an_unanswered_row_gets_no_judge_and_language_reads_the_words():
    assert s.answered({"answer": "", "status": "TIMEOUT"}) is False
    assert s.answered({"answer": "a"}) and s.answered("a plain answer")
    exp = {"category": "unanswerable", "language": "en"}
    table = "| nazwa_zamawiajacego | wartosc |\n| Gmina Miasta Torunia | zamówienie |"
    words = "The data holds no forecast."
    assert s.assess(f"{words}\n\n{table}", exp, words=words)["same_language"] is True


def test_auto_resume_finds_todays_unfinished_run_only(tmp_path):
    def run(name, sha="s", started="2026-12-09T18:00:00+00:00", answers=True, results=False):
        meta = {"run": name, "set_sha256": sha, "started": started}
        (tmp_path / f"{name}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
        if answers:
            (tmp_path / f"{name}.jsonl").write_text("{}\n", encoding="utf-8")
        if results:
            (tmp_path / f"{name}.results.jsonl").write_text("", encoding="utf-8")

    run("A-chat-full-20261209T1800Z", results=True)  # finished
    run("A-chat-full-20261208T1800Z", started="2026-12-08T18:00:00+00:00")  # yesterday
    run("A-chat-full-20261209T1801Z", sha="other")  # another version of the set
    run("A-agent-full-20261209T1802Z")  # another mode
    assert r.unfinished(tmp_path, "A", "chat", "full", "s", "2026-12-09") is None
    run("A-chat-full-20261209T1803Z")
    got = r.unfinished(tmp_path, "A", "chat", "full", "s", "2026-12-09")
    assert got.name == "A-chat-full-20261209T1803Z.jsonl"
