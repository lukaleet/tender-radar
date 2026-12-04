import email.message
import io
import json
import urllib.error

import pytest

from ingest.http import Http, NotAvailable


class Response(io.BytesIO):
    """What urlopen returns: readable, and a context manager (BytesIO already is one)."""


def http_error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://example.invalid", code, "error", headers, None)


class Script:
    """A fake urlopen that plays back answers in order and records the requests."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return Response(answer)


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make(script, clock=None, **kwargs):
    clock = clock or Clock()
    http = Http(urlopen=script, sleep=clock.sleep, clock=clock.time, log=lambda m: None, **kwargs)
    return http, clock


def test_post_json_sends_json_and_a_user_agent():
    script = Script(b'{"totalNoticeCount": 1}')
    http, _ = make(script, user_agent="test-agent")
    assert http.post_json("https://example.invalid/search", {"q": 1}) == {"totalNoticeCount": 1}
    request = script.requests[0]
    assert request.get_method() == "POST"
    assert json.loads(request.data) == {"q": 1}
    assert request.get_header("User-agent") == "test-agent"
    assert request.get_header("Content-type") == "application/json"


def test_requests_are_paced_by_min_interval():
    script = Script(b"a", b"b")
    http, clock = make(script, min_interval=1.0)
    http.get_bytes("https://example.invalid/1")
    clock.now += 0.25
    http.get_bytes("https://example.invalid/2")
    assert clock.sleeps == [pytest.approx(0.75)]


def test_429_waits_for_retry_after_then_succeeds():
    script = Script(http_error(429, "7"), b"ok")
    http, clock = make(script, min_interval=0)
    assert http.get_bytes("https://example.invalid") == b"ok"
    assert clock.sleeps == [7.0]


def test_server_errors_back_off_exponentially():
    script = Script(http_error(503), http_error(502), b"ok")
    http, clock = make(script, min_interval=0)
    assert http.get_bytes("https://example.invalid") == b"ok"
    assert clock.sleeps == [10.0, 20.0]


def test_connection_errors_are_retried():
    script = Script(urllib.error.URLError("reset"), TimeoutError(), b"ok")
    http, clock = make(script, min_interval=0)
    assert http.get_bytes("https://example.invalid") == b"ok"
    assert clock.sleeps == [10.0, 20.0]


def test_gives_up_after_the_last_retry():
    script = Script(*(http_error(429) for _ in range(3)))
    http, _ = make(script, min_interval=0, retries=2)
    with pytest.raises(urllib.error.HTTPError):
        http.get_bytes("https://example.invalid")
    assert not script.answers


def test_404_means_not_available_and_is_not_retried():
    script = Script(http_error(404))
    http, clock = make(script)
    with pytest.raises(NotAvailable):
        http.get_bytes("https://example.invalid")
    assert clock.sleeps == []


def test_400_is_an_error_unless_the_caller_says_not_available(tmp_path):
    http, _ = make(Script(http_error(400)))
    with pytest.raises(urllib.error.HTTPError):
        http.post_json("https://example.invalid", {})
    http, _ = make(Script(http_error(400)))
    target = tmp_path / "package.tar.gz"
    with pytest.raises(NotAvailable):
        http.download("https://example.invalid", target, not_available=frozenset({400}))


def test_download_writes_the_whole_file(tmp_path):
    data = bytes(range(256)) * 9000  # more than one read chunk
    http, _ = make(Script(data))
    target = tmp_path / "package.tar.gz"
    assert http.download("https://example.invalid", target) == len(data)
    assert target.read_bytes() == data
    assert not (tmp_path / "package.tar.gz.part").exists()


def test_failed_download_leaves_no_file(tmp_path):
    http, _ = make(Script(http_error(404)))
    target = tmp_path / "package.tar.gz"
    with pytest.raises(NotAvailable):
        http.download("https://example.invalid", target)
    assert list(tmp_path.iterdir()) == []
