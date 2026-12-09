# Part 7: conversations in Genie, and dashboards

The same tender questions work without the app. The Genie Agent answers in Databricks from the same table functions, metric views and extracted tables the agent uses, and in Agent mode it also searches document text; Genie One answers across the workspace from Genie Ontology, also from Claude, ChatGPT or any MCP client through its MCP server; AI/BI dashboards read the metric views. Every door reads the same governed definitions, so no LLM adds numbers up and the answers agree. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    U(["User in Databricks,<br/>or in Claude or ChatGPT"])

    subgraph P7["7 Genie doors and dashboards"]
        GAC["Genie Agent, Chat mode<br/>SQL over tables and functions"]
        GAA["Genie Agent, Agent mode<br/>plans steps, calls MCP tools"]
        DBSQL["system.ai.dbsql MCP<br/>one approval per conversation"]
        SD["genie.search_documents<br/>table function over vector_search()"]
        G1["Genie One<br/>and its MCP server"]
        ONT[("Genie Ontology<br/>certified metric views,<br/>Domain, glossary Page")]
        DB["AI/BI dashboards"]
    end

    CTX["4 Context services<br/>metric views, tenders_find, tenders_get,<br/>tender_requirements, AI Search index"]
    EV["8 Evaluation<br/>variants A and D"]

    U --> GAC
    U --> GAA
    U --> G1
    U --> DB
    GAC --> CTX
    GAA --> CTX
    GAA --> DBSQL --> SD --> CTX
    G1 --> ONT --> CTX
    DB --> CTX
    GAC -.-> EV
    G1 -.-> EV

    classDef neighbour fill:#f2f2f2,stroke:#b0b0b0,color:#707070
    class CTX,EV neighbour
```

## How it runs

Everything runs as the user, with the user's own grants. Chat mode answers from tables; Agent mode can also search document text through an MCP connection, after the user approves it once per conversation (DR-32).

```mermaid
sequenceDiagram
    autonumber
    actor U as User in Genie
    participant GA as Genie Agent
    participant WH as SQL warehouse<br/>as the user
    participant MCP as system.ai.dbsql MCP<br/>as the user
    participant SD as genie.search_documents<br/>over vector_search
    participant G1 as Genie One

    rect rgb(240, 244, 248)
    Note over U,WH: Chat mode
    U->>GA: "Which IT tenders close next week, and what deposit do they need?"
    GA->>WH: SQL over mv_tenders with MEASURE(), tenders_find, tender_requirements
    WH-->>GA: rows
    GA-->>U: answer with the SQL and the source page of each value
    end

    rect rgb(244, 248, 240)
    Note over U,SD: Agent mode
    U->>GA: "Quote what the SWZ of 777986-2026 says about the deposit"
    GA->>GA: plan the steps
    GA->>MCP: execute_sql: SELECT * FROM genie.search_documents(q, filters)
    MCP-->>U: approval request for the tool
    U->>MCP: accept, for this conversation
    MCP->>SD: run with the user's permissions
    SD-->>GA: chunk text, tender ID, chunk ID
    GA-->>U: quoted passage with tender ID and chunk ID
    end

    rect rgb(248, 244, 240)
    Note over U,G1: Genie One, in the UI or through its MCP server from Claude or ChatGPT
    U->>G1: "What is the total estimated value of open software tenders?"
    G1->>G1: Genie Ontology: certified mv_tenders, the Domain, the glossary Page
    G1->>WH: MEASURE() query
    G1-->>U: answer, noting from the Page that estimated value is not spend
    end
```

## Design

### Conversations in Genie

Users can ask the same tender questions in Genie, and both Genie doors read the context layer the agent uses:

- **Genie Agent** (built in [part 4](4-context-services.md#the-genie-agent)). It lists `tenders_find` and `tenders_get` as SQL functions (`instructions.sql_functions` in the `.geniespace.json`), next to the metric views and the tables of extracted requirements with their citations. Genie chooses a function from its comment: in the spike it answered "IT services tenders in Poland" by calling a UC table function on its own (B12); a scalar function was ignored. It cannot read the PDFs (B4), but extract-first already puts their content in tables. Text search depends on the mode. In Chat mode Genie answers from the extracted tables, which carry the source page of each value (D9): a UC table function over the `vector_search()` SQL function gets 403 on the index inside Genie's own SQL (0.17). In Agent mode the Genie Agent also searches document text (D9b): the Databricks-provided `system.ai.dbsql` MCP is listed in `data_sources.mcp_connections`, and its guidance tells Genie to call one governed table function, `tender_radar_gold.genie.search_documents`, which wraps `vector_search()` with filters. `vector_search()` takes no filters in its Public Preview and returns at most 100 passages, so the function applies them after the search and adds the TED numbers asked for to the query text, which ranks those tenders' passages first; without tender IDs it returns the best passage of each tender, as the agent's search tool does (D33, 2.4f). An earlier TED number leads to the current version. The function's columns come from the index, so the job `tender-radar-search-up` creates it after the index; while search is down a call fails with `UC_DEPENDENCY_DOES_NOT_EXIST`, and the function's comment tells Genie to say that search is off (2.4g). Through the MCP the SQL runs with the user's own permissions, so the 403 does not occur; Genie asks the user to approve the tool once per conversation (0.17e). MCP tools never run in Chat mode or for service principals. Registering the managed AI Search MCP as an MCP service also worked (0.17f), but it stores a token, has no filters and is documented as unsupported, so it stays an alternative on file.
- **Genie One.** Answers across the workspace from Genie Ontology; in the spike it answered the same question from the silver table with a link to its source (B13). Certified metric views, the Domain and the glossary Page make it more reliable, and Claude or ChatGPT reach it through the Genie One MCP server.

The agent remains the door for answers that need the company profile, cited document text and several steps. The evaluation scores the Genie Agent (A) and Genie One (D) on the same questions, so the write-up can say which door suits which kind of question.

**Genie One: a variant and an outside door, not the agent's analytics tool.** The Genie One MCP server (`system.ai.genie_one_mcp`, a Unity Gateway MCP service, GA; the Beta endpoint `/api/2.0/mcp/genie` ended on 30 November 2026; its `tools/list` answered the owner's profile on 9 December 2026, 3.4a) answers natural-language questions across the whole workspace through Chat in Genie One, grounded in Genie Ontology ([Genie One MCP server](https://docs.databricks.com/aws/en/agents/mcp-tools/genie-mcp)). The agent keeps the curated Genie Agent as `tenders_analytics`: its scope is one domain, Genie Workbench tunes it, and its answers are easy to evaluate. Genie One is used twice instead: as evaluation variant D, and as the way to ask Tender Radar from Claude or ChatGPT through Databricks' Genie plugins, which use default OAuth apps. It is billed as Chat in Genie One, so it runs in the weekly evaluation and in demos, not on every request.

**Genie Agent volumes:** refused in this workspace. Attaching the tender PDF Volume to a Genie Agent fails with `REQUIRED_MODEL_NOT_AVAILABLE`, and an agent created anyway answers from its tables only. Variant A+ (Genie with documents) is dropped.

### Genie Ontology

Genie Ontology (GA since 11 November 2026, available in this workspace) is the context layer that Genie One and Genie Code search. It combines modeled knowledge, curated in Unity Catalog semantics (metric views, domains, Pages, certification), with learned knowledge that Genie extracts from metric views, dashboards, queries and Genie Agents, and it ranks modeled knowledge higher ([Genie Ontology](https://docs.databricks.com/aws/en/genie/genie-ontology/)). It starts empty and fills as assets appear. Three small additions turn Tender Radar's definitions into modeled knowledge:

1. Certify `mv_tenders`, `mv_awards` and the gold tables they read (`tender_lots`, `awarded_lots`).
2. A Unity Catalog Domain for public procurement on the governed tag `public_procurement`, holding the metric views and the public gold tables (`tender_lots`, `open_tenders`, `awarded_lots`, `buyer_spend`, `fx_rates`), which join by carrying the tag, and the view `tender_requirements`, which the documents job tags after replacing it and which is not certified (DR-71); whether the Genie Agent can join is untested. The API gives a Domain no display name, only a subtitle and a description.
3. A published Page "Tender Radar glossary" (`src/semantics/glossary.md`) that defines coverage and the EU thresholds, tender, notice and lot, open tender, CPV code and division, voivodeship and buyer group, a buyer as one organisation (DR-76), procedure type, award criteria and framework agreements, says that estimated value is not spend and why sums leave out implausible values and tenders led from abroad ([part 2](2-lakehouse.md#coverage-and-value-status), DR-80), and names the metric views; the fit score joins it with 2.6.

All three worked in Phase 0 (0.8), and were built in 2.5 as follows. None is a bundle resource:

- `scripts/setup_semantics.py`, run once as `tender-radar-ci`, creates the governed tag, the Domain and the Page; run again, it updates the Page from the file (2.5d).
- The job `tender-radar-semantics` tags the assets on every run (`domain.sql`, `certify.sql`), because `CREATE OR REPLACE VIEW` drops a view's tags (2.5e). `domain.sql` runs as `tender-radar-ci`, which may assign the tag it created. Certifying needs the ASSIGN permission on `system.certification_status` besides rights on the object, and the principal lacks it even on views it owns, so the semantics job starts `tender-radar-certify`, which runs `certify.sql` as the owner (DR-20, as in DR-38). A pipeline update keeps the tags on the gold tables.

In the spike, Genie One answered with no table named: it found the certified metric view and cited the Page.

Snippets follow Unity Catalog permissions and cannot be edited directly, so a wrong snippet is fixed in its source asset or overridden by a modeled definition. Unity Catalog Metrics as a separate product is not relied on; plain metric views carry the numbers.

### Dashboards

One AI/BI dashboard (step 5.5, D19) shows spend of plausible awarded values with the number of lots left out, the open tenders and their fit, from `mv_tenders` and `mv_awards`, every number through `MEASURE()`, so its numbers match Genie's and the agent's. The bundle declares it with the `dashboards` resource from a `.lvdash.json` file in `src/semantics/`, on the project's SQL warehouse.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| Three doors to the same context | The agent app as the only door | [DR-04](../decisions.md#dr-04-three-doors-to-the-same-context) |
| Chat mode from tables with source pages; Agent mode searches through the `system.ai.dbsql` MCP and one governed function | A keyword-search function; the managed AI Search MCP registered in Unity Gateway | [DR-32](../decisions.md#dr-32-document-questions-in-genie-tables-in-chat-mode-mcp-search-in-agent-mode) |
| Genie One through the ontology; no documents in Genie | A Volume on the Genie Agent (refused) | [DR-33](../decisions.md#dr-33-genie-one-through-the-ontology-no-documents-in-genie) |
| Certification, a Domain and a Page, applied by a script | Comments and synonyms only | [DR-20](../decisions.md#dr-20-certification-a-domain-and-a-page-by-script) |
| Every number from a metric view, whichever door asks | An LLM adding numbers up | [DR-19](../decisions.md#dr-19-metric-views-are-the-single-source-of-truth-for-numbers) |
| One AI/BI dashboard over the metric views, declared in the bundle | Taking dashboards out of the diagram; a dashboard built by hand in the UI (the fallback) | [DR-58](../decisions.md#dr-58-one-aibi-dashboard-over-the-metric-views-from-the-bundle) |

## Limits and open items

- Not available: a Volume on a Genie Agent (`REQUIRED_MODEL_NOT_AVAILABLE`); `vector_search()` inside Genie's own SQL (403 in Chat and Agent mode); Genie Search and other account-admin sources for Genie Ontology.
- MCP tools in Genie run only in Agent mode, never for service principals, and need one approval per conversation; the weekly evaluation answers it from code as the owner ([part 8](8-quality-and-delivery.md#where-variant-c-is-scored)).
- The Genie API's Agent mode (`POST /api/2.0/genie/agents/{space_id}/responses`) returns a server-sent event stream the CLI cannot parse.
- Genie One is billed as Chat in Genie One, and Genie questions were the largest quota item on 2 December 2026 (9.2 DBU).
- Not yet checked: a Genie Agent joining a Domain; Genie One on the built views and Page (with 3.5).
- Certifying needs ASSIGN on `system.certification_status`, which the principal lacks and the owner cannot grant here, so certification runs as the owner (2.5d).
- Not yet checked: the bundle's `dashboards` resource in this workspace (5.5); fallback, build the dashboard in the UI and keep its exported JSON in the repo.

## Status and code

- Built in 2.5 (4 December 2026): the Domain, the glossary Page, the Domain tags and certification. Built on 8 December 2026: `search_documents` (2.7), created by `tender-radar-search-up` and called by the owner (2.4f, 2.4g); the Genie Agent with its Agent mode guidance to call it, tuned in Chat mode on the tuning set (3.3, D40, [part 4](4-context-services.md#the-genie-agent)), Agent mode's search not yet asked through it. To build: variants A and D (3.4, 3.5) in [build-plan.md](../build-plan.md#phase-3-evaluation-set-and-baselines); the dashboard (5.5) in [Phase 5](../build-plan.md#phase-5-ship-and-write-up); `deploy.yml` runs the semantics job after each deploy ([part 8](8-quality-and-delivery.md#continuous-delivery)).
- Code: `src/sql/genie/search_documents.sql` (applied by `tender-radar-search-up`, `resources/search.yml`), `src/semantics/` (`glossary.md`, `domain.sql`, `certify.sql`, later the dashboard's `.lvdash.json`), `src/semantics/genie/` (the Genie Agent's builder, its `.geniespace.json` and the tuning log), `scripts/setup_semantics.py`, `resources/semantics_job.yml` (both jobs), `resources/genie.yml` (the Genie Agent); the dashboard as a bundle resource in `resources/` (5.5).
- Evidence: B4, B12 and B13 in [round 2](../spike-results.md#round-2-items-the-first-round-left-unverified-2-december-2026); 0.8 and 0.17 in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026); 0.17c to 0.17g in [round 4](../spike-results.md#round-4-text-search-in-the-genie-agent-through-mcp-3-december-2026); 2.5d and 2.5e in [Phase 2 findings](../spike-results.md#phase-2-findings-while-building-4-december-2026); 2.4f and 2.4g in [Phase 2 findings](../spike-results.md#phase-2-findings-while-building-4-december-2026) for `search_documents`; 3.3a and 3.3b in [Phase 3 findings](../spike-results.md#phase-3-findings-while-building-8-december-2026) for the Genie Agent.
