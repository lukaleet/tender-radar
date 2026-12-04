"""Parser output as Spark rows: the silver UDF's return type and the conversion to it (DR-52).

The pipeline's silver step calls `parse_row` from a Python UDF whose return type is
`PARSED_DDL`. The type is derived from the record classes in `records.py`, so a field added
there reaches silver without a second schema to keep in step. Standard library only: the
tests run without Spark.

Conversions:
- Decimals take their column's scale (`DECIMAL(20,2)`, weights `DECIMAL(9,4)`); a value too
  large for its column becomes None rather than failing the row.
- Dates stay dates; deadlines are timezone-aware datetimes, which Spark stores as UTC
  timestamps.
- A notice the parsers refuse (`ParseError`) comes back with `error_kind` `refused`; any
  other exception with `crash`, so one odd notice cannot stop the pipeline. Both go to the
  quarantine table.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import types
import typing
from decimal import ROUND_HALF_EVEN, Decimal

from tender_radar import notices
from tender_radar.records import Notice

DEFAULT_DECIMAL = (20, 2)
DECIMALS = {"weight": (9, 4)}
_SCALARS = {str: "STRING", int: "INT", bool: "BOOLEAN", dt.date: "DATE", dt.datetime: "TIMESTAMP"}


def struct_ddl(cls: type) -> str:
    """A dataclass as a Spark `STRUCT<...>` type, field by field."""
    hints = typing.get_type_hints(cls)
    fields = [f"`{f.name}`: {_spark_type(hints[f.name], f.name)}" for f in dataclasses.fields(cls)]
    return f"STRUCT<{', '.join(fields)}>"


def _spark_type(hint: object, name: str) -> str:
    args = [a for a in typing.get_args(hint) if a is not type(None)]
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        return _spark_type(args[0], name)
    if origin is list:
        return f"ARRAY<{_spark_type(args[0], name)}>"
    if dataclasses.is_dataclass(hint):
        return struct_ddl(hint)
    if hint is Decimal:
        precision, scale = DECIMALS.get(name, DEFAULT_DECIMAL)
        return f"DECIMAL({precision},{scale})"
    if hint in _SCALARS:
        return _SCALARS[hint]
    raise TypeError(f"no Spark type for {name}: {hint!r}")


NOTICE_DDL = struct_ddl(Notice)
PARSED_DDL = f"STRUCT<`notice`: {NOTICE_DDL}, `error`: STRING, `error_kind`: STRING>"


def parse_row(xml: str | None, publication_number: str | None) -> dict:
    """One landed notice as a `PARSED_DDL` row: the parsed notice, or why there is none."""
    if not xml:
        return {"notice": None, "error": "no XML", "error_kind": "refused"}
    try:
        notice = notices.parse_notice(xml, publication_number)
    except notices.ParseError as error:
        return {"notice": None, "error": str(error), "error_kind": "refused"}
    except Exception as error:  # a parser bug must not stop the day's other notices
        return {"notice": None, "error": f"{type(error).__name__}: {error}", "error_kind": "crash"}
    return {"notice": to_row(notice), "error": None, "error_kind": None}


def to_row(record: object) -> dict:
    """A record as plain dicts and lists, decimals fitted to their columns."""
    return _fit(dataclasses.asdict(record), None)


def _fit(value: object, name: str | None) -> object:
    if isinstance(value, dict):
        return {key: _fit(item, key) for key, item in value.items()}
    if isinstance(value, list):
        return [_fit(item, name) for item in value]
    if isinstance(value, Decimal):
        return fit_decimal(value, *DECIMALS.get(name or "", DEFAULT_DECIMAL))
    return value


def fit_decimal(value: Decimal, precision: int, scale: int) -> Decimal | None:
    """`value` rounded to `scale` places, or None when it has too many digits for the column."""
    if not value.is_finite():
        return None
    fitted = value.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_EVEN)
    return fitted if len(fitted.as_tuple().digits) <= precision else None
