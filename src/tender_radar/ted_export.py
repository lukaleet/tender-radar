"""Old-schema notice parser: one `TED_EXPORT` R2.0.9 notice in, the same records as eForms out.

Build plan 1.4b (D7). January and February 2024 still hold Polish notices in TED's old XML
schema; this parser maps every 2014 standard form (F01 to F22) into the records of
`records.py`, with eForms codes, so silver has one set of tables (DR-51). Defence forms
(R2.0.8) and the `MOVE` form are refused with `ParseError` and go to quarantine.

Mappings follow the Publications Office's TED XML to eForms converter
(github.com/OP-TED/ted-xml-data-converter, `xslt/notice-type-mapping.xml`,
`xslt/other-mappings.xml`, `xslt/award-criteria.xslt`, `xslt/notice-result.xslt`): notice
subtype and type per form, buyer legal type, activities, procedure type, result status,
non-award reason, award criterion type and weight code. Where the converter has no mapping
the field stays None and the text keeps the information: corrigenda (F14, which the
converter refuses), F20 modification reasons, the kind of framework agreement, company size
(the old schema only says SME or not: `sme`).

Other choices (DR-51):
- The original language version of the form is read; translations are ignored.
- Lots are the `OBJECT_DESCR` items. An award is matched to a lot by its lot number, then by
  the numbers in it ("Część 2", "II", "1,2"), then by title; a notice with one lot takes all
  its awards. An award naming several lots goes to each, and its value, which cannot be
  split, leaves those lots' awarded value None. With no lot number on any award and as many
  awards as lots, the order of the awards gives the lot. An award that matches no lot becomes
  a lot of its own (its lot number, or `award <n>`), so no result is lost; a lot number
  given twice makes a second lot `<number> (item <n>)`.
- The old schema marks no natural persons, so contractor names stay as TED publishes them.
- Times in the old schema are the buyer's local time; every buyer here is Polish, so
  deadlines are read in Europe/Warsaw.
- Selection criteria, contract conditions and the tender guarantee are notice-level in the
  2014 forms, so their sections have no lot; each lot still lists the selection criteria.
"""

from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict
from decimal import Decimal
from zoneinfo import ZoneInfo

from tender_radar.records import (
    TED_URL,
    AwardCriterion,
    Buyer,
    CpvCode,
    Lot,
    Notice,
    ParseError,
    Sections,
    SelectionCriterion,
    Winner,
    award_line,
    check_number,
    clean,
    distinct,
    join,
    lines,
    mask,
    polish_ids,
    positive,
    publication_number,
    read_xml,
    to_date,
    to_decimal,
    to_int,
)

__all__ = ["ParseError", "from_root", "parse", "parse_notice"]

LOCAL_TIME = ZoneInfo("Europe/Warsaw")
_FORM = re.compile(r"F(\d\d)_2014")
_OJS_REFERENCE = re.compile(r"(\d{4})/S\s*\d+-0*(\d+)")
# A local time as publishers write it: 10:00 or 10.00, seconds optional. Read by a pattern
# because time.fromisoformat accepts 10.00 up to Python 3.13 and rejects it from 3.14.
_CLOCK = re.compile(r"(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?")

# eForms notice subtypes: notice type (BT-02) and form type (BT-03).
SUBTYPES = {
    "1": ("pin-buyer", "planning"),
    "2": ("pin-buyer", "planning"),
    "3": ("pin-buyer", "planning"),
    "4": ("pin-only", "planning"),
    "5": ("pin-only", "planning"),
    "7": ("pin-rtl", "planning"),
    "10": ("pin-cfc-standard", "competition"),
    "12": ("pin-cfc-social", "competition"),
    "13": ("pin-cfc-social", "competition"),
    "15": ("qu-sy", "competition"),
    "16": ("cn-standard", "competition"),
    "17": ("cn-standard", "competition"),
    "20": ("cn-social", "competition"),
    "21": ("cn-social", "competition"),
    "25": ("veat", "dir-awa-pre"),
    "26": ("veat", "dir-awa-pre"),
    "27": ("veat", "dir-awa-pre"),
    "28": ("veat", "dir-awa-pre"),
    "29": ("can-standard", "result"),
    "30": ("can-standard", "result"),
    "33": ("can-social", "result"),
    "34": ("can-social", "result"),
    "36": ("can-desg", "result"),
    "37": ("can-desg", "result"),
    "38": ("can-modif", "cont-modif"),
    "39": ("can-modif", "cont-modif"),
    "40": ("can-modif", "cont-modif"),
}
# The converter's subtype per form: by the form alone, by its NOTICE TYPE, or by legal basis.
FORM_SUBTYPES = {
    "F01": {"PRI_CALL_COMPETITION": "10", "PRI_ONLY": "4", "PRI_REDUCING_TIME_LIMITS": "7"},
    "F02": "16",
    "F03": "29",
    "F05": "17",
    "F06": "30",
    "F08": {"32014L0024": "1", "32014L0025": "2", "32009L0081": "3"},
    "F13": {"32014L0024": "36", "32014L0025": "37"},
    "F15": {"32009L0081": "27", "32014L0023": "28", "32014L0024": "25", "32014L0025": "26"},
    "F20": {
        "32004L0018": "38",
        "32012R0966": "38",
        "32014L0024": "38",
        "32018R1046": "38",
        "32004L0017": "39",
        "32014L0025": "39",
        "32014L0023": "40",
    },
    "F21": {
        "AWARD_CONTRACT": "33",
        "CONTRACT": "20",
        "PRI_CALL_COMPETITION": "12",
        "PRI_ONLY": "4",
    },
    "F22": {
        "AWARD_CONTRACT": "34",
        "CONTRACT": "21",
        "PER_CALL_COMPETITION": "13",
        "PER_ONLY": "5",
        "QSU_CALL_COMPETITION": "15",
        "QSU_ONLY": "15",
    },
}
# Notice and form type when the legal basis names no subtype.
FORM_TYPES = {
    "F02": ("cn-standard", "competition"),
    "F03": ("can-standard", "result"),
    "F05": ("cn-standard", "competition"),
    "F06": ("can-standard", "result"),
    "F08": ("pin-buyer", "planning"),
    "F13": ("can-desg", "result"),
    "F15": ("veat", "dir-awa-pre"),
    "F20": ("can-modif", "cont-modif"),
}
DIRECTIVES = {
    "2014/24/EU": "32014L0024",
    "2014/25/EU": "32014L0025",
    "2014/23/EU": "32014L0023",
    "2009/81/EC": "32009L0081",
}
BUYER_LEGAL_TYPES = {
    "BODY_PUBLIC": "body-pl",
    "EU_INSTITUTION": "eu-ins-bod-ag",
    "MINISTRY": "cga",
    "NATIONAL_AGENCY": "cga",
    "REGIONAL_AGENCY": "body-pl-ra",
    "REGIONAL_AUTHORITY": "ra",
}
AUTHORITY_ACTIVITIES = {
    "DEFENCE": "defence",
    "ECONOMIC_AND_FINANCIAL_AFFAIRS": "econ-aff",
    "EDUCATION": "education",
    "ENVIRONMENT": "env-pro",
    "GENERAL_PUBLIC_SERVICES": "gen-pub",
    "HEALTH": "health",
    "HOUSING_AND_COMMUNITY_AMENITIES": "hc-am",
    "PUBLIC_ORDER_AND_SAFETY": "pub-os",
    "RECREATION_CULTURE_AND_RELIGION": "rcr",
    "SOCIAL_PROTECTION": "soc-pro",
}
ENTITY_ACTIVITIES = {
    "AIRPORT_RELATED_ACTIVITIES": "airport",
    "ELECTRICITY": "electricity",
    "EXPLORATION_EXTRACTION_COAL_OTHER_SOLID_FUEL": "solid-fuel",
    "EXPLORATION_EXTRACTION_GAS_OIL": "gas-oil",
    "PORT_RELATED_ACTIVITIES": "port",
    "POSTAL_SERVICES": "post",
    "PRODUCTION_TRANSPORT_DISTRIBUTION_GAS_HEAT": "gas-heat",
    "RAILWAY_SERVICES": "rail",
    "URBAN_RAILWAY_TRAMWAY_TROLLEYBUS_BUS_SERVICES": "urttb",
    "WATER": "water",
}
PROCEDURE_TYPES = {
    "PT_OPEN": "open",
    "PT_RESTRICTED": "restricted",
    "PT_COMPETITIVE_NEGOTIATION": "neg-w-call",
    "PT_COMPETITIVE_DIALOGUE": "comp-dial",
    "PT_INNOVATION_PARTNERSHIP": "innovation",
    "PT_NEGOTIATED_WITH_PRIOR_CALL": "neg-w-call",
    "PT_AWARD_CONTRACT_WITHOUT_CALL": "neg-wo-call",
    "PT_AWARD_CONTRACT_WITH_PRIOR_PUBLICATION": "neg-w-call",
    "PT_AWARD_CONTRACT_WITHOUT_PUBLICATION": "neg-wo-call",
    "PT_NEGOTIATED_WITHOUT_PUBLICATION": "neg-wo-call",
}
# Procedures whose deadline is for requests to participate, not tenders.
TWO_STAGE = {"restricted", "neg-w-call", "comp-dial", "innovation"}
NON_AWARD_REASONS = {"PROCUREMENT_UNSUCCESSFUL": "all-rej", "PROCUREMENT_DISCONTINUED": "other"}
CRITERION_TYPES = {"AC_QUALITY": "quality", "AC_COST": "cost", "AC_PRICE": "price"}
LEFTI = (
    ("SUITABILITY", "suitability"),
    ("ECONOMIC_FINANCIAL_INFO", "economic_financial"),
    ("ECONOMIC_FINANCIAL_MIN_LEVEL", "economic_financial"),
    ("TECHNICAL_PROFESSIONAL_INFO", "technical_professional"),
    ("TECHNICAL_PROFESSIONAL_MIN_LEVEL", "technical_professional"),
)
LANGUAGES = {
    "BG": "BUL", "CS": "CES", "DA": "DAN", "DE": "DEU", "EL": "ELL", "EN": "ENG", "ES": "SPA",
    "ET": "EST", "FI": "FIN", "FR": "FRA", "GA": "GLE", "HR": "HRV", "HU": "HUN", "IT": "ITA",
    "LT": "LIT", "LV": "LAV", "MT": "MLT", "NL": "NLD", "PL": "POL", "PT": "POR", "RO": "RON",
    "SK": "SLK", "SL": "SLV", "SV": "SWE",
}  # fmt: skip
# TED's two-letter country codes (EL for Greece, UK for the United Kingdom) to eForms' three.
COUNTRIES = {
    "AT": "AUT", "BE": "BEL", "BG": "BGR", "CY": "CYP", "CZ": "CZE", "DE": "DEU", "DK": "DNK",
    "EE": "EST", "EL": "GRC", "GR": "GRC", "ES": "ESP", "FI": "FIN", "FR": "FRA", "HR": "HRV",
    "HU": "HUN", "IE": "IRL", "IT": "ITA", "LT": "LTU", "LU": "LUX", "LV": "LVA", "MT": "MLT",
    "NL": "NLD", "PL": "POL", "PT": "PRT", "RO": "ROU", "SE": "SWE", "SI": "SVN", "SK": "SVK",
    "UK": "GBR", "GB": "GBR", "NO": "NOR", "IS": "ISL", "LI": "LIE", "CH": "CHE", "MC": "MCO",
    "TR": "TUR", "UA": "UKR", "BY": "BLR", "RU": "RUS", "RS": "SRB", "ME": "MNE", "MK": "MKD",
    "AL": "ALB", "BA": "BIH", "MD": "MDA", "GE": "GEO", "AM": "ARM", "AZ": "AZE", "US": "USA",
    "CA": "CAN", "MX": "MEX", "BR": "BRA", "AR": "ARG", "CL": "CHL", "PE": "PER", "CO": "COL",
    "CN": "CHN", "JP": "JPN", "KR": "KOR", "TW": "TWN", "HK": "HKG", "SG": "SGP", "IN": "IND",
    "IL": "ISR", "AE": "ARE", "SA": "SAU", "AU": "AUS", "NZ": "NZL", "ZA": "ZAF", "EG": "EGY",
    "MA": "MAR", "TN": "TUN", "KZ": "KAZ", "VN": "VNM", "TH": "THA", "MY": "MYS", "ID": "IDN",
    "PH": "PHL",
}  # fmt: skip
_LOT_WORDS = re.compile(r"\b(?:część|czesc|cz|pakiet|zadanie|zad|nr|lot|part|task)\b\.?", re.I)
_ROMAN = re.compile(r"^[ivxlc]+$")
# A lot named in an award's title: "CZĘŚĆ NR 1", "Zadanie II", "Pakiet 3".
_TITLE_LOT = re.compile(
    r"\b(?:część|czesc|cz\.|pakiet|zadanie|zad\.|lot|part)\s*(?:nr\.?\s*)?(\d+|[ivxlc]+)\b", re.I
)
_WEIGHT = re.compile(
    r"^(?:waga:?\s*)?(\d+(?:[.,]\d+)?)\s*(%|/\s*100|pkt\.?|punkt\w*|points?)?$", re.I
)


def parse(xml: str, publication_number: str | None = None) -> dict:
    """Parse one old-schema notice into a plain dict (see `records.Notice`)."""
    return asdict(parse_notice(xml, publication_number))


def parse_notice(xml: str, publication_number: str | None = None) -> Notice:
    """Parse one old-schema notice. `publication_number`, when given, must match the XML's."""
    return from_root(read_xml(xml), publication_number)


def from_root(root: ET.Element, publication_number: str | None = None) -> Notice:
    """Parse an old-schema notice already read with `records.read_xml`."""
    if _local(root.tag) != "TED_EXPORT":
        raise ParseError(f"not a TED_EXPORT notice: {root.tag}")
    return _Parser(root).notice(publication_number)


class _Parser:
    def __init__(self, root: ET.Element) -> None:
        self.root = root
        self.coded = _find(root, "CODED_DATA_SECTION")
        self.form = self._original_form()
        self.name = _local(self.form.tag)
        match = _FORM.fullmatch(self.name)
        if not match:
            raise ParseError(f"form not supported: {self.name}")
        self.legacy_form = f"F{match[1]}"
        self.sections = Sections()

    def _original_form(self) -> ET.Element:
        forms = [f for section in _all(self.root, "FORM_SECTION") for f in section]
        if not forms:
            raise ParseError("no form in FORM_SECTION")
        language = _text(self.coded, "NOTICE_DATA/LG_ORIG")
        originals = [f for f in forms if f.get("CATEGORY") == "ORIGINAL"] or forms
        return next((f for f in originals if f.get("LG") == language), originals[0])

    # -- the notice

    def notice(self, given_number: str | None) -> Notice:
        form, coded = self.form, self.coded
        number = check_number(self.root.get("DOC_ID"), given_number)
        body = _find(form, "CONTRACTING_BODY")
        contract = _find(form, "OBJECT_CONTRACT")
        procedure = _find(form, "PROCEDURE")
        complementary = _find(form, "COMPLEMENTARY_INFO")
        # F15 puts the procedure type inside a DIRECTIVE_* element.
        candidates = [
            c
            for k in _kids(procedure)
            for c in ([k, *k] if _local(k.tag).startswith("DIRECTIVE_") else [k])
        ]
        procedure_type = next(
            (
                PROCEDURE_TYPES[_local(c.tag)]
                for c in candidates
                if _local(c.tag) in PROCEDURE_TYPES
            ),
            None,
        )
        subtype, notice_type, form_type = self._kind()
        estimated, estimated_ccy = positive(*_amount(_find(contract, "VAL_ESTIMATED_TOTAL")))
        notice_value, notice_value_ccy = _amount(_find(contract, "VAL_TOTAL"))
        main_cpv = _attr(contract, "CPV_MAIN/CPV_CODE", "CODE")
        published = _compact_date(_text(coded, "REF_OJS/DATE_PUB"))
        issue = _text(coded, "REF_OJS/NO_OJ")

        title = _ptext(_find(contract, "TITLE"))
        description = _ptext(_find(contract, "SHORT_DESCR"))
        self.sections.add(None, "notice", "Description", join([title, description]))
        self.sections.add(
            None, "notice_note", "Additional information", _ptext(_find(complementary, "INFO_ADD"))
        )
        self.sections.add(None, "justification", "Justification", self._justification(procedure))
        selection, source = self._selection_criteria()
        self.sections.add(
            None,
            "selection_criteria",
            "Selection criteria",
            lines(f"{c.category}: {c.description}" for c in selection),
        )
        self.sections.add(
            None,
            "contract_conditions",
            "Contract conditions",
            _ptext(_find(form, "LEFTI/PERFORMANCE_CONDITIONS")),
        )
        guarantee = _ptext(_find(form, "LEFTI/DEPOSIT_GUARANTEE_REQUIRED"))
        self.sections.add(None, "guarantee", "Tender guarantee", guarantee)
        self.sections.add(None, "change", "Change", self._changes_text())
        self.sections.add(None, "modification", "Modification", self._modification_text())

        shared = {
            "notice_cpv": main_cpv,
            "nature": _contract_nature(contract),
            "procedure_type": procedure_type,
            "documents_url": _text(body, "URL_DOCUMENT"),
            "submission_url": _text(body, "URL_PARTICIPATION"),
            "framework": _find(procedure, "FRAMEWORK") is not None,
            "guarantee": True if guarantee else None,
            "selection": selection,
            "source": source,
        }
        lots = self._lots(contract, procedure, shared)
        cpv_codes = _cpv_codes(None, contract)
        for lot_el, lot in zip(_all(contract, "OBJECT_DESCR"), lots, strict=False):
            cpv_codes += _cpv_codes(lot.lot_id, lot_el, main=lot.main_cpv)
        changed = _find(form, "CHANGES") is not None
        modification = _find(form, "MODIFICATIONS_CONTRACT") is not None
        previous = [
            _ojs_number(el.text)
            for el in [
                *_all(procedure, "NOTICE_NUMBER_OJ"),
                *_all(complementary, "NOTICE_NUMBER_OJ"),
            ]
        ] + [_ojs_number(el.text) for el in _all(coded, "NOTICE_DATA/REF_NOTICE/NO_DOC_OJS")]
        changed_number = _ojs_number(_text(complementary, "NOTICE_NUMBER_OJ")) if changed else None
        place_nuts = distinct(n for lot in lots for n in lot.place_nuts)

        return Notice(
            publication_number=number,
            ted_url=TED_URL.format(publication_number=number),
            schema_family="ted_export",
            sdk_version=self.root.get("VERSION"),
            legacy_form=self.legacy_form,
            notice_uuid=None,
            notice_version=None,
            procedure_id=None,
            notice_type=notice_type,
            form_type=form_type,
            notice_subtype=subtype,
            publication_date=published,
            ojs_issue=f"{int(issue)}/{published.year}" if issue and published else None,
            issue_date=_compact_date(_text(coded, "CODIF_DATA/DS_DATE_DISPATCH"))
            or to_date(_text(complementary, "DATE_DISPATCH_NOTICE")),
            language=_language(_text(coded, "NOTICE_DATA/LG_ORIG")),
            regulatory_domain=self._legal_basis(),
            title=title,
            description=description,
            internal_id=_text(contract, "REFERENCE_NUMBER"),
            contract_nature=_contract_nature(contract),
            main_cpv=main_cpv,
            procedure_type=procedure_type,
            accelerated=True if _find(procedure, "ACCELERATED_PROC") is not None else None,
            estimated_value=estimated,
            estimated_currency=estimated_ccy,
            notice_value=notice_value,
            notice_value_currency=notice_value_ccy,
            award_date=None,
            place_nuts=place_nuts,
            place_countries=distinct(_country(n[:2]) for n in place_nuts),
            previous_notices=distinct(previous),
            changed_notice_uuid=None,
            changed_publication_number=changed_number,
            change_reason_code=None,
            modified_contract_id=_text(form, "AWARD_CONTRACT/CONTRACT_NO")
            if modification
            else None,
            modification_reason_code=None,
            lot_count=len(_all(contract, "OBJECT_DESCR")),
            buyers=self._buyers(body),
            lots=lots,
            cpv_codes=cpv_codes,
            sections=self.sections,
        )

    def _legal_basis(self) -> str | None:
        basis = _attr(self.form, "LEGAL_BASIS", "VALUE")
        directive = _attr(self.coded, "CODIF_DATA/DIRECTIVE", "VALUE")
        return basis or DIRECTIVES.get(directive or "", directive)

    def _kind(self) -> tuple[str | None, str | None, str | None]:
        """eForms notice subtype, notice type and form type, as the converter maps them."""
        rule = FORM_SUBTYPES.get(self.legacy_form)
        if isinstance(rule, dict):
            key = _attr(self.form, "NOTICE", "TYPE") or self._legal_basis() or ""
            subtype = rule.get(key)
        else:
            subtype = rule
        notice_type, form_type = SUBTYPES.get(
            subtype or "", FORM_TYPES.get(self.legacy_form, (None, None))
        )
        return subtype, notice_type, form_type

    def _buyers(self, body: ET.Element | None) -> list[Buyer]:
        ca_type = _attr(body, "CA_TYPE", "VALUE")
        activity = AUTHORITY_ACTIVITIES.get(_attr(body, "CA_ACTIVITY", "VALUE") or "") or (
            ENTITY_ACTIVITIES.get(_attr(body, "CE_ACTIVITY", "VALUE") or "")
        )
        addresses = [
            c
            for c in _kids(body)
            if _local(c.tag) in ("ADDRESS_CONTRACTING_BODY", "ADDRESS_CONTRACTING_BODY_ADDITIONAL")
        ]
        return [
            Buyer(
                org_id=None,
                position=position,
                name=_text(address, "OFFICIALNAME"),
                company_id=_text(address, "NATIONALID"),
                nip=ids[0],
                regon=ids[1],
                city=_text(address, "TOWN"),
                nuts=_attr(address, "NUTS", "CODE"),
                country=_country(_attr(address, "COUNTRY", "VALUE")),
                legal_type=BUYER_LEGAL_TYPES.get(ca_type or ""),
                activity=activity,
                website=_text(address, "URL_GENERAL"),
                buyer_profile=_text(address, "URL_BUYER"),
            )
            for position, address in enumerate(addresses)
            for ids in [
                polish_ids(
                    _text(address, "NATIONALID"), _country(_attr(address, "COUNTRY", "VALUE"))
                )
            ]
        ]

    # -- lots and results

    def _lots(
        self, contract: ET.Element | None, procedure: ET.Element | None, shared: dict
    ) -> list[Lot]:
        items = _all(contract, "OBJECT_DESCR")
        ids: list[str] = []
        for position, item in enumerate(items):
            label = _text(item, "LOT_NO") or item.get("ITEM") or str(position + 1)
            # A lot number given twice (a buyer's slip) still makes two lots.
            ids.append(f"{label} (item {position + 1})" if label in ids else label)
        awards = [c for c in _kids(self.form) if _local(c.tag) in ("AWARD_CONTRACT", "RESULTS")]
        matched: dict[str, list[tuple[ET.Element, bool]]] = {lot_id: [] for lot_id in ids}
        extra: dict[str, list[tuple[ET.Element, bool]]] = {}
        titles = {
            lot_id: _key(_ptext(_find(item, "TITLE")))
            for lot_id, item in zip(ids, items, strict=True)
        }
        by_position = len(awards) == len(ids) and all(_find(a, "LOT_NO") is None for a in awards)
        for position, award in enumerate(awards):
            targets = _match(award, position if by_position else None, ids, titles)
            if targets:
                for lot_id in targets:
                    matched[lot_id].append((award, len(targets) > 1))
            else:
                lot_id = _text(award, "LOT_NO") or f"award {position + 1}"
                extra.setdefault(lot_id, []).append((award, False))

        deadline = _local_deadline(
            _text(procedure, "DATE_RECEIPT_TENDERS"), _text(procedure, "TIME_RECEIPT_TENDERS")
        )
        two_stage = shared["procedure_type"] in TWO_STAGE
        lots = []
        for lot_id, item in zip(ids, items, strict=True):
            lots.append(self._lot(lot_id, item, matched[lot_id], shared, deadline, two_stage))
        for lot_id, lot_awards in extra.items():
            lots.append(self._lot(lot_id, None, lot_awards, shared, deadline, two_stage))
        return lots

    def _lot(
        self,
        lot_id: str,
        item: ET.Element | None,
        awards: list[tuple[ET.Element, bool]],
        shared: dict,
        deadline: dt.datetime | None,
        two_stage: bool,
    ) -> Lot:
        title = _ptext(_find(item, "TITLE")) if item is not None else None
        if item is None:
            title = next(
                (_ptext(_find(a, "TITLE")) for a, _ in awards if _find(a, "TITLE") is not None),
                None,
            )
        description = _ptext(_find(item, "SHORT_DESCR"))
        estimated, estimated_ccy = positive(*_amount(_find(item, "VAL_OBJECT")))
        if estimated is None:
            # V.2.3, the lot's first estimate, from an award that is this lot's alone.
            own = [a for a, shared in awards if not shared]
            estimated, estimated_ccy = positive(
                *_amount(
                    _find(own[0], "AWARDED_CONTRACT/VALUES/VAL_ESTIMATED_TOTAL") if own else None
                )
            )
        duration = _find(item, "DURATION")
        nuts = distinct(el.get("CODE") for el in _all(item, "NUTS"))
        award_criteria = self._award_criteria(_find(item, "AC"))

        heading = f"Lot {lot_id}"
        self.sections.add(lot_id, "lot", heading, join([title, description]), unless="notice")
        self.sections.add(
            lot_id,
            "lot_note",
            f"{heading}: additional information",
            _ptext(_find(item, "INFO_ADD")),
            unless="notice_note",
        )
        self.sections.add(
            lot_id,
            "award_criteria",
            f"{heading}: award criteria",
            lines(map(award_line, award_criteria)),
        )
        self.sections.add(
            lot_id,
            "options",
            f"{heading}: options",
            join([_ptext(_find(item, "OPTIONS_DESCR")), _ptext(_find(item, "RENEWAL_DESCR"))]),
        )
        eu_funded = _flag(item, "EU_PROGR_RELATED", "NO_EU_PROGR_RELATED")
        return Lot(
            lot_id=lot_id,
            internal_id=None,
            title=title,
            description=description,
            contract_nature=shared["nature"],
            main_cpv=_attr(item, "CPV_MAIN/CPV_CODE", "CODE") or shared["notice_cpv"],
            estimated_value=estimated,
            estimated_currency=estimated_ccy,
            duration_value=to_decimal(duration.text) if duration is not None else None,
            duration_unit=duration.get("TYPE") if duration is not None else None,
            start_date=to_date(_text(item, "DATE_START")),
            end_date=to_date(_text(item, "DATE_END")),
            place_nuts=nuts,
            place_countries=distinct(_country(n[:2]) for n in nuts),
            submission_deadline=None if two_stage else deadline,
            participation_deadline=deadline if two_stage else None,
            documents_url=shared["documents_url"],
            submission_url=shared["submission_url"],
            framework_agreement=None,
            framework=shared["framework"],
            dps=None,
            eu_funded=eu_funded,
            sme_suitable=None,
            guarantee_required=shared["guarantee"],
            selection_criteria_source=shared["source"],
            selection_criteria=list(shared["selection"]),
            award_criteria=award_criteria,
            **_result(awards),
        )

    def _award_criteria(self, ac: ET.Element | None) -> list[AwardCriterion]:
        found = []
        for el in _kids(ac):
            kind = CRITERION_TYPES.get(_local(el.tag))
            if kind is None:
                continue
            raw = _text(el, "AC_WEIGHTING")
            found.append((kind, _text(el, "AC_CRITERION"), raw, _weight(raw)))
        bare = [w[0] for *_, w in found if w and w[1] is None]
        bare_total = sum(bare, Decimal(0)) if len(bare) == len(found) and found else None
        criteria = []
        for kind, name, raw, weight in found:
            if weight is None:
                value, code = None, None
            elif weight[1] is not None:
                value, code = weight
            else:
                value, code = weight[0], "per-exa" if bare_total == 100 else "dec-exa"
            criteria.append(
                AwardCriterion(
                    type=kind,
                    name=mask(name),
                    description=mask(raw) if raw and weight is None else None,
                    weight=value,
                    weight_code=code,
                    weight_kind="number-weight" if code else None,
                )
            )
        return criteria

    def _selection_criteria(self) -> tuple[list[SelectionCriterion], str | None]:
        lefti = _find(self.form, "LEFTI")
        criteria = [
            SelectionCriterion(type=None, category=category, description=text)
            for name, category in LEFTI
            if (text := _ptext(_find(lefti, name)))
        ]
        in_documents = any(
            _find(lefti, name) is not None
            for name in ("ECONOMIC_CRITERIA_DOC", "TECHNICAL_CRITERIA_DOC")
        )
        source = "epo-procurement-document" if in_documents else "epo-notice" if criteria else None
        return criteria, source

    # -- notice-level text

    def _justification(self, procedure: ET.Element | None) -> str | None:
        found = []
        for el in procedure.iter() if procedure is not None else []:
            if _local(el.tag) != "D_JUSTIFICATION":
                continue
            parent = next(p for p in procedure.iter() if el in list(p))
            reasons = [
                _local(c.tag)[2:].lower().replace("_", " ")
                for c in parent.iter()
                if _local(c.tag).startswith("D_")
                and _local(c.tag) not in ("D_JUSTIFICATION", "D_ACCORDANCE_ARTICLE")
            ]
            found.append(": ".join(p for p in (", ".join(reasons), _ptext(el)) if p))
        return lines(found)

    def _changes_text(self) -> str | None:
        changes = _find(self.form, "CHANGES")
        if changes is None:
            return None
        found = []
        for change in _all(changes, "CHANGE"):
            where = _find(change, "WHERE")
            lot = _text(where, "LOT_NO")
            parts = (
                _text(where, "SECTION"),
                f"(lot {lot})" if lot else None,
                _ptext(_find(where, "LABEL")),
            )
            place = " ".join(p for p in parts if p)
            old, new = (
                _value_text(_find(change, "OLD_VALUE")),
                _value_text(_find(change, "NEW_VALUE")),
            )
            found.append(f"{place}: was {old or 'not given'}; now {new or 'not given'}")
        found.append(_ptext(_find(changes, "INFO_ADD")))
        return lines(found)

    def _modification_text(self) -> str | None:
        modification = _find(self.form, "MODIFICATIONS_CONTRACT")
        if modification is None:
            return None
        info = _find(modification, "INFO_MODIFICATIONS")
        before = _amount(_find(info, "VALUES/VAL_TOTAL_BEFORE"))
        after = _amount(_find(info, "VALUES/VAL_TOTAL_AFTER"))
        values = None
        if before[0] is not None or after[0] is not None:
            values = f"value before: {_money(*before)}; after: {_money(*after)}"
        return lines(
            [
                _ptext(_find(modification, "DESCRIPTION_PROCUREMENT/SHORT_DESCR")),
                _ptext(_find(info, "SHORT_DESCR")),
                _labelled("additional need", _ptext(_find(info, "ADDITIONAL_NEED"))),
                _labelled(
                    "unforeseen circumstance", _ptext(_find(info, "UNFORESEEN_CIRCUMSTANCE"))
                ),
                values,
            ]
        )


# -- results


def _match(
    award: ET.Element, position: int | None, ids: list[str], titles: dict[str, str | None]
) -> list[str]:
    """The lots an award belongs to (see the module docstring).

    `position` is the award's place in the notice when every award lacks a lot number and
    there are as many awards as lots: then the order of the awards gives the lot.
    """
    if len(ids) == 1:
        return ids
    lot_no = _text(award, "LOT_NO")
    if lot_no is not None:
        if lot_no in ids:
            return [lot_no]
        return _lots_named(_lot_numbers(lot_no), ids)
    title = _ptext(_find(award, "TITLE"))
    found = _lots_named({n for m in _TITLE_LOT.finditer(title or "") if (n := _number(m[1]))}, ids)
    if len(found) != 1:
        key = _key(title)
        found = [lot_id for lot_id in ids if key and titles[lot_id] == key]
    if len(found) != 1 and position is not None:
        found = [ids[position]]
    return found if len(found) == 1 else []


def _lots_named(numbers: set[int], ids: list[str]) -> list[str]:
    """The lots whose label is a single number among `numbers`."""
    found = []
    for lot_id in ids:
        own = _lot_numbers(lot_id)
        if numbers and len(own) == 1 and own <= numbers:
            found.append(lot_id)
    return found


def _result(awards: list[tuple[ET.Element, bool]]) -> dict:
    awarded = [
        (a, shared, won)
        for a, shared in awards
        if (won := _either(_find(a, "AWARDED_CONTRACT"), _find(a, "AWARDED_PRIZE"))) is not None
    ]
    unawarded = [a for a, _ in awards if _find(a, "NO_AWARDED_CONTRACT") is not None]
    result_code = "selec-w" if awarded else "clos-nw" if awards else None
    reason = None
    if not awarded:
        for a in unawarded:
            reason = next(
                (
                    code
                    for c in _find(a, "NO_AWARDED_CONTRACT")
                    if (code := NON_AWARD_REASONS.get(_local(c.tag)))
                ),
                reason,
            )

    winners, values, currencies, dates, bids, bids_sme = [], [], set(), [], [], []
    lowest = highest = None
    split = False
    for award, shared, won in awarded:
        split = split or shared
        value, currency = _amount(_either(_find(won, "VALUES/VAL_TOTAL"), _find(won, "VAL_PRIZE")))
        values.append(value)
        currencies.add(currency)
        dates.append(
            to_date(_text(won, "DATE_CONCLUSION_CONTRACT") or _text(won, "DATE_DECISION_JURY"))
        )
        bids.append(
            to_int(
                _text(won, "TENDERS/NB_TENDERS_RECEIVED")
                or _text(won, "PARTICIPANTS/NB_PARTICIPANTS")
            )
        )
        bids_sme.append(
            to_int(
                _text(won, "TENDERS/NB_TENDERS_RECEIVED_SME")
                or _text(won, "PARTICIPANTS/NB_PARTICIPANTS_SME")
            )
        )
        lowest = lowest or _amount(_find(won, "VALUES/VAL_RANGE_TOTAL/LOW"))[0]
        highest = highest or _amount(_find(won, "VALUES/VAL_RANGE_TOTAL/HIGH"))[0]
        parties = [c for c in won.iter() if _local(c.tag) in ("CONTRACTOR", "WINNER")]
        for party in parties:
            address = _either(_find(party, "ADDRESS_CONTRACTOR"), _find(party, "ADDRESS_WINNER"))
            country = _country(_attr(address, "COUNTRY", "VALUE"))
            ids = polish_ids(_text(address, "NATIONALID"), country)
            winners.append(
                Winner(
                    tender_id=_text(award, "CONTRACT_NO"),
                    org_id=None,
                    name=_text(address, "OFFICIALNAME"),
                    company_id=_text(address, "NATIONALID"),
                    nip=ids[0],
                    regon=ids[1],
                    natural_person=None,
                    size=None,
                    sme=_flag(party, "SME", "NO_SME"),
                    city=_text(address, "TOWN"),
                    nuts=_attr(address, "NUTS", "CODE"),
                    country=country,
                    tender_value=value,
                    currency=currency,
                    rank=None,
                )
            )
    complete = bool(awarded) and not split and None not in values and len(currencies) == 1
    known_dates = [d for d in dates if d]
    return {
        "result_code": result_code,
        "non_award_reason": reason,
        "bids_received": next((b for b in bids if b is not None), None),
        "bids_sme": next((b for b in bids_sme if b is not None), None),
        "lowest_tender_value": lowest,
        "highest_tender_value": highest,
        "awarded_value": sum(values, Decimal(0)) if complete else None,
        "awarded_currency": currencies.pop() if complete else None,
        "contract_date": min(known_dates) if known_dates else None,
        "framework_max_value": None,
        "framework_max_currency": None,
        "winners": winners,
    }


# -- element helpers (by local name: the defence forms use another namespace)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _kids(el: ET.Element | None) -> list[ET.Element]:
    return list(el) if el is not None else []


def _all(el: ET.Element | None, path: str) -> list[ET.Element]:
    found = [el] if el is not None else []
    for name in path.split("/"):
        found = [c for parent in found for c in parent if _local(c.tag) == name]
    return found


def _find(el: ET.Element | None, path: str) -> ET.Element | None:
    found = _all(el, path)
    return found[0] if found else None


def _either(*elements: ET.Element | None) -> ET.Element | None:
    """The first element found. Not `a or b`: an element without children is falsy."""
    return next((el for el in elements if el is not None), None)


def _text(el: ET.Element | None, path: str) -> str | None:
    found = _find(el, path)
    return clean(found.text) if found is not None else None


def _attr(el: ET.Element | None, path: str, attribute: str) -> str | None:
    found = _find(el, path)
    return clean(found.get(attribute)) if found is not None else None


def _flag(el: ET.Element | None, yes: str, no: str) -> bool | None:
    """True when element `yes` is there, False when `no` is, else None."""
    if _find(el, yes) is not None:
        return True
    return False if _find(el, no) is not None else None


def _ptext(el: ET.Element | None) -> str | None:
    """Free text: the element's paragraphs, one a line, with contact details masked."""
    if el is None:
        return None
    paragraphs = [clean("".join(p.itertext())) for p in el if _local(p.tag) == "P"]
    text = "\n".join(p for p in paragraphs if p) if paragraphs else clean("".join(el.itertext()))
    return mask(text) if text else None


def _amount(el: ET.Element | None) -> tuple[Decimal | None, str | None]:
    if el is None or not el.text:
        return None, None
    value = to_decimal(el.text.replace(" ", "").replace(",", "."))
    return value, el.get("CURRENCY") if value is not None else None


def _money(value: Decimal | None, currency: str | None) -> str:
    return f"{value:f} {currency or ''}".strip() if value is not None else "not given"


def _labelled(label: str, text: str | None) -> str | None:
    return f"{label}: {text}" if text else None


def _value_text(el: ET.Element | None) -> str | None:
    """An F14 old or new value: text, a date and time, or CPV codes."""
    if el is None:
        return None
    parts = []
    for child in el:
        name = _local(child.tag)
        if name == "TEXT":
            parts.append(_ptext(child))
        elif name in ("DATE", "TIME"):
            parts.append(clean(child.text))
        elif name in ("CPV_MAIN", "CPV_ADDITIONAL"):
            parts.append(_attr(child, "CPV_CODE", "CODE"))
    return " ".join(p for p in parts if p) or None


def _contract_nature(contract: ET.Element | None) -> str | None:
    nature = _attr(contract, "TYPE_CONTRACT", "CTYPE")
    return nature.lower() if nature else None


def _cpv_codes(lot_id: str | None, el: ET.Element | None, main: str | None = None) -> list[CpvCode]:
    codes = [CpvCode(lot_id, main, True)] if main else []
    for path, is_main in (("CPV_MAIN/CPV_CODE", True), ("CPV_ADDITIONAL/CPV_CODE", False)):
        for code_el in _all(el, path):
            code = clean(code_el.get("CODE"))
            if code and code not in (c.code for c in codes):
                codes.append(CpvCode(lot_id, code, is_main))
    return codes


def _compact_date(value: str | None) -> dt.date | None:
    """`20240102` as a date."""
    if not value or not re.fullmatch(r"\d{8}", value.strip()):
        return None
    return to_date(f"{value[:4]}-{value[4:6]}-{value[6:8]}")


def _local_deadline(date_text: str | None, time_text: str | None) -> dt.datetime | None:
    day = to_date(date_text)
    if day is None:
        return None
    match = _CLOCK.fullmatch((time_text or "").strip())
    try:
        clock = dt.time(*(int(part) for part in match.groups(0))) if match else dt.time(0, 0)
    except ValueError:  # 25:00, 10:75
        clock = dt.time(0, 0)
    return dt.datetime.combine(day, clock, tzinfo=LOCAL_TIME)


def _ojs_number(value: str | None) -> str | None:
    """`2023/S 238-748444` as `748444-2023`."""
    match = _OJS_REFERENCE.search(value or "")
    return publication_number(f"{match[2]}-{match[1]}") if match else None


def _language(code: str | None) -> str | None:
    return LANGUAGES.get(code.upper(), code) if code else None


def _country(code: str | None) -> str | None:
    return COUNTRIES.get(code.upper(), code) if code else None


def _key(text: str | None) -> str | None:
    return re.sub(r"\W+", " ", text).strip().lower() if text else None


def _lot_numbers(text: str) -> set[int]:
    """The lot numbers a lot label names: `Część 2` {2}, `II` {2}, `1,2` {1, 2}, `1-3` {1, 2, 3}.

    Roman numerals count only as whole words, and only in labels with no Arabic digits:
    in `2 i 3` the `i` is Polish for "and".
    """
    words = _LOT_WORDS.sub(" ", text.lower())
    pattern = r"\d+|-" if re.search(r"\d", words) else r"\b[ivxlc]+\b|-"
    tokens = re.findall(pattern, words)
    numbers: list[int] = []
    pending_range = False
    for token in tokens:
        if token == "-":
            pending_range = bool(numbers)
            continue
        value = _number(token)
        if value is None:
            continue
        if pending_range and numbers and value > numbers[-1]:
            numbers.extend(range(numbers[-1] + 1, value + 1))
        else:
            numbers.append(value)
        pending_range = False
    return set(numbers)


def _number(token: str) -> int | None:
    token = token.lower()
    return int(token) if token.isdigit() else _roman(token)


def _roman(token: str) -> int | None:
    if not _ROMAN.match(token):
        return None
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    total = 0
    for current, following in zip(token, [*token[1:], ""], strict=True):
        value = values[current]
        total += -value if following and values[following] > value else value
    return total


def _weight(text: str | None) -> tuple[Decimal, str | None] | None:
    """A weighting's number and code: `40%` per-exa, `40 pkt` poi-exa, a bare `40` no code yet."""
    match = _WEIGHT.match((text or "").strip())
    if not match:
        return None
    value = to_decimal(match[1].replace(",", "."))
    unit = (match[2] or "").lower()
    if value is None:
        return None
    if unit.startswith("%") or unit.startswith("/"):
        return value, "per-exa"
    if unit:
        return value, "poi-exa"
    return value, None
