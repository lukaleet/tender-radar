"""Silver: TED notices parsed into tables (build plan 1.5; DR-50, DR-51, DR-52).

Each landed notice is parsed once, by `tender_radar.notices` in a Python UDF, into a private
streaming table; the published tables below unpack it. A notice that no parser reads, or one
without a publication date, goes to `quarantine` with the reason, so the rest of the day
still lands. `spark` is provided by the pipeline.
"""

from pyspark import pipelines as dp
from pyspark.sql import functions as F

from tender_radar.rows import PARSED_DDL, parse_row

BRONZE = f"{spark.conf.get('bronze_catalog')}.ted.notices_raw"
SILVER = f"{spark.conf.get('silver_catalog')}.tenders"
PARSED = "notices_parsed"
VALID = "parsed.error IS NULL AND parsed.notice.publication_date IS NOT NULL"
NUMBER = F.col("parsed.notice.publication_number").alias("publication_number")

# Row by row, not Arrow: the return type is a deep struct of the parser's records.
parse = F.udf(parse_row, PARSED_DDL, useArrow=False)


@dp.table(
    name=PARSED,
    private=True,
    comment="Each landed notice parsed once: the notice's records, or why there are none",
)
def notices_parsed():
    return spark.readStream.table(BRONZE).select(
        "publication_number",
        "landing_date",
        "schema_family",
        "root_element",
        "source_file",
        "ingested_at",
        parse("xml", "publication_number").alias("parsed"),
    )


def _valid():
    return spark.readStream.table(PARSED).where(VALID)


def _lots():
    return _valid().select(NUMBER, F.explode("parsed.notice.lots").alias("lot"))


def _lot_items(field: str):
    return (
        _lots()
        .select(
            "publication_number",
            F.col("lot.lot_id").alias("lot_id"),
            F.posexplode(f"lot.{field}").alias("position", "item"),
        )
        .select("publication_number", "lot_id", "position", "item.*")
    )


@dp.table(
    name=f"{SILVER}.notices",
    comment=(
        "One row per TED notice of a Polish buyer, both schemas (schema_family): type, dates, "
        "procedure, values, places, changes. Codes are eForms codes; placeholders are null "
        "(DR-50, DR-51)"
    ),
)
@dp.expect_all(
    {
        "has_title": "title IS NOT NULL",
        "has_main_cpv": "main_cpv IS NOT NULL",
        "published_on_landing_date": "publication_date = landing_date",
    }
)
def notices():
    return (
        _valid()
        .select("parsed.notice.*", "landing_date", "source_file", "ingested_at")
        .drop("buyers", "lots", "cpv_codes", "sections")
    )


@dp.table(
    name=f"{SILVER}.buyers",
    comment="Buyers of each notice, the lead buyer at position 0",
)
@dp.expect("has_name", "name IS NOT NULL")
def buyers():
    return (
        _valid()
        .select(NUMBER, F.explode("parsed.notice.buyers").alias("b"))
        .select("publication_number", "b.*")
    )


@dp.table(
    name=f"{SILVER}.lots",
    comment=(
        "One row per lot: what is bought, values, deadlines, and for result notices the "
        "result, bids and awarded value (null unless every winning tender states one)"
    ),
)
@dp.expect("has_lot_id", "lot_id IS NOT NULL")
def lots():
    return (
        _lots()
        .select("publication_number", "lot.*")
        .drop("selection_criteria", "award_criteria", "winners")
    )


@dp.table(
    name=f"{SILVER}.selection_criteria",
    comment="Selection criteria per lot, in the order the notice gives them",
)
def selection_criteria():
    return _lot_items("selection_criteria")


@dp.table(
    name=f"{SILVER}.award_criteria",
    comment="Award criteria per lot with their weights (eForms weight codes)",
)
def award_criteria():
    return _lot_items("award_criteria")


@dp.table(
    name=f"{SILVER}.winners",
    comment=(
        "Winners per lot. A natural person keeps only city, region, country and size; "
        "the old schema does not mark natural persons (DR-50, DR-51)"
    ),
)
def winners():
    return _lot_items("winners")


@dp.table(
    name=f"{SILVER}.cpv_codes",
    comment="CPV codes of each notice (lot_id null) and lot, the main code marked",
)
def cpv_codes():
    return (
        _valid()
        .select(NUMBER, F.explode("parsed.notice.cpv_codes").alias("c"))
        .select("publication_number", "c.*")
    )


@dp.table(
    name=f"{SILVER}.sections",
    comment=(
        "Text sections of each notice and lot with fixed keys, contact details masked: what "
        "tenders_get returns and the search index reads (DR-50)"
    ),
)
def sections():
    return (
        _valid()
        .select(NUMBER, F.explode("parsed.notice.sections").alias("s"))
        .select("publication_number", "s.*")
    )


@dp.table(
    name=f"{SILVER}.quarantine",
    comment=(
        "Landed notices kept out of silver, with the reason: refused by the parsers (defence "
        "and MOVE forms, malformed XML), a parser crash, or no publication date"
    ),
)
def quarantine():
    return (
        spark.readStream.table(PARSED)
        .where(f"NOT ({VALID})")
        .select(
            "publication_number",
            "landing_date",
            "schema_family",
            "root_element",
            F.coalesce("parsed.error_kind", F.lit("invalid")).alias("error_kind"),
            F.coalesce("parsed.error", F.lit("no publication date in the XML")).alias("error"),
            "source_file",
            "ingested_at",
        )
    )
