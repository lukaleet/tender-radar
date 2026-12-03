# Reference architecture legend: data flow with key choices

![Tender Radar reference architecture](reference-architecture.png)

How the numbered parts of the Tender Radar reference architecture above work together, and why. Updated on 2 and 3 December 2026 after the verification spike; [what the first version got wrong](#what-the-first-version-got-wrong) is listed at the end. The image is rendered from its source in [architecture/](architecture/README.md) by `scripts/render_architecture.sh`.

## 1. Ingest outside the platform

GitHub Actions fetches the day's TED XML package, keeps the notices of Polish buyers and checks them against TED search, fetches the ECB's daily euro exchange rates, and uploads them with the Databricks CLI to a `landing` Volume per source in the bronze catalog, signed in as the workspace service principal tender-radar-ingest, which may only write those Volumes. A hand-picked sample of procurement documents and the company profile are uploaded by hand.

**Key choice:** Free Edition limits outbound internet, so fetching happens outside Databricks.

## 2. Tender data lakehouse

One catalog per medallion layer, filled by one pipeline. Bronze holds raw files read once by Auto Loader; silver holds parsed notices, cited requirements and search chunks; gold holds open tenders, the metric views, the company profile and daily fit scores.

**Key choice:** one incremental pipeline, so each document is processed and paid for once.

## 3. Extract-first document intelligence

Two deterministic parsers handle the XML: eForms, and the old TED schema for early 2024. On procurement documents, ai_parse_document and ai_extract 2.1 produce typed requirements with citations and confidence; ai_prep_search makes context-enriched chunks. Low-confidence fields go to a review queue, and a sections table holds notice and document sections for tenders_get. A Lakeflow job scores new notices against the profile with ai_query, incrementally.

**Key choice:** structure at ingest, so most questions become SQL instead of retrieval; batch scoring is a workflow, not an agent.

## 4. Context services, governed in Unity Catalog

A hybrid Delta Sync AI Search index over the chunks; Unity Catalog table functions over gold; a curated Genie Agent over the metric views. They are the agent's four retrieval tools: tenders_find and tenders_get (UC functions), tenders_analytics (Genie, run as the user) and tenders_search_text (the index query API, because the managed search MCP tool takes no filters).

**Key choice:** few consolidated tools with concise outputs, governed in Unity Catalog, and no raw SQL tool.

## 5. The agent: Agent Bricks, hybrid context

One LangGraph agent on the Agent Bricks template: agent.toml declares its tool bindings, tracing and prompts, and the Agent Bricks CLI scaffolds, runs and inspects it. The bundle deploys it as a Databricks App, because agentbricks deploy cannot create its managed Runtime Store on Free Edition. Sessions and long-term memory are a LangGraph checkpointer and store on Lakebase, as managed memory is not available; the user's memories load up front with the profile, and one tool, memory_update, writes them, each only after the user approves it in the chat (D13). The template's Runtime Store also runs on that Lakebase project, so runs survive an app restart. The agent calls a UC model service in Unity AI Gateway, with a system.ai primary model and a fallback; ai_query calls to system.ai models, such as fit scoring, are routed through it too, with usage tracking only. The profile goes into context up front; tenders are filtered, searched, then read only where needed, and every claim cites a tender and section.

**Key choice:** a single agent with just-in-time retrieval, not a multi-agent system or classic RAG.

## 6. Tender Radar chat app

Users chat in the Agent Bricks chat UI, served by the same app. The Genie tool runs on behalf of the signed-in user, so their own Unity Catalog grants decide what analytics they see.

**Key choice:** no separate app to build; one of three Free Edition app slots.

## 7. Conversations in Genie, and dashboards

The same questions work without the app. The Genie Agent answers in Databricks from the same UC table functions, metric views and extracted requirement tables, and in Agent mode it can also search the document text through the `system.ai.dbsql` MCP; Genie One answers across the workspace from Genie Ontology, and the Genie One MCP server takes the same questions from Claude, ChatGPT or any MCP client, with the user's own grants. AI/BI dashboards show spend, pipeline and fit.

**Key choice:** metric views are the single source of truth for numbers, and every door reads the same governed definitions, so no LLM adds numbers up and the answers agree.

## 8. Quality and delivery with MLflow 3

A fixed evaluation set compares four variants with mlflow.genai.evaluate and MLflow 3 judges: the Genie Agent (A), a classic RAG chain (B), the agent (C) and Genie One (D). Traces go to an MLflow experiment, prompts to the MLflow Prompt Registry, and user feedback is logged with each trace. One bundle deploys everything through GitHub Actions, signed in as the service principal tender-radar-ci; each deploy runs a smoke set, and the full set runs weekly in a job that runs as the owner, because Genie's MCP tools do not run for service principals.

**Key choice:** evaluation decides RAG versus just-in-time, not opinion.

_Beta or Public Preview as of December 2026: Agent Bricks, managed MCP, the Genie One MCP server, ai_prep_search and app user scopes; Genie Ontology is GA. Verified here: Unity AI Gateway, Agent Bricks deployed by a bundle (with its Runtime Store and LangGraph state on Lakebase), managed MCP, Genie One, Genie calling UC functions, Genie Agent mode with MCP connections, AI Functions on a real SWZ, MLflow 3 evaluation in a serverless job, CI as a workspace service principal. Not available here: Genie Agent volumes, managed agent memory, `vector_search()` in Genie's own SQL, Unity Gateway guardrails. Personal project, not an official Databricks document._

## What the first version got wrong

The first canvas and legend (1 December 2026) were drawn from documentation before anything ran in the workspace. Sources for each correction are in [spike-results.md](spike-results.md).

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

**Changed by later decisions,** not errors: one catalog per medallion layer with a `landing` Volume per source (the catalogs come from SQL, because the bundle's `catalogs` resource fails, B1); the Genie Agent and Genie One became doors for users, sharing the agent's UC functions (B12, B13); Agent Bricks and MLflow 3 became requirements, with prompts in the MLflow Prompt Registry; sessions and memory move to a new Lakebase project declared in the bundle; the demo company became the fictional Radarek Software (CPV divisions 72 and 48); a second parser covers the old TED schema; the Genie Agent searches document text in Agent mode through the dbsql MCP; the agent gained a fifth tool, memory_update; CI signs in as a workspace service principal that is a workspace admin.
