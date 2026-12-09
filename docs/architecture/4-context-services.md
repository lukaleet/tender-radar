# Part 4: context services, governed in Unity Catalog

Four Unity Catalog objects hold all the context a question needs beyond the company profile: a hybrid AI Search index over the chunks, two table functions over gold, the metric views and a curated Genie Agent over them. They are the agent's four retrieval tools, and the Genie doors read the same objects, so every door gets the same answer. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    CH["3 gold search.passages<br/>notice and document passages,<br/>change data feed on"]
    GT["2 Gold tables<br/>tender_lots, tender_sections, fit_scores,<br/>tender_requirements, awarded_lots"]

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

Each service is built from code. Metric views, their tags and the two functions are SQL that the job `tender-radar-semantics` applies, because neither is a bundle resource (the grants are the bundle's, per schema); the endpoint, the index and the Genie Agent are bundle resources. A metric view or function reads its gold tables live, so the job runs after a deploy that changes them or the tables they read, not after every pipeline update: by hand until `deploy.yml` (5.1) runs it. The index syncs after each run of the documents job, which each pipeline update starts: the job's `passages` task replaces the changed passages in its source table and asks for the sync (DR-77).

```mermaid
flowchart LR
    subgraph Deploy["Bundle deploy, as tender-radar-ci"]
        R1["search-up and search-down jobs"]
        R2["Genie Agent from its .geniespace.json"]
    end
    subgraph AfterDeploy["After a deploy that changes them, as tender-radar-ci"]
        S1["Semantics job, SQL file tasks:<br/>mv_tenders, mv_awards (YAML 1.1),<br/>Domain tags, the two functions (2.7)"]
        S3["Certify job, as the owner:<br/>certification tags"]
    end
    subgraph Daily["After each pipeline update, as tender-radar-ci"]
        S2["passages task of the documents job:<br/>MERGE into search.passages, then a triggered sync"]
    end
    GOLD[("gold tables")] --> S1
    CH[("search.passages")] -->|"triggered sync"| S2
    R1 -->|"search-up, on demand:<br/>endpoint and HYBRID index"| S2
    S1 --> S3
    S1 --> R2
```

At question time the agent narrows in three steps it controls:

1. **Filter.** Structured questions (open, in Silesia, deadline after 15 January, value above X) go to gold tables through `tenders_find`, never to vectors. The agent keeps only tender IDs and one-line summaries.
2. **Search.** Hybrid search over chunked notice and document text through `tenders_search_text`, restricted with metadata filters (tender, CPV prefix, deadline, notice or documents). Hybrid matters here because tender text is full of exact identifiers (CPV codes, notice numbers, certificate names) that pure vector search misses.
3. **Read.** `tenders_get(tender_id, sections=...)` returns only the requested sections. This is progressive disclosure: the agent pays tokens for a full requirements section only after search has shown it is relevant.

Analytics questions skip the three steps: `tenders_analytics` asks the Genie Agent, which answers from the metric views. The full sequence is in [part 5](5-agent-and-chat-app.md#how-it-runs).

## Design

### Search index

AI Search combines vector similarity with BM25 using Reciprocal Rank Fusion and returns at most 200 results per hybrid query ([AI Search docs](https://docs.databricks.com/aws/en/ai-search/ai-search)).

| Choice | Value | Why |
| --- | --- | --- |
| Index type | Delta Sync, Databricks-managed embeddings of `text_to_embed` | Stays in sync with its source table; queries are embedded server-side |
| Embedding model | `databricks-qwen3-embedding-0-6b` | Multilingual: Polish and cross-language queries ranked correctly in the spike; the other served embedding models are English only |
| Endpoint | Standard, on demand: `tender-radar-search-up` creates it and the index, `tender-radar-search-down` deletes them after use and every night, unless an evaluation run is active, which `eval.yml` follows with its own search-down (DR-86) | It bills a flat 4 DBU an hour, queried or not, about 96 DBU a day; bringing it up costs about 2.3 DBU and half an hour (2.4c, DR-21) |
| Source table | Gold `search.passages`, change data feed on: passages of the notice text of the open target tenders and of every tender with chunked documents, and the documents' `ai_prep_search` chunks, each with the tender, buyer and lot or document in front of the text it embeds (DR-77) | Required for Delta Sync on standard endpoints; a MERGE writes only the passages that changed, so nothing is embedded twice |
| Filter columns | `tender_id`, `source`, `cpv_division`, `cpv_group`, `cpv_class`, `cpv_category`, `main_cpv`, `deadline` | Lets search follow the filter step. A filter is an exact value or a list, so each CPV prefix length has a column of its own; every tender is Polish, so no country |
| Query mode | Hybrid (`index_subtype: HYBRID`, a Beta field, verified) | Exact identifiers (see step 2) |
| Synced columns | All (no `columns_to_sync` in the bundle) | With `columns_to_sync`, CLI v1.29.0 plans to recreate the index on every redeploy |
| Reranking | None: the built-in reranker is refused on this workspace ("not yet enabled", 2.4d) | Per the docs it re-scores the hybrid results in under a second for about 10 to 15% better results; nothing states its languages, so it is measured on Polish against hybrid alone and stays optional (DR-21, 2.4a) |

**How the agent calls it.** Through a small custom tool, `tenders_search_text`, that calls the index query API with `query_type = HYBRID`, metadata filters from the filter step and a low `num_results`, and returns tender ID, section, page and chunk text. The model sets the filters as typed arguments (`tender_id`, one or several, `cpv`, `deadline_from`, `deadline_to`, `status`, `source`), the tool turns them into `filters_json` (2.4e), returns the best passage of each tender from the 50 it asks for unless tender IDs are given (D33), and it traces its call as a retriever span for MLflow's retrieval judges (D25, DR-22). The managed AI Search MCP server was tested and works, but its tool takes only a query string, with no filters and no result count, so it cannot follow the filters. The tool runs as the app's service principal, which needs `SELECT` on the index. Since then the docs list filters, `num_results`, `HYBRID` and reranking for the managed tool as `_meta` parameters the client sets, and recommend the AI Bridge `VectorSearchRetrieverTool` for Python agents, so the choice was reopened (2.4a). Tried on models: with the AI Bridge format, where the model writes each filter as a key with its operator and a value, Qwen 3.5 122B and gpt-oss-120b each wrote 4 wrong filters that the typed tool avoided, for example "open" as a deadline equal to today, and Llama 4 Maverick none (2.4b). The owner kept the local tool (D25).

**Not used, and why.** The built-in reranker: this workspace refuses it (2.4d). `tenders_find` gets no ranking model: its filters are exact (a reference, a date, a region), and Genie's SQL, which calls the same function, cannot reach `vector_search()` (0.17). Genie Search, which indexes Drive, Jira and Confluence for Genie One, needs an account admin, so it is out of reach and not needed here.

### UC table functions

`tenders_find` and `tenders_get` are SQL table functions in `tender_radar_gold.agent` (built in 2.7, `src/sql/agent_tools/`). The UC functions MCP server exposes every function in a schema, so `agent` holds only these two; `search_documents`, for the Genie Agent's Agent mode, sits in `genie` for the same reason ([part 7](7-genie-and-dashboards.md#conversations-in-genie)). The function's `COMMENT` is the tool description and each parameter's comment describes its argument, following Anthropic's tool-design guidance: say when to use the tool and what to do next, return human-readable IDs, page long results, and answer a wrong call with a message that says what to change. The UC functions MCP server passes them through word for word. `eval/tools/run.py` tries every change on three `system.ai` models with 24 questions before it is deployed: with the current text Qwen 3.5 122B and Llama 4 Maverick choose the right tool and arguments for 24 of 24, gpt-oss-120b for 23 (DR-66, 2.7d). The same functions are the Genie Agent's SQL functions (3.3).

**Rights.** They read `tender_lots`, `tender_sections`, `fit_scores` and `tender_requirements` in gold and nothing else (a test checks it). A SQL function reads its tables with its owner's rights, so a caller needs only `EXECUTE` on it, with `USE CATALOG` and `USE SCHEMA`: a caller with `EXECUTE` alone got the rows and was refused `SELECT` on the table itself (2.7a). The app's service principal and Genie users therefore get no `SELECT` on gold for these tools, and a prompt injected into a tool argument reaches nothing but what the two functions return.

**`tenders_find`** (`keywords`, `cpv`, `voivodeship`, `buyer`, `min_value_pln`, `max_value_pln`, `requirement`, `requirement_min_pln`, `requirement_max_pln`, `deadline_from`, `deadline_to`, `published_from`, `published_to`, `min_fit`, `status`, `sort_by`, `page`, `response_format`) returns one row per tender, 10 a page, by default the open ones (for a period that ended before today, all of its tenders) with the best fit first and then the nearest deadline. Every filter is optional and they combine with AND.

- Keywords must all appear in the title, a lot title, the buyer name, the buyer reference or a TED number of the tender, ignoring case and Polish letters; tenders where they appear as one phrase come first, so `ZP 59/26` puts that buyer reference first. They are for a tender the user can name; the description sends a subject or a requirement in the user's own words to `tenders_search_text`, so the two tools do not overlap (DR-66).
- `published_from` finds tenders published or last changed since a date ("new this week"), and with `published_to` those of a period ("in 2025"); with `status` left empty, a publication period or date lists all of its tenders, closed ones included, as such a question means; with `status => 'open'` it lists those still open, and the last row's message says the closed ones were left out. The default followed rounds 3 and 4: Genie closed past periods with both dates but never added `status => 'any'`, so each got the few tenders still open (3.3d), and counted this year's tenders, a period that has not ended, as its open ones alone (3.3e). The buyer is matched as published, in Polish, and the parameter says to translate an English name first. `published_to` came from tuning the Genie Agent, which sent past periods to `tenders_find` with no end date (3.3b). Dates are text, converted inside: a Genie Agent refuses a SQL function with a DATE parameter, and the UC functions MCP server lists one as a string anyway (3.3a). `min_fit` is for questions about fit only, as it leaves out every tender without a score.
- The voivodeship matches its Polish or English name by its start, with or without Polish letters; CPV takes code prefixes such as `72,48`.
- The value is the sum of the lots' plausible estimates (status `ok`, DR-62). Most notices publish none, so a value filter leaves those out, and the no-match message says so.
- `requirement` (deposit, turnover or references) with a minimum, a maximum or both in PLN compares the amounts in `tender_requirements`, converted once in the view (`amount_pln`). A tender matches when any of its lots does, and with only a maximum, a tender whose source says it sets no such requirement matches too. Each row's `requirement_match` gives the matching amounts with their lot, VAT basis, each contract or together, and source (SWZ pages or the notice), and the last row's message counts the tenders it could not compare: not read yet (only open tenders of CPV 72 and 48 are read) or with no amount stated (D37, DR-81). The description sends a tender whose TED number is known to `tenders_get` (2.7f).
- Concise rows hold rank, tender ID, title, buyer and city, voivodeship, deadline, estimated value, lots, fit, TED link, the requirement match when one is asked for, the number of matches and a message; `detailed` adds the fit reason, main CPV, procedure type and documents link.
- The last row of a page says how to get the next one. A wrong argument, no match or a page past the end returns one row whose message says what to change.

**`tenders_get`** (`tender_id`, `sections`, `lot`, `response_format`) returns rows of `part`, `lot_id`, `name` and `content`. The long format let the requirements extracted from the notice and the SWZ join as another part without changing the signature (2.2, DR-71).

- Without `sections` it returns an overview (title, buyer, buyer reference, procedure, deadline, status, estimated value, TED and documents links), the fit with its reason and blockers, one line per lot, and the list of the tender's sections with their sizes. The agent then asks for only the sections it needs (step 3 above).
- Sections are the 15 fixed keys the parsers write (DR-50), from gold `tender_sections`; a test checks that the function knows every key. `concise` cuts each section at 2,000 characters and lists at most 20 lots; `detailed` allows 20,000 characters and every lot; a cut says where it cut and how to get more. A requested section the notice lacks gets a message that points to the sections that often hold the same text and to the procurement documents.
- `requirements` is a section name too: one `requirement` row per value from gold `tender_requirements`, in words (references with count, scope, value and years; a certificate and who holds it; the deposit; a minimum turnover; limits on subcontracting; joint bids; each award criterion and its weight), with its source, the SWZ pages or the notice's own words, and its confidence. Not stated says the source is silent, not that the requirement is absent. The first call lists how many values there are and from which input. A requirement's lot is a part number, so a lot asked for keeps the rows of the whole tender and of part N for `LOT-000N`; a tender with nothing extracted yet gets a message that says which tenders are read and points to the notice sections and the documents.
- An earlier TED number works. A change notice replaces the contract notice it changes, and 74,634 of the 177,259 contract notices change another one (one swimming pool tender has 35 earlier versions). Gold `tender_lots.earlier_versions` lists them, so `tenders_get` answers with the current version and a message to cite its number, and `tenders_find` finds a tender by any of its numbers. The demo tender ZP 59/26 was published as 777986-2026 and replaced by 833977-2026 on 1 December 2026.

### Metric views

**Semantic layer first (P4).** Genie and the agent are only as good as the metadata they read, so the gold layer carries:

- Table and column comments in plain business language (for example, what a requirement's `amount` means for a deposit and in which currency), written in the SQL that creates each gold table or view, the pipeline's or a job's, so every refresh keeps them.
- Unity Catalog metric views as the source of every number the system reports ([metric views](https://docs.databricks.com/aws/en/uc-semantics/metric-views/)).
- Example SQL, one per query shape, and one short text instruction inside the Genie Agent.
- The tuning set, scored by the evaluation's rules, to test the Genie Agent after each curation change (DR-84).

**Metric views: the single source of truth for numbers.** Every count, value or rate that Genie, the dashboards or the agent reports comes from a Unity Catalog metric view, never from an LLM adding numbers up. A measure is defined once and can be grouped by any of its dimensions. That matters here for five reasons:

1. **Correct numbers.** Aggregation is deterministic SQL, so "total value of open IT tenders in Silesia" has one answer, whoever asks.
2. **One definition, every consumer.** The same metric view serves Genie Agents, AI/BI dashboards, SQL, alerts and external BI tools ([query metric views](https://docs.databricks.com/aws/en/uc-semantics/metric-views/query)).
3. **Context for agents.** Agent metadata (synonyms, display names, formats) exists to improve agent accuracy, so "przetarg", "tender" and "notice" resolve to the same thing and values show in PLN or EUR consistently.
4. **Speed on a 2X-Small warehouse.** Materialization pre-computes aggregations and the engine rewrites queries to use them.
5. **Evaluation ground truth.** Expected answers for the analytics questions in the evaluation set are computed by querying the metric view, not written by hand.

**The metric views** (built in 2.5, `src/semantics/`):

| Metric view | Source, grain | Dimensions | Measures |
| --- | --- | --- | --- |
| `mv_tenders` | `tender_lots`, one row per lot of a contract notice | voivodeship (Polish and English), buyer, buyer group, buyer legal type, CPV division and its name, contract nature, procedure type, status (open or closed), publication month and year, deadline date, framework agreement, EU funded, estimate status, led from abroad; fit band with 2.6 | tenders, lots, open lots, lots with an estimate, estimates left out, estimated value (PLN, EUR), open estimated value, average and median estimated value; share above the fit threshold with 2.6 |
| `mv_awards` | `awarded_lots`, one row per won lot of a result notice | voivodeship (Polish and English), buyer, buyer group, CPV division and its name, contract nature, procedure type, award month and year, value status, led from abroad, single bid, won by an SME, framework agreement | awarded lots, awarded value (PLN, EUR), lots in the sum, lots left out, lots without a value, median awarded value, average bids, single-bid share, SME share of awards |

The Buyer dimension of both is `buyer_label`, one label per buyer ID, so a buyer's spellings and numbers are one row and distinct buyers of one generic name are not ([part 2](2-lakehouse.md#design), DR-76). Each dimension and measure has a comment and, where people use other words, synonyms in Polish and English ("województwo", "zamawiający", "spend", "wartość szacunkowa"); values carry currency and percentage formats. `mv_awards` uses result notices only, so it covers past tenders, not open ones. Its sums count lots whose value status is `ok` and that are led from Poland (DR-80), and the views' own comments ask for the count left out and the median beside every sum ([value status](2-lakehouse.md#coverage-and-value-status), DR-56); `mv_tenders` does the same for estimates (DR-62). Measured on 4 December 2026, after the rules were refined (D24): awarded value of 242.4, 299.4 and 360.9 billion PLN for 2024 to 2026, with 878, 1,523 and 1,525 lots left out and a median lot of 105,810, 110,089 and 125,653 PLN. The gold tables carry the labels as columns, so the views declare no joins; query-time joins are Beta, so the design avoids them. Window measures (such as a trailing 12-month value) are Experimental and need metric view YAML `version: 0.1`, while synonyms, display names and formats need `version: 1.1` (DBR 17.3+), so v1 uses 1.1 without window measures, and Genie answers "last 12 months" with a date filter. Metric views are not a bundle resource type, so a job SQL file task applies their YAML; it splits a file at every semicolon, even inside the YAML and in comments, so the files keep semicolons for statement ends only (2.5c). The catalog is written out, because a task parameter cannot reach inside the YAML. Certifying them, the Domain and the glossary Page that make them modeled knowledge for Genie One are in [part 7](7-genie-and-dashboards.md#genie-ontology).

**How they are queried.** Every measure goes through `MEASURE()` and `SELECT *` is not allowed. The Genie Agent and dashboards handle that themselves. The code agent reaches metric views through the Genie tool (`tenders_analytics`). Phase 0 showed that a Unity Catalog SQL function can query a metric view (0.7), so a deterministic `tenders_metric` function is an experiment worth scoring against the Genie tool, but it is not a sixth tool by default.

### The Genie Agent

One curated Genie Agent over the gold tables does three jobs: it is the analytics tool the code agent calls (`tenders_analytics`, run as the signed-in user), a door where users ask tender questions directly ([part 7](7-genie-and-dashboards.md)), and the low-code baseline, variant A, in the evaluation. Genie Agents are the official replacement for the legacy Knowledge Assistant and Supervisor Agent ([legacy offerings](https://docs.databricks.com/aws/en/agents/legacy/)). The bundle declares it with the `genie_spaces` resource from an exported `.geniespace.json`: Genie Agents were formerly called Genie spaces; the API paths (`/api/2.0/genie/spaces`), the `space_id` field, the CLI's `genie` commands and the bundle's `genie_spaces` resource keep the old name. The bundle's newer `genie_agents` resource calls `POST /api/2.0/genie/agents`, which returns 404 here. It lists the metric views, the tables of extracted requirements with their citations, and `tenders_find` and `tenders_get` as SQL functions (`instructions.sql_functions`).

**What it holds (3.3, 8 December 2026).** `src/semantics/genie/build_space.py` writes `tender_radar.geniespace.json`; the bundle deploys it as `tender-radar-ci` with `CAN_MANAGE` for the owner (`resources/genie.yml`). Curation follows Databricks' order, descriptions and example SQL before text ([Curate an effective Genie Agent](https://docs.databricks.com/aws/en/genie/best-practices)):

- Data: `mv_tenders` and `mv_awards` for every number, `tender_lots` to list tenders, `tender_requirements` for requirements and award criteria with their sources, and one join between the two tables. Genie stores metric views under `tables`, so the file lists them there and a redeploy changes nothing (3.3a). Column settings hide the pipeline's review and identifier columns and switch on value matching for the coded dimensions, whose comments name every code with its Polish name.
- `tenders_find` and `tenders_get` as SQL functions. Genie refuses a SQL function with a DATE parameter, when a question arrives, so `tenders_find` takes its dates as text (3.3a).
- Nine example queries, one per query shape, each run on the warehouse before it is listed, on tenders, buyers and slices that neither the evaluation set nor the tuning set asks about.
- One text instruction under 2,000 characters for what the data cannot say for itself: what a tender and a buyer are, which source answers which kind of question, and what to say for a period outside the data or for budgets.
- Agent mode: `system.ai.dbsql` with guidance to call `search_documents` ([part 7](7-genie-and-dashboards.md#conversations-in-genie)).

**Tuning on the tuning set, by the evaluation's rules.** `eval/tune.py` asks the 30 tuning questions in Chat mode through the Conversation API as the owner and scores each answer, Genie's text with its result table, by the pass rule of its category (DR-83); a change follows only from a failure whose cause it removes, and `src/semantics/genie/tuning.md` records each round. The frozen evaluation set stays held out, as P7 requires, and the Genie Agent carries no benchmarks: Genie's own benchmark run rates an extra column as bad and compares result sets only, while the evaluation scores the text a user reads ([DR-84](../decisions.md#dr-84-the-genie-agent-curated-on-the-tuning-set-scored-by-the-evaluations-rules)).

**Genie Workbench: not used.** [Genie Workbench](https://github.com/databricks-solutions/databricks-genie-workbench), an open-source tool from databricks-solutions, drafts, scores and auto-optimizes Genie Agents against benchmark questions. It runs only as a Databricks App, taking one of the three app slots, its installer is untested here, and its Auto-Optimize tunes against benchmarks, which this Genie Agent does not carry, so the runner above does the tuning (DR-84).

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| One standard endpoint on demand, one hybrid index with multilingual embeddings, no reranker | An endpoint always on (96 DBU a day); the endpoint as a bundle resource; a storage-optimized endpoint; English-only embedding models | [DR-21](../decisions.md#dr-21-one-ai-search-endpoint-one-hybrid-index-up-only-when-needed) |
| The index's source: notice and document passages with the tender in front, written by a MERGE | One passage per section; chunks without context; every open notice from the start | [DR-77](../decisions.md#dr-77-the-indexs-source-passages-of-notices-and-documents-built-by-the-documents-job) |
| The search gate keeps its bar of 10 of 10, open at 9 of 10, and is measured again through the agent | Passing at 9 of 10; rewriting the missed query; translating every query into Polish | [DR-79](../decisions.md#dr-79-the-search-gate-stays-at-10-of-10-and-is-measured-again-through-the-agent) |
| A local search tool over the query API, with filters | The managed AI Search MCP tool, which takes no filters | [DR-22](../decisions.md#dr-22-the-agents-search-tool-is-a-local-tool-over-the-query-api) |
| Four consolidated retrieval tools, no raw SQL | A generic SQL tool; the `system.ai.dbsql` MCP for the agent; multi-agent designs | [DR-23](../decisions.md#dr-23-one-agent-four-retrieval-tools-no-raw-sql) |
| Metric views as the single source of numbers, YAML 1.1, no window measures | An LLM adding numbers up; window measures (YAML 0.1, which lacks synonyms and formats) | [DR-19](../decisions.md#dr-19-metric-views-are-the-single-source-of-truth-for-numbers) |
| Sums of plausible awarded values, with the count left out and a median | Summing every published value | [DR-56](../decisions.md#dr-56-awarded-values-that-are-publisher-errors-flag-never-change-review-the-large-ones) |
| The same for estimated values | Summing every published estimate | [DR-62](../decisions.md#dr-62-estimated-values-get-the-same-status-and-review-as-awarded-values) |
| Tenders led from abroad left out of sums and counted as left out, kept in counts | Keeping them in sums; dropping them; counting Poland's share | [DR-80](../decisions.md#dr-80-tenders-led-from-abroad-count-as-tenders-and-sums-leave-them-out) |
| Two table functions with their owner's rights, a long-format `tenders_get` that lists sections before returning them, earlier TED numbers accepted | `SELECT` on gold for the app; fixed wide columns; refusing a replaced notice's number | [DR-64](../decisions.md#dr-64-the-two-table-functions-owners-rights-a-long-format-tenders_get-earlier-ted-numbers) |
| A typed filter on a requirement's amount in `tenders_find`, with each match's source and the tenders not compared | The Genie tool with the view; a sixth tool; text search | [DR-81](../decisions.md#dr-81-requirement-amounts-as-a-typed-filter-in-tenders_find) |
| The Genie Agent from the bundle's `genie_spaces` resource, with the two functions as SQL functions | The newer `genie_agents` resource, which returns 404 here | [DR-31](../decisions.md#dr-31-the-genie-agent-from-the-bundle) |
| The Genie Agent built by a script, tuned on the tuning set by the evaluation's rules, descriptions before instructions, no benchmarks in it | Genie Workbench's Auto-Optimize; Genie's own benchmarks; tuning on the evaluation set | [DR-84](../decisions.md#dr-84-the-genie-agent-curated-on-the-tuning-set-scored-by-the-evaluations-rules) |

## Limits and open items

- Free Edition allows one AI Search endpoint. In CLI v1.29.0 `vector-search-indexes query-index` fails to parse the response (the Python client and the REST API work), and `columns_to_sync` makes every redeploy want to recreate the index (0.17b). Filters on a Standard endpoint are exact values, lists and comparisons; a date string bounds a timestamp's whole day (2.4e).
- Reranking: refused on this workspace, "Reranking is not yet enabled for this workspace" (2.4d), so search is hybrid alone.
- The endpoint runs on demand (4 DBU an hour, 2.4c): search answers only after someone has run `tender-radar-search-up` and waited about half an hour, and the nightly `tender-radar-search-down` ends a session at 22:00 UTC. The tools must say that search is down rather than fail.
- The gate's known-item queries: 9 of 10 tenders in the top 5 with all 35 SWZ files indexed, 8 of 10 counted by passage (2.4g; the gate counts tenders since D33); the miss is an English query, 7th, and the gate stays open until the agent's evaluation (DR-79); Polish words are not stemmed, so a query's word form must match the text's for the keyword half to count it.
- Metric views: query-time joins are Beta, window measures Experimental; neither is used. Materialization is not switched on yet.
- The job's SQL file task splits files at every semicolon (2.5c); `CREATE OR REPLACE VIEW` drops a view's tags, so the job tags the views again on every run, and certification runs as the owner, as the principal may not assign the certification tag (2.5d, 2.5e).
- Genie questions were the largest quota item on 2 December 2026 (9.2 DBU), so variant A runs in the weekly evaluation, not per commit.
- Not yet checked: a Genie Agent joining a Domain; whether column value matching applies to metric views (the baseline still wrote values the data does not hold, 3.3b).
- A Genie Agent with a SQL function that takes a DATE parameter deploys, then fails every question (`INVALID_CERTIFIED_ANSWER_FUNCTION_EXCEPTION`, 3.3a).
- The functions read `fit_scores`, which the fit scoring job creates, and `tender_requirements`, which the documents job creates, so on a new workspace both run before the semantics job.
- `search_documents` exists only after `tender-radar-search-up` has run, as it is created with the index (2.4f). The `requirements` section (7 December 2026) came after the tool test of 2.7d, which runs again before the agent is evaluated.

## Status and code

- Built: the metric views and the semantics job (2.5, 4 December 2026), with tenders led from abroad left out of sums (8 December 2026, D36); the two functions (2.7, 6 December 2026), `tenders_find`'s requirement filter (8 December 2026, D37); the passages and the hybrid index, on demand since 8 December 2026 (2.3, 2.4 in [build-plan.md](../build-plan.md#phase-2-document-intelligence-and-search)). `search_documents` (8 December 2026, 2.4f, [part 7](7-genie-and-dashboards.md#conversations-in-genie)). The Genie Agent, tuned on the tuning set (3.3, 8 December 2026, D40). To build: tool descriptions tuned from evaluation failures (4.2) in [Phase 4](../build-plan.md#phase-4-the-just-in-time-agent-variant-c).
- Code: `src/sql/agent_tools/` (the two functions), `src/sql/genie/` (`search_documents`), `src/semantics/` (`mv_tenders.sql`, `mv_awards.sql`, `domain.sql`, `certify.sql`, the glossary), `src/semantics/genie/` (`build_space.py`, `tender_radar.geniespace.json`, `tuning.md`), `resources/genie.yml`, `eval/tune.py` and `eval/variants/genie_agent.py` (tuning), `resources/semantics_job.yml`, `resources/search.yml` and `src/jobs/search_endpoint.py` (search up and down), `src/jobs/passages.py` and `src/tender_radar/passages.py` (the index's source), `eval/search/` (the known-item queries).
- Evidence: A2b in [round 1](../spike-results.md#round-1-installed-tooling-vs-plan-2-december-2026); B8 and B12 in [round 2](../spike-results.md#round-2-items-the-first-round-left-unverified-2-december-2026); 0.7, 0.8 and 0.17b in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026); 2.5c, 2.5e, 2.5m, 2.7a and 2.7f in [Phase 2 findings](../spike-results.md#phase-2-findings-while-building-4-december-2026); 2.3b, 2.4c, 2.4d and 2.4e for the index; 3.3a and 3.3b in [Phase 3 findings](../spike-results.md#phase-3-findings-while-building-8-december-2026) for the Genie Agent.
