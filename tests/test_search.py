"""The search answer per tender (src/tender_radar/search.py, DR-22)."""

from tender_radar import search


def test_best_per_tender_keeps_the_first_passage_of_each_tender_in_order():
    rows = [{"tender_id": t, "passage_id": f"{t}-{n}"} for n, t in enumerate("AABACBD")]
    assert [r["passage_id"] for r in search.best_per_tender(rows, 3)] == ["A-0", "B-2", "C-4"]
    assert [r["tender_id"] for r in search.best_per_tender(rows, 10)] == ["A", "B", "C", "D"]
    assert search.best_per_tender([], 5) == []


def test_the_tool_fetches_more_passages_than_it_returns():
    assert search.FETCH >= 20
