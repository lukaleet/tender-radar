"""Gold tender_requirements (src/jobs/requirements.sql, DR-71), checked without a warehouse."""

import json
import pathlib
import re

from jobs import documents

ROOT = pathlib.Path(__file__).resolve().parent.parent
SQL = (ROOT / "src" / "jobs" / "requirements.sql").read_text(encoding="utf-8")
SCHEMA = json.loads(
    (ROOT / "src" / "tender_radar" / "data" / "extraction_schema.json").read_text(encoding="utf-8")
)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def test_a_good_answer_is_the_one_the_job_counts_as_good():
    good = _normalise(documents.GOOD_EXTRACTION)
    for alias in ("e", "n"):
        prefixed = re.sub(r"\b(error|result)\b", rf"{alias}.\1", good)
        assert prefixed in _normalise(SQL), alias


def test_every_field_of_the_schema_reaches_the_view():
    read = set(re.findall(r"result:response:([a-z_]+)", SQL))
    assert read == set(SCHEMA)


def test_every_item_property_is_read():
    for field, spec in SCHEMA.items():
        props = spec.get("items", {}).get("properties")
        if not props:
            continue
        explode = re.search(rf"variant_explode_outer\(a\.result:response:{field}\) AS i", SQL)
        assert explode, field
        branch = SQL[: explode.start()].rsplit("UNION ALL", 1)[-1]
        assert set(re.findall(r"i\.value:([a-z_]+)", branch)) == set(props), field


def test_the_view_names_every_column_it_selects():
    declared = re.findall(
        r"^  ([a-z_]+) COMMENT '", SQL.split("CREATE OR REPLACE VIEW", 1)[1], re.M
    )
    final = SQL.rsplit("\nSELECT\n", 1)[1].split("\nFROM chosen", 1)[0]
    selected = [item.strip().split(" AS ")[-1].strip() for item in final.split(",\n")]
    assert declared == selected
    assert len(declared) == 23


def test_the_view_reads_the_logs_tender_lots_and_the_rates_only():
    names = set(re.findall(r"tender_radar_\w+\.\w+\.\w+", SQL))
    assert names == {
        "tender_radar_gold.tenders.tender_requirements",
        "tender_radar_gold.tenders.tender_lots",
        "tender_radar_gold.tenders.fx_rates",
        "tender_radar_silver.documents.extraction_log",
        "tender_radar_silver.documents.parse_log",
        "tender_radar_silver.documents.notice_extraction_log",
    }
    assert "SELECT *" not in SQL.replace("SELECT * FROM swz", "").replace(
        "SELECT * FROM notice", ""
    )


def test_requirement_names_match_the_tool():
    in_view = set(re.findall(r"'([a-z_]+)' AS requirement|SELECT a\.\*, '([a-z_]+)'", SQL))
    names = {a or b for a, b in in_view}
    tool = (ROOT / "src" / "sql" / "agent_tools" / "tenders_get.sql").read_text(encoding="utf-8")
    order = re.search(r"array\(('references'.*?)\), r\.requirement\)", tool, re.S).group(1)
    assert names == set(re.findall(r"'([a-z_]+)'", order))
    assert len(names) == 7


def test_the_view_joins_the_domain_and_is_not_certified():
    # CREATE OR REPLACE VIEW drops a view's tags, so the same file sets the tag again after it.
    statements = [s.strip() for s in SQL.split(";") if s.strip()]
    assert len(statements) == 2
    assert "CREATE OR REPLACE VIEW tender_radar_gold.tenders.tender_requirements (" in statements[0]
    assert statements[1] == (
        "SET TAG ON TABLE tender_radar_gold.tenders.tender_requirements `public_procurement`"
    )
    assert "system.certification_status" not in SQL
