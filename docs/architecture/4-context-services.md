# Part 4: context services, governed in Unity Catalog

Four Unity Catalog objects hold all the context a question needs beyond the company profile: a hybrid AI Search index over the chunks, two table functions over gold, the metric views and a curated Genie Agent over them. They are the agent's four retrieval tools, and the Genie doors read the same objects, so every door gets the same answer. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    CH["3 docs_chunks<br/>change data feed on"]
    GT["2 Gold tables<br/>open_tenders, buyer_spend, requirements,<br/>sections, fit_scores"]

    subgraph P4["4 Context services in Unity Catalog"]
        IDX["Hybrid AI Search index<br/>Delta Sync, Qwen3 embeddings"]
        FN["UC table functions<br/>gold agent: tenders_find, tenders_get"]
        MV["Metric views<br/>mv_tenders, mv_awards"]
        GA["Genie Agent<br/>curated for tenders"]
    end

    AG["5 Agent tools"]
    DOORS["7 Genie Agent and Genie One doors,<br/>AI/BI dashboards"]

    CH -->|"sync"| IDX
    GT --> FN
    GT --> MV
    MV --> GA
    FN --> GA
    IDX -->|"tenders_search_text"| AG
    FN -->|"tenders_find, tenders_get"| AG
    GA -->|"tenders_analytics, as the user"| AG
    FN --> DOORS
    MV --> DOORS
    GA --> DOORS

    classDef neighbour fill:#f2f2f2,stroke:#b0b0b0,color:#707070
    class CH,GT,AG,DOORS neighbour
```

## How it runs

Each service is built from code and refreshed after the pipeline. Metric views, the functions and their grants are SQL that a job task applies, because metric views are not a bundle resource; the index and the Genie Agent are bundle resources.

```mermaid
flowchart LR
    subgraph Deploy["Bundle deploy, as tender-radar-ci"]
        R1["AI Search endpoint and HYBRID index"]
        R2["Genie Agent from its .geniespace.json"]
    end
    subgraph Daily["After each pipeline update"]
        S1["Semantics job, SQL task:<br/>mv_tenders, mv_awards (YAML 1.1),<br/>column comments, the two functions"]
        S2["Index sync from docs_chunks"]
    end
    GOLD[("gold tables")] --> S1
    CH[("docs_chunks")] -->|"triggered sync"| S2
    R1 --> S2
    S1 --> R2
```

At question time the agent narrows in three steps it controls:

1. **Filter.** Structured questions (open, in Silesia, deadline after 15 January, value above X) go to gold tables through `tenders_find`, never to vectors. The agent keeps only tender IDs and one-line summaries.
2. **Search.** Hybrid search over chunked notice and document text through `tenders_search_text`, restricted with metadata filters (country, CPV prefix, deadline). Hybrid matters here because tender text is full of exact identifiers (CPV codes, notice numbers, certificate names) that pure vector search misses.
3. **Read.** `tenders_get(tender_id, sections=...)` returns only the requested sections. This is progressive disclosure: the agent pays tokens for a full requirements section only after search has shown it is relevant.

Analytics questions skip the three steps: `tenders_analytics` asks the Genie Agent, which answers from the metric views. The full sequence is in [part 5](5-agent-and-chat-app.md#how-it-runs).

## Design

### Search index

AI Search combines vector similarity with BM25 using Reciprocal Rank Fusion and returns at most 200 results per hybrid query ([AI Search docs](https://docs.databricks.com/aws/en/ai-search/ai-search)).

| Choice | Value | Why |
| --- | --- | --- |
| Index type | Delta Sync, Databricks-managed embeddings | Stays in sync with the chunk table; queries are embedded server-side |
| Embedding model | `databricks-qwen3-embedding-0-6b` | Multilingual: Polish and cross-language queries ranked correctly in the spike; the other served embedding models are English only |
| Endpoint | Standard | Supports continuous sync and column selection; storage-optimized lacks both and adds about 250 ms per query |
| Source table | Change data feed on | Required for Delta Sync on standard endpoints |
| Filter columns | `country`, `cpv_prefix`, `deadline`, `doc_type`, `tender_id` | Lets search follow the filter step |
| Query mode | Hybrid (`index_subtype: HYBRID`, a Beta field, verified) | Exact identifiers (see step 2) |
| Synced columns | All (no `columns_to_sync` in the bundle) | With `columns_to_sync`, CLI v1.29.0 plans to recreate the index on every redeploy |

**How the agent calls it.** Through a small custom tool, `tenders_search_text`, that calls the index query API with `query_type = HYBRID`, metadata filters from the filter step and a low `num_results`, and returns tender ID, section, page and chunk text. The managed AI Search MCP server was tested and works, but its tool takes only a query string, with no filters and no result count, so it cannot follow the filters. The tool runs as the app's service principal, which needs `SELECT` on the index.

**Not used, and why.** Reranking is listed as an AI Search feature but the page gives no details, so it is an experiment on variant C, not a dependency. Genie Search, which indexes Drive, Jira and Confluence for Genie One, needs an account admin, so it is out of reach and not needed here.

### UC table functions

`tenders_find` and `tenders_get` are SQL table functions in `tender_radar_gold.agent` that read the gold tables directly. The UC functions MCP server exposes every function in a schema, so `agent` holds only these two; `search_documents`, for the Genie Agent's Agent mode, sits in `genie` for the same reason ([part 7](7-genie-and-dashboards.md#conversations-in-genie)).

- `tenders_find` returns tender ID, title, buyer, deadline, value and fit score, paged 10 at a time.
- `tenders_get` returns the extracted requirement fields with their citations, plus the raw text of the requested sections only, from the sections table ([part 3](3-document-intelligence.md#chunks-and-sections)).
- Both take a `response_format` of `concise` or `detailed`, return human-readable IDs and specific, actionable error rows, following Anthropic's tool-design guidance. The function's `COMMENT` is the tool description; the same functions are the Genie Agent's SQL functions.

### Metric views

**Semantic layer first (P4).** Genie and the agent are only as good as the metadata they read, so the gold layer carries:

- Table and column comments in plain business language (for example, what `wadium_amount` means and in which currency).
- Unity Catalog metric views as the source of every number the system reports ([metric views](https://docs.databricks.com/aws/en/uc-semantics/metric-views/)).
- Example SQL and text instructions inside the Genie Agent for the 10 to 15 most common questions.
- Genie benchmarks: a fixed question set to test the Genie Agent after each curation change.

**Metric views: the single source of truth for numbers.** Every count, value or rate that Genie, the dashboards or the agent reports comes from a Unity Catalog metric view, never from an LLM adding numbers up. A measure is defined once and can be grouped by any of its dimensions. That matters here for five reasons:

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

`mv_awards` uses result notices only, so it covers past tenders, not open ones. Its sum counts the lots whose value status is `ok` and those reviewed as plausible, and gives the number of lots left out and a median beside it ([value status](2-lakehouse.md#coverage-and-value-status), DR-56). Joins are declared in the YAML (star schema over the lot fact); query-time joins are Beta, so the design avoids them. Window measures (such as a trailing 12-month value) are Experimental and need metric view YAML `version: 0.1`, while synonyms, display names and formats need `version: 1.1` (DBR 17.3+), so v1 uses 1.1 without window measures, and Genie answers "last 12 months" with a date filter. Metric views are not a bundle resource type, so a job SQL task applies their YAML. Certifying them, the Domain and the glossary Page that make them modeled knowledge for Genie One are in [part 7](7-genie-and-dashboards.md#genie-ontology).

**How they are queried.** Every measure goes through `MEASURE()` and `SELECT *` is not allowed. The Genie Agent and dashboards handle that themselves. The code agent reaches metric views through the Genie tool (`tenders_analytics`). Phase 0 showed that a Unity Catalog SQL function can query a metric view (0.7), so a deterministic `tenders_metric` function is an experiment worth scoring against the Genie tool, but it is not a sixth tool by default.

### The Genie Agent

One curated Genie Agent over the gold tables does three jobs: it is the analytics tool the code agent calls (`tenders_analytics`, run as the signed-in user), a door where users ask tender questions directly ([part 7](7-genie-and-dashboards.md)), and the low-code baseline, variant A, in the evaluation. Genie Agents are the official replacement for the legacy Knowledge Assistant and Supervisor Agent ([legacy offerings](https://docs.databricks.com/aws/en/agents/legacy/)). The bundle declares it with the `genie_spaces` resource from an exported `.geniespace.json`: Genie Agents were formerly called Genie spaces; the API paths (`/api/2.0/genie/spaces`), the `space_id` field, the CLI's `genie` commands and the bundle's `genie_spaces` resource keep the old name. The bundle's newer `genie_agents` resource calls `POST /api/2.0/genie/agents`, which returns 404 here. It lists the metric views, the tables of extracted requirements with their citations, and `tenders_find` and `tenders_get` as SQL functions (`instructions.sql_functions`).

**Tuning tool: Genie Workbench (optional).** [Genie Workbench](https://github.com/databricks-solutions/databricks-genie-workbench) is an open-source tool from databricks-solutions for creating, scoring and optimizing Genie Agents: it drafts an agent from requirements and Unity Catalog tables, scores it with a rule-based "IQ scan", and tunes it against benchmark questions with an Auto-Optimize pipeline. It is worth using in Phase 3 because the Genie Agent is both baseline A and the analytics tool of variant C, so improving it lifts both. How it fits Free Edition:

- It runs only as a Databricks App, so it takes one of the 3 app slots. Start it only while tuning; Free Edition stops apps after 24 hours anyway.
- Run it without Lakebase. Lakebase is optional for it (history and sessions then live in memory), and the single Lakebase project is reserved for agent sessions and memory.
- The installer needs roughly workspace-admin rights; the owner is in the workspace `admins` group (verified), but the installer itself is untested here.
- Databricks support does not cover it; issues go to GitHub on a best-effort basis. It is tooling, never a runtime dependency.

**Guard against overfitting.** Auto-Optimize tunes against benchmark questions. If those overlap the evaluation set, variant A's score is inflated. Tune on a separate set of about 30 questions, and keep the frozen evaluation set held out, as P7 requires.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| One standard endpoint, one hybrid index with multilingual embeddings | A storage-optimized endpoint; the English-only embedding models | [DR-21](../decisions.md#dr-21-one-ai-search-endpoint-one-hybrid-index) |
| A local search tool over the query API, with filters | The managed AI Search MCP tool, which takes no filters | [DR-22](../decisions.md#dr-22-the-agents-search-tool-is-a-local-tool-over-the-query-api) |
| Four consolidated retrieval tools, no raw SQL | A generic SQL tool; the `system.ai.dbsql` MCP for the agent; multi-agent designs | [DR-23](../decisions.md#dr-23-one-agent-four-retrieval-tools-no-raw-sql) |
| Metric views as the single source of numbers, YAML 1.1, no window measures | An LLM adding numbers up; window measures (YAML 0.1, which lacks synonyms and formats) | [DR-19](../decisions.md#dr-19-metric-views-are-the-single-source-of-truth-for-numbers) |
| Sums of plausible awarded values, with the count left out and a median | Summing every published value | [DR-56](../decisions.md#dr-56-awarded-values-that-are-publisher-errors-flag-never-change-review-the-large-ones) |
| The Genie Agent from the bundle's `genie_spaces` resource, with the two functions as SQL functions | The newer `genie_agents` resource, which returns 404 here | [DR-31](../decisions.md#dr-31-the-genie-agent-from-the-bundle) |

## Limits and open items

- Free Edition allows one AI Search endpoint. In CLI v1.29.0 `vector-search-indexes query-index` fails to parse the response (the Python client and the REST API work), and `columns_to_sync` makes every redeploy want to recreate the index (0.17b).
- Reranking: listed, no details; an experiment, not a dependency.
- Metric views: query-time joins are Beta, window measures Experimental; neither is used.
- Genie questions were the largest quota item on 2 December 2026 (9.2 DBU), so variant A runs in the weekly evaluation, not per commit.
- Not yet checked: a Genie Agent joining a Domain; the Genie Workbench installer.
- Not yet built: all of this part (Phase 2 and 3).

## Status and code

- To build: the index (2.4), the semantics and metric views (2.5), the two functions (2.7) in [build-plan.md](../build-plan.md#phase-2-document-intelligence-and-search); the Genie Agent's curation (3.3) in [Phase 3](../build-plan.md#phase-3-evaluation-set-and-baselines); tool descriptions tuned from evaluation failures (4.2) in [Phase 4](../build-plan.md#phase-4-the-just-in-time-agent-variant-c).
- Code: `src/sql/agent_tools/` (the two functions), `src/sql/genie/` (`search_documents`), `src/semantics/` (comments, metric view YAML, the `.geniespace.json`), `resources/search.yml`.
- Evidence: A2b in [round 1](../spike-results.md#round-1-installed-tooling-vs-plan-2-december-2026); B8 and B12 in [round 2](../spike-results.md#round-2-items-the-first-round-left-unverified-2-december-2026); 0.7, 0.8 and 0.17b in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026).
