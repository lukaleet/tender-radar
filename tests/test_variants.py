"""Variants B and D as the evaluation asks them (build plan 3.4, DR-85), with no service called."""

import pytest

from eval.variants import genie_agent, genie_one, rag

HOST = "https://workspace.example"


class FakeClient:
    """Answers the Genie One tools from a script, and records the calls."""

    host = HOST

    def __init__(self, polls, results=None, fail=None):
        self.polls = list(polls)
        self.results = results or {}
        self.fail = fail
        self.calls = []

    def call(self, tool, arguments):
        self.calls.append((tool, arguments))
        if tool == self.fail:
            raise genie_one.ToolError(f"{tool}: refused")
        if tool == "genie_ask":
            return {"conversation_id": "c1", "response_id": "r1", "status": "in_progress"}
        if tool == "genie_poll_response":
            return self.polls.pop(0)
        return self.results[arguments["item_id"]]


def test_d_polls_until_the_turn_ends_and_reads_each_query():
    done = {
        "status": "completed",
        "final_answer": f"Two tenders. [Explore in Databricks]({HOST}/genie/x) [TED](https://ted.europa.eu/n)",
        "query_items": [
            {"item_id": "q1", "sql": "SELECT a FROM tender_radar_gold.tenders.mv_tenders"}
        ],
    }
    result = {"columns": [{"name": "a"}], "rows": [["1"], ["2"]], "total_row_count": 70}
    client = FakeClient([{"status": "in_progress"}, done], {"q1": result})
    out = genie_one.ask(client, "How many?")
    assert out["status"] == "COMPLETED" and out["error"] is None
    assert out["text"] == ["Two tenders. Explore in Databricks [TED](https://ted.europa.eu/n)"]
    assert [c[0] for c in client.calls] == [
        "genie_ask",
        "genie_poll_response",
        "genie_poll_response",
        "genie_get_query_result",
    ]
    assert client.calls[-1][1] == {
        "conversation_id": "c1",
        "response_id": "r1",
        "item_id": "q1",
        "limit": genie_one.MAX_ROWS,
    }
    assert genie_agent.tables_read(out) == ["tender_radar_gold.tenders.mv_tenders"]
    assert genie_agent.render(out).endswith(f"({70 - genie_agent.MAX_ROWS} more rows)")


@pytest.mark.parametrize("status", ["failed", "incomplete", "pending_approval"])
def test_d_a_turn_that_does_not_complete_is_unanswered(status):
    out = genie_one.ask(FakeClient([{"status": status}]), "q")
    assert out["status"] == status.upper() and out["error"] == status.upper()


def test_d_a_turn_past_the_timeout_is_unanswered():
    out = genie_one.ask(FakeClient([{"status": "in_progress"}] * 3), "q", timeout=-1)
    assert out["status"] == "TIMEOUT"


def test_d_a_refused_call_is_a_failed_row():
    out = genie_one.ask(FakeClient([], fail="genie_ask"), "q")
    assert out["status"] == "FAILED" and "refused" in out["error"]


def test_d_reads_a_server_sent_event():
    raw = 'event: message\ndata: {"jsonrpc": "2.0", "id": 1, "result": {"a": 1}}\n\n'
    assert genie_one.parse(raw) == {"jsonrpc": "2.0", "id": 1, "result": {"a": 1}}
    assert genie_one.parse("") == {}


PASSAGES = [
    {
        "tender_id": "1-2026",
        "notice_title": "System ERP",
        "buyer_name": "Gmina A",
        "source": "document",
        "file": "SWZ.pdf",
        "first_page": 3,
        "last_page": 4,
        "text": "Wadium 10 000 zł.",
        "score": 0.9,
    },
    {
        "tender_id": "2-2026",
        "notice_title": "Licencje",
        "buyer_name": None,
        "source": "notice",
        "lot_id": "LOT-0001",
        "sections": "lot,award_criteria",
        "text": "Cena 60%.",
        "score": 0.5,
    },
]


def test_b_each_passage_names_its_tender_buyer_and_place():
    text = rag.prompt("Radarek Software", PASSAGES, "2026-12-09")
    assert 'TED 1-2026, "System ERP", Gmina A, SWZ SWZ.pdf, pages 3 to 4\nWadium 10 000 zł.' in text
    assert (
        'TED 2-2026, "Licencje", buyer not given, notice, lot LOT-0001, lot,award_criteria' in text
    )
    assert "Today is 2026-12-09." in text and "Company profile:\nRadarek Software" in text
    assert "(none)" in rag.prompt("p", [], "2026-12-09")


def test_b_one_search_then_one_answer(monkeypatch):
    sent = []

    def post(url, token, body):
        sent.append((url.removeprefix(HOST), body))
        if "vector-search" in url:
            names = [*rag.COLUMNS, "score"]
            rows = [[p.get(c) for c in names] for p in PASSAGES]
            return {
                "manifest": {"columns": [{"name": n} for n in names]},
                "result": {"data_array": rows},
            }
        return {
            "choices": [{"message": {"content": "Wadium: 10 000 zł (1-2026)."}}],
            "usage": {"total_tokens": 9},
        }

    monkeypatch.setattr(rag, "_post", post)
    out = rag.ask(HOST, "t", "Jakie wadium?", "profile", "2026-12-09")
    assert out["status"] == "COMPLETED" and out["text"] == ["Wadium: 10 000 zł (1-2026)."]
    (search_url, search), (chat_url, chat) = sent
    assert search_url == f"/api/2.0/vector-search/indexes/{rag.INDEX}/query"
    assert search["query_text"] == "Jakie wadium?" and search["query_type"] == "HYBRID"
    assert search["num_results"] == rag.K and "filters_json" not in search
    assert chat_url == "/ai-gateway/mlflow/v1/chat/completions"
    assert chat["model"] == rag.MODEL and chat["temperature"] == 0
    assert "Wadium 10 000 zł." in chat["messages"][0]["content"]
    assert [p["tender_id"] for p in out["retrieved"]] == ["1-2026", "2-2026"]
    assert "text" not in out["retrieved"][0] and out["usage"] == {"total_tokens": 9}


def test_b_a_failed_search_is_a_failed_row(monkeypatch):
    def post(url, token, body):
        raise RuntimeError("HTTP 404: index does not exist")

    monkeypatch.setattr(rag, "_post", post)
    out = rag.ask(HOST, "t", "q", "p", "2026-12-09")
    assert out["status"] == "FAILED" and "404" in out["error"] and out["text"] == []
