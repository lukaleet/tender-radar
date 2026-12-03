# Tender Radar: notes for Claude

Read `docs/plan.md` before making design changes. It is the source of truth for decisions; if code and plan disagree, raise it instead of silently picking one. `docs/build-plan.md` holds the ordered work and open items; `docs/spike-results.md` holds the evidence for every verified claim.

## Environment facts (verified 2 December 2026)

- Databricks Free Edition, CLI profile `free-edition`. The owner's user is in the workspace `admins` group, but the Previews page is not available and there is no account admin, so nothing that needs a Previews toggle, an account console or account-level APIs is available. The owner can create catalogs with SQL (`CREATE CATALOG`, Default Storage); the catalogs API and the bundle's `catalogs` resource fail ("Metastore storage root URL does not exist").
- Tooling: Databricks CLI v1.29.0; Agent Bricks CLI 0.11.0 (`databricks-agentbricks`, a uv tool).
- Verified on: Unity AI Gateway (8 `system.ai` chat models, no Claude model); embeddings including `databricks-qwen3-embedding-0-6b`; managed MCP servers for UC functions, Genie Agents and AI Search (query string only, no filters); Genie One MCP server; Genie Agents through the Genie API and the bundle's `genie_spaces` resource (Genie Agents were formerly called Genie spaces; the API paths (`/api/2.0/genie/spaces`), the `space_id` field, the CLI's `genie` commands and the bundle's `genie_spaces` resource keep the old name); AI Search endpoints and `HYBRID` Delta Sync indexes from a bundle; Agent Bricks custom server deployed as an app; the default template deployed by a bundle (in-process Runtime Store) with a UC function tool as the app, the Genie tool on behalf of the user (`user_api_scopes: [genie]`), a filtered search tool and its chat UI (browser session included); one pipeline publishing to three catalogs; a Genie Agent calling a UC table function, and Genie One answering from tables; start after stop from the CLI; the ECB rates API (from outside Databricks); Genie Ontology (empty until assets exist).
- Not available: Agent Memory Sessions; the bundle's `genie_agents` resource (it calls `POST /api/2.0/genie/agents`, which returns 404); the Agent Bricks default server under `agentbricks deploy` (its managed Runtime Store fails: "Scale-to-zero must be enabled for this workspace tier"); a Volume on a Genie Agent (`REQUIRED_MODEL_NOT_AVAILABLE`); trace span upload from an app (connection refused to the workspace storage host); Unity Catalog trace storage (Private Preview).
- Not yet checked: AI Functions on real documents and their cost, `ai_prep_search`, metric views with `MEASURE()`, Domains, Pages and certification, a Lakebase project from the bundle, trace span upload from a serverless job, a service principal calling the agent endpoint, a Lakebase-backed Agent Bricks Runtime Store, Agent Bricks prompt and model bindings, text search inside Genie, MLflow 3 evaluation datasets, LoggedModel versions and labeling sessions.
- Current workspace objects: no Lakebase project and no AI Search endpoint yet; the app `detective-series` belongs to another project and holds one app slot. All spike objects are deleted.
- Free Edition limits that shape the design: serverless only, restricted outbound internet (so TED fetching runs in GitHub Actions), 1 SQL warehouse, 1 AI Search endpoint, 3 apps, 1 Lakebase project, managed stores must have scale-to-zero, 1 active pipeline per type, daily quotas that stop compute when exceeded, no commercial use.

## Decisions not to undo without discussion

- Extract-first: structure documents at ingest; questions about fields are SQL.
- Hybrid context: company profile up front; tenders filtered, searched, then read just in time.
- Agent Bricks and MLflow 3 are required, and current Databricks practice is followed wherever Free Edition allows it; where it does not, record why and the fallback.
- One agent, four tools (`tenders_find`, `tenders_get`, `tenders_search_text`, `tenders_analytics`). The first two are `uc_function` bindings in `agent.toml` (app auth), `tenders_analytics` is a `genie_agent` binding (user auth), and `tenders_search_text` is a local tool over the AI Search query API because the managed MCP tool takes no filters. No raw SQL tool.
- Metric views are the single source of truth for numbers: every measure through `MEASURE()`, no `SELECT *`. No LLM adds numbers up.
- Three doors to the same context: the agent's chat app, the Genie Agent (curated, declared with the bundle's `genie_spaces` resource, with `tenders_find` and `tenders_get` as SQL functions) and Genie One. The Genie Agent is also the agent's analytics tool; the Genie Agent is variant A and Genie One variant D.
- The agent is the Agent Bricks default template (LangGraph): `agent.toml` declares tools, tracing and prompts; the Agent Bricks CLI scaffolds, binds, runs locally and inspects. `agentbricks deploy` fails on Free Edition, so one bundle with one target deploys everything, the agent app included (resources, grants, user scopes, env). Catalogs are the exception: a SQL bootstrap creates them.
- MLflow 3 end to end: tracing, `mlflow.genai.evaluate()` with judges, evaluation datasets, Prompt Registry, version tracking, feedback and monitoring.
- One catalog per medallion layer; in bronze, one schema per source with a `landing` Volume.
- Avoid legacy paths: Model Serving agents, Knowledge Assistant, Supervisor Agent, MLflow 2 Agent Evaluation.

## Working rules

- Don't invent Databricks features, flags or APIs. Check current docs (docs.databricks.com) or the installed CLI (`--help`, `databricks bundle schema`) and say when something is unverified.
- Pass `--profile free-edition` to every Databricks and agentbricks command.
- Pin the Agent Bricks CLI and the `databricks-agentbricks` runtime library (0.11.0) and the `ai_prep_search` version (all Beta). Set the model name explicitly.
- Respect Free Edition quotas: filter in SQL before any LLM call; run full evaluation weekly, not per commit.
- Run destructive commands one at a time and check each result; never let a pipe hide a failed step.
- Writing style for docs and comments: no em dashes or en dashes.
