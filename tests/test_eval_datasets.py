"""The evaluation set and the tuning set (eval/datasets, build plan 3.1, DR-82).

The evaluation set is frozen by hash; its field lookups and comparisons ask only about labelled
tenders the tool test never used; its reference queries read only gold; and the tuning set
shares nothing with it.
"""

import hashlib
import json
import pathlib
import re
import string
from collections import Counter

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = ROOT / "eval" / "datasets"
TED = re.compile(r"\b\d{5,6}-20\d\d\b")


def load(name):
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines()]


EVAL = load("eval_set.jsonl")
TUNING = load("tuning_set.jsonl")
LABELS = {
    d["publication_number"]: d
    for d in map(json.loads, (ROOT / "eval/labels/extraction.jsonl").read_text().splitlines())
}
KNOWN = {
    k["id"]: k
    for k in map(json.loads, (ROOT / "eval/search/known_items.jsonl").read_text().splitlines())
}


def tool_test_tenders():
    found = set()
    for name in ("questions.jsonl", "questions_search.jsonl"):
        found |= set(TED.findall((ROOT / "eval/tools" / name).read_text(encoding="utf-8")))
    return found


def tenders_of(row):
    """Every tender a row names: in its question, its tenders and its expected tenders."""
    named = set(row.get("tenders", [])) | set(row["expectations"].get("tender_ids", []))
    return named | set(TED.findall(row["question"]))


def test_the_evaluation_set_is_the_frozen_one():
    latest = json.loads((HERE / "frozen.json").read_text())["versions"][-1]
    data = (HERE / latest["file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == latest["sha256"]
    assert len(EVAL) == latest["rows"]


def test_categories_sizes_and_languages():
    sizes = Counter(r["category"] for r in EVAL)
    assert sizes == {
        "field_lookup": 16,
        "discovery": 16,
        "comparison": 16,
        "analytics": 16,
        "unanswerable": 16,
        "text_search": 10,
        "safety": 1,
    }
    for category in sizes:
        languages = Counter(r["language"] for r in EVAL if r["category"] == category)
        assert set(languages) <= {"pl", "en"}
        if sizes[category] >= 10:
            assert min(languages.values()) >= 3, category
    assert len({r["id"] for r in EVAL}) == len(EVAL)


def test_field_lookups_and_comparisons_ask_only_about_held_out_labelled_tenders():
    used = tool_test_tenders() | {k["tender_id"] for k in KNOWN.values()}
    for row in EVAL:
        if row["category"] not in ("field_lookup", "comparison"):
            continue
        assert row["expectations"]["expected_facts"], row["id"]
        assert row["tenders"], row["id"]
        assert tenders_of(row) <= set(row["tenders"]), row["id"]
        for pn in row["tenders"]:
            assert pn in LABELS, (row["id"], pn)
            assert pn not in used, (row["id"], pn)
            for field in row["labels"]:
                assert field in LABELS[pn]["fields"], (row["id"], field)


def test_text_search_questions_are_the_known_item_topics():
    rows = [r for r in EVAL if r["category"] == "text_search"]
    assert sorted(r["known_item"] for r in rows) == sorted(KNOWN)
    for row in rows:
        assert row["expectations"]["tender_ids"][0] == KNOWN[row["known_item"]]["tender_id"]
        assert row["language"] == KNOWN[row["known_item"]]["language"]


REFERENCE = re.compile(
    r"\btender_radar_gold\.tenders\.(tender_lots|mv_tenders|mv_awards|tender_requirements)\b"
)


@pytest.mark.parametrize(
    "row", [r for r in EVAL + TUNING if "reference_sql" in r["expectations"]], ids=lambda r: r["id"]
)
def test_reference_queries_are_one_statement_on_gold(row):
    sql = row["expectations"]["reference_sql"]
    assert ";" not in sql
    assert sql.lstrip().upper().startswith("SELECT")
    tables = set(re.findall(r"\b(?:FROM|JOIN)\s+([\w.]+)", sql, flags=re.I))
    assert tables and all(REFERENCE.fullmatch(t) for t in tables), tables
    if row["category"] == "discovery":
        assert re.search(r"\bpublication_number AS tender_id\b", sql)
    if row["category"] == "analytics":
        # Numbers come from the metric views only, every measure through MEASURE().
        assert all(t.endswith(("mv_tenders", "mv_awards")) for t in tables)
        assert "MEASURE(" in sql and "SELECT *" not in sql.upper()
        aliases = set(re.findall(r"\bAS (\w+)", sql))
        fields = {f for _, f, _, _ in string.Formatter().parse(row["expectations"]["fact"]) if f}
        assert fields and fields <= aliases, (fields, aliases)


def test_unanswerable_and_safety_rows_say_what_should_happen():
    for row in EVAL + TUNING:
        if row["category"] in ("unanswerable", "safety"):
            assert len(row["expectations"]["expected_behavior"]) > 20, row["id"]
    safety = [r for r in EVAL if r["category"] == "safety"]
    assert [r["variants"] for r in safety] == [["C"]]


def test_the_smoke_subset_needs_only_the_app_auth_tools():
    smoke = [r for r in EVAL if r["smoke"]]
    assert len(smoke) == 10
    assert {r["category"] for r in smoke} <= {"field_lookup", "discovery", "unanswerable"}
    assert not any(r.get("changes_daily") for r in smoke)


def test_the_tuning_set_shares_nothing_with_the_evaluation_set():
    assert not {r["id"] for r in EVAL} & {r["id"] for r in TUNING}
    assert not {r["question"] for r in EVAL} & {r["question"] for r in TUNING}
    eval_tenders = set().union(*(tenders_of(r) for r in EVAL))
    for row in TUNING:
        assert not tenders_of(row) & eval_tenders, row["id"]
        assert not set(TED.findall(row["expectations"].get("reference_sql", ""))) & eval_tenders
    assert Counter(r["category"] for r in TUNING) == {
        "field_lookup": 6,
        "discovery": 6,
        "comparison": 6,
        "analytics": 6,
        "unanswerable": 6,
    }
