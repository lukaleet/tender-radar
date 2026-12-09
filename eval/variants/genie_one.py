"""Variant D, Genie One over the ontology, asked through the Genie One MCP service.

Genie One answers across the whole workspace from Genie Ontology (the certified metric views, the
Domain and the glossary Page of part 7), with no curated Genie Agent. The evaluation asks it
through the Genie One MCP server, the Unity Gateway MCP service system.ai.genie_one_mcp, which
an outside assistant such as Claude or ChatGPT would call too; the Beta endpoint
/api/2.0/mcp/genie was retired on 30 November 2026 (DR-85).

The protocol is MCP over streamable HTTP, JSON-RPC posts with the caller's token, so no MCP
library is needed. A turn is asynchronous: genie_ask starts it, genie_poll_response waits about
3 seconds on the server and returns its state until it is completed, incomplete or failed, and
genie_get_query_result gives the rows of each query Genie ran. The answer the scorers read is
Genie's final answer with each result table below it, as for variant A (genie_agent.render).

A turn that waits for an approval (pending_approval) is not approved: the service has no tool
for it, so the row counts as unanswered. Genie One runs with the caller's grants: here the
owner's profile. Links into the workspace are taken out of the text, so no host is stored.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

PATH = "/ai-gateway/mcp-services/system.ai.genie_one_mcp"
PROTOCOL = "2025-06-18"
MAX_ROWS = 50  # rows fetched per query: genie_agent.render shows at most this many
TIMEOUT = 600  # seconds a turn may take before the row counts as unanswered

_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")


class ToolError(RuntimeError):
    """The service answered a tool call with an error."""


def parse(raw: str) -> dict:
    """A JSON-RPC message from a JSON body or a server-sent event stream."""
    if raw.lstrip().startswith(("event:", "data:")):
        raw = "\n".join(line[5:] for line in raw.splitlines() if line.startswith("data:"))
    return json.loads(raw) if raw.strip() else {}


def unlink(text: str, host: str) -> str:
    """Markdown links into the workspace become their label; other links stay."""
    host = host.rstrip("/")
    return _LINK.sub(lambda m: m.group(1) if m.group(2).startswith(host) else m.group(0), text)


class Client:
    """One MCP session with the Genie One service, as the profile's user."""

    def __init__(self, w):
        self._w = w
        self.host = w.config.host.rstrip("/")
        self._url = f"{self.host}{PATH}?o={w.get_workspace_id()}"
        self._session: str | None = None
        self._next = 0

    def _post(self, body: dict) -> dict:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **self._w.config.authenticate(),
        }
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        for attempt in range(4):
            req = urllib.request.Request(self._url, json.dumps(body).encode(), headers)
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    raw = r.read().decode()
                    self._session = r.headers.get("Mcp-Session-Id") or self._session
                return parse(raw)
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504) or attempt == 3:
                    raise ToolError(f"HTTP {e.code}") from None
                time.sleep(20 * 2**attempt)
        raise AssertionError("unreachable")

    def _request(self, method: str, params: dict) -> dict:
        self._next += 1
        msg = self._post({"jsonrpc": "2.0", "id": self._next, "method": method, "params": params})
        if "error" in msg:
            raise ToolError(f"{method}: {msg['error'].get('message', msg['error'])}")
        return msg.get("result", {})

    def open(self) -> Client:
        self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "tender-radar-eval", "version": "1"},
            },
        )
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def call(self, tool: str, arguments: dict) -> dict:
        """A tool's structured result; its text when the service reports an error."""
        res = self._request("tools/call", {"name": tool, "arguments": arguments})
        if res.get("isError"):
            text = " ".join(c.get("text", "") for c in res.get("content", []))
            raise ToolError(f"{tool}: {unlink(text, self.host)[:500]}")
        return res.get("structuredContent") or {}


def ask(client, question: str, timeout: float = TIMEOUT) -> dict:
    """Ask one question in a new conversation and collect the text, SQL and result rows, in
    the shape genie_agent.ask returns."""
    start = time.monotonic()
    out: dict = {"status": None, "error": None, "text": [], "queries": []}
    try:
        state = client.call("genie_ask", {"question": question})
        ids = {"conversation_id": state["conversation_id"], "response_id": state["response_id"]}
        while state.get("status", "in_progress") == "in_progress":
            if time.monotonic() - start > timeout:
                state = {**state, "status": "timeout"}
                break
            state = client.call("genie_poll_response", ids)
        out["status"] = str(state.get("status") or "unknown").upper()
        if state.get("final_answer"):
            out["text"].append(unlink(state["final_answer"], client.host))
        for item in state.get("query_items") or []:
            res = client.call(
                "genie_get_query_result", {**ids, "item_id": item["item_id"], "limit": MAX_ROWS}
            )
            out["queries"].append(
                {
                    "sql": item.get("sql") or "",
                    "description": "",
                    "columns": [c["name"] for c in res.get("columns") or []],
                    "rows": res.get("rows") or [],
                    "total": res.get("total_row_count"),
                }
            )
        if out["status"] != "COMPLETED":
            out["error"] = out["status"]
    except ToolError as e:
        out["status"], out["error"] = "FAILED", str(e)
    out["seconds"] = round(time.monotonic() - start, 1)
    return out
