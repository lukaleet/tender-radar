import pytest

from ingest import __main__ as cli
from ingest import ted
from ingest.http import NotAvailable
from ingest.tests.conftest import FakeHttp, search_response

DAILY_URL = "https://ted.europa.eu/packages/daily/202600235"


def run(monkeypatch, http, argv):
    monkeypatch.setattr(cli, "Http", lambda **kwargs: http)
    return cli.main(argv)


def _search(ids):
    return lambda p: search_response(ids, "235/2026", p["page"], p["limit"])


def test_ted_daily_exits_0_when_the_check_passes(monkeypatch, tmp_path, daily_package):
    http = FakeHttp(
        search=_search(["840123-2026", "840835-2026"]), packages={DAILY_URL: daily_package}
    )
    argv = ["ted-daily", "--date", "2026-12-03", "--out", str(tmp_path)]
    assert run(monkeypatch, http, argv) == 0
    assert (tmp_path / "ted" / "2026-12-03" / "notices.jsonl.gz").exists()


def test_ted_daily_exits_3_when_the_check_fails(monkeypatch, tmp_path, daily_package):
    http = FakeHttp(search=_search(["840835-2026"]), packages={DAILY_URL: daily_package})
    argv = ["ted-daily", "--date", "2026-12-03", "--out", str(tmp_path)]
    assert run(monkeypatch, http, argv) == cli.EXIT_CHECK_FAILED


def test_ted_daily_exits_4_when_a_package_is_missing_and_goes_on(monkeypatch, tmp_path):
    http = FakeHttp(search=_search(["840835-2026"]), packages={DAILY_URL: NotAvailable("404")})
    argv = ["ted-daily", "--from", "2026-12-03", "--to", "2026-12-04", "--out", str(tmp_path)]
    assert run(monkeypatch, http, argv) == cli.EXIT_NOT_AVAILABLE
    assert [c[1] for c in http.calls if c[0] == "post"].count(ted.SEARCH_URL) == 2  # both days


def test_ted_daily_refuses_date_with_a_range():
    with pytest.raises(SystemExit):
        cli.main(["ted-daily", "--date", "2026-12-03", "--from", "2026-12-01"])


def test_ted_monthly_walks_the_months(monkeypatch, tmp_path):
    http = FakeHttp()
    argv = [
        "ted-monthly",
        "--from",
        "2024-11",
        "--to",
        "2025-02",
        "--no-check",
        "--out",
        str(tmp_path),
    ]
    assert run(monkeypatch, http, argv) == cli.EXIT_NOT_AVAILABLE
    assert [c[1].rsplit("/", 1)[1] for c in http.calls] == [
        "2024-11",
        "2024-12",
        "2025-01",
        "2025-02",
    ]
