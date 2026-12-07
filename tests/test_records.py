"""Rules both notice parsers share (src/tender_radar/records.py): Polish registration numbers.

The numbers below are made up, with check digits worked out by hand: NIP 1112223332 (weighted
sum 90, mod 11 is 2), REGON 123456785 (192, mod 11 is 5).
"""

from pathlib import Path

import pytest

from tender_radar import notices
from tender_radar.records import is_nip, is_regon, polish_ids

NIP = "1112223332"
NIP_2 = "9876543210"
REGON = "123456785"
REGON_14 = "12345678000123"
FIXTURES = Path(__file__).parent / "fixtures"
# Separators some buyers type between digit groups, written as code points here.
EN_DASH = chr(0x2013)
SOFT_HYPHEN = chr(0x00AD)


@pytest.mark.parametrize("digits", [NIP, NIP_2, "3141592659"])
def test_a_nip_with_its_check_digit(digits):
    assert is_nip(digits)


@pytest.mark.parametrize(
    "digits",
    [
        "1112223331",  # wrong check digit
        "1234567890",  # the weighted sum is 10 mod 11: no NIP ends that way
        "0000037568",  # a KRS number, 10 digits with no check digit
        "111222333",  # too short
    ],
)
def test_not_a_nip(digits):
    assert not is_nip(digits)


@pytest.mark.parametrize("digits", [REGON, "271828186", REGON_14])
def test_a_regon_with_its_check_digit(digits):
    assert is_regon(digits)


@pytest.mark.parametrize("digits", ["123456784", "000000000", "12345678000124", "1234567"])
def test_not_a_regon(digits):
    assert not is_regon(digits)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (NIP, (NIP, None)),
        ("111-222-33-32", (NIP, None)),
        ("111 222 33 32", (NIP, None)),
        (f"111 {EN_DASH} 222 {EN_DASH} 33 {EN_DASH} 32", (NIP, None)),
        (f"NIP 111{SOFT_HYPHEN}222{SOFT_HYPHEN}33{SOFT_HYPHEN}32", (NIP, None)),
        ("PL1112223332", (NIP, None)),
        (REGON, (None, REGON)),
        (REGON_14, (None, REGON_14)),
        (f"REGON: {REGON}, NIP: 111-222-33-32", (NIP, REGON)),
        (f"NIP {NIP} REGON {REGON}", (NIP, REGON)),
        (f"{REGON} {NIP}", (NIP, REGON)),  # only a space between the two numbers
        (f"KRS 0000037568, NIP {NIP}", (NIP, None)),
        (f"NIP {NIP} NIP {NIP_2}", (NIP, None)),  # two buyers in one field: the first
        ("PL622", (None, None)),  # a NUTS code
        ("259400QOJYISLI2I0B54", (None, None)),  # an LEI
        ("89717119", (None, None)),
        ("", (None, None)),
        (None, (None, None)),
    ],
)
def test_polish_ids_from_the_identifier_text(text, expected):
    assert polish_ids(text, "POL") == expected


def test_polish_ids_only_for_polish_organisations():
    assert polish_ids(NIP, None) == (NIP, None)
    assert polish_ids(NIP, "DEU") == (None, None)


@pytest.mark.parametrize("schema", ["eforms", "ted_export"])
def test_both_parsers_fill_the_numbers_of_buyers_and_winners(schema):
    found = 0
    for path in sorted((FIXTURES / schema).glob("*.xml")):
        parsed = notices.parse_notice(path.read_text(encoding="utf-8"))
        orgs = parsed.buyers + [w for lot in parsed.lots for w in lot.winners]
        for org in orgs:
            assert (org.nip, org.regon) == polish_ids(org.company_id, org.country), path.name
            found += bool(org.nip or org.regon)
    assert found
