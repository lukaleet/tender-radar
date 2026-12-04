import datetime as dt
import json
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tender_radar import notices, ted_export

FIXTURES = Path(__file__).parent / "fixtures" / "ted_export"
EFORMS = Path(__file__).parent / "fixtures" / "eforms"
WARSAW = ZoneInfo("Europe/Warsaw")
NS = "http://publications.europa.eu/resource/schema/ted/R2.0.9/publication"


def fixture(number: str) -> str:
    return (FIXTURES / f"{number}.xml").read_text(encoding="utf-8")


def notice(number: str) -> ted_export.Notice:
    return ted_export.parse_notice(fixture(number), number)


def lot(parsed: ted_export.Notice, lot_id: str) -> ted_export.Lot:
    return next(lot for lot in parsed.lots if lot.lot_id == lot_id)


def section_keys(parsed: ted_export.Notice) -> list[tuple[str | None, str]]:
    return [(s.lot_id, s.key) for s in parsed.sections]


def bare_notice(form: str, namespace: str = NS) -> str:
    return (
        f'<TED_EXPORT xmlns="{namespace}" DOC_ID="001392-2024"><FORM_SECTION>'
        f'<{form} CATEGORY="ORIGINAL" LG="PL"/></FORM_SECTION></TED_EXPORT>'
    )


# -- every fixture

KINDS = {
    "1029-2024": ("F03", "29", "can-standard", "result"),
    "2469-2024": ("F02", "16", "cn-standard", "competition"),
    "2665-2024": ("F13", "36", "can-desg", "result"),
    "3120-2024": ("F01", "4", "pin-only", "planning"),
    "9220-2024": ("F03", "29", "can-standard", "result"),
    "9498-2024": ("F03", "29", "can-standard", "result"),
    "9768-2024": ("F06", "30", "can-standard", "result"),
    "12519-2024": ("F21", "33", "can-social", "result"),
    "14827-2024": ("F14", None, None, None),
    "19862-2024": ("F20", "39", "can-modif", "cont-modif"),
    "21381-2024": ("F15", "27", "veat", "dir-awa-pre"),
    "25308-2024": ("F03", "29", "can-standard", "result"),
    "25320-2024": ("F05", "17", "cn-standard", "competition"),
    "62530-2024": ("F03", "29", "can-standard", "result"),
}


def test_every_fixture_has_its_kind():
    assert sorted(p.stem for p in FIXTURES.glob("*.xml")) == sorted(KINDS)


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.xml")), ids=lambda p: p.stem)
def test_every_fixture_parses_without_personal_data(path):
    parsed = ted_export.parse(path.read_text(encoding="utf-8"))
    assert parsed["publication_number"] == path.stem
    assert parsed["ted_url"] == f"https://ted.europa.eu/en/notice/-/detail/{path.stem}"
    assert parsed["schema_family"] == "ted_export"
    assert parsed["sdk_version"] == "R2.0.9.S05.E01"
    form, subtype, notice_type, form_type = KINDS[path.stem]
    assert (
        parsed["legacy_form"],
        parsed["notice_subtype"],
        parsed["notice_type"],
        parsed["form_type"],
    ) == (form, subtype, notice_type, form_type)
    assert parsed["publication_date"].year == 2024 and parsed["publication_date"].month == 1
    assert parsed["ojs_issue"].endswith("/2024")
    assert parsed["issue_date"] < parsed["publication_date"]
    assert parsed["language"] == "POL"
    assert parsed["title"] and parsed["main_cpv"]
    assert parsed["buyers"] and parsed["buyers"][0]["name"]
    assert parsed["buyers"][0]["country"] == "POL"
    assert [s["position"] for s in parsed["sections"]] == list(range(len(parsed["sections"])))
    assert len({lot["lot_id"] for lot in parsed["lots"]}) == len(parsed["lots"])
    # Contact points, phones and e-mails are what the fixtures redact; none may reach a record.
    dumped = json.dumps(parsed, default=str, ensure_ascii=False)
    assert "redacted@example.invalid" not in dumped
    assert "000000000" not in dumped
    assert "Redacted" not in dumped


# -- notices


def test_contract_notice_with_five_lots():
    parsed = notice("2469-2024")
    assert parsed.regulatory_domain == "32014L0024"
    assert (parsed.procedure_type, parsed.contract_nature) == ("open", "services")
    assert (parsed.publication_date, parsed.ojs_issue) == (dt.date(2024, 1, 3), "2/2024")
    assert parsed.issue_date == dt.date(2023, 12, 29)
    buyer = parsed.buyers[0]
    assert (buyer.city, buyer.legal_type, buyer.activity) == ("Gdynia", "cga", "gen-pub")
    assert buyer.org_id is None
    assert parsed.lot_count == 5 and [x.lot_id for x in parsed.lots] == ["1", "2", "3", "4", "5"]

    first = lot(parsed, "1")
    assert first.title == "Monitoring roślin lądowych i wodnych"
    assert (first.duration_value, first.duration_unit) == (Decimal("36"), "MONTH")
    # Old-schema times are the buyer's local time: Warsaw, CET in February.
    assert first.submission_deadline == dt.datetime(2024, 2, 5, 10, 0, tzinfo=WARSAW)
    assert first.submission_deadline.utcoffset() == dt.timedelta(hours=1)
    assert first.participation_deadline is None
    assert first.documents_url == "https://umgdy.ezamawiajacy.pl/"
    assert (first.framework, first.framework_agreement, first.dps) == (False, None, None)
    assert first.eu_funded is False
    # Bare weights that add up to 100 are percentages.
    assert [(a.type, a.weight, a.weight_code) for a in first.award_criteria] == [
        ("quality", Decimal("40"), "per-exa"),
        ("price", Decimal("60"), "per-exa"),
    ]
    # Selection criteria are notice-level in the 2014 forms: one section, copied to each lot.
    assert first.selection_criteria_source == "epo-notice"
    assert {c.category for c in first.selection_criteria} == {
        "suitability",
        "economic_financial",
        "technical_professional",
    }
    assert lot(parsed, "5").selection_criteria == first.selection_criteria
    assert (None, "selection_criteria") in section_keys(parsed)
    assert ("1", "selection_criteria") not in section_keys(parsed)
    assert first.result_code is None and first.winners == []


def test_utilities_contract_notice_with_a_guarantee():
    parsed = notice("25320-2024")
    assert parsed.regulatory_domain == "32014L0025"
    assert (parsed.buyers[0].legal_type, parsed.buyers[0].activity) == (None, "rail")
    only = lot(parsed, "1")
    assert (only.start_date, only.end_date) == (dt.date(2024, 4, 1), dt.date(2025, 3, 31))
    assert only.guarantee_required is True
    assert only.submission_deadline == dt.datetime(2024, 2, 9, 10, 0, tzinfo=WARSAW)
    keys = section_keys(parsed)
    assert (None, "contract_conditions") in keys and (None, "guarantee") in keys


def test_award_notice_with_awards_matched_by_their_order():
    # No award names its lot and none matches a lot's title, but there are as many awards
    # as lots: the order gives the lot.
    parsed = notice("1029-2024")
    assert [x.lot_id for x in parsed.lots] == ["1", "2", "3", "4", "5"]
    assert parsed.previous_notices == ["557766-2023"]
    assert (parsed.notice_value, parsed.notice_value_currency) == (Decimal("1137036.00"), "PLN")
    second = lot(parsed, "2")
    assert (second.result_code, second.bids_received) == ("selec-w", 1)
    assert (second.awarded_value, second.awarded_currency) == (Decimal("83400.00"), "PLN")
    assert second.contract_date == dt.date(2023, 11, 9)
    [winner] = second.winners
    assert (winner.tender_id, winner.city, winner.nuts, winner.country) == (
        "II",
        "Warszawa",
        "PL911",
        "POL",
    )
    assert (winner.sme, winner.natural_person, winner.size, winner.org_id) == (
        True,
        None,
        None,
        None,
    )
    assert lot(parsed, "1").winners[0].country == "DEU"
    # A price-only award has no weight.
    assert [(a.type, a.weight) for a in second.award_criteria] == [("price", None)]


def test_award_notice_with_awards_matched_by_the_lot_in_their_title():
    parsed = notice("25308-2024")
    assert parsed.accelerated is True
    assert [(x.lot_id, x.title) for x in parsed.lots] == [
        ("1", "Część I"),
        ("2", "Część II"),
        ("3", "Część III"),
    ]
    assert lot(parsed, "3").awarded_value == Decimal("949378.61")
    assert (lot(parsed, "1").bids_received, lot(parsed, "1").bids_sme) == (4, 4)


def test_an_award_that_matches_no_lot_becomes_a_lot():
    parsed = notice("9220-2024")
    assert parsed.procedure_type == "neg-wo-call"
    assert (parsed.buyers[0].legal_type, parsed.buyers[0].activity) == ("body-pl", "defence")
    assert parsed.lot_count == 2
    assert [x.lot_id for x in parsed.lots] == ["1", "2", "award 1"]
    assert lot(parsed, "1").result_code is None
    extra = lot(parsed, "award 1")
    assert extra.title.startswith("Zabezpieczenie usługi badań diagnostycznych")
    assert (extra.result_code, extra.awarded_value) == ("selec-w", Decimal("5448799.78"))
    assert extra.winners[0].tender_id == "MED/577/2023"
    # Annex D: the reason for a negotiated procedure without a call.
    justification = next(s for s in parsed.sections if s.key == "justification")
    assert justification.lot_id is None and justification.text.startswith("- ")


def test_a_lot_number_given_twice_and_a_group_of_winners():
    parsed = notice("9498-2024")
    assert [x.lot_id for x in parsed.lots] == ["2", "2 (item 2)", "3"]
    won = lot(parsed, "2")
    # Three companies in one contract: three winners, one value counted once.
    assert len(won.winners) == 3 and {w.tender_id for w in won.winners} == {None}
    assert (won.awarded_value, won.awarded_currency) == (Decimal("4751784.00"), "PLN")
    assert [w.sme for w in won.winners] == [False, True, False]
    assert (won.bids_received, won.bids_sme) == (6, 4)
    assert won.contract_date == dt.date(2024, 1, 3)
    assert lot(parsed, "2 (item 2)").result_code is None
    # The award for lot 3 has no lot description: it keeps its lot number.
    unawarded = lot(parsed, "3")
    assert (unawarded.result_code, unawarded.non_award_reason) == ("clos-nw", "other")
    assert unawarded.winners == []


def test_utilities_award_notice_with_an_unsuccessful_lot():
    parsed = notice("9768-2024")
    assert parsed.regulatory_domain == "32014L0025"
    assert parsed.procedure_type == "neg-w-call"
    assert [(b.position, b.name) for b in parsed.buyers] == [
        (0, "PGE Dystrybucja S.A."),
        (1, "PGE Systemy S.A."),
    ]
    assert {b.activity for b in parsed.buyers} == {"electricity"}
    won = lot(parsed, "1")
    assert won.winners[0].name == "Nokia Solutions and Networks Sp. z o.o."
    assert won.awarded_value == Decimal("32636147.19")
    assert won.award_criteria[0].name == "Gwarancja"
    failed = lot(parsed, "2")
    assert (failed.result_code, failed.non_award_reason) == ("clos-nw", "all-rej")
    assert ("1", "lot_note") in section_keys(parsed) and ("1", "options") in section_keys(parsed)


def test_social_services_award_notice():
    parsed = notice("12519-2024")
    assert [x.result_code for x in parsed.lots] == ["selec-w", "clos-nw", "clos-nw", "clos-nw"]
    assert lot(parsed, "1").winners[0].name == "EKOTRADE Spółka z o.o. w Warszawie"
    assert parsed.place_nuts == ["PL613", "PL617"]


def test_award_notice_for_software_with_a_range_but_no_value():
    parsed = notice("62530-2024")
    codes = {c.code for c in parsed.cpv_codes}
    assert parsed.main_cpv == "72263000" and "48000000" in codes
    only = lot(parsed, "1")
    assert only.eu_funded is True
    # V.2.3: the lot's first estimate, given in the award section.
    assert (only.estimated_value, only.estimated_currency) == (Decimal("1455133.33"), "PLN")
    assert (only.lowest_tender_value, only.highest_tender_value) == (
        Decimal("1460082.84"),
        Decimal("1460082.84"),
    )
    # A range is not a value: the awarded value stays unknown.
    assert only.awarded_value is None
    assert [w.name for w in only.winners] == ["Info-Lider Sp. z o.o.", "GRUPA E Sp. z o.o."]


def test_design_contest_result():
    parsed = notice("2665-2024")
    only = lot(parsed, "1")
    assert (only.result_code, only.bids_received, only.bids_sme) == ("selec-w", 1, 1)
    assert (only.awarded_value, only.contract_date) == (
        Decimal("28431216.00"),
        dt.date(2023, 12, 22),
    )
    [winner] = only.winners
    assert (winner.name, winner.company_id, winner.sme) == ("Aneste Sp. z o.o.", "7011000585", True)


def test_prior_information_notice():
    parsed = notice("3120-2024")
    assert parsed.procedure_type is None
    assert [x.lot_id for x in parsed.lots] == ["1", "2"]
    assert all(x.result_code is None for x in parsed.lots)


def test_corrigendum():
    parsed = notice("14827-2024")
    # The converter has no eForms subtype for F14; the change is kept as text.
    assert (parsed.notice_type, parsed.notice_subtype) == (None, None)
    assert parsed.changed_publication_number == "638751-2020"
    assert parsed.changed_notice_uuid is None and parsed.change_reason_code is None
    assert parsed.lot_count == 0 and parsed.lots == []
    assert section_keys(parsed) == [(None, "notice"), (None, "change")]
    change = parsed.sections[1].text
    assert "was " in change and "; now " in change


def test_contract_modification():
    parsed = notice("19862-2024")
    assert parsed.modified_contract_id == "RPUZ/G/0240/2017/OD/ZIR/RI"
    assert parsed.modification_reason_code is None
    assert parsed.previous_notices == ["375598-2018"]
    only = lot(parsed, "1")
    assert (only.duration_value, only.duration_unit) == (Decimal("1134"), "DAY")
    # The original contract: its value and date, and the group of two companies that won it.
    assert (only.awarded_value, only.contract_date) == (
        Decimal("58736000.00"),
        dt.date(2018, 8, 23),
    )
    assert [w.tender_id for w in only.winners] == ["RPUZ/G/0240/2017/OD/ZIR/RI"] * 2
    modification = next(s for s in parsed.sections if s.key == "modification")
    assert "value before:" in modification.text


def test_voluntary_ex_ante_notice_under_the_defence_directive():
    parsed = notice("21381-2024")
    assert (parsed.regulatory_domain, parsed.procedure_type) == ("32009L0081", "neg-wo-call")
    assert (None, "justification") in section_keys(parsed)
    only = lot(parsed, "1")
    assert only.winners[0].name == "WARBUD S.A." and only.awarded_value is None


# -- matching awards to lots


def test_an_award_naming_a_lot_in_roman_numerals():
    xml = fixture("9768-2024").replace(
        '<AWARD_CONTRACT ITEM="2"><LOT_NO>2</LOT_NO>',
        '<AWARD_CONTRACT ITEM="2"><LOT_NO>Część II</LOT_NO>',
    )
    parsed = ted_export.parse_notice(xml)
    assert [x.lot_id for x in parsed.lots] == ["1", "2"]
    assert lot(parsed, "2").result_code == "clos-nw"


def test_an_award_naming_two_lots_leaves_their_awarded_value_unknown():
    xml = fixture("9768-2024").replace(
        "<CONTRACT_NO>1</CONTRACT_NO><LOT_NO>1</LOT_NO>",
        "<CONTRACT_NO>1</CONTRACT_NO><LOT_NO>1,2</LOT_NO>",
    )
    parsed = ted_export.parse_notice(xml)
    assert [x.lot_id for x in parsed.lots] == ["1", "2"]
    for lot_id in ("1", "2"):
        shared = lot(parsed, lot_id)
        assert shared.winners[0].name == "Nokia Solutions and Networks Sp. z o.o."
        assert shared.awarded_value is None


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("2", {2}),
        ("Część 2", {2}),
        ("CZĘŚĆ NR 3", {3}),
        ("II", {2}),
        ("XV", {15}),
        ("1,2", {1, 2}),
        ("2 i 3", {2, 3}),
        ("Kielce", set()),
        ("1-3", {1, 2, 3}),
        ("I-III", {1, 2, 3}),
        ("Pakiet nr 4", {4}),
        ("Zadanie", set()),
    ],
)
def test_lot_numbers(label, expected):
    assert ted_export._lot_numbers(label) == expected


# -- award criteria weights


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("40", (Decimal("40"), None)),
        ("40%", (Decimal("40"), "per-exa")),
        ("40 %", (Decimal("40"), "per-exa")),
        ("40/100", (Decimal("40"), "per-exa")),
        ("0,6", (Decimal("0.6"), None)),
        ("40 pkt", (Decimal("40"), "poi-exa")),
        ("40 punktów", (Decimal("40"), "poi-exa")),
        ("ocena punktowa", None),
        (None, None),
    ],
)
def test_weight(text, expected):
    assert ted_export._weight(text) == expected


def test_bare_weights_that_do_not_add_up_to_100_are_plain_numbers():
    xml = fixture("2469-2024").replace("<AC_WEIGHTING>60<", "<AC_WEIGHTING>50<")
    criteria = lot(ted_export.parse_notice(xml), "1").award_criteria
    assert [(a.weight, a.weight_code) for a in criteria] == [
        (Decimal("40"), "dec-exa"),
        (Decimal("50"), "dec-exa"),
    ]


def test_a_weight_that_is_not_a_number_is_kept_as_text():
    xml = fixture("2469-2024").replace("<AC_WEIGHTING>40<", "<AC_WEIGHTING>ocena punktowa<")
    quality = lot(ted_export.parse_notice(xml), "1").award_criteria[0]
    assert (quality.weight, quality.weight_code) == (None, None)
    assert quality.description == "ocena punktowa"


# -- forms and languages


def test_the_original_language_version_is_read():
    xml = fixture("9768-2024")
    start = xml.index('<F06_2014 CATEGORY="ORIGINAL"')
    end = xml.index("</F06_2014>") + len("</F06_2014>")
    original = xml[start:end]
    translation = (
        original.replace('CATEGORY="ORIGINAL"', 'CATEGORY="TRANSLATION"')
        .replace('LG="PL"', 'LG="EN"')
        .replace("<TITLE><P>Zakup i wdrożenie", "<TITLE><P>Purchase and roll-out")
    )
    parsed = ted_export.parse_notice(xml[:start] + translation + xml[start:])
    assert parsed.title.startswith("Zakup i wdrożenie")


@pytest.mark.parametrize(
    ("form", "namespace"),
    [
        (
            "CONTRACT_AWARD_DEFENCE",
            "http://publications.europa.eu/resource/schema/ted/R2.0.8/publication",
        ),
        ("MOVE", NS),
    ],
)
def test_refuses_defence_and_move_forms(form, namespace):
    with pytest.raises(ted_export.ParseError, match=f"form not supported: {form}"):
        ted_export.parse_notice(bare_notice(form, namespace))


def test_refuses_a_notice_without_a_form():
    with pytest.raises(ted_export.ParseError, match="no form"):
        ted_export.parse_notice(f'<TED_EXPORT xmlns="{NS}" DOC_ID="1-2024"/>')


def test_refuses_an_eforms_notice():
    with pytest.raises(ted_export.ParseError, match="not a TED_EXPORT notice"):
        ted_export.parse_notice((EFORMS / "837222-2026.xml").read_text(encoding="utf-8"))


def test_refuses_a_publication_number_that_does_not_match():
    with pytest.raises(ted_export.ParseError, match="9768-2024 in the XML"):
        ted_export.parse_notice(fixture("9768-2024"), "9769-2024")


def test_refuses_a_document_type_declaration():
    with pytest.raises(ted_export.ParseError, match="document type"):
        ted_export.parse_notice('<!DOCTYPE x [<!ENTITY e "boom">]>' + fixture("9768-2024"))


# -- helpers


@pytest.mark.parametrize(
    ("date_text", "time_text", "expected"),
    [
        ("2024-02-05", "10:00", dt.datetime(2024, 2, 5, 10, 0, tzinfo=WARSAW)),
        ("2024-07-01", "09:30", dt.datetime(2024, 7, 1, 9, 30, tzinfo=WARSAW)),
        ("2024-02-05", None, dt.datetime(2024, 2, 5, 0, 0, tzinfo=WARSAW)),
        ("2024-02-05", "10.00", dt.datetime(2024, 2, 5, 10, 0, tzinfo=WARSAW)),
        ("2024-02-05", " 9:30 ", dt.datetime(2024, 2, 5, 9, 30, tzinfo=WARSAW)),
        ("2024-02-05", "10:00:30", dt.datetime(2024, 2, 5, 10, 0, 30, tzinfo=WARSAW)),
        ("2024-02-05", "10h00", dt.datetime(2024, 2, 5, 0, 0, tzinfo=WARSAW)),
        ("2024-02-05", "25:00", dt.datetime(2024, 2, 5, 0, 0, tzinfo=WARSAW)),
        (None, "10:00", None),
    ],
)
def test_local_deadline(date_text, time_text, expected):
    assert ted_export._local_deadline(date_text, time_text) == expected


def test_summer_deadlines_are_two_hours_ahead_of_utc():
    deadline = ted_export._local_deadline("2024-07-01", "09:30")
    assert deadline.utcoffset() == dt.timedelta(hours=2)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2023/S 238-748444", "748444-2023"),
        ("2019/S 095-230361", "230361-2019"),
        ("2024/S 001-000107", "107-2024"),
        ("not a number", None),
        (None, None),
    ],
)
def test_ojs_number(value, expected):
    assert ted_export._ojs_number(value) == expected


@pytest.mark.parametrize(
    ("code", "expected"), [("PL", "POL"), ("UK", "GBR"), ("EL", "GRC"), ("XK", "XK")]
)
def test_country(code, expected):
    assert ted_export._country(code) == expected


# -- either schema


@pytest.mark.parametrize(
    ("path", "family"),
    [(FIXTURES / "9768-2024.xml", "ted_export"), (EFORMS / "837222-2026.xml", "eforms")],
    ids=["ted_export", "eforms"],
)
def test_the_dispatcher_picks_the_parser(path, family):
    parsed = notices.parse(path.read_text(encoding="utf-8"), path.stem)
    assert (parsed["publication_number"], parsed["schema_family"]) == (path.stem, family)


def test_the_dispatcher_refuses_other_xml():
    with pytest.raises(notices.ParseError, match="not a TED notice"):
        notices.parse_notice("<Invoice/>")
