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


def test_uploads_in_swz_folders_are_picked_up_once():
    listed = {("777986-2026", "swz/ZP_59_26_SWZ.pdf")}
    paths = [
        "900001-2026/swz/SWZ.pdf",
        "900001-2026/swz/Załącznik nr 1.docx",
        "900001-2026/swz/notes.txt",
        "900001-2026/SWZ.pdf",
        "900001-2026/swz/deeper/SWZ.pdf",
        "not-a-number/swz/SWZ.pdf",
        "777986-2026/swz/ZP_59_26_SWZ.pdf",
    ]
    sizes = {"900001-2026/swz/SWZ.pdf": 1234}
    assert documents.uploaded_files(paths, listed, sizes) == [
        ("900001-2026", "swz/SWZ.pdf", "swz", 1234, None, True),
        ("900001-2026", "swz/Załącznik nr 1.docx", "swz", 0, None, True),
    ]


def test_uploads_without_a_checksum_are_parsed_after_the_list():
    files = [("1-2026", "SWZ.pdf", "swz", 10, "a" * 64, True)]
    files += documents.uploaded_files(["2-2026/swz/SWZ.pdf"], set())
    assert documents.pick_parses(files, {}, 10) == [
        ("1-2026", "SWZ.pdf", "swz", "a" * 64),
        ("2-2026", "swz/SWZ.pdf", "swz", None),
    ]


def test_notice_text_orders_sections_and_leaves_out_change_history():
    rows = [
        ("LOT-0002", "guarantee", 6, "Lot LOT-0002: tender guarantee", "Wadium 2 000 PLN"),
        ("LOT-0001", "award_criteria", 5, "Lot LOT-0001: award criteria", "Cena 60%"),
        (None, "change", 2, "Change", "Zmiana terminu"),
        (None, "notice_note", 1, "Additional information", "Warunki udziału"),
        ("LOT-0001", "lot", 3, "Lot LOT-0001", "Opis"),
        (None, "notice", 0, "Description", "ZP 59/26"),
        ("LOT-0001", "guarantee", 6, None, "  "),
    ]
    text = documents.notice_text(rows)
    assert text.split("\n\n") == [
        "## Description\nZP 59/26",
        "## Additional information\nWarunki udziału",
        "## Lot LOT-0001\nOpis",
        "## Lot LOT-0001: award criteria\nCena 60%",
        "## Lot LOT-0002: tender guarantee\nWadium 2 000 PLN",
    ]
    assert documents.notice_text([]) == ""


def test_notices_are_picked_once_in_order_within_the_cap():
    state = {"2-2026": (True, 0), "3-2026": (False, 3)}
    candidates = ["1-2026", "2-2026", "3-2026", "4-2026", "1-2026", "5-2026"]
    assert documents.pick_notices(candidates, state, 10) == ["1-2026", "4-2026", "5-2026"]
    assert documents.pick_notices(candidates, state, 2) == ["1-2026", "4-2026"]
    assert documents.pick_notices(candidates, state, 0) == []


def test_notice_statements_fill_every_column_and_name_their_values():
    select = documents.EXTRACT_NOTICE.split("SELECT", 1)[1]
    assert documents.EXTRACT_NOTICE.count("ai_extract(") == 1
    assert len(top_level_items(select)) == columns(documents.NOTICE_LOG) == 8
    values = documents.EXTRACT_NOTICE_FAILED.split("VALUES (", 1)[1].rsplit(")", 1)[0]
    assert len(top_level_items(values)) == 8
    params = {"publication_number", "content", "run_id"} | set(
        ["version", "schema", "instructions", "ai_version", "citations", "confidence", "mode"]
    )
    assert documents.markers(documents.EXTRACT_NOTICE) <= params
    assert documents.markers(documents.EXTRACT_NOTICE_FAILED) <= params | {"error"}
    state = documents.NOTICE_STATE.format(silver="s", good=documents.GOOD_EXTRACTION)
    assert documents.markers(state) == {"version"}


def test_chunk_statements_call_ai_prep_search_once_and_fill_every_column():
    assert documents.CHUNK.count("ai_prep_search(") == 1
    select = documents.CHUNK.split("SELECT", 1)[1].split("\nFROM ", 1)[0]
    assert len(top_level_items(select)) == columns(documents.CHUNK_LOG) == 8
    values = documents.CHUNK_FAILED.split("VALUES (", 1)[1].rsplit(")", 1)[0]
    assert len(top_level_items(values)) == 8
    params = {"publication_number", "file", "parse_id", "prep_version", "run_id"}
    assert documents.markers(documents.CHUNK) <= params
    assert documents.markers(documents.CHUNK_FAILED) <= params | {"error"}
    state = documents.CHUNK_STATE.format(silver="s", good=documents.GOOD_CHUNKS)
    assert documents.markers(state) == {"prep_version"}
    # The version is pinned (DR-16), never left to the service's default.
    assert documents.PREP_VERSION == "1.0"
    assert "map('version', :prep_version)" in documents.CHUNK


def test_chunks_follow_the_latest_good_parse_and_skip_done_and_failed_ones():
    parses = [("2-2026", "SWZ.pdf", "p2"), ("1-2026", "SWZ.pdf", "p1"), ("3-2026", "a.pdf", "p3")]
    state = {"p1": (True, 0), "p3": (False, 3)}
    assert documents.pick_chunks(parses, state, 10) == [("2-2026", "SWZ.pdf", "p2")]
    assert documents.pick_chunks(parses, {}, 2) == [
        ("1-2026", "SWZ.pdf", "p1"),
        ("2-2026", "SWZ.pdf", "p2"),
    ]
    assert documents.pick_chunks(parses, {}, 0) == []
