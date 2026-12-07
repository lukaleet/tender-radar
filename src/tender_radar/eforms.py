"""eForms notice parser: one notice's XML in, plain records out (build plan 1.4).

Deterministic and standard library only, so the pipeline can run it in a Python UDF on
serverless compute: no LLM where a parser is exact (docs/plan.md, Pipeline layers; P1). The
old TED schema of early 2024 gets its own parser with the same output (1.4b, D7).

`parse(xml)` returns one dict per notice (`Notice` as a dict). Silver splits it into its
tables: the notice itself, `buyers`, `lots` (each with its criteria, result and winners),
`cpv_codes` and `sections`, the text that `tenders_get` returns and search indexes.

Choices (DR-50), besides the rules in `records.py` that both parsers follow:
- Codes stay as eForms publishes them (the eForms code lists); gold maps them to labels.
- Text in several languages: the notice's own language first, else the first one given.
- Deadlines are built from the date and the time with its offset.
- A lot's winners are its own tenders that a signed contract names. A lot result can also
  list the tenders ranked after the winner, and one contract can cover several lots, so
  neither list alone is right (1.4a). With no signed contract, a lot whose winner was chosen
  (`selec-w`) falls back to its listed tenders ranked first or unranked.
- Zero estimates (121 of 786 lot estimates on 2 December 2026) and the award date
  2000-01-01 that eSenders put in a mandatory field (297 notices that day) are placeholders.
- A change notice names the notice it changes either by publication number or by notice
  UUID with a version suffix; the parser fills whichever of the two fields applies.
- An organisation marked as a natural person keeps only its city, region, country and size.
  On 2 December 2026, 13 of the 73 e-mail addresses in free text looked like a person's name.
"""

from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict
from decimal import Decimal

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
    check_number,
    polish_ids,
    read_xml,
    sme_from_size,
)
from tender_radar.records import award_line as _award_line
from tender_radar.records import clean as _clean
from tender_radar.records import distinct as _distinct
from tender_radar.records import join as _join
from tender_radar.records import lines as _lines
from tender_radar.records import mask as _mask
from tender_radar.records import positive as _positive
from tender_radar.records import publication_number as _publication_number
from tender_radar.records import to_bool as _bool
from tender_radar.records import to_date as _date
from tender_radar.records import to_decimal as _decimal
from tender_radar.records import to_int as _int

__all__ = ["ParseError", "from_root", "parse", "parse_notice"]

NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
    "efac": "http://data.europa.eu/p27/eforms-ubl-extension-aggregate-components/1",
    "efbc": "http://data.europa.eu/p27/eforms-ubl-extension-basic-components/1",
    "efext": "http://data.europa.eu/p27/eforms-ubl-extensions/1",
}
ROOTS = {
    "{urn:oasis:names:specification:ubl:schema:xsd:ContractNotice-2}ContractNotice",
    "{urn:oasis:names:specification:ubl:schema:xsd:ContractAwardNotice-2}ContractAwardNotice",
    "{urn:oasis:names:specification:ubl:schema:xsd:PriorInformationNotice-2}PriorInformationNotice",
}
EXT = "ext:UBLExtensions/ext:UBLExtension/ext:ExtensionContent/efext:EformsExtension"

SELECTION_CATEGORIES = (
    (("slc-suit", "sui-act"), "suitability"),
    (("slc-stand", "ef-stan"), "economic_financial"),
    (("slc-abil", "tp-abil"), "technical_professional"),
)

_OFFSET = re.compile(r"(Z|[+-]\d{2}:\d{2})$")
_UUID_VERSION = re.compile(
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(-\d{2})?"
)


def parse(xml: str, publication_number: str | None = None) -> dict:
    """Parse one eForms notice into a plain dict (see `Notice`)."""
    return asdict(parse_notice(xml, publication_number))


def parse_notice(xml: str, publication_number: str | None = None) -> Notice:
    """Parse one eForms notice. `publication_number`, when given, must match the XML's."""
    return from_root(read_xml(xml), publication_number)


def from_root(root: ET.Element, publication_number: str | None = None) -> Notice:
    """Parse an eForms notice already read with `records.read_xml`."""
    if root.tag not in ROOTS:
        raise ParseError(f"not an eForms notice: {root.tag}")
    return _Parser(root).notice(publication_number)


class _Parser:
    def __init__(self, root: ET.Element) -> None:
        self.root = root
        self.ext = root.find(EXT, NS)
        self.lang = _text(root, "cbc:NoticeLanguageCode")
        self.orgs = self._organisations()
        self.sections = Sections()

    # -- helpers bound to the notice language

    def text(self, el: ET.Element | None, path: str) -> str | None:
        """Free text in the notice language, with e-mail addresses and phone numbers masked."""
        return _mask(_text(el, path, self.lang))

    def add_section(
        self, lot_id: str | None, key: str, title: str, text: str | None, unless: str | None = None
    ) -> None:
        self.sections.add(lot_id, key, title, text, unless)

    # -- the notice

    def notice(self, given_number: str | None) -> Notice:
        root, ext = self.root, self.ext
        number = check_number(_text(ext, "efac:Publication/efbc:NoticePublicationID"), given_number)

        project = root.find("cac:ProcurementProject", NS)
        process = root.find("cac:TenderingProcess", NS)
        notice_type = root.find("cbc:NoticeTypeCode", NS)
        estimated, estimated_ccy = _estimate(
            _first(project, "cac:RequestedTenderTotal/cbc:EstimatedOverallContractAmount")
        )
        notice_value, notice_value_ccy = _amount(_first(ext, "efac:NoticeResult/cbc:TotalAmount"))
        changes = _first(ext, "efac:Changes")
        changed = _text(changes, "efbc:ChangedNoticeIdentifier")
        modification = _first(ext, "efac:ContractModification")
        lot_elements = root.findall("cac:ProcurementProjectLot", NS)

        title = self.text(project, "cbc:Name")
        description = self.text(project, "cbc:Description")
        self.add_section(None, "notice", "Description", _join([title, description]))
        self.add_section(
            None, "notice_note", "Additional information", self.text(project, "cbc:Note")
        )
        self.add_section(None, "procedure", "Procedure", self.text(process, "cbc:Description"))
        self.add_section(None, "exclusion_grounds", "Exclusion grounds", self._exclusion_grounds())
        self.add_section(None, "justification", "Justification", self._justification(process))
        self.add_section(None, "change", "Change", self._changes_text(changes))
        self.add_section(None, "modification", "Modification", self._changes_text(modification))

        previous = [
            _publication_number(el.text)
            for el in root.iterfind(".//cac:NoticeDocumentReference/cbc:ID", NS)
            if el.get("schemeName") == "ojs-notice-id" and el.text
        ]
        cpv_codes = _cpv_codes(None, project)
        results = self._results()
        lots = []
        for lot_el in lot_elements:
            lot = self._lot(lot_el, results)
            lots.append(lot)
            cpv_codes += _cpv_codes(lot.lot_id, lot_el.find("cac:ProcurementProject", NS))

        return Notice(
            publication_number=number,
            ted_url=TED_URL.format(publication_number=number),
            schema_family="eforms",
            sdk_version=_text(root, "cbc:CustomizationID"),
            legacy_form=None,
            notice_uuid=_text(root, "cbc:ID"),
            notice_version=_text(root, "cbc:VersionID"),
            procedure_id=_text(root, "cbc:ContractFolderID"),
            notice_type=_clean(notice_type.text) if notice_type is not None else None,
            form_type=notice_type.get("listName") if notice_type is not None else None,
            notice_subtype=_text(ext, "efac:NoticeSubType/cbc:SubTypeCode"),
            publication_date=_date(_text(ext, "efac:Publication/efbc:PublicationDate")),
            ojs_issue=_text(ext, "efac:Publication/efbc:GazetteID"),
            issue_date=_date(_text(root, "cbc:IssueDate")),
            language=self.lang,
            regulatory_domain=_text(root, "cbc:RegulatoryDomain"),
            title=title,
            description=description,
            internal_id=_text(project, "cbc:ID"),
            contract_nature=_text(project, "cbc:ProcurementTypeCode"),
            main_cpv=_text(project, "cac:MainCommodityClassification/cbc:ItemClassificationCode"),
            procedure_type=_text(process, "cbc:ProcedureCode"),
            accelerated=_bool(
                _code(
                    process,
                    "cac:ProcessJustification/cbc:ProcessReasonCode",
                    "accelerated-procedure",
                )
            ),
            estimated_value=estimated,
            estimated_currency=estimated_ccy,
            notice_value=notice_value,
            notice_value_currency=notice_value_ccy,
            award_date=_date(_text(root, "cac:TenderResult/cbc:AwardDate")),
            place_nuts=_texts(project, "cac:RealizedLocation/cac:Address/cbc:CountrySubentityCode"),
            place_countries=_texts(
                project, "cac:RealizedLocation/cac:Address/cac:Country/cbc:IdentificationCode"
            ),
            previous_notices=_distinct(previous),
            changed_notice_uuid=_changed_uuid(changed),
            changed_publication_number=None
            if _changed_uuid(changed)
            else _publication_number(changed),
            change_reason_code=_text(changes, "efac:ChangeReason/cbc:ReasonCode"),
            modified_contract_id=_text(modification, "efbc:ModifiedContractIdentifier"),
            modification_reason_code=_text(modification, "efac:ChangeReason/cbc:ReasonCode"),
            lot_count=len(lot_elements),
            buyers=self._buyers(),
            lots=lots,
            cpv_codes=cpv_codes,
            sections=self.sections,
        )

    # -- organisations and buyers

    def _organisations(self) -> dict[str, dict]:
        orgs = {}
        for org in _all(self.ext, "efac:Organizations/efac:Organization"):
            company = org.find("efac:Company", NS)
            org_id = _text(company, "cac:PartyIdentification/cbc:ID")
            natural = _text(org, "efbc:NaturalPersonIndicator") == "true"
            orgs[org_id] = {
                "name": None if natural else self.text(company, "cac:PartyName/cbc:Name"),
                "company_id": None
                if natural
                else _text(company, "cac:PartyLegalEntity/cbc:CompanyID"),
                "natural_person": natural,
                "size": _text(company, "efbc:CompanySizeCode"),
                "city": self.text(company, "cac:PostalAddress/cbc:CityName"),
                "nuts": _text(company, "cac:PostalAddress/cbc:CountrySubentityCode"),
                "country": _text(company, "cac:PostalAddress/cac:Country/cbc:IdentificationCode"),
                "website": None if natural else _text(company, "cbc:WebsiteURI"),
            }
        return orgs

    def _review_nips(self) -> dict[str, set[str]]:
        """The NIP of each review or mediation body of the notice, with the names it goes by."""
        nips: dict[str, set[str]] = {}
        roles = ("AppealReceiverParty", "AppealInformationParty", "MediationParty")
        for role in roles:
            for org_id in _texts(
                self.root, f".//cac:AppealTerms/cac:{role}/cac:PartyIdentification/cbc:ID"
            ):
                org = self.orgs.get(org_id, {})
                nip = polish_ids(org.get("company_id"), org.get("country"))[0]
                if nip:
                    nips.setdefault(nip, set()).add(_name_key(org.get("name")))
        return nips

    def _buyers(self) -> list[Buyer]:
        review_nips = self._review_nips()
        buyers = []
        for party in self.root.findall("cac:ContractingParty", NS):
            org_id = _text(party, "cac:Party/cac:PartyIdentification/cbc:ID")
            if org_id is None:
                # Not a buyer: some 2024 notices add a contracting party that only wraps the
                # TED eSender as a service provider and names no organisation (1.7f).
                continue
            org = self.orgs.get(org_id, {})
            ids = polish_ids(org.get("company_id"), org.get("country"))
            review_names = review_nips.get(ids[0]) if ids[0] else None
            if review_names and _name_key(org.get("name")) not in review_names:
                # The review body's NIP under another name: the publisher pasted it in (DR-76).
                ids = (None, ids[1])
            buyers.append(
                Buyer(
                    org_id=org_id,
                    position=len(buyers),
                    name=org.get("name"),
                    company_id=org.get("company_id"),
                    nip=ids[0],
                    regon=ids[1],
                    city=org.get("city"),
                    nuts=org.get("nuts"),
                    country=org.get("country"),
                    legal_type=_code(
                        party, "cac:ContractingPartyType/cbc:PartyTypeCode", "buyer-legal-type"
                    ),
                    activity=_text(party, "cac:ContractingActivity/cbc:ActivityTypeCode"),
                    website=org.get("website"),
                    buyer_profile=_text(party, "cbc:BuyerProfileURI"),
                )
            )
        return buyers

    # -- results

    def _results(self) -> dict:
        result = _first(self.ext, "efac:NoticeResult")
        tenders = {}
        for tender in _all(result, "efac:LotTender"):
            value, currency = _amount(_first(tender, "cac:LegalMonetaryTotal/cbc:PayableAmount"))
            tenders[_text(tender, "cbc:ID")] = {
                "value": value,
                "currency": currency,
                "rank": _int(_text(tender, "cbc:RankCode")),
                "party": _text(tender, "efac:TenderingParty/cbc:ID"),
                "lot": _text(tender, "efac:TenderLot/cbc:ID"),
            }
        parties = {
            _text(party, "cbc:ID"): _texts(party, "efac:Tenderer/cbc:ID")
            for party in _all(result, "efac:TenderingParty")
        }
        contracts = {
            _text(contract, "cbc:ID"): {
                "date": _date(_text(contract, "cbc:IssueDate")),
                "tenders": _texts(contract, "efac:LotTender/cbc:ID"),
            }
            for contract in _all(result, "efac:SettledContract")
        }
        by_lot: dict[str | None, list[ET.Element]] = {}
        for lot_result in _all(result, "efac:LotResult"):
            by_lot.setdefault(_text(lot_result, "efac:TenderLot/cbc:ID"), []).append(lot_result)
        return {"tenders": tenders, "parties": parties, "contracts": contracts, "by_lot": by_lot}

    def _lot_result(self, lot_id: str | None, results: dict) -> dict:
        lot_results = results["by_lot"].get(lot_id, [])
        codes = [_text(r, "cbc:TenderResultCode") for r in lot_results]
        result_code = next((c for c in codes if c), None)
        contracted = {t for c in results["contracts"].values() for t in c["tenders"]}
        tenders = results["tenders"]
        winning = [
            t for t, tender in tenders.items() if tender["lot"] == lot_id and t in contracted
        ]
        if not winning and result_code == "selec-w":
            listed = _distinct([t for r in lot_results for t in _texts(r, "efac:LotTender/cbc:ID")])
            winning = [t for t in listed if tenders.get(t, {}).get("rank") in (None, 1)]
        statistics: dict[str, int | None] = {}
        for r in lot_results:
            for stat in _all(r, "efac:ReceivedSubmissionsStatistics"):
                statistics.setdefault(
                    _text(stat, "efbc:StatisticsCode"), _int(_text(stat, "efbc:StatisticsNumeric"))
                )
        lowest = _amount(_first_of(lot_results, "cbc:LowerTenderAmount"))[0]
        highest = _amount(_first_of(lot_results, "cbc:HigherTenderAmount"))[0]
        # A maximum of 0 or below is a placeholder, as for estimates.
        maxima = [
            _estimate(_first(r, "efac:FrameworkAgreementValues/cbc:MaximumValueAmount"))
            for r in lot_results
        ]
        maxima = [(value, currency) for value, currency in maxima if value is not None]
        max_currencies = {currency for _, currency in maxima}
        one_currency = bool(maxima) and len(max_currencies) == 1

        winners = []
        for tender_id in winning:
            tender = results["tenders"].get(tender_id, {})
            for org_id in results["parties"].get(tender.get("party"), []) or [None]:
                org = self.orgs.get(org_id, {})
                ids = polish_ids(org.get("company_id"), org.get("country"))
                winners.append(
                    Winner(
                        tender_id=tender_id,
                        org_id=org_id,
                        name=org.get("name"),
                        company_id=org.get("company_id"),
                        nip=ids[0],
                        regon=ids[1],
                        natural_person=org.get("natural_person", False),
                        size=org.get("size"),
                        sme=sme_from_size(org.get("size")),
                        city=org.get("city"),
                        nuts=org.get("nuts"),
                        country=org.get("country"),
                        tender_value=tender.get("value"),
                        currency=tender.get("currency"),
                        rank=tender.get("rank"),
                    )
                )

        values = [results["tenders"].get(t, {}).get("value") for t in winning]
        currencies = {results["tenders"].get(t, {}).get("currency") for t in winning}
        complete = bool(winning) and None not in values and len(currencies) == 1
        contract_dates = [
            c["date"]
            for c in results["contracts"].values()
            if c["date"] and set(c["tenders"]) & set(winning)
        ]
        return {
            "result_code": result_code,
            "non_award_reason": next(
                (
                    c
                    for r in lot_results
                    if (c := _text(r, "efac:DecisionReason/efbc:DecisionReasonCode"))
                ),
                None,
            ),
            "bids_received": statistics.get("tenders"),
            "bids_sme": statistics.get("t-sme"),
            "lowest_tender_value": lowest,
            "highest_tender_value": highest,
            "awarded_value": sum(values, Decimal(0)) if complete else None,
            "awarded_currency": currencies.pop() if complete else None,
            "contract_date": min(contract_dates) if contract_dates else None,
            "framework_max_value": max(v for v, _ in maxima) if one_currency else None,
            "framework_max_currency": max_currencies.pop() if one_currency else None,
            "winners": winners,
        }

    # -- lots

    def _lot(self, lot_el: ET.Element, results: dict) -> Lot:
        lot_id = _text(lot_el, "cbc:ID")
        project = lot_el.find("cac:ProcurementProject", NS)
        process = lot_el.find("cac:TenderingProcess", NS)
        terms = lot_el.find("cac:TenderingTerms", NS)
        estimated, estimated_ccy = _estimate(
            _first(project, "cac:RequestedTenderTotal/cbc:EstimatedOverallContractAmount")
        )
        duration = _first(project, "cac:PlannedPeriod/cbc:DurationMeasure")
        deadline = _first(process, "cac:TenderSubmissionDeadlinePeriod")
        framework = _code(
            process, "cac:ContractingSystem/cbc:ContractingSystemTypeCode", "framework-agreement"
        )
        participation = _first(process, "cac:ParticipationRequestReceptionPeriod")
        selection = [
            SelectionCriterion(
                type=_text(criterion, "cbc:TendererRequirementTypeCode"),
                category=_selection_category(_text(criterion, "cbc:TendererRequirementTypeCode")),
                description=self.text(criterion, "cbc:Description"),
            )
            for criterion in _all(terms, f"{EXT}/efac:SelectionCriteria")
        ]
        award = [
            self._award_criterion(c)
            for c in _all(
                terms, "cac:AwardingTerms/cac:AwardingCriterion/cac:SubordinateAwardingCriterion"
            )
        ]
        requirement = "cac:TendererQualificationRequest/cac:SpecificTendererRequirement"
        requirement_code = f"{requirement}/cbc:TendererRequirementTypeCode"
        source = _code(terms, requirement_code, "selection-criteria-source") or _code(
            self.root.find("cac:TenderingTerms", NS), requirement_code, "selection-criteria-source"
        )

        title = self.text(project, "cbc:Name")
        description = self.text(project, "cbc:Description")
        heading = f"Lot {lot_id}" if lot_id else "Lot"
        self.add_section(lot_id, "lot", heading, _join([title, description]), unless="notice")
        self.add_section(
            lot_id,
            "lot_note",
            f"{heading}: additional information",
            self.text(project, "cbc:Note"),
            unless="notice_note",
        )
        self.add_section(
            lot_id,
            "selection_criteria",
            f"{heading}: selection criteria",
            _lines(f"{c.category}: {c.description}" for c in selection if c.description),
        )
        self.add_section(
            lot_id,
            "award_criteria",
            f"{heading}: award criteria",
            _lines(_award_line(c) for c in award),
        )
        self.add_section(
            lot_id,
            "contract_conditions",
            f"{heading}: contract conditions",
            _lines(
                self.text(r, "cbc:Description")
                for r in _all(terms, "cac:ContractExecutionRequirement")
                if _attr(r, "cbc:ExecutionRequirementCode", "listName") == "conditions"
            ),
        )
        self.add_section(
            lot_id,
            "guarantee",
            f"{heading}: tender guarantee",
            self.text(terms, "cac:RequiredFinancialGuarantee/cbc:Description"),
        )
        self.add_section(
            lot_id,
            "options",
            f"{heading}: options",
            self.text(project, "cac:ContractExtension/cbc:OptionsDescription"),
        )
        self.add_section(
            lot_id,
            "payment_terms",
            f"{heading}: payment terms",
            self.text(terms, "cac:PaymentTerms/cbc:Note"),
        )

        return Lot(
            lot_id=lot_id,
            internal_id=_text(project, "cbc:ID"),
            title=title,
            description=description,
            contract_nature=_text(project, "cbc:ProcurementTypeCode"),
            main_cpv=_text(project, "cac:MainCommodityClassification/cbc:ItemClassificationCode"),
            estimated_value=estimated,
            estimated_currency=estimated_ccy,
            duration_value=_decimal(duration.text) if duration is not None else None,
            duration_unit=duration.get("unitCode") if duration is not None else None,
            start_date=_date(_text(project, "cac:PlannedPeriod/cbc:StartDate")),
            end_date=_date(_text(project, "cac:PlannedPeriod/cbc:EndDate")),
            place_nuts=_texts(project, "cac:RealizedLocation/cac:Address/cbc:CountrySubentityCode"),
            place_countries=_texts(
                project, "cac:RealizedLocation/cac:Address/cac:Country/cbc:IdentificationCode"
            ),
            submission_deadline=_deadline(
                _text(deadline, "cbc:EndDate"), _text(deadline, "cbc:EndTime")
            ),
            participation_deadline=_deadline(
                _text(participation, "cbc:EndDate"), _text(participation, "cbc:EndTime")
            ),
            documents_url=self._documents_url(terms),
            submission_url=_text(terms, "cac:TenderRecipientParty/cbc:EndpointID"),
            framework_agreement=framework,
            framework={"none": False, None: None}.get(framework, True),
            dps=_code(process, "cac:ContractingSystem/cbc:ContractingSystemTypeCode", "dps-usage"),
            eu_funded={"eu-funds": True, "no-eu-funds": False}.get(
                _code(terms, "cbc:FundingProgramCode", "eu-funded")
            ),
            sme_suitable=_bool(_text(project, "cbc:SMESuitableIndicator")),
            guarantee_required=_bool(
                _text(terms, "cac:RequiredFinancialGuarantee/cbc:GuaranteeTypeCode")
            ),
            selection_criteria_source=source,
            selection_criteria=selection,
            award_criteria=award,
            **self._lot_result(lot_id, results),
        )

    def _award_criterion(self, criterion: ET.Element) -> AwardCriterion:
        parameter = _first(criterion, f"{EXT}/efac:AwardCriterionParameter")
        code = _first(parameter, "efbc:ParameterCode")
        return AwardCriterion(
            type=_text(criterion, "cbc:AwardingCriterionTypeCode"),
            name=self.text(criterion, "cbc:Name"),
            description=self.text(criterion, "cbc:Description"),
            weight=_decimal(_text(parameter, "efbc:ParameterNumeric")),
            weight_code=_clean(code.text) if code is not None else None,
            weight_kind=code.get("listName") if code is not None else None,
        )

    def _documents_url(self, terms: ET.Element | None) -> str | None:
        references = _all(terms, "cac:CallForTendersDocumentReference")
        references.sort(key=lambda r: _text(r, "cbc:DocumentType") != "non-restricted-document")
        for reference in references:
            url = _text(reference, "cac:Attachment/cac:ExternalReference/cbc:URI")
            if url:
                return url
        return None

    # -- notice-level text

    def _exclusion_grounds(self) -> str | None:
        terms = self.root.find("cac:TenderingTerms", NS)
        lines = []
        for requirement in _all(
            terms, "cac:TendererQualificationRequest/cac:SpecificTendererRequirement"
        ):
            code = requirement.find("cbc:TendererRequirementTypeCode", NS)
            description = self.text(requirement, "cbc:Description")
            if code is not None and code.get("listName") == "exclusion-ground" and description:
                lines.append(f"{_clean(code.text)}: {description}")
        return _lines(lines)

    def _justification(self, process: ET.Element | None) -> str | None:
        lines = []
        for justification in _all(process, "cac:ProcessJustification"):
            code = justification.find("cbc:ProcessReasonCode", NS)
            accelerated = code is not None and code.get("listName") == "accelerated-procedure"
            if accelerated and _bool(code.text) is not True:
                continue
            text = _join(
                [
                    self.text(justification, "cbc:ProcessReason"),
                    self.text(justification, "cbc:Description"),
                ],
                " ",
            )
            prefix = (
                "accelerated" if accelerated else _clean(code.text) if code is not None else None
            )
            if text or prefix:
                lines.append(": ".join(p for p in (prefix, text) if p))
        return _lines(lines)

    def _changes_text(self, changes: ET.Element | None) -> str | None:
        if changes is None:
            return None
        lines = [self.text(changes, "efac:ChangeReason/efbc:ReasonDescription")]
        for change in _all(changes, "efac:Change"):
            sections = _texts(change, "efac:ChangedSection/efbc:ChangedSectionIdentifier")
            text = self.text(change, "efbc:ChangeDescription")
            if text:
                lines.append(f"{', '.join(sections)}: {text}" if sections else text)
        return _lines(lines)


# -- module helpers


def _all(el: ET.Element | None, path: str) -> list[ET.Element]:
    return el.findall(path, NS) if el is not None else []


def _name_key(name: str | None) -> str:
    return " ".join((name or "").lower().split())


def _first(el: ET.Element | None, path: str) -> ET.Element | None:
    return el.find(path, NS) if el is not None else None


def _first_of(elements: list[ET.Element], path: str) -> ET.Element | None:
    return next((found for el in elements if (found := el.find(path, NS)) is not None), None)


def _text(el: ET.Element | None, path: str, lang: str | None = None) -> str | None:
    found = [e for e in _all(el, path) if _clean(e.text)]
    if not found:
        return None
    preferred = [e for e in found if lang and e.get("languageID") == lang]
    return _clean((preferred or found)[0].text)


def _texts(el: ET.Element | None, path: str) -> list[str]:
    return _distinct(_clean(e.text) for e in _all(el, path))


def _code(el: ET.Element | None, path: str, list_name: str) -> str | None:
    return next(
        (
            _clean(e.text)
            for e in _all(el, path)
            if e.get("listName") == list_name and _clean(e.text)
        ),
        None,
    )


def _attr(el: ET.Element | None, path: str, attribute: str) -> str | None:
    found = _first(el, path)
    return found.get(attribute) if found is not None else None


def _amount(el: ET.Element | None) -> tuple[Decimal | None, str | None]:
    if el is None:
        return None, None
    value = _decimal(el.text)
    return value, el.get("currencyID") if value is not None else None


def _estimate(el: ET.Element | None) -> tuple[Decimal | None, str | None]:
    return _positive(*_amount(el))


def _changed_uuid(value: str | None) -> str | None:
    match = _UUID_VERSION.fullmatch(value.strip().lower()) if value else None
    return match[1] if match else None


def _deadline(date_text: str | None, time_text: str | None) -> dt.datetime | None:
    """A deadline from eForms' date and time, each of which may carry an offset."""
    day = _date(date_text)
    if day is None:
        return None
    time_text = (time_text or "").strip()
    offset = _OFFSET.search(time_text) or _OFFSET.search((date_text or "").strip())
    zone = offset.group(1).replace("Z", "+00:00") if offset else "+00:00"
    clock = _OFFSET.sub("", time_text) or "00:00:00"
    try:
        return dt.datetime.fromisoformat(f"{day.isoformat()}T{clock}{zone}")
    except ValueError:
        return None


def _selection_category(code: str | None) -> str:
    for prefixes, category in SELECTION_CATEGORIES:
        if code and code.startswith(prefixes):
            return category
    return "other"


def _cpv_codes(lot_id: str | None, project: ET.Element | None) -> list[CpvCode]:
    codes = []
    for path, is_main in (
        ("cac:MainCommodityClassification/cbc:ItemClassificationCode", True),
        ("cac:AdditionalCommodityClassification/cbc:ItemClassificationCode", False),
    ):
        for el in _all(project, path):
            code = _clean(el.text)
            if code and el.get("listName", "cpv") == "cpv" and code not in (c.code for c in codes):
                codes.append(CpvCode(lot_id, code, is_main))
    return codes
