# Tender Radar: notes for Claude

Read `docs/plan.md` before making design changes. It is the source of truth for decisions; if code and plan disagree, raise it instead of silently picking one.

## Environment facts (verified 2 December 2026)

- Databricks Free Edition. The owner has no workspace or account admin rights, so nothing that needs a Previews toggle, an account console or account-level APIs is available.
- Verified on: Managed MCP Servers, Agent Bricks CLI, Genie Agent volumes, Genie Ontology (empty until assets exist), Genie One MCP server.
- Off: Agent Memory Sessions. Sessions and long-term memory use a LangGraph Postgres checkpointer and store on the single Free Edition Lakebase project.
- Not yet checked: `ai_prep_search`, Unity AI Gateway, an Agent Runtime deploy, creating Domains, Pages and certifications.
- Free Edition limits that shape the design: serverless only, restricted outbound internet (so TED fetching runs in GitHub Actions), 1 SQL warehouse, 1 AI Search endpoint, 3 apps, 1 Lakebase project, daily quotas that stop compute when exceeded, no commercial use.

## Decisions not to undo without discussion

- Extract-first: structure documents at ingest; questions about fields are SQL.
- Hybrid context: company profile up front; tenders filtered, searched, then read just in time.
- One agent, four tools (`tenders_find`, `tenders_get`, `tenders_search_text`, `tenders_analytics`), all through managed MCP servers. No raw SQL tool.
- Metric views are the single source of truth for numbers: every measure through `MEASURE()`, no `SELECT *`. No LLM adds numbers up.
- Genie Agent (curated) is the agent's analytics tool; Genie One is evaluation variant D and an outside door, not the default.
- Bundles declare everything except the agent; `agent.toml` and `agentbricks deploy` own the agent.
- Avoid legacy paths: Model Serving agents, Knowledge Assistant, Supervisor Agent, MLflow 2 Agent Evaluation.

## Working rules

- Don't invent Databricks features, flags or APIs. Check current docs (docs.databricks.com) and say when something is unverified.
- Pin the Agent Bricks CLI and `ai_prep_search` versions (both Beta).
- Respect Free Edition quotas: filter in SQL before any LLM call; run full evaluation weekly, not per commit.
- Writing style for docs and comments: no em dashes or en dashes.
