# Tender Radar: use cases and stage flows

The [reference architecture](reference-architecture.png) and its [legend](architecture-legend.md) show the components. This page shows what happens at each stage: who or what starts it, which identity it runs as, what each step reads and writes, and where the answer comes from. Design reasons are in [decisions.md](decisions.md); the diagrams follow [plan.md](plan.md) and change with it.

The diagrams are Mermaid, which GitHub renders. Names in `code` are the real table, function and tool names the build will use.

## Contents

1. [Actors and use cases](#1-actors-and-use-cases)
2. [Stage map](#2-stage-map)
3. [Stage 1: daily ingest](#stage-1-daily-ingest)
4. [Stage 2: pipeline, bronze to gold](#stage-2-pipeline-bronze-to-gold)
5. [Stage 3: document intelligence](#stage-3-document-intelligence)
6. [Stage 4: semantics, search index and fit scoring](#stage-4-semantics-search-index-and-fit-scoring)
7. [Stage 5: asking the agent](#stage-5-asking-the-agent)
8. [Stage 6: asking in Genie](#stage-6-asking-in-genie)
9. [Stage 7: quality loop](#stage-7-quality-loop)
10. [Stage 8: build and deploy](#stage-8-build-and-deploy)
11. [Who runs what](#who-runs-what)

## 1. Actors and use cases

```mermaid
flowchart LR
    BM(["Bid manager<br/>Radarek Software"])
    AN(["Analyst"])
    EX(["Expert reviewer"])
    OW(["Owner and maintainer"])
    SCH(["Schedulers<br/>GitHub Actions, Databricks jobs"])

    subgraph Doors["Three doors to the same context"]
        UC1["UC1 Find open tenders that fit us"]
        UC2["UC2 Should we bid on this tender?"]
        UC3["UC3 What exactly does the SWZ say?"]
        UC4["UC4 Market analytics: counts, values, buyers"]
        UC5["UC5 Remember my preferences"]
    end

    subgraph Ops["Operations"]
        UC6["UC6 Ingest, extract and score every day"]
        UC7["UC7 Review extractions and label answers"]
        UC8["UC8 Evaluate and release a change"]
    end

    BM --> UC1
    BM --> UC2
    BM --> UC3
    BM --> UC5
    AN --> UC4
    AN --> UC1
    EX --> UC7
    OW --> UC8
    SCH --> UC6
    SCH --> UC8
```

| Use case | Agent chat app | Genie Agent | Genie One | Stages |
| --- | --- | --- | --- | --- |
| UC1 Find open tenders that fit us | Yes: `tenders_find` with fit scores | Yes: `tenders_find` as a SQL function | Yes: from the gold tables | 1, 2, 4, 5 or 6 |
| UC2 Should we bid on this tender? | Yes: profile up front, requirements, citations, verdict | Partly: extracted requirements, no profile reasoning | Partly | 3, 4, 5 |
| UC3 What exactly does the SWZ say? | Yes: `tenders_search_text`, then `tenders_get` | Agent mode only: `search_documents` through `system.ai.dbsql` | No: extracted values with source pages | 3, 4, 5 or 6 |
| UC4 Market analytics | Yes: `tenders_analytics` asks the Genie Agent | Yes: metric views with `MEASURE()` | Yes: certified metric views | 2, 4, 6 |
| UC5 Remember my preferences | Yes: memories loaded up front, written by `memory_update` (D10) | No | No | 5 |
| UC6 Ingest, extract and score | | | | 1 to 4 |
| UC7 Review and label | Labeling sessions in MLflow; the `review` schema for low-confidence values | | | 3, 7 |
| UC8 Evaluate and release | | | | 7, 8 |

The demo case for UC2 is ZP 59/26 (TED 777986-2026): the expected answer is "bid in a consortium or with a partner's reference", because Radarek Software has 2 of the 3 references required ([company-profile.md](company-profile.md)).

## 2. Stage map

```mermaid
flowchart TD
    S1["Stage 1: daily ingest<br/>GitHub Actions: TED and ECB to bronze Volumes"]
    S2["Stage 2: pipeline<br/>bronze to silver to gold, one pipeline, three catalogs"]
    S3["Stage 3: document intelligence<br/>parse, extract with citations, chunk"]
    S4["Stage 4: semantics, index, fit scoring<br/>metric views, ontology, AI Search sync, scores"]
    S5["Stage 5: asking the agent<br/>chat app, five tools, Lakebase state"]
    S6["Stage 6: asking in Genie<br/>Genie Agent and Genie One"]
    S7["Stage 7: quality loop<br/>MLflow 3 evaluation, labeling, prompt versions"]
    S8["Stage 8: build and deploy<br/>CI, one bundle, setup script, smoke test"]

    S1 --> S2 --> S3 --> S4
    S4 --> S5
    S4 --> S6
    S5 --> S7
    S6 --> S7
    S7 -->|"a better prompt, model or tool"| S8
    S8 -->|"deploys every stage"| S2
```

## Stage 1: daily ingest

Runs once a day in GitHub Actions, because Free Edition limits outbound internet (DR-09). The fetcher is `python -m ingest` (`ingest/`). Each run covers the seven publication dates before today and skips those whose manifest is already in the Volume, so a missed run heals itself (DR-47). The backfill runs the same code on monthly packages, which are tars of the daily ones (`ted-monthly --from/--to`), and checks each month's total against search (DR-44). Both checks leave out business registration notices, which name no buyer (DR-54). The backfill ran once, on 4 December 2026, from a workstation, uploading as `tender-radar-ingest` (DR-55).

```mermaid
sequenceDiagram
    autonumber
    participant GH as GitHub Actions<br/>ingest.yml, daily, as tender-radar-ingest
    participant TED as TED search API v3<br/>and XML packages
    participant ECB as ECB Data API
    participant VOL as Bronze landing Volumes
    participant DBX as Databricks job

    GH->>VOL: databricks fs cat ted/landing/<date>/manifest.json, the seven dates before today
    VOL-->>GH: landed dates are skipped, but a failed check or a weekday with no issue is fetched again
    GH->>TED: POST /v3/notices/search, Polish buyers, each date still to fetch
    Note over GH,TED: about three requests, one a second, back off on 429 (0.12b)
    TED-->>GH: the day's Polish notices and the OJ S issue (ojs-number)
    GH->>TED: GET packages/daily/<year><issue>, one download (15 to 20 MB)
    TED-->>GH: every notice of the issue (eForms, or TED_EXPORT in early 2024)
    GH->>GH: keep buyers in Poland, check against the search list (1.2a)
    GH->>GH: write ted/<date>/notices.jsonl.gz and manifest.json (DR-45)
    GH->>ECB: GET ten currencies against the euro, last 10 days, as CSV (DR-46)
    GH->>VOL: databricks fs mkdir for the date folders (fs cp creates none, 0.19c)
    GH->>VOL: databricks fs cp to ted/landing/<date> and fx/landing/<date>, the manifest last
    GH->>DBX: run the job tender-radar-daily and wait (the pipeline now, scoring later)
    Note over GH: a failed check fails the run (exit code 3) after the upload, and the next run fetches that date again
```

## Stage 2: pipeline, bronze to gold

One serverless pipeline publishes to the three layer catalogs (B2); the job `tender-radar-daily` runs it after each upload (DR-52). XML parsing is cheap, so it covers every CPV code; AI work starts in stage 3 and only for the target divisions.

```mermaid
flowchart LR
    subgraph B["tender_radar_bronze"]
        BL[("ted.landing Volume<br/>notices.jsonl.gz per date")]
        BF[("fx.landing Volume<br/>rates CSV")]
        BR["ted.notices_raw<br/>Auto Loader streaming table"]
        BX["fx.rates_raw<br/>Auto Loader streaming table"]
    end
    subgraph S["tender_radar_silver.tenders"]
        UDF["notices_parsed (private)<br/>Python UDF: notices.parse picks<br/>the eForms or TED_EXPORT parser"]
        SN["notices, buyers, lots,<br/>selection_criteria, award_criteria,<br/>winners, cpv_codes, sections"]
        Q["quarantine<br/>refused, crashed or no date"]
    end
    subgraph G["tender_radar_gold.tenders"]
        CN["current_notices (private)<br/>latest version of each notice"]
        GO["open_tenders"]
        GS["buyer_spend"]
        GR["fx_rates<br/>one rate per currency and day"]
    end
    BL --> BR
    BF --> BX
    BR --> UDF
    UDF --> SN
    UDF -.->|"defence or MOVE form,<br/>parser crash, no date"| Q
    SN --> CN
    CN -->|"deadline ahead, no result"| GO
    CN -->|"lots won, lead buyer"| GS
    BX --> GR
    GR -->|"EUR and PLN"| GO
    GR -->|"EUR and PLN"| GS
```

## Stage 3: document intelligence

Runs in the same pipeline as streaming tables with the reset guard, so each document is paid for once (DR-17). SQL filters first: open tenders, target divisions, not yet processed, under the daily cap.

```mermaid
flowchart TD
    D0[("docs.landing Volume<br/>hand-curated SWZ files (D8)")]
    N0["silver notices<br/>free-text fields"]
    F{"open, CPV 72 or 48,<br/>not processed, under cap?"}
    D1["docs_parsed<br/>ai_parse_document 2.0<br/>elements with page boxes"]
    D2["docs_extracted<br/>ai_extract 2.1, citations, confidence,<br/>precision mode, Polish instructions"]
    D3["docs_chunks<br/>ai_prep_search, pinned<br/>chunk_to_embed, chunk_to_retrieve"]
    R["review schema<br/>low-confidence values"]
    GQ["gold requirements<br/>one value per field, source page"]
    D0 --> F
    N0 --> F
    F -->|"yes"| D1
    F -->|"no: skipped, counted in the manifest"| X(["no AI spend"])
    D1 --> D2
    D1 --> D3
    N0 -->|"notice text only"| D2
    D2 -->|"confidence below threshold"| R
    D2 --> GQ
    D3 -->|"change data feed on"| IDX[("AI Search index<br/>stage 4")]
```

`pipelines.reset.allowed = false` on these tables: a full refresh is accepted but leaves them as they are (0.5).

## Stage 4: semantics, search index and fit scoring

Jobs that run after each pipeline update. Metric views, tags, the Domain and the Page are not bundle resources, so a job SQL task and a setup script apply them (DR-19, DR-20).

```mermaid
flowchart LR
    subgraph Sem["Semantics job, SQL task"]
        M1["mv_tenders, mv_awards<br/>YAML 1.1, synonyms, formats"]
        M2["column comments on gold"]
    end
    subgraph Setup["Setup script, after deploy"]
        T1["certification tag<br/>system.certification_status"]
        T2["Domain: Public procurement<br/>governed tag first"]
        T3["Page: Tender Radar glossary"]
    end
    subgraph Idx["AI Search"]
        I1["Delta Sync HYBRID index<br/>Qwen3 embeddings"]
    end
    subgraph Fit["Fit scoring job"]
        F1["open tenders with no score"]
        F2["ai_query with the company profile<br/>and a fixed prompt"]
        F3["MERGE into gold fit_scores"]
    end
    GOLD[("gold tables")] --> M1
    GOLD --> M2
    M1 --> T1
    T1 --> ONT[("Genie Ontology")]
    T2 --> ONT
    T3 --> ONT
    CH[("docs_chunks")] -->|"triggered sync"| I1
    PROF[("company_profile")] --> F2
    F1 --> F2 --> F3
```

## Stage 5: asking the agent

The agent is the Agent Bricks default template deployed by the bundle as a Databricks App. Tools run as the app's service principal, except `tenders_analytics`, which runs as the signed-in user. Run state, conversation state and long-term memory live in Lakebase (DR-25 to DR-27).

```mermaid
sequenceDiagram
    autonumber
    actor U as Bid manager
    participant APP as Agent app<br/>chat UI and DurableAgentServer
    participant RS as Runtime Store<br/>Lakebase agent_runtime
    participant G as LangGraph graph
    participant ST as Checkpointer and memory store<br/>Lakebase
    participant LLM as Model service<br/>Unity AI Gateway
    participant F as tenders_find and tenders_get<br/>UC functions, app identity
    participant S as tenders_search_text<br/>AI Search query API, app identity
    participant GA as tenders_analytics<br/>Genie Agent, as the user

    U->>APP: "Should we bid on 777986-2026?" (signed in, session ID)
    APP->>RS: record the invocation
    APP->>G: run the graph for this session and user
    G->>ST: load the conversation checkpoint and the user's memories
    Note over G: context up front: system prompt from the Prompt Registry,<br/>company profile, memories, glossary
    G->>LLM: question with the context and five tool definitions
    LLM-->>G: call tenders_get for 777986-2026, requirements section
    G->>F: tenders_get
    F-->>G: deposit, references, criteria, each with its page
    LLM-->>G: call tenders_search_text for consortium rules, tender 777986-2026
    G->>S: hybrid query with filters
    S-->>G: two chunks with section and page
    opt market question, such as "how often does this buyer tender for EZD?"
        G->>GA: natural-language question, as the user
        GA-->>G: summary and the MEASURE() SQL it ran
    end
    G->>LLM: tool results, old results cleared
    LLM-->>G: verdict: 2 of 3 references, consortium allowed, suggest a partner, citations
    opt the user states a lasting preference, such as "we never bid below 200,000 PLN"
        LLM-->>G: call memory_update
        G->>ST: pause: save the pending call in the checkpoint
        APP-->>U: Approval required: the exact text, Approve or Reject
        U->>APP: Approve (same signed-in user, same session)
        APP->>G: resume the graph
        G->>ST: store the fact in this user's namespace (Reject: nothing stored)
    end
    G->>ST: save the checkpoint
    APP->>RS: append events
    APP-->>U: streamed answer with tender ID and page citations
    APP-)APP: MLflow trace record to the bundle's experiment
```

## Stage 6: asking in Genie

The same gold tables, functions and metric views, without the app. Chat mode answers from tables; Agent mode can also search document text through an MCP connection, after the user approves it once per conversation (DR-32).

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
    GA->>WH: SQL over mv_tenders with MEASURE(), tenders_find, gold requirements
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

## Stage 7: quality loop

Full evaluation runs weekly in a serverless job, as the owner, so spans upload and user-auth tools run as a user (DR-30, DR-34). CI deploys the job with the owner as `run_as`, which works because `tender-radar-ci` is a workspace admin (D12, DR-38); the job approves Genie's MCP tool per session from code (0.19h). Deploys run a smoke subset (stage 8).

```mermaid
flowchart TD
    W["eval.yml, weekly<br/>GitHub Actions"] --> J["Serverless evaluation job<br/>run_as the owner (D12)"]
    DS[("UC evaluation dataset<br/>about 80 frozen questions")] --> J
    J --> A["A: Genie Agent<br/>Chat mode and Agent mode,<br/>approvals answered per session"]
    J --> B["B: classic RAG chain"]
    J --> C["C: the agent graph, in process"]
    J --> D["D: Genie One MCP"]
    A --> E["mlflow.genai.evaluate<br/>Correctness, Guidelines, citation check,<br/>make_judge on a system.ai model"]
    B --> E
    C --> E
    D --> E
    E --> R[("MLflow experiment runs<br/>and gold eval tables")]
    E --> LM["LoggedModel for the commit<br/>traces linked"]
    R --> LS["Labeling session<br/>expert reviews failures"]
    FB["Feedback from the chat app"] --> R
    LS --> CH{"what to change"}
    CH -->|"prompt"| PR["new prompt version in the Prompt Registry"]
    CH -->|"model"| MU["agentbricks experimental models upgrade<br/>compares candidates on the set"]
    CH -->|"tool or data"| CODE["code change, stage 8"]
    PR --> E2["evaluate again"]
    MU --> E2
    E2 -->|"better"| AL["move the production alias<br/>or the model service destination"]
```

## Stage 8: build and deploy

One bundle, one target (DR-06, DR-08). Deploys sign in as the workspace service principal `tender-radar-ci` with OAuth M2M (DR-10), so it owns what it deploys; until `deploy.yml` exists (5.1) the owner deploys from a local profile of that principal. Pull-request CI uses no secret (DR-53). It is a workspace admin (D12), so it can set each job's `run_as`: the owner for the evaluation job, itself for the rest.

```mermaid
sequenceDiagram
    autonumber
    actor DEV as Owner
    participant GH as GitHub
    participant CI as ci.yml and deploy.yml
    participant WS as Databricks workspace
    participant APP as Agent app

    opt once, before the first deploy
        DEV->>WS: scripts/bootstrap.sql as the owner: the three catalogs,<br/>USE CATALOG and CREATE SCHEMA for tender-radar-ci
    end
    DEV->>GH: pull request from a feature branch into develop
    GH->>CI: ci.yml, no secret: ruff, pytest, the wheel, bundle and workflow files against their schemas
    CI-->>GH: checks pass
    DEV->>GH: merge, then release to main
    GH->>CI: deploy.yml
    CI->>WS: sign in as tender-radar-ci (OAuth M2M, secret from GitHub)
    CI->>WS: databricks bundle validate, then deploy: schemas, Volumes, pipeline, jobs (run_as set on each),<br/>AI Search, Genie Agent, Lakebase, model service, app
    CI->>WS: setup script: certification tags, Domain, Page, prompt grants
    CI->>APP: start the app if it is stopped
    CI->>APP: smoke subset, about 10 app-auth questions
    APP-->>CI: scores
    alt scores dropped against the last release
        CI-->>GH: fail the deploy
    else scores held
        CI->>WS: LoggedModel for the commit
        CI-->>GH: deploy passed
    end
```

## Who runs what

| Stage | Started by | Runs as | Writes |
| --- | --- | --- | --- |
| 1 Ingest | GitHub Actions schedule | `tender-radar-ingest`, not an admin (D14) | The `ted` and `fx` landing Volumes: notices, rates, manifests |
| 2 Pipeline | Ingest workflow, as `tender-radar-ingest` (`CAN_MANAGE_RUN` on the job, from 1.5) | `tender-radar-ci`, which deployed the pipeline | Bronze tables, silver tables, gold materialized views |
| 3 Documents | Same pipeline | `tender-radar-ci` | Silver AI tables, `review`, gold requirements |
| 4 Semantics and scoring | Jobs after the pipeline; setup script after deploy | `tender-radar-ci` | Metric views, tags, Domain, Page, index sync, `fit_scores` |
| 5 Agent | A signed-in user | App service principal for four tools; the user for `tenders_analytics` | Lakebase run state, checkpoints, memories; MLflow trace records |
| 6 Genie | A user in Genie | The user | Genie conversations only |
| 7 Quality | Weekly workflow | The owner (`run_as`, D12), in a serverless job | MLflow runs, traces, LoggedModels, labeling sessions, gold eval tables |
| 8 Deploy | Merge and release | `tender-radar-ci` | Every bundle resource |
