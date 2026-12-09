import datetime as dt
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import pytest

from tender_radar import eforms

FIXTURES = Path(__file__).parent / "fixtures" / "eforms"
CET = dt.timezone(dt.timedelta(hours=1))


def fixture(number: str) -> str:
    return (FIXTURES / f"{number}.xml").read_text(encoding="utf-8")


def notice(number: str) -> eforms.Notice:
    return eforms.parse_notice(fixture(number), number)


def lot(parsed: eforms.Notice, lot_id: str) -> eforms.Lot:
    return next(lot for lot in parsed.lots if lot.lot_id == lot_id)


def section_keys(parsed: eforms.Notice) -> list[tuple[str | None, str]]:
    return [(s.lot_id, s.key) for s in parsed.sections]


# -- every fixture


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.xml")), ids=lambda p: p.stem)
def test_every_fixture_parses_without_personal_data(path):
    parsed = eforms.parse(path.read_text(encoding="utf-8"))
    assert parsed["publication_number"] == path.stem
    assert parsed["ted_url"] == f"https://ted.europa.eu/en/notice/-/detail/{path.stem}"
    assert parsed["schema_family"] == "eforms"
    assert parsed["legacy_form"] is None
    assert parsed["publication_date"] == dt.date(2026, 12, 2)
    assert parsed["ojs_issue"] == "234/2026"
    assert parsed["language"] == "POL"
    assert parsed["buyers"] and parsed["buyers"][0]["name"]
    assert [s["position"] for s in parsed["sections"]] == list(range(len(parsed["sections"])))
    # Contact points and natural persons' details are what the fixtures redact; the parser
    # reads none of them, so no redacted value can reach its output.
    assert "Redacted" not in repr(parsed)
    assert "redacted@example.invalid" not in repr(parsed)


# -- contract notices


def test_contract_notice_for_it_services():
    parsed = notice("837222-2026")
    assert (parsed.notice_type, parsed.form_type, parsed.notice_subtype) == (
        "cn-standard",
        "competition",
        "16",
    )
    assert parsed.procedure_type == "open"
    assert parsed.contract_nature == "services"
    assert parsed.main_cpv == "72591000"
    assert (parsed.estimated_value, parsed.estimated_currency) == (Decimal("1874000"), "PLN")
    assert parsed.award_date is None
    buyer = parsed.buyers[0]
    assert (buyer.org_id, buyer.city, buyer.nuts, buyer.country) == (
        "ORG-0001",
        "Kraków",
        "PL213",
        "POL",
    )
    assert (buyer.legal_type, buyer.activity) == ("body-pl", "health")

    only = lot(parsed, "LOT-0001")
    assert only.submission_deadline == dt.datetime(2027, 1, 4, 10, 0, tzinfo=CET)
    assert (only.duration_value, only.duration_unit) == (Decimal("36"), "MONTH")
    assert only.documents_url == "https://usdk.eb2b.com.pl"
    assert (only.framework_agreement, only.eu_funded) == ("none", False)
    assert only.selection_criteria_source == "epo-procurement-document"
    [criterion] = only.award_criteria
    assert (criterion.type, criterion.weight, criterion.weight_code) == (
        "price",
        Decimal("100"),
        "poi-exa",
    )
    assert criterion.weight_kind == "number-weight"
    assert only.winners == [] and only.awarded_value is None
    # The single lot repeats the notice's title and description, so its text is not stored twice.
    assert section_keys(parsed) == [(None, "notice"), ("LOT-0001", "award_criteria")]
    assert parsed.cpv_codes == [
        eforms.CpvCode(None, "72591000", True),
        eforms.CpvCode("LOT-0001", "72591000", True),
    ]


def test_contract_notice_with_three_lots_and_criteria():
    parsed = notice("835542-2026")
    assert parsed.lot_count == 3
    assert [x.lot_id for x in parsed.lots] == ["LOT-0001", "LOT-0002", "LOT-0003"]
    assert parsed.accelerated is True
    assert parsed.previous_notices == ["99661-2026"]
    assert (parsed.changed_publication_number, parsed.changed_notice_uuid) == ("800763-2026", None)
    assert parsed.change_reason_code == "update-add"

    first = lot(parsed, "LOT-0001")
    # The lots state an estimate of 0 PLN: a placeholder, not a value.
    assert (first.estimated_value, first.estimated_currency) == (None, None)
    assert first.submission_deadline == dt.datetime(2026, 12, 8, 9, 30, tzinfo=CET)
    assert (first.start_date, first.end_date) == (dt.date(2027, 1, 1), dt.date(2027, 12, 31))
    assert (first.sme_suitable, first.guarantee_required) == (True, False)
    assert [(c.type, c.category) for c in first.selection_criteria] == [
        ("slc-suit-auth-mbrshp", "suitability")
    ]
    weights = [(c.type, c.weight, c.weight_code) for c in first.award_criteria]
    assert weights == [("price", Decimal("40"), "per-exa"), ("quality", Decimal("60"), "per-exa")]

    keys = section_keys(parsed)
    assert keys[:6] == [
        (None, "notice"),
        (None, "notice_note"),
        (None, "procedure"),
        (None, "exclusion_grounds"),
        (None, "justification"),
        (None, "change"),
    ]
    # Each lot keeps its own criteria, even where the lots share the same text.
    for lot_id in ("LOT-0001", "LOT-0002", "LOT-0003"):
        assert (lot_id, "award_criteria") in keys
        assert (lot_id, "selection_criteria") in keys
    text = {(s.lot_id, s.key): s.text for s in parsed.sections}
    assert text[(None, "justification")].startswith("- accelerated: ")
    assert text[("LOT-0001", "award_criteria")].startswith("- price: Wielkość upustu (40%). ")
    assert text[("LOT-0001", "selection_criteria")].startswith("- suitability: ")
    lots_cpv = [c for c in parsed.cpv_codes if c.lot_id == "LOT-0002"]
    assert lots_cpv[0] == eforms.CpvCode("LOT-0002", "09134100", True)
    assert {c.is_main for c in lots_cpv[1:]} == {False}


def test_change_notice():
    parsed = notice("837236-2026")
    assert parsed.notice_subtype == "17"
    assert (parsed.changed_publication_number, parsed.change_reason_code) == (
        "772400-2026",
        "update-add",
    )
    change = next(s for s in parsed.sections if s.key == "change")
    assert change.lot_id is None
    assert change.text.count("\n- LOT-0001: ") == 2
    only = lot(parsed, "LOT-0001")
    assert only.guarantee_required is True
    assert [c.category for c in only.selection_criteria] == [
        "technical_professional",
        "economic_financial",
    ]
    assert ("LOT-0001", "guarantee") in section_keys(parsed)


# -- results


def test_award_notice_with_a_won_and_an_empty_lot():
    parsed = notice("836666-2026")
    assert (parsed.notice_type, parsed.form_type) == ("can-standard", "result")
    assert (parsed.notice_value, parsed.notice_value_currency) == (Decimal("393589.26"), "PLN")
    # eSenders put 2000-01-01 in the mandatory award date: a placeholder, not a value.
    assert parsed.award_date is None

    won = lot(parsed, "LOT-0001")
    assert (won.result_code, won.bids_received, won.bids_sme) == ("selec-w", 1, 0)
    assert (won.awarded_value, won.awarded_currency) == (Decimal("393589.26"), "PLN")
    assert won.contract_date == dt.date(2026, 11, 23)
    [winner] = won.winners
    assert (winner.tender_id, winner.org_id, winner.size, winner.rank) == (
        "TEN-0001",
        "ORG-0003",
        "large",
        1,
    )
    assert winner.name == "Bialmed Sp. z o.o." and winner.natural_person is False
    assert winner.sme is False
    assert (won.framework_agreement, won.framework) == ("none", False)

    empty = lot(parsed, "LOT-0002")
    assert (empty.result_code, empty.bids_received) == ("clos-nw", 0)
    assert empty.non_award_reason == "other"
    assert empty.winners == [] and empty.awarded_value is None


def test_awarded_value_is_none_when_a_winning_tender_has_no_value():
    xml = fixture("836666-2026").replace(
        '<cbc:PayableAmount currencyID="PLN">393589.26', '<cbc:PayableAmount currencyID="PLN">'
    )
    won = lot(eforms.parse_notice(xml), "LOT-0001")
    assert won.winners and won.winners[0].tender_value is None
    assert won.awarded_value is None and won.awarded_currency is None


def test_a_natural_person_winner_keeps_only_place_and_size():
    [winner] = lot(notice("837303-2026"), "LOT-0001").winners
    assert winner.natural_person is True
    assert (winner.name, winner.company_id) == (None, None)
    assert (winner.city, winner.nuts, winner.country, winner.size) == (
        "Zambrów",
        "PL842",
        "POL",
        "micro",
    )
    assert winner.sme is True
    assert winner.tender_value == Decimal("240000")


def test_prior_information_notice_without_lots():
    parsed = notice("838708-2026")
    assert (parsed.notice_type, parsed.form_type) == ("pin-buyer", "planning")
    assert parsed.lot_count == 0 and parsed.lots == []
    assert parsed.main_cpv == "18800000"
    assert section_keys(parsed) == [(None, "notice")]


def test_contract_modification():
    parsed = notice("835622-2026")
    assert (parsed.notice_type, parsed.form_type) == ("can-modif", "cont-modif")
    assert (parsed.modified_contract_id, parsed.modification_reason_code) == ("CON-0001", "add-wss")
    assert (None, "modification") in section_keys(parsed)
    only = lot(parsed, "LOT-0001")
    # One tender from a group of two companies: two winners, one tender value.
    assert [(w.tender_id, w.org_id) for w in only.winners] == [
        ("TEN-0001", "ORG-0002"),
        ("TEN-0001", "ORG-0003"),
    ]
    assert (only.awarded_value, only.awarded_currency) == (Decimal("1275030.02"), "PLN")
    assert only.contract_date == dt.date(2023, 11, 9)


def test_voluntary_ex_ante_notice():
    parsed = notice("835490-2026")
    assert (parsed.notice_type, parsed.form_type) == ("veat", "dir-awa-pre")
    assert parsed.procedure_type == "neg-wo-call"
    justification = next(s for s in parsed.sections if s.key == "justification")
    assert justification.text.startswith("- unsuitable: ")
    only = lot(parsed, "LOT-0001")
    assert [w.org_id for w in only.winners] == ["ORG-0002"]
    assert only.winners[0].tender_value is None and only.awarded_value is None


def test_a_contracting_party_without_an_organisation_is_not_a_buyer():
    # Some 2024 notices wrap the TED eSender in a contracting party of its own (1.7f).
    esender = (
        "<cac:ContractingParty><cac:Party><cac:ServiceProviderParty>"
        '<cbc:ServiceTypeCode listName="organisation-role">TED eSender</cbc:ServiceTypeCode>'
        "<cac:Party><cac:PartyIdentification><cbc:ID>ORG-0000</cbc:ID>"
        "</cac:PartyIdentification></cac:Party>"
        "</cac:ServiceProviderParty></cac:Party></cac:ContractingParty>"
    )
    xml = fixture("837222-2026").replace(
        "<cac:ContractingParty>", esender + "<cac:ContractingParty>", 1
    )
    parsed = eforms.parse_notice(xml, "837222-2026")
    assert [(b.position, b.org_id, b.city) for b in parsed.buyers] == [(0, "ORG-0001", "Kraków")]


# 835490-2026: the buyer ORG-0001 gives its own NIP, the review body ORG-0003 (Krajowa Izba
# Odwoławcza) gives 5262239325.
REVIEW_NIP = "5262239325"


def test_a_buyer_keeps_its_own_nip():
    buyer = notice("835490-2026").buyers[0]
    assert (buyer.nip, buyer.regon) == ("5222838321", None)


def test_a_buyer_giving_the_review_bodys_nip_has_no_nip():
    # Some buyers paste the review body's number in as their own (DR-76).
    xml = fixture("835490-2026").replace("NIP: 5222838321", REVIEW_NIP)
    buyer = eforms.parse_notice(xml, "835490-2026").buyers[0]
    assert buyer.company_id == REVIEW_NIP and buyer.nip is None


def test_the_review_body_as_buyer_keeps_its_nip():
    xml = (
        fixture("835490-2026")
        .replace("NIP: 5222838321", REVIEW_NIP)
        .replace("Polska Agencja Żeglugi Powietrznej", "KRAJOWA IZBA  ODWOŁAWCZA")
    )
    assert eforms.parse_notice(xml, "835490-2026").buyers[0].nip == REVIEW_NIP


# -- which tenders won (built notices: the rule needs cases the fixtures do not hold)

RESULT_NOTICE = """<?xml version="1.0" encoding="UTF-8"?>
<ContractAwardNotice xmlns="urn:oasis:names:specification:ubl:schema:xsd:ContractAwardNotice-2"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
  xmlns:ext="urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"
  xmlns:efac="http://data.europa.eu/p27/eforms-ubl-extension-aggregate-components/1"
  xmlns:efbc="http://data.europa.eu/p27/eforms-ubl-extension-basic-components/1"
  xmlns:efext="http://data.europa.eu/p27/eforms-ubl-extensions/1">
 <ext:UBLExtensions><ext:UBLExtension><ext:ExtensionContent><efext:EformsExtension>
  <efac:NoticeResult>{results}</efac:NoticeResult>
  <efac:Publication><efbc:NoticePublicationID>00000001-2026</efbc:NoticePublicationID>
  </efac:Publication>
 </efext:EformsExtension></ext:ExtensionContent></ext:UBLExtension></ext:UBLExtensions>
 <cbc:NoticeLanguageCode>POL</cbc:NoticeLanguageCode>
 <cac:ProcurementProjectLot><cbc:ID schemeName="Lot">LOT-0001</cbc:ID></cac:ProcurementProjectLot>
 <cac:ProcurementProjectLot><cbc:ID schemeName="Lot">LOT-0002</cbc:ID></cac:ProcurementProjectLot>
</ContractAwardNotice>"""


def tender(tender_id: str, lot_id: str, value: str, rank: str | None = None) -> str:
    rank_code = f"<cbc:RankCode>{rank}</cbc:RankCode>" if rank else ""
    return (
        f"<efac:LotTender><cbc:ID>{tender_id}</cbc:ID>{rank_code}"
        f'<cac:LegalMonetaryTotal><cbc:PayableAmount currencyID="PLN">{value}'
        "</cbc:PayableAmount></cac:LegalMonetaryTotal>"
        f"<efac:TenderLot><cbc:ID>{lot_id}</cbc:ID></efac:TenderLot></efac:LotTender>"
    )


def lot_result(lot_id: str, code: str, *tender_ids: str) -> str:
    refs = "".join(f"<efac:LotTender><cbc:ID>{t}</cbc:ID></efac:LotTender>" for t in tender_ids)
    return (
        f"<efac:LotResult><cbc:TenderResultCode>{code}</cbc:TenderResultCode>{refs}"
        f"<efac:TenderLot><cbc:ID>{lot_id}</cbc:ID></efac:TenderLot></efac:LotResult>"
    )


def contract(*tender_ids: str) -> str:
    refs = "".join(f"<efac:LotTender><cbc:ID>{t}</cbc:ID></efac:LotTender>" for t in tender_ids)
    return f"<efac:SettledContract><cbc:ID>CON-1</cbc:ID>{refs}</efac:SettledContract>"


def winners(results: str) -> dict[str, tuple[list[str], Decimal | None]]:
    parsed = eforms.parse_notice(RESULT_NOTICE.format(results=results))
    return {x.lot_id: ([w.tender_id for w in x.winners], x.awarded_value) for x in parsed.lots}


def test_winners_are_the_tenders_a_contract_names():
    # The lot result lists the runner-up too; only the contract says who won.
    results = (
        lot_result("LOT-0001", "selec-w", "TEN-1", "TEN-2")
        + lot_result("LOT-0002", "selec-w", "TEN-3")
        + tender("TEN-1", "LOT-0001", "100", "1")
        + tender("TEN-2", "LOT-0001", "120", "2")
        + tender("TEN-3", "LOT-0002", "50")
        + contract("TEN-1", "TEN-3")
    )
    # One contract covers both lots; each lot keeps its own tender.
    assert winners(results) == {
        "LOT-0001": (["TEN-1"], Decimal("100")),
        "LOT-0002": (["TEN-3"], Decimal("50")),
    }


def test_without_a_contract_the_first_ranked_listed_tender_wins():
    results = (
        lot_result("LOT-0001", "selec-w", "TEN-1", "TEN-2")
        + lot_result("LOT-0002", "clos-nw", "TEN-3")
        + tender("TEN-1", "LOT-0001", "100", "1")
        + tender("TEN-2", "LOT-0001", "120", "2")
        + tender("TEN-3", "LOT-0002", "50")
    )
    assert winners(results) == {"LOT-0001": (["TEN-1"], Decimal("100")), "LOT-0002": ([], None)}


def framework_result(lot_id: str, tender_id: str, maximum: str, currency: str = "PLN") -> str:
    return (
        f"<efac:LotResult><cbc:TenderResultCode>selec-w</cbc:TenderResultCode>"
        f"<efac:LotTender><cbc:ID>{tender_id}</cbc:ID></efac:LotTender>"
        f'<efac:FrameworkAgreementValues><cbc:MaximumValueAmount currencyID="{currency}">'
        f"{maximum}</cbc:MaximumValueAmount></efac:FrameworkAgreementValues>"
        f"<efac:TenderLot><cbc:ID>{lot_id}</cbc:ID></efac:TenderLot></efac:LotResult>"
    )


def framework_lot(results: str):
    parsed = eforms.parse_notice(RESULT_NOTICE.format(results=results))
    return lot(parsed, "LOT-0001")


def test_a_framework_with_two_suppliers_keeps_its_maximum_beside_the_offers():
    # Each supplier's offer prices the whole scope: the offers add up to twice the scope, and
    # the framework's maximum is stated once per supplier (DR-74).
    results = (
        framework_result("LOT-0001", "TEN-1", "1000")
        + framework_result("LOT-0001", "TEN-2", "1000")
        + tender("TEN-1", "LOT-0001", "900")
        + tender("TEN-2", "LOT-0001", "950")
        + contract("TEN-1", "TEN-2")
    )
    won = framework_lot(results)
    assert won.awarded_value == Decimal("1850")
    assert (won.framework_max_value, won.framework_max_currency) == (Decimal("1000"), "PLN")


def test_a_framework_maximum_takes_the_largest_one_a_lot_result_states():
    results = (
        framework_result("LOT-0001", "TEN-1", "800")
        + framework_result("LOT-0001", "TEN-2", "1200")
        + tender("TEN-1", "LOT-0001", "500")
        + tender("TEN-2", "LOT-0001", "600")
        + contract("TEN-1", "TEN-2")
    )
    assert framework_lot(results).framework_max_value == Decimal("1200")


def test_framework_maxima_in_two_currencies_give_none():
    results = (
        framework_result("LOT-0001", "TEN-1", "800")
        + framework_result("LOT-0001", "TEN-2", "200", "EUR")
        + tender("TEN-1", "LOT-0001", "500")
        + tender("TEN-2", "LOT-0001", "600")
        + contract("TEN-1", "TEN-2")
    )
    won = framework_lot(results)
    assert won.framework_max_value is None and won.framework_max_currency is None


def test_a_framework_maximum_of_0_or_below_is_a_placeholder():
    results = (
        framework_result("LOT-0001", "TEN-1", "-1")
        + tender("TEN-1", "LOT-0001", "500")
        + contract("TEN-1")
    )
    assert framework_lot(results).framework_max_value is None


def test_a_lot_without_a_framework_has_no_maximum():
    results = lot_result("LOT-0001", "selec-w", "TEN-1") + tender("TEN-1", "LOT-0001", "100")
    won = framework_lot(results)
    assert won.framework_max_value is None and won.framework_max_currency is None


# -- input checks


def test_refuses_a_document_type_declaration():
    xml = '<!DOCTYPE x [<!ENTITY e "boom">]>' + fixture("837222-2026")
    with pytest.raises(eforms.ParseError, match="document type"):
        eforms.parse_notice(xml)


def test_refuses_the_old_schema():
    xml = (
        '<TED_EXPORT xmlns="http://publications.europa.eu/resource/schema/ted/R2.0.9/publication"/>'
    )
    with pytest.raises(eforms.ParseError, match="not an eForms notice"):
        eforms.parse_notice(xml)


def test_refuses_xml_that_is_not_well_formed():
    with pytest.raises(eforms.ParseError, match="not well-formed"):
        eforms.parse_notice("<ContractNotice>")


def test_refuses_a_publication_number_that_does_not_match():
    with pytest.raises(eforms.ParseError, match="837222-2026 in the XML"):
        eforms.parse_notice(fixture("837222-2026"), "837223-2026")


# -- helpers


@pytest.mark.parametrize(
    ("date_text", "time_text", "expected"),
    [
        ("2026-12-15+01:00", "10:00:00+01:00", dt.datetime(2026, 12, 15, 10, tzinfo=CET)),
        ("2026-12-15Z", "09:30:00Z", dt.datetime(2026, 12, 15, 9, 30, tzinfo=dt.UTC)),
        ("2026-12-15+01:00", None, dt.datetime(2026, 12, 15, 0, 0, tzinfo=CET)),
        ("2026-12-15", "10:00:00", dt.datetime(2026, 12, 15, 10, tzinfo=dt.UTC)),
        (None, "10:00:00+01:00", None),
        ("not a date", "10:00:00", None),
    ],
)
def test_deadline(date_text, time_text, expected):
    assert eforms._deadline(date_text, time_text) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("00839197-2026", "839197-2026"), ("839197-2026", "839197-2026"), (" ", None), (None, None)],
)
def test_publication_number(value, expected):
    assert eforms._publication_number(value) == expected


def test_changed_notice_uuid_drops_the_version():
    uuid = "0f141180-68cf-47e4-90dd-77f9559c6944"
    assert eforms._changed_uuid(f"{uuid}-02") == uuid
    assert eforms._changed_uuid(uuid) == uuid
    assert eforms._changed_uuid("800763-2026") is None


def test_text_prefers_the_notice_language():
    el = ET.fromstring(
        f'<x xmlns:cbc="{eforms.NS["cbc"]}"><cbc:Name languageID="ENG">Cleaning</cbc:Name>'
        '<cbc:Name languageID="POL">Sprzątanie</cbc:Name></x>'
    )
    assert eforms._text(el, "cbc:Name", "POL") == "Sprzątanie"
    assert eforms._text(el, "cbc:Name", "DEU") == "Cleaning"
    assert eforms._text(el, "cbc:Name") == "Cleaning"


def test_mask_hides_addresses_and_phone_numbers():
    text = (
        "Kontakt: jan.kowalski@example.pl, tel. +48 12 345 67 89, fax: 12 345-67-89. Nr 123456789."
    )
    masked = "Kontakt: [e-mail], tel. [phone], fax: [phone]. Nr 123456789."
    assert eforms._mask(text) == masked
    assert (
        eforms._mask("Zadzwoń: +48 600 000 000 lub biuro@firma") == "Zadzwoń: [phone] lub [e-mail]"
    )
