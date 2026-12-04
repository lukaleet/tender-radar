import datetime as dt
import gzip
import json
from pathlib import Path

import pytest

from ingest import ted
from ingest.http import NotAvailable
from ingest.landing import sha256_file
from ingest.tests.conftest import (
    DAILY,
    FIXTURES,
    MONTHLY,
    FakeHttp,
    build_daily,
    search_response,
)

DAY = dt.date(2026, 12, 3)
DAILY_URL = "https://ted.europa.eu/packages/daily/202600235"
MONTHLY_URL = "https://ted.europa.eu/packages/monthly/2024-01"
POLISH_DAILY = ["840123-2026", "840835-2026"]
POLISH_JANUARY = ["964-2024", "9430-2024", "29681-2024", "31246-2024", "47605-2024"]


@pytest.mark.parametrize(
    ("path", "family", "root", "countries", "in_poland"),
    [
        (DAILY / "00840835_2026.xml", "eforms", "ContractNotice", ("POL",), True),
        (DAILY / "00840123_2026.xml", "eforms", "ContractNotice", ("LUX", "POL"), True),
        (DAILY / "00839197_2026.xml", "eforms", "ContractNotice", ("AUT",), False),
        (
            MONTHLY / "20240116_011/00029681_2024.xml",
            "eforms",
            "ContractAwardNotice",
            ("POL",),
            True,
        ),
        (
            MONTHLY / "20240124_017/00047605_2024.xml",
            "eforms",
            "PriorInformationNotice",
            ("POL",),
            True,
        ),
        (MONTHLY / "20240126_019/00055254_2024.xml", "eforms", "ContractNotice", ("ITA",), False),
        (MONTHLY / "20240117_012/031246_2024.xml", "ted_export", "TED_EXPORT", ("PL",), True),
        (MONTHLY / "20240108_005/009430_2024.xml", "ted_export", "TED_EXPORT", ("PL",), True),
        (MONTHLY / "20240102_1/00000964_2024.xml", "ted_export", "TED_EXPORT", ("PL",), True),
        (MONTHLY / "20240126_019/052069_2024.xml", "ted_export", "TED_EXPORT", ("IT",), False),
    ],
)
def test_classify_real_notices(path, family, root, countries, in_poland):
    kind = ted.classify(path.read_bytes())
    assert (kind.schema_family, kind.root_element, kind.buyer_countries) == (
        family,
        root,
        countries,
    )
    assert kind.buyer_in_poland is in_poland


def test_classify_refuses_a_doctype():
    with pytest.raises(ValueError, match="DOCTYPE"):
        ted.classify(b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>')


def test_decode_xml_follows_the_declared_encoding():
    latin = '<?xml version="1.0" encoding="ISO-8859-1"?><a>ó</a>'.encode("latin-1")
    assert ted.decode_xml(latin).endswith("<a>ó</a>")
    utf8 = '<?xml version="1.0" encoding="UTF-8"?><a>żółw</a>'.encode()
    assert ted.decode_xml(utf8).endswith("<a>żółw</a>")
    assert ted.decode_xml(b"\xef\xbb\xbf<a/>") == "<a/>"
    assert ted.decode_xml(b"<a/>") == "<a/>"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("20261203_235/00840835_2026.xml", ("20261203", "235", "840835-2026")),
        ("20240116_011/027564_2024.xml", ("20240116", "011", "27564-2024")),
        ("20240102_1/00000964_2024.xml", ("20240102", "1", "964-2024")),
        ("20240221_2024037/00108796_2024.xml", ("20240221", "037", "108796-2024")),
    ],
)
def test_member_names_with_any_padding(name, expected):
    match = ted.MEMBER_RE.match(name)
    number = ted.publication_number(match["number"], match["year"])
    assert (match["date"], match["issue"], number) == expected


@pytest.mark.parametrize(
    "name", ["../etc/passwd", "20261203_235/notes.txt", "/20261203_235/1_2026.xml"]
)
def test_unexpected_member_names_do_not_match(name):
    assert ted.MEMBER_RE.match(name) is None


def test_daily_package_id():
    assert ted.daily_package_id("235/2026") == "202600235"
    assert ted.daily_package_id("1/2024") == "202400001"


def test_month_query_covers_the_whole_month():
    assert ted.month_query(2024, 2) == (
        "buyer-country=POL AND publication-date>=20240201 AND publication-date<=20240229"
        " AND NOT notice-type IN (brin-ecs brin-eeig)"
    )


def test_day_query_leaves_out_business_registration_notices():
    assert ted.day_query(DAY) == (
        "buyer-country=POL AND publication-date=20261203"
        " AND NOT notice-type IN (brin-ecs brin-eeig)"
    )


def test_read_package_with_the_year_before_the_issue(tmp_path):
    raw = (DAILY / "00840835_2026.xml").read_bytes()
    package = build_daily(
        tmp_path / "empty",
        tmp_path / "p.tar.gz",
        extra={
            "20261203_2026235/00840835_2026.xml": raw,
            "20261203_2025235/00840836_2026.xml": raw,
        },
    )
    scan = ted.read_package(package)
    assert [r["publication_number"] for r in scan.notices[DAY]] == ["840835-2026"]
    assert scan.notices[DAY][0]["ojs_issue"] == "235/2026"
    assert scan.skipped == [
        {"member": "20261203_2025235/00840836_2026.xml", "reason": "bad issue in member name"}
    ]


def test_read_daily_package_keeps_polish_buyers(tmp_path):
    package = build_daily(DAILY, tmp_path / "p.tar.gz", extra={"20261203_235/README": b"x"})
    scan = ted.read_package(package)
    assert scan.members == {DAY: 3}
    records = scan.notices[DAY]
    assert sorted(r["publication_number"] for r in records) == POLISH_DAILY
    assert scan.skipped == [{"member": "20261203_235/README", "reason": "unexpected member name"}]
    record = next(r for r in records if r["publication_number"] == "840835-2026")
    raw = (DAILY / "00840835_2026.xml").read_bytes()
    assert record["xml"] == raw.decode("utf-8")
    assert record["xml_bytes"] == len(raw)
    assert record["ojs_issue"] == "235/2026"
    assert record["publication_date"] == "2026-12-03"
    assert record["source_member"] == "20261203_235/00840835_2026.xml"


def test_read_daily_package_skips_a_notice_that_does_not_parse(tmp_path):
    package = build_daily(DAILY, tmp_path / "p.tar.gz", extra={"20261203_235/1_2026.xml": b"<a>"})
    scan = ted.read_package(package)
    assert scan.members == {DAY: 4}
    [skipped] = scan.skipped
    assert skipped["member"] == "20261203_235/1_2026.xml"
    assert skipped["reason"].startswith("not parsed")


def test_read_monthly_package_reads_every_inner_daily_package(monthly_package):
    scan = ted.read_package(monthly_package)
    assert len(scan.members) == 6
    assert sum(scan.members.values()) == 7
    numbers = sorted(r["publication_number"] for rs in scan.notices.values() for r in rs)
    assert numbers == sorted(POLISH_JANUARY)
    families = {
        r["publication_number"]: r["schema_family"] for rs in scan.notices.values() for r in rs
    }
    assert families["9430-2024"] == "ted_export"
    assert families["29681-2024"] == "eforms"
    assert not scan.skipped


def test_search_total_reads_a_recorded_answer():
    recorded = json.loads((FIXTURES / "ted" / "search-page.json").read_text())
    http = FakeHttp(search=lambda payload: recorded)
    total, notices = ted.search_total(http, ted.day_query(DAY), ["ojs-number"])
    assert total == 575
    assert notices[0]["ojs-number"] == "235/2026"


def test_search_all_pages_until_the_total(monkeypatch):
    monkeypatch.setattr(ted, "PAGE_SIZE", 2)
    ids = ["1-2026", "2-2026", "3-2026", "4-2026", "5-2026"]
    http = FakeHttp(search=lambda p: search_response(ids, "1/2026", p["page"], p["limit"]))
    total, notices = ted.search_all(http, "q", ["publication-number"])
    assert total == 5
    assert [n["publication-number"] for n in notices] == ids
    assert [call[2]["page"] for call in http.calls] == [1, 2, 3]


def test_search_all_refuses_a_short_answer():
    http = FakeHttp(search=lambda p: search_response(["1-2026"], "1/2026", p["page"], 250, total=3))
    with pytest.raises(RuntimeError, match="returned 1 of 3"):
        ted.search_all(http, "q", ["publication-number"])


def _daily_http(daily_package, ids=POLISH_DAILY, packages=None):
    def search(payload):
        if payload["query"] == ted.day_query(DAY):
            return search_response(ids, "235/2026", payload["page"], payload["limit"])
        raise AssertionError(payload)

    return FakeHttp(search=search, packages=packages or {DAILY_URL: daily_package})


def _read_notices(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def test_fetch_day_writes_notices_and_a_passing_manifest(tmp_path, daily_package):
    out = tmp_path / "out"
    manifest = ted.fetch_day(_daily_http(daily_package), DAY, out, tmp_path)
    folder = out / "ted" / "2026-12-03"
    assert sorted(p.name for p in folder.iterdir()) == ["manifest.json", "notices.jsonl.gz"]
    records = _read_notices(folder / "notices.jsonl.gz")
    assert [r["publication_number"] for r in records] == POLISH_DAILY
    assert json.loads((folder / "manifest.json").read_text()) == manifest
    assert manifest["complete"] is True
    assert manifest["ojs_issue"] == "235/2026"
    assert manifest["package"]["id"] == "202600235"
    assert manifest["notices_in_package"] == 3
    assert manifest["notices_written"] == 2
    assert manifest["check"] | {"query": None} == {
        "method": "search",
        "scope": "2026-12-03",
        "query": None,
        "expected": 2,
        "found": 2,
        "missing": [],
        "unexpected": [],
        "passed": True,
    }
    assert manifest["files"][0]["sha256"] == sha256_file(folder / "notices.jsonl.gz")
    assert list(tmp_path.glob("daily-*")) == []  # the package is deleted after use


def test_fetch_day_is_byte_for_byte_repeatable(tmp_path, daily_package):
    first = ted.fetch_day(_daily_http(daily_package), DAY, tmp_path / "a", tmp_path)
    second = ted.fetch_day(_daily_http(daily_package), DAY, tmp_path / "b", tmp_path)
    assert first["files"] == second["files"]


def test_fetch_day_reports_a_mismatch_with_search(tmp_path, daily_package):
    http = _daily_http(daily_package, ids=["840835-2026", "999999-2026"])
    manifest = ted.fetch_day(http, DAY, tmp_path / "out", tmp_path)
    assert manifest["complete"] is False
    assert manifest["check"]["missing"] == ["999999-2026"]
    assert manifest["check"]["unexpected"] == ["840123-2026"]
    assert manifest["notices_written"] == 2  # written anyway; the manifest says what is wrong


def test_fetch_day_without_an_issue_writes_only_a_manifest(tmp_path):
    http = FakeHttp(search=lambda p: search_response([], None, p["page"], p["limit"]))
    saturday = dt.date(2026, 12, 5)
    manifest = ted.fetch_day(http, saturday, tmp_path / "out", tmp_path)
    folder = tmp_path / "out" / "ted" / "2026-12-05"
    assert [p.name for p in folder.iterdir()] == ["manifest.json"]
    assert manifest["ojs_issue"] is None
    assert manifest["complete"] is True
    assert not [c for c in http.calls if c[0] == "download"]


def test_fetch_day_when_the_package_is_not_published_yet(tmp_path, daily_package):
    http = _daily_http(daily_package, packages={DAILY_URL: NotAvailable("404")})
    with pytest.raises(NotAvailable):
        ted.fetch_day(http, DAY, tmp_path / "out", tmp_path)
    assert not (tmp_path / "out" / "ted" / "2026-12-03").exists()


def test_fetch_month_writes_one_folder_per_publication_date(tmp_path, monthly_package):
    def search(payload):
        assert payload["query"] == ted.month_query(2024, 1)
        return search_response(POLISH_JANUARY, None, 1, 1)

    http = FakeHttp(search=search, packages={MONTHLY_URL: monthly_package})
    manifests = ted.fetch_month(http, 2024, 1, tmp_path / "out", tmp_path)
    dates = [m["publication_date"] for m in manifests]
    assert dates == [
        "2024-01-02",
        "2024-01-08",
        "2024-01-16",
        "2024-01-17",
        "2024-01-24",
        "2024-01-26",
    ]
    assert all(m["complete"] is True and m["check"]["expected"] == 5 for m in manifests)
    assert sum(m["notices_written"] for m in manifests) == 5
    january_26 = tmp_path / "out" / "ted" / "2024-01-26"
    assert [p.name for p in january_26.iterdir()] == ["manifest.json"]  # no Polish notice that day
    old = _read_notices(tmp_path / "out" / "ted" / "2024-01-02" / "notices.jsonl.gz")
    assert old[0]["schema_family"] == "ted_export"
    assert old[0]["ojs_issue"] == "1/2024"


def test_fetch_month_flags_a_different_search_total(tmp_path, monthly_package):
    http = FakeHttp(
        search=lambda p: search_response(POLISH_JANUARY + ["1-2024"], None, 1, 1),
        packages={MONTHLY_URL: monthly_package},
    )
    manifests = ted.fetch_month(http, 2024, 1, tmp_path / "out", tmp_path)
    assert {m["complete"] for m in manifests} == {False}


def test_fetch_month_without_the_check(tmp_path, monthly_package):
    http = FakeHttp(packages={MONTHLY_URL: monthly_package})
    manifests = ted.fetch_month(http, 2024, 1, tmp_path / "out", tmp_path, check_total=False)
    assert {m["complete"] for m in manifests} == {None}
    assert not [c for c in http.calls if c[0] == "post"]
