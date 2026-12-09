"""The passages task of the documents job (src/jobs/passages.py, DR-77)."""

import datetime as dt
import math
import re

from jobs import documents
from jobs import passages as job
from tender_radar import passages


def test_the_table_has_every_passage_column_and_change_data_feed():
    ddl = job.PASSAGES_TABLE.format(gold="g")
    names = re.findall(r"^  ([a-z_]+) [A-Z]+", ddl, re.M)
    assert names == [name for name, _ in passages.COLUMNS]
    assert "delta.enableChangeDataFeed = true" in ddl
    # Every comment is one SQL literal: an apostrophe in one is doubled.
    for line in ddl.splitlines()[1:-3]:
        literal = line.split(" COMMENT ", 1)[1].rstrip(",")
        assert literal.startswith("'") and literal.endswith("'")
        assert "'" not in literal[1:-1].replace("''", "")


def test_the_merge_replaces_a_passage_only_when_a_column_changed():
    sql = job.merge_sql("g")
    for name, _ in passages.COLUMNS:
        assert (f"t.{name} <=> s.{name}" in sql) == (name != "passage_id")
    assert "WHEN NOT MATCHED BY SOURCE THEN DELETE" in sql


def test_the_task_reads_good_rows_as_the_documents_job_writes_them():
    assert job.GOOD_PARSE == documents.GOOD_PARSE
    assert job.GOOD_CHUNKS == documents.GOOD_CHUNKS
    assert job.PREP_VERSION == documents.PREP_VERSION


def test_every_statement_formats_with_the_values_main_gives():
    values = {
        "gold": "g",
        "silver": "s",
        "open_filter": "TRUE",
        "good_chunks": job.GOOD_CHUNKS,
        "good_parse": job.GOOD_PARSE,
        "prep_version": job.PREP_VERSION,
        "left_out": "'exclusion_grounds'",
    }
    for sql in (job.SCOPE, job.NOTICE_ROWS, job.DOCUMENT_ROWS, job.SUMMARY):
        assert "{" not in sql.format(**values)
    assert documents.markers(job.DOCUMENT_ROWS.format(**values)) == set()


def test_missing_values_from_pandas_become_none():
    assert job.plain(None) is None
    assert job.plain(math.nan) is None
    assert job.plain(3) == 3 and job.plain("x") == "x"
    assert job.plain(dt.date(2026, 12, 7)) == dt.date(2026, 12, 7)
