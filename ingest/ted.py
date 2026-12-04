"""TED notices of Polish buyers, from TED's daily and monthly XML packages (DR-11).

A daily package holds every notice of one Official Journal S issue; a monthly package is a
tar of that month's daily packages. Both are read in memory, never extracted to disk, and
only notices with a buyer in Poland are kept: for eForms, a buyer organisation's country is
POL; for the old TED_EXPORT schema of early 2024 (D7), the notice's ISO_COUNTRY is PL. On
3 December 2026 this kept exactly the 575 notices that search returned for
`buyer-country=POL`, and in January 2024, 5,150 eForms and 4,153 old-schema notices, the
9,303 that search counted (spike 1.2a and 1.2b).

The daily run also asks search for the day's notices: the answer gives the issue number,
which names the package, and the list the package is checked against. Output, per
publication date: `notices.jsonl.gz` (one notice per line with the raw XML as text) and
`manifest.json` (counts, the check, file hashes).
"""

import collections
import datetime as dt
import hashlib
import io
import re
import tarfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from ingest import __version__
from ingest.http import Http
from ingest.landing import sha256_file, utc_now, write_jsonl_gz, write_manifest

SEARCH_URL = "https://api.ted.europa.eu/v3/notices/search"
DAILY_PACKAGE_URL = "https://ted.europa.eu/packages/daily/{package_id}"
MONTHLY_PACKAGE_URL = "https://ted.europa.eu/packages/monthly/{package_id}"
BUYER_COUNTRY = "POL"  # eForms: ISO 3166-1 alpha-3
BUYER_COUNTRY_OLD = "PL"  # TED_EXPORT R2.0.9: alpha-2
PAGE_SIZE = 250
MAX_NOTICE_BYTES = 64 * 1024 * 1024
MAX_INNER_PACKAGE_BYTES = 1024 * 1024 * 1024
NOTICES_FILE = "notices.jsonl.gz"

# A notice in a package: <YYYYMMDD>_<issue>/<number>_<year>.xml. Zero padding varies:
# 20261203_235/00840835_2026.xml, 20240116_011/027564_2024.xml, 20240102_1/00000964_2024.xml.
# Some packages put the year before a three-digit issue: 20240221_2024037/00108796_2024.xml
# (seven daily packages from 2024 to 2026, 1.7b).
MEMBER_RE = re.compile(
    r"^(?P<date>\d{8})_(?:(?P<issue_year>\d{4})(?=\d{3}/))?(?P<issue>\d{1,3})"
    r"/(?P<number>\d{1,8})_(?P<year>\d{4})\.xml$"
)
# Business registration notices (European companies and EEIGs) name no buyer, so the fetcher
# drops them, but search counts them for the company's country; the checks leave them out
# (1.7c).
NOT_PROCUREMENT = "NOT notice-type IN (brin-ecs brin-eeig)"
ENCODING_RE = re.compile(rb"""^<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")


@dataclass(frozen=True)
class Classified:
    schema_family: str  # "eforms" or "ted_export"
    root_element: str
    buyer_countries: tuple[str, ...]

    @property
    def buyer_in_poland(self) -> bool:
        wanted = BUYER_COUNTRY_OLD if self.schema_family == "ted_export" else BUYER_COUNTRY
        return wanted in self.buyer_countries


@dataclass
class PackageScan:
    """What a package held, by publication date."""

    notices: dict[dt.date, list[dict]] = field(
        default_factory=lambda: collections.defaultdict(list)
    )
    members: collections.Counter = field(default_factory=collections.Counter)
    skipped: list[dict] = field(default_factory=list)

    def skipped_for(self, day: dt.date) -> list[dict]:
        return [s for s in self.skipped if s.get("publication_date") in (None, day.isoformat())]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def classify(data: bytes) -> Classified:
    """Schema family, root element and buyer countries of one notice."""
    if b"<!DOCTYPE" in data:
        raise ValueError("DOCTYPE declarations are not accepted")
    root = ET.fromstring(data)
    name = _local(root.tag)
    if name == "TED_EXPORT":
        countries = {
            element.get("VALUE", "")
            for element in root.iterfind(".//{*}CODED_DATA_SECTION/{*}NOTICE_DATA/{*}ISO_COUNTRY")
        }
        return Classified("ted_export", name, tuple(sorted(countries - {""})))
    buyer_ids = {
        element.text.strip()
        for element in root.iterfind(".//{*}ContractingParty/{*}Party/{*}PartyIdentification/{*}ID")
        if element.text
    }
    countries = set()
    for company in root.iterfind(".//{*}Organizations/{*}Organization/{*}Company"):
        organisation_id = (company.findtext("{*}PartyIdentification/{*}ID") or "").strip()
        if organisation_id in buyer_ids:
            country = company.findtext("{*}PostalAddress/{*}Country/{*}IdentificationCode")
            if country and country.strip():
                countries.add(country.strip())
    return Classified("eforms", name, tuple(sorted(countries)))


def decode_xml(data: bytes) -> str:
    """The notice as text, decoded with the encoding its XML declaration names (UTF-8 if none).

    In January 2024, 285 eForms notices declared ISO-8859-1; all were plain ASCII (1.2c).
    """
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8")
    match = ENCODING_RE.match(data)
    return data.decode(match.group(1).decode("ascii") if match else "utf-8")


def publication_number(number: str, year: str) -> str:
    return f"{int(number)}-{year}"


def _sort_key(record: dict) -> tuple[int, int]:
    number, year = record["publication_number"].split("-")
    return int(year), int(number)


def read_package(path: Path) -> PackageScan:
    """Read a daily package, or a monthly one (a tar of daily packages), without extracting."""
    scan = PackageScan()
    with tarfile.open(path, "r:gz") as outer:
        for member in outer:
            if not member.isfile():
                continue
            if member.name.endswith(".tar.gz"):
                if member.size > MAX_INNER_PACKAGE_BYTES:
                    scan.skipped.append(
                        {"member": member.name, "reason": "inner package too large"}
                    )
                    continue
                inner_bytes = outer.extractfile(member).read()
                with tarfile.open(fileobj=io.BytesIO(inner_bytes), mode="r:gz") as inner:
                    for inner_member in inner:
                        if inner_member.isfile():
                            _read_notice(inner, inner_member, scan)
            else:
                _read_notice(outer, member, scan)
    return scan


def _read_notice(tar: tarfile.TarFile, member: tarfile.TarInfo, scan: PackageScan) -> None:
    match = MEMBER_RE.match(member.name)
    if not match:
        scan.skipped.append({"member": member.name, "reason": "unexpected member name"})
        return
    try:
        day = dt.datetime.strptime(match["date"], "%Y%m%d").date()
    except ValueError:
        scan.skipped.append({"member": member.name, "reason": "bad date in member name"})
        return
    if match["issue_year"] not in (None, match["date"][:4]):
        scan.skipped.append({"member": member.name, "reason": "bad issue in member name"})
        return
    scan.members[day] += 1
    skip = {"member": member.name, "publication_date": day.isoformat()}
    if member.size > MAX_NOTICE_BYTES:
        scan.skipped.append({**skip, "reason": "notice too large"})
        return
    data = tar.extractfile(member).read()
    try:
        kind = classify(data)
    except (ET.ParseError, ValueError) as error:
        scan.skipped.append({**skip, "reason": f"not parsed: {error}"})
        return
    if not kind.buyer_in_poland:
        return
    try:
        text = decode_xml(data)
    except (UnicodeDecodeError, LookupError) as error:
        scan.skipped.append({**skip, "reason": f"not decoded: {error}"})
        return
    scan.notices[day].append(
        {
            "publication_number": publication_number(match["number"], match["year"]),
            "publication_date": day.isoformat(),
            "ojs_issue": f"{int(match['issue'])}/{day.year}",
            "schema_family": kind.schema_family,
            "root_element": kind.root_element,
            "buyer_countries": list(kind.buyer_countries),
            "source_member": member.name,
            "xml_bytes": len(data),
            "xml_sha256": hashlib.sha256(data).hexdigest(),
            "xml": text,
        }
    )


def search_all(http: Http, query: str, fields: list[str]) -> tuple[int, list[dict]]:
    """Every notice a search query matches, page by page (DR-11: one request a second)."""
    notices: list[dict] = []
    page = 1
    while True:
        payload = {"query": query, "fields": fields, "limit": PAGE_SIZE, "page": page}
        response = http.post_json(SEARCH_URL, payload)
        if response.get("timedOut"):
            raise RuntimeError(f"TED search timed out: {query}")
        total = int(response["totalNoticeCount"])
        batch = response.get("notices") or []
        notices.extend(batch)
        if not batch or len(notices) >= total:
            if len(notices) != total:
                raise RuntimeError(f"TED search returned {len(notices)} of {total}: {query}")
            return total, notices
        page += 1


def search_total(http: Http, query: str, fields: list[str] | None = None) -> tuple[int, list[dict]]:
    payload = {"query": query, "fields": fields or ["publication-number"], "limit": 1, "page": 1}
    response = http.post_json(SEARCH_URL, payload)
    if response.get("timedOut"):
        raise RuntimeError(f"TED search timed out: {query}")
    return int(response["totalNoticeCount"]), response.get("notices") or []


def day_query(day: dt.date) -> str:
    return f"buyer-country={BUYER_COUNTRY} AND publication-date={day:%Y%m%d} AND {NOT_PROCUREMENT}"


def month_query(year: int, month: int) -> str:
    first = dt.date(year, month, 1)
    last = (first + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    return (
        f"buyer-country={BUYER_COUNTRY} AND publication-date>={first:%Y%m%d}"
        f" AND publication-date<={last:%Y%m%d} AND {NOT_PROCUREMENT}"
    )


def daily_package_id(ojs_issue: str) -> str:
    """'235/2026' -> '202600235', the number in the daily package URL."""
    number, year = ojs_issue.split("/")
    return f"{int(year)}{int(number):05d}"


def _package_entry(kind: str, package_id: str, url: str, path: Path) -> dict:
    return {
        "kind": kind,
        "id": package_id,
        "url": url,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _write_day(
    out: Path,
    day: dt.date,
    scan: PackageScan | None,
    base: dict,
    check: dict,
    started_at: str,
) -> dict:
    folder = out / "ted" / day.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    records = sorted(scan.notices.get(day, []), key=_sort_key) if scan else []
    files = []
    notices_path = folder / NOTICES_FILE
    if records:
        files.append(write_jsonl_gz(notices_path, records))
    else:
        notices_path.unlink(missing_ok=True)
    manifest = {
        "source": "ted",
        "fetcher_version": __version__,
        "started_at": started_at,
        "finished_at": utc_now(),
        "publication_date": day.isoformat(),
        "buyer_country": BUYER_COUNTRY,
        **base,
        "notices_in_package": scan.members.get(day, 0) if scan else 0,
        "notices_written": len(records),
        "schema_families": dict(collections.Counter(r["schema_family"] for r in records)),
        "check": check,
        "complete": check["passed"],
        "skipped": scan.skipped_for(day) if scan else [],
        "files": files,
    }
    write_manifest(folder, manifest)
    return manifest


def fetch_day(http: Http, day: dt.date, out: Path, workdir: Path) -> dict:
    """Fetch one publication date from its daily package and check it against search."""
    started_at = utc_now()
    query = day_query(day)
    total, found = search_all(http, query, ["publication-number", "ojs-number"])
    expected = {notice["publication-number"] for notice in found}
    issues = {notice.get("ojs-number") for notice in found} - {None}
    if not issues:
        any_total, any_found = search_total(http, f"publication-date={day:%Y%m%d}", ["ojs-number"])
        issues = {notice.get("ojs-number") for notice in any_found} - {None}
        if not any_total:
            check = {
                "method": "search",
                "scope": day.isoformat(),
                "query": query,
                "expected": 0,
                "found": 0,
                "missing": [],
                "unexpected": [],
                "passed": True,
            }
            base = {"ojs_issue": None, "package": None, "note": "no OJ S issue on this date"}
            return _write_day(out, day, None, base, check, started_at)
    if len(issues) != 1:
        raise RuntimeError(f"{day}: search names several OJ S issues: {sorted(issues)}")
    ojs_issue = issues.pop()
    package_id = daily_package_id(ojs_issue)
    url = DAILY_PACKAGE_URL.format(package_id=package_id)
    path = workdir / f"daily-{package_id}.tar.gz"
    http.download(url, path, not_available=frozenset({400, 404}))
    try:
        scan = read_package(path)
        package = _package_entry("daily", package_id, url, path)
    finally:
        path.unlink(missing_ok=True)
    found_ids = {record["publication_number"] for record in scan.notices.get(day, [])}
    other_dates = sorted(d.isoformat() for d in scan.members if d != day)
    check = {
        "method": "search",
        "scope": day.isoformat(),
        "query": query,
        "expected": total,
        "found": len(found_ids),
        "missing": sorted(expected - found_ids),
        "unexpected": sorted(found_ids - expected),
    }
    check["passed"] = not check["missing"] and not check["unexpected"] and not other_dates
    base = {"ojs_issue": ojs_issue, "package": package}
    if other_dates:
        base["note"] = f"the package also holds other dates: {other_dates}"
    return _write_day(out, day, scan, base, check, started_at)


def fetch_month(
    http: Http, year: int, month: int, out: Path, workdir: Path, check_total: bool = True
) -> list[dict]:
    """Fetch one month from its monthly package; check the month's total against search."""
    started_at = utc_now()
    package_id = f"{year}-{month:02d}"
    url = MONTHLY_PACKAGE_URL.format(package_id=package_id)
    path = workdir / f"monthly-{package_id}.tar.gz"
    http.download(url, path)
    try:
        scan = read_package(path)
        package = _package_entry("monthly", package_id, url, path)
    finally:
        path.unlink(missing_ok=True)
    written = sum(len(records) for records in scan.notices.values())
    outside = sorted(d.isoformat() for d in scan.members if (d.year, d.month) != (year, month))
    check = {"method": "search_total", "scope": package_id, "found": written}
    if check_total:
        query = month_query(year, month)
        total, _ = search_total(http, query)
        check |= {"query": query, "expected": total, "passed": total == written and not outside}
    else:
        check |= {"query": None, "expected": None, "passed": False if outside else None}
    manifests = []
    for day in sorted(scan.members):
        issues = {record["ojs_issue"] for record in scan.notices.get(day, [])}
        base = {"ojs_issue": issues.pop() if len(issues) == 1 else None, "package": package}
        if outside:
            base["note"] = f"the package also holds dates outside {package_id}: {outside}"
        manifests.append(_write_day(out, day, scan, base, check, started_at))
    if not manifests:
        raise RuntimeError(f"monthly package {package_id} held no notices")
    return manifests
