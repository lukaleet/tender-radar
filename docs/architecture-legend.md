# Reference architecture legend: data flow with key choices

How the numbered parts of the [Tender Radar reference architecture canvas](https://claude.ai/artifact/KcQNcntSrtkbnAEqGzyd5n) work together, and why. Updated on 2 December 2026 after the verification spike; [what the first version got wrong](#what-the-first-version-got-wrong) is listed at the end.

## 1. Ingest outside the platform

GitHub Actions fetches new TED notices and the ECB's daily euro exchange rates, within TED's fair-use limits, and uploads them with the Databricks CLI to a `landing` Volume per source in the bronze catalog. A hand-picked sample of procurement documents and the company profile are uploaded by hand.

**Key choice:** Free Edition limits outbound internet, so fetching happens outside Databricks.

## 2. Tender data lakehouse

One catalog per medallion layer, filled by one pipeline. Bronze holds raw files read once by Auto Loader; silver holds parsed notices, cited requirements and search chunks; gold holds open tenders, the metric views, the company profile and daily fit scores.

**Key choice:** one incremental pipeline, so each document is processed and paid for once.

## 3. Extract-first document intelligence

A deterministic parser handles eForms XML. On procurement documents, ai_parse_document and ai_extract 2.1 produce typed requirements with citations and confidence; ai_prep_search makes context-enriched chunks. Low-confidence fields go to a review queue. A Lakeflow job scores new notices against the profile with ai_query, incrementally.

**Key choice:** structure at ingest, so most questions become SQL instead of retrieval; batch scoring is a workflow, not an agent.

## 4. Context services, governed in Unity Catalog

A hybrid Delta Sync AI Search index over the chunks; Unity Catalog table functions over gold; a curated Genie Agent, built as a Genie space, over the metric views. They are the agent's four tools: tenders_find and tenders_get (UC functions), tenders_analytics (Genie, run as the user) and tenders_search_text (the index query API, because the managed search MCP tool takes no filters).

**Key choice:** few consolidated tools with concise outputs, governed in Unity Catalog, and no raw SQL tool.

## 5. The agent: Agent Bricks, hybrid context

One LangGraph agent on the Agent Bricks template: agent.toml declares its tool bindings, tracing and prompts, and the Agent Bricks CLI scaffolds, runs and inspects it. The bundle deploys it as a Databricks App, because agentbricks deploy cannot create its managed Runtime Store on Free Edition. Sessions and long-term memory are a LangGraph checkpointer and store on Lakebase, as managed memory is not available. Model calls go through Unity AI Gateway to an explicit system.ai model. The profile goes into context up front; tenders are filtered, searched, then read only where needed, and every claim cites a tender and section.

**Key choice:** a single agent with just-in-time retrieval, not a multi-agent system or classic RAG.

## 6. Tender Radar chat app

Users chat in the Agent Bricks chat UI, served by the same app. The Genie tool runs on behalf of the signed-in user, so their own Unity Catalog grants decide what analytics they see.

**Key choice:** no separate app to build; one of three Free Edition app slots.

## 7. Conversations in Genie, and dashboards

The same questions work without the app. The Genie Agent answers in Databricks from the same UC table functions, metric views and extracted requirement tables; Genie One answers across the workspace from Genie Ontology, and from Claude or ChatGPT through the Genie One MCP server. AI/BI dashboards show spend, pipeline and fit.

**Key choice:** metric views are the single source of truth for numbers, and every door reads the same governed definitions, so no LLM adds numbers up and the answers agree.

## 8. Quality and delivery with MLflow 3

A fixed evaluation set compares four variants with mlflow.genai.evaluate and MLflow 3 judges: the Genie Agent (A), a classic RAG chain (B), the agent (C) and Genie One (D). Traces go to an MLflow experiment, prompts to the MLflow Prompt Registry. Each deploy runs a smoke set; the full set runs weekly.

**Key choice:** evaluation decides RAG versus just-in-time, not opinion.

_Beta or Public Preview as of December 2026: Agent Bricks, managed MCP, the Genie One MCP server, ai_prep_search and app user scopes; Genie Ontology is GA. Verified here: Unity AI Gateway, Agent Bricks deployed by a bundle, managed MCP, Genie One, Genie calling UC functions. Not available here: Genie Agent volumes, managed agent memory. Personal project, not an official Databricks document._

## What the first version got wrong

The first canvas and legend (1 December 2026) were drawn from documentation before anything ran in the workspace. Sources for each correction are in [spike-results.md](spike-results.md).

**Wrong from the start.** These did not need a test to spot:

| Part | The first version said | What holds |
| --- | --- | --- |
| 5 | Unity AI Gateway serves "models for agent and AI Functions" | AI Functions are not routed through Unity AI Gateway; the gateway carries the agent's model calls |
| 8 | "Bundles deploy only when scores hold" | That clashed with the plan's own quota rule. Each deploy runs a smoke subset; the full evaluation runs weekly |
| 7 | Certified metric views, a Domain and a Page, shown as done | All three are GA but untested for a Free Edition user; they are still a Phase 0 check |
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
| 4, 7 | A curated Genie Agent, declared as such | The Genie Agent API returns 404 here; the Genie Agent is built as a Genie space, the same product under its earlier name (A4) |
| Footer | "Genie volumes verified on"; "Unity AI Gateway not yet confirmed" | The reverse: volumes are refused, and the gateway serves 8 `system.ai` chat models, none of them Claude (A6) |

**Changed by later decisions,** not errors: one catalog per medallion layer with a `landing` Volume per source (the catalogs come from SQL, because the bundle's `catalogs` resource fails, B1); the Genie Agent and Genie One became doors for users, sharing the agent's UC functions (B12, B13); Agent Bricks and MLflow 3 became requirements, with prompts in the MLflow Prompt Registry; sessions and memory move to a new Lakebase project declared in the bundle.
