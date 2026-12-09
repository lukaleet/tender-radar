"""Variants B and D as the evaluation asks them (build plan 3.4, DR-85), with no service called."""

import json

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


# --- Variant A in Agent mode ---------------------------------------------------------------------

from eval.variants import genie_agent_mode as am  # noqa: E402


class FakeW:
    class config:  # noqa: N801
        host = HOST + "/"

        @staticmethod
        def authenticate():
            return {"Authorization": "Bearer t"}


def _done(item):
    return ("response.output_item.done", {"type": "response.output_item.done", "item": item})


def _end(status, error=None):
    kind = {
        "completed": "response.completed",
        "incomplete": "response.incomplete",
        "failed": "response.failed",
    }[status]
    resp = {"status": status, "conversation_id": "conv1", "output": []}
    if error:
        resp["error"] = {"message": error}
    return (kind, {"type": kind, "response": resp})


SQL_CALL = {
    "type": "function_call",
    "id": "fc1",
    "call_id": "c1",
    "name": "execute_sql",
    "arguments": json.dumps({"sql": "SELECT 1 FROM tender_radar_gold.tenders.mv_tenders"}),
}
SQL_OUT = {
    "type": "function_call_output",
    "id": "c1_output",
    "call_id": "c1",
    "output": "Count\n| n |\n| --- |\n| 2 |",
}
MESSAGE = {
    "type": "message",
    "id": "m1",
    "content": [{"type": "output_text", "text": "Dwa przetargi."}],
}


def _approval(sql, server="system.ai.dbsql", eid="ga_el_1"):
    call = {
        "type": "mcp_call",
        "id": "ga_mc_1",
        "server_label": server,
        "name": "execute_sql",
        "arguments": json.dumps({"query": sql}),
        "approval_request_id": eid,
        "status": "in_progress",
    }
    ask = {
        "type": "elicitation",
        "id": eid,
        "elicitation_type": "tool_call_approval",
        "server_label": server,
        "name": "execute_sql",
        "arguments": json.dumps({"query": sql}),
    }
    return [_done(call), _done(ask), _end("incomplete")]


def _script(monkeypatch, turns):
    sent = []

    def post(w, url, body, tries=4):
        sent.append((url.removeprefix(HOST), body))
        return iter(turns.pop(0))

    monkeypatch.setattr(am, "_post", post)
    return sent


def test_agent_mode_reads_the_messages_and_each_query_with_its_result(monkeypatch):
    sent = _script(
        monkeypatch, [[_done(SQL_CALL), _done(SQL_OUT), _done(MESSAGE), _end("completed")]]
    )
    out = am.ask(FakeW, "sp1", "Ile?")
    assert out["status"] == "COMPLETED" and out["error"] is None
    assert out["text"] == ["Dwa przetargi."] and out["approvals"] == []
    assert sent[0][0] == "/api/2.0/genie/agents/sp1/responses"
    assert sent[0][1]["input"][0]["content"][0] == {"type": "input_text", "text": "Ile?"}
    assert genie_agent.tables_read(out) == ["tender_radar_gold.tenders.mv_tenders"]
    assert genie_agent.render(out) == "Dwa przetargi.\n\nCount\n| n |\n| --- |\n| 2 |"


def test_agent_mode_approves_one_read_statement_once_and_continues(monkeypatch):
    sql = "SELECT * FROM tender_radar_gold.genie.search_documents('wadium', '1-2026')"
    sent = _script(monkeypatch, [_approval(sql), [_done(MESSAGE), _end("completed")]])
    out = am.ask(FakeW, "sp1", "Jakie wadium?")
    assert out["status"] == "COMPLETED"
    assert sent[1][1] == {
        "conversation_id": "conv1",
        "input": [
            {
                "type": "elicitation_response",
                "elicitation_id": "ga_el_1",
                "action": "accept",
                "scope": "once",
            }
        ],
    }
    assert out["approvals"] == [
        {"server": "system.ai.dbsql", "tool": "execute_sql", "action": "accept"}
    ]
    assert genie_agent.tables_read(out) == ["tender_radar_gold.genie.search_documents"]
    assert "execute_sql" not in genie_agent.render(out)  # a tool call is not the answer


@pytest.mark.parametrize(
    "sql,server",
    [
        ("DROP TABLE tender_radar_gold.tenders.tender_lots", "system.ai.dbsql"),
        ("SELECT 1; DELETE FROM t", "system.ai.dbsql"),
        ("WITH x AS (SELECT 1) INSERT INTO t SELECT * FROM x", "system.ai.dbsql"),
        ("SELECT 1", "system.ai.google_drive"),
    ],
)
def test_agent_mode_declines_anything_but_a_read_on_the_sql_connection(sql, server):
    item = {"id": "e", "server_label": server, "arguments": json.dumps({"query": sql})}
    assert am.decide(item) == {
        "type": "elicitation_response",
        "elicitation_id": "e",
        "action": "decline",
    }


def test_agent_mode_a_sign_in_or_a_failure_is_unanswered(monkeypatch):
    signin = {"type": "elicitation", "id": "ga_el_2", "elicitation_type": "oauth_login"}
    sent = _script(monkeypatch, [[_done(signin), _end("incomplete")]])
    out = am.ask(FakeW, "sp1", "q")
    assert out["status"] == "INCOMPLETE" and len(sent) == 1
    _script(monkeypatch, [[_end("failed", "warehouse stopped")]])
    out = am.ask(FakeW, "sp1", "q")
    assert out["status"] == "FAILED" and out["error"] == "warehouse stopped"


def test_agent_mode_stops_after_too_many_approvals(monkeypatch):
    sent = _script(monkeypatch, [_approval("SELECT 1") for _ in range(am.MAX_TURNS + 1)])
    out = am.ask(FakeW, "sp1", "q")
    assert out["status"] == "INCOMPLETE" and len(sent) == am.MAX_TURNS + 1


def test_agent_mode_reads_a_server_sent_event_stream():
    raw = [
        b"event: response.created\n",
        b'data: {"type": "response.created", "response": {}}\n',
        b"\n",
        b"event: response.completed\n",
        b'data: {"a": 1}\n',
        b"\n",
    ]
    got = list(am.events(raw))
    assert got == [
        ("response.created", {"type": "response.created", "response": {}}),
        ("response.completed", {"a": 1}),
    ]


def test_a_markdown_result_keeps_at_most_max_rows():
    table = "\n".join(["Title", "| n |", "| --- |"] + [f"| {i} |" for i in range(60)])
    out = genie_agent.render(
        {"text": [], "queries": [{"description": "", "markdown": table, "columns": [], "rows": []}]}
    )
    assert out.count("\n| ") == genie_agent.MAX_ROWS + 2  # the header, its rule and 50 rows
    assert out.endswith("| 49 |\n(10 more rows)")


def test_agent_mode_cuts_citation_links_to_their_numbers():
    from eval.variants import genie_agent_mode as m

    link = "https://example.cloud.databricks.com/genie/rooms/01abc/chats/02def?o=1&gra_focus=x"
    text = f"No tenders. \\[[1]({link})\\] See [2]({link}) and {link}."
    got = m.uncite(text)
    assert "genie/rooms" not in got and "example" not in got
    assert got.startswith("No tenders. [1] See [2]")
    items = [{"type": "message", "id": "m", "content": [{"type": "output_text", "text": text}]}]
    assert "genie/rooms" not in m.collect(items)[0][0]
