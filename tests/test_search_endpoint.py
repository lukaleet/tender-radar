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
