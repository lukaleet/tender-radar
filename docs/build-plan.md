# Tender Radar: build plan

`docs/plan.md` owns the design decisions. This file turns them into ordered work, records the decisions made on 2 December 2026 and what is still open. Evidence for every verified claim is in [spike-results.md](spike-results.md). Update this file at each phase gate.

## Status (2 December 2026)

- Plan reviewed; the review's findings are resolved in `plan.md` (table below).
- Verification spike, first round: tooling and agent packaging tested against the workspace. Spike objects deleted.
- Verification spike, second round (B1 to B13 in `spike-results.md`): catalogs, one pipeline across three catalogs, ECB rates, Genie volumes, and the agent app deployed by the bundle with all three tool kinds and the chat UI. Spike objects deleted.
- Owner decisions, 2 December 2026: Agent Bricks and MLflow 3 are required; follow current Databricks practice wherever Free Edition allows it; tender conversations should also work in the Genie Agent and Genie One. Spike rows B12 and B13 confirm both Genie doors. `plan.md`, `architecture-legend.md` and the reference canvas are updated.
- The owner's browser check of the chat UI passed, and all round 2 spike objects are deleted.
- Next: the remaining Phase 0 checks, then Phase 1.

## Decisions made on 2 December 2026

| # | Decision | Why |
| --- | --- | --- |
| 1 | One bundle target | Free Edition has one workspace and its permissions cannot be varied; a second target only duplicates AI Function spend |
| 2 | One catalog per medallion layer (`tender_radar_bronze`, `tender_radar_silver`, `tender_radar_gold`); in bronze, one schema per source with a `landing` Volume; the catalogs come from a one-time SQL bootstrap, schemas and Volumes from the bundle | Owner's choice; layout in `plan.md`, Governance. The bundle's `catalogs` resource fails on Default Storage (B1) |
| 3 | The agent is the Agent Bricks default template (`DurableAgentServer`, LangGraph), deployed by the bundle with its resources, grants, user scopes and env. The Agent Bricks CLI (pinned 0.11.0, runtime library pinned too) scaffolds, binds tools, tracing and prompts, runs locally and inspects; `agentbricks deploy` is not used | Owner: Agent Bricks and MLflow 3 are required. The bundle-deployed template runs with its bindings and chat UI (B5 to B9); `agentbricks deploy` fails (A7) |
| 4 | `tenders_find` and `tenders_get` as `uc_function` bindings (app auth); `tenders_analytics` as a `genie_agent` binding (user auth); `tenders_search_text` as a local tool over the AI Search query API | Bindings verified from the app (B6, B7); the managed search MCP tool takes no filters (A2b), the local tool works (B8) |
| 5 | Genie Agent declared with the bundle's `genie_spaces` resource from an exported `.geniespace.json` (Genie Agents were formerly Genie spaces; the API keeps that name) | The newer `genie_agents` resource returns 404 |
| 6 | Metric views applied by a job SQL task | Not a bundle resource type |
| 7 | Model calls through Unity AI Gateway with an explicit `system.ai` model, chosen by evaluation | The scaffold's default model is not served here |
| 8 | Embeddings: `databricks-qwen3-embedding-0-6b` | Multilingual; handled Polish in the spike |
| 9 | A new Lakebase project declared in the bundle, with scale-to-zero | The earlier project was removed; Free Edition requires scale-to-zero |
| 10 | AI Search endpoint created in Phase 2 by the bundle | Avoids an idle endpoint drawing on the quota |
| 11 | Three doors to the same context: the agent's chat app, the Genie Agent (with `tenders_find` and `tenders_get` as SQL functions) and Genie One | Owner. Genie called a UC table function itself (B12); Genie One answered from the tables (B13) |
| 12 | MLflow 3 end to end: tracing, `mlflow.genai.evaluate()`, evaluation datasets, Prompt Registry, version tracking, feedback, monitoring | Owner; the parts not yet tried are checks 0.15 to 0.18 |
| D1 | No window measure in `mv_tenders` v1 | Window measures need YAML 0.1; synonyms and formats need 1.1 |
| D2 | Tool wiring: see 3 and 4 | Replaces the original question about "all through managed MCP" |
| D3 | Smoke evaluation (about 10 app-auth questions) per deploy; full set and all variants weekly; C scored in process | Quota rule; user-auth tools run as whoever calls the endpoint (B7), so CI would see Genie as its service principal, and span data does not upload from the app (B10) |
| D4 | Fit scoring as an incremental job (MERGE unscored open notices) plus a manual "rescore all" | An `ai_query` in a materialized view could recompute everything |
| D5 | Backfill Polish notices from 1 January 2024: XML for all CPV codes, AI extraction only for open tenders in the target divisions | Analytics need history; AI extraction is the quota cost |

## Still open

| Item | Proposal | Settled by |
| --- | --- | --- |
| D6: target CPV divisions and company profile | A small Polish IT services firm; CPV divisions 72 (IT services), 48 (software and information systems), 30 (computing equipment) | Owner, after the TED counts in 0.12 |
| Catalog and schema names | As in decision 2 and `plan.md` | Owner, before Phase 1 creates them |
| Trace span data | Test span upload from a serverless evaluation job; else keep spans only from evaluation runs | Phase 0, with 0.6 |
| Source link "What is Agent Bricks?" in `plan.md` points at the design-patterns page | Find the right page in the Databricks docs | Next docs pass |

## Review findings and where they went

| ID | Finding | Resolution |
| --- | --- | --- |
| A1 | UC function tools are not app-auth only | Either works; `tenders_find` and `tenders_get` bind with app auth (decision 4) |
| A2 | `agentbricks mcp discover` does not exist; an index is not an MCP service | Custom search tool (decision 4) |
| A3 | Genie bindings call the Genie API, not MCP | Accepted: the `genie_agent` binding runs as the user (decision 4, B7) |
| A4 | `genie_agents` bundle resource is unavailable | `genie_spaces` (decision 5) |
| A5 | No metric view bundle resource; `HYBRID` is a Beta field | Job SQL task (decision 6); `HYBRID` verified |
| A6 | Scaffold default model not served | Explicit model (decision 7) |
| A7 | Default Agent Bricks server cannot deploy | `agentbricks deploy` fails; the bundle deploys the default template (decision 3, B5) |
| A8 | CLI must be pinned | Pin 0.11.0 for the CLI and for the `databricks-agentbricks` runtime the app runs on |
| B1 | Window measure vs YAML 1.1 metadata | D1 |
| B2 | "Managed" sessions | Fixed in `plan.md` |
| B3 | `response_format` on fixed-interface tools | Only on the three tools we write |
| B4 | Fit scores as both a materialized view and a job | D4 |
| B5 | Evaluation on every merge vs weekly rule | D3 |
| B6 | CI cannot exercise the user-auth Genie tool | C scored in process (D3) |
| B7 | Wrong source link | Still open |
| B8 | Statement as a checklist box | Replaced by the verification status in `plan.md` |
| C1 | Dev and prod would double AI spend; full refresh repays | One target; `pipelines.reset.allowed = false` |
| C2 | No embedding model for Polish | Qwen3 embeddings (decision 8) |
| C3 | No exchange rate source | ECB rates through the ingest workflow |
| C4 | No history | D5 |
| C5 | TED undercounts Polish spend | Coverage caveat in the glossary, metric view comments and system prompt |
| C6 | Requirement text may be thin in notices | Measured in 0.13 |
| C7 | Parsing notice PDFs pays twice | Parse procurement documents only |
| C8 | Circular ground truth | Field-lookup expectations from hand labels |
| C9 | Apps stop after 24 hours | `deploy.yml` starts the app before smoke tests |
| C10 | No sections table for `tenders_get` | One sections table in silver |
| C11 | Single tenant is implicit | One company profile per deployment |
| C12 | CI identity | Still a PAT or a workspace service principal secret; decided in Phase 1 |

## Phase 0: remaining checks

Output: new rows in `spike-results.md`. Objects go into a spike schema or are deleted afterwards, except the three catalogs, which Phase 1 keeps. AI Function checks use 3 documents only, to protect the daily quota.

| # | Check | Pass | Fallback | Result |
| --- | --- | --- | --- | --- |
| 0.1 | Bundle declares the three catalogs, their schemas and the `landing` Volumes | Created by `bundle deploy` | Create them with SQL and bind them | Partly (B1): the `catalogs` resource fails; catalogs by SQL bootstrap, schemas and Volumes by the bundle. Binding not used: `bundle destroy` would then drop the catalogs |
| 0.2 | One pipeline with a table in each of the three catalogs | All three tables refresh in one update | One catalog with a schema per layer | Passed (B2) |
| 0.3 | `ai_parse_document` 2.0, `ai_extract` 2.1 (citations, confidence) and `ai_prep_search` on a Polish SWZ PDF, a DOCX and notice free text | Typed output with citations | `ai_query` extraction; chunk by section header |  |
| 0.4 | `ai_prep_search` inside the serverless pipeline (needs DBR 18.2+; check the channel) | Runs in a streaming table | Chunk in a job SQL task |  |
| 0.5 | Reset guard: streaming table with `ai_extract` and `pipelines.reset.allowed = false`; add a file and refresh | Only the new file is processed; full refresh refused | Job with a processed-files table |  |
| 0.6 | Cost per document from `system.billing.usage` | Recorded; daily cap set | Estimate from the quota banner |  |
| 0.7 | Metric view YAML 1.1 with synonyms; `MEASURE()` query; called from a SQL UC function | Works; UC function result recorded | Genie tool only |  |
| 0.8 | Genie Agent from the bundle over the metric view; create a Domain, a Page and a certification | Each works or is recorded as refused | Comments and synonyms only | Volume refused, A+ dropped (B4); Domain, Page and certification still to do |
| 0.9 | Lakebase project from the bundle with scale-to-zero (`postgres_projects`, endpoint suspend settings) | Project created and suspends | Create it in the UI and bind it |  |
| 0.10 | Bundle-deployed agent app: (a) UC functions MCP tool as the app; (b) Genie Agent MCP tool as the signed-in user through `user_api_scopes`; (c) LangGraph checkpointer on Lakebase with an OAuth token; (d) traces in the bundle's experiment | Each part works from the deployed app | (b) app auth for Genie, stated as a limitation; (c) in-memory sessions for demos | Run on the default template instead (B5): (a) passed (B6); (b) passed with an OAuth caller (B7); (c) not run; (d) records arrive, span data fails (B10) |
| 0.11 | Chat UI of the agent app | A browser chat that calls `/invocations` | Minimal chat page in the app | Passed (B9): served by the default template; the owner's browser message was answered |
| 0.12 | TED API: Polish notices per CPV division over the last 30 days; download 50 XML; fields in the search response | Counts and fields recorded | None needed |  |
| 0.13 | Share of the 50 notices with usable selection-criteria text | Recorded | If low, the SWZ sample carries extraction |  |
| 0.14 | Start a stopped app from the CLI without redeploying | Restarts | Redeploy before demos | Passed (B11): running again about 3 minutes after `apps start` |
| 0.15 | Agent Bricks Runtime Store on the project's Lakebase: the database as an app resource and the template's Lakebase Runtime Store variables | A run survives an app restart | In-process store, stated as a limit |  |
| 0.16 | Agent Bricks bindings: a prompt in the MLflow Prompt Registry (`agentbricks experimental prompts bind`); a UC model service (`agentbricks experimental models bind`, then `models status`) | Both load in the bundle-deployed app | Prompt in code; model by `AGENT_MODEL_SERVICE_AGENT` |  |
| 0.17 | Text search in the Genie Agent: a UC table function over `vector_search()` with filters, or the index as an MCP connection on the space | Genie answers a text question with a cited chunk | Genie answers from extracted tables only |  |
| 0.18 | MLflow 3 on Free Edition: an evaluation dataset in UC, `mlflow.genai.evaluate()` in a serverless job with spans uploaded, a LoggedModel per deploy, one labeling session | Each works or is recorded as refused | Results in a Delta table; spans from local runs |  |

**Gate:** every check passes or has a chosen fallback; D6 and the names are decided; `plan.md` updated with the results.

## Phase 1: data foundation

| # | Work | Files |
| --- | --- | --- |
| 1.1 | Bundle skeleton: one target; variables for the warehouse and catalog names; catalogs, schemas and Volumes | `databricks.yml`, `resources/catalogs.yml`, `pyproject.toml` (uv, ruff, pytest) |
| 1.2 | TED fetcher (v3 search with paging, throttled below 700 requests a minute and 600 downloads per 6 minutes, idempotent by publication number, `--from/--to` for the backfill) and ECB rates fetcher; a manifest per run | `ingest/`, `ingest/tests/` with recorded fixtures |
| 1.3 | Daily workflow: fetch, upload to the bronze `landing` Volumes, trigger the pipeline job | `.github/workflows/ingest.yml` |
| 1.4 | eForms parser as plain Python, tested on fixtures: notices, lots, buyers, CPV codes, criteria text, sections | `src/tender_radar/eforms.py`, `tests/` |
| 1.5 | Pipeline publishing to the three catalogs: bronze (Auto Loader), silver (parser, expectations, quarantine), gold first cut with column comments | `src/pipeline/`, `resources/pipeline.yml` |
| 1.6 | CI on pull requests: ruff, pytest, `databricks bundle validate` | `.github/workflows/ci.yml` |
| 1.7 | Backfill run (D5), once | |

**Gate:** seven green daily runs in a row, and gold row counts match TED search counts for three sampled days.

## Phase 2: document intelligence and search

| # | Work | Files |
| --- | --- | --- |
| 2.1 | Hand-label 30 documents before extraction runs | `eval/labels/extraction.jsonl` |
| 2.2 | Silver AI: `ai_parse_document` on procurement documents only, `ai_extract` 2.1, low confidence to `review`, reset guard, daily cap by filtering in SQL first | `src/pipeline/`, `src/semantics/extraction/` |
| 2.3 | Sections table and chunks via `ai_prep_search` (pinned), change data feed on | `src/pipeline/` |
| 2.4 | AI Search endpoint and `HYBRID` index with Qwen3 embeddings, in the bundle | `resources/search.yml` |
| 2.5 | Semantics: gold column comments, `mv_tenders` and `mv_awards` (YAML 1.1) applied by a job SQL task, coverage caveat; Domain, Page and certification if 0.8 allowed them | `src/semantics/`, `resources/semantics_job.yml` |
| 2.6 | Company profile table and the incremental fit scoring job (D4, D6) | `src/jobs/`, `resources/fit_scoring_job.yml` |
| 2.7 | `tenders_find` and `tenders_get` as SQL table functions in `tender_radar_gold.agent`; the `COMMENT` is the tool description; `response_format` and paging; actionable error rows. They serve the agent and the Genie Agent | `src/sql/agent_tools/` |

**Gate:** per-field extraction accuracy on the 30 labelled documents recorded, and 10 known-item queries find their tender in the top 5 hybrid results.

## Phase 3: evaluation set and baselines

| # | Work | Files |
| --- | --- | --- |
| 3.1 | About 80 questions, 16 per category, frozen by hash and stored as an MLflow evaluation dataset (per 0.18); field-lookup expectations from labels, analytics from metric view queries; a separate set of about 30 Genie tuning questions | `eval/datasets/` |
| 3.2 | Scorers: built-in judges plus the citation check | `eval/scorers.py` |
| 3.3 | Variant A: curate the Genie Agent from the tuning set only, with the 2.7 functions as SQL functions and search per 0.17; Genie Workbench optional | `src/semantics/genie/tender_radar.geniespace.json`, `resources/genie.yml` |
| 3.4 | B (fixed RAG chain), D (Genie One MCP) | `eval/variants/` |
| 3.5 | `run_eval.py --variant {A,B,C,D} --subset {smoke,full}`, results to `tender_radar_gold.eval`; weekly workflow | `eval/run_eval.py`, `.github/workflows/eval.yml` |

**Gate:** set frozen; A, B and D scored on quality, latency and cost.

## Phase 4: the just-in-time agent (variant C)

| # | Work | Files |
| --- | --- | --- |
| 4.1 | `agentbricks init agent --framework langgraph` (default template) with the pinned CLI; pin `databricks-agentbricks` in the project too | `agent/` |
| 4.2 | Tool descriptions tuned for the agent on the 2.7 functions, from evaluation failures | `src/sql/agent_tools/` |
| 4.3 | Tools: `agentbricks tools add uc-function` for both functions (`--auth app`), `tools add genie-agent` (`--auth user`), and the local `tenders_search_text` in `agent/tools/` | `agent/agent.toml`, `agent/agent/tools/` |
| 4.4 | Lakebase project in the bundle; LangGraph checkpointer and store with OAuth token refresh; actor from the signed-in identity only | `resources/lakebase.yml`, `agent/` |
| 4.5 | Minimal system prompt in the MLflow Prompt Registry (per 0.16) with the company profile up front; tool-result clearing; citation rule; explicit model | `agent/` |
| 4.6 | The template's chat UI (served, B9); feedback logged to MLflow | `agent/` |
| 4.7 | App resource in the bundle: resources, grants, `user_api_scopes: [genie]`, env (model, experiment, index, Lakebase); Runtime Store per 0.15 | `resources/agent_app.yml` |
| 4.8 | Score C in process on the full set; compare with A, B and D | `eval/variants/agent_c.py` |

**Gate:** C compared on quality, latency and cost; winner chosen and written down.

## Phase 5: ship and write up

| # | Work |
| --- | --- |
| 5.1 | `deploy.yml`: `databricks bundle deploy`, start the app if stopped, smoke subset, fail on a drop against the last release |
| 5.2 | Weekly full evaluation of all variants |
| 5.3 | Monitoring: registered MLflow scorers on sampled traces once spans upload from the app; feedback reviewed weekly; a LoggedModel per deploy |
| 5.4 | Write-up: RAG vs just-in-time, which door suits which question, the Free Edition constraints; keep the reference canvas and legend in step |

## Next actions

1. Run the remaining Phase 0 checks: 0.12 and 0.13 first (no Databricks quota), then 0.3 to 0.7, 0.8 (Domain, Page, certification), 0.9 and 0.10 (c), and 0.15 to 0.18.
2. Decide D6 from the TED counts.
3. Confirm catalog and schema names, then start Phase 1 with `scripts/bootstrap.sql` for the catalogs.
