"""The Genie Agent's definition (src/semantics/genie, build plan 3.3, DR-84)."""

import json
import pathlib
import re

import pytest

from semantics.genie import build_space

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPACE = json.loads(build_space.OUT.read_text(encoding="utf-8"))
SETS = [ROOT / "eval/datasets/eval_set.jsonl", ROOT / "eval/datasets/tuning_set.jsonl"]
_HEX = re.compile(r"^[0-9a-f]{32}$")
_TED = re.compile(r"\b\d{5,7}-20\d\d\b")


def _rows():
    for path in SETS:
        for line in path.read_text(encoding="utf-8").splitlines():
            yield json.loads(line)


def _text(entry) -> str:
    return "".join(entry) if isinstance(entry, list) else entry


def _columns(sql_file: pathlib.Path) -> set[str]:
    """Column names declared before the line that closes the column list."""
    head = re.split(r"^\)", sql_file.read_text(encoding="utf-8"), maxsplit=1, flags=re.M)[0]
    return set(re.findall(r"^  ([a-z_]+) ", head, re.M))


def test_the_file_is_what_the_builder_writes():
    assert build_space.OUT.read_text(encoding="utf-8") == build_space.render()


def test_ids_are_hex_and_unique_across_instructions_and_questions():
    ins = SPACE["instructions"]
    ids = [e["id"] for key in ("text_instructions", "example_question_sqls") for e in ins[key]]
    ids += [e["id"] for e in ins["sql_functions"] + ins["join_specs"]]
    ids += [q["id"] for q in SPACE["config"]["sample_questions"]]
    assert all(_HEX.match(i) for i in ids)
    assert len(ids) == len(set(ids))


def test_every_list_is_sorted_as_the_api_requires():
    tables = SPACE["data_sources"]["tables"]
    assert [t["identifier"] for t in tables] == sorted(t["identifier"] for t in tables)
    for t in tables:
        names = [c["column_name"] for c in t["column_configs"]]
        assert names == sorted(names)
    for key in ("example_question_sqls", "join_specs"):
        ids = [e["id"] for e in SPACE["instructions"][key]]
        assert ids == sorted(ids)
    functions = [(f["id"], f["identifier"]) for f in SPACE["instructions"]["sql_functions"]]
    assert functions == sorted(functions)
    samples = [q["id"] for q in SPACE["config"]["sample_questions"]]
    assert samples == sorted(samples)


def test_one_short_text_instruction_and_no_benchmarks():
    texts = SPACE["instructions"]["text_instructions"]
    assert len(texts) == 1
    assert len(_text(texts[0]["content"])) < 2000
    assert "benchmarks" not in SPACE


def test_no_dashes_in_what_genie_reads():
    assert not re.search("[\u2013\u2014]", build_space.render())


def test_nothing_of_either_set_is_in_the_agent():
    """Neither the evaluation set nor the tuning set may leak into what Genie reads."""
    text = build_space.render()
    questions = {r["question"].strip().lower() for r in _rows()}
    named = {t for r in _rows() for t in _TED.findall(json.dumps(r, ensure_ascii=False))}
    leaked = set(_TED.findall(text)) & named
    assert not leaked, f"tenders of the sets in the Genie Agent: {leaked}"
    asked = [_text(q["question"]) for q in SPACE["config"]["sample_questions"]]
    asked += [_text(e["question"]) for e in SPACE["instructions"]["example_question_sqls"]]
    assert not {q.strip().lower() for q in asked} & questions


def test_the_sql_functions_exist_and_take_no_date_parameter():
    """Genie refuses a SQL function with a DATE parameter (INVALID_CERTIFIED_ANSWER_FUNCTION_
    EXCEPTION), only when a question arrives, so the whole Genie Agent fails then (3.3a)."""
    for f in SPACE["instructions"]["sql_functions"]:
        name = f["identifier"].split(".")[-1]
        sql = (ROOT / f"src/sql/agent_tools/{name}.sql").read_text(encoding="utf-8")
        head = sql.split("RETURNS TABLE", 1)[0]
        assert f"FUNCTION {f['identifier']}" in head
        assert not re.search(r"^  [a-z_]+ DATE\b", head, re.M), f"{name} has a DATE parameter"


@pytest.mark.parametrize(
    "identifier,source",
    [
        (build_space.LOTS, ROOT / "src/pipeline/gold/tender_lots.sql"),
        (build_space.REQS, ROOT / "src/jobs/requirements.sql"),
    ],
)
def test_column_configs_name_real_columns(identifier, source):
    table = next(t for t in SPACE["data_sources"]["tables"] if t["identifier"] == identifier)
    names = {c["column_name"] for c in table["column_configs"]}
    assert names <= _columns(source)


def test_metric_view_column_configs_name_dimensions():
    for name in ("mv_tenders", "mv_awards"):
        yaml = (ROOT / f"src/semantics/{name}.sql").read_text(encoding="utf-8")
        dims = set(re.findall(r"^  - name: (.+)$", yaml, re.M))
        table = next(t for t in SPACE["data_sources"]["tables"] if t["identifier"].endswith(name))
        assert {c["column_name"] for c in table["column_configs"]} <= dims


def test_document_search_guidance_names_columns_the_function_returns():
    (mcp,) = SPACE["data_sources"]["mcp_connections"]
    assert mcp["connection_name"] == "system.ai.dbsql"
    sql = (ROOT / "src/sql/genie/search_documents.sql").read_text(encoding="utf-8")
    returns = set(re.findall(r"^  ([a-z_]+) [A-Z]+", sql.split("RETURNS TABLE", 1)[1], re.M))
    selected = re.search(r"SELECT (.+?) FROM", mcp["guidance"]).group(1)
    assert {c.strip() for c in selected.split(",")} <= returns
    assert build_space.SEARCH in mcp["guidance"]


def test_example_sql_uses_measure_for_metric_views_and_names_gold_only():
    for e in SPACE["instructions"]["example_question_sqls"]:
        sql = _text(e["sql"])
        assert "SELECT *" not in sql
        if ".mv_" in sql:
            assert "MEASURE(" in sql
        for obj in re.findall(r"\b(tender_radar_\w+)\.\w+\.\w+", sql):
            assert obj == "tender_radar_gold"
