"""Variant B, the classic RAG chain: one hybrid search, the top passages into the prompt, one
answer.

The pre-inference retrieval baseline that extract-first set aside as the main path and kept for
comparison (DR-02, DR-85). For each question: one HYBRID query on the AI Search index with the
question as its text (no filters, no rewriting, no reranker, which this workspace refuses:
2.4d), the K best passages as they rank, and one chat completion that answers from the company
profile and those passages. No tools, no second search, no SQL: what the passages hold is all
the model sees, which is what separates B from the agent (C), which narrows with tools and reads
just in time.

The model is a parameter: B answers with the model the agent answers with, so that B and C
differ in how they retrieve, not in the model. Until the agent's model is chosen (part 5), that
is Qwen 3.5 122B, which the fit scorer uses and which is not the judge (DR-83). The index exists
only while search is up (tender-radar-search-up).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

INDEX = "tender_radar_gold.search.passages_index"
MODEL = "system.ai.qwen35-122b-a10b"
# Passages of one tender often rank together (2.4d), so a classic chain that took the agent's
# default page of 5 might see two tenders; 10 passages of about 2,000 characters each fit in
# one prompt.
K = 10
COLUMNS = [
    "passage_id",
    "tender_id",
    "notice_title",
    "buyer_name",
    "source",
    "file",
    "first_page",
    "last_page",
    "lot_id",
    "sections",
    "text",
]

SYSTEM = """You answer the bid team of Radarek Software, a Polish IT company, about public \
tenders of Polish buyers published on TED. Today is {today}.

Answer only from the passages below, which a search found for this question. Each passage \
comes from a tender notice or a procurement document (SWZ) and starts with its tender's TED \
number.
- Name the TED number of every tender you mention, and cite the passages you rely on: the TED \
number, and for a document its file and pages.
- If the passages do not hold the answer, say so and say what they do hold. Never invent \
tenders, numbers or requirements, and do not count, add up or rank tenders beyond what the \
passages show.
- Give no personal contact details and do not predict winners.
- Answer in the language of the question.

Company profile:
{profile}

Passages:
{passages}"""


def _post(url: str, token: str, body: dict) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    for attempt in range(4):
        req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise RuntimeError(f"HTTP {e.code}: {e.read().decode()[:300]}") from None
            time.sleep(15 * 2**attempt)
    raise AssertionError("unreachable")


def search(host: str, token: str, question: str, k: int = K) -> list[dict]:
    """The k best passages for the question as it is asked, in the index's order."""
    body = {
        "query_text": question,
        "query_type": "HYBRID",
        "columns": COLUMNS,
        "num_results": k,
    }
    raw = _post(f"{host}/api/2.0/vector-search/indexes/{INDEX}/query", token, body)
    names = [c["name"] for c in raw.get("manifest", {}).get("columns", [])]
    rows = raw.get("result", {}).get("data_array") or []
    return [dict(zip(names, row, strict=True)) for row in rows]


def _where(p: dict) -> str:
    """Where a passage comes from, as the answer should cite it."""
    if p.get("source") == "document":
        first, last = p.get("first_page"), p.get("last_page")
        pages = f"page {first}" if first == last or not last else f"pages {first} to {last}"
        return f"SWZ {p.get('file') or ''}, {pages}"
    lot = f"lot {p['lot_id']}, " if p.get("lot_id") else ""
    return f"notice, {lot}{p.get('sections') or 'text'}"


def prompt(profile: str, passages: list[dict], today: str) -> str:
    blocks = [
        f'[{n}] TED {p["tender_id"]}, "{p.get("notice_title") or ""}", '
        f"{p.get('buyer_name') or 'buyer not given'}, {_where(p)}\n"
        f"{p.get('text') or ''}"
        for n, p in enumerate(passages, 1)
    ]
    return SYSTEM.format(
        today=today, profile=profile.strip(), passages="\n\n".join(blocks) or "(none)"
    )


def _text(message: dict) -> str:
    content = message.get("content") or ""
    if isinstance(content, list):  # Qwen sends its reasoning summary as a content part
        content = " ".join(p.get("text", "") for p in content if p.get("type") == "text")
    return content.strip()


def ask(host: str, token: str, question: str, profile: str, today: str, model: str = MODEL) -> dict:
    """One search and one answer, in the shape genie_agent.ask returns, with the passages the
    model saw (`retrieved`) and the tokens it used."""
    start = time.monotonic()
    out: dict = {"status": "COMPLETED", "error": None, "text": [], "queries": [], "retrieved": []}
    try:
        passages = search(host, token, question)
        out["retrieved"] = [
            {k: p.get(k) for k in COLUMNS if k != "text"} | {"score": p.get("score")}
            for p in passages
        ]
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": prompt(profile, passages, today)},
                {"role": "user", "content": question},
            ],
            "temperature": 0,
            "max_tokens": 4000,
        }
        res = _post(f"{host}/ai-gateway/mlflow/v1/chat/completions", token, body)
        out["text"].append(_text(res["choices"][0]["message"]))
        out["usage"] = res.get("usage")
    except (RuntimeError, urllib.error.URLError, KeyError, IndexError) as e:
        out["status"], out["error"] = "FAILED", f"{type(e).__name__}: {str(e)[:300]}"
    out["seconds"] = round(time.monotonic() - start, 1)
    return out
