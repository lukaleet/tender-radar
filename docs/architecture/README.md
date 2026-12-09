# Tender Radar architecture

![Tender Radar reference architecture](../reference-architecture.png)

The reference architecture has eight numbered parts. This page gives each one in a few lines and links to its own document, then shows who uses the system, how the parts connect and who runs what. Goals, principles, Free Edition constraints, governance and the delivery plan are in [plan.md](../plan.md); why each choice was made is in [decisions.md](../decisions.md).

## The parts

**1. Ingest outside the platform.** GitHub Actions fetches each day's TED XML package, keeps the notices of Polish buyers and checks them against TED search, fetches the ECB's euro reference rates, uploads both to a `landing` Volume per source in the bronze catalog as the non-admin principal `tender-radar-ingest`, and then starts the job `tender-radar-daily`. The backfill ran the same code once on monthly packages. Procurement documents and the company profile are uploaded by hand. **Key choice:** Free Edition limits outbound internet, so fetching happens outside Databricks. [1-ingest.md](1-ingest.md)

**2. Tender data lakehouse.** One catalog per medallion layer. One pipeline fills bronze with raw files read once by Auto Loader, silver with parsed notices, and gold with every lot with an estimate status, the notice sections, open tenders, every won lot with a value status, buyer spend and exchange rates; the jobs of part 3 add to silver the AI logs of documents and fit scores, and to gold the views over them, `tender_requirements` and `fit_scores`; the metric views sit in gold too. **Key choice:** one incremental pipeline for the XML, so each notice is parsed once, and the AI work in jobs that append, so each document and notice is paid for once. [2-lakehouse.md](2-lakehouse.md)

**3. Extract-first document intelligence.** Two deterministic parsers read the XML: eForms, and the old TED schema for early 2024. A documents job runs `ai_extract` 2.1 on the requirement sections of every open target tender's notice and, after `ai_parse_document`, on the procurement documents (SWZ) loaded by hand, a capped number a day, and gold `tender_requirements` gives one row per requirement with its source, the SWZ first; `ai_prep_search` makes context-enriched chunks for the search index, and every value reaches gold with its source and confidence, as neither confidence nor a disagreement with the notice marks the wrong ones (DR-78). A job scores new notices against the company profile with `ai_query`. **Key choice:** structure at ingest, so most questions become SQL; AI work and batch scoring are jobs, not an agent. [3-document-intelligence.md](3-document-intelligence.md)

**4. Context services, governed in Unity Catalog.** A hybrid AI Search index over the chunks, two Unity Catalog table functions over gold, the metric views and a curated Genie Agent over them. They are the agent's four retrieval tools, and the Genie doors read the same objects. **Key choice:** few consolidated tools with concise outputs, no raw SQL tool, and metric views as the single source of numbers. [4-context-services.md](4-context-services.md)

**5 and 6. The agent and its chat app.** One LangGraph agent on the Agent Bricks default template, deployed by the bundle as a Databricks App that also serves the template's chat UI. The company profile and the user's memories go into context up front; tenders are filtered, searched, then read only where needed, and every claim cites a tender and section. Run state, sessions and memory live in Lakebase, and model calls go through a UC model service. **Key choice:** a single agent with just-in-time retrieval, not a multi-agent system or classic RAG, and no separate app to build. [5-agent-and-chat-app.md](5-agent-and-chat-app.md)

**7. Conversations in Genie, and dashboards.** The same questions work without the app: the Genie Agent answers from the same functions, metric views and extracted tables, and in Agent mode it also searches document text; Genie One answers across the workspace from Genie Ontology, also through its MCP server. AI/BI dashboards read the metric views. **Key choice:** every door reads the same governed definitions, so no LLM adds numbers up and the answers agree. [7-genie-and-dashboards.md](7-genie-and-dashboards.md)

**8. Quality and delivery with MLflow 3.** A fixed evaluation set compares four variants with `mlflow.genai.evaluate()` and judges: the Genie Agent (A), a classic RAG chain (B), the agent (C) and Genie One (D). One bundle with one target deploys everything as `tender-radar-ci`; pull-request checks use no secret. **Key choice:** evaluation, not opinion, decides between classic RAG and just-in-time retrieval. [8-quality-and-delivery.md](8-quality-and-delivery.md)

_Beta or Public Preview as of December 2026: Agent Bricks, managed MCP, `ai_prep_search` and app user scopes; Genie Ontology and the Genie One MCP server (`system.ai.genie_one_mcp`, since its Beta endpoint ended on 30 November 2026) are GA. Not available on Free Edition: Genie Agent volumes, managed agent memory, `vector_search()` in Genie's own SQL, Unity Gateway guardrails. The release stage and verification of every feature are in [plan.md](../plan.md#free-edition-constraints). Personal project, not an official Databricks document._

## Actors and use cases

```mermaid
flowchart LR
    BM(["Bid manager<br/>Radarek Software"])
    AN(["Analyst"])
    EX(["Expert reviewer"])
    OW(["Owner and maintainer"])
    SCH(["Schedulers<br/>GitHub Actions, Databricks jobs"])

    subgraph Doors["Three doors to the same context"]
        UC1["UC1 Find open tenders that fit us"]
        UC2["UC2 Should we bid on this tender?"]
        UC3["UC3 What exactly does the SWZ say?"]
        UC4["UC4 Market analytics: counts, values, buyers"]
        UC5["UC5 Remember my preferences"]
    end

    subgraph Ops["Operations"]
        UC6["UC6 Ingest, extract and score every day"]
        UC7["UC7 Review extractions and label answers"]
        UC8["UC8 Evaluate and release a change"]
    end

    BM --> UC1
    BM --> UC2
    BM --> UC3
    BM --> UC5
    AN --> UC4
    AN --> UC1
    EX --> UC7
    OW --> UC8
    SCH --> UC6
    SCH --> UC8
```

| Use case | Agent chat app | Genie Agent | Genie One | Parts |
| --- | --- | --- | --- | --- |
| UC1 Find open tenders that fit us | Yes: `tenders_find` with fit scores | Yes: `tenders_find` as a SQL function | Yes: from the gold tables | 1 to 4, then 5 and 6, or 7 |
| UC2 Should we bid on this tender? | Yes: profile up front, requirements, citations, verdict | Partly: extracted requirements, no profile reasoning | Partly | 3, 4, 5 and 6 |
| UC3 What exactly does the SWZ say? | Yes: `tenders_search_text`, then `tenders_get` | Agent mode only: `search_documents` through `system.ai.dbsql` | No: extracted values with source pages | 3, 4, then 5 and 6, or 7 |
| UC4 Market analytics | Yes: `tenders_analytics` asks the Genie Agent | Yes: metric views with `MEASURE()` | Yes: certified metric views | 2, 4, then 5 and 6, or 7 |
| UC5 Remember my preferences | Yes: memories loaded up front, written by `memory_update` (D10) | No | No | 5 and 6 |
| UC6 Ingest, extract and score | | | | 1 to 4 |
| UC7 Review and label | Labeling sessions in MLflow; the value review files for awarded and estimated values (DR-56) | | | 3, 8 |
| UC8 Evaluate and release | | | | 8 |

The demo case for UC2 is ZP 59/26 (TED 777986-2026, replaced by its change notice 833977-2026 on 1 December 2026; both numbers lead to it, DR-64): the expected answer is "bid in a consortium or with a partner's reference", because Radarek Software has 2 of the 3 references required ([company-profile.md](../company-profile.md)).

## How the parts connect

```mermaid
flowchart TD
    P1["1 Ingest<br/>GitHub Actions: TED and ECB to the bronze Volumes"]
    P2["2 Lakehouse<br/>bronze, silver and gold catalogs, one pipeline"]
    P3["3 Extract-first document intelligence<br/>XML parsers, AI Functions, fit scoring"]
    P4["4 Context services<br/>AI Search, UC functions, metric views, Genie Agent"]
    P5["5 and 6 Agent and chat app<br/>Agent Bricks, five tools, Lakebase state"]
    P7["7 Genie and dashboards<br/>Genie Agent, Genie One, AI/BI"]
    P8["8 Quality and delivery<br/>MLflow 3 evaluation, one bundle, CI"]

    P1 -->|"landing files, then the daily job"| P2
    P2 -->|"bronze rows, documents"| P3
    P3 -->|"silver and gold tables, chunks, fit scores"| P2
    P2 -->|"gold tables, chunks"| P4
    P4 -->|"four retrieval tools"| P5
    P4 -->|"the same functions and metric views"| P7
    P5 -->|"variant C, traces, feedback"| P8
    P7 -->|"variants A and D"| P8
    P8 -->|"a better prompt, model or tool; deploys every part"| P2
```

## Who runs what

| Part | Started by | Runs as | Writes |
| --- | --- | --- | --- |
| 1 Ingest | GitHub Actions schedule | `tender-radar-ingest`, not an admin (D14) | The `ted` and `fx` landing Volumes: notices, rates, manifests |
| 2 and 3 Pipeline | The ingest workflow, as `tender-radar-ingest` (`CAN_MANAGE_RUN` on the job `tender-radar-daily`) | `tender-radar-ci`, which deployed the pipeline | Bronze, silver and gold tables from the XML |
| 3 Documents | Each pipeline update of gold `open_tenders` (a table update trigger), as fit scoring is; an upload to a `swz/` folder is read by the next run | `tender-radar-ci` | Silver `parse_log`, `extraction_log` and `notice_extraction_log`, at most 10 SWZ files and 40 notices a day; the gold `tender_requirements` view; later `review` and chunks |
| 3 Fit scoring, 4 Semantics | Fit scoring when the pipeline updates gold `open_tenders` (a table update trigger); the index sync after the pipeline; the semantics job, and the setup script the first time, after a deploy | `tender-radar-ci`; the certify job as the owner (D12) | `fit_score_log` and the `fit_scores` view, index sync; metric views and their Domain and certification tags; the governed tag, the Domain and the Page (part 7) |
| 5 and 6 Agent | A signed-in user | The app's service principal for four tools; the user for `tenders_analytics` | Lakebase run state, checkpoints, memories; MLflow trace records |
| 7 Genie | A user in Genie | The user | Genie conversations only |
| 8 Evaluation | Weekly workflow | The owner (`run_as`, D12), in a serverless job | MLflow runs, traces, LoggedModels, labeling sessions, gold `eval` tables |
| 8 Deploy | Merge and release; until `deploy.yml` (5.1), the owner from a local profile | `tender-radar-ci` | Every bundle resource |

The grants behind each identity are in [plan.md](../plan.md#governance-and-security).

## The part documents

Each part document answers the same questions in the same order, so a reader can go straight to what they need:

1. **Where it sits:** a diagram of the part's components, with its neighbours in grey.
2. **How it runs:** the sequence of a typical run, with the identity of each step.
3. **Design:** what the part does and how, with the numbers measured in this workspace.
4. **Why this way:** each choice, what it replaced, and the decision record that holds the reasons and evidence.
5. **Limits and open items:** what Free Edition or a Beta feature does not allow, and what is not yet verified.
6. **Status and code:** the build-plan steps, the files and resources, and the spike evidence.

One fact lives in one place: a part document describes its part and links to the others, [decisions.md](../decisions.md) holds the reasons, [spike-results.md](../spike-results.md) the evidence and [build-plan.md](../build-plan.md) the work. A change to a part updates its document in the same commit as its code. The diagrams are Mermaid, which GitHub renders; names in `code` are the real table, function and tool names. `scripts/check_docs.py` checks every relative link and heading anchor in the Markdown files, and CI runs it.

## What the first version got wrong

The first canvas and legend (1 December 2026) were drawn from documentation before anything ran in the workspace. Sources for each correction are in [spike-results.md](../spike-results.md).

**Wrong from the start.** These did not need a test to spot:

| Part | The first version said | What holds |
| --- | --- | --- |
| 5 | Unity AI Gateway serves "models for agent and AI Functions" | Too broad. The gateway carries the agent's model calls. `ai_query` calls to `system.ai` model services are routed through it automatically, but only usage tracking applies to them, not rate limits, guardrails, inference tables or fallbacks ([ai_query](https://docs.databricks.com/aws/en/large-language-models/ai-query), [query model services](https://docs.databricks.com/gcp/en/ai-gateway/query-model-services-beta)). Nothing documented says the same for the task functions such as `ai_extract` |
| 8 | "Bundles deploy only when scores hold" | That clashed with the plan's own quota rule. Each deploy runs a smoke subset; the full evaluation runs weekly |
| 7 | Certified metric views, a Domain and a Page, shown as done | All three were untested for a Free Edition user when drawn; Phase 0 then confirmed all three work, applied by a setup script (0.8) |
| 2, 3 | Bronze notice PDFs feed document parsing | A TED notice PDF repeats the XML, so only procurement documents are parsed |
| 2 | Gold holds "the metric view" | Two metric views: `mv_tenders` and `mv_awards` |
| 1 | TED, buyer platforms and the profile as the only sources | ECB exchange rates were missing, though values are compared in EUR and PLN |

**Disproved by the spike** (2 December 2026):

| Part | The first version said | What the workspace showed |
| --- | --- | --- |
| 5 | The agent runs "on Agent Runtime" | `agentbricks deploy` fails: "Scale-to-zero must be enabled for this workspace tier" (A7). The bundle deploys the Agent Bricks template as a Databricks App instead (B5) |
| 4 | The agent reaches all three context services through managed MCP servers | The managed AI Search MCP tool takes only a query string, so filtered search is a small tool over the index query API (A2b, B8). The Agent Bricks Genie binding calls the Genie Conversation API (A3) |
| 6 | The chat UI "that ships with the CLI project", with sign-in carrying through | Only the default template ships a UI, and here it runs only when the bundle deploys it. Sign-in does carry through: the Genie tool ran as the signed-in user (B7, B9) |
| 8 | Variant A+: Genie with the tender PDFs attached as a Volume | Refused: `REQUIRED_MODEL_NOT_AVAILABLE` (B4). Four variants remain |
| 4, 7 | A curated Genie Agent, declared as such | It holds, with one detail: the bundle's newer `genie_agents` resource returns 404 here, so the Genie Agent is declared with `genie_spaces`. Genie Agents were formerly called Genie spaces, and the API keeps that name (A4) |
| Footer | "Genie volumes verified on"; "Unity AI Gateway not yet confirmed" | The reverse: volumes are refused, and the gateway serves 8 `system.ai` chat models, none of them Claude (A6) |

**Changed by later decisions,** not errors: one catalog per medallion layer with a `landing` Volume per source (the catalogs come from SQL, because the bundle's `catalogs` resource fails, B1); the Genie Agent and Genie One became doors for users, sharing the agent's UC functions (B12, B13); Agent Bricks and MLflow 3 became requirements, with prompts in the MLflow Prompt Registry; sessions and memory move to a new Lakebase project declared in the bundle; the demo company became the fictional Radarek Software (CPV divisions 72 and 48); a second parser covers the old TED schema; the Genie Agent searches document text in Agent mode through the dbsql MCP; the agent gained a fifth tool, `memory_update`; CI signs in as a workspace service principal that is a workspace admin; the daily upload signs in as a second, non-admin principal and starts the pipeline job; awarded values that are publisher errors are flagged in gold (D17).

## Diagram source

The image is rendered from this folder; never edit the PNG by hand.

- `reference-architecture.html`: the diagram, one page of 2560 x 1508 pixels with absolute positions, inline styles and inline SVG arrows. It has no scripts.
- `icons/`: the 27 icons it uses, as SVG files.

```bash
scripts/render_architecture.sh
```

The script runs headless Chromium, or Chrome (set `CHROME` to the binary if neither is on `PATH`), and writes `docs/reference-architecture.png` at 2560 x 1508. The page loads DM Sans from Google Fonts, so render with network access; without it the text falls back to a system font and the layout shifts. Open the PNG and check it before you commit. When a change alters what the diagram shows, update the HTML, the part summary above and the footer date together, and commit the HTML and the PNG together.

The diagram was drawn on a Claude canvas on 1 and 2 December 2026 and updated there after the verification spike. On 3 December 2026 its source and icons moved here and the canvas was retired (DR-40 in [decisions.md](../decisions.md)).

The product icons and logos belong to their owners and are used only to label the products in the diagram. Apache Spark and the Spark logo are trademarks of the Apache Software Foundation. This is a personal project, not affiliated with or endorsed by Databricks or any other owner.
