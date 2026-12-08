# Parts 5 and 6: the agent and its chat app

One LangGraph agent with five tools (four for retrieval, one for memory), built on the Agent Bricks default template and deployed as a Databricks App by the bundle. The same app serves the template's chat UI (part 6 in the diagram). The company profile and the user's memories go into context up front; tenders are filtered, searched, then read only where needed, and every claim cites a tender and section. Run state, sessions and long-term memory live on the Free Edition Lakebase project. [Back to the architecture](README.md)

Code-based agents on Databricks Apps, built with Agent Bricks and measured with MLflow 3, are the path Databricks recommends for new agents ([legacy offerings](https://docs.databricks.com/aws/en/agents/legacy/), [Deploy agents](https://docs.databricks.com/aws/en/agents/deploy/)). Using Agent Bricks and MLflow 3 is a project requirement, and the design follows current Databricks practice wherever Free Edition allows it.

## Where it sits

```mermaid
flowchart LR
    U(["Signed-in user"])

    subgraph P5["5 and 6 Agent app: Agent Bricks default template on Databricks Apps"]
        UI["Chat UI<br/>served by the app"]
        SRV["DurableAgentServer<br/>/api/invocations, request-user auth"]
        G["LangGraph graph<br/>agent.toml: tools, tracing, prompts"]
        T1["tenders_search_text<br/>local tool"]
        T2["memory_update<br/>local tool, needs Approve"]
    end

    subgraph LB["Lakebase project"]
        RS[("Runtime Store<br/>runs and events")]
        CP[("Checkpointer<br/>conversations")]
        MS[("Store<br/>memories per user")]
    end

    CTX["4 Context services<br/>UC functions, AI Search, Genie Agent"]
    GW["Unity AI Gateway<br/>UC model service, primary and fallback"]
    PR["MLflow Prompt Registry<br/>gold ai"]
    ML["8 MLflow experiment<br/>trace records, feedback"]

    U --> UI --> SRV --> G
    SRV --> RS
    G --> CP
    G --> MS
    T2 --> MS
    G --> T1
    G --> T2
    T1 --> CTX
    G -->|"tenders_find, tenders_get, tenders_analytics"| CTX
    G --> GW
    PR --> G
    SRV --> ML

    classDef neighbour fill:#f2f2f2,stroke:#b0b0b0,color:#707070
    class CTX,GW,PR,ML neighbour
```

## How it runs

Tools run as the app's service principal, except `tenders_analytics`, which runs as the signed-in user. Run state, conversation state and long-term memory live in Lakebase (DR-25 to DR-27).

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
    LLM-->>G: call tenders_get for 777986-2026
    G->>F: tenders_get
    F-->>G: current version 833977-2026: overview, fit, lots, list of sections and requirements
    LLM-->>G: call tenders_get for 833977-2026, sections requirements and selection_criteria
    G->>F: tenders_get
    F-->>G: one row per requirement with its SWZ page, then the notice section
    LLM-->>G: call tenders_search_text for consortium rules, tender 833977-2026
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

## Design

**Pattern: a single agent.** Databricks advises starting "with the least complex design that works" ([What is Agent Bricks?](https://docs.databricks.com/aws/en/agents/concepts/)), and Anthropic's Building effective agents makes the same case for workflows before agents. Tender Radar is one domain with five tools, which is the single-agent case. The analytics work still gets a clean context: the Genie Agent acts as a sub-agent that answers in its own context and returns only a condensed result (P6).

**Agent Bricks, deployed by the bundle.** The template's `DurableAgentServer` serves `/api/invocations`, the chat UI and request-user auth, and reads its tools, tracing and prompts from `agent.toml`. `agentbricks deploy` cannot ship it here: CLI 0.11.0 always creates a managed Runtime Store, which fails with "Scale-to-zero must be enabled for this workspace tier". Deployed by the bundle instead, with no Runtime Store variables, the same server falls back to an in-process store and runs with its tool bindings, on-behalf-of user auth and chat UI (spike B5 to B9). That store would drop runs on an app restart, so the bundle gives the app the project's Lakebase database as a `postgres` resource and sets the template's two Runtime Store variables; invocations and their events then survive a restart (0.15). The custom server template, the earlier plan, is dropped: it refuses `agent.toml` bindings and ships no chat UI. If a later CLI release supports Free Edition, `agentbricks deploy` can take over from the bundle without changes to the graph or the tools.

**Compute stack:**

| Layer | Choice | Why |
| --- | --- | --- |
| Harness | LangGraph on the Agent Bricks default template (`agentbricks init --framework langgraph`), CLI and `databricks-agentbricks` pinned to 0.11.0 | The current Databricks path; auth helpers, tool bindings and `agentbricks dev` |
| Server | The template's `DurableAgentServer`: `/api/invocations`, the chat UI, request-user auth | Verified when the bundle deploys it |
| Run state | The template's Runtime Store on the project's Lakebase: the database as the app's `postgres` resource, plus `DATABRICKS_AGENTBRICKS_RUNTIME_STORE_LAKEBASE_ENDPOINT` and `..._SCHEMA` | Verified across an app restart (0.15); the managed Runtime Store cannot be created on Free Edition |
| Runtime | A Databricks App declared in the bundle | One bundle owns every deployed object, grants included |
| Model calls | A UC model service the bundle declares (`model_services`: a `system.ai` primary and fallback, a per-user rate limit), named in `AGENT_MODEL_SERVICE_AGENT` | Verified (0.16); destinations take UC model names, which differ from service names. See [Model](#model) |
| Chat UI | The template's chat UI, served by the same app | Verified, including a signed-in browser session |
| Tracing | MLflow 3 tracing to an experiment the bundle declares, passed to the app as environment variables | Trace records verified; span upload from the app is open, from a serverless job it works |
| Prompts | System prompt in the MLflow Prompt Registry, bound with `agentbricks experimental prompts bind`; the agent loads it at the `production` alias, as the runtime does not | Versioned prompts that evaluation can compare; verified (0.16). The app needs `USE CATALOG`, and `USE SCHEMA`, `EXECUTE`, `CREATE FUNCTION` and `MANAGE` on the prompt's schema (`tender_radar_gold.ai`) |

### Tools

P5: few, consolidated, concise.

| Tool | How it is wired | Runs as | Returns |
| --- | --- | --- | --- |
| `tenders_find` | `uc_function` binding in `agent.toml` (the runtime calls the managed UC functions MCP server); a SQL table function on gold | App service principal, with `EXECUTE` only | One row per tender: ID, title, buyer, voivodeship, deadline, estimated value, lots, fit, TED link; 10 per page, and a message for the next page or for what to change |
| `tenders_get` | Same | App service principal, with `EXECUTE` only | First an overview, the fit, the lots and the list of sections; then the text of the requested sections only; with `requirements`, one row per extracted requirement with its source, the SWZ page or the notice's words, and its confidence (2.2, DR-71) |
| `tenders_search_text` | Local tool in `agent/tools/` over the AI Search query API: hybrid, with metadata filters | App service principal | Tender ID, section, page, chunk text; few results |
| `tenders_analytics` | `genie_agent` binding (the runtime calls the Genie Conversation API) | The signed-in user, through `user_api_scopes: [genie]` (verified) | Genie's answer and its SQL, as a short summary |
| `memory_update` | Local tool in `agent/tools/` over LangGraph's `AsyncPostgresStore` on Lakebase (D10) | App service principal, writing only the signed-in user's namespace | The fact stored or removed |

Why these four for retrieval: each maps to one step of the retrieval design ([part 4](4-context-services.md#how-it-runs)), none overlaps, and the shared `tenders_` prefix namespaces them. `tenders_find`, `tenders_get` and `tenders_search_text` take a `response_format` of `concise` or `detailed`; the Genie tool's interface is fixed. There is no raw-SQL tool: Databricks' tool-selection guidance says curated semantics are more accurate than an agent writing SQL against raw tables.

**What the app declares.** The bundle's app resource names the source folder (the Agent Bricks project with its `agent.toml`), the environment (`AGENT_MODEL_SERVICE_AGENT`, the MLflow experiment, the index name, the Lakebase endpoint), the resources its service principal may use (the two UC functions with `EXECUTE`, all they need, as a SQL function reads its tables with its owner's rights (2.7a), the AI Search index with `SELECT`, the model service and its destination model with `EXECUTE`, the MLflow experiment with `CAN_EDIT`, the Lakebase database with `CAN_CONNECT_AND_CREATE`) and `user_api_scopes: [genie]` (Public Preview) for the Genie binding; the prompt schema's grants come from SQL. All of these were verified in spike rounds 2 and 3 (B5 to B8, 0.15, 0.16). `forward_user_access_token` is Private Preview and is not needed.

**Agent Bricks features used:**

| Feature | Command or file | In this workspace |
| --- | --- | --- |
| Scaffold | `agentbricks init --framework langgraph` | Verified |
| Tool bindings | `agentbricks tools add uc-function` and `genie-agent`, written to `agent.toml` | Verified for both, from the bundle-deployed app |
| Local runs with the chat UI | `agentbricks dev` | Phase 4 |
| Tracing | `agentbricks tracing bind`, `tracing list`, `tracing get` | Binding written by the CLI; the bundle passes the experiment to the app |
| Prompts | `agentbricks experimental prompts bind` (MLflow Prompt Registry) | Verified: it writes `agent.toml` only; the agent loads the prompt |
| Models | `agentbricks experimental models bind`, `status`, `upgrade` (compares models on the evaluation set) | `bind` and `status` verified with the bundle's model service; the bundle sets `AGENT_MODEL_SERVICE_AGENT`. `upgrade` in Phase 4 |
| Endpoint calls and load tests | `agentbricks endpoint invoke --url` | Verified against the bundle-deployed app |
| Managed sessions and memory | `agentbricks sessions`, `agentbricks memory` | Not available: they need Agent Memory Sessions |
| Deploy | `agentbricks deploy` | Not used: fails on Free Edition; the bundle deploys |

### Context

**Up front (pre-inference):** the company profile ([company-profile.md](../company-profile.md): service lines, turnover, references, certificates), the user's memories and a short glossary of Polish procurement terms. This is the small, always-relevant context Anthropic compares to Claude Code loading CLAUDE.md first (P3). The profile stays a Unity Catalog table, `tender_radar_gold.tenders.company_profile`, because the batch scoring job also reads it. The table holds only the Profile and References sections of the file, so the expected verdict on the demo tender stays out of the agent's context ([part 3](3-document-intelligence.md#daily-fit-scoring)).

**Just in time:** the three narrowing steps of [part 4](4-context-services.md#how-it-runs), driven by the agent.

**Inside a conversation:**

- **System prompt at the "right altitude":** role, the three-step retrieval strategy, the citation rule, and a few canonical examples. Start minimal on the best available model, then add instructions only for failures seen in evaluation.
- **Sessions** hold the transcript of one conversation (a LangGraph Postgres checkpointer on Lakebase).
- **Clearing old tool results** keeps long sessions inside the budget. Anthropic calls this the lightest form of compaction. There is no built-in for it in the CLI templates, so it is implemented in the graph.
- **Citations are mandatory:** every claim names a tender ID and section or page, which `ai_extract` citations make possible.

### Sessions and memory

Agent Memory Sessions is off and cannot be switched on here, so the agent falls back on Databricks' self-managed pattern on the one Lakebase project Free Edition allows: a LangGraph Postgres checkpointer holds each conversation's history, and a LangGraph Postgres store holds long-term memory keyed by user, such as "we never bid below 200,000 PLN" or "prefers answers in Polish". The project is declared in the bundle (`postgres_projects`, Beta fields) with scale-to-zero on, which Free Edition requires. The agent's app service principal connects with a short-lived OAuth token. Phase 0 verified the checkpointer: `AsyncPostgresSaver` on the app's Postgres resource, with a token from `generate_database_credential` for each new connection and its tables in their own schema (the app's role cannot create tables in `public`); a conversation resumed after an app stop and start. Databricks lists this self-managed approach as legacy and points to agent memory and agent sessions instead ([legacy agent offerings](https://docs.databricks.com/aws/en/agents/legacy/), read 7 December 2026), so it is the fallback for a Free Edition limit, not a preference (DR-26, DR-27).

The template's long-term memory tools (`remember`, `recall`, `forget`, `list_memories`) talk only to the managed memory store, so the project writes its own over LangGraph's `AsyncPostgresStore`, one namespace per actor. Decision D10: the user's memories are loaded into the context up front with the company profile, so reading needs no tool, and one tool, `memory_update`, remembers or forgets a fact. That makes five tools, not the eight the template's set would. Decision D13: every `memory_update` call waits for the user's approval, through the template's own approval step (`HumanInTheLoopMiddleware`): the chat shows the exact call with Approve and Reject, and the pending call waits in the checkpointer. Not yet run here; 4.4 builds and tests it, with a quote check in code as the fallback (DR-39). Why this guards against prompt injection is in [plan.md](../plan.md#governance-and-security).

If Agent Memory Sessions is ever switched on, moving over means binding the managed stores with `agentbricks sessions bind` and `agentbricks memory bind` in place of the checkpointer and store; the graph and the tools stay the same.

### Model

Chosen by evaluation from the chat models the AI Gateway serves in this workspace. On 2 December 2026 these were gemma-3-12b, gpt-oss-120b, gpt-oss-20b, llama-4-maverick, meta-llama-3-1-8b-instruct, meta-llama-3-3-70b-instruct, qwen3-next-80b-a3b-instruct and qwen35-122b-a10b, with no Claude model. The agent calls them through Unity AI Gateway (`<host>/ai-gateway/mlflow/v1`), which Databricks describes as one API for frontier, open and external models with rate limits, guardrails and usage tracking, so the model can change without code changes. The model name is always set explicitly: the scaffold's default, `system.ai.claude-sonnet-5-5`, is not served here. The binding is a UC model service the bundle declares, with a `system.ai` primary, a fallback and a per-user rate limit (0.16a), bound with `agentbricks experimental models bind`. The runtime reads only `AGENT_MODEL_SERVICE_AGENT`, so the bundle sets it to the service (0.16). `models upgrade` can then compare models on the evaluation set, and changing the service's destination needs no redeploy.

### The chat app (part 6)

Users chat in the Agent Bricks chat UI, served by the same app, so there is no separate app to build, and the agent takes one of the three Free Edition app slots. The Genie tool runs on behalf of the signed-in user, so their own Unity Catalog grants decide what analytics they see. Ratings in the chat are logged as MLflow feedback on the trace ([part 8](8-quality-and-delivery.md#observability)). Free Edition stops apps after 24 hours; `apps start` brings it back in about 3 minutes without a redeploy (B11), and `deploy.yml` starts it if it is stopped.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| Profile and memories up front, tenders just in time | Pre-stuffing chunks into the prompt; a tool-only agent with no profile | [DR-03](../decisions.md#dr-03-hybrid-context) |
| One agent, four retrieval tools, no raw SQL | Multi-agent designs; a generic SQL tool | [DR-23](../decisions.md#dr-23-one-agent-four-retrieval-tools-no-raw-sql) |
| The Agent Bricks default template, LangGraph | The custom server template; Model Serving agents (kept for agents already deployed there; new agents run on Agent Runtime on Apps) | [DR-24](../decisions.md#dr-24-agent-bricks-default-template-langgraph) |
| Deployed by the bundle | `agentbricks deploy`, which fails on Free Edition | [DR-37](../decisions.md#dr-37-agentbricks-deploy-not-used), [DR-08](../decisions.md#dr-08-one-bundle-deploys-everything-the-agent-app-included) |
| Runtime Store, checkpointer and store on the project's Lakebase | The in-process store, which drops runs on a restart; the template's memory tools, which need managed memory (not available) | [DR-25](../decisions.md#dr-25-runtime-store-on-the-projects-lakebase), [DR-26](../decisions.md#dr-26-conversation-state-in-a-postgres-checkpointer-on-lakebase), [DR-27](../decisions.md#dr-27-long-term-memory-in-a-postgres-store-on-lakebase) |
| Every memory write waits for the user's Approve | A prompt rule alone; a quote check as the main control | [DR-39](../decisions.md#dr-39-memory-writes-need-the-users-approval) |
| A UC model service with a fallback | A model name hard-coded in the graph | [DR-28](../decisions.md#dr-28-model-calls-through-a-uc-model-service-with-a-fallback) |
| The system prompt in the Prompt Registry, loaded by the agent | The prompt in code | [DR-29](../decisions.md#dr-29-the-system-prompt-in-the-prompt-registry-loaded-by-the-agent) |
| Current paths only | Model Serving agents, Knowledge Assistant, Supervisor Agent | [DR-36](../decisions.md#dr-36-legacy-and-out-of-reach-paths-avoided) |

## Limits and open items

- Not available on Free Edition: `agentbricks deploy` (its managed Runtime Store needs scale-to-zero for the tier), Agent Memory Sessions, Unity Gateway service policies (guardrails such as the jailbreak check, DR-39).
- Trace span data does not upload from the app (connection refused to the workspace storage host), so the app keeps trace records only, and variant C is scored in process ([part 8](8-quality-and-delivery.md#where-variant-c-is-scored)).
- No Claude model is served; the model is chosen by evaluation from the eight `system.ai` chat models.
- Not yet checked: a service principal calling the agent endpoint, resuming an Agent Bricks run cut off mid-way, the LangGraph Postgres store for long-term memory, the approval step (4.4).
- Clearing old tool results has no built-in; it is written in the graph and watched through token counts in traces.

## Status and code

- To build: all of Phase 4 (4.1 to 4.8) in [build-plan.md](../build-plan.md#phase-4-the-just-in-time-agent-variant-c).
- Code: `agent/` (the Agent Bricks project: `agent.toml`, the graph, `agent/tools/`, the Lakebase checkpointer and store, the chat UI, tests); the app, Lakebase project, model service and experiment resources in `resources/`.
- Evidence: A3, A6 and A7 in [round 1](../spike-results.md#round-1-installed-tooling-vs-plan-2-december-2026); B5 to B11 in [round 2](../spike-results.md#round-2-items-the-first-round-left-unverified-2-december-2026); 0.9, 0.10c, 0.15, 0.16 and 0.16a in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026).
