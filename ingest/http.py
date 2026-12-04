"""A small HTTP client: a pause between requests, and back-off on 429 and server errors.

TED search answered 429 at about one request a second although the published limit is
700 a minute (spike 0.12b), and the ECB API answered a transient 503 (1.2), so every
request goes through the same pacing and retry loop.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

# A neutral default. Set INGEST_USER_AGENT to identify the project to the APIs.
DEFAULT_USER_AGENT = "python-urllib ingest/0.1"
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
NOT_AVAILABLE = frozenset({404})
CHUNK = 1024 * 1024


class NotAvailable(Exception):
    """The resource does not exist (yet)."""


class Http:
    def __init__(
        self,
        *,
        min_interval: float = 1.0,
        retries: int = 6,
        timeout: float = 300,
        user_agent: str | None = None,
        urlopen: Callable[..., Any] = urllib.request.urlopen,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.min_interval = min_interval
        self.retries = retries
        self.timeout = timeout
        self.user_agent = user_agent or os.environ.get("INGEST_USER_AGENT") or DEFAULT_USER_AGENT
        self._urlopen = urlopen
        self._sleep = sleep
        self._clock = clock
        self._log = log or (lambda message: print(message, file=sys.stderr, flush=True))
        self._last_start: float | None = None

    def post_json(self, url: str, payload: dict) -> dict:
        body = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        return json.loads(self._request(url, body, headers, lambda response: response.read()))

    def get_bytes(self, url: str) -> bytes:
        return self._request(url, None, {}, lambda response: response.read())

    def download(
        self, url: str, destination: Path, not_available: frozenset[int] = NOT_AVAILABLE
    ) -> int:
        """Stream a response to a file, written whole or not at all. Returns its size.

        TED answers 404 for a package not published yet and 400 for an issue number that
        was never used (1.2e), so the TED fetcher passes both as `not_available`.
        """
        partial = destination.with_name(destination.name + ".part")

        def save(response: Any) -> int:
            size = 0
            with partial.open("wb") as out:
                while chunk := response.read(CHUNK):
                    out.write(chunk)
                    size += len(chunk)
            return size

        try:
            size = self._request(url, None, {}, save, not_available)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        partial.replace(destination)
        return size

    def _request(
        self,
        url: str,
        body: bytes | None,
        headers: dict,
        consume: Callable[[Any], Any],
        not_available: frozenset[int] = NOT_AVAILABLE,
    ) -> Any:
        headers = {"User-Agent": self.user_agent, **headers}
        for attempt in range(self.retries + 1):
            self._pace()
            request = urllib.request.Request(
                url, data=body, headers=headers, method="POST" if body is not None else "GET"
            )
            try:
                with self._urlopen(request, timeout=self.timeout) as response:
                    return consume(response)
            except urllib.error.HTTPError as error:
                if error.code in not_available:
                    raise NotAvailable(f"{error.code} for {url}") from error
                if error.code not in RETRYABLE_STATUS or attempt == self.retries:
                    raise
                wait = _retry_after(error) or _backoff(attempt)
                self._log(f"HTTP {error.code} for {url}; retry {attempt + 1} in {wait:.0f} s")
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if attempt == self.retries:
                    raise
                wait = _backoff(attempt)
                self._log(f"{error!r} for {url}; retry {attempt + 1} in {wait:.0f} s")
            self._sleep(wait)
        raise AssertionError("unreachable")

    def _pace(self) -> None:
        now = self._clock()
        if self._last_start is not None:
            wait = self.min_interval - (now - self._last_start)
            if wait > 0:
                self._sleep(wait)
                now += wait
        self._last_start = now


def _backoff(attempt: int) -> float:
    return float(min(10 * 2**attempt, 300))


def _retry_after(error: urllib.error.HTTPError) -> float | None:
    value = error.headers.get("Retry-After") if error.headers else None
    if value and value.strip().isdigit():
        return float(min(int(value.strip()), 600))
    return None
