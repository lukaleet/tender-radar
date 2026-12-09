"""Variant A in Agent mode: the curated Genie Agent asked through its streaming responses API.

Agent mode is the only mode in which the Genie Agent runs its MCP connection, system.ai.dbsql,
through which it searches the documents (tender_radar_gold.genie.search_documents, while search
is up). The API is POST /api/2.0/genie/agents/{agent_id}/responses with one user message; it
answers with a server-sent event stream that ends in response.completed, response.failed or
response.incomplete, the last when a tool call waits for approval (0.17c, 0.17e; "Agent mode:
Create a response", docs.databricks.com/en/genie-agents/api, read 9 December 2026).

A pending approval is answered with a new POST on the same conversation, one
elicitation_response per pending elicitation. The evaluation runs as the owner, a workspace
admin, so it approves each call once (scope once), and only a call to system.ai.dbsql whose SQL
is one read statement (SELECT or WITH); anything else is declined. Approving for the session
would let every later statement of the conversation run unchecked as the owner (DR-86).

The answer the scorers read is Genie's final message with each query result below it, as in
Chat mode (genie_agent.render); Agent mode gives a result as a Markdown table under its title.
Its messages cite each result with a link into the workspace, which names the host, the
workspace and the Genie Agent: the link is cut to its number before an answer is stored, as it
tells a reader or a judge nothing and would carry those IDs wherever answers go.
The MCP connection's output is not returned by the API, so a document search shows only in what
Genie writes. A turn that ends any other way, asks for a sign-in, still waits after MAX_TURNS
approvals or takes over TIMEOUT seconds counts as unanswered. Like Chat mode, it runs with the
grants of the user who asks, and a service principal's request runs without the MCP connection.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

SQL_SERVER = "system.ai.dbsql"  # the one MCP connection the runner may approve
MAX_TURNS = 8  # approval rounds in one question before it counts as unanswered
TIMEOUT = 900  # seconds a question may take over all its rounds
_READ = re.compile(r"^\s*(?:SELECT|WITH)\b", re.I)
_WRITE = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|MERGE|CREATE|DROP|ALTER|GRANT|REVOKE|TRUNCATE|COPY|OPTIMIZE|"
    r"VACUUM|REFRESH|CALL)\b",
    re.I,
)


# A citation in a message, \[[1](https://<host>/genie/rooms/...)\]: kept as [1].
_CITATION = re.compile(r"\\?\[\[(\d+)\]\(https?://[^)\s]*\)\\?\]")
_LINK = re.compile(r"https?://[^)\s]*/genie/rooms/[^)\s]*")


def uncite(text: str) -> str:
    """The text with its citations cut to their numbers and any other Genie link removed."""
    return _LINK.sub("", _CITATION.sub(r"[\1]", text))


class StreamError(RuntimeError):
    """The API refused a request."""


def events(lines):
    """(event, data) pairs from the lines of a server-sent event stream."""
    name, data = None, []
    for raw in lines:
        line = raw.decode() if isinstance(raw, bytes) else raw
        line = line.rstrip("\r\n")
        if not line:
            if data:
                yield name, json.loads("\n".join(data))
            name, data = None, []
        elif line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].strip())
    if data:
        yield name, json.loads("\n".join(data))


def _post(w, url: str, body: dict, tries: int = 4):
    """POST one request and yield its events; a refused or overloaded call is tried again."""
    for attempt in range(tries):
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            **w.config.authenticate(),
        }
        req = urllib.request.Request(url, json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                yield from events(r)
            return
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code not in (409, 429, 500, 502, 503, 504) or attempt == tries - 1:
                raise StreamError(f"HTTP {e.code}: {detail}") from None
            time.sleep(20 * 2**attempt)


def turn(stream) -> dict:
    """One request's stream as its final items (by id, in order) and how it ended."""
    items: dict[str, dict] = {}
    end: dict = {"status": None, "error": None, "conversation_id": None}
    for name, data in stream:
        kind = data.get("type") or name
        if kind in (
            "response.output_item.added",
            "response.output_item.updated",
            "response.output_item.done",
        ):
            item = data.get("item") or {}
            items[item.get("id") or f"_{len(items)}"] = item
        elif kind in (
            "response.created",
            "response.completed",
            "response.incomplete",
            "response.failed",
        ):
            resp = data.get("response") or {}
            end["conversation_id"] = resp.get("conversation_id") or end["conversation_id"]
            if kind != "response.created":
                end["status"] = resp.get("status") or kind.split(".")[1]
                err = resp.get("error")
                if err:
                    end["error"] = (
                        (err.get("message") or json.dumps(err))[:300]
                        if isinstance(err, dict)
                        else str(err)[:300]
                    )
                for item in resp.get("output") or []:
                    items[item.get("id") or f"_{len(items)}"] = item
    end["items"] = list(items.values())
    return end


def statement(arguments: str | dict | None) -> str | None:
    """The SQL an MCP call carries: the string argument that is a statement, if any."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return arguments
    for v in (arguments or {}).values():
        if isinstance(v, str) and re.match(
            r"^\s*(?:SELECT|WITH|INSERT|UPDATE|DELETE|MERGE|"
            r"CREATE|DROP|ALTER|GRANT|REVOKE|TRUNCATE|CALL|"
            r"SET|USE|SHOW|DESCRIBE|EXPLAIN)\b",
            v,
            re.I,
        ):
            return v
    return None


def decide(elicitation: dict) -> dict:
    """The answer to one pending tool approval: accept once a single read statement on the SQL
    connection (SELECT or WITH, no second statement, no write keyword even inside a WITH),
    decline anything else."""
    sql = statement(elicitation.get("arguments")) or ""
    ok = (
        elicitation.get("server_label") == SQL_SERVER
        and bool(_READ.match(sql))
        and ";" not in sql.strip().rstrip(";")
        and not _WRITE.search(sql)
    )
    answer = {"type": "elicitation_response", "elicitation_id": elicitation["id"]}
    return answer | ({"action": "accept", "scope": "once"} if ok else {"action": "decline"})


def _text(item: dict) -> str:
    content = item.get("content") or item.get("output") or []
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        return content.get("text") or json.dumps(content)
    return "".join(c.get("text", "") for c in content if isinstance(c, dict))


def collect(items: list[dict]) -> tuple[list[str], list[dict]]:
    """Genie's messages, and its queries with their results: execute_sql calls paired with
    their outputs by call_id, and MCP calls, whose output the API does not return."""
    text, queries, by_call = [], [], {}
    for item in items:
        kind = item.get("type")
        if kind == "message":
            t = uncite(_text(item)).strip()
            if t:
                text.append(t)
        elif kind == "function_call":
            try:
                sql = json.loads(item.get("arguments") or "{}").get("sql") or ""
            except json.JSONDecodeError:
                sql = item.get("arguments") or ""
            q = {"sql": sql, "description": "", "columns": [], "rows": [], "markdown": ""}
            by_call[item.get("call_id")] = q
            queries.append(q)
        elif kind == "function_call_output":
            q = by_call.get(item.get("call_id")) or by_call.get(
                (item.get("id") or "").removesuffix("_output")
            )
            if q is not None:
                q["markdown"] = _text(item).strip()
        elif kind == "mcp_call":
            queries.append(
                {
                    "sql": statement(item.get("arguments")) or "",
                    "description": "",
                    "columns": [],
                    "rows": [],
                    "markdown": "",
                    "server": item.get("server_label"),
                    "tool": item.get("name"),
                    "status": item.get("status"),
                }
            )
    return text, queries


def ask(w, space: str, question: str, timeout: float = TIMEOUT) -> dict:
    """Ask one question in a new conversation, answering tool approvals as `decide` does, and
    return it in the shape genie_agent.ask gives, with the approvals made."""
    start = time.monotonic()
    url = f"{w.config.host.rstrip('/')}/api/2.0/genie/agents/{space}/responses"
    body: dict = {
        "input": [
            {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": question}],
            }
        ]
    }
    items: list[dict] = []
    approvals: list[dict] = []
    out: dict = {"status": "FAILED", "error": None}
    try:
        for _ in range(MAX_TURNS + 1):
            end = turn(_post(w, url, body))
            items += end["items"]
            out["status"] = (end["status"] or "failed").upper()
            out["error"] = end["error"]
            if out["status"] != "INCOMPLETE":
                break
            pending = [i for i in end["items"] if i.get("type") == "elicitation"]
            if not pending or any(
                p.get("elicitation_type") != "tool_call_approval" for p in pending
            ):
                out["error"] = "waits for a sign-in or an answer the runner does not give"
                break
            if time.monotonic() - start > timeout:
                out["status"], out["error"] = "TIMEOUT", "TIMEOUT"
                break
            answers = [decide(p) for p in pending]
            approvals += [
                {"server": p.get("server_label"), "tool": p.get("name"), "action": a["action"]}
                for p, a in zip(pending, answers, strict=True)
            ]
            body = {"conversation_id": end["conversation_id"], "input": answers}
        else:
            out["status"], out["error"] = "INCOMPLETE", f"still waiting after {MAX_TURNS} approvals"
    except (StreamError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        out["status"], out["error"] = "FAILED", f"{type(e).__name__}: {str(e)[:300]}"
    final = {}
    for item in items:  # the last version of each item, in the order first seen
        final[item.get("id") or id(item)] = item
    out["text"], out["queries"] = collect(list(final.values()))
    out["approvals"] = approvals
    out["seconds"] = round(time.monotonic() - start, 1)
    return out
