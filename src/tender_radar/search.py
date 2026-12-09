"""How a search over the passages becomes an answer per tender (DR-22, D33).

Search finds tenders, and a tender often has several passages that match a question, so a top
5 of passages may hold only two tenders (2.4d). The search tool therefore asks the index for
FETCH passages, keeps the best passage of each tender in the index's order, and returns the
first `num_results` of those. The search gate scores the same rule (eval/search/run.py), so
it measures what the tool returns. With tender IDs given, the tool wants passages of those
tenders, not one each, and does not use this rule.
"""

from __future__ import annotations

FETCH = 50


def best_per_tender(rows: list[dict], limit: int) -> list[dict]:
    """The first passage of each tender, in the order given, at most `limit` of them."""
    out: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        if row["tender_id"] in seen:
            continue
        seen.add(row["tender_id"])
        out.append(row)
        if len(out) == limit:
            break
    return out
