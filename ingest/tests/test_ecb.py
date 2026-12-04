import datetime as dt

import pytest

from ingest import ecb
from ingest.tests.conftest import FIXTURES, FakeHttp

CSV = (FIXTURES / "ecb" / "exr-pln-usd-2026-11-27_2026-12-03.csv").read_bytes()
START, END = dt.date(2026, 11, 27), dt.date(2026, 12, 3)


def test_rates_url_names_the_currencies():
    assert ecb.rates_url(START, END, ("PLN", "USD")) == (
        "https://data-api.ecb.europa.eu/service/data/EXR/D.PLN+USD.EUR.SP00.A"
        "?startPeriod=2026-11-27&endPeriod=2026-12-03&format=csvdata"
    )


def test_summarise_a_recorded_answer():
    summary = ecb.summarise(CSV, ("PLN", "USD", "GBP"))
    assert summary == {
        "rows": 10,
        "first_date": "2026-11-27",
        "last_date": "2026-12-03",
        "dates": 5,
        "currencies": ["PLN", "USD"],
        "missing_currencies": ["GBP"],
    }


def test_summarise_refuses_an_unexpected_shape():
    with pytest.raises(ValueError, match="lacks columns"):
        ecb.summarise(b"A,B\n1,2\n", ("PLN",))


def test_fetch_rates_keeps_the_csv_as_fetched(tmp_path):
    http = FakeHttp(data={ecb.rates_url(START, END, ("PLN", "USD")): CSV})
    manifest = ecb.fetch_rates(http, START, END, tmp_path, END, currencies=("PLN", "USD"))
    folder = tmp_path / "fx" / "2026-12-03"
    assert (folder / "ecb_exr_2026-11-27_2026-12-03.csv").read_bytes() == CSV
    assert (folder / "manifest.json").exists()
    assert manifest["complete"] is True
    assert manifest["rows"] == 10


def test_fetch_rates_flags_a_missing_currency(tmp_path):
    http = FakeHttp(data={ecb.rates_url(START, END, ("PLN", "USD", "GBP")): CSV})
    manifest = ecb.fetch_rates(http, START, END, tmp_path, END, currencies=("PLN", "USD", "GBP"))
    assert manifest["complete"] is False
    assert manifest["missing_currencies"] == ["GBP"]


def test_an_empty_window_writes_only_a_manifest(tmp_path):
    weekend = dt.date(2026, 11, 28), dt.date(2026, 11, 29)
    http = FakeHttp(data={ecb.rates_url(*weekend): b""})
    manifest = ecb.fetch_rates(http, *weekend, tmp_path, weekend[1])
    assert manifest["rows"] == 0
    assert manifest["complete"] is True
    assert [p.name for p in (tmp_path / "fx" / "2026-11-29").iterdir()] == ["manifest.json"]
