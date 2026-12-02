# Reference architecture legend: data flow with key choices

How the numbered parts of the [Tender Radar reference architecture canvas](https://claude.ai/artifact/KcQNcntSrtkbnAEqGzyd5n) work together, and why.

## 1. Ingest outside the platform

GitHub Actions fetches new TED notices daily within TED's fair-use limits and uploads them to a UC Volume with the Databricks CLI. A hand-picked sample of procurement documents and the company profile are uploaded by hand.

**Key choice:** Free Edition limits outbound internet, so fetching happens outside Databricks.

## 2. Tender data lakehouse

Bronze holds raw files read once by Auto Loader. Silver holds parsed notices, cited requirements and search chunks. Gold holds open tenders, the metric view, the company profile and daily fit scores.

**Key choice:** one pipeline, incremental, so each document is processed and paid for once.

## 3. Extract-first document intelligence

A deterministic parser handles eForms XML. ai_parse_document and ai_extract 2.1 turn free text and PDFs into typed requirements with citations and confidence; ai_prep_search makes context-enriched chunks. Low-confidence fields go to a review queue. A Lakeflow job scores new notices against the profile with ai_query.

**Key choice:** structure at ingest, so most questions become SQL instead of retrieval; batch scoring is a workflow, not an agent.

## 4. Context services, the agent's only routes to data

A hybrid Delta Sync AI Search index over the chunks; Unity Catalog functions over gold; a curated Genie Agent over the metric views. The agent reaches all three through Databricks-managed MCP servers, as four tools: tenders_find, tenders_get, tenders_search_text and tenders_analytics.

**Key choice:** few, consolidated tools with concise outputs, governed in Unity Catalog, and no raw SQL tool.

## 5. The agent: hybrid context

One LangGraph agent from the Agent Bricks CLI runs on Agent Runtime. Agent sessions and long-term memory live in the Free Edition Lakebase project as a LangGraph Postgres checkpointer and store, because managed memory is off and a Free Edition user cannot switch it on. The company profile goes into context up front; tenders are filtered, searched, then read only where needed, and every claim cites a tender and section. Model calls from the agent and from the AI Functions go through Foundation Model APIs, governed by Unity AI Gateway where Free Edition offers it.

**Key choice:** a single agent with just-in-time retrieval, not a multi-agent system or classic RAG.

## 6. Tender Radar chat app

Users chat with the agent in the chat UI that ships with the CLI project, served on Databricks Apps. Their sign-in carries through, so the Genie tool runs with their own permissions.

**Key choice:** no separate app to build; one of three Free Edition app slots.

## 7. Analytics for the bid team

The same Genie Agent answers analytics questions directly, and AI/BI dashboards show spend, pipeline and fit scores. Genie One, also reachable from Claude or ChatGPT through the Genie One MCP server, answers across the workspace from Genie Ontology, where certified metric views, a Public procurement Domain and a glossary Page are the modeled knowledge.

**Key choice:** metric views are the single source of truth for numbers. Genie, dashboards, the agent and the evaluation ground truth all read the same governed definitions, so no LLM ever adds numbers up.

## 8. Quality and delivery

A fixed evaluation set compares five variants with MLflow 3 judges: Genie only (A), Genie with the tender PDFs attached as a Volume (A+), a classic RAG chain (B), the just-in-time agent (C) and Genie One over the ontology (D). The same judges run on live traces, and bundles deploy only when scores hold.

**Key choice:** evaluation decides RAG versus just-in-time, not opinion.

_Agent Bricks CLI, managed MCP servers, the Genie One MCP server, ai_prep_search and Genie Agent volumes are Beta or Public Preview as of December 2026; Genie Ontology is GA. The CLI, managed MCP, Genie One MCP, Genie volumes and Genie Ontology are verified on in this workspace; Unity AI Gateway is not yet confirmed. Personal project, not an official Databricks document._
