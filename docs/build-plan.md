# Tender Radar: build plan

`docs/plan.md` owns the design decisions. This file turns them into ordered work, records the decisions made on 2 and 3 December 2026 and what is still open. Evidence for every verified claim is in [spike-results.md](spike-results.md). Update this file at each phase gate.

## Status (4 December 2026)

- Plan reviewed; the review's findings are resolved in `plan.md` (table below).
- Verification spike, first round: tooling and agent packaging tested against the workspace. Spike objects deleted.
- Verification spike, second round (B1 to B13 in `spike-results.md`): catalogs, one pipeline across three catalogs, ECB rates, Genie volumes, and the agent app deployed by the bundle with all three tool kinds and the chat UI. Spike objects deleted.
- Owner decisions, 2 December 2026: Agent Bricks and MLflow 3 are required; follow current Databricks practice wherever Free Edition allows it; tender conversations should also work in the Genie Agent and Genie One. Spike rows B12 and B13 confirm both Genie doors. `plan.md`, `architecture-legend.md` and the reference canvas are updated.
- The owner's browser check of the chat UI passed, and all round 2 spike objects are deleted.
- Verification spike, third round (3 December 2026, rows 0.3 to 0.18 in `spike-results.md`): TED API and sample, AI Functions on a real SWZ, the document pipeline and its reset guard, metric view, Genie Agent, Domain, Page and certification, Lakebase, the agent app with durable state, both Agent Bricks bindings, and MLflow 3 evaluation. All pass except Genie text search (0.17, fallback taken) and cost per document (0.6, billing data not in yet). Spike objects deleted.
- Owner decisions, 3 December 2026: D6 to D9 settled (below). Verification spike, fourth round (0.17c to 0.17g): Genie Agent mode works here, and the Genie Agent can search document text through an MCP connection. Spike objects deleted.
- Owner decisions, 3 December 2026, later: D10 and D11 accepted (below). Verification spike, fifth round (0.19a to 0.19f): the CI service principal `tender-radar-ci` signs in with OAuth M2M, uploads to a Volume, deploys a bundle and runs a job, but a non-admin principal cannot make a job run as the owner. The owner chose D12 (a) if it works, and it does (0.19g to 0.19j): as a workspace admin, the principal deploys a job that runs as the owner and reaches Genie's MCP tools. Test objects deleted; the principal stays in `admins`, with no secret. 0.6 still waits for billing data.
- Owner decisions, 3 December 2026, last: the gold `ai` schema (prompts, model service) and `tender_radar_gold.tenders.company_profile` accepted. D13 accepted: every memory write needs the user's approval in the chat (DR-39).
- Owner decision, 3 December 2026: all catalog and schema names in `plan.md`, Governance, accepted.
- The reference architecture moved into the repo on 3 December 2026: its source is `docs/architecture/`, `scripts/render_architecture.sh` renders `docs/reference-architecture.png`, and the canvas is retired (DR-40).
- 0.6 measured on 3 December 2026: about 0.4 to 0.8 DBU per procurement document parsed and extracted once. Daily document cap: 10 to start, checked against billing after the first week of Phase 2 (DR-41). Phase 0 is complete.
- Phase 1 started on 3 December 2026. Step 1.1: `databricks.yml` (target `prod`, DR-42), `resources/schemas.yml` (12 schemas, 4 `landing` Volumes), `scripts/bootstrap.sql` with its runner `bootstrap.py`, and `pyproject.toml` (uv, ruff, pytest) are written and the bundle validates. The owner's bootstrap ran: the three catalogs exist and `tender-radar-ci` has `USE CATALOG` and `CREATE SCHEMA` on each. The first deploy ran as `tender-radar-ci` from a local profile with a 30-day OAuth secret (expires 2 January 2027): 12 schemas and 4 `landing` Volumes. The owner then had no rights inside them, so the bundle grants the owner per schema (1.1d, DR-43). Step 1.1 is done.
- Step 1.2 on 3 December 2026: the fetchers in `ingest/` (`python -m ingest ted-daily`, `ted-monthly`, `ecb`), standard library only, with 55 tests on recorded fixtures. The owner chose TED's daily packages for the daily run as well as the backfill (DR-44, superseding DR-11) and one gzip JSON-lines file per publication date (DR-45); ECB rates come for ten named currencies (DR-46). Live runs matched search on every day from 30 November to 3 December and on January 2024 (9,303 notices) (1.2a to 1.2f). Step 1.2 is done.
- Step 1.3 on 3 December 2026: `.github/workflows/ingest.yml` runs daily at 05:17 UTC. It fetches the seven publication dates before today that have not landed and the ECB's last 10 days, uploads with `python -m ingest upload`, and fails after the upload when a check failed (DR-47); it names the project in its User-Agent (DR-48). The owner chose a separate, non-admin upload identity (D14): the service principal `tender-radar-ingest` was created, granted by the bootstrap and the bundle, and tested from environment variables (1.3d); its secret is in the GitHub environment `ingest`, open to `main` only. 69 tests. In the Volumes now: `ted/landing/2026-12-02` and `fx/landing/2026-12-03`, from the tests. The workflow runs on `main` only, so its first run comes after the merge. Step 1.3 is done.
- Step 1.4 on 3 December 2026: `src/tender_radar/eforms.py` parses one eForms notice into the notice, its buyers, lots with criteria, results and winners, CPV codes and text sections, standard library only, so the pipeline can call it from a Python UDF. Placeholders (zero estimates, the award date 2000-01-01) become null, winners are the tenders a signed contract names, awarded value is never a partial sum, and contact details are kept out of the text (DR-50). Eight real notices of 2 December, redacted, are the fixtures; 105 tests in all. All 596 notices of that day parse without an error in 6.3 seconds (1.4a). Step 1.4 is done.
- Step 1.4b on 3 December 2026: `src/tender_radar/ted_export.py` parses the old TED schema into the same records as the eForms parser, with eForms codes from the Publications Office's converter. The owner chose every 2014 standard form, not only F02 and F03; defence and `MOVE` forms are refused and go to quarantine (DR-51, widening D7). `records.py` now holds the records and the shared rules, and `notices.py` picks the parser by root element. Fourteen real notices of January 2024, redacted, are the fixtures; 184 tests in all. Every notice of January 2024 parses except the 33 defence and `MOVE` forms: 5,150 eForms and 4,120 old-schema notices, 533 MB in 47 seconds (1.4b). Step 1.4b is done.
- Step 1.5 on 3 and 4 December 2026: the pipeline `tender-radar` (`resources/pipeline.yml`, `src/pipeline/`) and the job `tender-radar-daily` that runs it, deployed by `tender-radar-ci`. Bronze reads the landing files with Auto Loader; silver parses each notice once in a Python UDF (`tender_radar.rows`) and unpacks it into eight tables, with a quarantine for what the parsers refuse; gold has `fx_rates`, `open_tenders` and `buyer_spend`, every column commented (DR-52). The parsers reach the pipeline as a wheel the bundle builds, its version a hash of the source: the template's editable install does not import there (1.5a). `ingest.yml` now runs the job after the upload and waits for it; `tender-radar-ingest` has `CAN_MANAGE_RUN` on it. On the landed 2 December data every silver table matches the parser run locally, row for row (1.5b). 203 tests. Step 1.5 is done.
- Step 1.6 on 4 December 2026: `.github/workflows/ci.yml` runs ruff, pytest, the wheel build and two schema checks (bundle files against `databricks bundle schema`, workflow files against GitHub's schema) on pull requests and pushes to `develop` and `main`, with no secret. The plan's `bundle validate` on pull requests would have needed the admin principal's secret, so the owner chose the offline check, and the secret goes into GitHub with the first workflow that reads it (D15, DR-53). Every step passes locally; the workflow's first run on GitHub comes with the next push (1.6a). Step 1.6 is done.
- Step 1.7 on 4 December 2026: the backfill (DR-55), from the owner's workstation as `tender-radar-ingest` with a one-day secret, deleted with its local profile afterwards (D16). It landed 740 date folders with 330,708 Polish notices from 1 January 2024 to 3 December 2026, each month equal to TED search, and the ECB rates since 2 January 2024, in three batches, each followed by the job (2 to 7 minutes an update, 1.7d). Silver matches the parsers row for row: 330,671 notices, and 37 old-schema forms in quarantine (1.7a). Found on the way:
  - seven TED packages name their folder with the year, and search also counts business registration notices; both are fixed in the fetcher (DR-54, 1.7b, 1.7c);
  - in 2,793 notices of May and June 2024 the eForms parser took the eSender's wrapper for a second buyer; fixed with a test, deployed, and silver rebuilt from bronze in about 9 minutes (1.7f);
  - some awarded values are publisher errors that dominate the sums (1.7e), open as DR-56.

  Gate, second part: on three days (23 January 2024, 21 November 2025, 17 September 2026) bronze holds exactly the notices TED search counts, and silver holds them less that day's quarantine (2 old-schema forms on 23 January 2024). The first part, seven green daily runs in a row, starts after the merge.
- Documentation restructured on 4 December 2026 (D18, DR-57): `plan.md` is now the overview, and `docs/architecture/` holds a document per part of the reference architecture, absorbing `flows.md` and `architecture-legend.md`. The diagram was brought in step with the build (the upload starts the pipeline job, the backfill, pull-request CI with no secret, buyer spend with a value status) and rendered again; `ci.yml` checks the documents' links with `scripts/check_docs.py`. Writing the part documents showed that no step built the AI/BI dashboards the diagram shows; the owner added step 5.5 (D19).
- Next: Phase 2 (2.1). D17 (DR-56) is built with the metric views in 2.5.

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
| 12 | MLflow 3 end to end: tracing, `mlflow.genai.evaluate()`, evaluation datasets, Prompt Registry, version tracking, feedback, monitoring | Owner; verified in 0.16 and 0.18 |
| D1 | No window measure in `mv_tenders` v1 | Window measures need YAML 0.1; synonyms and formats need 1.1 |
| D2 | Tool wiring: see 3 and 4 | Replaces the original question about "all through managed MCP" |
| D3 | Smoke evaluation (about 10 app-auth questions) per deploy; full set and all variants weekly; C scored in process | Quota rule; user-auth tools run as whoever calls the endpoint (B7), so CI would see Genie as its service principal, and span data does not upload from the app (B10) |
| D4 | Fit scoring as an incremental job (MERGE unscored open notices) plus a manual "rescore all" | An `ai_query` in a materialized view could recompute everything |
| D5 | Backfill Polish notices from 1 January 2024: XML for all CPV codes, AI extraction only for open tenders in the target divisions | Analytics need history; AI extraction is the quota cost |

## Decisions made on 3 December 2026

| # | Decision | Why |
| --- | --- | --- |
| D6 | Demo company: Radarek Software (fictional), a 42-person software house for hospitals and local government; target CPV divisions 72 and 48 (about 390 open tenders a month); division 30 dropped from extraction and scoring. Profile in [company-profile.md](company-profile.md) | Owner asked for a proposal. It matches the SWZ sample (ZP 59/26), its fit there is deliberately borderline (2 of 3 required references), and two divisions halve the AI cost against three; division 30 is mostly hardware (0.12) |
| D7 | A second parser for the old TED schema (`TED_EXPORT` R2.0.9) maps January and February 2024 into the same silver tables, with a `schema_family` column. First written for forms F02 and F03; widened on 3 December 2026 to every 2014 standard form, with defence and `MOVE` forms sent to quarantine (DR-51) | Owner. About 4,700 Polish notices (0.13b); history from 1 January 2024 stays complete. F02 and F03 are only 3,090 of January's 4,153 (1.4b) |
| D8 | Requirements for most tenders: the hand-curated SWZ sample carries extraction and evaluation; the agent says when a tender's requirements are only in its documents and gives the link; automatic SWZ fetching from the two largest platforms is a later step, after checking their terms | Owner accepted the proposal. 28 of 50 notices state no requirement (0.13); documents sit on about 20 platforms (0.13c) |
| D9 | Genie Chat mode and Genie One answer document questions from the extracted tables, which carry the source page of each value | Owner accepted the fallback. `vector_search()` fails inside Genie's own SQL (0.17) |
| D9b | The Genie Agent also searches document text in Agent mode: the Databricks-provided `system.ai.dbsql` MCP on the Genie Agent, with guidance to call one governed table function over `vector_search()` (`tender_radar_gold.genie.search_documents`, with filters). Alternative kept on file: the managed AI Search MCP registered as an MCP service (0.17f) | Owner asked for the index as an MCP connection on the Genie Agent. Route (b) works (0.17e), runs with each user's permissions and stores no credential; route (c) also works but stores a token, has no filters and is documented as unsupported. Cost: an approval prompt once per conversation (`scope: session`), Beta status, and Agent mode only |
| D10 | Long-term memory: LangGraph `AsyncPostgresStore` on the project's Lakebase, one namespace per signed-in user. The user's memories are loaded into the context up front with the company profile, and one tool, `memory_update` (remember or forget a fact), writes them. The agent has five tools: four for retrieval and `memory_update` | Owner accepted the proposal. The template's memory tools (`remember`, `recall`, `forget`, `list_memories`) work only with the managed memory store, which Free Edition lacks; four custom memory tools would make eight tools in all |
| D11 | CI signs in as the workspace service principal `tender-radar-ci` with an OAuth secret (OAuth M2M), stored as a GitHub encrypted secret with a limited lifetime | Owner approved the test; it passed (0.19a to 0.19d). GitHub OIDC federation needs account-level setup that Free Edition lacks. The principal stays, with no secret until Phase 1 sets up the workflows |
| D12 | `tender-radar-ci` is a member of the workspace `admins` group, so the bundle sets `run_as: user_name: <owner>` on the weekly evaluation job, and the job reaches Genie's MCP tools and user-auth tools as the owner. Every other job sets `run_as` explicitly too (removing it keeps the old value, 0.19j), and the bundle's top-level `permissions` give the owner `CAN_VIEW` | Owner: "if we can do (a) then it's fine"; verified (0.19g, 0.19h). A non-admin principal can set `run_as` only to itself (0.19e), and as itself it gets no MCP tools (0.19i). The principal then holds the owner's power, so its secret is short-lived and only the deploy and evaluation workflows can read it |
| D13 | Every `memory_update` call needs the signed-in user's approval: the tool is on the template's approval list (`HumanInTheLoopMiddleware`, approve and reject only), the chat UI shows the exact call with Approve and Reject, and the pending call waits in the checkpointer on Lakebase. The evaluation job answers approvals from code. Fallback: a quote check in code (the stored text must be an exact quote of the user's message) | Owner accepted the proposal. Stops text from a tender document becoming a memory with almost no code. Unity Gateway guardrails are not available here: no Policies tab (DR-39) |
| D14 | The daily upload (`ingest.yml`) signs in as a second workspace service principal, `tender-radar-ingest`, not an admin: `USE CATALOG` on bronze, `USE SCHEMA` on `ted` and `fx`, read and write on their landing Volumes; from 1.5 `CAN_MANAGE_RUN` on the pipeline job. Its 90-day secret is only in the GitHub environment `ingest` (`main` only) | Owner chose it over reusing `tender-radar-ci`: build plan 1.3 named `tender-radar-ci`, but D12 keeps the admin's secret to the deploy and evaluation workflows, and a daily unattended job needs only two Volumes. Verified (1.3d); DR-49 |
| D15 | Pull-request CI uses no secret: it checks the bundle files against the CLI's JSON schema, and the full `databricks bundle validate` runs before each deploy. The `tender-radar-ci` secret goes into GitHub with the first workflow that reads it (3.5 or 5.1), not in 1.6; until then the local one is renewed before 2 January 2027 | Owner chose both on 4 December 2026, over the admin secret on pull requests behind an approval, a third read-only principal, and storing the secret now. `validate` cannot run without a sign-in (1.6a); DR-53 |
| D16 | The backfill (1.7) uploads as `tender-radar-ingest` with a second OAuth secret that lives one day, kept only in a local profile on the owner's workstation and deleted with the profile afterwards (DR-55) | Owner chose it on 4 December 2026. The upload stays with the identity D14 gives landing write rights, and no extra secret outlives the backfill |
| D17 | Awarded values that are publisher errors are flagged, never changed: gold gives each won lot a value status (`ok`, `implausible` by rule, or `unreviewed` above 1 billion PLN until reviewed); a review file in the repo holds a verdict per lot above 1 billion PLN; sums cover plausible values only, with the count left out, medians and counts beside them (DR-56) | Owner chose the recommendation on 4 December 2026. One notice alone sums to 258 trillion PLN, and consistency rules miss the worst errors (1.7e) |
| D19 | Step 5.5: one AI/BI dashboard over the metric views, declared in the bundle, so the dashboards the reference architecture shows in part 7 are built (DR-58) | The owner accepted the recommendation on 4 December 2026; no step built them |
| D18 | Documentation: `plan.md` is the overview; each numbered part of the reference architecture has its own document in `docs/architecture/` (where it sits, how it runs, design, why, limits, status), which absorbs `flows.md` and the legend; one fact in one place; CI checks every relative link and anchor; the design doc mirrors only the overview and links to the part documents on GitHub (DR-57) | The owner asked for detailed part documents without an overwhelming number of documents, and accepted the recommendation on 4 December 2026 |

## Still open

Nothing is open. The last item, the AI/BI dashboards the reference architecture shows but no step built, was decided on 4 December 2026: step 5.5 builds one (D19, DR-58).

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
| C12 | CI identity | Settled by D11 and D12: the service principal `tender-radar-ci`, a workspace admin, with OAuth M2M (0.19) |

## Phase 0: checks

Output: rows in `spike-results.md`. Spike objects went into spike schemas and were deleted afterwards; the only object kept is the service principal `tender-radar-ci` (0.19). AI Function checks used 3 documents only, to protect the daily quota.

| # | Check | Pass | Fallback | Result |
| --- | --- | --- | --- | --- |
| 0.1 | Bundle declares the three catalogs, their schemas and the `landing` Volumes | Created by `bundle deploy` | Create them with SQL and bind them | Partly (B1): the `catalogs` resource fails; catalogs by SQL bootstrap, schemas and Volumes by the bundle. Binding not used: `bundle destroy` would then drop the catalogs |
| 0.2 | One pipeline with a table in each of the three catalogs | All three tables refresh in one update | One catalog with a schema per layer | Passed (B2) |
| 0.3 | `ai_parse_document` 2.0, `ai_extract` 2.1 (citations, confidence) and `ai_prep_search` on a Polish SWZ PDF, a DOCX and notice free text | Typed output with citations | `ai_query` extraction; chunk by section header | Passed (0.3): 8 of 9 fields right on a real SWZ, each with a page citation; table-heavy DOCX chunks run long (up to 18,900 characters) |
| 0.4 | `ai_prep_search` inside the serverless pipeline (needs DBR 18.2+; check the channel) | Runs in a streaming table | Chunk in a job SQL task | Passed (0.4) on the `CURRENT` channel |
| 0.5 | Reset guard: streaming table with `ai_extract` and `pipelines.reset.allowed = false`; add a file and refresh | Only the new file is processed; full refresh refused | Job with a processed-files table | Passed in effect (0.5): only the new file was processed; a full refresh is not refused but leaves the guarded tables untouched |
| 0.6 | Cost per document from `system.billing.usage` | Recorded; daily cap set | Estimate from the quota banner | Passed (0.6): about 0.4 to 0.8 DBU per document parsed and extracted once; daily cap 10 documents to start (DR-41) |
| 0.7 | Metric view YAML 1.1 with synonyms; `MEASURE()` query; called from a SQL UC function | Works; UC function result recorded | Genie tool only | Passed (0.7) |
| 0.8 | Genie Agent from the bundle over the metric view; create a Domain, a Page and a certification | Each works or is recorded as refused | Comments and synonyms only | Volume refused, A+ dropped (B4); Domain, Page and certification passed (0.8), by script since none is a bundle resource; Genie One found the certified view and cited the Page |
| 0.9 | Lakebase project from the bundle with scale-to-zero (`postgres_projects`, endpoint suspend settings) | Project created and suspends | Create it in the UI and bind it | Passed (0.9): suspend no lower than 300 s, minimum 1 CU on this tier |
| 0.10 | Bundle-deployed agent app: (a) UC functions MCP tool as the app; (b) Genie Agent MCP tool as the signed-in user through `user_api_scopes`; (c) LangGraph checkpointer on Lakebase with an OAuth token; (d) traces in the bundle's experiment | Each part works from the deployed app | (b) app auth for Genie, stated as a limitation; (c) in-memory sessions for demos | Run on the default template instead (B5): (a) passed (B6); (b) passed with an OAuth caller (B7); (c) passed with an `AsyncPostgresSaver` on the app's Postgres resource (0.10c); (d) records arrive, span data fails (B10) |
| 0.11 | Chat UI of the agent app | A browser chat that calls `/invocations` | Minimal chat page in the app | Passed (B9): served by the default template; the owner's browser message was answered |
| 0.12 | TED API: Polish notices per CPV division over the last 30 days; download 50 XML; fields in the search response | Counts and fields recorded | None needed | Passed (0.12): 596 open tenders in 72, 48 and 30 over 30 days; estimated value in 14%. Search hits 429 at about one request a second, and the backfill needs the monthly packages (0.12b, 0.12c) |
| 0.13 | Share of the 50 notices with usable selection-criteria text | Recorded | If low, the SWZ sample carries extraction | Low (0.13): selection criteria in 10 of 50 notices, requirement text anywhere in 22 of 50. Fallback applies. Early 2024 has old-schema notices (0.13b) |
| 0.14 | Start a stopped app from the CLI without redeploying | Restarts | Redeploy before demos | Passed (B11): running again about 3 minutes after `apps start` |
| 0.15 | Agent Bricks Runtime Store on the project's Lakebase: the database as an app resource and the template's Lakebase Runtime Store variables | A run survives an app restart | In-process store, stated as a limit | Passed (0.15): invocations and events kept in Lakebase across a stop and start |
| 0.16 | Agent Bricks bindings: a prompt in the MLflow Prompt Registry (`agentbricks experimental prompts bind`); a UC model service (`agentbricks experimental models bind`, then `models status`) | Both load in the bundle-deployed app | Prompt in code; model by `AGENT_MODEL_SERVICE_AGENT` | Passed (0.16a, 0.16): the bundle sets `AGENT_MODEL_SERVICE_AGENT` and the prompt grants; the agent loads the bound prompt itself |
| 0.17 | Text search in the Genie Agent: a UC table function over `vector_search()` with filters, or the index as an MCP connection on the space | Genie answers a text question with a cited chunk | Genie answers from extracted tables only | Failed in Chat mode (0.17): 403 on the index inside Genie, and Genie ignores a keyword function; the fallback works (D9). Passed in Agent mode through MCP (0.17e, 0.17f), see D9b |
| 0.18 | MLflow 3 on Free Edition: an evaluation dataset in UC, `mlflow.genai.evaluate()` in a serverless job with spans uploaded, a LoggedModel per deploy, one labeling session | Each works or is recorded as refused | Results in a Delta table; spans from local runs | Passed (0.18): spans upload from a serverless job |
| 0.19 | CI identity: a workspace service principal with an OAuth secret uploads to a Volume, deploys a bundle and runs a job; a job it deploys can run as the owner and reach Genie's MCP tools | Each works | The owner's token as a GitHub secret | Passed (0.19a to 0.19j) once the principal joined `admins` (D11, D12); `fs cp` needs the folder made first; set `run_as` explicitly |

**Gate:** every check passes or has a chosen fallback; D6 and the names are decided; `plan.md` updated with the results.

## Phase 1: data foundation

| # | Work | Files |
| --- | --- | --- |
| 1.1 | Bundle skeleton: one target; variables for the warehouse and catalog names; schemas and Volumes; top-level `permissions` with `CAN_VIEW` for the owner and an explicit `run_as` on every job (D12). `scripts/bootstrap.sql`, run once by the owner: the three catalogs and the grants for `tender-radar-ci` | `databricks.yml`, `resources/schemas.yml`, `scripts/bootstrap.sql`, `pyproject.toml` (uv, ruff, pytest) |
| 1.2 | TED fetcher: the daily XML package for each publication date and monthly packages for the backfill (`--from/--to`), Polish buyers kept, checked against search (paged, about one request a second, back-off on 429, 0.12b), one deterministic `notices.jsonl.gz` and a manifest per publication date (DR-44, DR-45). ECB rates fetcher for ten currencies (DR-46) | `ingest/`, `ingest/tests/` with recorded fixtures |
| 1.3 | Daily workflow: fetch the seven publication dates before today that have not landed, make the date folders (`databricks fs mkdir`, as `fs cp` creates none in a Volume, 0.19c), upload to the bronze `landing` Volumes, the manifest last (DR-47); signs in as `tender-radar-ingest` (D14). The pipeline trigger comes in 1.5, with the job | `.github/workflows/ingest.yml`, `ingest/volume.py` |
| 1.4 | eForms parser as plain Python, standard library only, tested on eight redacted fixtures: notices, buyers, lots (criteria, results, bid counts, winners), CPV codes and text sections (DR-50) | `src/tender_radar/eforms.py`, `tests/` |
| 1.4b | Old-schema parser (D7): `TED_EXPORT` R2.0.9, every 2014 standard form mapped to the same records with eForms codes, `schema_family` and `legacy_form` set, defence and `MOVE` forms refused; shared records and rules in `records.py`, one entry point in `notices.py`; fixtures from January 2024 (DR-51) | `src/tender_radar/ted_export.py`, `records.py`, `notices.py`, `tests/` |
| 1.5 | Pipeline publishing to the three catalogs: bronze (Auto Loader), silver (parser, expectations, quarantine), gold first cut with column comments. A step in `ingest.yml` starts the pipeline job after the upload, so the job grants `tender-radar-ingest` `CAN_MANAGE_RUN` (D14). A notices file overwritten with other bytes is not read again by Auto Loader by default (DR-47) | `src/pipeline/`, `resources/pipeline.yml` |
| 1.6 | CI on pull requests and pushes to `develop` and `main`, with no secret (D15): ruff, pytest, the parsers' wheel, the bundle files against the CLI's JSON schema and the workflow files against GitHub's. The full `databricks bundle validate` needs a sign-in, so it runs before each deploy as `tender-radar-ci` (DR-53). The principal's secret goes into a GitHub environment that only the deploy and evaluation workflows use (it is a workspace admin, D12) when the first of them is built (3.5 or 5.1); its grants, `USE CATALOG` and `CREATE SCHEMA` on the three catalogs, come from the bootstrap | `.github/workflows/ci.yml` |
| 1.7 | Backfill run (D5), once: `python -m ingest ted-monthly --from 2024-01 --to <last full month>`, then `ted-daily` for the current month, and ECB rates from 1 January 2024; about 770 files (1.2f) | `ingest/ted.py` (DR-54), `src/tender_radar/eforms.py` (1.7f); the landing Volumes |

**Gate:** seven green daily runs in a row, and gold row counts match TED search counts for three sampled days.

## Phase 2: document intelligence and search

| # | Work | Files |
| --- | --- | --- |
| 2.1 | Hand-label 30 documents before extraction runs | `eval/labels/extraction.jsonl` |
| 2.2 | Silver AI: `ai_parse_document` on procurement documents only, `ai_extract` 2.1, low confidence to `review`, reset guard, a daily cap of 10 documents to start (DR-41) by filtering in SQL first. The pipeline runs as `tender-radar-ci`, which deployed it; AI Functions as a service principal are first tried here | `src/pipeline/`, `src/semantics/extraction/` |
| 2.3 | Sections table and chunks via `ai_prep_search` (pinned), change data feed on | `src/pipeline/` |
| 2.4 | AI Search endpoint and `HYBRID` index with Qwen3 embeddings, in the bundle; no `columns_to_sync`, which makes every redeploy want to recreate the index (0.17b) | `resources/search.yml` |
| 2.5 | Semantics: gold column comments, `mv_tenders` and `mv_awards` (YAML 1.1) applied by a job SQL task, coverage caveat; a value status per won lot in gold and a review file for lots above 1 billion PLN, so sums cover plausible values only, with `buyer_spend` changed to match (D17, DR-56); Domain, Page and certification by a setup script, as none is a bundle resource (0.8); the script runs as `tender-radar-ci` from `deploy.yml`, untested for Domains and Pages as a principal (the owner runs it if refused) | `src/semantics/`, `resources/semantics_job.yml`, `src/pipeline/gold/`, the review file |
| 2.6 | Company profile table loaded from [company-profile.md](company-profile.md) and the incremental fit scoring job (D4, D6) | `src/jobs/`, `resources/fit_scoring_job.yml` |
| 2.7 | `tenders_find` and `tenders_get` as SQL table functions in `tender_radar_gold.agent`; the `COMMENT` is the tool description; `response_format` and paging; actionable error rows. They serve the agent and the Genie Agent. In a separate schema, `tender_radar_gold.genie.search_documents`: a table function over `vector_search()` with filters, for the Genie Agent's Agent mode only (D9b) | `src/sql/agent_tools/`, `src/sql/genie/` |

**Gate:** per-field extraction accuracy on the 30 labelled documents recorded, and 10 known-item queries find their tender in the top 5 hybrid results.

## Phase 3: evaluation set and baselines

| # | Work | Files |
| --- | --- | --- |
| 3.1 | About 80 questions, 16 per category, frozen by hash and stored as an MLflow evaluation dataset (per 0.18); field-lookup expectations from labels, analytics from metric view queries; a separate set of about 30 Genie tuning questions | `eval/datasets/` |
| 3.2 | Scorers: built-in judges plus the citation check | `eval/scorers.py` |
| 3.3 | Variant A: curate the Genie Agent from the tuning set only, with the 2.7 functions as SQL functions, the extracted requirements table (D9) and, for Agent mode, `system.ai.dbsql` in `mcp_connections` with guidance to call `search_documents` (D9b); Genie Workbench optional | `src/semantics/genie/tender_radar.geniespace.json`, `resources/genie.yml` |
| 3.4 | B (fixed RAG chain), D (Genie One MCP) | `eval/variants/` |
| 3.5 | `run_eval.py --variant {A,B,C,D} --subset {smoke,full}`, results to `tender_radar_gold.eval`; weekly workflow. Variant A runs twice, Chat mode and Agent mode; Agent mode needs a user identity (no service principal) and the runner answers tool approvals with `scope: session` | `eval/run_eval.py`, `.github/workflows/eval.yml` |

**Gate:** set frozen; A, B and D scored on quality, latency and cost.

## Phase 4: the just-in-time agent (variant C)

| # | Work | Files |
| --- | --- | --- |
| 4.1 | `agentbricks init agent --framework langgraph` (default template) with the pinned CLI; pin `databricks-agentbricks` in the project too | `agent/` |
| 4.2 | Tool descriptions tuned for the agent on the 2.7 functions, from evaluation failures | `src/sql/agent_tools/` |
| 4.3 | Tools: `agentbricks tools add uc-function` for both functions (`--auth app`), `tools add genie-agent` (`--auth user`), and the local `tenders_search_text` and `memory_update` (D10) in `agent/tools/` | `agent/agent.toml`, `agent/agent/tools/` |
| 4.4 | Lakebase project in the bundle (suspend 300 s, 0.9); LangGraph checkpointer as `AsyncPostgresSaver` on the app's Postgres resource, in its own schema, with a token per new connection (0.10c); actor from the signed-in identity only; long-term memory in `AsyncPostgresStore` per D10: the user's memories loaded up front, and the local tool `memory_update` on the approval list per D13 (approve and reject only); check in the deployed app that the pause, Approve, Reject and a resume after an app restart work, else take the quote-check fallback (DR-39) | `resources/lakebase.yml`, `agent/` |
| 4.5 | Minimal system prompt in the MLflow Prompt Registry (`tender_radar_gold.ai`), bound in `agent.toml` and loaded by the agent at the `production` alias (0.16), with the company profile up front; tool-result clearing; citation rule; explicit model | `agent/` |
| 4.6 | The template's chat UI (served, B9); feedback logged to MLflow | `agent/` |
| 4.7 | App resource in the bundle: resources, grants, `user_api_scopes: [genie]`, env (the model service in `tender_radar_gold.ai` as `AGENT_MODEL_SERVICE_AGENT`, experiment, index, Lakebase); Runtime Store variables (0.15); prompt schema grants for the app's service principal (0.16) | `resources/agent_app.yml` |
| 4.8 | Score C in process on the full set; compare with A, B and D | `eval/variants/agent_c.py` |

**Gate:** C compared on quality, latency and cost; winner chosen and written down.

## Phase 5: ship and write up

| # | Work |
| --- | --- |
| 5.1 | `deploy.yml`: `databricks bundle deploy`, start the app if stopped, smoke subset, fail on a drop against the last release |
| 5.2 | Weekly full evaluation of all variants: a job with `run_as` the owner (D12), approving Genie's MCP tool per session from code (0.19h) |
| 5.3 | Monitoring: registered MLflow scorers on sampled traces once spans upload from the app; feedback reviewed weekly; a LoggedModel per deploy |
| 5.4 | Write-up: RAG vs just-in-time, which door suits which question, the Free Edition constraints; keep the reference architecture's source and the part documents (`docs/architecture/`) in step |
| 5.5 | One AI/BI dashboard over `mv_tenders` and `mv_awards` (D19, DR-58): spend of plausible awarded values with the lots left out, open tenders and their fit; every number through `MEASURE()`. Declared with the bundle's `dashboards` resource from a `.lvdash.json` file in `src/semantics/` (`file_path`, `warehouse_id`, `dataset_catalog`). Needs 2.5. The resource is in the v1.29.0 schema but not yet deployed here; fallback: build it in the UI and keep its exported JSON in the repo |

## Next actions

1. After the merge to `main`, run `ingest` once by hand (Actions, Run workflow) and check its log and the Volumes; then let the schedule run.
2. The first `ingest` run after the merge is also the first time `tender-radar-ingest` starts the job, and the first push runs `ci.yml` on GitHub.
3. Renew the local `tender-radar-ci` secret before it expires on 2 January 2027 (deploys stay local until 5.1, D15). The GitHub copy comes with the evaluation workflow (3.5) or `deploy.yml` (5.1), whichever is first; `deploy.yml` needs `uv` on the runner, as the bundle builds the parsers' wheel (DR-52).
4. Rotate the `tender-radar-ingest` secret before it expires on 3 March 2027.
5. With 2.5: the value status per won lot and the review file for lots above 1 billion PLN (D17, DR-56); Claude's first review pass covers the 160 lots there now, for the owner to spot-check.
