"""The reference files in src/tender_radar/data load and pass their checks (DR-61)."""

import datetime as dt
from decimal import Decimal

import pytest

from tender_radar import reference

REVIEW_HEADER = (
    "publication_number,lot_id,verdict,reason,awarded_value,currency,title,reviewed_by,"
    "reviewed_on\n"
)


def test_cpv_divisions():
    divisions = dict(reference.cpv_divisions())
    assert len(divisions) == 45
    assert divisions["72"].startswith("IT services")
    assert divisions["48"] == "Software package and information systems"


def test_voivodeships_cover_every_polish_nuts2_region():
    regions = {nuts2: name for nuts2, name, _ in reference.voivodeships()}
    assert len(regions) == 17
    assert len(set(regions.values())) == 16
    assert regions["PL22"] == "Śląskie"
    assert regions["PL91"] == regions["PL92"] == "Mazowieckie"


def test_buyer_legal_types():
    types = {code: group for code, _, group in reference.buyer_legal_types()}
    assert types["la"] == "Local authority"
    assert types["body-pl-la"] == "Body governed by public law"


def test_awarded_value_reviews():
    reviews = reference.awarded_value_reviews()
    assert len(reviews) >= 139
    verdicts = {r[2] for r in reviews}
    assert verdicts <= set(reference.VERDICTS)
    first = reviews[0]
    assert isinstance(first[4], Decimal) and isinstance(first[8], dt.date)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("1-2026,LOT-0001,maybe,x,1.00,PLN,t,claude,2026-12-04\n", "verdict"),
        ("1-2026,LOT-0001,plausible,,1.00,PLN,t,claude,2026-12-04\n", "reason"),
        ("1-2026,LOT-0001,plausible,x,abc,PLN,t,claude,2026-12-04\n", "1-2026"),
        ("1-2026,LOT-0001,plausible,x,1.00,PLN,t,claude,4 Dec\n", "1-2026"),
        ("ZP 1,LOT-0001,plausible,x,1.00,PLN,t,claude,2026-12-04\n", "bad key"),
        ("1-2026,LOT-0001,plausible,x,1.00,PLN,t,claude\n", "number of fields"),
    ],
)
def test_awarded_value_reviews_refuse_bad_rows(row, message):
    with pytest.raises(ValueError, match=message):
        reference.awarded_value_reviews(REVIEW_HEADER + row)


def test_awarded_value_reviews_refuse_a_lot_reviewed_twice():
    row = "1-2026,LOT-0001,plausible,x,1.00,PLN,t,claude,2026-12-04\n"
    with pytest.raises(ValueError, match="twice"):
        reference.awarded_value_reviews(REVIEW_HEADER + row + row)


def test_wrong_columns_are_refused():
    with pytest.raises(ValueError, match="columns"):
        reference.cpv_divisions("code,name\n72,IT\n")


def test_estimated_value_reviews():
    reviews = reference.estimated_value_reviews()
    whole = {r[0]: r[2] for r in reviews if r[1] == "*"}
    # The platforms' test notices are rejected whole; OCRE's lots are each one country's share.
    assert whole["613471-2025"] == whole["761228-2025"] == "implausible"
    assert whole["260645-2024"] == "plausible"
    assert {r[2] for r in reviews} <= {"plausible", "implausible", "unsure"}


def test_a_whole_notice_review_excludes_lot_reviews():
    header = REVIEW_HEADER.replace("awarded_value", "estimated_value")
    rows = (
        "1-2026,*,implausible,a test notice,1.00,PLN,t,claude,2026-12-04\n"
        "1-2026,LOT-0001,plausible,x,1.00,PLN,t,claude,2026-12-04\n"
    )
    with pytest.raises(ValueError, match="two verdicts"):
        reference.estimated_value_reviews(header + rows)


def test_document_files_name_one_uploaded_swz_per_labelled_tender():
    files = reference.document_files()
    assert len(files) == 536
    swz = [f for f in files if f[2] == "swz"]
    assert len(swz) == 35 and all(f[5] for f in swz)
    assert len({f[0] for f in swz}) == 35


def test_document_files_refuses_bad_rows():
    header = "publication_number,file,role,bytes,sha256,staged,skipped_because\n"
    good = f"777986-2026,SWZ.pdf,swz,10,{'a' * 64},yes,\n"
    assert reference.document_files(header + good)[0] == (
        "777986-2026",
        "SWZ.pdf",
        "swz",
        10,
        "a" * 64,
        True,
    )
    for bad in [
        good.replace("swz,", "invoice,"),
        good.replace("SWZ.pdf", "../SWZ.pdf"),
        good.replace(",yes,", ",maybe,"),
        good.replace("a" * 64, "a" * 63),
    ]:
        with pytest.raises(ValueError, match="bad row"):
            reference.document_files(header + bad)
    with pytest.raises(ValueError, match="twice"):
        reference.document_files(header + good + good)
