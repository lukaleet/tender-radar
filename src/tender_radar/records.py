"""The records both notice parsers fill, and the rules they share (DR-50, DR-51).

A notice parser turns one notice's XML into a `Notice`: the notice with its buyers, lots
(each with its criteria, result and winners), CPV codes and text sections. `eforms.py` reads
eForms notices and `ted_export.py` the old TED schema (`TED_EXPORT` R2.0.9) of early 2024.
Both fill the same fields with eForms codes, so silver has one set of tables; `schema_family`
says which parser read a notice.

Rules both follow:
- Placeholders are not values: an estimate of zero or less, and the date 2000-01-01.
- Amounts are `Decimal` with their currency; dates are `date`; deadlines are timezone-aware.
- A lot's awarded value is never a partial sum: every winning tender or contract must state
  a value, in one currency.
- Free text has e-mail addresses and phone numbers masked; contact points are not read.
- A lot's text that repeats the notice's own is not stored twice.
- A Polish organisation's NIP and REGON are read from its identifier text only when their
  check digit is right, so a KRS number, a NUTS code or a typo is never taken for one. A
  buyer's NIP that the notice's review body, under another name, gives too is the review
  body's, pasted in by mistake, and is not the buyer's (eForms only: the old schema gives
  the review body no number).
"""

from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

# TED's own page for a notice, as the search API links it (fixtures/ted/search-page.json).
TED_URL = "https://ted.europa.eu/en/notice/-/detail/{publication_number}"
PLACEHOLDER_DATE = dt.date(2000, 1, 1)
SME_SIZES = {"micro", "small", "medium", "sme"}
WEIGHT_UNITS = {"per-exa": "%", "poi-exa": " points", "dec-exa": ""}

_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")
_PHONE = re.compile(
    r"(?i)(\b(?:tel(?:efon)?|phone|fax|faks)\.?(?:\s*(?:nr|kom)\.?)?\s*:?\s*)"
    r"\+?\d[\d\s()/.-]{5,}\d"
    r"|\+48[\s()-]*\d[\d\s()-]{7,}\d"
)
_PUBLICATION_NUMBER = re.compile(r"0*(\d+)-(\d{4})")


class ParseError(ValueError):
    """The XML is not a notice the parser can read."""


@dataclass
class Buyer:
    org_id: str | None
    position: int
    name: str | None
    company_id: str | None
    # Read from company_id by polish_ids: the tax number and the statistical number, which
    # buyers give in either order, with any separators, or alone (DR-76).
    nip: str | None
    regon: str | None
    city: str | None
    nuts: str | None
    country: str | None
    legal_type: str | None
    activity: str | None
    website: str | None
    buyer_profile: str | None


@dataclass
class Winner:
    tender_id: str | None
    org_id: str | None
    name: str | None
    company_id: str | None
    nip: str | None
    regon: str | None
    natural_person: bool | None
    size: str | None
    sme: bool | None
    city: str | None
    nuts: str | None
    country: str | None
    tender_value: Decimal | None
    currency: str | None
    rank: int | None


@dataclass
class SelectionCriterion:
    type: str | None
    category: str
    description: str | None


@dataclass
class AwardCriterion:
    type: str | None
    name: str | None
    description: str | None
    weight: Decimal | None
    weight_code: str | None
    weight_kind: str | None


@dataclass
class Lot:
    lot_id: str | None
    internal_id: str | None
    title: str | None
    description: str | None
    contract_nature: str | None
    main_cpv: str | None
    estimated_value: Decimal | None
    estimated_currency: str | None
    duration_value: Decimal | None
    duration_unit: str | None
    start_date: dt.date | None
    end_date: dt.date | None
    place_nuts: list[str]
    place_countries: list[str]
    submission_deadline: dt.datetime | None
    participation_deadline: dt.datetime | None
    documents_url: str | None
    submission_url: str | None
    framework_agreement: str | None
    framework: bool | None
    dps: str | None
    eu_funded: bool | None
    sme_suitable: bool | None
    guarantee_required: bool | None
    selection_criteria_source: str | None
    selection_criteria: list[SelectionCriterion]
    award_criteria: list[AwardCriterion]
    result_code: str | None
    non_award_reason: str | None
    bids_received: int | None
    bids_sme: int | None
    lowest_tender_value: Decimal | None
    highest_tender_value: Decimal | None
    awarded_value: Decimal | None
    awarded_currency: str | None
    contract_date: dt.date | None
    # A framework's maximum value (eForms BT-709), the largest the lot's results state: each
    # supplier's result may state the maximum of its own agreement, and the suppliers of one
    # lot share its scope, so the maxima are not added up. awarded_value adds up the winning
    # tenders, which for a framework with several suppliers counts the same scope once per
    # supplier (DR-74). None in the old schema, which has no such field.
    framework_max_value: Decimal | None
    framework_max_currency: str | None
    winners: list[Winner]


@dataclass
class CpvCode:
    lot_id: str | None
    code: str
    is_main: bool


@dataclass
class Section:
    lot_id: str | None
    key: str
    title: str
    text: str
    position: int


@dataclass
class Notice:
    publication_number: str
    ted_url: str
    schema_family: str
    sdk_version: str | None
    legacy_form: str | None
    notice_uuid: str | None
    notice_version: str | None
    procedure_id: str | None
    notice_type: str | None
    form_type: str | None
    notice_subtype: str | None
    publication_date: dt.date | None
    ojs_issue: str | None
    issue_date: dt.date | None
    language: str | None
    regulatory_domain: str | None
    title: str | None
    description: str | None
    internal_id: str | None
    contract_nature: str | None
    main_cpv: str | None
    procedure_type: str | None
    accelerated: bool | None
    estimated_value: Decimal | None
    estimated_currency: str | None
    notice_value: Decimal | None
    notice_value_currency: str | None
    award_date: dt.date | None
    place_nuts: list[str]
    place_countries: list[str]
    previous_notices: list[str]
    changed_notice_uuid: str | None
    changed_publication_number: str | None
    change_reason_code: str | None
    modified_contract_id: str | None
    modification_reason_code: str | None
    lot_count: int
    buyers: list[Buyer] = field(default_factory=list)
    lots: list[Lot] = field(default_factory=list)
    cpv_codes: list[CpvCode] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)


class Sections(list):
    """A notice's text sections, numbered in the order they are added."""

    def add(
        self, lot_id: str | None, key: str, title: str, text: str | None, unless: str | None = None
    ) -> None:
        """Add a section; `unless` names a notice-level key whose text it must not repeat."""
        text = text.strip() if text else None
        if not text:
            return
        if unless and any(s.lot_id is None and s.key == unless and s.text == text for s in self):
            return
        self.append(Section(lot_id, key, title, text, len(self)))


def read_xml(xml: str) -> ET.Element:
    """Parse a notice's XML, refusing document type declarations (no entities expand)."""
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise ParseError("refusing a document type declaration")
    try:
        return ET.fromstring(_DECLARATION.sub("", xml, count=1))
    except ET.ParseError as error:
        raise ParseError(f"not well-formed XML: {error}") from error


def check_number(found: str | None, given: str | None) -> str:
    """The notice's publication number: the XML's, which must match the one given."""
    found, given = publication_number(found), publication_number(given)
    if found and given and found != given:
        raise ParseError(f"publication number {found} in the XML, {given} given")
    if not (found or given):
        raise ParseError("no publication number")
    return found or given


def clean(value: str | None) -> str | None:
    return value.strip() or None if value else None


def distinct(values) -> list:
    seen: list = []
    for value in values:
        if value is not None and value not in seen:
            seen.append(value)
    return seen


def join(parts: list[str | None], separator: str = "\n\n") -> str | None:
    return separator.join(p for p in parts if p) or None


def lines(items) -> str | None:
    kept = [item for item in items if item]
    return "\n".join(f"- {item}" for item in kept) if kept else None


def to_decimal(value: str | None) -> Decimal | None:
    try:
        return Decimal(value.strip()) if value and value.strip() else None
    except InvalidOperation:
        return None


def to_int(value: str | None) -> int | None:
    number = to_decimal(value)
    return int(number) if number is not None and number == number.to_integral_value() else None


def to_bool(value: str | None) -> bool | None:
    return {"true": True, "false": False}.get((value or "").strip().lower())


def to_date(value: str | None) -> dt.date | None:
    """An ISO date (any offset after it is dropped); the placeholder 2000-01-01 is None."""
    try:
        day = dt.date.fromisoformat(value.strip()[:10]) if value else None
    except ValueError:
        return None
    return None if day == PLACEHOLDER_DATE else day


def positive(value: Decimal | None, currency: str | None) -> tuple[Decimal | None, str | None]:
    """An estimate: zero or less is a placeholder, so None."""
    return (value, currency) if value is not None and value > 0 else (None, None)


def mask(text: str | None) -> str | None:
    """Free text with e-mail addresses and phone numbers masked."""
    if not text:
        return text
    text = _EMAIL.sub("[e-mail]", text)
    return _PHONE.sub(lambda m: f"{m[1]}[phone]" if m[1] else "[phone]", text)


def publication_number(value: str | None) -> str | None:
    """`00839197-2026` as `839197-2026`."""
    if not value or not value.strip():
        return None
    match = _PUBLICATION_NUMBER.fullmatch(value.strip())
    return f"{int(match[1])}-{match[2]}" if match else value.strip()


# A run of digits that may be broken by spaces, dots, hyphens, dashes or soft hyphens, as
# identifiers are typed: 111-222-33-32, 111 222 33 32, or groups split by spaced en dashes.
_DIGIT_RUN = re.compile(r"\d(?:[\s.\-\u00ad\u2010-\u2015]*\d)*")
_NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)
_REGON_WEIGHTS = {9: (8, 9, 2, 3, 4, 5, 6, 7), 14: (2, 4, 8, 5, 0, 9, 7, 3, 6, 1, 2, 4, 8)}


def _numbers(text: str) -> list[str]:
    """Digit strings in the text: each run whole, then its space-separated parts, for two
    numbers typed with only a space between them."""
    out = []
    for match in _DIGIT_RUN.finditer(text):
        out.append(re.sub(r"\D", "", match.group()))
        parts = match.group().split()
        if len(parts) > 1:
            out.extend(re.sub(r"\D", "", part) for part in parts)
    return out


def is_nip(digits: str) -> bool:
    """A Polish tax number (NIP): 10 digits whose last is the weighted sum mod 11. A run
    starting with 0000 is a KRS court register number, which has no check digit."""
    if len(digits) != 10 or not digits.isdigit() or digits.startswith("0000"):
        return False
    check = sum(int(d) * w for d, w in zip(digits, _NIP_WEIGHTS, strict=False)) % 11
    return check != 10 and check == int(digits[-1])


def is_regon(digits: str) -> bool:
    """A Polish statistical number (REGON): 9 digits for an entity or 14 for a local unit,
    the last the weighted sum mod 11 (10 counts as 0)."""
    weights = _REGON_WEIGHTS.get(len(digits))
    if weights is None or not digits.isdigit() or not digits.strip("0"):
        return False
    check = sum(int(d) * w for d, w in zip(digits, weights, strict=False)) % 11 % 10
    return check == int(digits[-1])


def polish_ids(company_id: str | None, country: str | None) -> tuple[str | None, str | None]:
    """(NIP, REGON) found in an organisation's identifier text: the first valid one of each,
    or None. Only for Polish organisations (or no country), as a foreign number can pass a
    check digit by chance."""
    if not company_id or country not in (None, "POL"):
        return None, None
    numbers = _numbers(company_id)
    nip = next((n for n in numbers if is_nip(n)), None)
    regon = next((n for n in numbers if n != nip and is_regon(n)), None)
    return nip, regon


def sme_from_size(size: str | None) -> bool | None:
    if not size:
        return None
    return size in SME_SIZES if size in SME_SIZES | {"large"} else None


def award_line(criterion: AwardCriterion) -> str | None:
    """One award criterion as a line of a section: type, name, weight, description."""
    label = criterion.name or criterion.description or criterion.type
    if not label:
        return None
    weight = ""
    if criterion.weight is not None:
        unit = WEIGHT_UNITS.get(criterion.weight_code or "", f" ({criterion.weight_code})")
        weight = f" ({criterion.weight.normalize():f}{unit})"
    detail = criterion.description if criterion.name and criterion.description else None
    return f"{criterion.type or 'criterion'}: {label}{weight}" + (f". {detail}" if detail else "")
