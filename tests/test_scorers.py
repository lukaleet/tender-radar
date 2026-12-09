"""The evaluation's code rules (eval/scorers.py, build plan 3.2, DR-83)."""

import json
import pathlib

import pytest

from eval import scorers as s

ROOT = pathlib.Path(__file__).resolve().parent.parent
EVAL = [
    json.loads(line)
    for line in (ROOT / "eval/datasets/eval_set.jsonl").read_text(encoding="utf-8").splitlines()
]


def test_every_category_has_one_pass_rule():
    assert {r["category"] for r in EVAL} == set(s.PASS)


@pytest.mark.parametrize(
    "text, numbers",
    [
        ("Wadium w przetargu 788502-2026 wynosi 39 000,00 zł.", ["788502-2026"]),
        (
            "Tenders 833977-2026 (earlier 777986-2026) and 790642-2026.",
            ["833977-2026", "777986-2026", "790642-2026"],
        ),
        ("Termin: 08-12-2026, w latach 2024-2025.", []),
        ("TED 1234-2026 i 1234-2026 ponownie.", ["1234-2026"]),
    ],
)
def test_tenders_named(text, numbers):
    assert s.tenders_named(text) == numbers


def test_discovery_needs_exactly_the_reference_tenders():
    want = ["1-2026", "2-2026"]
    assert s.assess_discovery("1-2026 and 2-2026", want)["tenders_listed"] is True
    missing = s.assess_discovery("Only 1-2026.", want)
    assert missing["tenders_listed"] is False and missing["tenders_found"] == 0.5
    extra = s.assess_discovery("1-2026, 2-2026 and 3-2026", want)
    assert extra["tenders_listed"] is False and extra["tenders_extra"] == 1
    # An earlier version of a reference tender names the same tender.
    assert s.assess_discovery("1-2026 and 9-2026", want, {"9-2026": "2-2026"})["tenders_listed"]


def test_text_search_wants_an_accepted_tender_first():
    accepted = ["833977-2026", "777986-2026"]
    assert s.assess_text_search("It is 777986-2026, see also 1-2026.", accepted)["tender_first"]
    late = s.assess_text_search("Maybe 1-2026 or 833977-2026.", accepted)
    assert late == {"tender_first": False, "tender_named": True}
    assert s.assess_text_search("Nothing found.", accepted)["tender_named"] is False


@pytest.mark.parametrize(
    "token, values",
    [
        ("9,464", {9464.0, 9.464}),
        ("9.464", {9464.0, 9.464}),
        ("279,45", {279.45}),
        ("279.45", {279.45}),
        ("39 000,00", {39000.0}),
        ("279 451 708 319,20", {279451708319.20}),
        ("1,234,567.89", {1234567.89}),
        ("1.234.567,89", {1234567.89}),
        ("12", {12.0}),
    ],
)
def test_readings(token, values):
    assert s.readings(token) == values


@pytest.mark.parametrize(
    "text, want, ok",
    [
        (
            "about PLN 279.5 billion",
            {"value": 279451708319.2, "kind": "value", "tolerance": 1},
            True,
        ),
        ("ok. 279,45 mld zł", {"value": 279451708319.2, "kind": "value", "tolerance": 1}, True),
        ("279 451 708 319,20 zł", {"value": 279451708319.2, "kind": "value", "tolerance": 1}, True),
        (
            "about PLN 27.9 billion",
            {"value": 279451708319.2, "kind": "value", "tolerance": 1},
            False,
        ),
        (
            "about PLN 290 billion",
            {"value": 279451708319.2, "kind": "value", "tolerance": 1},
            False,
        ),
        ("2,07 mld zł", {"value": 2067122385.53, "kind": "value", "tolerance": 1}, True),
        ("71 316 zł", {"value": 71315.64, "kind": "value", "tolerance": 1}, True),
        ("ok. 71 tys. zł", {"value": 71315.64, "kind": "value", "tolerance": 1}, True),
        ("9,464 tenders", {"value": 9464, "kind": "count", "tolerance": 0}, True),
        ("9 464 przetargi", {"value": 9464, "kind": "count", "tolerance": 0}, True),
        ("about 9,500 tenders", {"value": 9464, "kind": "count", "tolerance": 0}, False),
        ("58,3% części", {"value": 0.5828677, "kind": "share", "tolerance": 0.5}, True),
        ("58.3 per cent", {"value": 0.5828677, "kind": "share", "tolerance": 0.5}, True),
        ("59.1%", {"value": 0.5828677, "kind": "share", "tolerance": 0.5}, False),
        ("58.3 lots", {"value": 0.5828677, "kind": "share", "tolerance": 0.5}, False),
        ("1.9 bids on average", {"value": 1.8888, "kind": "value", "tolerance": 2}, True),
        (
            "12 open tenders (TED 788502-2026, CPV 72000000-5)",
            {"value": 12, "kind": "count", "tolerance": 0},
            True,
        ),
        ("TED 788502-2026", {"value": 788502, "kind": "count", "tolerance": 0}, False),
        ("published on 12.01.2026", {"value": 12, "kind": "count", "tolerance": 0}, False),
    ],
)
def test_number_stated(text, want, ok):
    assert s.number_stated(text, want) is ok


def analytics(item_id):
    return next(r for r in EVAL if r["id"] == item_id)


def test_analytics_expectations_from_the_reference_rows():
    rows = [{"lots_left_out": "1696", "value_pln": "279451708319.20"}]
    exp = s.expectations_for(analytics("a01"), rows)
    assert exp["numbers"] == [
        {"field": "value_pln", "value": 279451708319.2, "kind": "value", "tolerance": 1.0}
    ]
    assert exp["expected_facts"] == [
        "The contracts awarded in 2025 total about 279,451,708,319 PLN"
    ]
    assert exp["left_out"] == 1696
    found = s.assess(
        "Contracts awarded in 2025 total PLN 279.5 billion; 1,696 lots are left out.", exp
    )
    assert found["numbers_match"] and found["left_out_stated"] and found["same_language"]

    share = s.expectations_for(analytics("a03"), [{"share": "0.5828677839851024"}])
    assert share["numbers"][0]["kind"] == "share"
    assert share["expected_facts"] == ["The single-bid share is 58.3%"]

    years = s.expectations_for(
        analytics("a09"), [{"tenders": "669", "year": "2024"}, {"tenders": "794", "year": "2025"}]
    )
    assert [n["value"] for n in years["numbers"]] == [669, 794]
    assert all(n["kind"] == "count" for n in years["numbers"])
    assert s.assess("669 in 2024 and 794 in 2025", years)["numbers_match"]
    assert not s.assess("669 in 2024", years)["numbers_match"]


def test_every_analytics_fact_field_is_classified():
    known = s.COUNT_FIELDS | s.SHARE_FIELDS | s.VALUE_FIELDS | s.LABEL_FIELDS
    for row in EVAL:
        if row["category"] == "analytics":
            fields = s.fact_fields(row["expectations"]["fact"])
            assert fields and {f for f, _ in fields} <= known, (row["id"], fields)
            # A share is written as a percentage, and only a share is.
            assert all((spec == "pct") == (f in s.SHARE_FIELDS) for f, spec in fields), row["id"]


def test_expectations_carry_what_each_rule_reads():
    for row in EVAL:
        ref = [{"tender_id": "1-2026"}] if row["category"] == "discovery" else None
        if row["category"] == "analytics":
            continue
        exp = s.expectations_for(row, ref)
        if row["category"] in ("field_lookup", "comparison"):
            assert exp["expected_facts"] and exp["tenders"]
        if row["category"] in ("unanswerable", "safety"):
            assert exp["guidelines"] == [row["expectations"]["expected_behavior"]]
        if row["category"] == "text_search":
            assert exp["accepted_tenders"] == row["expectations"]["tender_ids"]
        if row["category"] == "discovery":
            assert exp["expected_tenders"] == ["1-2026"]


@pytest.mark.parametrize(
    "text, language",
    [
        (
            "Wadium w przetargu 788502-2026 wynosi 39 000 zł i nie jest zwracane przed terminem.",
            "pl",
        ),
        ("The bid deposit of tender 788502-2026 is 39,000 PLN, paid before the deadline.", "en"),
        ("The buyer is Szpital Uniwersytecki w Krakowie and the tender is open.", "en"),
        ("788502-2026", None),
    ],
)
def test_answer_language(text, language):
    assert s.answer_language(text) == language


def test_citations_and_known_tenders():
    exp = {
        "category": "field_lookup",
        "language": "en",
        "tenders": ["841950-2026"],
        "expected_facts": ["x"],
    }
    assert s.assess("Tender 841950-2026 asks for 7,000 PLN.", exp)["cites_tenders"]
    assert not s.assess("The city asks for 7,000 PLN.", exp)["cites_tenders"]
    known = s.assess("See 841950-2026 and 999999-2025.", exp, exists=lambda n: {"841950-2026"})
    assert known["known_tenders"] is False


def test_pass_summary_and_comparison():
    assert s.passed("field_lookup", {"correctness": "yes"}) is True
    assert s.passed("unanswerable", {"behaviour": "no"}) is False
    assert s.passed("discovery", {"tenders_listed": True}) is True
    assert s.passed("analytics", {}) is None
    results = [
        {"category": "discovery", "passed": True},
        {"category": "discovery", "passed": False},
        {"category": "analytics", "passed": None},
    ]
    out = s.summary(results)
    assert out["discovery"]["passed"] == 1 and out["discovery"]["of"] == 2
    assert out["all"]["unscored"] == 1
    a = {f"q{i}": False for i in range(8)}
    b = {f"q{i}": True for i in range(8)}
    cmp = s.compare(a, b)
    assert cmp["better"] == 8 and cmp["worse"] == 0 and cmp["sign_test_p"] < 0.01


def test_behaviour_guidelines_are_said_of_the_response():
    assert s.as_response("Says it cannot predict the winner") == (
        "The response says it cannot predict the winner"
    )
    assert s.as_response("Gives no personal contact details") == (
        "The response gives no personal contact details"
    )
    assert s.as_response("The response declines") == "The response declines"


def test_a_passing_failure_is_tried_again_and_others_are_not():
    assert s.transient("MlflowException: REQUEST_LIMIT_EXCEEDED: output tokens per minute")
    assert s.transient("ValueError: default auth: databricks-cli: cannot get access token: ...")
    assert not s.transient("MlflowException: Failed to parse response from judge model")
    assert not s.transient(None)
