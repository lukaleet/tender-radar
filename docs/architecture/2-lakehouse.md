# Part 2: the tender data lakehouse

One catalog per medallion layer. One serverless pipeline publishes the XML to all three, and the jobs of [part 3](3-document-intelligence.md) append their AI results to logs in silver, with views over them in gold. Bronze holds the landed files, read once; silver holds the parsed notices and the logs of document extraction and fit scoring; gold holds small, query-ready tables and views for the agent, Genie and dashboards. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    ING["1 Ingest<br/>landing files, then the job"]
    PAR["3 XML parsers in the pipeline;<br/>AI Functions in the documents<br/>and fit scoring jobs"]

    subgraph P2["2 Lakehouse: the pipeline tender-radar, run by the job tender-radar-daily, and the jobs of part 3"]
        direction LR
        subgraph BR["tender_radar_bronze"]
            B1[("ted, fx, docs, profile<br/>landing Volumes")]
            B2["notices_raw, rates_raw, profile_raw<br/>Auto Loader streaming tables"]
        end
        subgraph SI["tender_radar_silver"]
            S1["tenders: eight parsed tables, quarantine,<br/>fit_score_log"]
            S2["documents: parse_log, extraction_log,<br/>notice_extraction_log; chunks (2.3)"]
            S3["review: low-confidence values (2.2)"]
        end
        subgraph GO["tender_radar_gold"]
            G1["tenders: tender_lots, tender_sections,<br/>open_tenders, awarded_lots, buyer_spend,<br/>fx_rates, company_profile, fit_scores,<br/>tender_requirements, metric views"]
            G2["agent, genie, ai, eval"]
        end
    end

    CTX["4 Context services, 7 Genie,<br/>8 evaluation"]

    ING --> B1
    B1 --> B2
    B2 --> PAR
    B1 -->|"SWZ files"| PAR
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
    WH[("tender_radar wheel<br/>data/*.csv")]
    subgraph G["tender_radar_gold.tenders"]
        CN["current_notices (private)<br/>latest version of each notice"]
        BI["buyer_identities (private)<br/>one ID and label per lead buyer"]
        RF["reference views (private)<br/>CPV names, voivodeships, buyer types,<br/>value reviews"]
        GL["tender_lots<br/>every lot, estimate status,<br/>earlier versions"]
        GT["tender_sections<br/>text of the latest contract notices"]
        GO["open_tenders"]
        GA["awarded_lots<br/>won lots, value status"]
        GS["buyer_spend"]
        GR["fx_rates<br/>one rate per currency and day"]
    end
    BL --> BR
    BF --> BX
    BR --> UDF
    UDF --> SN
    UDF -.->|"defence or MOVE form,<br/>parser crash, no date"| Q
    SN --> CN
    SN -->|"NIP, REGON, name, city"| BI
    WH --> RF
    CN -->|"contract notices"| GL
    SN -->|"sections"| GT
    GL -->|"their notices"| GT
    CN -->|"lots won, lead buyer"| GA
    RF --> GL
    RF --> GA
    BI --> GL
    BI --> GA
    GL -->|"deadline ahead, no result"| GO
    GA -->|"ok values only, per buyer ID"| GS
    BX --> GR
    GR -->|"EUR and PLN"| GL
    GR -->|"EUR and PLN"| GA
```

Measured on the backfill (1.7d): an update with 9,303 new notices took 2 minutes, one with 231,972 notices 6 minutes 32 seconds, and a full rebuild of every silver table from bronze (330,708 notices) 8 minutes 9 seconds, well within the job's 60-minute timeout.

## Design

**Catalog layout: one catalog per medallion layer, one bundle target.** Free Edition has one workspace and its user permissions cannot be varied, so there is no dev and prod split. A one-time SQL bootstrap creates the three catalogs, because the bundle's `catalogs` resource fails on Free Edition's Default Storage; the bundle declares the schemas and Volumes. The owner accepted these names on 3 December 2026.

| Catalog | Schemas | Holds |
| --- | --- | --- |
| `tender_radar_bronze` | `ted`, `fx`, `docs`, `profile` | One schema per source, each with a `landing` Volume and its Auto Loader tables: TED notices (a gzip JSON-lines file per publication date), ECB rates, hand-picked procurement documents, the company profile file |
| `tender_radar_silver` | `tenders`, `documents` | Parsed notices, lots, buyers, CPV codes and sections, and every fit scoring answer (`fit_score_log`); the documents job's logs of parses, extractions and chunks. The `review` schema for low-confidence extractions was removed on 8 December 2026 (DR-78) |
| `tender_radar_gold` | `tenders`, `agent`, `genie`, `ai`, `search`, `eval` | Fact and dimension tables, metric views, fit scores, company profile (`tenders.company_profile`); the two tool functions only; `search_documents` for the Genie Agent's Agent mode, kept apart because the UC functions MCP server exposes every function in a schema; the Prompt Registry prompts and the model service, kept out of `agent` for the same reason; the AI Search index's source `search.passages` and, while search is up, the index (DR-77); evaluation sets and results |

`tender-radar-ci` owns every schema it deploys, and owning the catalogs gives the owner no rights inside them (1.1d), so the bundle grants the owner's rights per schema (DR-43). Who may do what is in [plan.md](../plan.md#governance-and-security).

**Pipeline layers.** One pipeline, written as source files, not notebooks:

| Layer | Object | What happens | Why |
| --- | --- | --- | --- |
| Bronze | Streaming table via Auto Loader | One row per notice from the `notices.jsonl.gz` files, with the raw XML as text; file path, ingest time. Procurement documents stay as files in their Volume, which the documents job reads | Incremental: each file is read once |
| Silver | Streaming tables | Deterministic XML parsing ([part 3](3-document-intelligence.md#the-xml-parsers)) into notices, buyers, lots with their criteria, results and winners, CPV codes and text sections, the same records for both schemas (`notices.parse` picks the parser); placeholders become null and contact details stay out. Each notice is parsed once into a private table that the published tables unpack; the parsers reach the pipeline as a wheel the bundle builds. Expectations count rows that miss a field; notices no parser reads, a parser error and a notice with no publication date go to `quarantine` with the reason (DR-52) | No LLM where a parser is exact (P1); one odd notice cannot stop a day |
| Silver (AI) | Logs a job appends to | `ai_parse_document` on the SWZ files and `ai_extract` on their parses and on the requirement sections of open target tenders' notices, in the job `tender-radar-documents`, not in the pipeline; fit scoring's answers in `fit_score_log` ([part 3](3-document-intelligence.md)) | A pipeline update reads every waiting file, so it cannot keep to the daily cap, and a quota stop would fail the daily run; appending means each document is paid for once (DR-69) |
| Gold | Materialized views | Every lot of the latest contract notices (`tender_lots`, with an estimate status, `is_open`: deadline ahead, no result, and the earlier versions that change notices replaced), their text sections (`tender_sections`, which `tenders_get` reads) and the open ones (`open_tenders`, read from it, so "open" is written once); every won lot of the latest result notices (`awarded_lots`, with a value status); buyer spend (`buyer_spend`: won lots per buyer and month from `awarded_lots`, filed under the lead buyer's ID); the lead buyer of every notice as one organisation (`buyer_identities`, private: a `buyer_id` from its NIP, REGON, name and city, and a `buyer_label` that is one buyer, DR-76); exchange rates (`fx_rates`: one rate per currency and day, EUR and PLN); the company profile (`company_profile`: the Profile and References sections of the latest upload, with a version hash); and two views the jobs of part 3 create over their logs, `fit_scores` and `tender_requirements` (one row per extracted requirement, the SWZ first, DR-71). Values are converted with the rate of the publication date, and lots carry the labels the metric views group by: voivodeship, buyer type and group, CPV division name, from private reference views over CSV files in the wheel (DR-61). Every column is commented (DR-52) | Small, query-ready tables for Genie, the agent and dashboards; metric views and fit scores come from job tasks, not the pipeline |

**One pipeline, three catalogs.** Free Edition allows one active pipeline per type, so a single pipeline publishes to the bronze, silver and gold catalogs. Verified: the pipeline's default catalog takes bronze, and silver and gold tables are named `catalog.schema.table` (B2). Its private datasets are stored as hidden tables in `tender_radar_bronze.ted`. The current bundle template already follows this layout: the default Python template moved pipeline source code out of notebooks into source files ([bundle release notes](https://docs.databricks.com/aws/en/release-notes/dev-tools/bundles)).

**Quarantine.** Of the 330,708 notices landed, 37 are in quarantine: defence and public passenger transport (`MOVE`) forms of the old schema, which no parser maps (33 of January 2024, 3 of February and 1 of April). The rest are in silver.

**Rebuilding silver.** A parser fix reaches old notices with a selective full refresh, `databricks bundle run tender_radar --full-refresh file:./src/pipeline/silver/notices.py`, which resets and runs only the datasets that file defines and leaves bronze alone (1.7f). Gold is not part of that update: a normal update after it (`databricks bundle run tender_radar`) refreshes gold, and applies changed gold SQL (2.5j).

### Coverage and value status

TED publishes tenders above the EU thresholds, plus some voluntary ones; Polish below-threshold tenders are published nationally, not on TED. Analytics from this data cover TED notices only, and estimated value is not spend: "spend" means awarded value in TED result notices. The glossary Page, the metric view comments and the system prompt say so.

TED lists a notice under Poland when any of its buyers is Polish, so the data holds tenders led by a buyer seated abroad with a Polish co-buyer: OCRE's cloud framework led by GÉANT, EU bodies in Brussels, Luxembourg and Parma, Ørsted (117 current notices, 2.5m). `tender_lots` and `awarded_lots` carry the lead buyer's country, `buyer_country`, and `led_from_abroad`; sums of estimated and awarded value leave those lots out and count them as left out, and counts, the tools and search keep them (D36, DR-80). Before, they were 21% of 2024's counted estimates and 76% in CPV 72 and 48.

`awarded_lots` holds one row per award. A won lot's awarded value is the sum of its winning tenders, capped at the framework's maximum value (BT-709) when the lot results state one in the same currency: each supplier of a framework tenders for the whole scope, and no more than the maximum may be spent (DR-74). `tenders_value` keeps the sum, `framework_max_value` the maximum, and `value_basis` says which one the value is. An award that a later result notice of the same procedure publishes again, with the same lot, winners, value and contract date, is counted in the later notice only (DR-75): 1,971 lots were counted twice before (2.5i).

Some awarded values are publisher errors large enough to dominate a sum: a lost decimal point turns about 113,000 PLN into 11.3 billion, and one notice alone sums to 258 trillion PLN (1.7e). Gold flags them and never changes silver (D17): each won lot in `awarded_lots` gets a value status:

- `ok`: summed. A value up to 1 billion PLN that no rule flags (up to 100 million PLN when no rule has anything to compare it with), or one a review found plausible.
- `implausible`: worth more than 1.25 times its notice's total in the same currency (the margin lets through a value one figure states with VAT), more than 10 times its own estimate, more than 10 times its lot's lowest tender, or, with several winning tenders, more than 1.5 times its estimate (a framework that adds up every supplier's offer), or a framework with several winning tenders and neither an estimate nor a framework maximum to compare (the same error where nothing shows its size, D28); `value_check` names the rule. Or rejected by a review. A total or lowest tender of 0 or below is a placeholder and ignored (D24).
- `unreviewed`: over 1 billion PLN with no verdict yet, or over 100 million PLN with nothing a rule could compare it with (no notice total or estimate in its currency, no lowest tender, no framework maximum the tenders stay within), or a verdict of `unsure`.
- `no value`: no value is published, it is 0 or below (a placeholder, mostly -1), or its currency has no ECB rate.

The reviews are `src/tender_radar/data/awarded_value_reviews.csv`: a verdict and a short reason per lot, or `*` for every lot of a notice. A verdict covers the value it reviewed: if a parser or rule change alters the lot's value, the verdict stops applying and the lot goes back to the rules (DR-56). Claude's first pass covers the 142 lots over 1 billion PLN that the rules pass in the latest notice versions (48 plausible, 91 implausible, 3 unsure), of which the owner spot-checked 139 on 4 December 2026; the daily run adds about 5 a month. Sums count `ok` values and say how many lots they leave out (3,926 now); medians and counts sit beside every sum ([part 4](4-context-services.md#metric-views)). A recomputation written apart from gold gave every lot the same status (2.5g). `buyer_spend` sums `ok` values only, with `lots_in_sums` and `lots_left_out`; it leaves out the 2 lots whose lead buyer has neither a registration number nor a name, which `awarded_lots` and `mv_awards` keep. An award stated as a unit or monthly price (common for drugs) is too small and still summed: no rule tells it from a real small award.

Estimates have the same errors, worse: two platform test notices alone state 6,936 billion PLN (2.5f). So each lot in `tender_lots` gets an estimate status with the same meanings, from `estimated_value_reviews.csv`, and estimate sums count `ok` estimates only (DR-62). One rule fires: a lot estimate above 1.25 times its procedure's estimate in the same currency is `implausible`, as a lot cannot be worth more than its procedure (64 lots, mostly a shifted decimal point, 2.5i); `estimate_check` names it. Nothing else in a notice checks an estimate's size: the procedure's estimate is the lot's own figure, the lots' sum or missing for 120 of the 124 lots reviewed between 100 million and 1 billion PLN, and 22 of those were wrong (2.5l). So every estimate over 100 million PLN is `unreviewed` until a verdict. An estimate far above the award of the same lot is no rule, as it is as often right beside an award stated as a unit price (2.5g), so some inflated estimates below 100 million PLN stay in the sums.

**Platform services in this part of the diagram.** Delta tables with change data feed (the chunk table, for the AI Search index); Unity Catalog for governance, lineage and grants; the Lakebase project that holds the agent's state ([part 5](5-agent-and-chat-app.md#sessions-and-memory)); the MLflow 3 experiments ([part 8](8-quality-and-delivery.md)); serverless compute for everything.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| One catalog per medallion layer, one bundle target | Dev and prod targets in one workspace; one catalog with a schema per layer | [DR-06](../decisions.md#dr-06-databricks-free-edition-one-bundle-target), [DR-07](../decisions.md#dr-07-one-catalog-per-medallion-layer) |
| The bundle's single target `prod`, its root path and identities looked up by name, deployed as `tender-radar-ci` | A root path under `/Workspace/Shared`; IDs written into `databricks.yml` | [DR-42](../decisions.md#dr-42-the-bundles-target-root-path-and-identities) |
| The owner's grants per schema, from the bundle | Relying on catalog ownership | [DR-43](../decisions.md#dr-43-the-owners-grants-come-from-the-bundle) |
| Parse once into a private table, unpack, quarantine; the parsers as a wheel whose version hashes the source | An editable install of the project, which installs but does not import (1.5a) | [DR-52](../decisions.md#dr-52-the-pipeline-parse-once-unpack-quarantine-parsers-as-a-hashed-wheel) |
| AI work on documents in a job of its own, appending to logs | Streaming tables with a reset guard in the pipeline (DR-17, superseded) | [DR-69](../decisions.md#dr-69-documents-parsed-and-extracted-in-a-job-of-its-own-the-file-list-in-the-wheel) |
| Publisher errors flagged in gold, large values reviewed, sums of plausible values with the count left out | Changing or dropping values in silver; a plain ceiling; rules alone; medians alone | [DR-56](../decisions.md#dr-56-awarded-values-that-are-publisher-errors-flag-never-change-review-the-large-ones) |
| The same status and review for estimated values, every estimate over 100 million PLN reviewed, a review per notice for test notices | Summing estimates as published (7,160 billion PLN) | [DR-62](../decisions.md#dr-62-estimated-values-get-the-same-status-and-review-as-awarded-values) |
| Tenders led from abroad flagged, kept in counts and left out of sums | Keeping them in sums; dropping them; counting Poland's share; a value status of their own | [DR-80](../decisions.md#dr-80-tenders-led-from-abroad-count-as-tenders-and-sums-leave-them-out) |
| A framework's awarded value capped at its published maximum (BT-709) | Summing every supplier's tender for the whole scope; flagging the sum and leaving the lot out | [DR-74](../decisions.md#dr-74-a-frameworks-awarded-value-is-capped-at-its-maximum-value) |
| An award published again in a later notice counted once | Counting both notices; the notice UUID, which catches 36 of them | [DR-75](../decisions.md#dr-75-an-award-published-again-in-a-later-result-notice-is-counted-once) |
| A buyer ID tied from the NIP and REGON, read with their check digits, and the name and city | The digits of the identifier text (one buyer split over its numbers); the name alone (distinct buyers of one generic name joined); the national registers | [DR-76](../decisions.md#dr-76-a-buyer-is-one-organisation-an-id-from-its-nip-regon-name-and-city) |
| Reference data and reviews as CSV files in the wheel, checked by a loader with tests | A Volume upload; a hand-edited table; `VALUES` in SQL | [DR-61](../decisions.md#dr-61-reference-data-and-reviews-ship-in-the-parsers-wheel) |

## Limits and open items

- Free Edition: one active pipeline per type, serverless only. The catalogs API and the bundle's `catalogs` resource fail ("Metastore storage root URL does not exist"), so `scripts/bootstrap.sql` creates the catalogs once.
- The pipeline's event log is readable only by its owner, `tender-radar-ci`, and `pipelines list-pipeline-events` returns no event details.
- An editable install in the pipeline's `environment` installs but does not import, and the bundle's `dynamic_version` does not reach a pipeline (CLI v1.29.0), so the wheel's version carries a source hash (DR-52).
- Auto Loader with `availableNow` does not pick up files uploaded during an update; they wait for the next one.
- A full refresh is accepted on tables with `pipelines.reset.allowed = false` and leaves them as they are (0.5). No table carries the guard: the AI work it was meant for runs in a job that appends to logs (DR-69).
- Value reviews are Claude's first pass, spot-checked by the owner, not checked one by one; a new award over 1 billion PLN, or over 100 million PLN with nothing to check it against, and a new estimate over 100 million PLN stay out of sums until someone adds a verdict. A multi-supplier framework published as one result notice per supplier, or with every lot stating the same maximum, counts it more than once, and is caught only where a review finds it (about 40 million PLN left after the review of 7 December 2026, DR-74). An award that copies a wrong estimate passes the rule that compares the two; the estimate review looks at the awards of the procedures it rejects (DR-56). A Polish co-buyer's own share of a framework led from abroad is in no sum, as TED gives no share per buyer (DR-80). Copies of an award whose value or contract date was corrected count twice (DR-75). Test notices still count as tenders and lots (480 lots of the two found); only their values are left out.
- A buyer ID is tied by rules, not checked against a register (DR-76): a unit that gives its parent body's number counts for the parent; a buyer that gives no number and changes its name or city is several IDs; 96 name and city pairs whose NIPs are near even stay apart (2.5j). IDs and labels can change on any update as new notices shift a majority, so nothing outside gold should store them.

## Status and code

- Built in Phase 1: the bundle skeleton and bootstrap (1.1), the pipeline and the daily job (1.5), the backfill and the silver rebuild (1.7), the gate's count check (1.8, DR-73) in [build-plan.md](../build-plan.md#phase-1-data-foundation). In Phase 2: `tender_lots`, `awarded_lots`, the reference views and the value and estimate statuses (2.5), corrected by the accuracy review (D29: framework maximum, copies, verdicts tied to values, the procedure-estimate rule) and given a buyer ID (D30, `buyer_identities`), both deployed with a silver rebuild on 7 December 2026 (2.5k); the lead buyer's country and `led_from_abroad` (D36, 8 December 2026, 2.5m); `tender_sections`, the buyer reference and earlier versions in `tender_lots` (2.7); the AI tables come with 2.2 and 2.3 in [build-plan.md](../build-plan.md#phase-2-document-intelligence-and-search).
- Code: `src/pipeline/bronze/`, `src/pipeline/silver/notices.py`, `src/pipeline/gold/` (`reference.py` for the reference views); `src/tender_radar/reference.py` and `src/tender_radar/data/`; `scripts/bootstrap.sql` and `bootstrap.py`; `scripts/wheel_version.py`; `scripts/gate_counts.py`.
- Resources: `databricks.yml` (target, variables, the wheel artifact), `resources/schemas.yml` (12 schemas, 4 Volumes, grants), `resources/pipeline.yml` (the pipeline and the job).
- Evidence: B1 and B2 in [round 2](../spike-results.md#round-2-items-the-first-round-left-unverified-2-december-2026), 0.5 in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026), 1.1a to 1.1e, 1.5a to 1.5c and 1.7a, 1.7d to 1.7f and 1.8a in [Phase 1 findings](../spike-results.md#phase-1-findings-while-building-3-december-2026); 2.5a, 2.5b, 2.5f, 2.5i to 2.5m in [Phase 2 findings](../spike-results.md#phase-2-findings-while-building-4-december-2026).
