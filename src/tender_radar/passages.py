"""Passages for the AI Search index (build plan 2.3 and 2.4; DR-16, DR-21, DR-77).

The index (resources/search.yml) syncs from gold search.passages, which the documents job's
passages task replaces after each run (src/jobs/passages.py). A passage is a piece of text the
search tool returns (`text`) and the same text with its context in front, which is embedded
and keyword-matched (`text_to_embed`):

- Notice passages: the text sections of a tender's latest contract notice (gold
  tender_sections), those of the whole notice first, then each lot's, in the order the notice
  gives them, packed into passages of at most MAX_CHARS characters. A longer section is split at
  paragraph, then sentence, then word ends, and each piece keeps its heading. The exclusion
  grounds are left out: they restate the law (articles 108 and 109 of the Pzp) in nearly every
  notice, so they would put every tender in the results of a question that uses legal words.
- Document passages: the chunks ai_prep_search made of a parsed procurement document, as
  returned (its chunk_to_retrieve and its context-enriched chunk_to_embed). A chunk over
  MAX_DOCUMENT_CHARS, such as a table kept whole, is split like a long section, and each piece
  is embedded with the chunk's context lines.

The context in front of every passage names the tender, its buyer and, for a lot, the lot, so
a passage of payment terms still says whose tender it is.
"""

from __future__ import annotations

import hashlib
import json
import re
from itertools import groupby

MAX_CHARS = 2500
MAX_DOCUMENT_CHARS = 5000
LEFT_OUT = ("exclusion_grounds",)
CONTENT_MARK = "Content:"

COLUMNS = (
    ("passage_id", "STRING"),
    ("tender_id", "STRING"),
    ("source", "STRING"),
    ("lot_id", "STRING"),
    ("sections", "STRING"),
    ("file", "STRING"),
    ("first_page", "INT"),
    ("last_page", "INT"),
    ("notice_title", "STRING"),
    ("buyer_name", "STRING"),
    ("main_cpv", "STRING"),
    ("cpv_division", "STRING"),
    ("cpv_group", "STRING"),
    ("cpv_class", "STRING"),
    ("cpv_category", "STRING"),
    ("deadline", "TIMESTAMP"),
    ("publication_date", "DATE"),
    ("text", "STRING"),
    ("text_to_embed", "STRING"),
    ("chars", "INT"),
    ("passage_version", "STRING"),
)
SCHEMA = ", ".join(f"{name} {kind}" for name, kind in COLUMNS)


def version() -> str:
    """The rules that build passages, as a short hash: a passage built under other rules is
    replaced, and so embedded again."""
    rules = {
        "max_chars": MAX_CHARS,
        "max_document_chars": MAX_DOCUMENT_CHARS,
        "left_out": LEFT_OUT,
        "context": context("N", "T", "B", "L", "LT", None)
        + context("N", "T", "B", None, None, "F"),
    }
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:12]


def split_text(text: str, limit: int) -> list[str]:
    """Pieces of at most `limit` characters, cut at paragraph ends where possible, then at
    sentence ends, then at spaces, and only as a last resort inside a word."""
    text = text.strip()
    if len(text) <= limit:
        return [text] if text else []
    for pattern in (r"\n\s*\n", r"\n", r"(?<=[.;:!?])\s+", r"\s+"):
        parts = [p for p in re.split(pattern, text) if p.strip()]
        if len(parts) > 1:
            break
    else:
        return [text[i : i + limit] for i in range(0, len(text), limit)]
    out: list[str] = []
    current = ""
    for part in parts:
        for piece in split_text(part, limit) if len(part) > limit else [part.strip()]:
            joined = f"{current}\n{piece}" if current else piece
            if len(joined) <= limit:
                current = joined
            else:
                out.append(current)
                current = piece
    if current:
        out.append(current)
    return out


def context(number, title, buyer, lot_id, lot_title, file) -> str:
    """The lines in front of a passage's text when it is embedded."""
    lines = [f"Tender {number}: {title or ''}".rstrip(), f"Buyer: {buyer or ''}".rstrip()]
    if lot_id:
        lines.append(f"Lot {lot_id}: {lot_title or ''}".rstrip())
    if file:
        lines.append(f"Document: {file}")
    return "\n".join(lines) + "\n\n"


def cpv_columns(main_cpv: str | None) -> dict:
    code = re.sub(r"\D", "", main_cpv or "")[:8]
    return {
        "main_cpv": main_cpv,
        "cpv_division": code[:2] or None,
        "cpv_group": code[:3] if len(code) >= 3 else None,
        "cpv_class": code[:4] if len(code) >= 4 else None,
        "cpv_category": code[:5] if len(code) >= 5 else None,
    }


def passage(row: dict, **values) -> dict:
    """A passage with every column, the tender's columns taken from `row`."""
    out = {name: None for name, _ in COLUMNS}
    out |= {
        "tender_id": row["tender_id"],
        "notice_title": row.get("notice_title"),
        "buyer_name": row.get("buyer_name"),
        "deadline": row.get("deadline"),
        "publication_date": row.get("publication_date"),
        "passage_version": version(),
    }
    out |= cpv_columns(row.get("main_cpv"))
    out |= values
    out["chars"] = len(out["text"])
    return out


def notice_passages(rows: list[dict]) -> list[dict]:
    """The passages of one tender's notice text.

    `rows` are its sections in gold tender_sections with the tender's columns: tender_id,
    lot_id, section, position, title, text, notice_title, buyer_name, lot_title, main_cpv
    (the lot's, or the first lot's for a section of the whole notice), deadline and
    publication_date."""
    out: list[dict] = []
    usable = [r for r in rows if r["section"] not in LEFT_OUT and (r.get("text") or "").strip()]

    def lot_key(r):
        return (r["lot_id"] is not None, r["lot_id"] or "")

    for (_, _), group in groupby(
        sorted(usable, key=lambda r: (*lot_key(r), r["position"] or 0)), lot_key
    ):
        group = list(group)
        first = group[0]
        blocks: list[tuple[str, str]] = []
        for r in group:
            heading = f"## {r['title'] or r['section']}"
            for piece in split_text(r["text"], MAX_CHARS - len(heading) - 1):
                blocks.append((r["section"], f"{heading}\n{piece}"))
        packed: list[list[tuple[str, str]]] = []
        for block in blocks:
            if packed and len("\n\n".join(b for _, b in packed[-1] + [block])) <= MAX_CHARS:
                packed[-1].append(block)
            else:
                packed.append([block])
        lead = context(
            first["tender_id"],
            first.get("notice_title"),
            first.get("buyer_name"),
            first["lot_id"],
            first.get("lot_title"),
            None,
        )
        for n, passage_blocks in enumerate(packed):
            text = "\n\n".join(b for _, b in passage_blocks)
            sections = list(dict.fromkeys(s for s, _ in passage_blocks))
            out.append(
                passage(
                    first,
                    passage_id=f"notice|{first['tender_id']}|{first['lot_id'] or '-'}|{n}",
                    source="notice",
                    lot_id=first["lot_id"],
                    sections=",".join(sections),
                    text=text,
                    text_to_embed=lead + text,
                )
            )
    return out


def section_header(chunk_to_embed: str | None) -> str | None:
    """The section heading ai_prep_search wrote into a chunk's context, if any."""
    m = re.search(r"Section Header:[ \t]*([^\n]*)", chunk_to_embed or "")
    return (m.group(1).strip() or None) if m else None


def document_passages(rows: list[dict]) -> list[dict]:
    """The passages of the chunks of one procurement document.

    `rows` are its chunks with the tender's columns: tender_id, folder (the publication number
    the document was downloaded under), file, chunk_position, chunk_to_retrieve, chunk_to_embed,
    first_page and last_page (1-based), notice_title, buyer_name, main_cpv, deadline and
    publication_date."""
    out: list[dict] = []
    for r in sorted(rows, key=lambda r: r["chunk_position"]):
        retrieve = (r.get("chunk_to_retrieve") or "").strip()
        embed = r.get("chunk_to_embed") or retrieve
        if not retrieve:
            continue
        lead = context(
            r["tender_id"], r.get("notice_title"), r.get("buyer_name"), None, None, r["file"]
        )
        if len(retrieve) <= MAX_DOCUMENT_CHARS:
            pieces = [(retrieve, embed)]
        else:
            head = (
                embed.split(CONTENT_MARK, 1)[0] + CONTENT_MARK + "\n"
                if CONTENT_MARK in embed
                else ""
            )
            pieces = [(p, head + p) for p in split_text(retrieve, MAX_CHARS)]
        for n, (text, to_embed) in enumerate(pieces):
            out.append(
                passage(
                    r,
                    passage_id=f"document|{r['folder']}|{r['file']}|{r['chunk_position']}|{n}",
                    source="document",
                    sections=section_header(r.get("chunk_to_embed")),
                    file=r["file"],
                    first_page=r.get("first_page"),
                    last_page=r.get("last_page"),
                    text=text,
                    text_to_embed=lead + to_embed,
                )
            )
    return out
