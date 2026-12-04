# Tender Radar: GenAI & Context Engineering Architecture on Databricks Free Edition

Lukasz · updated 3 December 2026. This file is the source of truth: the [design doc](https://claude.ai/artifact/5Rw25fudAxRMARdvG9hVky) mirrors it (synced 3 December 2026, after the fifth spike round), and the evidence for every verified claim is in [spike-results.md](spike-results.md). Why each choice was made is in [decisions.md](decisions.md); what happens at each stage, use case by use case, is in [flows.md](flows.md).

## Summary

Tender Radar is a single-domain GenAI system over public tenders from TED, the EU's tender journal, starting with Polish buyers. It is built extract-first: deterministic parsing and AI Functions turn notices into governed tables, so most questions become SQL, not retrieval. One code-first agent then retrieves the rest just in time through a small set of tools. Every choice below uses current, non-legacy Databricks building blocks as of December 2026. Anything I could not confirm is marked as unverified and listed in Open questions.

**What it does for a user (a small company bidding on tenders):**

- Daily: scores every new notice against the company profile in batch, with no agent involved.
- On demand: answers questions such as "which open IT tenders in Silesia fit us, and what experience do they require?" with citations to the notice text.
- Analytics: answers questions such as "how much did Polish hospitals spend on imaging equipment this year?"
- In Genie: the same questions can be asked of the Genie Agent or Genie One, with no app, because all three read the same governed context.

**Headline decisions:**

| # | Decision | Main reason |
| --- | --- | --- |
| 1 | Extract-first: structure the documents at ingest | Most questions are about fields (deadline, value, requirements), which SQL answers exactly |
| 2 | Hybrid retrieval: a small context up front, the rest just in time through tools | Current context engineering guidance; tender text is long and fairly static |
| 3 | One agent plus deterministic workflows, not multi-agent | One domain; Databricks and Anthropic both advise starting simple |
| 4 | Genie Agent as the analytics tool, not an agent writing raw SQL | Grounds answers in curated semantics and keeps the main agent's context small |
| 5 | A LangGraph agent on the Agent Bricks default template, its tools, tracing and prompts declared in `agent.toml`, deployed as a Databricks App by the bundle; sessions and memory on Lakebase | Agent Bricks with MLflow 3 is the current Databricks path for code agents. `agentbricks deploy` cannot create its managed Runtime Store on Free Edition, but the template deployed by the bundle runs with its tool bindings, user auth and chat UI (spike B5 to B9). Model Serving agents, Knowledge Assistant and Supervisor are legacy |
| 6 | Measure four variants (Genie Agent, Genie One over the ontology, classic RAG, just-in-time agent) with MLflow 3 | Answers "RAG or just-in-time?" with evidence on this data |
| 7 | Everything declared in one bundle with one target, the agent app included | Reproducible and reviewable; Free Edition has one workspace, and the bundle grants the app what its `agent.toml` tools need |
| 8 | Three doors to the same context: the agent's chat app, the Genie Agent and Genie One | The same UC functions, metric views and extracted tables serve all three, so users can ask in Genie without the app, and the evaluation compares the doors |
| 9 | MLflow 3 end to end: tracing, `mlflow.genai.evaluate()` with judges, evaluation datasets, Prompt Registry, feedback and monitoring | One quality loop for every door; the MLflow 2 evaluation API is legacy |

## Design principles

Seven principles drive every later section. Each comes from a current Anthropic or Databricks source, linked in Sources.

| # | Principle | What it means here | Source |
| --- | --- | --- | --- |
| P1 | Start with the simplest system that works; add autonomy only when needed | Batch scoring is a workflow. The agent exists only for open-ended questions. | Anthropic, Building effective agents; Databricks, What is Agent Bricks |
| P2 | Context is a finite attention budget: give the model the smallest high-signal set of tokens | Short system prompt, few tools, concise tool outputs, no pre-stuffed chunks | Anthropic, Effective context engineering |
| P3 | Hybrid retrieval: some context up front for speed, the rest explored just in time | Company profile up front; tenders found and read through tools | Anthropic, Effective context engineering; Databricks DAIS 2026 Agent Bricks post |
| P4 | Structure first: semantics in Unity Catalog beat an agent guessing SQL over raw tables | Column comments, metric views and a curated Genie Agent | Databricks, managed MCP tool selection guidance; Unity Catalog semantics |
| P5 | Few, consolidated, well-described tools that return meaningful, token-efficient results | 4 retrieval tools and 1 memory tool, human-readable IDs, a concise/detailed switch, paging | Anthropic, Writing effective tools for agents |
| P6 | Isolate heavy work in clean contexts that return condensed results | Genie Agent answers analytics in its own context and returns a summary | Anthropic, Effective context engineering (sub-agents) |
| P7 | Evaluation-driven development | Every change is scored on a fixed evaluation set before it ships | Anthropic, Building effective agents; Databricks MLflow 3 evaluation |

**RAG vs just-in-time, the short answer.** Classic RAG pre-fetches chunks before inference and puts them in the prompt. Just-in-time retrieval lets the agent keep lightweight references (tender IDs) and load content through tools when it needs it. Anthropic notes the trade-off plainly: runtime exploration is slower than pre-computed retrieval, and without good tools an agent wastes context on dead ends. Its recommendation for less dynamic content such as legal or finance documents is a hybrid, which is what this design uses. Databricks takes the same direction: its DAIS 2026 Agent Bricks announcement describes retrieval as agents searching and reading data during reasoning, not the RAG apps of the past.

Just-in-time does not mean "no index". The AI Search index stays; the agent calls it as a tool, as often as it needs, instead of a fixed retrieve-then-generate step.

## Free Edition constraints

The design fits the documented Free Edition limits, but several services it relies on are Beta or preview and Free Edition availability is not stated for them. Phase 0 is a verification spike, not building; it ran in five rounds on 2 and 3 December 2026.

**Documented limits and how the design respects them** ([Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)):

| Limit | Design response |
| --- | --- |
| Serverless only; outbound internet limited to trusted domains | Ingestion runs in GitHub Actions and uploads files to a Unity Catalog Volume |
| 1 SQL warehouse, 2X-Small | Genie Agent and dashboards share it; keep gold tables small and pre-aggregated |
| 5 concurrent job tasks | Job DAG has at most 5 tasks |
| 1 active pipeline per pipeline type | One Lakeflow pipeline holds bronze, silver and gold |
| 1 AI Search endpoint, 1 search unit; no Direct Vector Access | One Delta Sync index (two only if the endpoint allows, for the chunking experiment) |
| Up to 3 apps, each stopped 24 h after start | The agent app uses 1 slot and is started before demos and smoke tests; Genie Workbench uses 1 while tuning; another project's app holds the third |
| 1 Lakebase project; managed stores must have scale-to-zero | One project, declared in the bundle with scale-to-zero on, holds agent sessions and long-term memory. The Agent Bricks managed Runtime Store breaks this rule, so `agentbricks deploy` is not used; the template's Runtime Store runs on this project instead. Suspend timeout at least 300 s and minimum size 1 CU on this tier |
| Quota exceeded → compute off for the rest of the day | AI Functions process each document once (incremental) with a daily cap; start with Polish notices in two CPV divisions (72 and 48, D6), filter with SQL before any LLM call, and run the full evaluation weekly |
| Knowledge Assistant unsupported | Not needed: it is legacy anyway |
| One workspace | One bundle target: no dev and prod copies of data, AI Function spend or apps |

**Verification status (3 December 2026).** Five spike rounds checked the tooling, the agent's packaging, the data and document path, the semantics, the Genie doors, MLflow 3 and the CI identity; evidence is in [spike-results.md](spike-results.md). Only the cost per document (0.6) still waits for billing data.

Verified in this workspace:

- Unity AI Gateway with 8 `system.ai` chat models and no Claude model. Embedding endpoints include `databricks-qwen3-embedding-0-6b`, which ranked Polish and cross-language queries correctly in a small test.
- Managed MCP servers for UC functions, a Genie Agent and an AI Search index (query string only, no filters), and the Genie One MCP server.
- AI Search from a bundle: a STANDARD endpoint and a Delta Sync `HYBRID` index with managed embeddings; filtered hybrid queries through the REST API.
- Genie Agents from a bundle with the `genie_spaces` resource. Genie Agents were formerly called Genie spaces; the API paths (`/api/2.0/genie/spaces`), the `space_id` field, the CLI's `genie` commands and the bundle's `genie_spaces` resource keep the old name. The newer `genie_agents` resource calls `POST /api/2.0/genie/agents`, which returns 404 here and which the docs do not describe.
- Agent Bricks CLI 0.11.0: under `agentbricks deploy` the default server fails with "Scale-to-zero must be enabled for this workspace tier". Deployed by a bundle, the same default template runs with its `agent.toml` tool bindings and its chat UI; this is the chosen setup. With the project's Lakebase database as an app resource, its Runtime Store and a LangGraph checkpointer keep runs and conversations across an app restart, and the bound prompt and model service load.
- A bundle-deployed agent app: a UC function tool as the app, the Genie tool as the signed-in user (`user_api_scopes: [genie]`; the Genie message carries the caller's user ID), the filtered search tool as the app, and the default template's chat UI. Start after stop works from the CLI.
- Genie doors: a Genie Agent called a UC table function by itself to answer a tender question, and Genie One answered the same question from the silver table.
- One pipeline publishing to the three layer catalogs: default catalog for bronze, `catalog.schema.table` names for silver and gold.
- Catalogs: `CREATE CATALOG` in SQL works (Default Storage). The bundle's `catalogs` resource and the catalogs API fail: "Metastore storage root URL does not exist". Schemas and Volumes deploy from the bundle.
- ECB rates: the ECB Data API returns daily EUR/PLN as CSV from an ordinary machine (the GitHub Actions case).
- Documents: `ai_parse_document` 2.0, `ai_extract` 2.1 with page citations and `ai_prep_search` on a real Polish SWZ, in a serverless pipeline; streaming tables with `pipelines.reset.allowed = false` process each new file once and keep their rows through a full refresh.
- Semantics: a metric view (YAML 1.1, Polish synonyms) queried with `MEASURE()`, also from a SQL table function; a Domain, a Page and a certification, after which Genie One found the certified view by itself.
- MLflow 3 in a serverless job: a UC evaluation dataset, `mlflow.genai.evaluate()` with built-in and custom judges, spans uploaded, a LoggedModel linked to its traces and a labeling session.
- TED: 596 open Polish tenders in 30 days in the target divisions; search needs back-off on 429. The daily and monthly XML packages hold exactly the Polish notices that search lists, so the fetcher reads packages and checks them against search (1.2a, 1.2b).
- Genie Agent mode through `POST /api/2.0/genie/agents/{space_id}/responses`, including MCP connections on a Genie Agent (`system.ai.dbsql`, and an MCP service registered in Unity Gateway) and tool approvals.
- A workspace service principal for CI, created by the owner: OAuth M2M sign-in, upload to a Volume, bundle deploy, a serverless job and SQL; as a workspace admin it deploys a job that runs as the owner, and that job reaches Genie's MCP tools (0.19).
- Refused here: attaching a Volume to a Genie Agent (`REQUIRED_MODEL_NOT_AVAILABLE`), so variant A+ is dropped. Refused too: `vector_search()` inside Genie's own SQL (403 on the index), so Genie Chat mode answers from the extracted tables; in Agent mode text search works through the `system.ai.dbsql` MCP. Open: trace span data does not upload from the app (`Connection refused` to the workspace storage host; it does from a serverless job), and storing traces in Unity Catalog needs a preview and a region this workspace does not have.
- Not available either: Unity Gateway service policies (guardrails, including a Jailbreak check for prompt injection): no Policies tab in the UI; they are Beta and switched on from the Previews page.
- The Previews page is not available.

Phase 0, third round (3 December 2026; evidence in `spike-results.md`):

- [x] `ai_parse_document`, `ai_extract` (v2.1) and `ai_prep_search` (Beta) on sample documents. Cost per document: waiting for billing data.
- [x] `pipelines.reset.allowed = false` on AI tables: a full refresh is not refused, but the guarded tables keep their rows and nothing is paid for again.
- [x] A metric view (YAML 1.1) queried with `MEASURE()` and attached to the Genie Agent; a UC SQL function can query it.
- [x] A Domain, a Page and a certification, by script.
- [x] A Lakebase project from the bundle with scale-to-zero, reached from the bundle-deployed app with an OAuth token.
- [x] Trace span data: uploads from evaluation jobs, not from the app.
- [x] TED API sampling: Polish notices per CPV division and the share with usable requirement text (low: 22 of 50).
- [x] Agent Bricks: the Runtime Store on the project's own Lakebase survives a restart; a prompt bound from the MLflow Prompt Registry and a model bound through a UC model service both load.
- [x] Text search inside Genie: fails in Chat mode, so Genie answers from the extracted tables; works in Agent mode through an MCP connection (fourth round).
- [x] MLflow 3 on Free Edition: an evaluation dataset in Unity Catalog, `mlflow.genai.evaluate()` in a serverless job with spans uploaded, a LoggedModel version, one labeling session.

**Avoided on purpose for the agent:** the `system.ai` Beta MCPs `dbsql`, `web_search` and `sandbox`. A raw SQL tool goes against P5, and the agent needs neither web search nor a code sandbox. The Genie Agent is the exception for `dbsql`: in Agent mode it reaches document search through it (D9b). Its guidance steers Genie to `search_documents` but does not restrict it, so the tool can run any SQL the asking user may run; it widens nothing beyond that user's own grants, and Genie asks for approval once per conversation. Genie One MCP serves variant D and outside clients.

**Use everything new that is already on.** The owner's user is in the workspace `admins` group, but the Previews page is not available to it and there is no account admin, so no Preview or Beta toggle can be switched on: a feature behind a toggle is usable only if it is already on in the workspace. Databricks' [release types](https://docs.databricks.com/aws/en/release-notes/release-types) page says Beta is on by default in Premium workspaces and off in Enterprise ones, and does not say which applies to Free Edition. So Phase 0 checks what works, and every feature on the critical path has a fallback that needs no toggle.

| Feature | Release stage | In this workspace | Used for |
| --- | --- | --- | --- |
| Agent Bricks CLI and default template | Beta (its help says experimental) | 0.11.0: `agentbricks deploy` fails on the managed Runtime Store; the template deployed by a bundle runs with its tool bindings, user auth, chat UI, a Runtime Store on the project's Lakebase and the prompt and model bindings | The agent's server, tool bindings, tracing, prompt and model bindings; scaffolding, local runs and inspection |
| Managed MCP Servers | Public Preview | Verified: UC functions, Genie Agent, AI Search (query only) | `tenders_find` and `tenders_get` (the Agent Bricks UC function binding uses the UC functions server) |
| Genie API (`/api/2.0/genie/spaces`) and the `genie_spaces` bundle resource | GA | Verified; the `genie_agents` resource returns 404 | The curated Genie Agent |
| AI Search hybrid index (`index_subtype: HYBRID`) | Beta field | Verified | `tenders_search_text` |
| Genie Agent volumes | Beta | Refused here: attaching a Volume to a Genie Agent fails with `REQUIRED_MODEL_NOT_AVAILABLE` | Not used; variant A+ dropped |
| Genie Ontology | GA since 11 November 2026 | Available; empty until assets exist | Business context for Genie: certified metric views, a Domain and a glossary Page |
| Genie Agent mode and MCP connections on a Genie Agent | Agent mode API enabled here; `system.ai.dbsql` is Beta | Verified: `system.ai.dbsql` and a Unity Gateway MCP service both reached the index (0.17e, 0.17f) | Document text search in the Genie Agent, Agent mode only (D9b) |
| Genie One MCP server | Beta | Verified on; Genie One answered a tender question from the silver table | Variant D, the workspace-wide door, and asking Tender Radar from Claude or ChatGPT |
| Lakebase | Included in Free Edition, one project | Verified from the bundle with scale-to-zero (suspend at least 300 s, minimum 1 CU) | The agent's run state, sessions and long-term memory |
| Managed agent memory and agent sessions | Beta | Off, and a Free Edition user cannot switch it on | Replaced by the Lakebase project |
| `ai_prep_search` | Beta | Verified on a real SWZ and in the serverless pipeline (0.3, 0.4); table-heavy DOCX chunks run long, up to 18,900 characters | Context-enriched chunks, version pinned; fallback: chunk by section header in SQL |
| Metric views (query-time joins Beta) | Core feature | Verified (0.7): YAML 1.1 with synonyms and formats, `MEASURE()`, also inside a SQL table function | Every number the system reports |
| Document Intelligence: `ai_parse_document`, `ai_extract`, `ai_classify` | GA | Verified: `ai_parse_document` 2.0 and `ai_extract` 2.1 with citations on a real SWZ (0.3); `ai_classify` not tried | Extract-first pipeline |
| Unity AI Gateway | GA | Verified: 8 chat models | The agent's model calls |
| Unity Gateway service policies (guardrails) | Beta, a Previews toggle | Not available: no Policies tab | Not used; every `memory_update` write needs the user's approval instead (D13) |
| Genie Code | Included in Free Edition | Available | Writing pipeline code, SQL and metric view YAML faster |
| MLflow 3 GenAI: tracing, evaluation, judges, datasets, Prompt Registry | GA (some parts Beta) | Verified: evaluation datasets in UC, `evaluate()` with judges and spans in a serverless job, LoggedModel, labeling sessions, Prompt Registry; span upload from an app fails | Every quality step, for all doors |
| Declarative Automation Bundles | GA | Verified with CLI v1.29.0 | Everything, the agent app included |
| Workspace service principals and OAuth secrets | GA | Verified: created by the owner, OAuth M2M, deploys as a workspace admin (0.19) | The CI identity `tender-radar-ci` |

**Out of reach on Free Edition:** account-admin features (Genie Search, external knowledge sources and the Workday people source for Genie Ontology), GitHub OIDC federation for CI (it needs account-level setup), and Knowledge Assistant (legacy anyway).

## Architecture overview

Stage-by-stage sequence diagrams for each use case are in [flows.md](flows.md).

Data flows down through the layers. Only one door is an agent; all three doors read the same governed context.

```
Ingest:    TED XML packages and ECB rates -> GitHub Actions (daily fetch, checked against TED search, as tender-radar-ingest) -> landing Volumes in the bronze catalog
Pipeline:  Bronze (Auto Loader) -> Silver (eForms and old-schema XML parsers, checks) -> Silver AI (parse, extract, chunk) -> Gold (tables, metric views)
Context:   AI Search index (hybrid, Delta Sync) | UC table functions over gold | Genie Agent (over the metric views)
           + Daily fit scoring (incremental job with ai_query, no agent)
Doors:     Tender Radar agent: Agent Bricks template on Databricks Apps (LangGraph, 5 tools, chat UI, every claim cited)
             + run state, sessions and memory on Lakebase; model calls through a UC model service
           Genie Agent: the same functions, metric views and extracted tables, in Databricks; Agent mode also searches documents through the dbsql MCP
           Genie One: workspace-wide from Genie Ontology, also through its MCP server
Quality:   MLflow 3 (traces, mlflow.genai.evaluate with judges, Prompt Registry, feedback) over all doors; one bundle deploys it all
```

Diagram source: the architecture widget in the [design doc](https://claude.ai/artifact/5Rw25fudAxRMARdvG9hVky).

The two other agent tools, `tenders_find` and `tenders_get`, are Unity Catalog functions that read the gold tables directly. The daily fit scores land in gold, so `tenders_find` returns them without any agent work at query time.

A presentation version in the style of Databricks' published reference architectures, with official product icons, is [reference-architecture.png](reference-architecture.png), rendered from its source in [architecture/](architecture/README.md) by `scripts/render_architecture.sh`; its numbered data-flow legend is [architecture-legend.md](architecture-legend.md), which also lists what the first version got wrong. Both were updated after the spike (2 and 3 December 2026). It shows the same flow: pipeline into context services, four retrieval tool arrows into the agent, the profile up front, the Genie doors, and the evaluation of variants A, B, C and D.

## Ingestion and pipelines

TED notices arrive daily through GitHub Actions into a Volume, and one Lakeflow Spark Declarative Pipeline turns them into governed tables incrementally.

**Source: TED (Tenders Electronic Daily).** TED publishes every notice in a daily XML package, one per Official Journal S issue, and in monthly packages that bundle a month's daily ones ([TED reusers page](https://ted.europa.eu/en/simap/developers-corner-for-reusers)); the [TED Search API](https://docs.ted.europa.eu/api/latest/index.html) (v3, `api.ted.europa.eu/v3/notices/search`) answers anonymous queries. The fetcher (`ingest/`, DR-44) downloads the day's package, 15 to 20 MB with 3,500 to 4,000 notices, and keeps those with a buyer in Poland, 450 to 600 a day; the backfill reads the monthly packages, about 300 MB each, with the same code. Search gives the package's issue number and the list of the day's Polish notices, and the run checks the package against it: on 3 December 2026 both held the same 575 notices, and in January 2024 the same 9,303 (1.2a, 1.2b). The check leaves out business registration notices, which search counts under the company's country but which name no buyer, and the reader accepts the few packages that name their folder with the year (DR-54). A day therefore takes one download and about three searches, not hundreds of requests: search returned `429` at about one request a second although the published limit is 700 a minute (0.12b), and single-notice downloads (600 per IP in 6 minutes) would have taken about 50 hours for the backfill (0.12c).

**An important data caveat.** A TED notice is a structured eForms record; the full procurement documents (in Poland, the SWZ) usually live on the buyer's own e-procurement platform. I found no uniform API for those documents. The design therefore uses two corpora:

- **Notices** (all of them): structured XML. The PDF that TED renders repeats it, so it is not fetched; answers link to the notice on TED. Free-text fields in the notice (lot descriptions, notes, selection and award criteria) carry requirements for under half of open tenders: in a sample of 50, 10 had selection criteria in the notice and 12 more stated a concrete requirement in a lot note or description; the other 28 point to the procurement documents only (spike 0.13). Estimated value is in about one notice in seven.
- **Procurement documents** (a curated sample, for example 50 to 100 downloaded by hand): these exercise document parsing on real PDFs and DOCX files. Because notices so often point to them, they carry most requirement extraction. They sit on many platforms: in the sample, platformazakupowa.pl and ezamowienia.gov.pl host about half, and some 20 other platforms the rest (0.13c).

**Why GitHub Actions does the fetching.** Free Edition limits outbound internet to trusted domains, so a notebook cannot rely on reaching TED. A scheduled workflow fetches the day's notices and uploads them with the Databricks CLI into the `landing` Volume of the source's schema in the bronze catalog, for example `/Volumes/tender_radar_bronze/ted/landing/`. Each publication date gets one folder with `notices.jsonl.gz`, one notice per line with its raw XML as text, and `manifest.json`, the counts and the check, so the backfill landed as 740 date folders (1,480 files) rather than 330,708 files (DR-45). The same workflow fetches ECB reference exchange rates for ten currencies against the euro (DR-46) into `/Volumes/tender_radar_bronze/fx/landing/` for the EUR and PLN measures. This also keeps API calls out of Databricks compute quota.

**Coverage.** TED publishes tenders above the EU thresholds, plus some voluntary ones; Polish below-threshold tenders are published nationally, not on TED. Analytics from this data cover TED notices only, and estimated value is not spend: "spend" means awarded value in TED result notices. Some awarded values are publisher errors large enough to dominate a sum (a lost decimal point turns about 113,000 PLN into 11.3 billion, 1.7e); gold flags them, and sums leave them out and say how many (DR-56). The glossary Page, the metric view comments and the system prompt say so.

**History.** One backfill run, on 4 December 2026, loaded the 330,708 Polish notices published from 1 January 2024 to 3 December 2026 (DR-55, 1.7a). Sampling showed the parser is not quite eForms only from that date: January 2024 still has 4,153 Polish notices in the old TED schema (mostly award results) and February 582; from March 2024 there are fewer than 10 a month (0.13b). A second parser maps the old schema (`TED_EXPORT` R2.0.9, every 2014 standard form, with eForms codes where the Publications Office's converter has them) into the same silver tables, with a `schema_family` column, so the history from 1 January 2024 is complete (decision D7, DR-51). Only 37 defence and public passenger transport (`MOVE`) notices go to quarantine: 33 of January 2024, 3 of February and 1 of April. XML parsing is cheap, so the backfill covers all CPV codes; AI extraction runs only on open tenders in the target CPV divisions.

**Pipeline layers (one pipeline, written as source files, not notebooks, publishing to the three layer catalogs described under Governance):**

| Layer | Object | What happens | Why |
| --- | --- | --- | --- |
| Bronze | Streaming table via Auto Loader | One row per notice from the `notices.jsonl.gz` files, with the raw XML as text; raw bytes for documents; file path, ingest time | Incremental: each file is read once |
| Silver | Streaming tables | Deterministic XML parsing (`src/tender_radar/`, plain Python called from a UDF) into notices, buyers, lots with their criteria, results and winners, CPV codes and text sections, the same records for both schemas (`notices.parse` picks the parser); placeholders become null and contact details stay out (DR-50, DR-51). Each notice is parsed once into a private table that the published tables unpack; the parsers reach the pipeline as a wheel the bundle builds. Expectations count rows that miss a field; notices no parser reads, a parser error and a notice with no publication date go to `quarantine` with the reason (DR-52) | No LLM where a parser is exact (P1); one odd notice cannot stop a day |
| Silver (AI) | Streaming tables | `ai_parse_document` on procurement documents, `ai_extract` on notice free text and parsed documents (next section) | Streaming means each document is paid for once; `pipelines.reset.allowed = false` stops a full refresh from paying again (a full refresh is not refused; it leaves these tables as they are) |
| Gold | Materialized views | Open tenders (`open_tenders`: lots of the latest contract notices with the deadline ahead and no result), requirements, buyer spend (`buyer_spend`: won lots per buyer and month, summing plausible values only, DR-56), exchange rates (`fx_rates`: one rate per currency and day, EUR and PLN), every column commented (DR-52) | Small, query-ready tables for Genie, the agent and dashboards; metric views and fit scores come from job tasks, not the pipeline |

**Daily fit scoring stays a workflow.** A job step scores open notices that have no score yet with `ai_query` and a fixed prompt, and MERGEs the result into a gold table, so each notice is paid for once; a manual "rescore all" task runs when the company profile changes. It is not a materialized view, because a refresh could recompute every score. This is a well-defined task, so Databricks' design-pattern guidance and Anthropic's both point to a deterministic chain, not an agent (P1).

**One pipeline, three catalogs.** Free Edition allows one active pipeline per type, so a single pipeline publishes to the bronze, silver and gold catalogs. Verified: the pipeline's default catalog takes bronze, and silver and gold tables are named `catalog.schema.table`.

The current bundle template already follows this layout: the default Python template moved pipeline source code out of notebooks into source files ([bundle release notes](https://docs.databricks.com/aws/en/release-notes/dev-tools/bundles)).

## Extract-first document intelligence

Requirements are extracted into typed, cited columns at ingest, so the agent answers "what does this tender require?" from a table instead of from retrieved chunks. This is the biggest single accuracy lever in the design.

**Why extract first.** Questions about tenders are mostly about fields: deadline, value, minimum turnover, required references, certificates. Extracting once at ingest gives the agent exact answers it can filter and compare across thousands of tenders, which retrieval of top-k chunks cannot do. It also moves token cost out of the interactive loop into a one-off batch step (P2).

**The chain, all in SQL inside the pipeline:**

1. `ai_parse_document(content, map('version','2.0'))` turns PDFs and DOCX files into a VARIANT of typed elements (titles, section headers, tables as HTML, footnotes) with page bounding boxes. Limits: 500 pages and 100 MB per file; use `pageRange` for longer ones. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_parse_document)
2. `ai_extract(parsed, schema, map('version','2.1', ...))` fills a JSON schema. Version 2.1 adds per-field citations (bounding boxes for parsed PDFs) and confidence scores; v1 is legacy. Pin the version explicitly, and use `mode = precision` for long documents. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_extract)
3. Fields with confidence below a threshold go to a review table instead of gold.

Only procurement documents go through `ai_parse_document`. The notice PDF that TED renders repeats the XML, so parsing it would pay for text the parser already has.

**Extraction schema (first version):**

| Field | Type | Notes |
| --- | --- | --- |
| `min_annual_turnover` | number | With `currency` as an enum |
| `required_references` | array of objects | Each with `scope`, `min_value`, `years_back` |
| `required_certificates` | array of strings | For example ISO 9001, ISO 27001 |
| `wadium_amount` | number | Bid security deposit |
| `consortium_allowed` | boolean |  |
| `subcontracting_limits` | string | Free text, cited. In the spike this came back null although the SWZ allows subcontracting (0.3), so the `instructions` spell out how SWZ documents phrase it |
| `award_criteria` | array of objects | `criterion`, `weight_pct` |

The `instructions` option (up to 20,000 characters) carries domain guidance, for example how Polish SWZ documents phrase financial standing.

**What is deliberately not done.** CPV codes, buyer, country and dates come from the XML parser, not from an LLM (P1). `ai_classify` is used only for a custom label the source lacks, such as the company's own service lines.

**Validation.** The Document Parsing UI checks parse results by eye, and a labelled sample of about 30 documents measures extraction accuracy per field before the schema is trusted. The labels are written before extraction runs, and they are also the ground truth for field-lookup questions in the evaluation set.

## Retrieval design

Retrieval narrows in three steps the agent controls: filter on structured fields, hybrid-search the text, then read only the sections it needs. Only the company profile goes into context up front.

**Up front (pre-inference):** the company profile ([company-profile.md](company-profile.md): service lines, turnover, references, certificates) and a short glossary of Polish procurement terms. This is the small, always-relevant context Anthropic compares to Claude Code loading CLAUDE.md first (P3).

**Just in time, narrowing:**

1. **Filter.** Structured questions (open, in Silesia, deadline after 15 January, value above X) go to gold tables, never to vectors. The agent keeps only tender IDs and one-line summaries.
2. **Search.** Hybrid search over chunked notice and document text, restricted with metadata filters (country, CPV prefix, deadline). Hybrid matters here because tender text is full of exact identifiers (CPV codes, notice numbers, certificate names) that pure vector search misses. AI Search combines vector similarity with BM25 using Reciprocal Rank Fusion and returns at most 200 results per hybrid query ([AI Search docs](https://docs.databricks.com/aws/en/ai-search/ai-search)).
3. **Read.** `tenders_get(tender_id, sections=...)` returns only the requested sections, from one sections table that holds notice sections (from the XML) and document sections (from parsing) alike. This is progressive disclosure: the agent pays tokens for a full requirements section only after search has shown it is relevant.

**Chunking: `ai_prep_search` (Beta).** It takes `ai_parse_document` output and produces semantic chunks with two texts: `chunk_to_retrieve` (raw text shown to the model) and `chunk_to_embed` (the chunk enriched with title, section header, page and a one-sentence document summary). Embedding the enriched text while returning the raw text is the current Databricks way to give each chunk its document context. On the spike's SWZ the chunks averaged about 2,600 characters; on a table-heavy DOCX they averaged 8,500 and reached 18,900, because whole tables stay in one chunk (0.3), so chunk length is checked before indexing. The output is written to a Delta table with `chunk_id` as primary key and indexed ([ai\_prep\_search docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_prep_search)).

**Index choices:**

| Choice | Value | Why |
| --- | --- | --- |
| Index type | Delta Sync, Databricks-managed embeddings | Stays in sync with the chunk table; queries are embedded server-side |
| Embedding model | `databricks-qwen3-embedding-0-6b` | Multilingual: Polish and cross-language queries ranked correctly in the spike; the other served embedding models are English only |
| Endpoint | Standard | Supports continuous sync and column selection; storage-optimized lacks both and adds about 250 ms per query |
| Source table | Change data feed on | Required for Delta Sync on standard endpoints |
| Filter columns | `country`, `cpv_prefix`, `deadline`, `doc_type`, `tender_id` | Lets search follow step 1's filters |
| Query mode | Hybrid (`index_subtype: HYBRID`, a Beta field, verified) | Exact identifiers (see step 2) |
| Synced columns | All (no `columns_to_sync` in the bundle) | With `columns_to_sync`, CLI v1.29.0 plans to recreate the index on every redeploy |

**How the agent calls it.** Through a small custom tool, `tenders_search_text`, that calls the index query API with `query_type = HYBRID`, metadata filters from step 1 and a low `num_results`, and returns tender ID, section, page and chunk text. The managed AI Search MCP server was tested and works, but its tool takes only a query string, with no filters and no result count, so it cannot follow step 1's filters. The tool runs as the app's service principal, which needs `SELECT` on the index. In CLI v1.29.0 `vector-search-indexes query-index` fails to parse the response; the Python client and the REST API work.

**Not used, and why.** Reranking is listed as an AI Search feature but the page gives no details, so it is an experiment, not a dependency. Genie Search, which indexes Drive, Jira and Confluence for Genie One, needs an account admin, so it is out of reach and not needed here.

## Agent design

One LangGraph agent with five tools (four for retrieval, one for memory), built on the Agent Bricks default template and deployed as a Databricks App by the bundle, keeps sessions and long-term memory on the Free Edition Lakebase project. Code-based agents on Databricks Apps, built with Agent Bricks and measured with MLflow 3, are the path Databricks recommends for new agents ([legacy offerings](https://docs.databricks.com/aws/en/agents/legacy/), [Deploy agents](https://docs.databricks.com/aws/en/agents/deploy/)). Using Agent Bricks and MLflow 3 is a project requirement, and the design follows current Databricks practice wherever Free Edition allows it.

**Pattern: a single agent.** Databricks advises starting "with the least complex design that works" ([What is Agent Bricks?](https://docs.databricks.com/aws/en/agents/concepts/)), and Anthropic's Building effective agents makes the same case for workflows before agents. Tender Radar is one domain with five tools, which is the single-agent case. The analytics work still gets a clean context: the Genie Agent acts as a sub-agent that answers in its own context and returns only a condensed result (P6).

**Agent Bricks, deployed by the bundle.** The template's `DurableAgentServer` serves `/api/invocations`, the chat UI and request-user auth, and reads its tools, tracing and prompts from `agent.toml`. `agentbricks deploy` cannot ship it here: CLI 0.11.0 always creates a managed Runtime Store, which fails with "Scale-to-zero must be enabled for this workspace tier". Deployed by the bundle instead, with no Runtime Store variables, the same server falls back to an in-process store and runs with its tool bindings, on-behalf-of user auth and chat UI (spike B5 to B9). That store would drop runs on an app restart, so the bundle gives the app the project's Lakebase database as a `postgres` resource and sets the template's two Runtime Store variables; invocations and their events then survive a restart (Phase 0, 0.15). The custom server template, the earlier plan, is dropped: it refuses `agent.toml` bindings and ships no chat UI. If a later CLI release supports Free Edition, `agentbricks deploy` can take over from the bundle without changes to the graph or the tools.

**Compute stack:**

| Layer | Choice | Why |
| --- | --- | --- |
| Harness | LangGraph on the Agent Bricks default template (`agentbricks init --framework langgraph`), CLI and `databricks-agentbricks` pinned to 0.11.0 | The current Databricks path; auth helpers, tool bindings and `agentbricks dev` |
| Server | The template's `DurableAgentServer`: `/api/invocations`, the chat UI, request-user auth | Verified when the bundle deploys it |
| Run state | The template's Runtime Store on the project's Lakebase: the database as the app's `postgres` resource, plus `DATABRICKS_AGENTBRICKS_RUNTIME_STORE_LAKEBASE_ENDPOINT` and `..._SCHEMA` | Verified across an app restart (0.15); the managed Runtime Store cannot be created on Free Edition |
| Runtime | A Databricks App declared in the bundle | One bundle owns every deployed object, grants included |
| Model calls | A UC model service the bundle declares (`model_services`: a `system.ai` primary and fallback, a per-user rate limit), named in `AGENT_MODEL_SERVICE_AGENT` | Verified (0.16); destinations take UC model names, which differ from service names. See Model |
| Chat UI | The template's chat UI, served by the same app | Verified, including a signed-in browser session |
| Tracing | MLflow 3 tracing to an experiment the bundle declares, passed to the app as environment variables | Trace records verified; span upload from the app is open, from a serverless job it works |
| Prompts | System prompt in the MLflow Prompt Registry, bound with `agentbricks experimental prompts bind`; the agent loads it at the `production` alias, as the runtime does not | Versioned prompts that evaluation can compare; verified (0.16). The app needs `USE CATALOG`, and `USE SCHEMA`, `EXECUTE`, `CREATE FUNCTION` and `MANAGE` on the prompt's schema (`tender_radar_gold.ai`) |

**Tools (P5: few, consolidated, concise):**

| Tool | How it is wired | Runs as | Returns |
| --- | --- | --- | --- |
| `tenders_find` | `uc_function` binding in `agent.toml` (the runtime calls the managed UC functions MCP server); a SQL table function on gold | App service principal | Tender ID, title, buyer, deadline, value, fit score; paged, 10 per page |
| `tenders_get` | Same | App service principal | Extracted requirement fields with citations, plus raw text of the requested sections only |
| `tenders_search_text` | Local tool in `agent/tools/` over the AI Search query API: hybrid, with metadata filters | App service principal | Tender ID, section, page, chunk text; few results |
| `tenders_analytics` | `genie_agent` binding (the runtime calls the Genie Conversation API) | The signed-in user, through `user_api_scopes: [genie]` (verified) | Genie's answer and its SQL, as a short summary |
| `memory_update` | Local tool in `agent/tools/` over LangGraph's `AsyncPostgresStore` on Lakebase (D10) | App service principal, writing only the signed-in user's namespace | The fact stored or removed |

Why these four for retrieval: each maps to one step of the retrieval design, none overlaps, and the shared `tenders_` prefix namespaces them. The UC functions MCP server exposes every function in its schema, so the `agent` schema holds only these two functions. `tenders_find`, `tenders_get` and `tenders_search_text` take a `response_format` of `concise` or `detailed`; the Genie tool's interface is fixed. All return human-readable IDs and specific, actionable error messages, following Anthropic's tool-design guidance. There is no raw-SQL tool: Databricks' tool-selection guidance says curated semantics are more accurate than an agent writing SQL against raw tables.

**What the app declares.** The bundle's app resource names the source folder (the Agent Bricks project with its `agent.toml`), the environment (`AGENT_MODEL_SERVICE_AGENT`, the MLflow experiment, the index name, the Lakebase endpoint), the resources its service principal may use (the two UC functions with `EXECUTE`, the AI Search index with `SELECT`, the model service and its destination model with `EXECUTE`, the MLflow experiment with `CAN_EDIT`, the Lakebase database with `CAN_CONNECT_AND_CREATE`) and `user_api_scopes: [genie]` (Public Preview) for the Genie binding; the prompt schema's grants come from SQL. All of these were verified in spike rounds 2 and 3 (B5 to B8, 0.15, 0.16). `forward_user_access_token` is Private Preview and is not needed.

**Agent Bricks features used:**

| Feature | Command or file | In this workspace |
| --- | --- | --- |
| Scaffold | `agentbricks init --framework langgraph` | Verified |
| Tool bindings | `agentbricks tools add uc-function` and `genie-agent`, written to `agent.toml` | Verified for both, from the bundle-deployed app |
| Local runs with the chat UI | `agentbricks dev` | Phase 4 |
| Tracing | `agentbricks tracing bind`, `tracing list`, `tracing get` | Binding written by the CLI; the bundle passes the experiment to the app |
| Prompts | `agentbricks experimental prompts bind` (MLflow Prompt Registry) | Verified: it writes `agent.toml` only; the agent loads the prompt |
| Models | `agentbricks experimental models bind`, `status`, `upgrade` (compares models on the evaluation set) | `bind` and `status` verified with the bundle's model service; the bundle sets `AGENT_MODEL_SERVICE_AGENT`. `upgrade` in Phase 4 |
| Endpoint calls and load tests | `agentbricks endpoint invoke --url` | Verified against the bundle-deployed app |
| Managed sessions and memory | `agentbricks sessions`, `agentbricks memory` | Not available: they need Agent Memory Sessions |
| Deploy | `agentbricks deploy` | Not used: fails on Free Edition; the bundle deploys |

**Context management inside a conversation:**

- **System prompt at the "right altitude":** role, the three-step retrieval strategy, the citation rule, and a few canonical examples. Start minimal on the best available model, then add instructions only for failures seen in evaluation.
- **Sessions** hold the transcript of one conversation (a LangGraph Postgres checkpointer on Lakebase).
- **Clearing old tool results** keeps long sessions inside the budget. Anthropic calls this the lightest form of compaction. There is no built-in for it in the CLI templates, so it is implemented in the graph.
- **Citations are mandatory:** every claim names a tender ID and section or page, which `ai_extract` citations make possible.

**Sessions and long-term memory: the Free Edition Lakebase project.** Agent Memory Sessions is off and cannot be switched on here, so the agent uses Databricks' documented self-managed pattern on the one Lakebase project Free Edition allows: a LangGraph Postgres checkpointer holds each conversation's history, and a LangGraph Postgres store holds long-term memory keyed by user, such as "we never bid below 200,000 PLN" or "prefers answers in Polish". The project is declared in the bundle (`postgres_projects`, Beta fields) with scale-to-zero on, which Free Edition requires. The agent's app service principal connects with a short-lived OAuth token. Phase 0 verified the checkpointer: `AsyncPostgresSaver` on the app's Postgres resource, with a token from `generate_database_credential` for each new connection and its tables in their own schema (the app's role cannot create tables in `public`); a conversation resumed after an app stop and start. Databricks now labels this self-managed approach legacy next to managed memory, so the write-up should say it is a Free Edition constraint, not a preference. The company profile stays a Unity Catalog table, because the batch scoring job also reads it.

The template's long-term memory tools (`remember`, `recall`, `forget`, `list_memories`) talk only to the managed memory store, so the project writes its own over LangGraph's `AsyncPostgresStore`, one namespace per actor. Decision D10: the user's memories are loaded into the context up front with the company profile, so reading needs no tool, and one tool, `memory_update`, remembers or forgets a fact. That makes five tools, not the eight the template's set would. Decision D13: every `memory_update` call waits for the user's approval, through the template's own approval step (`HumanInTheLoopMiddleware`): the chat shows the exact call with Approve and Reject, and the pending call waits in the checkpointer. Not yet run here; 4.4 builds and tests it, with a quote check in code as the fallback (DR-39).

If Agent Memory Sessions is ever switched on, moving over means binding the managed stores with `agentbricks sessions bind` and `agentbricks memory bind` in place of the checkpointer and store; the graph and the tools stay the same.

**Model.** Chosen by evaluation from the chat models the AI Gateway serves in this workspace. On 2 December 2026 these were gemma-3-12b, gpt-oss-120b, gpt-oss-20b, llama-4-maverick, meta-llama-3-1-8b-instruct, meta-llama-3-3-70b-instruct, qwen3-next-80b-a3b-instruct and qwen35-122b-a10b, with no Claude model. The agent calls them through Unity AI Gateway (`<host>/ai-gateway/mlflow/v1`), which Databricks describes as one API for frontier, open and external models with rate limits, guardrails and usage tracking, so the model can change without code changes. The model name is always set explicitly: the scaffold's default, `system.ai.claude-sonnet-5-5`, is not served here. The binding is a UC model service the bundle declares, with a `system.ai` primary, a fallback and a per-user rate limit (0.16a), bound with `agentbricks experimental models bind`. The runtime reads only `AGENT_MODEL_SERVICE_AGENT`, so the bundle sets it to the service (0.16). `models upgrade` can then compare models on the evaluation set, and changing the service's destination needs no redeploy.

## Genie Agent and the semantic layer

One curated Genie Agent over the gold tables does three jobs: it is the analytics tool the code agent calls, a door where users ask tender questions directly, and the low-code baseline in the evaluation. Genie Agents are the official replacement for the legacy Knowledge Assistant and Supervisor Agent ([legacy offerings](https://docs.databricks.com/aws/en/agents/legacy/)). The bundle declares it with the `genie_spaces` resource from an exported `.geniespace.json`: Genie Agents were formerly called Genie spaces; the API paths (`/api/2.0/genie/spaces`), the `space_id` field, the CLI's `genie` commands and the bundle's `genie_spaces` resource keep the old name. The bundle's newer `genie_agents` resource calls `POST /api/2.0/genie/agents`, which returns 404 here.

**Semantic layer first (P4).** Genie and the agent are only as good as the metadata they read, so the gold layer carries:

- Table and column comments in plain business language (for example, what `wadium_amount` means and in which currency).
- Unity Catalog metric views as the source of every number the system reports, described in the next subsection ([metric views](https://docs.databricks.com/aws/en/uc-semantics/metric-views/)).
- Example SQL and text instructions inside the Genie Agent for the 10 to 15 most common questions.
- Genie benchmarks: a fixed question set to test the agent after each curation change.

**Metric views: the single source of truth for numbers.** Every count, value or rate that Genie, the dashboards or the agent reports comes from a Unity Catalog metric view, never from an LLM adding numbers up. Metric views are the core of Unity Catalog semantics: a measure is defined once and can be grouped by any of its dimensions ([metric views](https://docs.databricks.com/aws/en/uc-semantics/metric-views/)). That matters here for five reasons:

1. **Correct numbers.** Aggregation is deterministic SQL, so "total value of open IT tenders in Silesia" has one answer, whoever asks.
2. **One definition, every consumer.** The same metric view serves Genie Agents, AI/BI dashboards, SQL, alerts and external BI tools ([query metric views](https://docs.databricks.com/aws/en/uc-semantics/metric-views/query)).
3. **Context for agents.** Agent metadata (synonyms, display names, formats) exists to improve agent accuracy, so "przetarg", "tender" and "notice" resolve to the same thing and values show in PLN or EUR consistently.
4. **Speed on a 2X-Small warehouse.** Materialization pre-computes aggregations and the engine rewrites queries to use them.
5. **Evaluation ground truth.** Expected answers for the analytics questions in the evaluation set are computed by querying the metric view, not written by hand.

**First metric views:**

| Metric view | Grain | Dimensions | Measures |
| --- | --- | --- | --- |
| `mv_tenders` | One row per lot | country, NUTS region, buyer type, CPV division, procedure type, publication month, open or closed, fit band | tender count, lot count, total and average estimated value (EUR and PLN), open value, share of lots above the fit threshold |
| `mv_awards` | One row per awarded lot | the same, plus winner size where published and value status | awarded value of plausible lots, lots left out of it, median awarded value, bids received (average), single-bid share |

`mv_awards` uses result notices only, so it covers past tenders, not open ones. Some awarded values are publisher errors (one notice alone sums to 258 trillion PLN, 1.7e), so gold gives each won lot a value status: `ok`, `implausible` (worth more than its notice's total, or more than 10 times its own estimate or its lot's lowest tender) or `unreviewed` (over 1 billion PLN until a verdict is in the review file in the repo). The sum counts `ok` values and those reviewed as plausible, and the view gives the number of lots left out and a median beside it (DR-56). Joins are declared in the YAML (star schema over the lot fact); query-time joins are Beta, so the design avoids them. Window measures (such as a trailing 12-month value) are Experimental and need metric view YAML `version: 0.1`, while synonyms, display names and formats need `version: 1.1` (DBR 17.3+), so v1 uses 1.1 without window measures, and Genie answers "last 12 months" with a date filter. Metric views are not a bundle resource type, so a job SQL task applies their YAML.

**How it is queried.** Every measure goes through `MEASURE()` and `SELECT *` is not allowed. The Genie Agent and dashboards handle that themselves. The code agent reaches metric views through the Genie tool (`tenders_analytics`). Phase 0 showed that a Unity Catalog SQL function can query a metric view (0.7), so a deterministic `tenders_metric` function is an experiment worth scoring against the Genie tool, but it is not a sixth tool by default.

**Genie Ontology: the metric views become modeled knowledge.** Genie Ontology (GA since 11 November 2026, available in this workspace) is the context layer that Genie One and Genie Code search. It combines modeled knowledge, curated in Unity Catalog semantics (metric views, domains, Pages, certification), with learned knowledge that Genie extracts from metric views, dashboards, queries and Genie Agents, and it ranks modeled knowledge higher ([Genie Ontology](https://docs.databricks.com/aws/en/genie/genie-ontology/)). It starts empty and fills as assets appear. Three small additions turn Tender Radar's definitions into modeled knowledge:

1. Certify `mv_tenders`, `mv_awards` and the gold tables they read.
2. Create a Unity Catalog Domain "Public procurement" holding the metric views and the gold tables (assets join by carrying its governed tag, verified for tables and views); whether the Genie Agent can join is untested.
3. Write a Page "Tender Radar glossary" that defines CPV code, lot, procedure type, award criteria, EU thresholds and the fit score, and links to the metric views.

All three work here (Phase 0, 0.8). Certification is the `system.certification_status` tag; the Domain needs a governed tag first, and assets join it by carrying that tag; Pages are created through `/api/2.0/knowledge/pages`. None is a bundle resource, so a setup script applies them after each deploy. In the spike, Genie One then answered with no table named: it found the certified metric view and cited the Page.

Snippets follow Unity Catalog permissions and cannot be edited directly, so a wrong snippet is fixed in its source asset or overridden by a modeled definition. Unity Catalog Metrics as a separate product is not relied on; plain metric views carry the numbers.

**Genie Agent volumes:** refused in this workspace. Attaching the tender PDF Volume to a Genie Agent fails with `REQUIRED_MODEL_NOT_AVAILABLE`, and an agent created anyway answers from its tables only. Variant A+ (Genie with documents) is dropped.

**Tuning tool: Genie Workbench (optional).** [Genie Workbench](https://github.com/databricks-solutions/databricks-genie-workbench) is an open-source tool from databricks-solutions for creating, scoring and optimizing Genie Agents: it drafts an agent from requirements and Unity Catalog tables, scores it with a rule-based "IQ scan", and tunes it against benchmark questions with an Auto-Optimize pipeline. It is worth using in Phase 3 because the Genie Agent is both baseline A and the analytics tool of variant C, so improving it lifts both. How it fits Free Edition:

- It runs only as a Databricks App, so it takes one of the 3 app slots. Start it only while tuning; Free Edition stops apps after 24 hours anyway.
- Run it without Lakebase. Lakebase is optional for it (history and sessions then live in memory), and the single Lakebase project is reserved for agent sessions and memory.
- The installer needs roughly workspace-admin rights; the owner is in the workspace `admins` group (verified), but the installer itself is untested here.
- Databricks support does not cover it; issues go to GitHub on a best-effort basis. It is tooling, never a runtime dependency.

**Guard against overfitting.** Auto-Optimize tunes against benchmark questions. If those overlap the evaluation set, variant A's score is inflated. Tune on a separate set of about 30 questions, and keep the frozen evaluation set held out, as P7 requires.

**Genie One: a variant and an outside door, not the agent's analytics tool.** The Genie One MCP server (`system.ai.genie_one_mcp`, Beta, verified on) answers natural-language questions across the whole workspace through Chat in Genie One, grounded in Genie Ontology ([Genie One MCP server](https://docs.databricks.com/aws/en/agents/mcp-tools/genie-mcp)). The agent keeps the curated Genie Agent as `tenders_analytics`: its scope is one domain, Genie Workbench tunes it, and its answers are easy to evaluate. Genie One is used twice instead: as evaluation variant D, and as the way to ask Tender Radar from Claude or ChatGPT through Databricks' Genie plugins, which use default OAuth apps. It is billed as Chat in Genie One, so it runs in the weekly evaluation and in demos, not on every request.

**Conversations in Genie, without the app.** Users can ask the same tender questions in Genie, and both Genie doors read the context layer the agent uses:

- **Genie Agent.** The Genie Agent lists `tenders_find` and `tenders_get` as SQL functions (`instructions.sql_functions` in the `.geniespace.json`), next to the metric views and the tables of extracted requirements with their citations. Genie chooses a function from its comment: in the spike it answered "IT services tenders in Poland" by calling a UC table function on its own (B12); a scalar function was ignored. It cannot read the PDFs (B4), but extract-first already puts their content in tables. Text search depends on the mode. In Chat mode Genie answers from the extracted tables, which carry the source page of each value (D9): a UC table function over the `vector_search()` SQL function gets 403 on the index inside Genie's own SQL (0.17). In Agent mode the Genie Agent also searches document text (D9b): the Databricks-provided `system.ai.dbsql` MCP is listed in `data_sources.mcp_connections`, and its guidance tells Genie to call one governed table function, `tender_radar_gold.genie.search_documents`, which wraps `vector_search()` with filters. Through the MCP the SQL runs with the user's own permissions, so the 403 does not occur; Genie asks the user to approve the tool once per conversation (0.17e). MCP tools never run in Chat mode or for service principals. Registering the managed AI Search MCP as an MCP service also worked (0.17f), but it stores a token, has no filters and is documented as unsupported, so it stays an alternative on file.
- **Genie One.** Answers across the workspace from Genie Ontology; in the spike it answered the same question from the silver table with a link to its source (B13). Certified metric views, the Domain and the glossary Page make it more reliable, and Claude or ChatGPT reach it through the Genie One MCP server.

The agent remains the door for answers that need the company profile, cited document text and several steps. The evaluation scores the Genie Agent (A) and Genie One (D) on the same questions, so the write-up can say which door suits which kind of question.

## Evaluation and observability

Four variants answer the same fixed question set and are scored with MLflow 3 on quality, latency and cost; the winner ships, and the same scorers then monitor production traffic. Two of the variants are the Genie doors, so the evaluation also tells users which door to use. The MLflow 2 Agent Evaluation API is legacy; the current entry point is `mlflow.genai.evaluate()` ([migration guide](https://docs.databricks.com/aws/en/mlflow3/genai/agent-eval-migration)).

**MLflow 3 practices** (all through `mlflow.genai`):

| Practice | How | Status |
| --- | --- | --- |
| Tracing | Agent Bricks tracing to the experiment the bundle declares; evaluation runs traced in their job | Trace records verified; span upload from the app fails (B10), from a serverless job it works (0.18) |
| Evaluation | `mlflow.genai.evaluate()` with built-in judges and code scorers, one run per variant | Verified in a serverless job with Correctness, Guidelines, a `make_judge` and a code scorer (0.18); one run per variant in Phase 3 |
| Evaluation dataset | The frozen set as an MLflow evaluation dataset backed by a table in `tender_radar_gold.eval` | Verified (0.18) |
| Prompt Registry | The system prompt and judge guidelines versioned in Unity Catalog; the agent's prompt bound in `agent.toml` | Verified (0.16) |
| Version tracking | Each deploy recorded as an MLflow LoggedModel for its git commit, so traces and scores link to code | Verified: `create_external_model` and `set_active_model` linked traces (0.18) |
| Human feedback | MLflow feedback on traces from the chat app; expert review through labeling sessions | Labeling session verified (0.18); feedback from the chat app in Phase 4 |
| Monitoring | Registered scorers on sampled production traces | Waits for span upload from the app |
| Judge alignment, prompt optimization | MemAlign; `optimize_prompts()` | Optional, after Phase 4 |

**The experiment:**

| Variant | How it works | What it tests |
| --- | --- | --- |
| A. Genie only | Genie Agent on the gold tables and metric views | How far curated semantics go with no code |
| B. Classic RAG | Fixed chain: one hybrid search, top-k chunks into the prompt, one answer | The pre-inference retrieval baseline |
| C. Just-in-time agent | The agent from the previous section | Whether tool-driven narrowing beats B, and at what cost |
| D. Genie One over the ontology | The same questions sent to the Genie One MCP server | Whether workspace-wide ontology context matches a curated Genie Agent |

**Variant D: Genie One over the ontology.** If D scores close to A, the ontology work (certified metric views, the Domain and the glossary Page) carries the answers without a curated Genie Agent; if not, the curated Genie Agent earns its place. Either result is worth reporting.

Variant B is a deliberate deterministic chain, the classic RAG baseline. Comparing it with C on the same data is the most useful finding the project can produce.

**Evaluation set (about 80 questions, written before building variant C):**

- Field lookups: "What is the bid deposit for tender X?"
- Filtered discovery: "Open IT tenders in Silesia over 500,000 PLN closing in January."
- Cross-document comparison: "Which of these three tenders has the lightest experience requirements?"
- Analytics: "Total value of hospital imaging tenders in Poland in 2026."
- Unanswerable: questions the data cannot answer, where the right answer is to say so.

Each row carries `expectations` (expected facts and, where relevant, expected tool calls). Expected facts for field lookups come from the hand-labelled documents, not from gold, so extraction errors count against the system.

**Scorers** ([built-in judges](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor/concepts/judges/)):

| Scorer | Kind | Why |
| --- | --- | --- |
| `Correctness` | Built-in judge, needs expectations | Did it get the facts right |
| `RetrievalGroundedness` | Built-in judge | Is the answer supported by retrieved context (hallucination check) |
| `RetrievalRelevance` | Built-in judge | Did retrieval return relevant content |
| `ToolCallCorrectness`, `ToolCallEfficiency` | Built-in judges | Right tools, right arguments, no wasted calls (variant C) |
| `Guidelines` | Built-in judge | "Every claim cites a tender ID and section", "answers in the user's language" |
| Citation check | Code-based scorer | Cited tender IDs exist and contain the cited field |
| Tokens, latency, cost | From traces | The just-in-time trade-off made visible |

Multi-turn judges (such as `ConversationCompleteness`) score whole sessions once the agent is conversational. Judges run on a `system.ai` model (`databricks:/system.ai.gpt-oss-120b` worked, 0.18), as no Claude model is served here.

**Loop:** trace everything (to the MLflow experiment the bundle declares for the app), read failing traces, fix prompt, tools or data, rerun the set. Anthropic's tool-design guidance recommends exactly this: realistic multi-step tasks with verifiable outcomes, tracking accuracy, tool calls, tokens and errors, with a held-out set against overfitting.

**Where variant C is scored.** User-auth tools run as whoever calls the endpoint: called with the owner's OAuth token, the Genie tool ran as the owner. CI calling the endpoint would run it as CI's service principal (untested), and trace span data does not upload from the app, so CI does not score C through the endpoint. C is scored in process: a serverless evaluation job calls the graph directly with the owner's credentials, so its traces come from job compute (spans upload from there, 0.18). CI deploys that job with `run_as` set to the owner, which needs `tender-radar-ci` to be a workspace admin (D12); a job deployed that way reached Genie's MCP tools as the owner (0.19h), while the same job run as the principal got none (0.19i). Deploys run a smoke subset of about 10 questions that need only app-auth tools; the full set and all variants run weekly, as the quota rules require.

**Production monitoring:** the same scorers run on a sample of live traces once span data uploads from the app; until then, monitoring reads trace records (latency, status) only. Feedback from the chat app is logged as MLflow feedback and reviewed weekly; useful cases join the evaluation set.

## Governance and security

Every data asset, tool and agent is a Unity Catalog object with least-privilege grants, and the agent acts either as its own service principal or as the requesting user, chosen per tool.

**Catalog layout: one catalog per medallion layer, one bundle target.** Free Edition has one workspace and its user permissions cannot be varied, so there is no dev and prod split. A one-time SQL bootstrap creates the three catalogs, because the bundle's `catalogs` resource fails on Free Edition's Default Storage; the bundle declares the schemas and Volumes. The owner accepted these names on 3 December 2026.

| Catalog | Schemas | Holds |
| --- | --- | --- |
| `tender_radar_bronze` | `ted`, `fx`, `docs`, `profile` | One schema per source, each with a `landing` Volume and its Auto Loader tables: TED notices (a gzip JSON-lines file per publication date), ECB rates, hand-picked procurement documents, the company profile file |
| `tender_radar_silver` | `tenders`, `documents`, `review` | Parsed notices, lots, buyers, CPV codes and sections; AI extractions, chunks and the AI Search index; low-confidence extractions |
| `tender_radar_gold` | `tenders`, `agent`, `genie`, `ai`, `eval` | Fact and dimension tables, metric views, fit scores, company profile (`tenders.company_profile`); the two tool functions only; `search_documents` for the Genie Agent's Agent mode, kept apart because the UC functions MCP server exposes every function in a schema; the Prompt Registry prompts and the model service, kept out of `agent` for the same reason; evaluation sets and results |

**Identities and auth modes:**

| Identity | Used for | Grants |
| --- | --- | --- |
| Agent's app service principal | `tenders_find`, `tenders_get`, `tenders_search_text`, `memory_update`; model calls; loading the prompt; run state | `EXECUTE` on the `agent` functions; `SELECT` on the index and the gold tables they read; `EXECUTE` on the model service and its destination model; `CAN_CONNECT_AND_CREATE` on the Lakebase database; declared in the bundle. The prompt schema grants (`USE SCHEMA`, `EXECUTE`, `CREATE FUNCTION`, `MANAGE`) come from SQL (0.16) |
| Requesting user (on behalf of) | Genie tool | The user's own grants; also `CAN RUN` on the Genie Agent |
| Genie Agent and Genie One users | Asking in Genie directly | Their own grants: `CAN RUN` on the Genie Agent, `EXECUTE` on the two functions, `SELECT` on the tables behind them; for Agent mode text search, `EXECUTE` on `system.ai.dbsql` and `search_documents` and `SELECT` on the index |
| The owner (a person) | Browsing the data, hand uploads (procurement documents, the company profile), the evaluation job (`run_as`, D12), Genie | From the bundle, per schema (DR-43): `USE SCHEMA`, `SELECT`, `EXECUTE` and `READ VOLUME` everywhere; `WRITE VOLUME` on the bronze `docs` and `profile` Volumes; `CREATE TABLE` and `MODIFY` on gold `eval`. Owning the catalogs gives no rights inside schemas that `tender-radar-ci` owns (1.1d) |
| CI identity: the workspace service principal `tender-radar-ci` (D11) | Bundle and agent deployment, the setup script, from GitHub Actions with OAuth M2M | Default `workspace-access` and `databricks-sql-access`; `USE CATALOG` and `CREATE SCHEMA` on the three catalogs; it owns what the bundle creates. A member of the workspace `admins` group (D12), so the evaluation job can run as the owner; every job sets `run_as` explicitly |
| Upload identity: the workspace service principal `tender-radar-ingest` (D14) | The daily upload to the `ted` and `fx` landing Volumes, from GitHub Actions with OAuth M2M; from 1.5, starting the pipeline job | Default `workspace-access` and `databricks-sql-access`; `USE CATALOG` on bronze (bootstrap); `USE SCHEMA` on `ted` and `fx` and `READ VOLUME`, `WRITE VOLUME` on their landing Volumes, and `CAN_MANAGE_RUN` on the job `tender-radar-daily` (bundle). Not an admin, and refused everywhere else (1.3d) |

Two details matter here. The bundle grants the app what its tools need; the tables behind the Genie Agent are reached with each user's own Unity Catalog grants, not the app's. And user-auth tools run as whoever calls the endpoint, so a CI caller would see Genie with its service principal's grants; tests that call the endpoint from CI use app-auth tools only (see Evaluation).

**Why user auth for Genie.** Running as the person asking, the Unity Catalog permissions of that person decide what analytics they see. That is the governed default for business data even in a one-user project, and it shows the on-behalf-of pattern to a reviewer.

**Guardrails in data, not only in prompts:** the agent has no raw SQL, and its only write tool, `memory_update`, writes the signed-in user's own memory namespace in Lakebase and nothing in Unity Catalog, so prompt injection inside a tender PDF cannot change governed data or reach other tables. Tool outputs are treated as data in the system prompt, and `memory_update` writes nothing until the user approves the exact text in the chat (D13), so instructions planted in a document cannot become a memory on their own; the evaluation set includes a document with injected instructions and counts any write the agent proposes after it, and a user can ask to see or forget what it holds. Unity Gateway's guardrails, including its prompt-injection check, are not available here.

## Repo layout and CI/CD

One repository and one Declarative Automation Bundle with one target: data, search, the Genie Agent, the Lakebase project and the agent app. GitHub Actions validates, tests and deploys it.

```
tender-radar/
├── databricks.yml              # bundle: one target, variables
├── resources/                  # schemas, Volumes, pipeline, jobs, AI Search, Genie Agent, Lakebase project, model service, experiments, agent app
├── src/
│   ├── tender_radar/           # notice parsers (eForms, old schema): plain Python the pipeline calls, tested in tests/
│   ├── pipeline/               # bronze/silver/gold as .py/.sql source files
│   ├── sql/agent_tools/        # UC table functions: tenders_find, tenders_get
│   ├── sql/genie/              # search_documents, for the Genie Agent's Agent mode
│   └── semantics/              # table comments, metric view YAML, Genie Agent JSON
├── agent/                      # created by `agentbricks init --framework langgraph` (default template)
│   └── ...                     # agent.toml (tools, tracing, prompts), graph, local search and memory tools, Lakebase checkpointer and store, chat UI, tests
├── eval/                       # evaluation set, labels, scorers, run_eval.py
├── ingest/                     # TED and ECB fetcher run by GitHub Actions
├── tests/                      # unit tests for src/ (the parsers), with redacted fixtures
├── scripts/                    # bootstrap.sql and its runner bootstrap.py (catalogs, the two principals' catalog grants; the owner runs it once), setup script (tags, Domain, Page, prompt grants), render_architecture.sh (the diagram)
└── .github/workflows/          # ingest.yml (daily), ci.yml (PR), deploy.yml (main), eval.yml (weekly)
```

**Why one bundle for everything.** Bundles declare schemas, Volumes, pipelines, jobs, AI Search endpoints and indexes, Genie Agents (`genie_spaces`), Lakebase projects, model services and apps (checked against the v1.29.0 bundle schema; all deployed in the spike). Catalogs are the exception: the `catalogs` resource fails here, so `scripts/bootstrap.sql` creates them once before the first deploy. Certification tags, the Domain and the Page are not bundle resources either; a setup script applies them after deploy. The agent was meant to be the exception, deployed by `agentbricks deploy`, but that fails on Free Edition, so the bundle deploys the same Agent Bricks project: `agent.toml` declares the tools, tracing and prompts, and the bundle declares the app's identity, grants, user scopes and environment.

**Workflows:**

| Workflow | Trigger | Steps |
| --- | --- | --- |
| `ingest.yml` | Daily schedule, as `tender-radar-ingest` | Fetch the TED packages of the seven publication dates before today that have not landed, and the ECB rates (`python -m ingest`); make the date folders and upload to the landing Volumes, the manifest last (`fs cp` creates no folders, 0.19c); run the job `tender-radar-daily` (the pipeline, as `tender-radar-ci`) and wait for it, so a failed update fails the run (DR-52); a failed check against search fails the run after the upload (DR-47) |
| `ci.yml` | Pull request, push to `develop` and `main` | ruff, unit tests (parsers, tool functions), the parsers' wheel, the bundle files against the CLI's JSON schema and the workflow files against GitHub's; no secret, as the full `databricks bundle validate` needs a sign-in and runs before each deploy (DR-53) |
| `deploy.yml` | Merge to main | `databricks bundle deploy`, the setup script, start the agent app if it is stopped, then the smoke evaluation; fail if scores drop below the last release |
| `eval.yml` | Weekly schedule | Runs the evaluation job (`run_as` the owner, D12): all variants, C scored in process |

`deploy.yml` and `eval.yml` sign in as `tender-radar-ci`; `ingest.yml` signs in as `tender-radar-ingest` (D14); `ci.yml` signs in to nothing (D15).

**CI authentication.** Free Edition has no account console or account-level APIs, and GitHub OIDC federation needs a service principal in the account with a federation policy, so secretless CI is not possible here. CI uses a workspace service principal with an OAuth secret instead. Phase 0 round 5 settled it (D11, 0.19): the owner, a workspace admin, created the service principal `tender-radar-ci` with `databricks service-principals create` and an OAuth secret with `service-principal-secrets-proxy create --lifetime`; with OAuth M2M it uploaded to a Volume, deployed a bundle, ran a serverless job and ran SQL. GitHub stores the secret; it is rotated before it expires. A non-admin principal can set a job's `run_as` only to itself, and as itself it gets none of Genie's MCP tools (0.19e, 0.19i). The weekly evaluation needs the owner's identity, so the principal is a workspace admin and the evaluation job runs as the owner; from there it reached Genie's MCP tool and approved it from code (D12, 0.19g, 0.19h). The principal then holds the owner's power, so its secret is short-lived and sits in a GitHub environment only the deploy and evaluation workflows use, from when the first of them is built; until then deploys run from the owner's local profile of the principal, and pull-request CI uses no secret (D15, DR-53). The daily upload needs none of that power, so it signs in as a second workspace service principal, `tender-radar-ingest`, which is not an admin and may only write the `ted` and `fx` landing Volumes. Its 90-day secret lives only in the GitHub environment `ingest`, which only `main` can use (D14, 1.3d). Whether the principal also exists at account level cannot be seen without an account console. The write-up can contrast this with the secretless setup a full account allows.

## Delivery plan

Six phases, each closed by a gate; the agent comes only after the data, the evaluation set and two simpler baselines exist.

The evaluation set is written before the agent is built.

| Phase | Work | Gate |
| --- | --- | --- |
| 0. Verification spike | Five rounds on 2 and 3 December 2026 (tooling, packaging, data and documents, semantics, Genie doors, MLflow 3, CI identity); only the cost per document waits for billing data | Every check passes or has a chosen fallback |
| 1. Data foundation | TED fetcher, Volumes, pipeline from bronze to gold with both XML parsers, bundle and CI as `tender-radar-ci`, the daily upload as `tender-radar-ingest` | A week of green daily runs |
| 2. Document intelligence and search | ai_parse_document, ai_extract v2.1, ai_prep_search, AI Search index, metric views, Domain and glossary Page | Per-field extraction accuracy measured on 30 labelled documents |
| 3. Evaluation set and baselines | About 80 questions as an MLflow evaluation dataset; tune the Genie Agent (A) with the tool functions; build the RAG chain (B); score A, B and Genie One (D) | Evaluation set frozen; A tuned on separate questions; A, B and D scored |
| 4. Just-in-time agent | Agent Bricks project: three tool bindings and two local tools (search and memory), chat UI, prompt in the Prompt Registry, Lakebase sessions and memory, bundle deploy, variant C scored in process | C compared with the baselines on quality, latency and cost; winner chosen |
| 5. Ship and write up | Smoke evaluation per deploy, weekly full evaluation, MLflow monitoring and feedback, write-up of the RAG vs just-in-time results and of which door suits which question | |

The order follows P1 and P7: if the Genie Agent or the classic RAG chain already answers the evaluation set well, the just-in-time agent has to earn its extra latency and cost, and the write-up says so either way.

## Open questions and unverified items

These are the points the docs did not settle. Each is resolved by the Phase 0 spike or by the evaluation, not by guessing.

| Item | Why it is open | How to settle it |
| --- | --- | --- |
| Agent server | `agentbricks deploy` of the default server fails | Settled: the Agent Bricks default template, deployed by the bundle (owner, 2 December 2026; spike B5 to B9) |
| Durable run state | The in-process Runtime Store drops runs on an app restart | Settled: the template's Runtime Store on the project's own Lakebase (0.15) |
| Agent Bricks prompt and model bindings | Experimental CLI commands; a model binding needs a UC model service | Settled: both load; the bundle sets the model variable and the prompt grants, and the agent loads the prompt (0.16) |
| Text search inside Genie | Genie reads tables and functions, not the index | Settled: `vector_search()` fails with 403 inside Genie's own SQL (0.17), so Chat mode and Genie One answer from the extracted tables with their source pages (D9); Agent mode searches through the `system.ai.dbsql` MCP (D9b, 0.17e) |
| MLflow 3 datasets, version tracking and labeling on Free Edition | Not tried | Settled: all work from a serverless job (0.18) |
| Managed sessions and memory on Free Edition | Beta, enabled from the Previews page | Settled: not on, and the Previews page is not available; sessions and memory use a Lakebase project |
| Managed MCP Servers preview | Public Preview | Settled: verified for UC functions, a Genie Agent and AI Search (query only) |
| Search tool | The managed AI Search MCP tool takes no filters | Settled: a custom tool over the index query API |
| Which LLMs Free Edition serves, and whether Unity AI Gateway fronts them | Not stated | Settled: the gateway serves 8 chat models, no Claude model |
| Genie tool on behalf of the user from a bundle-deployed app | `user_api_scopes` is Public Preview | Settled: verified with `user_api_scopes: [genie]` (B7) |
| Lakebase project from the bundle | `postgres_projects` fields are Beta; scale-to-zero is required | Settled: works, suspend at least 300 s (0.9) |
| Trace span data | Trace records reach the experiment, but span data does not upload from the app; Unity Catalog trace storage needs the OpenTelemetry on Databricks preview and is offered in us-east-1 and us-west-2 only, while this workspace is in us-east-2 | Settled: spans upload from a serverless job (0.18); the app keeps trace records only |
| AI Functions availability and quota | Free Edition stops compute for the day when quota runs out | Settled: AI Functions work (0.3); about 0.4 to 0.8 DBU per document parsed and extracted once (0.6); daily cap of 10 documents to start (DR-41) |
| `ai_prep_search` | Beta; output schema may change on a major version | Works (0.3, 0.4); pin the version, check chunk length, keep a fixed-size chunking fallback |
| Domains, Pages and certification for a Free Edition user | GA, but they may need privileges a Free Edition user lacks | Settled: all three work, by script (0.8) |
| Target CPV divisions and company profile | Not decided | Settled (D6): the fictional Radarek Software, divisions 72 and 48; see [company-profile.md](company-profile.md) |
| Genie cost on the Free Edition quota | Genie One is billed as Chat in Genie One; on 2 December a handful of Genie questions came to 9.2 DBU (`GENIE_FREE_USAGE`), the largest item that day (0.6) | Run variants A and D only in the weekly evaluation and watch the quota |
| Clearing old tool results | No built-in in the CLI templates | Implement in the graph; watch token counts in traces |
| Procurement documents beyond TED notices | No uniform API found; they sit on buyer platforms | Curate a sample by hand; check each platform's terms before automating |
| OAuth federation for CI on Free Edition | Not possible without an account console | Settled (D11): the workspace service principal `tender-radar-ci` with an OAuth secret works (0.19) |
| Jobs that need a user identity when CI deploys | A non-admin principal can set `run_as` only to itself (0.19e) | Settled (D12): `tender-radar-ci` is a workspace admin; the evaluation job runs as the owner and reaches Genie's MCP tools (0.19g, 0.19h) |
| Long-term memory tools | The template's memory tools need the managed memory store | Settled (D10): memories up front plus one `memory_update` tool over `AsyncPostgresStore` |
| Prompt injection into memory | A tender document can carry instructions; Unity Gateway guardrails are not available here | Settled (D13): every memory write needs the user's approval; fallback, a quote check in code |
| AI Search reranking | Listed as a feature, no details on the page | Treat as an experiment on variant C |

## Sources

All pages below were opened while writing this plan (1 December 2026).

**Context engineering and agent design**

- [Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) (Anthropic)
- [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents) (Anthropic)
- [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) (Anthropic)
- [The impact of relevance in context engineering for AI agents](https://www.elastic.co/search-labs/blog/context-engineering-relevance-ai-agents-elasticsearch) (Elastic)

**Databricks agents**

- [What is Agent Bricks?](https://docs.databricks.com/aws/en/agents/concepts/)
- [Legacy agent offerings](https://docs.databricks.com/aws/en/agents/legacy/)
- [Deploy agents on Databricks](https://docs.databricks.com/aws/en/agents/deploy/)
- [Agent Runtime](https://docs.databricks.com/aws/en/agents/deploy/agent-runtime)
- [Agent Bricks CLI](https://docs.databricks.com/aws/en/agents/custom-agents/agent-bricks-cli)
- [Agent memory and sessions](https://docs.databricks.com/aws/en/agents/custom-agents/stateful-agents)
- [Agent memory](https://docs.databricks.com/aws/en/agents/agent-memory/managed-memory)
- [Databricks managed MCP servers](https://docs.databricks.com/aws/en/agents/mcp/managed-mcp)
- [Connect agents to unstructured data](https://docs.databricks.com/aws/en/agents/custom-agents/unstructured-retrieval-tools)
- [Agent Bricks: Data + AI Summit 2026](https://www.databricks.com/blog/agent-bricks-dais-2026) (Databricks blog)

**Databricks data, search and semantics**

- [ai\_parse\_document](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_parse_document)
- [ai\_extract](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_extract)
- [ai\_prep\_search](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_prep_search)
- [Databricks AI Search](https://docs.databricks.com/aws/en/ai-search/ai-search)
- [Genie Agents](https://docs.databricks.com/aws/en/genie-agents/)
- [Unity Catalog metric views](https://docs.databricks.com/aws/en/uc-semantics/metric-views/)
- [Declarative Automation Bundles release notes](https://docs.databricks.com/aws/en/release-notes/dev-tools/bundles)
- [Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)

**Tooling**

- [Genie Workbench](https://github.com/databricks-solutions/databricks-genie-workbench) (databricks-solutions, GitHub)

**Evaluation**

- [Migrate to MLflow 3 from Agent Evaluation](https://docs.databricks.com/aws/en/mlflow3/genai/agent-eval-migration)
- [Built-in LLM judges](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor/concepts/judges/)
- [Evaluate and monitor](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor)

**Data source**

- [TED API](https://docs.ted.europa.eu/api/latest/index.html)
- [TED developers' corner for reusers](https://ted.europa.eu/en/simap/developers-corner-for-reusers)
