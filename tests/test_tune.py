"""The tuning runner's facts and the Genie answer as the scorers read it (build plan 3.3)."""

from eval.tune import reference_facts
from eval.variants import genie_agent

SQL = (
    "SELECT publication_number, requirement, applies, lot, amount, currency, description "
    "FROM tender_radar_gold.tenders.tender_requirements WHERE publication_number = '1-2026'"
)


def test_a_row_with_nothing_says_the_data_gives_nothing():
    rows = [{"publication_number": "1-2026", "requirement": "deposit", "amount": "", "lot": ""}]
    assert reference_facts(SQL, rows) == ["For tender 1-2026, the data gives no bid deposit"]


def test_amounts_counts_weights_and_text_are_facts():
    rows = [
        {
            "publication_number": "1-2026",
            "requirement": "references",
            "applies": "true",
            "lot": "2",
            "amount": "4000000.0",
            "currency": "PLN",
            "reference_count": "2",
            "description": "wdrożenie systemu",
        }
    ]
    assert reference_facts(SQL, rows) == [
        "For tender 1-2026, lot 2, references (experience): 4,000,000 PLN; 2 references; "
        '"wdrożenie systemu"'
    ]


def test_the_requirement_comes_from_the_query_when_the_rows_lack_it():
    sql = "SELECT publication_number, weight_pct FROM t WHERE requirement = 'award_criterion'"
    rows = [{"publication_number": "1-2026", "weight_pct": "60.0", "criterion_kind": "price"}]
    assert reference_facts(sql, rows) == [
        "For tender 1-2026, award criterion: weight 60%; a price criterion"
    ]


def test_false_reads_as_not_allowed_or_not_required():
    rows = [
        {"publication_number": "1-2026", "requirement": "joint_bids", "applies": "false"},
        {"publication_number": "2-2026", "requirement": "turnover", "applies": "false"},
        {"publication_number": "3-2026", "requirement": "joint_bids", "applies": "true"},
    ]
    assert reference_facts(SQL, rows) == [
        "For tender 1-2026, joint bids: not allowed",
        "For tender 2-2026, minimum annual turnover: not required",
        "For tender 3-2026, joint bids: allowed",
    ]


def test_a_row_that_is_no_requirement_lists_its_values():
    sql = "SELECT DISTINCT publication_number, deadline FROM t"
    rows = [{"publication_number": "1-2026", "deadline": "2026-12-21T09:00:00.000Z"}]
    assert reference_facts(sql, rows) == ["For tender 1-2026: deadline 2026-12-21 09:00 UTC"]


def test_the_answer_is_the_text_then_the_table():
    result = {
        "text": ["Two tenders."],
        "queries": [
            {
                "sql": "SELECT * FROM `tender_radar_gold`.`agent`.`tenders_find`(cpv => '72')",
                "description": "",
                "columns": ["tender_id", "title"],
                "rows": [["1-2026", "a | b"], ["2-2026", "x" * 500]],
            }
        ],
    }
    text = genie_agent.render(result)
    assert text.startswith("Two tenders.\n\n| tender_id | title |")
    assert "| 1-2026 | a / b |" in text
    assert "x" * (genie_agent.MAX_CELL - 3) + "..." in text
    assert genie_agent.tables_read(result) == ["tender_radar_gold.agent.tenders_find"]


def test_a_long_result_says_how_many_rows_it_leaves_out():
    rows = [[str(i)] for i in range(genie_agent.MAX_ROWS + 5)]
    query = {"sql": "", "description": "", "columns": ["n"], "rows": rows}
    result = {"text": [], "queries": [query]}
    assert genie_agent.render(result).endswith("(5 more rows)")


def test_no_answer_shows_the_error():
    result = {"text": [], "queries": [], "error": "BAD_REQUEST"}
    assert genie_agent.render(result) == "(Genie gave no answer: BAD_REQUEST)"
