"""The documents job's choices and statements (src/jobs/documents.py, DR-69), without Spark."""

import re
from pathlib import Path

from jobs import documents
from tender_radar import reference


def test_the_first_runs_work_through_the_35_swz_files_ten_at_a_time():
    files = reference.document_files()
    state: dict = {}
    seen = []
    for _ in range(4):
        picked = documents.pick_parses(files, state, 10)
        seen += picked
        for number, file, _role, _sha in picked:
            state[(number, file)] = (True, 0)
    assert [len(seen[i : i + 10]) for i in range(0, 40, 10)] == [10, 10, 10, 5]
    assert len({s[0] for s in seen}) == 35
    assert all(role == "swz" for _n, _f, role, _s in seen)
    assert documents.pick_parses(files, state, 10) == []


def test_failed_parses_are_tried_three_times():
    files = [("1-2026", "SWZ.pdf", "swz", 10, "a" * 64, True)]
    assert documents.pick_parses(files, {("1-2026", "SWZ.pdf"): (False, 2)}, 10)
    assert not documents.pick_parses(files, {("1-2026", "SWZ.pdf"): (False, 3)}, 10)


def test_only_uploaded_swz_files_are_parsed():
    files = [
        ("1-2026", "OPZ.pdf", "opz", 10, "a" * 64, True),
        ("2-2026", "SWZ.pdf", "swz", 10, "b" * 64, False),
        ("3-2026", "SWZ.pdf", "swz", 10, "c" * 64, True),
    ]
    assert documents.pick_parses(files, {}, 10) == [("3-2026", "SWZ.pdf", "swz", "c" * 64)]


def test_extractions_skip_good_and_failed_ones():
    parses = [("2-2026", "b.pdf", "p2"), ("1-2026", "a.pdf", "p1"), ("3-2026", "c.pdf", "p3")]
    state = {("2-2026", "b.pdf"): (True, 0), ("3-2026", "c.pdf"): (False, 3)}
    assert documents.pick_extractions(parses, state, 10) == [("1-2026", "a.pdf", "p1")]
    assert len(documents.pick_extractions(parses, {}, 2)) == 2


def test_volume_paths_are_compared_decoded_and_in_nfc():
    raw = "dbfs:/Volumes/b/docs/landing/1-2026/SWZ%20%5B71%5D.pdf"
    assert documents.volume_path(raw) == "/Volumes/b/docs/landing/1-2026/SWZ [71].pdf"
    decomposed = "dbfs:/Volumes/b/docs/landing/1-2026/Za\u0142a\u0328cznik.pdf"
    assert (
        documents.volume_path(decomposed)
        == "/Volumes/b/docs/landing/1-2026/Za\u0142\u0105cznik.pdf"
    )


def top_level_items(select: str) -> list[str]:
    items, depth, current = [], 0, ""
    for ch in select:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            items.append(current)
            current = ""
        else:
            current += ch
    return items + [current]


def columns(create: str) -> int:
    return len(re.findall(r"^  [a-z_0-9]+ [A-Z]+", create, re.M))


def test_each_statement_calls_its_model_once_and_fills_every_column():
    assert documents.PARSE.count("ai_parse_document(") == 1
    assert documents.EXTRACT.count("ai_extract(") == 1
    parse_select = documents.PARSE.split("SELECT", 1)[1].split("\nFROM (", 1)[0]
    extract_select = documents.EXTRACT.split("SELECT", 1)[1].split("\nFROM ", 1)[0]
    assert len(top_level_items(parse_select)) == columns(documents.PARSE_LOG) == 12
    assert len(top_level_items(extract_select)) == columns(documents.EXTRACTION_LOG) == 8
    parse_values = documents.PARSE_FAILED.split("VALUES (", 1)[1].rsplit(")", 1)[0]
    extract_values = documents.EXTRACT_FAILED.split("VALUES (", 1)[1].rsplit(")", 1)[0]
    assert len(top_level_items(parse_values)) == 12
    assert len(top_level_items(extract_values)) == 8


def test_every_marker_gets_a_value_and_column_paths_are_not_markers():
    good = documents.GOOD_EXTRACTION
    assert documents.markers(documents.EXTRACTION_STATE.format(silver="s", good=good)) == {
        "version"
    }
    assert (
        documents.markers(documents.PARSE_STATE.format(silver="s", good=documents.GOOD_PARSE))
        == set()
    )
    parse = {"publication_number", "file", "role", "path", "parse_options", "run_id"}
    extract = {"publication_number", "file", "parse_id", "version", "run_id"}
    options = {"schema", "instructions", "ai_version", "citations", "confidence", "mode"}
    assert documents.markers(documents.PARSE) <= parse | {"parse_version"}
    assert documents.markers(documents.PARSE_FAILED) <= parse | {"error"}
    assert documents.markers(documents.EXTRACT) <= extract | options
    assert documents.markers(documents.EXTRACT_FAILED) <= extract | {"error"}


def test_run_passes_only_the_named_parameters():
    class Spark:
        def sql(self, sql, args):
            self.args = args

    spark = Spark()
    documents.run(spark, "SELECT :a, x:b::string", {"a": 1, "b": 2, "c": 3})
    assert spark.args == {"a": 1}
    try:
        documents.run(spark, "SELECT :a, :d", {"a": 1})
    except KeyError as e:
        assert "d" in str(e)
    else:
        raise AssertionError("a missing value was not caught")


def test_the_cap_holds_for_the_day_across_runs_and_retries():
    # 6 December 2026: a retry after SystemExit(0) took 10 more files in the same run (2.2b).
    assert documents.budget(10, 0) == 10
    assert documents.budget(10, 4) == 6
    assert documents.budget(10, 20) == 0
    files = reference.document_files()
    assert documents.pick_parses(files, {}, documents.budget(10, 20)) == []


def test_the_script_does_not_end_with_sys_exit():
    source = Path(documents.__file__).read_text()
    assert "sys.exit" not in source.split("def main", 1)[1].replace("without sys.exit", "")
