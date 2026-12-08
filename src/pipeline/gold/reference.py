"""Gold, private: reference data from the files in `tender_radar/data` (build plan 2.5, DR-61).

The files ship in the wheel the pipeline installs, so a change to them is a reviewed commit
and reaches gold with the next deploy. Each loader checks its file, and a bad edit fails the
update here instead of reaching gold. `spark` is provided by the pipeline.
"""

from pyspark import pipelines as dp

from tender_radar import reference


@dp.materialized_view(
    private=True,
    comment="Names of the CPV 2008 divisions, by two-digit division",
)
def cpv_divisions():
    return spark.createDataFrame(reference.cpv_divisions(), "division STRING, name STRING")


@dp.materialized_view(
    private=True,
    comment="Polish NUTS 2 regions and their voivodeship, in Polish and English",
)
def voivodeships():
    return spark.createDataFrame(
        reference.voivodeships(), "nuts2 STRING, voivodeship STRING, voivodeship_en STRING"
    )


@dp.materialized_view(
    private=True,
    comment="Labels and groups for the eForms buyer legal type codes",
)
def buyer_legal_types():
    return spark.createDataFrame(
        reference.buyer_legal_types(), "code STRING, label STRING, buyer_group STRING"
    )


@dp.materialized_view(
    private=True,
    comment=(
        "Verdicts on awarded lots that no rule flags, over 1 billion PLN or over 100 million "
        "PLN with nothing to check them against: plausible, "
        "implausible or unsure, with the reason; lot_id * covers every lot (D17, DR-56)"
    ),
)
def awarded_value_reviews():
    return spark.createDataFrame(
        reference.awarded_value_reviews(),
        "publication_number STRING, lot_id STRING, verdict STRING, reason STRING, "
        "awarded_value DECIMAL(20,2), currency STRING, title STRING, reviewed_by STRING, "
        "reviewed_on DATE",
    )


@dp.materialized_view(
    private=True,
    comment=(
        "Verdicts on lot estimates over 100 million PLN: plausible, implausible or unsure, with "
        "the reason; lot_id * covers every lot of the notice (D23)"
    ),
)
def estimated_value_reviews():
    return spark.createDataFrame(
        reference.estimated_value_reviews(),
        "publication_number STRING, lot_id STRING, verdict STRING, reason STRING, "
        "estimated_value DECIMAL(20,2), currency STRING, title STRING, reviewed_by STRING, "
        "reviewed_on DATE",
    )
