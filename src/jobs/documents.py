"""Parse, extract and chunk procurement documents, and extract notices: the documents job
(build plan 2.2 and 2.3; DR-15, DR-16, DR-41, DR-67, DR-69, DR-70).

A job of its own, like fit scoring (DR-63), not a part of the pipeline: a pipeline update reads
every file that is waiting, so it cannot keep to the daily cap of DR-41, and a quota stop inside
it would fail the daily run that the Phase 1 gate counts. It starts after each pipeline update
(resources/documents_job.yml), and each run takes four steps, each with a daily (UTC) cap
that counts the rows earlier runs and attempts wrote today: serverless retries a failed task on
its own, and a retry would otherwise take the next files (2.2b):

1. Parse, at most max_documents files a day. The SWZ files of
   tender_radar/data/document_files.csv that were uploaded to the docs landing Volume (the
   labelled sample, whose SHA-256 is checked before ai_parse_document reads a file), then any
   PDF or DOCX file a person uploaded to a tender's `swz/` folder, `<publication
   number>/swz/<file>` (DR-70): each with no good parse yet and fewer than three failed ones.
   The output is appended to silver documents.parse_log.
2. Extract. The latest good parse of each file with no good extraction under the current
   extraction version (tender_radar.extraction.version()) and fewer than three failed ones.
   ai_extract reads the stored parse with the schema, instructions and options from the wheel,
   passed as named parameters (2.2a), and its result is appended to silver
   documents.extraction_log.
3. Chunk, at most max_chunks files a day (2.3, DR-16). The latest good parse of each file with
   no good chunking under the pinned ai_prep_search version and fewer than three failed ones.
   ai_prep_search reads the stored parse, and its output is appended to silver
   documents.chunk_log, from which the passages task builds the AI Search index's source
   (src/jobs/passages.py). On 3 December 2026, when the spike ran it, it left no AI Functions
   billing row of its own, unlike ai_parse_document and ai_extract (2.3a).
4. Notices, at most max_notices a day (DR-70). The latest contract notices of the labelled
   sample's tenders, and with notice_scope "open" also the open tenders of CPV divisions 72 and
   48 (as fit scoring takes them), newest first, with no good extraction under the current
   version. ai_extract reads the notice's requirement sections from gold tender_sections, with
   the same schema and instructions, and the text it read and its result are appended to
   silver documents.notice_extraction_log. Notices carry award criteria and often the
   deposit and the conditions (2.2c), so every target tender gets requirements, and an SWZ
   adds the rest with page citations.

The logs are only appended to, so a file is parsed once and extracted once per version: a new
schema or new instructions extract again from the stored parse and pay for ai_extract alone.
The AI output is stored as returned and referenced once in each statement, so the optimizer
cannot call a model twice; whether a row is good is read from it (GOOD_PARSE, GOOD_EXTRACTION,
GOOD_CHUNKS). A failure is written as a row with its error, and the run goes on with the next file.

Run by the job as a Python file on serverless compute, with the parsers' wheel installed. It
ends without sys.exit: serverless runs the file in IPython, which reports even SystemExit(0) as
a failure (2.2b).

    documents.py --max-documents 10 --max-notices 40 --max-chunks 40 --notice-scope sample
        --run-id <id> --bronze-catalog <c> --silver-catalog <c> --gold-catalog <c>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
from urllib.parse import unquote

from tender_radar import extraction, reference

MAX_ATTEMPTS = 3
PUBLICATION_NUMBER = re.compile(r"[1-9]\d*-20\d\d")
UPLOAD_SUFFIXES = (".pdf", ".docx")
# The sections of a notice that can state requirements, in the order they are given to
# ai_extract within the notice and within each lot. Left out: change and modification
# (what an earlier version said), exclusion grounds (not conditions), justification.
NOTICE_SECTIONS = (
    "notice",
    "notice_note",
    "procedure",
    "lot",
    "lot_note",
    "selection_criteria",
    "award_criteria",
    "contract_conditions",
    "guarantee",
    "options",
    "payment_terms",
)
PARSE_OPTIONS = {"version": "2.0"}
# ai_prep_search is Beta and its output may change on a major version, so the version is
# pinned (DR-16): a new one chunks every parse again.
PREP_VERSION = "1.0"
GOOD_PARSE = (
    "error IS NULL AND parsed:document IS NOT NULL AND NOT is_variant_null(parsed:document)"
)
GOOD_EXTRACTION = (
    "error IS NULL AND result:response IS NOT NULL AND NOT is_variant_null(result:response) "
    "AND result:error_message::string IS NULL"
)
GOOD_CHUNKS = (
    "error IS NULL AND "
    "coalesce(size(variant_get(prepared, '$.document.contents', 'ARRAY<VARIANT>')), 0) > 0"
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

NOTICE_LOG = """
CREATE TABLE IF NOT EXISTS {silver}.documents.notice_extraction_log (
  publication_number STRING NOT NULL COMMENT 'TED publication number of the contract notice read: the latest version of the tender',
  content STRING COMMENT 'The text given to ai_extract: the notice requirement sections from gold tender_sections, with their headings',
  content_sha256 STRING COMMENT 'SHA-256 of content',
  extraction_version STRING NOT NULL COMMENT 'Version of the schema, instructions and options together (tender_radar.extraction.version)',
  result VARIANT COMMENT 'ai_extract output as returned: response with value, citation_ids and confidence_score per value, error_message and metadata',
  error STRING COMMENT 'An error raised by the call, or no text to read. Null when ai_extract returned; its own error is in result:error_message',
  extracted_at TIMESTAMP COMMENT 'When the row was written',
  run_id STRING COMMENT 'The job run that wrote the row'
)
COMMENT 'Every extraction of requirements from a contract notice text, one row per notice, version and attempt, appended only (DR-70). A good one has a response and no error'
"""

CHUNK_LOG = """
CREATE TABLE IF NOT EXISTS {silver}.documents.chunk_log (
  publication_number STRING NOT NULL COMMENT 'TED publication number the documents were downloaded under',
  file STRING NOT NULL COMMENT 'Path of the file inside its folder',
  parse_id STRING NOT NULL COMMENT 'The parse in parse_log that was chunked',
  prep_version STRING NOT NULL COMMENT 'The ai_prep_search output version asked for, pinned (DR-16)',
  prepared VARIANT COMMENT 'ai_prep_search output as returned: document.contents (chunk_id, chunk_position, chunk_to_retrieve, chunk_to_embed, pages) and error_status',
  error STRING COMMENT 'An error raised by the call. Null when ai_prep_search returned',
  prepared_at TIMESTAMP COMMENT 'When the row was written',
  run_id STRING COMMENT 'The job run that wrote the row'
)
COMMENT 'Every chunking of a parsed procurement document with ai_prep_search, one row per parse, version and attempt, appended only (DR-16, DR-69). A good one has chunks and no error'
"""

PARSE_STATE = """
SELECT publication_number, file, bool_or({good}) AS good, count_if(NOT ({good})) AS failures
FROM {silver}.documents.parse_log
GROUP BY publication_number, file
"""

DONE_TODAY = """
SELECT
  (SELECT count(*) FROM {silver}.documents.parse_log WHERE parsed_at >= current_date()),
  (SELECT count(*) FROM {silver}.documents.extraction_log WHERE extracted_at >= current_date()),
  (SELECT count(*) FROM {silver}.documents.notice_extraction_log WHERE extracted_at >= current_date()),
  (SELECT count(*) FROM {silver}.documents.chunk_log WHERE prepared_at >= current_date())
"""

LATEST_GOOD_PARSES = """
SELECT publication_number, file, max_by(parse_id, parsed_at) AS parse_id
FROM {silver}.documents.parse_log
WHERE {good}
GROUP BY publication_number, file
"""

CHUNK_STATE = """
SELECT parse_id, bool_or({good}) AS good, count_if(NOT ({good})) AS failures
FROM {silver}.documents.chunk_log
WHERE prep_version = :prep_version
GROUP BY parse_id
"""

CHUNK = """
INSERT INTO {silver}.documents.chunk_log
SELECT publication_number, file, parse_id, :prep_version,
  ai_prep_search(parsed, map('version', :prep_version)),
  NULL, current_timestamp(), :run_id
FROM {silver}.documents.parse_log
WHERE parse_id = :parse_id
"""

CHUNK_FAILED = """
INSERT INTO {silver}.documents.chunk_log
VALUES (:publication_number, :file, :parse_id, :prep_version, NULL, :error, current_timestamp(),
  :run_id)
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

NOTICE_STATE = """
SELECT publication_number, bool_or({good}) AS good, count_if(NOT ({good})) AS failures
FROM {silver}.documents.notice_extraction_log
WHERE extraction_version = :version
GROUP BY publication_number
"""

# The latest contract notice of each sample tender: the documents were downloaded under the
# notice current then, which a change notice may since have replaced (2.7c).
SAMPLE_NOTICES = """
SELECT DISTINCT l.publication_number
FROM {gold}.tenders.tender_lots AS l
JOIN {view} AS s
  ON l.publication_number = s.requested OR array_contains(l.earlier_versions, s.requested)
ORDER BY 1
"""

OPEN_NOTICES = """
SELECT publication_number
FROM {gold}.tenders.open_tenders
WHERE cpv_division IN ('72', '48')
GROUP BY publication_number
ORDER BY max(publication_date) DESC, publication_number
"""

NOTICE_TEXTS = """
SELECT s.publication_number, s.lot_id, s.section, s.position, s.title, s.text
FROM {gold}.tenders.tender_sections AS s
JOIN {view} AS n ON n.publication_number = s.publication_number
WHERE s.section IN ({sections})
"""

EXTRACT_NOTICE = """
INSERT INTO {silver}.documents.notice_extraction_log
SELECT :publication_number, :content, sha2(:content, 256), :version,
  ai_extract(:content, :schema, map(
    'version', :ai_version,
    'instructions', :instructions,
    'enableCitations', :citations,
    'enableConfidenceScores', :confidence,
    'mode', :mode
  )),
  NULL, current_timestamp(), :run_id
"""

EXTRACT_NOTICE_FAILED = """
INSERT INTO {silver}.documents.notice_extraction_log
VALUES (:publication_number, :content, sha2(:content, 256), :version, NULL, :error,
  current_timestamp(), :run_id)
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


def uploaded_files(relative_paths, listed: set, sizes: dict | None = None):
    """The SWZ files a person uploaded to a tender's `swz/` folder and the file list does not
    name, as document_files() rows with no SHA-256 to check: `<publication
    number>/swz/<file>` inside the docs landing Volume, PDF or DOCX, in NFC."""
    out = []
    for path in relative_paths:
        parts = unicodedata.normalize("NFC", path).split("/")
        if len(parts) != 3 or parts[1] != "swz" or not parts[2]:
            continue
        number, name = parts[0], parts[2]
        if not PUBLICATION_NUMBER.fullmatch(number) or not name.lower().endswith(UPLOAD_SUFFIXES):
            continue
        file = f"swz/{name}"
        if (number, file) in listed:
            continue
        out.append((number, file, "swz", (sizes or {}).get(path, 0), None, True))
    return sorted(out)


def list_uploads(landing: str) -> tuple[list[str], dict]:
    """Paths relative to the landing Volume of the files in its `<folder>/swz/` folders."""
    paths, sizes = [], {}
    for folder in sorted(os.listdir(landing)):
        swz = os.path.join(landing, folder, "swz")
        if not os.path.isdir(swz):
            continue
        for entry in sorted(os.scandir(swz), key=lambda e: e.name):
            if entry.is_file():
                path = f"{folder}/swz/{entry.name}"
                paths.append(path)
                sizes[path] = entry.stat().st_size
    return paths, sizes


def notice_text(rows) -> str:
    """The text ai_extract reads for one notice: its requirement sections, those of the whole
    notice first, then each lot's, in NOTICE_SECTIONS order, each under its heading.

    `rows` are (lot_id, section, position, title, text)."""

    def key(row):
        lot_id, section, position = row[0], row[1], row[2]
        return (lot_id is not None, lot_id or "", NOTICE_SECTIONS.index(section), position or 0)

    parts = []
    for _lot, section, _position, title, text in sorted(
        (r for r in rows if r[1] in NOTICE_SECTIONS), key=key
    ):
        if text and text.strip():
            parts.append(f"## {title or section}\n{text.strip()}")
    return "\n\n".join(parts)


def pick_notices(candidates, state: dict, limit: int) -> list[str]:
    """The next notices to extract, in the candidates' order, each once: no good extraction
    under the current version and fewer than three failed ones."""
    out: list[str] = []
    for number in candidates:
        if number in out:
            continue
        good, failures = state.get(number, (False, 0))
        if good or failures >= MAX_ATTEMPTS:
            continue
        if len(out) == limit:
            break
        out.append(number)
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


def pick_chunks(parses, state: dict, limit: int) -> list[tuple[str, str, str]]:
    """(publication_number, file, parse_id) of the next good parses to chunk.

    `parses` lists the latest good parse of each file; `state` maps a parse_id to (has a good
    chunking under PREP_VERSION, failed attempts under it)."""
    out = []
    for number, file, parse_id in sorted(parses):
        good, failures = state.get(parse_id, (False, 0))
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
        if sha256 and found.sha256 != sha256:
            return failed(f"SHA-256 {found.sha256} differs from document_files.csv")
        run(
            spark,
            PARSE.format(silver=silver, view=view),
            params | {"parse_version": PARSE_OPTIONS["version"]},
        )
        return "parsed"
    except Exception as e:  # written to the log, and the run goes on
        return failed(f"{type(e).__name__}: {e}")


def extraction_params() -> dict:
    """The schema, instructions and options from the wheel, as named parameters (2.2a)."""
    options = extraction.OPTIONS
    return {
        "version": extraction.version(),
        "schema": extraction.schema_json(),
        "instructions": extraction.instructions(),
        "ai_version": options["version"],
        "citations": options["enableCitations"],
        "confidence": options["enableConfidenceScores"],
        "mode": options["mode"],
    }


def extract_notice(spark, args, number: str, content: str) -> str:
    params = {"publication_number": number, "content": content, "run_id": args.run_id}
    params |= extraction_params()
    silver = args.silver_catalog
    try:
        if not content:
            raise ValueError("the notice has no requirement sections in gold tender_sections")
        run(spark, EXTRACT_NOTICE.format(silver=silver), params)
        return "extracted"
    except Exception as e:  # written to the log, and the run goes on
        error = f"{type(e).__name__}: {e}"[:2000]
        run(spark, EXTRACT_NOTICE_FAILED.format(silver=silver), params | {"error": error})
        return error


def extract_file(spark, args, number: str, file: str, parse_id: str) -> str:
    params = {
        "publication_number": number,
        "file": file,
        "parse_id": parse_id,
        "run_id": args.run_id,
    } | extraction_params()
    try:
        run(spark, EXTRACT.format(silver=args.silver_catalog), params)
        return "extracted"
    except Exception as e:  # written to the log, and the run goes on
        error = f"{type(e).__name__}: {e}"[:2000]
        run(spark, EXTRACT_FAILED.format(silver=args.silver_catalog), params | {"error": error})
        return error


def chunk_file(spark, args, number: str, file: str, parse_id: str) -> str:
    params = {
        "publication_number": number,
        "file": file,
        "parse_id": parse_id,
        "prep_version": PREP_VERSION,
        "run_id": args.run_id,
    }
    try:
        run(spark, CHUNK.format(silver=args.silver_catalog), params)
        return "chunked"
    except Exception as e:  # written to the log, and the run goes on
        error = f"{type(e).__name__}: {e}"[:2000]
        run(spark, CHUNK_FAILED.format(silver=args.silver_catalog), params | {"error": error})
        return error


def temp_view(spark, name: str, column: str, values: list[str]) -> str:
    spark.createDataFrame([(v,) for v in values], f"{column} STRING").createOrReplaceTempView(name)
    return name


def notices_step(spark, args, sample_numbers: list[str], limit: int) -> None:
    gold, silver = args.gold_catalog, args.silver_catalog
    if limit == 0:
        return
    view = temp_view(spark, "tender_radar_sample", "requested", sample_numbers)
    candidates = [r[0] for r in spark.sql(SAMPLE_NOTICES.format(gold=gold, view=view)).collect()]
    print(f"{len(candidates)} latest notices for {len(sample_numbers)} sample tenders")
    if args.notice_scope == "open":
        candidates += [r[0] for r in spark.sql(OPEN_NOTICES.format(gold=gold)).collect()]
    done = state_by_notice(spark, NOTICE_STATE.format(silver=silver, good=GOOD_EXTRACTION))
    picked = pick_notices(candidates, done, limit)
    if not picked:
        return
    view = temp_view(spark, "tender_radar_notices", "publication_number", picked)
    sections = ", ".join(f"'{s}'" for s in NOTICE_SECTIONS)
    rows: dict[str, list] = {n: [] for n in picked}
    for r in spark.sql(NOTICE_TEXTS.format(gold=gold, view=view, sections=sections)).collect():
        rows[r[0]].append(tuple(r[1:]))
    for number in picked:
        content = notice_text(rows[number])
        print(
            f"notice {number} ({len(content)} characters): {extract_notice(spark, args, number, content)}"
        )


def state_by_notice(spark, sql: str) -> dict:
    rows = run(spark, sql, {"version": extraction.version()}).collect()
    return {r[0]: (bool(r[1]), int(r[2])) for r in rows}


def state(spark, sql: str, **params) -> dict:
    return {(r[0], r[1]): (bool(r[2]), int(r[3])) for r in run(spark, sql, params).collect()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max-documents", type=int, default=10)
    ap.add_argument("--max-notices", type=int, default=40)
    ap.add_argument("--max-chunks", type=int, default=40)
    ap.add_argument("--notice-scope", choices=["sample", "open"], default="sample")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--bronze-catalog", required=True)
    ap.add_argument("--silver-catalog", required=True)
    ap.add_argument("--gold-catalog", required=True)
    args = ap.parse_args(argv)

    from pyspark.sql import SparkSession

    spark = SparkSession.builder.getOrCreate()
    silver = args.silver_catalog
    spark.sql(PARSE_LOG.format(silver=silver))
    spark.sql(EXTRACTION_LOG.format(silver=silver))
    spark.sql(NOTICE_LOG.format(silver=silver))
    spark.sql(CHUNK_LOG.format(silver=silver))
    version = extraction.version()
    parsed_today, extracted_today, noticed_today, chunked_today = (
        int(n) for n in run(spark, DONE_TODAY.format(silver=silver), {}).first()
    )
    parse_budget = budget(args.max_documents, parsed_today)
    extract_budget = budget(args.max_documents, extracted_today)
    notice_budget = budget(args.max_notices, noticed_today)
    chunk_budget = budget(args.max_chunks, chunked_today)
    print(
        f"Extraction version {version}; left today: {parse_budget} parses, "
        f"{extract_budget} file extractions, {notice_budget} notice extractions, "
        f"{chunk_budget} chunkings (notice scope {args.notice_scope})"
    )

    listed = reference.document_files()
    files = list(listed)
    try:
        landing = f"/Volumes/{args.bronze_catalog}/docs/landing"
        paths, sizes = list_uploads(landing)
        uploads = uploaded_files(paths, {(f[0], f[1]) for f in listed}, sizes)
        files += uploads
        print(f"{len(uploads)} uploaded SWZ files in swz/ folders")
    except OSError as e:  # the listed files are still parsed
        print(f"Could not list the swz/ folders: {e}")
    parse_state = state(spark, PARSE_STATE.format(silver=silver, good=GOOD_PARSE))
    for number, file, role, sha256 in pick_parses(files, parse_state, parse_budget):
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

    chunk_state = {
        r[0]: (bool(r[1]), int(r[2]))
        for r in run(
            spark,
            CHUNK_STATE.format(silver=silver, good=GOOD_CHUNKS),
            {"prep_version": PREP_VERSION},
        ).collect()
    }
    for number, file, parse_id in pick_chunks(latest, chunk_state, chunk_budget):
        print(f"chunk {number} {file}: {chunk_file(spark, args, number, file, parse_id)}")

    sample = sorted({f[0] for f in listed if f[2] == "swz" and f[5]})
    notices_step(spark, args, sample, notice_budget)
    return 0


if __name__ == "__main__":
    main()
