"""Variant A, the curated Genie Agent, asked through the Conversation API in Chat mode.

Chat mode is what the Genie Agent's users get by default and what the code agent will call as
its analytics tool. A Genie answer is its text and the result of the SQL it ran, which the user
sees as a table under the text, so the answer the scorers read is the text with the result
table below it, at most MAX_ROWS rows. Agent mode, the only mode that runs the system.ai.dbsql
MCP tool for document search, is a separate streaming API with tool approvals, asked by
genie_agent_mode.py; its answers are rendered here too, as it gives each result as Markdown.

Genie runs every question with the grants of the user who asks: here the profile's user, the
owner. It never runs MCP tools for a service principal.
"""

from __future__ import annotations

import re
import time
from datetime import timedelta

TITLE = "Tender Radar"
MAX_ROWS = 50
MAX_CELL = 400

_TABLE = re.compile(r"\b(tender_radar_\w+\.\w+\.\w+)\b")


def space_id(w, title: str = TITLE) -> str:
    """The ID of the Genie Agent with this title, looked up so it stays out of the repo."""
    token = None
    while True:
        page = w.genie.list_spaces(page_token=token)
        for space in page.spaces or []:
            if space.title == title:
                return space.space_id
        token = page.next_page_token
        if not token:
            raise LookupError(f"no Genie Agent titled {title}")


def _throttled(e: Exception) -> bool:
    text = str(e)
    return any(s in text for s in ("429", "RESOURCE_EXHAUSTED", "REQUEST_LIMIT_EXCEEDED"))


def ask(w, space: str, question: str, retries: int = 4) -> dict:
    """Ask one question in a new conversation and collect the text, SQL and result rows."""
    from databricks.sdk.errors import OperationFailed

    start = time.monotonic()
    for attempt in range(retries):
        try:
            waiter = w.genie.start_conversation(space, question)
            break
        except Exception as e:
            if attempt == retries - 1 or not _throttled(e):
                raise
            time.sleep(20 * 2**attempt)
    conversation_id = waiter.response.conversation_id
    message_id = waiter.response.message_id
    try:
        msg = waiter.result(timeout=timedelta(minutes=10))
    except OperationFailed:  # a failed message: read it for Genie's error
        msg = w.genie.get_message(space, conversation_id, message_id)
    error = None
    if msg.error:
        error = f"{msg.error.type.value if msg.error.type else ''} {msg.error.error or ''}".strip()
    out: dict = {
        "status": msg.status.value if msg.status else None,
        "error": error,
        "text": [],
        "queries": [],
    }
    for a in msg.attachments or []:
        if a.text and a.text.content:
            out["text"].append(a.text.content)
        if a.query:
            q = {"sql": a.query.query or "", "description": a.query.description or ""}
            q["columns"], q["rows"] = [], []
            res = w.genie.get_message_attachment_query_result(
                space, conversation_id, message_id, a.attachment_id
            )
            st = res.statement_response
            if st and st.manifest and st.manifest.schema:
                q["columns"] = [c.name for c in st.manifest.schema.columns or []]
            if st and st.result:
                q["rows"] = st.result.data_array or []
            out["queries"].append(q)
    out["seconds"] = round(time.monotonic() - start, 1)
    return out


def tables_read(result: dict) -> list[str]:
    """The gold objects the answer's SQL named: tables, metric views and functions."""
    sql = " ".join(q["sql"].replace("`", "") for q in result["queries"])
    return sorted(set(_TABLE.findall(sql)))


def _cell(v) -> str:
    text = "" if v is None else str(v).replace("|", "/").replace("\n", " ")
    return text if len(text) <= MAX_CELL else text[: MAX_CELL - 3] + "..."


def _markdown(text: str) -> str:
    """A result Agent mode gives as Markdown, with at most MAX_ROWS rows of its table."""
    lines, rows, kept = text.splitlines(), 0, []
    for line in lines:
        if line.lstrip().startswith("|"):
            rows += 1
            if rows > MAX_ROWS + 2:  # the header and its rule, then the rows
                continue
        kept.append(line)
    if rows > MAX_ROWS + 2:
        kept.append(f"({rows - MAX_ROWS - 2} more rows)")
    return "\n".join(kept)


def render(result: dict) -> str:
    """The answer as the user reads it: Genie's text, then each result as a table."""
    parts = list(result["text"])
    for q in result["queries"]:
        if q["description"]:
            parts.append(q["description"])
        if q.get("markdown"):
            parts.append(_markdown(q["markdown"]))
            continue
        if not q["columns"]:
            continue
        lines = ["| " + " | ".join(q["columns"]) + " |", "|" + " --- |" * len(q["columns"])]
        lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in q["rows"][:MAX_ROWS]]
        # Variant D fetches at most MAX_ROWS rows and gets the result's size as its total.
        total = max(len(q["rows"]), q.get("total") or 0)
        if total > MAX_ROWS:
            lines.append(f"({total - MAX_ROWS} more rows)")
        parts.append("\n".join(lines))
    if not parts and result.get("error"):
        parts.append(f"(Genie gave no answer: {result['error']})")
    return "\n\n".join(parts)
