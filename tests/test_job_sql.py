"""Checks on the SQL files that job SQL file tasks run, and on the profile the pipeline loads.

A SQL file task splits its file at every semicolon, even inside comments and string
literals, so a semicolon anywhere but at the end of a statement breaks the task (2.5c).
Gold company_profile keeps the sections of docs/company-profile.md whose headings start with
"Profile" or "References" and nothing else (src/pipeline/gold/company_profile.sql).
"""

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TASK_SQL = sorted(
    [
        *ROOT.glob("src/semantics/*.sql"),
        *ROOT.glob("src/jobs/*.sql"),
        *ROOT.glob("src/sql/**/*.sql"),
    ]
)
AGENT_TOOLS = ROOT / "src" / "sql" / "agent_tools"


@pytest.mark.parametrize("path", TASK_SQL, ids=lambda p: p.name)
def test_semicolons_only_end_statements(path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if ";" not in line:
            continue
        stripped = line.strip()
        assert not stripped.startswith("--"), f"{path.name}:{number}: semicolon in a comment"
        assert stripped.count(";") == 1 and stripped.endswith(";"), (
            f"{path.name}:{number}: a semicolon that does not end the line"
        )


def test_task_sql_files_found():
    assert any(p.name == "fit_scoring.sql" for p in TASK_SQL)


def _kept_sections(text):
    """The same rule as gold company_profile: split before each level-2 heading, keep two."""
    parts = re.split(r"\n(?=## )", text)
    return [p for p in parts if re.match(r"^## (Profile|References)", p)]


def test_profile_keeps_profile_and_references_only():
    text = (ROOT / "docs" / "company-profile.md").read_text(encoding="utf-8")
    kept = _kept_sections(text)
    assert [p.splitlines()[0] for p in kept] == ["## Profile", "## References (last three years)"]
    joined = "\n\n".join(kept)
    assert "| Name | Radarek Software" in joined
    # The demo tender's expected verdict must not reach the agent or the scorer.
    assert "777986-2026" not in joined and "Expected verdict" not in joined


def _parser_section_keys():
    keys = set()
    for path in (ROOT / "src" / "tender_radar").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        keys |= set(re.findall(r'add_section\(\s*[^,]+,\s*"([a-z_]+)"', text))
    return keys


def test_tenders_get_knows_every_section_key():
    text = (AGENT_TOOLS / "tenders_get.sql").read_text(encoding="utf-8")
    known = re.search(r"array\((.*?)\) AS known", text, re.S).group(1)
    assert set(re.findall(r"'([a-z_]+)'", known)) == _parser_section_keys()
    assert len(_parser_section_keys()) == 15


def test_agent_tools_read_gold_only():
    """The functions run with their owner's rights (2.7a), so they may read only these."""
    allowed = {
        "tender_radar_gold.tenders.tender_lots",
        "tender_radar_gold.tenders.tender_sections",
        "tender_radar_gold.tenders.fit_scores",
        "tender_radar_gold.tenders.tender_requirements",
        "tender_radar_gold.agent.tenders_find",
        "tender_radar_gold.agent.tenders_get",
    }
    for path in sorted(AGENT_TOOLS.glob("*.sql")):
        names = set(re.findall(r"tender_radar_\w+\.\w+\.\w+", path.read_text(encoding="utf-8")))
        assert names <= allowed, (path.name, names - allowed)
        assert "SELECT *" not in path.read_text(encoding="utf-8")


def test_search_documents_reads_the_index_and_gold_only():
    """It runs with its owner's rights too, through Genie's dbsql MCP (DR-32)."""
    import sys

    sys.path.insert(0, str(ROOT / "src" / "jobs"))
    import search_endpoint

    text = (ROOT / "src" / "sql" / "genie" / "search_documents.sql").read_text(encoding="utf-8")
    names = set(re.findall(r"tender_radar_\w+\.\w+\.\w+", text))
    assert names == {
        "tender_radar_gold.genie.search_documents",
        "tender_radar_gold.tenders.tender_lots",
        "tender_radar_gold.search.passages",
        search_endpoint.index_name("tender_radar_gold"),
    }
    assert "SELECT *" not in text
    # vector_search() returns at most 100 rows (2.4f), and filters apply after it.
    assert "num_results => 100" in text


def test_search_up_creates_search_documents_after_the_index():
    jobs = (ROOT / "resources" / "search.yml").read_text(encoding="utf-8")
    up = jobs.split("tender_radar_search_down:")[0]
    assert "../src/sql/genie/search_documents.sql" in up
    assert "depends_on:\n            - task_key: up" in up


def test_value_sums_leave_out_lots_led_from_abroad():
    """Sums leave out tenders led from abroad and count them as left out; counts keep them
    (D36, DR-80)."""
    for name in ("mv_tenders.sql", "mv_awards.sql"):
        text = (ROOT / "src" / "semantics" / name).read_text(encoding="utf-8")
        exprs = re.findall(r"^    expr: (.+)$", text, re.M)
        # Value measures only: Average bids is an average of a count, which keeps every lot.
        sums = [e for e in exprs if re.search(r"\b(SUM|AVG|MEDIAN)\(\w*value", e)]
        assert len(sums) >= 3, name
        assert all("AND NOT led_from_abroad" in e for e in sums), name
        left_out = re.search(r"name: (Estimates|Lots) left out\n    expr: (.+)\n", text)
        assert "OR (" in left_out.group(2) and "AND led_from_abroad)" in left_out.group(2), name
        counts = [e for e in exprs if e.startswith("COUNT(DISTINCT") or e == "COUNT(1)"]
        assert counts and not any("led_from_abroad" in e for e in counts), name
    spend = (ROOT / "src" / "pipeline" / "gold" / "buyer_spend.sql").read_text(encoding="utf-8")
    aggregates = re.findall(r"^  CAST\((?:sum|median)\(.+$", spend, re.M)
    assert len(aggregates) == 3
    assert all("AND NOT led_from_abroad" in a for a in aggregates)


def test_led_from_abroad_is_the_lead_buyer_seated_outside_poland():
    # The old-schema parser turns two-letter codes into three (ted_export._country), so POL
    # is the one code for Poland, and a notice that names no country stays Polish.
    rule = "coalesce(b.country <> 'POL', false) AS led_from_abroad"
    for name in ("tender_lots.sql", "awarded_lots.sql"):
        text = (ROOT / "src" / "pipeline" / "gold" / name).read_text(encoding="utf-8")
        assert rule in text, name
        assert "WHERE position = 0" in text, name


def test_tenders_find_compares_requirements_the_view_has():
    tool = (AGENT_TOOLS / "tenders_find.sql").read_text(encoding="utf-8")
    view = (ROOT / "src" / "jobs" / "requirements.sql").read_text(encoding="utf-8")
    keys = re.search(r"a\.req_key NOT IN \(([^)]*)\)", tool).group(1)
    named = set(re.findall(r"'([a-z_]+)'", keys))
    assert named == {"deposit", "turnover", "references"}
    in_view = set(re.findall(r"'([a-z_]+)' AS requirement|SELECT a\.\*, '([a-z_]+)'", view))
    assert named <= {a or b for a, b in in_view}
    # Amounts are compared in PLN, converted once in the view.
    assert "q.amount_pln" in tool and "  amount_pln COMMENT" in view
    for param in ("requirement", "requirement_min_pln", "requirement_max_pln"):
        assert re.search(rf"^  {param} \w+ DEFAULT NULL COMMENT '", tool, re.M), param


@pytest.mark.parametrize("name", ["mv_tenders.sql", "mv_awards.sql"])
def test_metric_view_plain_values_parse_as_yaml(name):
    """A plain YAML value may not hold ': ' or ' #' (a mapping or a comment): the metric view
    refused one on 8 December 2026 ("mapping values are not allowed here")."""
    text = (ROOT / "src" / "semantics" / name).read_text(encoding="utf-8")
    yaml = text.split("$$", 2)[1]
    for number, line in enumerate(yaml.splitlines(), 1):
        m = re.match(r"^\s*(?:- )?[a-z_]+: (.+)$", line)
        if not m or m.group(1)[0] in "\"'[{>|":
            continue
        assert ": " not in m.group(1) and " #" not in m.group(1), f"{name} line {number}: {line}"
