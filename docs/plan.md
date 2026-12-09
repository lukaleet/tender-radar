# Tender Radar: GenAI & Context Engineering Architecture on Databricks Free Edition

Updated 7 December 2026. This file is the overview and the source of truth for decisions: goals, principles, Free Edition constraints, governance, delivery and open questions. The design of each part of the system is in [architecture/](architecture/README.md), one document per numbered part of the reference architecture. Why each choice was made is in [decisions.md](decisions.md), and the evidence for every verified claim is in [spike-results.md](spike-results.md).

## Summary

Tender Radar is a single-domain GenAI system over public tenders from TED, the EU's tender journal, starting with Polish buyers. It is built extract-first: deterministic parsing and AI Functions turn notices into governed tables, so most questions become SQL, not retrieval. One code-first agent then retrieves the rest just in time through a small set of tools. Every choice below uses current, non-legacy Databricks building blocks as of December 2026. Anything I could not confirm is marked as unverified and listed in Open questions.

**A second goal: push Databricks Free Edition to its limits.** Everything runs on one Free Edition workspace, using what the tier offers as far as it goes. Each limit met is measured where the docs give no number (the daily quota, what a Genie question or a parsed document costs), recorded with its workaround, and paired with what the choice would be in a paid Premium workspace with an account admin and no budget cap: the **On Premium** line of each decision Free Edition shaped ([decisions.md](decisions.md)), checked against current docs before the write-up (build plan 5.4). The limits themselves are under [Free Edition constraints](#free-edition-constraints).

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
| 9 | MLflow 3 end to end: tracing, `mlflow.genai.evaluate()` with judges, evaluation datasets, Prompt Registry, feedback and monitoring | One quality loop for every door; `mlflow.genai.evaluate()` is the entry point of the current evaluation guide, not the earlier MLflow 2 API |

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
| 1 AI Search endpoint, 1 search unit; no Direct Vector Access; the endpoint bills a flat 4 DBU an hour, about 96 DBU a day (2.4c); no reranker ("not yet enabled", 2.4d) | One Delta Sync index, up on demand: two jobs create and delete the endpoint and index, the second also every night (DR-21) |
| Up to 3 apps, each stopped 24 h after start | The agent app uses 1 slot and is started before demos and smoke tests; Genie Workbench uses 1 while tuning; another project's app holds the third |
| 1 Lakebase project; managed stores must have scale-to-zero | One project, declared in the bundle with scale-to-zero on, holds agent sessions and long-term memory. The Agent Bricks managed Runtime Store breaks this rule, so `agentbricks deploy` is not used; the template's Runtime Store runs on this project instead. Suspend timeout at least 300 s and minimum size 1 CU on this tier |
| Quota exceeded → compute off for the rest of the day | AI Functions process each document once (incremental) with a daily cap; start with Polish notices in two CPV divisions (72 and 48, D6), filter with SQL before any LLM call, and run the full evaluation weekly |
| Knowledge Assistant unsupported | Not needed: it is legacy anyway |
| One workspace | One bundle target: no dev and prod copies of data, AI Function spend or apps |

**Verification status (3 December 2026).** Five spike rounds checked the tooling, the agent's packaging, the data and document path, the semantics, the Genie doors, MLflow 3 and the CI identity; evidence is in [spike-results.md](spike-results.md). Only the cost per document (0.6) still waits for billing data.

Verified in this workspace:

- Unity AI Gateway with 8 `system.ai` chat models and no Claude model. Embedding endpoints include `databricks-qwen3-embedding-0-6b`, which ranked Polish and cross-language queries correctly in a small test.
- Managed MCP servers for UC functions, a Genie Agent and an AI Search index (query string only, no filters), and the Genie One MCP server.
- AI Search from a bundle: a STANDARD endpoint and a Delta Sync `HYBRID` index with managed embeddings; filtered hybrid queries through the REST API. Since 8 December 2026 the endpoint runs on demand from two jobs, as it costs 4 DBU an hour (2.4c, DR-21).
- Genie Agents from a bundle with the `genie_spaces` resource. Genie Agents were formerly called Genie spaces; the API paths (`/api/2.0/genie/spaces`), the `space_id` field, the CLI's `genie` commands and the bundle's `genie_spaces` resource keep the old name. The newer `genie_agents` resource calls `POST /api/2.0/genie/agents`, which returns 404 here and which the docs do not describe.
- Agent Bricks CLI 0.11.0: under `agentbricks deploy` the default server fails with "Scale-to-zero must be enabled for this workspace tier". Deployed by a bundle, the same default template runs with its `agent.toml` tool bindings and its chat UI; this is the chosen setup. With the project's Lakebase database as an app resource, its Runtime Store and a LangGraph checkpointer keep runs and conversations across an app restart, and the bound prompt and model service load.
- A bundle-deployed agent app: a UC function tool as the app, the Genie tool as the signed-in user (`user_api_scopes: [genie]`; the Genie message carries the caller's user ID), the filtered search tool as the app, and the default template's chat UI. Start after stop works from the CLI.
- Genie doors: a Genie Agent called a UC table function by itself to answer a tender question, and Genie One answered the same question from the silver table.
- One pipeline publishing to the three layer catalogs: default catalog for bronze, `catalog.schema.table` names for silver and gold.
- Catalogs: `CREATE CATALOG` in SQL works (Default Storage). The bundle's `catalogs` resource and the catalogs API fail: "Metastore storage root URL does not exist". Schemas and Volumes deploy from the bundle.
- ECB rates: the ECB Data API returns daily EUR/PLN as CSV from an ordinary machine (the GitHub Actions case).
- Documents: `ai_parse_document` 2.0, `ai_extract` 2.1 with page citations and `ai_prep_search` on a real Polish SWZ, in a serverless pipeline; streaming tables with `pipelines.reset.allowed = false` process each new file once and keep their rows through a full refresh. The AI work later moved into a job of its own, as a pipeline update could not keep to a daily cap (DR-69); the same functions run there as `tender-radar-ci` (2.2b).
- Semantics: a metric view (YAML 1.1, Polish synonyms) queried with `MEASURE()`, also from a SQL table function; a Domain, a Page and a certification, after which Genie One found the certified view by itself.
- MLflow 3 in a serverless job: a UC evaluation dataset, `mlflow.genai.evaluate()` with built-in and custom judges, spans uploaded, a LoggedModel linked to its traces and a labeling session.
- TED: 596 open Polish tenders in 30 days in the target divisions; search needs back-off on 429. The daily and monthly XML packages hold exactly the Polish notices that search lists, so the fetcher reads packages and checks them against search (1.2a, 1.2b).
- Genie Agent mode through `POST /api/2.0/genie/agents/{space_id}/responses`, including MCP connections on a Genie Agent (`system.ai.dbsql`, and an MCP service registered in Unity Gateway) and tool approvals.
- A workspace service principal for CI, created by the owner: OAuth M2M sign-in, upload to a Volume, bundle deploy, a serverless job and SQL; as a workspace admin it deploys a job that runs as the owner, and that job reaches Genie's MCP tools (0.19).
- Refused here: attaching a Volume to a Genie Agent (`REQUIRED_MODEL_NOT_AVAILABLE`), so variant A+ is dropped. Refused too: `vector_search()` inside Genie's own SQL (403 on the index), so Genie Chat mode answers from the extracted tables; in Agent mode text search works through the `system.ai.dbsql` MCP. Open: trace span data does not upload from the app (`Connection refused` to the workspace storage host; it does from a serverless job), and storing traces in Unity Catalog needs a preview and a region this workspace does not have.
- Not available either: Unity Gateway service policies (guardrails, including a Jailbreak check for prompt injection): no Policies tab in the UI; they are Beta and switched on from the Previews page.
- The Previews page is not available.

Phase 0, third round (3 December 2026; evidence in `spike-results.md`):

- [x] `ai_parse_document`, `ai_extract` (v2.1) and `ai_prep_search` (Beta) on sample documents. Cost per document: about 0.4 to 0.8 DBU estimated (0.6); about 3.7 measured for a real SWZ under the 2.2 schema (2.2e).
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
| AI Search hybrid index (`index_subtype: HYBRID`) | Beta field | Verified; built on 7 December 2026 over 2,931 notice and document passages (2.4c) | `tenders_search_text` |
| Genie Agent volumes | Beta | Refused here: attaching a Volume to a Genie Agent fails with `REQUIRED_MODEL_NOT_AVAILABLE` | Not used; variant A+ dropped |
| Genie Ontology | GA since 11 November 2026 | Available; empty until assets exist | Business context for Genie: certified metric views, a Domain and a glossary Page |
| Genie Agent mode and MCP connections on a Genie Agent | Agent mode API enabled here; `system.ai.dbsql` is Beta | Verified: `system.ai.dbsql` and a Unity Gateway MCP service both reached the index (0.17e, 0.17f) | Document text search in the Genie Agent, Agent mode only (D9b) |
| Genie One MCP server | GA as the Unity Gateway MCP service `system.ai.genie_one_mcp`; the Beta endpoint `/api/2.0/mcp/genie` ended on 30 November 2026 ([Genie One MCP](https://docs.databricks.com/aws/en/agents/mcp-tools/genie-mcp), updated 25 November 2026) | Verified on; Genie One answered a tender question from the silver table, and the service's `tools/list` answered on 9 December 2026 (3.4a) | Variant D, the workspace-wide door, and asking Tender Radar from Claude or ChatGPT |
| Lakebase | Included in Free Edition, one project | Verified from the bundle with scale-to-zero (suspend at least 300 s, minimum 1 CU) | The agent's run state, sessions and long-term memory |
| Managed agent memory and agent sessions | Beta | Off, and a Free Edition user cannot switch it on | Replaced by the self-managed pattern on the Lakebase project, which Databricks lists as legacy: a fallback, recorded in DR-26 and DR-27 |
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

The [reference architecture](reference-architecture.png) has eight numbered parts. [architecture/README.md](architecture/README.md) explains the picture: the parts and their key choices, the actors and use cases, how the parts connect and who runs what. Data flows down through the layers. Only one door is an agent; all three doors read the same governed context.

```
Ingest:    TED XML packages and ECB rates -> GitHub Actions (daily fetch, checked against TED search, as tender-radar-ingest) -> landing Volumes in the bronze catalog -> the job tender-radar-daily
Pipeline:  Bronze (Auto Loader) -> Silver (eForms and old-schema XML parsers, checks) -> Gold (tables; metric views from the semantics job)
Jobs:      after each pipeline update: documents (ai_parse_document and ai_extract on SWZ files and notice text, capped a day,
           into append-only logs, then the gold tender_requirements view) and fit scoring (ai_query on new notices)
Context:   AI Search index (hybrid, Delta Sync) | UC table functions over gold | Genie Agent (over the metric views)
Doors:     Tender Radar agent: Agent Bricks template on Databricks Apps (LangGraph, 5 tools, chat UI, every claim cited)
             + run state, sessions and memory on Lakebase; model calls through a UC model service
           Genie Agent: the same functions, metric views and extracted tables, in Databricks; Agent mode also searches documents through the dbsql MCP
           Genie One: workspace-wide from Genie Ontology, also through its MCP server
Quality:   MLflow 3 (traces, mlflow.genai.evaluate with judges, Prompt Registry, feedback) over all doors; one bundle deploys it all
```

Each part has its own document, in the same order: where it sits, how it runs, the design, why each choice was made, its limits and open items, and its status and code.

| Part | What it covers | Document |
| --- | --- | --- |
| 1. Ingest outside the platform | TED's XML packages and ECB rates, fetched by GitHub Actions, checked against TED search and uploaded as `tender-radar-ingest`; the backfill; the two corpora, notices and procurement documents | [1-ingest.md](architecture/1-ingest.md) |
| 2. Tender data lakehouse | One catalog per medallion layer and one pipeline publishing to all three; the gold tables; coverage, and the value status of awarded values that are publisher errors (D17) | [2-lakehouse.md](architecture/2-lakehouse.md) |
| 3. Extract-first document intelligence | The two XML parsers; the documents job: `ai_parse_document` and `ai_extract` 2.1 on SWZ files and on the requirement sections of notices, capped a day, and gold `tender_requirements`; the extraction schema; `ai_prep_search` chunks; the sections table; daily fit scoring | [3-document-intelligence.md](architecture/3-document-intelligence.md) |
| 4. Context services | Retrieval in three steps (filter, search, read); the hybrid AI Search index; `tenders_find` and `tenders_get`; the metric views as the single source of numbers; the Genie Agent and its tuning | [4-context-services.md](architecture/4-context-services.md) |
| 5 and 6. The agent and its chat app | One agent on the Agent Bricks default template, deployed by the bundle; five tools; context up front and just in time; run state, sessions and memory on Lakebase; the model service; the chat UI | [5-agent-and-chat-app.md](architecture/5-agent-and-chat-app.md) |
| 7. Genie and dashboards | The Genie Agent in Chat and Agent mode, Genie One and its MCP server, Genie Ontology (certification, a Domain, a glossary Page), AI/BI dashboards | [7-genie-and-dashboards.md](architecture/7-genie-and-dashboards.md) |
| 8. Quality and delivery | Four variants scored with MLflow 3, the evaluation set and scorers, where the agent is scored, monitoring; one bundle, the workflows and CI authentication | [8-quality-and-delivery.md](architecture/8-quality-and-delivery.md) |

## Governance and security

Every data asset, tool and agent is a Unity Catalog object with least-privilege grants, and the agent acts either as its own service principal or as the requesting user, chosen per tool.

**Catalog layout: one catalog per medallion layer, one bundle target.** Free Edition has one workspace and its user permissions cannot be varied, so there is no dev and prod split. `tender_radar_bronze`, `tender_radar_silver` and `tender_radar_gold` come from a one-time SQL bootstrap; the bundle declares their schemas and Volumes, listed with what each holds in [part 2](architecture/2-lakehouse.md#design).

**Identities and auth modes:**

| Identity | Used for | Grants |
| --- | --- | --- |
| Agent's app service principal | `tenders_find`, `tenders_get`, `tenders_search_text`, `memory_update`; model calls; loading the prompt; run state | `EXECUTE` on the `agent` functions; `SELECT` on the index and the gold tables they read; `EXECUTE` on the model service and its destination model; `CAN_CONNECT_AND_CREATE` on the Lakebase database; declared in the bundle. The prompt schema grants (`USE SCHEMA`, `EXECUTE`, `CREATE FUNCTION`, `MANAGE`) come from SQL (0.16) |
| Requesting user (on behalf of) | Genie tool | The user's own grants; also `CAN RUN` on the Genie Agent |
| Genie Agent and Genie One users | Asking in Genie directly | Their own grants: `CAN RUN` on the Genie Agent, `EXECUTE` on the two functions, `SELECT` on the tables behind them; for Agent mode text search, `EXECUTE` on `system.ai.dbsql` and `search_documents` and `SELECT` on the index |
| The owner (a person) | Browsing the data, hand uploads (procurement documents, the company profile), the evaluation job (`run_as`, D12), Genie | From the bundle, per schema (DR-43): `USE SCHEMA`, `SELECT`, `EXECUTE` and `READ VOLUME` everywhere; `WRITE VOLUME` on the bronze `docs` and `profile` Volumes; `CREATE TABLE` and `MODIFY` on gold `eval`. Owning the catalogs gives no rights inside schemas that `tender-radar-ci` owns (1.1d) |
| CI identity: the workspace service principal `tender-radar-ci` (D11) | Bundle and agent deployment, the setup script, from GitHub Actions with OAuth M2M | Default `workspace-access` and `databricks-sql-access`; `USE CATALOG` and `CREATE SCHEMA` on the three catalogs; it owns what the bundle creates. A member of the workspace `admins` group (D12), so the evaluation job can run as the owner; every job sets `run_as` explicitly |
| Upload identity: the workspace service principal `tender-radar-ingest` (D14) | The daily upload to the `ted` and `fx` landing Volumes, from GitHub Actions with OAuth M2M; from 1.5, starting the pipeline job | Default `workspace-access` and `databricks-sql-access`; `USE CATALOG` on bronze (bootstrap); `USE SCHEMA` on `ted` and `fx` and `READ VOLUME`, `WRITE VOLUME` on their landing Volumes, and `CAN_MANAGE_RUN` on the job `tender-radar-daily` (bundle). Not an admin, and refused everywhere else (1.3d) |

Two details matter here. The bundle grants the app what its tools need; the tables behind the Genie Agent are reached with each user's own Unity Catalog grants, not the app's. And user-auth tools run as whoever calls the endpoint, so a CI caller would see Genie with its service principal's grants; tests that call the endpoint from CI use app-auth tools only ([part 8](architecture/8-quality-and-delivery.md#where-variant-c-is-scored)).

**Why user auth for Genie.** Running as the person asking, the Unity Catalog permissions of that person decide what analytics they see. That is the governed default for business data even in a one-user project, and it shows the on-behalf-of pattern to a reviewer.

**Guardrails in data, not only in prompts:** the agent has no raw SQL, and its only write tool, `memory_update`, writes the signed-in user's own memory namespace in Lakebase and nothing in Unity Catalog, so prompt injection inside a tender PDF cannot change governed data or reach other tables. Tool outputs are treated as data in the system prompt, and `memory_update` writes nothing until the user approves the exact text in the chat (D13), so instructions planted in a document cannot become a memory on their own; the evaluation set includes a document with injected instructions and counts any write the agent proposes after it, and a user can ask to see or forget what it holds. Unity Gateway's guardrails, including its prompt-injection check, are not available here.

## Repo layout and CI/CD

One repository and one Declarative Automation Bundle with one target: data, search, the Genie Agent, the Lakebase project and the agent app. GitHub Actions validates, tests and deploys it; the workflows, why one bundle deploys everything and how CI signs in are in [part 8](architecture/8-quality-and-delivery.md#continuous-delivery).

```
tender-radar/
├── databricks.yml              # bundle: one target, variables
├── resources/                  # schemas, Volumes, pipeline, jobs, AI Search, Genie Agent, Lakebase project, model service, experiments, agent app, AI/BI dashboard
├── src/
│   ├── tender_radar/           # notice parsers (eForms, old schema), reference data with the value reviews, the extraction schema and instructions and the document file list (data/): plain Python the pipeline and jobs import from the wheel, tested in tests/
│   ├── pipeline/               # bronze/silver/gold as .py/.sql source files
│   ├── jobs/                   # what the jobs run: fit scoring (fit_scoring.sql), the documents job (documents.py) and gold tender_requirements (requirements.sql)
│   ├── sql/agent_tools/        # UC table functions: tenders_find, tenders_get
│   ├── sql/genie/              # search_documents, for the Genie Agent's Agent mode
│   └── semantics/              # metric views, Domain and certification tags (SQL the semantics job runs), the glossary Page, genie/ (the Genie Agent's builder, JSON and tuning log), later the dashboard JSON
├── agent/                      # created by `agentbricks init --framework langgraph` (default template)
│   └── ...                     # agent.toml (tools, tracing, prompts), graph, local search and memory tools, Lakebase checkpointer and store, chat UI, tests
├── eval/                       # labels, the component checks (fit, tools, extraction) and checks.py, which logs them to MLflow 3; the evaluation and tuning sets (datasets/), the scorers and the judge check (judges/), the variants (variants/), the tuning runner (tune.py) and the evaluation runner (run_eval.py)
├── ingest/                     # TED and ECB fetcher run by GitHub Actions
├── tests/                      # unit tests for src/ (the parsers, reference data, job SQL), with redacted fixtures
├── docs/                       # plan.md (this overview), architecture/ (a document per part, the diagram's source), decisions, build plan, spike results, company profile
├── scripts/                    # bootstrap.sql and its runner bootstrap.py (catalogs, the two principals' catalog grants; the owner runs it once), setup_semantics.py (governed tag, Domain, glossary Page), later the prompt grants, render_architecture.sh (the diagram), check_docs.py (links and anchors in the docs), gate_counts.py (the Phase 1 gate's count check against TED search), workspace_jobs.py (starts jobs by name and waits for the day's update, for eval.yml)
└── .github/workflows/          # ingest.yml (daily), ci.yml (PR), deploy.yml (main), eval.yml (weekly)
```

**Documentation.** One fact lives in one place: this overview holds the goals, principles, constraints, governance, delivery plan and open questions; the [architecture](architecture/README.md) and its part documents hold the design of each part; [decisions.md](decisions.md) the reasons; [spike-results.md](spike-results.md) the evidence; [build-plan.md](build-plan.md) the work. A part document changes in the same commit as its code, and CI checks every relative link and heading anchor in the Markdown files (DR-57).

## Delivery plan

Six phases, each closed by a gate; the agent comes only after the data, the evaluation set and two simpler baselines exist.

The evaluation set is written before the agent is built.

| Phase | Work | Gate |
| --- | --- | --- |
| 0. Verification spike | Five rounds on 2 and 3 December 2026 (tooling, packaging, data and documents, semantics, Genie doors, MLflow 3, CI identity), and the cost per document from billing data (0.6) | Every check passes or has a chosen fallback |
| 1. Data foundation | TED fetcher, Volumes, pipeline from bronze to gold with both XML parsers, bundle and CI as `tender-radar-ci`, the daily upload as `tender-radar-ingest` | A week of green daily runs |
| 2. Document intelligence and search | ai_parse_document, ai_extract v2.1, ai_prep_search, AI Search index, metric views, Domain and glossary Page | Per-field extraction accuracy measured on 35 labelled documents |
| 3. Evaluation set and baselines | 91 questions as an MLflow evaluation dataset, frozen on 8 December 2026 (DR-82); tune the Genie Agent (A) with the tool functions; build the RAG chain (B); score A, B and Genie One (D) | Evaluation set frozen; A tuned on separate questions; A, B and D scored |
| 4. Just-in-time agent | Agent Bricks project: three tool bindings and two local tools (search and memory), chat UI, prompt in the Prompt Registry, Lakebase sessions and memory, bundle deploy, variant C scored in process | C compared with the baselines on quality, latency and cost; winner chosen |
| 5. Ship and write up | Smoke evaluation per deploy, weekly full evaluation, MLflow monitoring and feedback, an AI/BI dashboard over the metric views, write-up of the RAG vs just-in-time results and of which door suits which question | |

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
| Search tool | The managed AI Search MCP tool took no filters; since then the docs give it `_meta` filters set by the client and recommend the AI Bridge `VectorSearchRetrieverTool` (2.4a) | Settled (D25, 6 December 2026): a local tool over the index query API with typed filters (DR-22). With the AI Bridge filter format two of three models wrote wrong filters on 4 of 34 questions each where the typed tool was right (2.4b) |
| Which LLMs Free Edition serves, and whether Unity AI Gateway fronts them | Not stated | Settled: the gateway serves 8 chat models, no Claude model |
| Genie tool on behalf of the user from a bundle-deployed app | `user_api_scopes` is Public Preview | Settled: verified with `user_api_scopes: [genie]` (B7) |
| Lakebase project from the bundle | `postgres_projects` fields are Beta; scale-to-zero is required | Settled: works, suspend at least 300 s (0.9) |
| Trace span data | Trace records reach the experiment, but span data does not upload from the app; Unity Catalog trace storage needs the OpenTelemetry on Databricks preview and is offered in us-east-1 and us-west-2 only, while this workspace is in us-east-2 | Settled: spans upload from a serverless job (0.18); the app keeps trace records only |
| AI Functions availability and quota | Free Edition stops compute for the day when quota runs out | Settled: AI Functions work (0.3); about 0.4 to 0.8 DBU per document parsed and extracted once (0.6), and about 3.7 for a real SWZ under the 2.2 schema and 1.1 for a notice's requirement sections (2.2e); daily cap of 10 documents and 40 notices (DR-41, DR-70) |
| `ai_prep_search` | Beta; output schema may change on a major version | Works (0.3, 0.4); pin the version, check chunk length, keep a fixed-size chunking fallback |
| Domains, Pages and certification for a Free Edition user | GA, but they may need privileges a Free Edition user lacks | Settled: all three work, by script (0.8). As `tender-radar-ci`, the Domain and Page work; certifying needs ASSIGN on `system.certification_status`, which only the owner holds, so a job run as the owner certifies (2.5d) |
| Target CPV divisions and company profile | Not decided | Settled (D6): the fictional Radarek Software, divisions 72 and 48; see [company-profile.md](company-profile.md) |
| Genie cost on the Free Edition quota | Genie One is billed as Chat in Genie One; on 2 December a handful of Genie questions came to 9.2 DBU (`GENIE_FREE_USAGE`), the largest item that day (0.6) | Run variants A and D only in the weekly evaluation and watch the quota |
| Clearing old tool results | No built-in in the CLI templates | Implement in the graph; watch token counts in traces |
| Procurement documents beyond TED notices | No uniform API found; they sit on buyer platforms | Settled: the largest platforms refuse fetching in `robots.txt` (2.1a), so nothing is fetched by script (DR-59); every open target tender gets requirements from its notice, and an SWZ adds the rest when someone drops it into the Volume (DR-70) |
| OAuth federation for CI on Free Edition | Not possible without an account console | Settled (D11): the workspace service principal `tender-radar-ci` with an OAuth secret works (0.19) |
| Jobs that need a user identity when CI deploys | A non-admin principal can set `run_as` only to itself (0.19e) | Settled (D12): `tender-radar-ci` is a workspace admin; the evaluation job runs as the owner and reaches Genie's MCP tools (0.19g, 0.19h) |
| Long-term memory tools | The template's memory tools need the managed memory store | Settled (D10): memories up front plus one `memory_update` tool over `AsyncPostgresStore` |
| Prompt injection into memory | A tender document can carry instructions; Unity Gateway guardrails are not available here | Settled (D13): every memory write needs the user's approval; fallback, a quote check in code |
| AI Search reranking | The docs give the parameters (`columns_to_rerank`), latency and a gain of about 10 to 15%, but no languages, price or release status (2.4a) | Settled (2.4d, 8 December 2026): refused on this workspace, "Reranking is not yet enabled for this workspace"; search is hybrid alone (DR-21) |
| AI/BI dashboard from the bundle | The `dashboards` resource is in the v1.29.0 bundle schema but not yet deployed here | Deploy it in 5.5 (D19); fallback: build it in the UI and keep its exported JSON in the repo |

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

- [Migrate to MLflow 3 from Agent Evaluation](https://docs.databricks.com/aws/en/mlflow3/genai/agent-eval-migration) (on 7 December 2026 this address served the guide "Evaluate and improve")
- [Built-in LLM judges](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor/concepts/judges/)
- [Evaluate and monitor](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor)

**Data source**

- [TED API](https://docs.ted.europa.eu/api/latest/index.html)
- [TED developers' corner for reusers](https://ted.europa.eu/en/simap/developers-corner-for-reusers)
