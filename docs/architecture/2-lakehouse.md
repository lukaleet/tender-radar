# Part 2: the tender data lakehouse

One catalog per medallion layer, filled by one serverless pipeline that publishes to all three. Bronze holds the landed files, read once; silver holds the parsed notices and, from Phase 2, the cited requirements and search chunks; gold holds small, query-ready tables for the agent, Genie and dashboards. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    ING["1 Ingest<br/>landing files, then the job"]
    PAR["3 Parsers and AI Functions<br/>called by the pipeline"]

    subgraph P2["2 Lakehouse: one pipeline, tender-radar, run by the job tender-radar-daily"]
        direction LR
        subgraph BR["tender_radar_bronze"]
            B1[("ted, fx, docs, profile<br/>landing Volumes")]
            B2["notices_raw, rates_raw<br/>Auto Loader streaming tables"]
        end
        subgraph SI["tender_radar_silver"]
            S1["tenders: eight parsed tables, quarantine"]
            S2["documents: parsed, extracted, chunks"]
            S3["review: low-confidence values"]
        end
        subgraph GO["tender_radar_gold"]
            G1["tenders: open_tenders, buyer_spend,<br/>fx_rates, fit_scores, metric views"]
            G2["agent, genie, ai, eval"]
        end
    end

    CTX["4 Context services, 7 Genie,<br/>8 evaluation"]

    ING --> B1
    B1 --> B2
    B2 --> PAR
    PAR --> S1
    PAR --> S2
    S2 --> S3
    S1 --> G1
    S2 --> G1
    G1 --> CTX
    G2 --> CTX

    classDef neighbour fill:#f2f2f2,stroke:#b0b0b0,color:#707070
    class ING,PAR,CTX neighbour
```

## How it runs

The job `tender-radar-daily` runs the pipeline after each upload (part 1), as `tender-radar-ci`, which deployed it. One update reads only the files that landed since the last one, parses each notice once and refreshes the gold views. XML parsing is cheap, so it covers every CPV code; AI work starts in [part 3](3-document-intelligence.md) and only for the target divisions.

```mermaid
flowchart LR
    subgraph B["tender_radar_bronze"]
        BL[("ted.landing Volume<br/>notices.jsonl.gz per date")]
        BF[("fx.landing Volume<br/>rates CSV")]
        BR["ted.notices_raw<br/>Auto Loader streaming table"]
        BX["fx.rates_raw<br/>Auto Loader streaming table"]
    end
    subgraph S["tender_radar_silver.tenders"]
        UDF["notices_parsed (private)<br/>Python UDF: notices.parse picks<br/>the eForms or TED_EXPORT parser"]
        SN["notices, buyers, lots,<br/>selection_criteria, award_criteria,<br/>winners, cpv_codes, sections"]
        Q["quarantine<br/>refused, crashed or no date"]
    end
    subgraph G["tender_radar_gold.tenders"]
        CN["current_notices (private)<br/>latest version of each notice"]
        GO["open_tenders"]
        GS["buyer_spend"]
        GR["fx_rates<br/>one rate per currency and day"]
    end
    BL --> BR
    BF --> BX
    BR --> UDF
    UDF --> SN
    UDF -.->|"defence or MOVE form,<br/>parser crash, no date"| Q
    SN --> CN
    CN -->|"deadline ahead, no result"| GO
    CN -->|"lots won, lead buyer"| GS
    BX --> GR
    GR -->|"EUR and PLN"| GO
    GR -->|"EUR and PLN"| GS
```

Measured on the backfill (1.7d): an update with 9,303 new notices took 2 minutes, one with 231,972 notices 6 minutes 32 seconds, and a full rebuild of every silver table from bronze (330,708 notices) 8 minutes 9 seconds, well within the job's 60-minute timeout.

## Design

**Catalog layout: one catalog per medallion layer, one bundle target.** Free Edition has one workspace and its user permissions cannot be varied, so there is no dev and prod split. A one-time SQL bootstrap creates the three catalogs, because the bundle's `catalogs` resource fails on Free Edition's Default Storage; the bundle declares the schemas and Volumes. The owner accepted these names on 3 December 2026.

| Catalog | Schemas | Holds |
| --- | --- | --- |
| `tender_radar_bronze` | `ted`, `fx`, `docs`, `profile` | One schema per source, each with a `landing` Volume and its Auto Loader tables: TED notices (a gzip JSON-lines file per publication date), ECB rates, hand-picked procurement documents, the company profile file |
| `tender_radar_silver` | `tenders`, `documents`, `review` | Parsed notices, lots, buyers, CPV codes and sections; AI extractions, chunks and the AI Search index; low-confidence extractions |
| `tender_radar_gold` | `tenders`, `agent`, `genie`, `ai`, `eval` | Fact and dimension tables, metric views, fit scores, company profile (`tenders.company_profile`); the two tool functions only; `search_documents` for the Genie Agent's Agent mode, kept apart because the UC functions MCP server exposes every function in a schema; the Prompt Registry prompts and the model service, kept out of `agent` for the same reason; evaluation sets and results |

`tender-radar-ci` owns every schema it deploys, and owning the catalogs gives the owner no rights inside them (1.1d), so the bundle grants the owner's rights per schema (DR-43). Who may do what is in [plan.md](../plan.md#governance-and-security).

**Pipeline layers.** One pipeline, written as source files, not notebooks:

| Layer | Object | What happens | Why |
| --- | --- | --- | --- |
| Bronze | Streaming table via Auto Loader | One row per notice from the `notices.jsonl.gz` files, with the raw XML as text; raw bytes for documents; file path, ingest time | Incremental: each file is read once |
| Silver | Streaming tables | Deterministic XML parsing ([part 3](3-document-intelligence.md#the-xml-parsers)) into notices, buyers, lots with their criteria, results and winners, CPV codes and text sections, the same records for both schemas (`notices.parse` picks the parser); placeholders become null and contact details stay out. Each notice is parsed once into a private table that the published tables unpack; the parsers reach the pipeline as a wheel the bundle builds. Expectations count rows that miss a field; notices no parser reads, a parser error and a notice with no publication date go to `quarantine` with the reason (DR-52) | No LLM where a parser is exact (P1); one odd notice cannot stop a day |
| Silver (AI) | Streaming tables | `ai_parse_document` on procurement documents, `ai_extract` on notice free text and parsed documents ([part 3](3-document-intelligence.md)) | Streaming means each document is paid for once; `pipelines.reset.allowed = false` stops a full refresh from paying again (a full refresh is not refused; it leaves these tables as they are) |
| Gold | Materialized views | Open tenders (`open_tenders`: lots of the latest contract notices with the deadline ahead and no result), requirements, buyer spend (`buyer_spend`: won lots per buyer and month, converted with the rate of the publication date and filed under the lead buyer), exchange rates (`fx_rates`: one rate per currency and day, EUR and PLN), every column commented (DR-52) | Small, query-ready tables for Genie, the agent and dashboards; metric views and fit scores come from job tasks, not the pipeline |

**One pipeline, three catalogs.** Free Edition allows one active pipeline per type, so a single pipeline publishes to the bronze, silver and gold catalogs. Verified: the pipeline's default catalog takes bronze, and silver and gold tables are named `catalog.schema.table` (B2). Its private datasets are stored as hidden tables in `tender_radar_bronze.ted`. The current bundle template already follows this layout: the default Python template moved pipeline source code out of notebooks into source files ([bundle release notes](https://docs.databricks.com/aws/en/release-notes/dev-tools/bundles)).

**Quarantine.** Of the 330,708 notices landed, 37 are in quarantine: defence and public passenger transport (`MOVE`) forms of the old schema, which no parser maps (33 of January 2024, 3 of February and 1 of April). The rest are in silver.

**Rebuilding silver.** A parser fix reaches old notices with a selective full refresh, `databricks bundle run tender_radar --full-refresh file:./src/pipeline/silver/notices.py`, which resets only the datasets that file defines and leaves bronze alone (1.7f).

### Coverage and value status

TED publishes tenders above the EU thresholds, plus some voluntary ones; Polish below-threshold tenders are published nationally, not on TED. Analytics from this data cover TED notices only, and estimated value is not spend: "spend" means awarded value in TED result notices. The glossary Page, the metric view comments and the system prompt say so.

Some awarded values are publisher errors large enough to dominate a sum: a lost decimal point turns about 113,000 PLN into 11.3 billion, and one notice alone sums to 258 trillion PLN (1.7e). Gold flags them and never changes silver (D17): each won lot gets a value status, `ok`, `implausible` (worth more than its notice's total in the same currency, or more than 10 times its own estimate or its lot's lowest tender) or `unreviewed` (over 1 billion PLN until a verdict is in the review file in the repo, about 160 lots now and 5 a month). Sums count `ok` values and those reviewed as plausible, and say how many lots they leave out; medians and counts sit beside every sum ([part 4](4-context-services.md#metric-views)). Built with the metric views in 2.5, with `buyer_spend` changed to match.

**Platform services in this part of the diagram.** Delta tables with change data feed (the chunk table, for the AI Search index); Unity Catalog for governance, lineage and grants; the Lakebase project that holds the agent's state ([part 5](5-agent-and-chat-app.md#sessions-and-memory)); the MLflow 3 experiments ([part 8](8-quality-and-delivery.md)); serverless compute for everything.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| One catalog per medallion layer, one bundle target | Dev and prod targets in one workspace; one catalog with a schema per layer | [DR-06](../decisions.md#dr-06-databricks-free-edition-one-bundle-target), [DR-07](../decisions.md#dr-07-one-catalog-per-medallion-layer) |
| The bundle's single target `prod`, its root path and identities looked up by name, deployed as `tender-radar-ci` | A root path under `/Workspace/Shared`; IDs written into `databricks.yml` | [DR-42](../decisions.md#dr-42-the-bundles-target-root-path-and-identities) |
| The owner's grants per schema, from the bundle | Relying on catalog ownership | [DR-43](../decisions.md#dr-43-the-owners-grants-come-from-the-bundle) |
| Parse once into a private table, unpack, quarantine; the parsers as a wheel whose version hashes the source | An editable install of the project, which installs but does not import (1.5a) | [DR-52](../decisions.md#dr-52-the-pipeline-parse-once-unpack-quarantine-parsers-as-a-hashed-wheel) |
| Streaming tables with a reset guard for AI work | A job with a processed-files table | [DR-17](../decisions.md#dr-17-streaming-tables-with-a-reset-guard-for-ai-work) |
| Publisher errors flagged in gold, large values reviewed, sums of plausible values with the count left out | Changing or dropping values in silver; a plain ceiling; rules alone; medians alone | [DR-56](../decisions.md#dr-56-awarded-values-that-are-publisher-errors-flag-never-change-review-the-large-ones) |

## Limits and open items

- Free Edition: one active pipeline per type, serverless only. The catalogs API and the bundle's `catalogs` resource fail ("Metastore storage root URL does not exist"), so `scripts/bootstrap.sql` creates the catalogs once.
- The pipeline's event log is readable only by its owner, `tender-radar-ci`, and `pipelines list-pipeline-events` returns no event details.
- An editable install in the pipeline's `environment` installs but does not import, and the bundle's `dynamic_version` does not reach a pipeline (CLI v1.29.0), so the wheel's version carries a source hash (DR-52).
- Auto Loader with `availableNow` does not pick up files uploaded during an update; they wait for the next one.
- A full refresh is accepted on tables with `pipelines.reset.allowed = false` and leaves them as they are (0.5); no table carries the guard until the AI tables of Phase 2.
- To build in 2.5: the value status per won lot, the review file and `buyer_spend` to match (D17).

## Status and code

- Built in Phase 1: the bundle skeleton and bootstrap (1.1), the pipeline and the daily job (1.5), the backfill and the silver rebuild (1.7) in [build-plan.md](../build-plan.md#phase-1-data-foundation). Phase 2 adds the AI tables (2.2, 2.3) and the value status (2.5) in [build-plan.md](../build-plan.md#phase-2-document-intelligence-and-search).
- Code: `src/pipeline/bronze/`, `src/pipeline/silver/notices.py`, `src/pipeline/gold/`; `scripts/bootstrap.sql` and `bootstrap.py`; `scripts/wheel_version.py`.
- Resources: `databricks.yml` (target, variables, the wheel artifact), `resources/schemas.yml` (12 schemas, 4 Volumes, grants), `resources/pipeline.yml` (the pipeline and the job).
- Evidence: B1 and B2 in [round 2](../spike-results.md#round-2-items-the-first-round-left-unverified-2-december-2026), 0.5 in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026), 1.1a to 1.1e, 1.5a to 1.5c and 1.7a, 1.7d to 1.7f in [Phase 1 findings](../spike-results.md#phase-1-findings-while-building-3-december-2026).
