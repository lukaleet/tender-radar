"""Parse and extract procurement documents: the documents job (build plan 2.2; DR-15, DR-41,
DR-67, DR-69).

A job of its own, like fit scoring (DR-63), not a part of the pipeline: a pipeline update reads
every file that is waiting, so it cannot keep to the daily cap of DR-41, and a quota stop inside
it would fail the daily run that the Phase 1 gate counts. It starts after each pipeline update
(resources/documents_job.yml), and each run takes two steps, each for at most max_documents
files a day (UTC), counting the rows that earlier runs and attempts wrote today: serverless
retries a failed task on its own, and a retry would otherwise take the next files (2.2b):

1. Parse. The SWZ files of tender_radar/data/document_files.csv that were uploaded to the docs
   landing Volume and have no good parse yet and fewer than three failed ones, in the list's
   order. A file's SHA-256 is checked against the list before ai_parse_document reads it, and
   the output is appended to silver documents.parse_log.
2. Extract. The latest good parse of each file with no good extraction under the current
   extraction version (tender_radar.extraction.version()) and fewer than three failed ones.
   ai_extract reads the stored parse with the schema, instructions and options from the wheel,
   passed as named parameters (2.2a), and its result is appended to silver
   documents.extraction_log.

Both logs are only appended to, so a file is parsed once and extracted once per version: a new
schema or new instructions extract again from the stored parse and pay for ai_extract alone.
The AI output is stored as returned and referenced once in each statement, so the optimizer
cannot call a model twice; whether a row is good is read from it (GOOD_PARSE, GOOD_EXTRACTION).
A failure is written as a row with its error, and the run goes on with the next file.

Run by the job as a Python file on serverless compute, with the parsers' wheel installed. It
ends without sys.exit: serverless runs the file in IPython, which reports even SystemExit(0) as
a failure (2.2b).

    documents.py --max-documents 10 --run-id <id> --bronze-catalog <c> --silver-catalog <c>
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from urllib.parse import unquote

from tender_radar import extraction, reference

MAX_ATTEMPTS = 3
PARSE_OPTIONS = {"version": "2.0"}
GOOD_PARSE = (
    "error IS NULL AND parsed:document IS NOT NULL AND NOT is_variant_null(parsed:document)"
)
GOOD_EXTRACTION = (
    "error IS NULL AND result:response IS NOT NULL AND NOT is_variant_null(result:response) "
    "AND result:error_message::string IS NULL"
)

PARSE_LOG = """
CREATE TABLE IF NOT EXISTS {silver}.documents.parse_log (
  parse_id STRING NOT NULL COMMENT 'Identifier of this parse, which extraction_log refers to',
  publication_number STRING NOT NULL COMMENT 'TED publication number the documents were downloaded under: the folder in the docs landing Volume',
  file STRING NOT NULL COMMENT 'Path of the file inside its folder, as document_files.csv names it',
  role STRING COMMENT 'Role of the file in document_files.csv, swz for the specification',
  path STRING COMMENT 'Path of the file that was read',
  bytes BIGINT COMMENT 'Size of the file read',
  sha256 STRING COMMENT 'SHA-256 of the file read',
  parsed VARIANT COMMENT 'ai_parse_document output as returned: elements with pages and boxes, and error_status',
  error STRING COMMENT 'Why the file was not parsed: not found, a different SHA-256, or an error raised. Null when ai_parse_document ran',
  parse_options STRING COMMENT 'The ai_parse_document options, JSON',
  parsed_at TIMESTAMP COMMENT 'When the row was written',
  run_id STRING COMMENT 'The job run that wrote the row'
)
COMMENT 'Every parse of a procurement document, one row per file and attempt, appended only (DR-69). A good parse has no error and a document in parsed'
"""

EXTRACTION_LOG = """
CREATE TABLE IF NOT EXISTS {silver}.documents.extraction_log (
  publication_number STRING NOT NULL COMMENT 'TED publication number the documents were downloaded under',
  file STRING NOT NULL COMMENT 'Path of the file inside its folder',
  parse_id STRING COMMENT 'The parse in parse_log that was read',
  extraction_version STRING NOT NULL COMMENT 'Version of the schema, instructions and options together (tender_radar.extraction.version)',
  result VARIANT COMMENT 'ai_extract output as returned: response with value, citation_ids and confidence_score per value, error_message and metadata',
  error STRING COMMENT 'An error raised by the call. Null when ai_extract returned; its own error is in result:error_message',
  extracted_at TIMESTAMP COMMENT 'When the row was written',
  run_id STRING COMMENT 'The job run that wrote the row'
)
COMMENT 'Every extraction of a parsed procurement document, one row per file, version and attempt, appended only (DR-67, DR-69). A good one has a response and no error'
"""

PARSE_STATE = """
SELECT publication_number, file, bool_or({good}) AS good, count_if(NOT ({good})) AS failures
FROM {silver}.documents.parse_log
GROUP BY publication_number, file
"""

DONE_TODAY = """
SELECT
  (SELECT count(*) FROM {silver}.documents.parse_log WHERE parsed_at >= current_date()),
  (SELECT count(*) FROM {silver}.documents.extraction_log WHERE extracted_at >= current_date())
"""

LATEST_GOOD_PARSES = """
SELECT publication_number, file, max_by(parse_id, parsed_at) AS parse_id
FROM {silver}.documents.parse_log
WHERE {good}
GROUP BY publication_number, file
"""

EXTRACTION_STATE = """
SELECT publication_number, file, bool_or({good}) AS good, count_if(NOT ({good})) AS failures
FROM {silver}.documents.extraction_log
WHERE extraction_version = :version
GROUP BY publication_number, file
"""

PARSE = """
INSERT INTO {silver}.documents.parse_log
SELECT uuid(), :publication_number, :file, :role, path, length, sha2(content, 256), parsed,
  NULL, :parse_options, current_timestamp(), :run_id
FROM (
  SELECT path, length, content, ai_parse_document(content, map('version', :parse_version)) AS parsed
  FROM {view}
)
"""

PARSE_FAILED = """
INSERT INTO {silver}.documents.parse_log
VALUES (uuid(), :publication_number, :file, :role, :path, NULL, NULL, NULL, :error,
  :parse_options, current_timestamp(), :run_id)
"""

EXTRACT = """
INSERT INTO {silver}.documents.extraction_log
SELECT publication_number, file, parse_id, :version,
  ai_extract(parsed, :schema, map(
    'version', :ai_version,
    'instructions', :instructions,
    'enableCitations', :citations,
    'enableConfidenceScores', :confidence,
    'mode', :mode
  )),
  NULL, current_timestamp(), :run_id
FROM {silver}.documents.parse_log
WHERE parse_id = :parse_id
"""

EXTRACT_FAILED = """
INSERT INTO {silver}.documents.extraction_log
VALUES (:publication_number, :file, :parse_id, :version, NULL, :error, current_timestamp(),
  :run_id)
"""


def markers(sql: str) -> set[str]:
    """The named parameter markers of a statement (`:name`, not `col:field` or `::type`)."""
    return set(re.findall(r"(?<![:\w]):([a-z_]+)\b", sql))


def run(spark, sql: str, params: dict):
    """Run a statement with exactly the parameters it names: a missing one is an error here,
    not a null in a log."""
    names = markers(sql)
    missing = names - params.keys()
    if missing:
        raise KeyError(f"no value for {sorted(missing)}")
    return spark.sql(sql, args={k: v for k, v in params.items() if k in names})


def budget(max_documents: int, done_today: int) -> int:
    """How many files a step may still take today: the daily cap less the rows written today,
    good or failed, by any run or attempt."""
    return max(0, max_documents - done_today)


def pick_parses(files, state: dict, limit: int) -> list[tuple[str, str, str, str]]:
    """(publication_number, file, role, sha256) of the next SWZ files to parse.

    `files` is reference.document_files(); `state` maps (publication_number, file) to
    (has a good parse, failed attempts)."""
    out = []
    for number, file, role, _size, sha256, staged in files:
        if role != "swz" or not staged:
            continue
        good, failures = state.get((number, file), (False, 0))
        if good or failures >= MAX_ATTEMPTS:
            continue
        if len(out) == limit:
            break
        out.append((number, file, role, sha256))
    return out


def pick_extractions(parses, state: dict, limit: int) -> list[tuple[str, str, str]]:
    """(publication_number, file, parse_id) of the next good parses to extract.

    `parses` lists the latest good parse of each file; `state` maps (publication_number, file)
    to (has a good extraction under the current version, failed attempts under it)."""
    out = []
    for number, file, parse_id in sorted(parses):
        good, failures = state.get((number, file), (False, 0))
        if good or failures >= MAX_ATTEMPTS:
            continue
        if len(out) == limit:
            break
        out.append((number, file, parse_id))
    return out


def volume_path(path: str) -> str:
    """A path as binaryFile gives it (`dbfs:/Volumes/...`, maybe percent-encoded), as the
    Volume path it names, in NFC."""
    path = unquote(path)
    for scheme in ("dbfs:", "file:"):
        if path.startswith(scheme):
            path = path[len(scheme) :]
    return unicodedata.normalize("NFC", path)


def parse_file(spark, args, number: str, file: str, role: str, sha256: str) -> str:
    from pyspark.sql import functions as F

    folder = f"/Volumes/{args.bronze_catalog}/docs/landing/{number}"
    wanted = unicodedata.normalize("NFC", f"{folder}/{file}")
    params = {
        "publication_number": number,
        "file": file,
        "role": role,
        "path": wanted,
        "parse_options": json.dumps(PARSE_OPTIONS),
        "run_id": args.run_id,
    }
    silver = args.silver_catalog

    def failed(error: str) -> str:
        run(spark, PARSE_FAILED.format(silver=silver), params | {"error": error[:2000]})
        return error

    try:
        # List the folder and match the exact path, so a name such as "SWZ [71].pdf" is never
        # read as a file pattern.
        files = spark.read.format("binaryFile").option("recursiveFileLookup", "true").load(folder)
        paths = [r.path for r in files.select("path").collect() if volume_path(r.path) == wanted]
        if len(paths) != 1:
            return failed(f"{len(paths)} files at {wanted}")
        view = f"document_{args.run_id}".replace("-", "_")
        files.where(F.col("path") == paths[0]).createOrReplaceTempView(view)
        found = spark.sql(f"SELECT sha2(content, 256) AS sha256 FROM {view}").first()
        if found.sha256 != sha256:
            return failed(f"SHA-256 {found.sha256} differs from document_files.csv")
        run(
            spark,
            PARSE.format(silver=silver, view=view),
            params | {"parse_version": PARSE_OPTIONS["version"]},
        )
        return "parsed"
    except Exception as e:  # written to the log, and the run goes on
        return failed(f"{type(e).__name__}: {e}")


def extract_file(spark, args, number: str, file: str, parse_id: str) -> str:
    options = extraction.OPTIONS
    params = {
        "publication_number": number,
        "file": file,
        "parse_id": parse_id,
        "version": extraction.version(),
        "run_id": args.run_id,
    }
    try:
        run(
            spark,
            EXTRACT.format(silver=args.silver_catalog),
            params
            | {
                "schema": extraction.schema_json(),
                "instructions": extraction.instructions(),
                "ai_version": options["version"],
                "citations": options["enableCitations"],
                "confidence": options["enableConfidenceScores"],
                "mode": options["mode"],
            },
        )
        return "extracted"
    except Exception as e:  # written to the log, and the run goes on
        error = f"{type(e).__name__}: {e}"[:2000]
        run(spark, EXTRACT_FAILED.format(silver=args.silver_catalog), params | {"error": error})
        return error


def state(spark, sql: str, **params) -> dict:
    return {(r[0], r[1]): (bool(r[2]), int(r[3])) for r in run(spark, sql, params).collect()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max-documents", type=int, default=10)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--bronze-catalog", required=True)
    ap.add_argument("--silver-catalog", required=True)
    args = ap.parse_args(argv)

    from pyspark.sql import SparkSession

    spark = SparkSession.builder.getOrCreate()
    silver = args.silver_catalog
    spark.sql(PARSE_LOG.format(silver=silver))
    spark.sql(EXTRACTION_LOG.format(silver=silver))
    version = extraction.version()
    parsed_today, extracted_today = (
        int(n) for n in run(spark, DONE_TODAY.format(silver=silver), {}).first()
    )
    parse_budget = budget(args.max_documents, parsed_today)
    extract_budget = budget(args.max_documents, extracted_today)
    print(
        f"Extraction version {version}; at most {args.max_documents} files a step a day, "
        f"{parse_budget} parses and {extract_budget} extractions left today"
    )

    parse_state = state(spark, PARSE_STATE.format(silver=silver, good=GOOD_PARSE))
    for number, file, role, sha256 in pick_parses(
        reference.document_files(), parse_state, parse_budget
    ):
        print(f"parse {number} {file}: {parse_file(spark, args, number, file, role, sha256)}")

    latest = [
        tuple(r)
        for r in spark.sql(LATEST_GOOD_PARSES.format(silver=silver, good=GOOD_PARSE)).collect()
    ]
    extract_state = state(
        spark, EXTRACTION_STATE.format(silver=silver, good=GOOD_EXTRACTION), version=version
    )
    for number, file, parse_id in pick_extractions(latest, extract_state, extract_budget):
        print(f"extract {number} {file}: {extract_file(spark, args, number, file, parse_id)}")
    return 0


if __name__ == "__main__":
    main()
