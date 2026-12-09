"""Reference data that gold joins to the parsed notices (build plan 2.5; DR-56, DR-61).

The files live in `data/` beside this module, so they ship in the wheel the pipeline installs
and every change to them goes through a pull request:

- `cpv_divisions.csv`: the names of the 45 CPV 2008 divisions.
- `voivodeships.csv`: Polish NUTS 2 regions and their voivodeship, in Polish and English.
- `buyer_legal_types.csv`: labels and a coarser group for the eForms buyer legal type codes,
  which silver keeps as published.
- `awarded_value_reviews.csv` and `estimated_value_reviews.csv`: a person's (or Claude's
  first-pass) verdict on lot values that no rule flags: awarded values over 1 billion PLN, or
  over 100 million PLN when no rule can check them, and estimates over 100 million PLN; `plausible`,
  `implausible` or `unsure` (D17, D23). A row whose `lot_id` is `*` covers every lot of the
  notice, for notices whose lots are all wrong in the same way.
- `document_files.csv`: every procurement document file the owner downloaded by hand (D8,
  DR-59), with its role (`swz` for the specification the extraction reads), size, SHA-256 and
  whether it is in the bronze `docs` landing Volume, at `<publication_number>/<file>`. The
  documents job (DR-69) takes the SWZ files from it and checks each file's SHA-256.

Standard library only: the pipeline calls these loaders, and the tests run without Spark.
Each loader checks its file and raises `ValueError` on the first problem, so a bad edit
fails the pipeline update instead of reaching gold.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from decimal import Decimal, InvalidOperation
from importlib import resources

VERDICTS = ("plausible", "implausible", "unsure")
_PUBLICATION_NUMBER = re.compile(r"[1-9]\d*-20\d\d")
_CURRENCY = re.compile(r"[A-Z]{3}")


def _rows(name: str, text: str | None, columns: list[str]) -> list[dict[str, str]]:
    if text is None:
        text = resources.files("tender_radar").joinpath("data", name).read_text("utf-8")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames != columns:
        raise ValueError(f"{name}: columns {reader.fieldnames}, expected {columns}")
    rows = []
    for number, row in enumerate(reader, start=2):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"{name}, line {number}: wrong number of fields")
        rows.append({key: value.strip() for key, value in row.items()})
    if not rows:
        raise ValueError(f"{name}: no rows")
    return rows


def _unique(name: str, rows: list[dict[str, str]], *key: str) -> None:
    seen = set()
    for row in rows:
        value = tuple(row[k] for k in key)
        if value in seen:
            raise ValueError(f"{name}: {value} appears twice")
        seen.add(value)


def cpv_divisions(text: str | None = None) -> list[tuple[str, str]]:
    """(division, name) for every CPV division, for example ("72", "IT services: ...")."""
    name = "cpv_divisions.csv"
    rows = _rows(name, text, ["division", "name"])
    for row in rows:
        if not re.fullmatch(r"\d\d", row["division"]) or not row["name"]:
            raise ValueError(f"{name}: bad row {row}")
    _unique(name, rows, "division")
    return [(row["division"], row["name"]) for row in rows]


def voivodeships(text: str | None = None) -> list[tuple[str, str, str]]:
    """(nuts2, voivodeship, voivodeship_en) for every Polish NUTS 2 region."""
    name = "voivodeships.csv"
    rows = _rows(name, text, ["nuts2", "voivodeship", "voivodeship_en"])
    for row in rows:
        if not re.fullmatch(r"PL\d\d", row["nuts2"]) or not row["voivodeship"]:
            raise ValueError(f"{name}: bad row {row}")
    _unique(name, rows, "nuts2")
    return [(row["nuts2"], row["voivodeship"], row["voivodeship_en"]) for row in rows]


def buyer_legal_types(text: str | None = None) -> list[tuple[str, str, str]]:
    """(code, label, buyer_group) for every eForms buyer legal type code."""
    name = "buyer_legal_types.csv"
    rows = _rows(name, text, ["code", "label", "buyer_group"])
    for row in rows:
        if not re.fullmatch(r"[a-z]+(-[a-z]+)*", row["code"]) or not row["label"]:
            raise ValueError(f"{name}: bad row {row}")
        if not row["buyer_group"]:
            raise ValueError(f"{name}: no group for {row['code']}")
    _unique(name, rows, "code")
    return [(row["code"], row["label"], row["buyer_group"]) for row in rows]


Review = tuple[str, str, str, str, Decimal, str, str, str, dt.date]


def _value_reviews(name: str, value_column: str, text: str | None) -> list[Review]:
    columns = [
        "publication_number",
        "lot_id",
        "verdict",
        "reason",
        value_column,
        "currency",
        "title",
        "reviewed_by",
        "reviewed_on",
    ]
    rows = _rows(name, text, columns)
    out = []
    for row in rows:
        where = f"{name}: {row['publication_number']} {row['lot_id']}"
        if not _PUBLICATION_NUMBER.fullmatch(row["publication_number"]) or not row["lot_id"]:
            raise ValueError(f"{where}: bad key")
        if row["verdict"] not in VERDICTS:
            raise ValueError(f"{where}: verdict {row['verdict']!r} is not one of {VERDICTS}")
        if not row["reason"] or not row["reviewed_by"]:
            raise ValueError(f"{where}: every verdict needs a reason and a reviewer")
        if not _CURRENCY.fullmatch(row["currency"]):
            raise ValueError(f"{where}: bad currency {row['currency']!r}")
        try:
            value = Decimal(row[value_column])
            reviewed_on = dt.date.fromisoformat(row["reviewed_on"])
        except (InvalidOperation, ValueError) as error:
            raise ValueError(f"{where}: {error}") from error
        out.append(
            (
                row["publication_number"],
                row["lot_id"],
                row["verdict"],
                row["reason"],
                value,
                row["currency"],
                row["title"],
                row["reviewed_by"],
                reviewed_on,
            )
        )
    _unique(name, rows, "publication_number", "lot_id")
    whole = {row["publication_number"] for row in rows if row["lot_id"] == "*"}
    for row in rows:
        if row["publication_number"] in whole and row["lot_id"] != "*":
            raise ValueError(
                f"{name}: {row['publication_number']} has a row for every lot (*) and one for "
                f"{row['lot_id']}, so a lot could get two verdicts"
            )
    return out


def awarded_value_reviews(text: str | None = None) -> list[Review]:
    """(publication_number, lot_id, verdict, reason, awarded_value, currency, title,
    reviewed_by, reviewed_on) for every reviewed won lot of a result notice."""
    return _value_reviews("awarded_value_reviews.csv", "awarded_value", text)


def estimated_value_reviews(text: str | None = None) -> list[Review]:
    """(publication_number, lot_id, verdict, reason, estimated_value, currency, title,
    reviewed_by, reviewed_on) for every reviewed lot of a contract notice. For a `*` row the
    value is the largest lot estimate of the notice."""
    return _value_reviews("estimated_value_reviews.csv", "estimated_value", text)


DOCUMENT_ROLES = (
    "swz",
    "swz copy",
    "opz",
    "change",
    "clarification",
    "contract",
    "annex",
    "form",
    "espd",
    "notice",
    "other",
)
DocumentFile = tuple[str, str, str, int, str, bool]


def document_files(text: str | None = None) -> list[DocumentFile]:
    """(publication_number, file, role, bytes, sha256, staged) for every downloaded procurement
    document file; `file` is its path inside the tender's folder, and `staged` says whether it
    was uploaded to the `docs` landing Volume."""
    name = "document_files.csv"
    columns = ["publication_number", "file", "role", "bytes", "sha256", "staged", "skipped_because"]
    rows = _rows(name, text, columns)
    out = []
    for row in rows:
        problems = [
            not _PUBLICATION_NUMBER.fullmatch(row["publication_number"]),
            not row["file"] or row["file"].startswith("/") or ".." in row["file"].split("/"),
            row["role"] not in DOCUMENT_ROLES,
            not row["bytes"].isdigit(),
            not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]),
            row["staged"] not in ("yes", "no"),
        ]
        if any(problems):
            raise ValueError(f"{name}: bad row {row}")
        out.append(
            (
                row["publication_number"],
                row["file"],
                row["role"],
                int(row["bytes"]),
                row["sha256"],
                row["staged"] == "yes",
            )
        )
    _unique(name, rows, "publication_number", "file")
    return out
