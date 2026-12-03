"""One entry point for any TED notice: picks the parser by the XML's root element.

The silver step calls `parse` for every landed notice and does not need to know the schema:
eForms roots go to `eforms.py`, `TED_EXPORT` to `ted_export.py`, anything else raises
`ParseError` and the notice goes to quarantine (DR-50, DR-51).
"""

from __future__ import annotations

from dataclasses import asdict

from tender_radar import eforms, ted_export
from tender_radar.records import Notice, ParseError, read_xml

__all__ = ["ParseError", "parse", "parse_notice"]


def parse(xml: str, publication_number: str | None = None) -> dict:
    """Parse one notice of either schema into a plain dict (see `records.Notice`)."""
    return asdict(parse_notice(xml, publication_number))


def parse_notice(xml: str, publication_number: str | None = None) -> Notice:
    """Parse one notice of either schema. `publication_number`, when given, must match."""
    root = read_xml(xml)
    if root.tag in eforms.ROOTS:
        return eforms.from_root(root, publication_number)
    if root.tag.rsplit("}", 1)[-1] == "TED_EXPORT":
        return ted_export.from_root(root, publication_number)
    raise ParseError(f"not a TED notice: {root.tag}")
