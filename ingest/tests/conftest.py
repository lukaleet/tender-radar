"""Shared helpers: packages built from the fixture notices, and a fake TED and ECB.

Fixtures are real public notices from TED packages (contact names, e-mail addresses and
phone numbers redacted), one real search page and one real ECB CSV, recorded on
3 December 2026. See fixtures/README.md.
"""

import io
import shutil
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest

from ingest.http import NotAvailable

FIXTURES = Path(__file__).parent / "fixtures"
DAILY = FIXTURES / "ted" / "daily" / "20261203_235"
MONTHLY = FIXTURES / "ted" / "monthly"


def _add_bytes(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def build_daily(folder: Path, destination: Path, extra: dict[str, bytes] | None = None) -> Path:
    """A daily package as TED serves it: <date>_<issue>/<number>_<year>.xml."""
    with tarfile.open(destination, "w:gz") as tar:
        for notice in sorted(folder.glob("*.xml")):
            _add_bytes(tar, f"{folder.name}/{notice.name}", notice.read_bytes())
        for name, data in (extra or {}).items():
            _add_bytes(tar, name, data)
    return destination


def build_monthly(month: Path, destination: Path) -> Path:
    """A monthly package as TED serves it: a tar of daily packages under <MM>/."""
    with tarfile.open(destination, "w:gz") as outer:
        for folder in sorted(p for p in month.iterdir() if p.is_dir()):
            date, issue = folder.name.split("_")
            inner = io.BytesIO()
            with tarfile.open(fileobj=inner, mode="w:gz") as tar:
                for notice in sorted(folder.glob("*.xml")):
                    _add_bytes(tar, f"{folder.name}/{notice.name}", notice.read_bytes())
            name = f"{date[4:6]}/{date}_{date[:4]}{int(issue):03d}.tar.gz"
            _add_bytes(outer, name, inner.getvalue())
    return destination


def search_response(ids: list[str], issue: str | None, page: int, limit: int, total=None) -> dict:
    """A search answer in the shape of fixtures/ted/search-page.json."""
    chunk = ids[(page - 1) * limit : page * limit]
    notices = [{"publication-number": i, "ojs-number": issue} for i in chunk]
    return {
        "notices": notices,
        "totalNoticeCount": len(ids) if total is None else total,
        "iterationNextToken": None,
        "timedOut": False,
    }


class FakeHttp:
    """Stands in for ingest.http.Http: answers from callables and files, records calls."""

    def __init__(
        self,
        search: Callable[[dict], dict] | None = None,
        packages: dict[str, Path | Exception] | None = None,
        data: dict[str, bytes | Exception] | None = None,
    ) -> None:
        self.search = search
        self.packages = packages or {}
        self.data = data or {}
        self.calls: list[tuple] = []

    def post_json(self, url: str, payload: dict) -> dict:
        self.calls.append(("post", url, payload))
        return self.search(payload)

    def download(self, url: str, destination: Path, not_available=frozenset({404})) -> int:
        self.calls.append(("download", url))
        source = self.packages.get(url, NotAvailable(f"404 for {url}"))
        if isinstance(source, Exception):
            raise source
        shutil.copyfile(source, destination)
        return destination.stat().st_size

    def get_bytes(self, url: str) -> bytes:
        self.calls.append(("get", url))
        answer = next((v for k, v in self.data.items() if url.startswith(k)), None)
        if answer is None or isinstance(answer, Exception):
            raise answer or NotAvailable(f"404 for {url}")
        return answer


@pytest.fixture
def daily_package(tmp_path: Path) -> Path:
    return build_daily(DAILY, tmp_path / "daily.tar.gz")


@pytest.fixture
def monthly_package(tmp_path: Path) -> Path:
    return build_monthly(MONTHLY, tmp_path / "monthly.tar.gz")
