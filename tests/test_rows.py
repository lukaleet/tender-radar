import dataclasses
import datetime as dt
import re
from decimal import Decimal
from pathlib import Path

import pytest

from tender_radar import records, rows

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(path: str) -> str:
    return (FIXTURES / path).read_text(encoding="utf-8")


def top_level_fields(ddl: str) -> list[str]:
    """The field names of a STRUCT<...> type, outermost level only."""
    body = ddl[len("STRUCT<") : -1]
    names, depth = [], 0
    for match in re.finditer(r"`(\w+)`:|[<>]", body):
        token = match.group(0)
        if token == "<":
            depth += 1
        elif token == ">":
            depth -= 1
        elif depth == 0:
            names.append(match.group(1))
    return names


def test_the_schema_follows_the_record_classes():
    assert top_level_fields(rows.NOTICE_DDL) == [f.name for f in dataclasses.fields(records.Notice)]
    assert top_level_fields(rows.PARSED_DDL) == ["notice", "error", "error_kind"]
    assert rows.NOTICE_DDL.count("<") == rows.NOTICE_DDL.count(">")


@pytest.mark.parametrize(
    ("field", "spark_type"),
    [
        ("publication_date", "DATE"),
        ("lot_count", "INT"),
        ("estimated_value", "DECIMAL(20,2)"),
        ("place_nuts", "ARRAY<STRING>"),
        ("submission_deadline", "TIMESTAMP"),
        ("weight", "DECIMAL(9,4)"),
        ("natural_person", "BOOLEAN"),
    ],
)
def test_field_types(field, spark_type):
    assert f"`{field}`: {spark_type}" in rows.NOTICE_DDL


@pytest.mark.parametrize(
    "path", ["eforms/836666-2026.xml", "ted_export/9768-2024.xml"], ids=["eforms", "ted_export"]
)
def test_a_notice_becomes_a_row(path):
    row = rows.parse_row(fixture(path), Path(path).stem)
    assert (row["error"], row["error_kind"]) == (None, None)
    notice = row["notice"]
    assert notice["publication_number"] == Path(path).stem
    assert isinstance(notice["publication_date"], dt.date)
    lot = notice["lots"][0]
    assert isinstance(lot["winners"], list) and isinstance(lot["winners"][0], dict)
    assert lot["awarded_value"].as_tuple().exponent == -2


def test_deadlines_stay_timezone_aware():
    lot = rows.parse_row(fixture("ted_export/2469-2024.xml"), None)["notice"]["lots"][0]
    assert lot["submission_deadline"].utcoffset() == dt.timedelta(hours=1)


def test_weights_keep_four_places():
    lot = rows.parse_row(fixture("ted_export/2469-2024.xml"), None)["notice"]["lots"][0]
    assert lot["award_criteria"][0]["weight"] == Decimal("40.0000")


def test_a_refused_notice_says_why():
    row = rows.parse_row(fixture("eforms/836666-2026.xml"), "1-2026")
    assert row["notice"] is None and row["error_kind"] == "refused"
    assert "in the XML" in row["error"]
    assert rows.parse_row("", None)["error"] == "no XML"
    assert rows.parse_row("<Invoice/>", None)["error_kind"] == "refused"


def test_a_parser_crash_is_caught(monkeypatch):
    def boom(xml, number):
        raise KeyError("lots")

    monkeypatch.setattr(rows.notices, "parse_notice", boom)
    row = rows.parse_row("<x/>", None)
    assert (row["notice"], row["error_kind"], row["error"]) == (None, "crash", "KeyError: 'lots'")


@pytest.mark.parametrize(
    ("value", "precision", "scale", "expected"),
    [
        (Decimal("1234.5"), 20, 2, Decimal("1234.50")),
        (Decimal("0.125"), 20, 2, Decimal("0.12")),
        (Decimal("33.33333"), 9, 4, Decimal("33.3333")),
        (Decimal("1e19"), 20, 2, None),
        (Decimal("NaN"), 20, 2, None),
    ],
)
def test_fit_decimal(value, precision, scale, expected):
    assert rows.fit_decimal(value, precision, scale) == expected
