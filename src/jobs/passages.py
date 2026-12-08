"""Build gold search.passages, the AI Search index's source, and sync the index (build plan 2.3
and 2.4; DR-16, DR-21, DR-77).

The passages task of the documents job runs this after the documents task, whatever that
task's outcome, as the principal that owns the index (resources/documents_job.yml):

1. The tenders in scope. With scope target, the open tenders with a lot in CPV division 72 or
   48, the ones fit scoring and the notice extractions take; with scope open, every open
   tender. Both add every tender whose documents were chunked, open or not, found through the
   TED number its folder was named by or an earlier version of its notice (2.7c).
2. Their passages (tender_radar.passages): notice passages from gold tender_sections, and
   document passages from the latest good chunking of each file's latest good parse in silver
   documents.chunk_log. They are built on the workers, one group per tender or file.
3. A MERGE into gold search.passages: new passages inserted, changed ones replaced, and those no
   longer in scope deleted (a tender that closed, or a notice a change notice replaced). A
   passage that has not changed is not written, so the index does not embed it again.
4. A sync of the index, a TRIGGERED Delta Sync index, if it exists. Search runs on demand
   (DR-21): the job tender-radar-search-up creates the index from this table, which must
   exist first, and tender-radar-search-down deletes it (resources/search.yml). A missing
   index is reported and the task still succeeds.

Run by the job as a Python file on serverless compute, with the parsers' wheel installed. It
ends without sys.exit (2.2b).

    passages.py --scope target --index <catalog>.search.passages_index
        --silver-catalog <c> --gold-catalog <c>
"""

from __future__ import annotations

import argparse
import math

from tender_radar import passages

# Not imported from documents.py: a Python file task runs as a script, not as a package.
GOOD_PARSE = (
    "error IS NULL AND parsed:document IS NOT NULL AND NOT is_variant_null(parsed:document)"
)
GOOD_CHUNKS = (
    "error IS NULL AND "
    "coalesce(size(variant_get(prepared, '$.document.contents', 'ARRAY<VARIANT>')), 0) > 0"
)
PREP_VERSION = "1.0"

COMMENTS = {
    "passage_id": "Key of the passage: notice|<tender>|<lot or ->|<n>, or "
    "document|<folder>|<file>|<chunk position>|<piece>",
    "tender_id": "TED publication number of the tender's latest contract notice, which "
    "tenders_get takes",
    "source": "notice (the TED notice) or document (a procurement document)",
    "lot_id": "Lot of a notice passage; null for the whole notice and for documents",
    "sections": "Section keys of the notice text in the passage, comma separated; for a "
    "document, the section heading ai_prep_search gave",
    "file": "Path of the document inside its folder in the docs landing Volume",
    "first_page": "First page of the document the passage comes from, counted from 1",
    "last_page": "Last page of the document the passage comes from, counted from 1",
    "notice_title": "Title of the tender",
    "buyer_name": "Lead buyer, as the notice names it",
    "main_cpv": "Main CPV code of the lot, or of the first lot for the whole notice and documents",
    "cpv_division": "First two digits of main_cpv",
    "cpv_group": "First three digits of main_cpv",
    "cpv_class": "First four digits of main_cpv",
    "cpv_category": "First five digits of main_cpv",
    "deadline": "Deadline of the lot, or the last deadline of the tender's lots (UTC)",
    "publication_date": "Date the tender's latest contract notice was published",
    "text": "The passage as the search tool returns it",
    "text_to_embed": "The passage with the tender, buyer, lot or document in front: what the "
    "index embeds and matches words against",
    "chars": "Length of text in characters",
    "passage_version": "Version of the rules that built the passage "
    "(tender_radar.passages.version)",
}


def quoted(text: str) -> str:
    """Text for a SQL string literal."""
    return text.replace("'", "''")


PASSAGES_TABLE = (
    "CREATE TABLE IF NOT EXISTS {gold}.search.passages (\n"
    + ",\n".join(
        f"  {name} {kind}{' NOT NULL' if name in ('passage_id', 'tender_id') else ''} "
        f"COMMENT '{quoted(COMMENTS[name])}'"
        for name, kind in passages.COLUMNS
    )
    + "\n)\nCOMMENT 'Passages of tender notices and procurement documents that the AI Search "
    "index passages_index syncs from: open target tenders and every tender with chunked "
    "documents, replaced after each documents job run (DR-77)'\n"
    "TBLPROPERTIES (delta.enableChangeDataFeed = true)"
)

SCOPE = """
SELECT publication_number AS tender_id
FROM {gold}.tenders.open_tenders
WHERE {open_filter}
UNION
SELECT l.publication_number
FROM {gold}.tenders.tender_lots AS l
JOIN (
  SELECT DISTINCT publication_number FROM {silver}.documents.chunk_log WHERE {good_chunks}
) AS c
  ON l.publication_number = c.publication_number
  OR array_contains(l.earlier_versions, c.publication_number)
"""

NOTICE_ROWS = """
WITH lots AS (
  SELECT l.publication_number, l.lot_id, l.lot_title, l.main_cpv, l.deadline, l.notice_title,
    l.buyer_name, l.publication_date,
    row_number() OVER (PARTITION BY l.publication_number ORDER BY l.lot_id) AS lot_rank,
    max(l.deadline) OVER (PARTITION BY l.publication_number) AS last_deadline
  FROM {gold}.tenders.tender_lots AS l
  JOIN tender_radar_scope AS s ON s.tender_id = l.publication_number
)
SELECT s.publication_number AS tender_id, s.lot_id, s.section, s.position, s.title, s.text,
  f.notice_title, f.buyer_name, l.lot_title,
  coalesce(l.main_cpv, f.main_cpv) AS main_cpv,
  coalesce(l.deadline, f.last_deadline) AS deadline,
  f.publication_date
FROM {gold}.tenders.tender_sections AS s
JOIN lots AS f ON f.publication_number = s.publication_number AND f.lot_rank = 1
LEFT JOIN lots AS l ON l.publication_number = s.publication_number AND l.lot_id = s.lot_id
WHERE s.section NOT IN ({left_out})
"""

DOCUMENT_ROWS = """
WITH parses AS (
  SELECT publication_number, file, max_by(parse_id, parsed_at) AS parse_id
  FROM {silver}.documents.parse_log
  WHERE {good_parse}
  GROUP BY publication_number, file
),
chunkings AS (
  SELECT c.publication_number, c.file, max_by(c.prepared, c.prepared_at) AS prepared
  FROM {silver}.documents.chunk_log AS c
  JOIN parses AS p ON p.parse_id = c.parse_id
  WHERE {good_chunks} AND c.prep_version = '{prep_version}'
  GROUP BY c.publication_number, c.file
),
-- The tender a folder belongs to now: the notice it is named by, or the one that replaced it.
tenders AS (
  SELECT c.publication_number AS folder,
    max_by(
      l.publication_number,
      struct(l.publication_number = c.publication_number, l.publication_date)
    ) AS tender_id
  FROM (SELECT DISTINCT publication_number FROM chunkings) AS c
  JOIN {gold}.tenders.tender_lots AS l
    ON l.publication_number = c.publication_number
    OR array_contains(l.earlier_versions, c.publication_number)
  GROUP BY c.publication_number
),
firsts AS (
  SELECT publication_number, notice_title, buyer_name, main_cpv, publication_date,
    max(deadline) OVER (PARTITION BY publication_number) AS last_deadline,
    row_number() OVER (PARTITION BY publication_number ORDER BY lot_id) AS lot_rank
  FROM {gold}.tenders.tender_lots
  WHERE publication_number IN (SELECT tender_id FROM tenders)
),
chunks AS (
  SELECT publication_number, file,
    explode(variant_get(prepared, '$.document.contents', 'ARRAY<VARIANT>')) AS chunk
  FROM chunkings
),
pages AS (
  SELECT publication_number, file, chunk,
    transform(
      variant_get(chunk, '$.pages', 'ARRAY<VARIANT>'),
      p -> variant_get(p, '$.page_id', 'INT')
    ) AS page_ids
  FROM chunks
)
SELECT t.tender_id, k.publication_number AS folder, k.file,
  variant_get(k.chunk, '$.chunk_position', 'INT') AS chunk_position,
  variant_get(k.chunk, '$.chunk_to_retrieve', 'STRING') AS chunk_to_retrieve,
  variant_get(k.chunk, '$.chunk_to_embed', 'STRING') AS chunk_to_embed,
  array_min(k.page_ids) + 1 AS first_page,
  array_max(k.page_ids) + 1 AS last_page,
  f.notice_title, f.buyer_name, f.main_cpv, f.last_deadline AS deadline, f.publication_date
FROM pages AS k
JOIN tenders AS t ON t.folder = k.publication_number
JOIN firsts AS f ON f.publication_number = t.tender_id AND f.lot_rank = 1
"""

MERGE = """
MERGE INTO {gold}.search.passages AS t
USING tender_radar_passages AS s
ON t.passage_id = s.passage_id
WHEN MATCHED AND ({changed}) THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
WHEN NOT MATCHED BY SOURCE THEN DELETE
"""

SUMMARY = """
SELECT source, count(*) AS passages, count(DISTINCT tender_id) AS tenders,
  sum(chars) AS chars, max(chars) AS longest
FROM {gold}.search.passages
GROUP BY source
ORDER BY source
"""


def merge_sql(gold: str) -> str:
    """The MERGE, which replaces a passage only when one of its columns changed."""
    changed = " OR ".join(
        f"NOT (t.{name} <=> s.{name})" for name, _ in passages.COLUMNS if name != "passage_id"
    )
    return MERGE.format(gold=gold, changed=changed)


def plain(value):
    """A value from pandas as Python gives it: missing values as None."""
    if value is None:
        return None
    try:
        import pandas as pd

        if value is pd.NaT:
            return None
    except ImportError:
        pass
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "to_pydatetime"):
        return value.to_pydatetime()
    return value


def frame(build):
    """A pandas function for applyInPandas: one group's rows in, its passages out."""

    def apply(pdf):
        import pandas as pd

        rows = [{k: plain(v) for k, v in r.items()} for r in pdf.to_dict("records")]
        out = build(rows)
        names = [name for name, _ in passages.COLUMNS]
        return pd.DataFrame(out, columns=names) if out else pd.DataFrame(columns=names)

    return apply


def sync(index_name: str) -> None:
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.errors import NotFound

    w = WorkspaceClient()
    try:
        w.vector_search_indexes.get_index(index_name)
    except NotFound:
        # Search runs on demand (DR-21): tender-radar-search-up creates the index from this
        # table when it is next needed.
        print(f"No index {index_name}: search is down, and tender-radar-search-up builds it")
        return
    w.vector_search_indexes.sync_index(index_name)
    print(f"Sync of {index_name} started")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scope", choices=["target", "open"], default="target")
    ap.add_argument("--index", required=True)
    ap.add_argument("--silver-catalog", required=True)
    ap.add_argument("--gold-catalog", required=True)
    args = ap.parse_args(argv)

    from pyspark.sql import SparkSession

    spark = SparkSession.builder.getOrCreate()
    gold, silver = args.gold_catalog, args.silver_catalog
    spark.sql(PASSAGES_TABLE.format(gold=gold))
    print(f"Passage rules {passages.version()}, scope {args.scope}")

    open_filter = "TRUE" if args.scope == "open" else "cpv_division IN ('72', '48')"
    spark.sql(
        SCOPE.format(gold=gold, silver=silver, open_filter=open_filter, good_chunks=GOOD_CHUNKS)
    ).createOrReplaceTempView("tender_radar_scope")
    left_out = ", ".join(f"'{s}'" for s in passages.LEFT_OUT)
    notices = spark.sql(NOTICE_ROWS.format(gold=gold, left_out=left_out))
    documents = spark.sql(
        DOCUMENT_ROWS.format(
            gold=gold,
            silver=silver,
            good_parse=GOOD_PARSE,
            good_chunks=GOOD_CHUNKS,
            prep_version=PREP_VERSION,
        )
    )
    built = notices.groupBy("tender_id").applyInPandas(
        frame(passages.notice_passages), passages.SCHEMA
    )
    built = built.unionByName(
        documents.groupBy("folder", "file").applyInPandas(
            frame(passages.document_passages), passages.SCHEMA
        )
    )
    built.createOrReplaceTempView("tender_radar_passages")
    for r in spark.sql(merge_sql(gold)).collect():
        print(f"MERGE: {r.asDict()}")
    for r in spark.sql(SUMMARY.format(gold=gold)).collect():
        print(
            f"{r.source}: {r.passages} passages of {r.tenders} tenders, {r.chars} characters, "
            f"longest {r.longest}"
        )
    sync(args.index)
    return 0


if __name__ == "__main__":
    main()
