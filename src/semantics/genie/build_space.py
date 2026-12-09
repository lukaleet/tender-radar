"""Build the Genie Agent's definition, tender_radar.geniespace.json (build plan 3.3, DR-84).

The bundle's genie_spaces resource reads that file (resources/genie.yml). This script is its
source: the data sources, the one text instruction, the example SQL, the SQL functions and the
MCP connection, with IDs derived from each entry's key so a rebuild changes only what changed,
and every list sorted as the API requires (by id, identifier or column name).

The Genie Agent is tuned on the tuning set only (eval/datasets/tuning_set.jsonl). Its example
SQL uses tenders, buyers and slices that neither the evaluation set nor the tuning set asks
about, which tests/test_genie_space.py checks, and it carries no benchmarks: Genie's Chat-mode
benchmark rates an answer with extra columns as bad, so the tuning set runs through the
Conversation API and the evaluation's own rules instead (eval/variants/genie_agent.py).

    uv run python src/semantics/genie/build_space.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "tender_radar.geniespace.json"

GOLD = "tender_radar_gold"
LOTS = f"{GOLD}.tenders.tender_lots"
REQS = f"{GOLD}.tenders.tender_requirements"
MV_TENDERS = f"{GOLD}.tenders.mv_tenders"
MV_AWARDS = f"{GOLD}.tenders.mv_awards"
FUNCTIONS = [f"{GOLD}.agent.tenders_find", f"{GOLD}.agent.tenders_get"]
SEARCH = f"{GOLD}.genie.search_documents"

TITLE = "Tender Radar"
DESCRIPTION = (
    "Public tenders of Polish buyers published on TED since January 2024: find tenders, read "
    "their participation requirements and award criteria, and count and sum them through the "
    "governed metric views. For the bid team of a Polish IT company."
)

TEXT_INSTRUCTION = """## PURPOSE
- Answer a Polish IT company's bid team about Polish buyers' tenders on TED, from January 2024 to today.

## DISAMBIGUATION
- A tender is one TED notice, named by its TED number (publication_number, such as 831003-2026); earlier_versions lists the notices it replaced. A buyer reference (ZP.271.4.4.2026) is in buyer_reference.
- IT means CPV divisions 72 and 48. A year or month means the publication date, or the award date for awards. Open tenders still take bids (is_open).
- A buyer is one organisation (buyer_label), named in Polish: match an English name by its Polish words (Ministerstwo, Szpital).
- For a period's tenders, call tenders_find with published_from and published_to, or query tender_lots.
- A tender's requirements (wadium, obrót, referencje, certyfikaty, oferta wspólna, podwykonawstwo, kryteria oceny) are rows of tender_requirements, or of tenders_get with sections => 'requirements'; its other sections are notice text.

## DATA QUALITY NOTES
- Values are in PLN without VAT. Sums count plausible values only and leave out tenders led from abroad: say how many it leaves out.
- An estimated value is one tender's estimate; the data holds no buyer budgets, plans or spending.
- Requirements come from the SWZ if read, else from the notice: give the source and pages.

## CONSTRAINTS
- Totals, averages, medians, shares and counts over tenders come from mv_tenders or mv_awards through MEASURE().
- For a period before January 2024 or after today, or for budgets, say what the data covers without querying.
- Never invent tenders, numbers or requirements, give personal contact details or predict winners.
- Never present a ratio you computed as a figure the data does not hold, such as a margin.
- To compare named tenders, give each one's value: no LIMIT.

## Instructions you must follow when providing summaries
- Answer in the question's language, also when the data is Polish.
- Name the TED number of every tender you mention, with its title and buyer."""

SEARCH_GUIDANCE = (
    f"For questions about what the text of notices or procurement documents (SWZ) says that "
    f"the tables do not hold, or to find a tender by what it is about, call execute_sql with "
    f"SELECT rank, tender_id, notice_title, source, file, pages, text, message FROM {SEARCH}("
    f"query => '...', tender_ids => '...', max_results => 5). Write the query in the words "
    f"the documents use, mostly Polish. Quote the passage (text) with its TED number, file and "
    f"pages. If the function fails, document search is switched off: say so and answer from the "
    f"tables."
)

SAMPLE_QUESTIONS = [
    "Jakie otwarte przetargi IT zamykają się w tym miesiącu?",
    "Which open IT tenders ask for a bid deposit of at most 10,000 PLN?",
    "Ile przetargów na usługi IT opublikowano w każdym województwie w 2026 roku?",
    "What does tender 831003-2026 require from bidders?",
]

# One example per query shape the questions need, on tenders, buyers and slices the evaluation
# and tuning sets do not use. Every number over many tenders goes through MEASURE().
EXAMPLES = [
    (
        "Which tenders did Uniwersytet Warszawski publish in the first half of October 2026?",
        f"""SELECT tender_lots.publication_number AS tender_id,
  max(tender_lots.notice_title) AS title,
  max(tender_lots.buyer_label) AS buyer,
  max(tender_lots.publication_date) AS published,
  max(tender_lots.ted_url) AS ted_url
FROM {LOTS} AS tender_lots
WHERE translate(lower(tender_lots.buyer_label), 'ąćęłńóśźż', 'acelnoszz') LIKE '%uniwersytet warszawski%'
  AND tender_lots.publication_date BETWEEN '2026-10-01' AND '2026-10-15'
GROUP BY tender_lots.publication_number
ORDER BY published""",
    ),
    (
        "Which medical equipment tenders (CPV 33) published in Łódzkie in 2025 had an "
        "estimated value above 10 million PLN?",
        f"""SELECT tender_lots.publication_number AS tender_id,
  max(tender_lots.notice_title) AS title,
  max(tender_lots.buyer_label) AS buyer,
  sum(tender_lots.estimated_value_pln) FILTER (WHERE tender_lots.estimate_status = 'ok') AS estimated_value_pln
FROM {LOTS} AS tender_lots
WHERE tender_lots.cpv_division = '33'
  AND tender_lots.voivodeship = 'Łódzkie'
  AND year(tender_lots.publication_date) = 2025
GROUP BY tender_lots.publication_number
HAVING sum(tender_lots.estimated_value_pln) FILTER (WHERE tender_lots.estimate_status = 'ok') > 10000000
ORDER BY estimated_value_pln DESC""",
    ),
    (
        "Ile przetargów na sprzęt medyczny (CPV 33) opublikowano w 2025 roku w każdym "
        "województwie i jaka była ich szacunkowa wartość?",
        f"""SELECT mv_tenders.`Voivodeship`,
  MEASURE(mv_tenders.`Tenders`) AS tenders,
  MEASURE(mv_tenders.`Estimated value (PLN)`) AS estimated_value_pln,
  MEASURE(mv_tenders.`Estimates left out`) AS estimates_left_out
FROM {MV_TENDERS} AS mv_tenders
WHERE mv_tenders.`CPV division` = '33' AND mv_tenders.`Publication year` = 2025
GROUP BY mv_tenders.`Voivodeship`
ORDER BY tenders DESC""",
    ),
    (
        "Which five buyers awarded the most in medical equipment (CPV 33) in 2026?",
        f"""SELECT mv_awards.`Buyer`,
  MEASURE(mv_awards.`Awarded value (PLN)`) AS awarded_value_pln,
  MEASURE(mv_awards.`Lots in the sum`) AS lots_in_the_sum,
  MEASURE(mv_awards.`Lots left out`) AS lots_left_out
FROM {MV_AWARDS} AS mv_awards
WHERE mv_awards.`CPV division` = '33' AND mv_awards.`Award year` = 2026
GROUP BY mv_awards.`Buyer`
ORDER BY awarded_value_pln DESC
LIMIT 5""",
    ),
    (
        "Jakie wadium trzeba wnieść w przetargu 831003-2026?",
        f"""SELECT tender_requirements.publication_number AS tender_id,
  tender_requirements.lot,
  tender_requirements.applies,
  tender_requirements.amount,
  tender_requirements.currency,
  tender_requirements.description,
  tender_requirements.source,
  tender_requirements.source_document,
  tender_requirements.pages
FROM {REQS} AS tender_requirements
WHERE tender_requirements.publication_number = '831003-2026'
  AND tender_requirements.requirement = 'deposit'""",
    ),
    (
        "Compare the references required by tenders 829024-2026 and 835362-2026.",
        f"""SELECT tender_requirements.publication_number AS tender_id,
  tender_requirements.lot,
  tender_requirements.reference_count,
  tender_requirements.amount,
  tender_requirements.currency,
  tender_requirements.vat,
  tender_requirements.value_per,
  tender_requirements.years_back,
  tender_requirements.description,
  tender_requirements.source,
  tender_requirements.pages
FROM {REQS} AS tender_requirements
WHERE tender_requirements.publication_number IN ('829024-2026', '835362-2026')
  AND tender_requirements.requirement = 'references'
ORDER BY tender_id, tender_requirements.lot""",
    ),
    (
        "Jakiego obrotu wymaga przetarg o znaku ZP.271.4.4.2026?",
        f"""WITH tender AS (
  SELECT DISTINCT tender_lots.publication_number
  FROM {LOTS} AS tender_lots
  WHERE tender_lots.buyer_reference = 'ZP.271.4.4.2026'
)
SELECT tender_requirements.publication_number AS tender_id,
  tender_requirements.lot,
  tender_requirements.applies,
  tender_requirements.amount,
  tender_requirements.currency,
  tender_requirements.description,
  tender_requirements.source,
  tender_requirements.pages
FROM {REQS} AS tender_requirements
JOIN tender ON tender.publication_number = tender_requirements.publication_number
WHERE tender_requirements.requirement = 'turnover'""",
    ),
    (
        "Which open IT tenders ask for a bid deposit of at most 10,000 PLN?",
        f"""SELECT rank, tender_id, title, buyer, deadline, requirement_match, total_matches, ted_url
FROM {FUNCTIONS[0]}(cpv => '72,48', requirement => 'deposit', requirement_max_pln => 10000)""",
    ),
    (
        "Ile zamówień na dostawy udzielono w 2026 roku w trybie negocjacji z ogłoszeniem?",
        f"""SELECT MEASURE(mv_awards.`Awarded lots`) AS awarded_lots,
  MEASURE(mv_awards.`Awarded value (PLN)`) AS awarded_value_pln,
  MEASURE(mv_awards.`Lots left out`) AS lots_left_out
FROM {MV_AWARDS} AS mv_awards
WHERE mv_awards.`Contract nature` = 'supplies'
  AND mv_awards.`Procedure type` = 'neg-w-call'
  AND mv_awards.`Award year` = 2026""",
    ),
    (
        "What are the award criteria of tender 830836-2026?",
        f"""SELECT tender_requirements.publication_number AS tender_id,
  tender_requirements.lot,
  tender_requirements.description,
  tender_requirements.criterion_kind,
  tender_requirements.weight_pct,
  tender_requirements.source,
  tender_requirements.pages
FROM {REQS} AS tender_requirements
WHERE tender_requirements.publication_number = '830836-2026'
  AND tender_requirements.requirement = 'award_criterion'
ORDER BY tender_requirements.lot, tender_requirements.weight_pct DESC""",
    ),
]

# Per-column context. Hidden: identifiers and review fields that only the pipeline needs.
LOTS_COLUMNS = [
    {"column_name": c, "exclude": True}
    for c in (
        "buyer_id",
        "buyer_name",
        "buyer_nuts",
        "place_nuts",
        "estimate_check",
        "estimate_review_reason",
        "estimate_review_verdict",
    )
] + [
    {"column_name": c, "enable_format_assistance": True, "enable_entity_matching": True}
    for c in (
        "buyer_group",
        "contract_nature",
        "cpv_division_name",
        "procedure_type",
        "voivodeship",
        "voivodeship_en",
    )
]
REQS_COLUMNS = [
    {"column_name": c, "exclude": True}
    for c in ("confidence", "extracted_at", "extraction_version")
] + [
    {"column_name": "requirement", "enable_format_assistance": True, "enable_entity_matching": True}
]
MV_COLUMNS = [
    {"column_name": c, "enable_format_assistance": True, "enable_entity_matching": True}
    for c in (
        "Buyer group",
        "CPV division name",
        "Contract nature",
        "Procedure type",
        "Voivodeship",
    )
]

TABLE_DESCRIPTIONS = {
    LOTS: (
        "One row per lot of each current contract notice. Use it to list tenders, one TED number "
        "(publication_number) per tender, by buyer, place, dates, procedure and size, and to find "
        "a tender by its buyer reference. Not for totals: totals come from mv_tenders."
    ),
    REQS: (
        "Participation requirements and award criteria of a tender, one row per value: bid "
        "deposit, minimum turnover, references, certificates, joint bids, subcontracting and "
        "award criteria with their weights. source says whether it was read from the "
        "procurement documents (SWZ) or the notice; pages and quotes cite it."
    ),
}


def ident(*key: str) -> str:
    """A stable 32-hex ID from an entry's key."""
    return hashlib.md5("|".join(key).encode()).hexdigest()


def table(identifier: str, columns: list[dict], description: str | None = None) -> dict:
    out: dict = {"identifier": identifier}
    if description:
        out["description"] = [description]
    out["column_configs"] = sorted(columns, key=lambda c: c["column_name"])
    return out


def build() -> dict:
    examples = [
        {"id": ident("example", q), "question": [q], "sql": [s + "\n" for s in sql.split("\n")]}
        for q, sql in EXAMPLES
    ]
    for e in examples:
        e["sql"][-1] = e["sql"][-1].rstrip("\n")
    return {
        "version": 2,
        "config": {
            "sample_questions": sorted(
                [{"id": ident("sample", q), "question": [q]} for q in SAMPLE_QUESTIONS],
                key=lambda x: x["id"],
            )
        },
        "data_sources": {
            # Metric views go in tables too: Genie stores them there (a metric_views list
            # comes back merged into tables), so the file matches what a deploy leaves.
            "tables": sorted(
                [
                    table(LOTS, LOTS_COLUMNS, TABLE_DESCRIPTIONS[LOTS]),
                    table(REQS, REQS_COLUMNS, TABLE_DESCRIPTIONS[REQS]),
                    table(MV_AWARDS, MV_COLUMNS),
                    table(MV_TENDERS, MV_COLUMNS),
                ],
                key=lambda t: t["identifier"],
            ),
            "mcp_connections": [
                {"connection_name": "system.ai.dbsql", "guidance": SEARCH_GUIDANCE}
            ],
        },
        "instructions": {
            "text_instructions": [
                {
                    "id": ident("text"),
                    "content": [line + "\n" for line in TEXT_INSTRUCTION.split("\n")],
                }
            ],
            "example_question_sqls": sorted(examples, key=lambda x: x["id"]),
            "sql_functions": sorted(
                [{"id": ident("function", f), "identifier": f} for f in FUNCTIONS],
                key=lambda x: (x["id"], x["identifier"]),
            ),
            "join_specs": [
                {
                    "id": ident("join", LOTS, REQS),
                    "left": {"identifier": LOTS, "alias": "tender_lots"},
                    "right": {"identifier": REQS, "alias": "tender_requirements"},
                    "sql": [
                        "`tender_lots`.`publication_number` = `tender_requirements`.`publication_number`",
                        "--rt=FROM_RELATIONSHIP_TYPE_MANY_TO_MANY--",
                    ],
                }
            ],
        },
    }


def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT.name}")
