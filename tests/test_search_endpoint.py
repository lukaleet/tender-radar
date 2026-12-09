"""The on-demand AI Search endpoint and index (src/jobs/search_endpoint.py, DR-21)."""

import pytest

from jobs import search_endpoint as s


def test_the_index_spec_is_hybrid_triggered_with_managed_qwen3_embeddings():
    spec = s.index_spec("g")
    assert spec["name"] == "g.search.passages_index"
    assert spec["endpoint_name"] == "tender-radar-search"
    assert spec["primary_key"] == "passage_id"
    assert (spec["index_type"], spec["index_subtype"]) == ("DELTA_SYNC", "HYBRID")
    sync = spec["delta_sync_index_spec"]
    assert sync["source_table"] == "g.search.passages"
    assert sync["pipeline_type"] == "TRIGGERED"
    assert sync["embedding_source_columns"] == [
        {
            "name": "text_to_embed",
            "embedding_model_endpoint_name": "databricks-qwen3-embedding-0-6b",
        }
    ]
    # Every column is synced (DR-21): no columns_to_sync.
    assert "columns_to_sync" not in sync


def test_wait_returns_on_true_and_raises_on_a_failure(monkeypatch):
    monkeypatch.setattr(s, "POLL_SECONDS", 0)
    answers = iter([False, False, True])
    assert s.wait("x", lambda: next(answers)) >= 0
    with pytest.raises(RuntimeError, match="FAILED"):
        s.wait("x", lambda: "FAILED")
    with pytest.raises(TimeoutError):
        s.wait("x", lambda: False, seconds=0)


class FakeNotFound(Exception):
    pass


class FakeWorkspace:
    """The REST calls up and down make, against an endpoint and index that come and go."""

    def __init__(self, endpoint=False, index=False):
        self.endpoint, self.index, self.calls = endpoint, index, []
        self.api_client = self

    def do(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET":
            if path.startswith(s.ENDPOINTS) and self.endpoint:
                return {"endpoint_status": {"state": "ONLINE"}}
            if path.startswith(s.INDEXES) and self.index:
                return {"status": {"ready": True, "detailed_state": "ONLINE_NO_PENDING_UPDATE"}}
            raise FakeNotFound(path)
        if method == "POST" and path == s.ENDPOINTS:
            self.endpoint = True
        elif method == "POST" and path == s.INDEXES:
            self.index = True
        elif method == "DELETE":
            if path.startswith(s.INDEXES):
                self.index = False
            else:
                self.endpoint = False
        return {}


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(s, "not_found", lambda: FakeNotFound)
    monkeypatch.setattr(s, "POLL_SECONDS", 0)


def test_up_creates_the_endpoint_then_the_index_with_plain_json(fake):
    w = FakeWorkspace()
    s.up(w, "g")
    posts = [(path, body) for method, path, body in w.calls if method == "POST"]
    assert posts == [
        (s.ENDPOINTS, {"name": "tender-radar-search", "endpoint_type": "STANDARD"}),
        (s.INDEXES, s.index_spec("g")),
    ]
    # Every body is plain JSON, not an SDK type (the enum failure of 8 December 2026).
    import json

    json.dumps(posts)


def test_up_syncs_an_index_that_exists(fake):
    w = FakeWorkspace(endpoint=True, index=True)
    s.up(w, "g")
    assert [c[:2] for c in w.calls if c[0] == "POST"] == [
        ("POST", f"{s.INDEXES}/g.search.passages_index/sync")
    ]


def test_down_deletes_the_index_before_the_endpoint_and_tolerates_none(fake):
    w = FakeWorkspace(endpoint=True, index=True)
    s.down(w, "g")
    assert [c[1] for c in w.calls if c[0] == "DELETE"] == [
        f"{s.INDEXES}/g.search.passages_index",
        f"{s.ENDPOINTS}/tender-radar-search",
    ]
    w = FakeWorkspace()
    s.down(w, "g")
    assert not [c for c in w.calls if c[0] == "DELETE"]


class FakeJobs:
    def __init__(self, active):
        self.active = active

    def list(self, name):
        return [type("Job", (), {"job_id": 7})()] if name == s.EVAL_JOB else []

    def list_runs(self, job_id, active_only):
        assert active_only and job_id == 7
        return [object()] if self.active else []


@pytest.mark.parametrize("active", [True, False])
def test_the_nightly_guard_keeps_the_index_while_an_evaluation_runs(fake, active):
    w = FakeWorkspace(endpoint=True, index=True)
    w.jobs = FakeJobs(active)
    s.main(["down", "--gold-catalog", "g", "--unless-evaluating", "yes"], w)
    assert bool([c for c in w.calls if c[0] == "DELETE"]) is not active
