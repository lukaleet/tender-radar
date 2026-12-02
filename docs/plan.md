# Tender Radar: GenAI & Context Engineering Architecture on Databricks Free Edition

Lukasz · exported 2 December 2026 from the [design doc](https://claude.ai/artifact/5Rw25fudAxRMARdvG9hVky), which stays the living version

## Summary

Tender Radar is a single-domain GenAI system over EU public tenders from TED. It is built extract-first: deterministic parsing and AI Functions turn notices into governed tables, so most questions become SQL, not retrieval. One code-first agent then retrieves the rest just in time through a small set of tools. Every choice below uses current, non-legacy Databricks building blocks as of December 2026. Anything I could not confirm is marked as unverified and listed in Open questions.

**What it does for a user (a small company bidding on tenders):**

- Daily: scores every new notice against the company profile in batch, with no agent involved.
- On demand: answers questions such as "which open IT tenders in Silesia fit us, and what experience do they require?" with citations to the notice text.
- Analytics: answers questions such as "how much did Polish hospitals spend on imaging equipment this year?"

**Headline decisions:**

| # | Decision | Main reason |
| --- | --- | --- |
| 1 | Extract-first: structure the documents at ingest | Most questions are about fields (deadline, value, requirements), which SQL answers exactly |
| 2 | Hybrid retrieval: a small context up front, the rest just in time through tools | Current context engineering guidance; tender text is long and fairly static |
| 3 | One agent plus deterministic workflows, not multi-agent | One domain; Databricks and Anthropic both advise starting simple |
| 4 | Genie Agent as the analytics tool, not an agent writing raw SQL | Grounds answers in curated semantics and keeps the main agent's context small |
| 5 | Agent Bricks CLI on Agent Runtime, tools through managed MCP servers, sessions and memory on Lakebase | The current recommended path; Model Serving agents, Knowledge Assistant and Supervisor are legacy |
| 6 | Measure five variants (Genie Agent, Genie Agent with documents, Genie One over the ontology, classic RAG, just-in-time agent) with MLflow 3 | Answers "RAG or just-in-time?" with evidence on this data |
| 7 | Everything declared in code: bundles for data and search, agent.toml for the agent | Reproducible, reviewable, matches the platform's current tooling |

## Design principles

Seven principles drive every later section. Each comes from a current Anthropic or Databricks source, linked in Sources.

| # | Principle | What it means here | Source |
| --- | --- | --- | --- |
| P1 | Start with the simplest system that works; add autonomy only when needed | Batch scoring is a workflow. The agent exists only for open-ended questions. | Anthropic, Building effective agents; Databricks, What is Agent Bricks |
| P2 | Context is a finite attention budget: give the model the smallest high-signal set of tokens | Short system prompt, few tools, concise tool outputs, no pre-stuffed chunks | Anthropic, Effective context engineering |
| P3 | Hybrid retrieval: some context up front for speed, the rest explored just in time | Company profile up front; tenders found and read through tools | Anthropic, Effective context engineering; Databricks DAIS 2026 Agent Bricks post |
| P4 | Structure first: semantics in Unity Catalog beat an agent guessing SQL over raw tables | Column comments, metric views and a curated Genie Agent | Databricks, managed MCP tool selection guidance; Unity Catalog semantics |
| P5 | Few, consolidated, well-described tools that return meaningful, token-efficient results | 4 tools, human-readable IDs, a concise/detailed switch, paging | Anthropic, Writing effective tools for agents |
| P6 | Isolate heavy work in clean contexts that return condensed results | Genie Agent answers analytics in its own context and returns a summary | Anthropic, Effective context engineering (sub-agents) |
| P7 | Evaluation-driven development | Every change is scored on a fixed evaluation set before it ships | Anthropic, Building effective agents; Databricks MLflow 3 evaluation |

**RAG vs just-in-time, the short answer.** Classic RAG pre-fetches chunks before inference and puts them in the prompt. Just-in-time retrieval lets the agent keep lightweight references (tender IDs) and load content through tools when it needs it. Anthropic notes the trade-off plainly: runtime exploration is slower than pre-computed retrieval, and without good tools an agent wastes context on dead ends. Its recommendation for less dynamic content such as legal or finance documents is a hybrid, which is what this design uses. Databricks takes the same direction: its DAIS 2026 Agent Bricks announcement describes retrieval as agents searching and reading data during reasoning, not the RAG apps of the past.

Just-in-time does not mean "no index". The AI Search index stays; the agent calls it as a tool, as often as it needs, instead of a fixed retrieve-then-generate step.

## Free Edition constraints

The design fits the documented Free Edition limits, but several services it relies on are Beta or preview and Free Edition availability is not stated for them. Day one is a verification spike, not building.

**Documented limits and how the design respects them** ([Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)):

| Limit | Design response |
| --- | --- |
| Serverless only; outbound internet limited to trusted domains | Ingestion runs in GitHub Actions and uploads files to a Unity Catalog Volume |
| 1 SQL warehouse, 2X-Small | Genie Agent and dashboards share it; keep gold tables small and pre-aggregated |
| 5 concurrent job tasks | Job DAG has at most 5 tasks |
| 1 active pipeline per pipeline type | One Lakeflow pipeline holds bronze, silver and gold |
| 1 AI Search endpoint, 1 search unit; no Direct Vector Access | One Delta Sync index (two only if the endpoint allows, for the chunking experiment) |
| Up to 3 apps, each stopped 24 h after start | The agent uses 1 slot (Agent Runtime runs on Apps); Genie Workbench uses 1 while tuning; 1 stays free |
| 1 Lakebase project, scale-to-zero | Holds agent sessions and long-term memory; no separate app database |
| Quota exceeded → compute off for the rest of the day | AI Functions process each document once (incremental) with a daily cap; start with Polish notices in a few CPV areas, filter with SQL before any LLM call, and run the full evaluation weekly |
| Knowledge Assistant unsupported | Not needed: it is legacy anyway |

**Day-one checklist.** Each item gates a section of this design; the fallback keeps the project buildable if it fails.

- [ ] `ai_parse_document`, `ai_extract` (v2.1) and `ai_prep_search` (Beta) run on a sample PDF. Fallback: `ai_query` with a hosted model for extraction, fixed-size chunking for search.
- [ ] AI Search: create an endpoint and a Delta Sync index with managed embeddings; run a hybrid query. Fallback: none needed, it is a documented Free Edition feature.
- [ ] Verified on (2 December 2026): **Managed MCP Servers**, the **Agent Bricks CLI**, **Genie Agent volumes**, **Genie Ontology** and the **Genie One MCP server**. **Agent Memory Sessions** is off, so sessions and memory use the Lakebase project.
- [ ] `agentbricks init`, `dev` and `deploy` work and the deployment appears under Apps. Fallback: run the agent locally with agentbricks dev for evaluation and demos, and deploy once it works.
- [ ] A Genie Agent can be created on the gold tables, and a metric view can be created, queried with MEASURE() and attached to it. Attaching a Volume is Public Preview; check it separately.
- [ ] Check which foundation models the workspace exposes for the agent and for LLM judges, and whether Unity AI Gateway fronts them. Fallback: call the Foundation Model API endpoints directly.

**Avoided on purpose:** the other `system.ai` Beta MCPs (`dbsql`, `web_search`, `sandbox`). A raw SQL tool goes against P5, and the agent needs neither web search nor a code sandbox. The one `system.ai` server used is Genie One MCP, verified on.

**Use everything new that is already on.** A Free Edition user has neither workspace admin nor account admin rights, so no Preview or Beta toggle can be switched on: a feature behind a toggle is usable only if it is already on in the workspace. Databricks' [release types](https://docs.databricks.com/aws/en/release-notes/release-types) page says Beta is on by default in Premium workspaces and off in Enterprise ones, and does not say which applies to Free Edition. So day one is a check of what works, and every feature on the critical path has a fallback that needs no toggle.

| Feature | Release stage | In this workspace | Used for |
| --- | --- | --- | --- |
| Agent Bricks CLI and Agent Runtime | Beta | CLI verified on | The agent, deployed as an app |
| Managed MCP Servers | Public Preview | Verified on | All four agent tools: AI Search, UC functions, Genie |
| Genie Agent volumes | Beta | Verified on | Variant A+: Genie with the tender PDFs |
| Genie Ontology | GA since 11 November 2026 | Available; empty until assets exist | Business context for Genie: certified metric views, a Domain and a glossary Page |
| Genie One MCP server | Beta | Verified on | Variant D, and asking Tender Radar from Claude or ChatGPT |
| Lakebase | Included in Free Edition, one project | Available | Agent sessions and long-term memory |
| Managed agent memory and agent sessions | Beta | Off, and a Free Edition user cannot switch it on | Replaced by the Lakebase project |
| `ai_prep_search` | Beta | Check on day one | Context-enriched chunks; fallback: chunk by section header in SQL |
| Metric views (query-time joins Beta) | Core feature | Available | Every number the system reports |
| Document Intelligence: `ai_parse_document`, `ai_extract`, `ai_classify` | GA | Available | Extract-first pipeline |
| Unity AI Gateway | GA in full workspaces | Check on day one | Governed model access; fallback: Foundation Model API endpoints directly |
| Genie Code | Included in Free Edition | Available | Writing pipeline code, SQL and metric view YAML faster |
| MLflow 3 GenAI evaluation and judges | GA | Available | Evaluation and monitoring |
| Declarative Automation Bundles | GA | Available | Everything except the agent |

**Out of reach on Free Edition:** account-admin features (Genie Search, external knowledge sources and the Workday people source for Genie Ontology), GitHub OIDC federation for CI (it needs account-level setup), and Knowledge Assistant (legacy anyway).

## Architecture overview

Data flows down through four layers, and only the last one involves an agent.

```
Ingest:        TED Search API -> GitHub Actions (daily fetch, throttled) -> UC Volume raw/landing
Pipeline:      Bronze (Auto Loader) -> Silver (XML parse, checks) -> Silver AI (parse, extract, chunk) -> Gold (tables, metric views)
Context:       AI Search index (hybrid, Delta Sync) | Genie Agent (metric views, Genie Ontology) | Daily fit scoring (job with ai_query, no agent)
Agent Runtime: Tender Radar agent (LangGraph, 4 tools via managed MCP, every claim cited, traced to MLflow 3)
               + Sessions and memory (LangGraph store on Lakebase)
```

Diagram source: the architecture widget in the [design doc](https://claude.ai/artifact/5Rw25fudAxRMARdvG9hVky) and the [reference architecture canvas](https://claude.ai/artifact/KcQNcntSrtkbnAEqGzyd5n); the canvas legend is in [architecture-legend.md](architecture-legend.md).

The two other agent tools, `tenders_find` and `tenders_get`, are Unity Catalog functions that read the gold tables directly. The daily fit scores land in gold, so `tenders_find` returns them without any agent work at query time.

A presentation version in the style of Databricks' published reference architectures, with official product icons and a numbered data-flow legend, is on the [Tender Radar reference architecture canvas](https://claude.ai/artifact/KcQNcntSrtkbnAEqGzyd5n). It shows the same flow: pipeline into context services, four tool arrows into the agent, the profile up front, and the evaluation of variants A, A+, B, C and D.

## Ingestion and pipelines

TED notices arrive daily through GitHub Actions into a Volume, and one Lakeflow Spark Declarative Pipeline turns them into governed tables incrementally.

**Source: TED (Tenders Electronic Daily).** The [TED Search API](https://docs.ted.europa.eu/api/latest/index.html) allows anonymous access to published notices; the v3 search endpoint is `api.ted.europa.eu/v3/notices/search`. Each notice can be downloaded by direct link as XML, HTML or PDF, and daily and monthly XML packages exist ([TED reusers page](https://ted.europa.eu/en/simap/developers-corner-for-reusers)). The fair-usage limits are 700 requests a minute and 600 downloads per IP in 6 minutes, so the fetcher pages and throttles.

**An important data caveat.** A TED notice is a structured eForms record; the full procurement documents (in Poland, the SWZ) usually live on the buyer's own e-procurement platform. I found no uniform API for those documents. The design therefore uses two corpora:

- **Notices** (all of them): structured XML plus the rendered notice PDF. Free-text fields in the notice (lot descriptions, selection and award criteria) carry most of the requirements.
- **Procurement documents** (a curated sample, for example 50 to 100 downloaded by hand): these exercise document parsing on real PDFs and DOCX files.

**Why GitHub Actions does the fetching.** Free Edition limits outbound internet to trusted domains, so a notebook cannot rely on reaching TED. A scheduled workflow fetches the day's notices and uploads them with the Databricks CLI into `/Volumes/tender_radar/raw/landing/`. This also keeps API calls out of Databricks compute quota.

**Pipeline layers (one pipeline, written as source files, not notebooks):**

| Layer | Object | What happens | Why |
| --- | --- | --- | --- |
| Bronze | Streaming table via Auto Loader | Raw XML and PDF bytes, file path, ingest time | Incremental: each file is read once |
| Silver | Streaming tables | Deterministic XML parsing into notices, lots, buyers, CPV codes; expectations drop or quarantine bad rows | No LLM where a parser is exact (P1) |
| Silver (AI) | Streaming tables | `ai_parse_document` and `ai_extract` on free text and PDFs (next section) | Streaming means each document is paid for once, which protects the daily quota |
| Gold | Materialized views | Open tenders, requirements, buyer spend, daily fit scores | Small, query-ready tables for Genie, the agent and dashboards |

**Daily fit scoring stays a workflow.** A job step scores new notices against the company profile with `ai_query` and a fixed prompt, writing a ranked table. This is a well-defined task, so Databricks' design-pattern guidance and Anthropic's both point to a deterministic chain, not an agent (P1).

The current bundle template already follows this layout: the default Python template moved pipeline source code out of notebooks into source files ([bundle release notes](https://docs.databricks.com/aws/en/release-notes/dev-tools/bundles)).

## Extract-first document intelligence

Requirements are extracted into typed, cited columns at ingest, so the agent answers "what does this tender require?" from a table instead of from retrieved chunks. This is the biggest single accuracy lever in the design.

**Why extract first.** Questions about tenders are mostly about fields: deadline, value, minimum turnover, required references, certificates. Extracting once at ingest gives the agent exact answers it can filter and compare across thousands of tenders, which retrieval of top-k chunks cannot do. It also moves token cost out of the interactive loop into a one-off batch step (P2).

**The chain, all in SQL inside the pipeline:**

1. `ai_parse_document(content, map('version','2.0'))` turns PDFs and DOCX files into a VARIANT of typed elements (titles, section headers, tables as HTML, footnotes) with page bounding boxes. Limits: 500 pages and 100 MB per file; use `pageRange` for longer ones. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_parse_document)
2. `ai_extract(parsed, schema, map('version','2.1', ...))` fills a JSON schema. Version 2.1 adds per-field citations (bounding boxes for parsed PDFs) and confidence scores; v1 is legacy. Pin the version explicitly, and use `mode = precision` for long documents. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_extract)
3. Fields with confidence below a threshold go to a review table instead of gold.

**Extraction schema (first version):**

| Field | Type | Notes |
| --- | --- | --- |
| `min_annual_turnover` | number | With `currency` as an enum |
| `required_references` | array of objects | Each with `scope`, `min_value`, `years_back` |
| `required_certificates` | array of strings | For example ISO 9001, ISO 27001 |
| `wadium_amount` | number | Bid security deposit |
| `consortium_allowed` | boolean |  |
| `subcontracting_limits` | string | Free text, cited |
| `award_criteria` | array of objects | `criterion`, `weight_pct` |

The `instructions` option (up to 20,000 characters) carries domain guidance, for example how Polish SWZ documents phrase financial standing.

**What is deliberately not done.** CPV codes, buyer, country and dates come from the XML parser, not from an LLM (P1). `ai_classify` is used only for a custom label the source lacks, such as the company's own service lines.

**Validation.** The Document Parsing UI checks parse results by eye, and a labelled sample of about 30 documents measures extraction accuracy per field before the schema is trusted.

## Retrieval design

Retrieval narrows in three steps the agent controls: filter on structured fields, hybrid-search the text, then read only the sections it needs. Only the company profile goes into context up front.

**Up front (pre-inference):** the company profile (service lines, turnover, references, certificates) and a short glossary of Polish procurement terms. This is the small, always-relevant context Anthropic compares to Claude Code loading CLAUDE.md first (P3).

**Just in time, narrowing:**

1. **Filter.** Structured questions (open, in Silesia, deadline after 15 January, value above X) go to gold tables, never to vectors. The agent keeps only tender IDs and one-line summaries.
2. **Search.** Hybrid search over chunked notice and document text, restricted with metadata filters (country, CPV prefix, deadline). Hybrid matters here because tender text is full of exact identifiers (CPV codes, notice numbers, certificate names) that pure vector search misses. AI Search combines vector similarity with BM25 using Reciprocal Rank Fusion and returns at most 200 results per hybrid query ([AI Search docs](https://docs.databricks.com/aws/en/ai-search/ai-search)).
3. **Read.** `get_tender(tender_id, sections=[...])` returns only the requested sections of the parsed document. This is progressive disclosure: the agent pays tokens for a full requirements section only after search has shown it is relevant.

**Chunking: `ai_prep_search` (Beta).** It takes `ai_parse_document` output and produces semantic chunks with two texts: `chunk_to_retrieve` (raw text shown to the model) and `chunk_to_embed` (the chunk enriched with title, section header, page and a one-sentence document summary). Embedding the enriched text while returning the raw text is the current Databricks way to give each chunk its document context. The output is written to a Delta table with `chunk_id` as primary key and indexed ([ai\_prep\_search docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_prep_search)).

**Index choices:**

| Choice | Value | Why |
| --- | --- | --- |
| Index type | Delta Sync, Databricks-managed embeddings | Stays in sync with the chunk table; the managed AI Search MCP server requires managed embeddings |
| Endpoint | Standard | Supports continuous sync and column selection; storage-optimized lacks both and adds about 250 ms per query |
| Source table | Change data feed on | Required for Delta Sync on standard endpoints |
| Filter columns | `country`, `cpv_prefix`, `deadline`, `doc_type`, `tender_id` | Lets search follow step 1's filters |
| Query mode | Hybrid | Exact identifiers (see step 2) |

**How the agent calls it.** Through the Databricks-managed AI Search MCP server, verified on in this workspace. It requires an index with Databricks-managed embeddings, which this design already uses, and it keeps tool access governed in Unity Catalog. The trade-off is that the server, not our code, shapes the tool output, so the index returns few columns (tender ID, section, page, chunk text) and a low result count. If traces show the output is still too verbose, the fallback is the AI Bridge `VectorSearchRetrieverTool` wrapped in a concise custom tool ([Connect agents to unstructured data](https://docs.databricks.com/aws/en/agents/custom-agents/unstructured-retrieval-tools)).

**Not used, and why.** Reranking is listed as an AI Search feature but the page gives no details, so it is an experiment, not a dependency. Genie Search, which indexes Drive, Jira and Confluence for Genie One, needs an account admin, so it is out of reach and not needed here.

## Agent design

One LangGraph agent, scaffolded and deployed with the Agent Bricks CLI, runs on Agent Runtime with four tools, and keeps sessions and long-term memory on the Free Edition Lakebase project. This is the path Databricks recommends for new code-based agents ([legacy offerings](https://docs.databricks.com/aws/en/agents/legacy/), [Deploy agents](https://docs.databricks.com/aws/en/agents/deploy/)).

**Pattern: a single agent.** Databricks describes a continuum from deterministic chains through single agents to multi-agent systems and advises adding complexity only when needed ([design patterns](https://docs.databricks.com/aws/en/generative-ai/guide/agent-system-design-patterns)). Tender Radar is one domain with four tools, which is the single-agent case. The analytics work still gets a clean context: the Genie Agent acts as a sub-agent that answers in its own context and returns only a condensed result (P6).

**Compute stack:**

| Layer | Choice | Why |
| --- | --- | --- |
| Harness | LangGraph template (`agentbricks init --framework langgraph`) | One of the two CLI templates; it includes a browser chat app, so no separate UI is needed |
| Agent server | `DurableAgentServer` | Recommended for new agents; run state survives restarts |
| Runtime | Agent Runtime (a Databricks App named `agent-bricks-<name>`) | Model Serving is legacy for agents |
| Tracing | MLflow experiment bound in `agent.toml` | On by default; feeds evaluation and monitoring |

The Agent Bricks CLI is Beta. Pin its version, and note that `agentbricks dev` runs locally, so point it at the Lakebase project with your own credentials when testing memory, and confirm on a deployed agent.

**Tools (P5: few, consolidated, concise):**

| Tool | Kind in `agent.toml` | Auth | Returns |
| --- | --- | --- | --- |
| `tenders_find` | `uc_function` (SQL table function on gold) | `app` (the only mode for UC functions) | Tender ID, title, buyer, deadline, value, fit score; paged, 10 per page |
| `tenders_search_text` | `Managed AI Search MCP server` | app | Tender ID, section, page, chunk text; few columns and a low result count, set on the index |
| `tenders_get` | `uc_function` | `app` | Extracted requirement fields with citations, plus raw text of the requested sections only |
| `tenders_analytics` | `genie_agent` | `user` | Genie's answer and its SQL, as a short summary |

Why these four: each maps to one step of the retrieval design, none overlaps, and the shared `tenders_` prefix namespaces them. Every tool takes a `response_format` of `concise` or `detailed`, returns human-readable IDs, and returns specific, actionable error messages, following Anthropic's tool-design guidance. There is no raw-SQL tool: Databricks' tool-selection guidance says curated semantics are more accurate than an agent writing SQL against raw tables.

**`agent.toml` (sketch, keys from the CLI docs):**

```toml
schema_version = 1

[agent]
framework = "langgraph"
server = "agentbricks"

# No [memory_store] or [session_store]: Agent Memory Sessions is off in this
# workspace. Sessions and long-term memory use a LangGraph Postgres checkpointer
# and store on the Free Edition Lakebase project, configured in the agent code.

[tracing]
experiment_name = "/Shared/agentbricks_traces/tender-radar"

[[tools]]
id = "tenders_find"
auth = "app"
source = { kind = "uc_function", function = "tender_radar.agent.tenders_find" }

[[tools]]
id = "tenders_get"
auth = "app"
source = { kind = "uc_function", function = "tender_radar.agent.tenders_get" }

[[tools]]
id = "tenders_analytics"
auth = "user"
source = { kind = "genie_agent", space_id = "<space-id>" }

# tenders_search_text: the managed AI Search MCP server for
# tender_radar.agent.tender_chunks_idx, added with `agentbricks tools add`
# after `agentbricks mcp discover` lists it. The exact tool kind is whatever
# the CLI writes here; do not hand-edit it.
```

**Context management inside a conversation:**

- **System prompt at the "right altitude":** role, the three-step retrieval strategy, the citation rule, and a few canonical examples. Start minimal on the best available model, then add instructions only for failures seen in evaluation.
- **Sessions** hold the transcript of one conversation (managed, Lakebase-backed).
- **Clearing old tool results** keeps long sessions inside the budget. Anthropic calls this the lightest form of compaction. I did not find a built-in for it in the CLI templates, so it is implemented in the graph.
- **Citations are mandatory:** every claim names a tender ID and section or page, which `ai_extract` citations make possible.

**Sessions and long-term memory: the Free Edition Lakebase project.** Agent Memory Sessions is off in this workspace and a Free Edition user cannot switch it on, so the agent uses Databricks' documented self-managed pattern on the one Lakebase project Free Edition allows: a LangGraph Postgres checkpointer holds each conversation's history, and a LangGraph Postgres store holds long-term memory keyed by user, such as "we never bid below 200,000 PLN" or "prefers answers in Polish". The agent's app service principal connects with a short-lived OAuth token, and the project scales to zero when idle. Databricks now labels this self-managed approach legacy next to managed memory, so the write-up should say it is a Free Edition constraint, not a preference. The company profile stays a Unity Catalog table, because the batch scoring job also reads it.

If Agent Memory Sessions is ever switched on, moving over means replacing the checkpointer and store with the managed session and memory stores; the graph and the tools stay the same.

**Model.** Chosen by evaluation, not up front, from the models Foundation Model APIs serve in the workspace. Where it is available, the agent calls them through Unity AI Gateway, which Databricks describes as one API for frontier, open and external models with rate limits, guardrails and usage tracking, so the model can change without code changes. I could not confirm which models Free Edition serves or whether Unity AI Gateway is available there; without it, the agent calls the pay-per-token endpoints directly.

## Genie Agent and the semantic layer

One curated Genie Agent over the gold tables does two jobs: it is the low-code baseline in the evaluation, and it is the analytics tool the code agent calls. Genie Agents are the official replacement for the legacy Knowledge Assistant and Supervisor Agent ([legacy offerings](https://docs.databricks.com/aws/en/agents/legacy/)).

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
| `mv_tenders` | One row per lot | country, NUTS region, buyer type, CPV division, procedure type, publication month, open or closed, fit band | tender count, lot count, total and average estimated value (EUR and PLN), open value, share of lots above the fit threshold, trailing 12-month value (window measure) |
| `mv_awards` | One row per awarded lot | the same, plus winner size where published | awarded value, bids received (average), single-bid share |

`mv_awards` uses result notices only, so it covers past tenders, not open ones. Joins are declared in the YAML (star schema over the lot fact); query-time joins are Beta, so the design avoids them.

**How it is queried.** Every measure goes through `MEASURE()` and `SELECT *` is not allowed. The Genie Agent and dashboards handle that themselves. The code agent reaches metric views through the Genie tool (`tenders_analytics`). The docs do not say whether a metric view can be queried inside a Unity Catalog SQL function; if the day-one spike shows it can, a deterministic `tenders_metric` function is an experiment worth scoring against the Genie tool, but it is not a fifth tool by default.

**Genie Ontology: the metric views become modeled knowledge.** Genie Ontology (GA since 11 November 2026, available in this workspace) is the context layer that Genie One and Genie Code search. It combines modeled knowledge, curated in Unity Catalog semantics (metric views, domains, Pages, certification), with learned knowledge that Genie extracts from metric views, dashboards, queries and Genie Agents, and it ranks modeled knowledge higher ([Genie Ontology](https://docs.databricks.com/aws/en/genie/genie-ontology/)). It starts empty and fills as assets appear. Three small additions turn Tender Radar's definitions into modeled knowledge:

1. Certify `mv_tenders`, `mv_awards` and the gold tables they read.
2. Create a Unity Catalog Domain "Public procurement" holding the metric views, the gold tables and the Genie Agent.
3. Write a Page "Tender Radar glossary" that defines CPV code, lot, procedure type, award criteria, EU thresholds and the fit score, and links to the metric views.

Snippets follow Unity Catalog permissions and cannot be edited directly, so a wrong snippet is fixed in its source asset or overridden by a modeled definition. Unity Catalog Metrics as a separate product is not relied on; plain metric views carry the numbers.

**Genie Agent volumes (Beta, verified on):** attaching the Volume with the tender PDFs lets the Genie Agent answer over the documents as well as the metric views. It becomes a fourth evaluation variant, A+, which tests whether the low-code path with documents already closes the gap to the code agent.

**Tuning tool: Genie Workbench (optional).** [Genie Workbench](https://github.com/databricks-solutions/databricks-genie-workbench) is an open-source tool from databricks-solutions for creating, scoring and optimizing Genie Agents: it drafts an agent from requirements and Unity Catalog tables, scores it with a rule-based "IQ scan", and tunes it against benchmark questions with an Auto-Optimize pipeline. It is worth using in Phase 3 because the Genie Agent is both baseline A and the analytics tool of variant C, so improving it lifts both. How it fits Free Edition:

- It runs only as a Databricks App, so it takes one of the 3 app slots. Start it only while tuning; Free Edition stops apps after 24 hours anyway.
- Run it without Lakebase. Lakebase is optional for it (history and sessions then live in memory), and the single Lakebase project is reserved for agent sessions and memory.
- The installer needs roughly workspace-admin rights, which a Free Edition user has in their own workspace (untested).
- Databricks support does not cover it; issues go to GitHub on a best-effort basis. It is tooling, never a runtime dependency.

**Guard against overfitting.** Auto-Optimize tunes against benchmark questions. If those overlap the evaluation set, variant A's score is inflated. Tune on a separate set of about 30 questions, and keep the frozen evaluation set held out, as P7 requires.

**Genie One: a variant and an outside door, not the agent's analytics tool.** The Genie One MCP server (`system.ai.genie_one_mcp`, Beta, verified on) answers natural-language questions across the whole workspace through Chat in Genie One, grounded in Genie Ontology ([Genie One MCP server](https://docs.databricks.com/aws/en/agents/mcp-tools/genie-mcp)). The agent keeps the curated Genie Agent as `tenders_analytics`: its scope is one domain, Genie Workbench tunes it, and its answers are easy to evaluate. Genie One is used twice instead: as evaluation variant D, and as the way to ask Tender Radar from Claude or ChatGPT through Databricks' Genie plugins, which use default OAuth apps. It is billed as Chat in Genie One, so it runs in the weekly evaluation and in demos, not on every request.

## Evaluation and observability

Five variants answer the same fixed question set and are scored with MLflow 3 on quality, latency and cost; the winner ships, and the same scorers then monitor production traffic. The MLflow 2 Agent Evaluation API is legacy; the current entry point is `mlflow.genai.evaluate()` ([migration guide](https://docs.databricks.com/aws/en/mlflow3/genai/agent-eval-migration)).

**The experiment:**

| Variant | How it works | What it tests |
| --- | --- | --- |
| A. Genie only | Genie Agent on the gold tables and metric views | How far curated semantics go with no code |
| A+. Genie with documents | The same Genie Agent with the tender PDF Volume attached | Whether the no-code path with documents closes the gap to C |
| B. Classic RAG | Fixed chain: one hybrid search, top-k chunks into the prompt, one answer | The pre-inference retrieval baseline |
| C. Just-in-time agent | The agent from the previous section | Whether tool-driven narrowing beats B, and at what cost |
| D. Genie One over the ontology | The same questions sent to the Genie One MCP server | Whether workspace-wide ontology context matches a curated Genie Agent |

**Variant A+: Genie with documents.** The same Genie Agent with the tender PDF Volume attached (Beta, verified on in this workspace). It answers the question a reviewer will ask first: does the low-code path, given the documents, already match the code agent?

**Variant D: Genie One over the ontology.** If D scores close to A, the ontology work (certified metric views, the Domain and the glossary Page) carries the answers without a curated space; if not, the curated Genie Agent earns its place. Either result is worth reporting.

Variant B is a deliberate deterministic chain, the pattern Databricks lists for "static pipelines such as basic RAG". Comparing it with C on the same data is the most useful finding the project can produce.

**Evaluation set (about 80 questions, written before building variant C):**

- Field lookups: "What is the bid deposit for tender X?"
- Filtered discovery: "Open IT tenders in Silesia over 500,000 PLN closing in January."
- Cross-document comparison: "Which of these three tenders has the lightest experience requirements?"
- Analytics: "Total value of hospital imaging tenders in Poland in 2026."
- Unanswerable: questions the data cannot answer, where the right answer is to say so.

Each row carries `expectations` (expected facts and, where relevant, expected tool calls).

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

Multi-turn judges (such as `ConversationCompleteness`) score whole sessions once the agent is conversational.

**Loop:** trace everything (on by default in `agent.toml`), read failing traces, fix prompt, tools or data, rerun the set. Anthropic's tool-design guidance recommends exactly this: realistic multi-step tasks with verifiable outcomes, tracking accuracy, tool calls, tokens and errors, with a held-out set against overfitting.

**Production monitoring:** the same scorers run on a sample of live traces. Thumbs up/down from the chat UI is logged as MLflow feedback and reviewed weekly; useful cases join the evaluation set.

## Governance and security

Every data asset, tool and agent is a Unity Catalog object with least-privilege grants, and the agent acts either as its own service principal or as the requesting user, chosen per tool.

**Catalog layout:** one catalog `tender_radar` with schemas `raw` (Volume), `bronze`, `silver`, `gold`, `agent` (UC function tools), `eval` (evaluation sets and results) and `review` (low-confidence extractions). Dev and prod are separate schema prefixes from the bundle targets, since Free Edition has one workspace.

**Identities and auth modes** ([Agent Runtime](https://docs.databricks.com/aws/en/agents/deploy/agent-runtime), [Agent Bricks CLI](https://docs.databricks.com/aws/en/agents/custom-agents/agent-bricks-cli)):

| Identity | Used for | Grants |
| --- | --- | --- |
| Agent's app service principal | UC function tools (`auth = "app"`), AI Search queries | `EXECUTE` on `agent` functions; `SELECT` on the index and gold tables they read |
| Requesting user (`auth = "user"`) | Genie Agent tool | The user's own grants; also `CAN RUN` on the Genie Agent |
| CI identity | Bundle and agent deployment from GitHub Actions | Deploy rights only; no data access beyond what the bundle needs |

Two documented details matter here. `agentbricks deploy` grants only resources declared in `agent.toml`; tables behind a Genie Agent must be granted by hand. And user-auth tools fail for direct bearer-token callers, so tests that call the endpoint from CI use app-auth tools only.

**Why user auth for Genie.** With `auth = "user"`, Unity Catalog permissions of the person asking decide what analytics they see. That is the governed default for business data even in a one-user project, and it shows the on-behalf-of pattern to a reviewer.

**Guardrails in data, not only in prompts:** the agent has no write tools and no raw SQL, so prompt injection inside a tender PDF cannot change data or reach other tables. Tool outputs are treated as data in the system prompt.

## Repo layout and CI/CD

One repository with two deployable units: a Declarative Automation Bundle for data, search and the Genie Agent, and an Agent Bricks project for the agent. GitHub Actions validates, tests and deploys both.

```
tender-radar/
├── databricks.yml              # bundle: targets dev/prod, variables
├── resources/                  # pipeline, jobs, AI Search endpoint + index, Genie Agent
├── src/
│   ├── pipeline/               # bronze/silver/gold as .py/.sql source files
│   ├── sql/agent_tools/        # UC table functions: tenders_find, tenders_get
│   └── semantics/              # table comments, metric view YAML
├── agent/                      # created by `agentbricks init --framework langgraph`
│   ├── agent.toml
│   └── ...                     # graph, Lakebase checkpointer and store, prompts, tests
├── eval/                       # evaluation set, scorers, run_eval.py
├── ingest/                     # TED fetcher run by GitHub Actions
└── .github/workflows/          # ingest.yml (daily), ci.yml (PR), deploy.yml (main)
```

**Why bundles for everything except the agent.** Bundles can now declare AI Search endpoints and indexes and Genie Agents as well as pipelines and jobs ([bundle release notes](https://docs.databricks.com/aws/en/release-notes/dev-tools/bundles)). The agent is the exception because `agent.toml` and `agentbricks deploy` are its documented source of truth: deploy grants its service principal access to its tools and rolls out the app.

**Workflows:**

| Workflow | Trigger | Steps |
| --- | --- | --- |
| `ingest.yml` | Daily schedule | Fetch new TED notices, upload to the Volume |
| `ci.yml` | Pull request | `databricks bundle validate`, unit tests (parsers, tool functions), `agentbricks doctor` |
| `deploy.yml` | Merge to main | `databricks bundle deploy -t prod`, then `agentbricks deploy --no-wait` and `agentbricks deployments wait`, then the evaluation run; deploy fails if scores drop below the last release |

**CI authentication.** Free Edition has no account console or account-level APIs, and GitHub OIDC federation needs a service principal in the account with a federation policy, so secretless CI is most likely not possible here. Use a workspace service principal with an OAuth secret if the workspace lets you create one; otherwise a personal access token in GitHub encrypted secrets, short-lived and rotated. The write-up can contrast this with the secretless setup a full account allows.

## Delivery plan

Six phases, each closed by a gate; the agent comes only after the data, the evaluation set and two simpler baselines exist.

The evaluation set is written before the agent is built.

| Phase | Work | Gate |
| --- | --- | --- |
| 0. Verification spike | Run the day-one checklist; record what Free Edition actually allows | Every checklist item passes or has a chosen fallback |
| 1. Data foundation | TED fetcher, Volume, pipeline from bronze to gold with XML parsing, bundle and CI | A week of green daily runs |
| 2. Document intelligence and search | ai_parse_document, ai_extract v2.1, ai_prep_search, AI Search index, metric views, Domain and glossary Page | Per-field extraction accuracy measured on 30 labelled documents |
| 3. Evaluation set and baselines | About 80 questions; tune the Genie Agent (A, A+); build the RAG chain (B); score A, A+, B and Genie One (D) | Evaluation set frozen; A tuned on separate questions; A, A+, B and D scored |
| 4. Just-in-time agent | Agent Bricks CLI project, four MCP tools, Lakebase sessions and memory, deploy, score variant C | C compared with the baselines on quality, latency and cost; winner chosen |
| 5. Ship and write up | Evaluation gate in deploy.yml, production monitoring, write-up of the RAG vs just-in-time results | |

The order follows P1 and P7: if the Genie Agent or the classic RAG chain already answers the evaluation set well, the just-in-time agent has to earn its extra latency and cost, and the write-up says so either way.

## Open questions and unverified items

These are the points the docs did not settle. Each is resolved by the day-one spike or by the evaluation, not by guessing.

| Item | Why it is open | How to settle it |
| --- | --- | --- |
| Agent Runtime and Agent Bricks CLI on Free Edition | The Free Edition limits page does not mention them; the CLI is Beta | CLI verified on; deploy a hello-world agent to confirm Agent Runtime |
| Managed sessions and memory on Free Edition | Beta, enabled from the Previews page | Settled: not on, so sessions and memory use the Lakebase project |
| Managed MCP Servers preview | Public Preview, enabled by a workspace admin | Settled: verified on |
| AI Functions availability and quota | Region-dependent; Free Edition stops compute for the day when quota runs out | Parse 20 documents, read the cost in system tables, set the daily cap |
| `ai_prep_search` | Beta; output schema may change on a major version | Pin the version; keep a fixed-size chunking fallback |
| AI Search tool kind in `agent.toml` | Was not documented | Settled: the managed AI Search MCP server, added with `agentbricks tools add` |
| Domains, Pages and certification for a Free Edition user | GA, but they may need privileges a Free Edition user lacks | Try all three on day one; if refused, metric view comments and synonyms still feed learned knowledge |
| Genie One cost on the Free Edition quota | Billed as Chat in Genie One | Run variant D only in the weekly evaluation and watch the quota |
| Clearing old tool results | No built-in found in the CLI templates | Implement in the graph; watch token counts in traces |
| Which LLMs Free Edition serves, and whether Unity AI Gateway fronts them | Not stated | List serving endpoints in the workspace |
| Procurement documents beyond TED notices | No uniform API found; they sit on buyer platforms | Curate a sample by hand; check each platform's terms before automating |
| OAuth federation for CI on Free Edition | Not confirmed | Likely not possible (no account console); use an OAuth secret or a token |
| AI Search reranking | Listed as a feature, no details on the page | Treat as an experiment on variant C |

## Sources

All pages below were opened while writing this plan (1 December 2026).

**Context engineering and agent design**

- [Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) (Anthropic)
- [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents) (Anthropic)
- [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) (Anthropic)
- [The impact of relevance in context engineering for AI agents](https://www.elastic.co/search-labs/blog/context-engineering-relevance-ai-agents-elasticsearch) (Elastic)

**Databricks agents**

- [What is Agent Bricks?](https://docs.databricks.com/aws/en/agents/agent-system-design-patterns)
- [Legacy agent offerings](https://docs.databricks.com/aws/en/agents/legacy/)
- [Deploy agents on Databricks](https://docs.databricks.com/aws/en/agents/deploy/)
- [Agent Runtime](https://docs.databricks.com/aws/en/agents/deploy/agent-runtime)
- [Agent Bricks CLI](https://docs.databricks.com/aws/en/agents/custom-agents/agent-bricks-cli)
- [Agent memory and sessions](https://docs.databricks.com/aws/en/agents/custom-agents/stateful-agents)
- [Agent memory](https://docs.databricks.com/aws/en/agents/agent-memory/managed-memory)
- [Databricks managed MCP servers](https://docs.databricks.com/aws/en/agents/mcp/managed-mcp)
- [Connect agents to unstructured data](https://docs.databricks.com/aws/en/agents/custom-agents/unstructured-retrieval-tools)
- [Agent system design patterns](https://docs.databricks.com/aws/en/generative-ai/guide/agent-system-design-patterns)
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
