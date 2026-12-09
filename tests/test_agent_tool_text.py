"""What the two SQL tools tell a model about themselves (build plan 2.7 and 3.3, DR-84).

The agent and the Genie Agent choose arguments from these descriptions alone, so the facts
tuning found missing are checked here: the status default follows the period, a buyer is named
in Polish, and the requirements section says what it holds.
"""

import pathlib
import re

from eval.tools.run import sql_comments
from eval.tune import WHAT

TOOLS = pathlib.Path(__file__).resolve().parents[1] / "src/sql/agent_tools"
FIND = (TOOLS / "tenders_find.sql").read_text(encoding="utf-8")
GET = (TOOLS / "tenders_get.sql").read_text(encoding="utf-8")


def test_status_defaults_to_any_for_a_publication_period():
    """Round 3: Genie closed past periods with both dates but left status at open, and each
    question got the few tenders still open (3.3d); round 4: this year's count, a period that
    has not ended, got the open tenders alone (3.3e)."""
    _, params = sql_comments(FIND)
    assert re.search(r"^  status STRING DEFAULT NULL ", FIND, re.M)
    assert "any when published_from or published_to is given" in params["status"]
    assert re.search(
        r"coalesce\(nullif\(trim\(tenders_find\.status\), ''\),\s*CASE WHEN "
        r"nullif\(trim\(tenders_find\.published_from\), ''\) IS NOT NULL\s*"
        r"OR nullif\(trim\(tenders_find\.published_to\), ''\) IS NOT NULL "
        r"THEN 'any' ELSE 'open' END\)",
        FIND,
    )


def test_a_buyer_is_named_in_polish():
    _, params = sql_comments(FIND)
    assert "in Polish" in params["buyer"] and "English" in params["buyer"]


def test_the_requirements_section_names_every_kind_of_requirement():
    """Round 3: asked about joint bids, Genie chose selection_criteria, as nothing said that
    requirements holds them (3.3d)."""
    _, params = sql_comments(GET)
    text = params["sections"].lower()
    for key in WHAT:  # deposit, turnover, ..., joint_bids, award_criterion
        words = key.replace("_", " ").replace("criterion", "criteria")
        assert words in text, f"the sections comment does not name {key}"
