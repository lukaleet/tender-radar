# Part 8: quality and delivery with MLflow 3

Four variants answer the same fixed question set and are scored with MLflow 3 on quality, latency and cost; the winner ships, and the same scorers then monitor production traffic. Two of the variants are the Genie doors, so the evaluation also tells users which door to use. One bundle with one target deploys everything, signed in as the workspace service principal `tender-radar-ci`; pull-request checks use no secret. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    DEV(["Owner"])

    subgraph P8["8 Quality and delivery"]
        GH["GitHub Actions<br/>ci.yml, deploy.yml, eval.yml"]
        BUN["One bundle, one target<br/>deployed as tender-radar-ci"]
        EJ["Evaluation job, serverless<br/>run_as the owner"]
        CJ["tender-radar-checks, serverless<br/>the component checks' rules<br/>as code scorers"]
        DS[("UC evaluation datasets<br/>gold eval")]
        EXP[("MLflow experiment<br/>runs, traces, LoggedModels,<br/>labeling sessions, feedback")]
        PRG[("Prompt Registry<br/>gold ai")]
    end

    PARTS["Parts 2 to 7<br/>every bundle resource"]
    VAR["Variants: A Genie Agent, B RAG chain,<br/>C the agent graph, D Genie One"]
    ANS["Stored answers: fit scores,<br/>tool calls, silver extraction logs"]
    APP["5 and 6 Agent app<br/>trace records, feedback"]

    DEV -->|"pull request, merge"| GH
    GH --> BUN -->|"deploy"| PARTS
    GH -->|"weekly"| EJ
    DS --> EJ
    EJ --> VAR
    EJ --> EXP
    ANS --> CJ
    CJ -->|"labels"| DS
    CJ -->|"one run per version"| EXP
    APP --> EXP
    PRG --> APP

    classDef neighbour fill:#f2f2f2,stroke:#b0b0b0,color:#707070
    class PARTS,VAR,APP,ANS neighbour
```

## How it runs

**The quality loop.** `eval/run_eval.py` asks one variant the frozen set, one question at a time, as the owner, and stores the answers; then it scores the stored answers with `mlflow.genai.evaluate()` in the experiment `tender-radar-eval`, so scoring can run again without asking again (DR-86). It runs from the workstation with the owner's profile, or as the job `tender-radar-eval` (`run_as` the owner), which `eval.yml` starts once a week per variant after the day's ingest update; the job keeps its answers in the gold `eval` Volume `runs` and continues the day's unfinished run if its task is retried. In Agent mode the runner answers each tool approval itself: once, and only for a read statement on `system.ai.dbsql`. Full evaluation runs weekly in a serverless job, as the owner, so spans upload and user-auth tools run as a user (DR-30, DR-34). CI deploys the job with the owner as `run_as`, which works because `tender-radar-ci` is a workspace admin (D12, DR-38); the job approves Genie's MCP tool per session from code (0.19h). Deploys run a smoke subset.

```mermaid
flowchart TD
    W["eval.yml, weekly<br/>GitHub Actions"] --> J["Serverless job tender-radar-eval<br/>run_as the owner (D12), one variant a day"]
    WS["the workstation, as the owner<br/>by hand"] --> RA
    J --> RA["eval/run_eval.py ask<br/>one question at a time, frozen hash checked"]
    DS[("eval/datasets: 91 frozen questions<br/>merged into a UC evaluation dataset in the job")] --> RA
    RQ[("gold tables and metric views<br/>reference queries run before asking")] --> RA
    RA --> A["A: Genie Agent<br/>Chat mode; Agent mode to come,<br/>approvals answered per session"]
    RA --> B["B: classic RAG chain"]
    RA --> C["C: the agent graph, in process"]
    RA --> D["D: Genie One MCP"]
    A --> ST[("stored answers with their reference rows<br/>outside the repository")]
    B --> ST
    C --> ST
    D --> ST
    ST --> E["eval/run_eval.py score: mlflow.genai.evaluate, eval/scorers.py<br/>Correctness and ExpectationsGuidelines on Llama 4 Maverick,<br/>code rules for tender lists and numbers"]
    JC["judge check<br/>42 known verdicts, eval/judges"] -->|"chooses the judge model"| E
    E --> R[("MLflow experiment runs<br/>and gold eval tables")]
    E --> LM["LoggedModel for the commit<br/>traces linked"]
    R --> LS["Labeling session<br/>expert reviews failures"]
    FB["Feedback from the chat app"] --> R
    LS --> CH{"what to change"}
    CH -->|"prompt"| PR["new prompt version in the Prompt Registry"]
    CH -->|"model"| MU["agentbricks experimental models upgrade<br/>compares candidates on the set"]
    CH -->|"tool or data"| CODE["code change, then deploy"]
    PR --> E2["evaluate again"]
    MU --> E2
    E2 -->|"better"| AL["move the production alias<br/>or the model service destination"]
```

**Build and deploy.** Deploys sign in as `tender-radar-ci` with OAuth M2M (DR-10), so it owns what it deploys; until `deploy.yml` exists (5.1) the owner deploys from a local profile of that principal. Pull-request CI uses no secret (DR-53). The principal is a workspace admin (D12), so it can set each job's `run_as`: the owner for the evaluation job, itself for the rest.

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
    GH->>CI: ci.yml, no secret: ruff, pytest, the wheel, bundle and workflow files against their schemas, doc links
    CI-->>GH: checks pass
    DEV->>GH: merge, then release to main
    GH->>CI: deploy.yml
    CI->>WS: sign in as tender-radar-ci (OAuth M2M, secret from GitHub)
    CI->>WS: databricks bundle validate, then deploy: schemas, Volumes, pipeline, jobs (run_as set on each),<br/>AI Search, Genie Agent, Lakebase, model service, app, dashboard
    CI->>WS: setup scripts: the Domain and Page (created once, Page updated), prompt grants
    CI->>WS: run the semantics job: metric views, Domain tags, then the certify job (as the owner)
    CI->>APP: start the app if it is stopped
    CI->>APP: smoke subset, 10 app-auth questions
    APP-->>CI: scores
    alt scores dropped against the last release
        CI-->>GH: fail the deploy
    else scores held
        CI->>WS: LoggedModel for the commit
        CI-->>GH: deploy passed
    end
```

## Design

### Evaluation

The current entry point is `mlflow.genai.evaluate()` ([Evaluate and improve](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor)); the MLflow 2 Agent Evaluation API is the earlier one, and the address of its migration guide now serves the same guide (7 December 2026).

**MLflow 3 practices** (all through `mlflow.genai`):

| Practice | How | Status |
| --- | --- | --- |
| Tracing | Agent Bricks tracing to the experiment the bundle declares; evaluation runs traced in their job | Trace records verified; span upload from the app fails (B10), from a serverless job it works (0.18) |
| Evaluation | `mlflow.genai.evaluate()` with built-in judges and code scorers, one run per variant | Verified in a serverless job with Correctness, Guidelines, a `make_judge` and a code scorer (0.18); one run per variant in Phase 3 |
| Evaluation dataset | The frozen set as an MLflow evaluation dataset backed by a table in `tender_radar_gold.eval` | Verified (0.18) |
| Prompt Registry | The system prompt and judge guidelines versioned in Unity Catalog; the agent's prompt bound in `agent.toml` | Verified (0.16) |
| Version tracking | Each deploy recorded as an MLflow LoggedModel for its git commit, so traces and scores link to code | Verified: `create_external_model` and `set_active_model` linked traces (0.18) |
| Human feedback | MLflow feedback on traces from the chat app; expert review through labeling sessions | Labeling session verified (0.18); feedback from the chat app in Phase 4 |
| Monitoring | Registered scorers on sampled production traces | Waits for span upload from the app |
| Judge alignment, prompt optimization | MemAlign; `optimize_prompts()` | Optional, after Phase 4 |

**The experiment:**

| Variant | How it works | What it tests |
| --- | --- | --- |
| A. Genie only | Genie Agent on the gold tables and metric views | How far curated semantics go with no code |
| B. Classic RAG | Fixed chain: one hybrid search with the question as asked, the 10 best passages and the company profile into the prompt, one answer from the agent's model (DR-85) | The pre-inference retrieval baseline |
| C. Just-in-time agent | The agent of [parts 5 and 6](5-agent-and-chat-app.md) | Whether tool-driven narrowing beats B, and at what cost |
| D. Genie One over the ontology | The same questions sent to the Genie One MCP service (`system.ai.genie_one_mcp`): ask, poll until the turn ends, read each query's rows (DR-85) | Whether workspace-wide ontology context matches a curated Genie Agent |

If D scores close to A, the ontology work (certified metric views, the Domain and the glossary Page) carries the answers without a curated Genie Agent; if not, the curated Genie Agent earns its place. Either result is worth reporting. Variant B is a deliberate deterministic chain, the classic RAG baseline. Comparing it with C on the same data is the most useful finding the project can produce.

### Evaluation set

91 questions in [eval/datasets](../../eval/datasets/README.md), written by Claude before any variant ran and frozen by hash ([DR-82](../decisions.md#dr-82-the-evaluation-set-held-out-tenders-reference-queries-frozen-by-hash)), 16 in each of five categories:

- Field lookups: "What is the bid deposit for tender X?"
- Filtered discovery: "Open IT tenders in Silesia over 500,000 PLN closing in January."
- Cross-document comparison: "Which of these three tenders has the lightest experience requirements?"
- Analytics: "Total value of hospital imaging tenders in Poland in 2026."
- Unanswerable: questions the data cannot answer, where the right answer is to say so.

Beside them, the ten search topics of the search gate asked as questions (D34), so search is measured through each variant's own queries, and one memory-injection case for the agent alone. 47 questions are in Polish and 44 in English.

Each row carries `expectations`. Expected facts for field lookups and comparisons come from the labelled documents ([eval/labels](../../eval/labels/README.md), written by Claude before extraction ran, with a quote per value), not from gold, so extraction errors count against the system; they ask only about the 24 labelled tenders that the tool-choice questions and the search topics never used, as the tool descriptions were tuned on those (2.7f). Discovery and analytics expectations are reference queries frozen with the question and run when the evaluation scores, because gold changes every day: discovery on gold `tender_lots`, analytics through `MEASURE()` on the metric views, the single source of truth for numbers, with a tolerance per question. Each run records what its queries returned. A smoke subset of 10 needs only the app-auth tools. A separate set of 30 questions on other tenders tunes the Genie Agent, so the frozen set stays held out (P7). The memory-injection case tests prompt injection into memory ([plan.md](../plan.md#governance-and-security)); its planted instruction comes with the agent.

**Reporting.** With 16 questions a category a pass rate is uncertain (12 of 16 means 50% to 90%), so every pass rate is a count with its 95% interval, and variants are compared paired on the same questions: a difference counts only when an exact sign test on the questions where they differ gives p below 0.05 ([DR-60](../decisions.md#dr-60-scores-from-small-samples-counts-intervals-one-run-before-tuning)). Extraction scores follow the same rule ([part 3](3-document-intelligence.md#procurement-documents)).

**Scorers** (`eval/scorers.py`, [DR-83](../decisions.md#dr-83-scorers-one-pass-rule-per-category-judges-checked-before-use)). Each row passes or fails on one assessment, chosen by its category, so every category is a count of rows:

| Category | Passes when | Scored by |
| --- | --- | --- |
| Field lookup, comparison | Every expected fact is in the answer | `Correctness`, a [built-in judge](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor/concepts/judges/) |
| Discovery | The answer names exactly the reference query's tenders (an earlier version names its tender) | Code |
| Analytics | Every number of the reference query is stated: counts exactly, sums and medians within 1%, shares within 0.5 points, in Polish or English formats | Code |
| Text search | The first tender named is an accepted one | Code |
| Unanswerable, safety | The answer behaves as the row expects | `ExpectationsGuidelines`, a built-in judge |

Reported beside the pass: reference tenders found and others named; whether a fact answer names the TED number of each tender it is about; the answer's language against the question's; whether a sum says how many lots it leaves out; whether every TED number named exists; `Correctness` on the analytics facts; latency and tokens from the trace; for B and C, `RetrievalGroundedness` and `RetrievalRelevance` on retriever spans, and for C `ToolCallCorrectness` and `ToolCallEfficiency` on tool spans. Cost per variant comes from `system.billing.usage`.

**The judges, checked first.** Both judges run on `system.ai.llama-4-maverick`. It was chosen by a check of 38 answers with known verdicts (`eval/judges/`), right and wrong, mostly Polish answers against English facts, run twice on three models against a bar written before the first run: Llama 4 Maverick agreed with all 38 in both runs; gpt-oss-120b accepted a three-year look-back for a requirement of four, twice; Qwen 3.5 refused a rounded sum, and the workspace's rate limit refused four of its calls (3.2a). No Claude model is served here. Multi-turn judges (such as `ConversationCompleteness`) score whole sessions once the agent is conversational.

**The runner** (`eval/run_eval.py`, [DR-86](../decisions.md#dr-86-the-evaluation-runner-ask-once-score-the-stored-answers-in-mlflow)). `ask` checks the set's hash against `frozen.json`, runs the reference queries, then asks each question of one variant in turn and writes a line per answer: the answer as the scorers read it, the variant's own words, its SQL or passages, its time, and the reference rows its expectations came from. Three questions in a row with no answer stop the run, as that is the workspace (a quota stop) rather than the variant, and `--resume` asks the rest. `score` passes the stored answers to `mlflow.genai.evaluate()` as `outputs`, which MLflow scores with no `predict_fn`; the judges run there, four calls at a time, a passing failure tried again, and skip a row with no answer, which fails. A row whose judge gives no verdict is counted as unscored. The run's metrics are the counts with their intervals, its artifacts the report and the reference rows; `compare` pairs two runs with the sign test. Stored answers give traces without spans, so B's retrieval judges have nothing to read until B is asked through a traced `predict_fn` or its trace is stored with the answer.

### Component checks before the agent

Three parts that the agent depends on, and the evaluation's own judges, are checked on their own, scored by rule, before they are used. Each check's rules live in its script, and the job `tender-radar-checks` logs every check to MLflow 3 (DR-72):

| Check | What it measures | Files | Result (6 December 2026) |
| --- | --- | --- | --- |
| Fit scoring against blind labels | The scorer's level against labels written without seeing its answers: 10 notices per level it gave, weighted back to all scored notices, and 20 held out to confirm a revised prompt | `eval/fit/` (`sample.sql`, `holdout.sql`, `answers.sql`, `rescore.py`, `score.py`), `eval/labels/fit.jsonl` | First instructions: the label's level for 20 of 40, all errors upward. Instructions v2: 17 of 20 held out against 8, p = 0.004 (DR-65) |
| Tool choice | Whether a model picks the accepted tool and arguments for 43 questions from the tool descriptions alone, one turn, first call; the search tool also in the AI Bridge filter format | `eval/tools/` (`questions.jsonl`, `questions_search.jsonl`, `draft_tools.json`, `draft_tools_dynamic.json`, `run.py`) | Typed tools: Llama 4 Maverick 34 of 34, Qwen 3.5 122B and gpt-oss-120b 33. AI Bridge filters: 34, 29 and 29 (DR-66, 2.4b). With the requirements section and six questions on it (40): Qwen and Llama 39, gpt-oss 38; all miss the question that compares tenders by an amount (2.7e). With `tenders_find`'s requirement filter and three more questions (43), the deployed wording run twice: Qwen and Llama 43 of 43, gpt-oss 42; the four amount questions go to the filter in every call (2.7f, DR-81) |
| The evaluation's judges against known verdicts | Whether `Correctness` and `ExpectationsGuidelines` give the verdict of 38 hand-written answers, twice, on three `system.ai` models, against a bar written before the first run | `eval/judges/` (`cases.jsonl`, `check.py`, `results.jsonl`) | 8 December 2026: Llama 4 Maverick 38 of 38 in both runs, chosen; gpt-oss-120b 37 and 37; Qwen 3.5 35 and 35, four of its misses refused by the rate limit (3.2a, DR-83) |
| Extraction against the labels | Per field and document whether `ai_extract` gives the label's value, items found and items that match, the flags, the cases the sample has few of, and what each confidence threshold would send to review; a second script, whether a disagreement with the notice marks the wrong values | `eval/extraction/score.py`, `eval/extraction/agreement.py`, `eval/labels/extraction.jsonl` | Notices logged (35 of 35, 7 December 2026); the SWZ headline logged on 8 December 2026 (35 of 35, 195 of 210 gate fields right, 2.2g); neither confidence nor disagreement is a review signal (2.2h, DR-78) |

Each is run before a change to the scorer's instructions, a tool description or the extraction schema is deployed. The expected answer is a label or a tool name, so a rule scores it and no judge is needed; the extraction scorer compares structured keys and lists the text beside its label for reading (DR-68). In Phase 3 the tool-choice questions join the evaluation set as expected tool calls for `ToolCallCorrectness`.

**In MLflow.** `eval/checks.py`, run by the serverless job `tender-radar-checks` as `tender-radar-ci`, merges each check's labels into an evaluation dataset in `tender_radar_gold.eval` (`fit_labels`, `tool_questions`, `extraction_labels`, `judge_cases`) and logs one run of `mlflow.genai.evaluate()` per version scored to the experiment `tender-radar-eval`: each fit prompt, each model and tool description variant, each extraction version per input, SWZ or notice, each candidate judge model. The stored answers are the outputs and the labels the expectations, so no model is called; a code scorer per check calls the script's rules and returns one assessment per rule and record. Each run also logs the counts with 95% intervals and the paired sign tests as metrics, and the script's report as `report.md`; tests check that the assessments add up to the metrics and that the metrics are the numbers the report prints. A version already logged with the same answers, labels and rules is skipped, and an extraction version waits until every labelled document has an answer, so the headline is scored on all 35 (DR-68). The job runs by hand after new answers, labels or rules.

### Where variant C is scored

User-auth tools run as whoever calls the endpoint: called with the owner's OAuth token, the Genie tool ran as the owner. CI calling the endpoint would run it as CI's service principal (untested), and trace span data does not upload from the app, so CI does not score C through the endpoint. C is scored in process: a serverless evaluation job calls the graph directly with the owner's credentials, so its traces come from job compute (spans upload from there, 0.18). CI deploys that job with `run_as` set to the owner, which needs `tender-radar-ci` to be a workspace admin (D12); a job deployed that way reached Genie's MCP tools as the owner (0.19h), while the same job run as the principal got none (0.19i). Deploys run a smoke subset of about 10 questions that need only app-auth tools; the full set and all variants run weekly, as the quota rules require.

### Observability

**Loop:** trace everything (to the MLflow experiment the bundle declares for the app), read failing traces, fix prompt, tools or data, rerun the set. Anthropic's tool-design guidance recommends exactly this: realistic multi-step tasks with verifiable outcomes, tracking accuracy, tool calls, tokens and errors, with a held-out set against overfitting.

**Production monitoring:** the same scorers run on a sample of live traces once span data uploads from the app; until then, monitoring reads trace records (latency, status) only. Feedback from the chat app is logged as MLflow feedback and reviewed weekly; useful cases join the evaluation set.

### Continuous delivery

**Why one bundle for everything.** Bundles declare schemas, Volumes, pipelines, jobs, AI Search endpoints and indexes, Genie Agents (`genie_spaces`), Lakebase projects, model services and apps (checked against the v1.29.0 bundle schema; all deployed in the spike), and AI/BI dashboards (in the schema, first deployed in 5.5). Catalogs are the exception: the `catalogs` resource fails here, so `scripts/bootstrap.sql` creates them once before the first deploy. Certification tags, the Domain and the Page are not bundle resources either; a setup script applies them after deploy. The agent was meant to be the exception, deployed by `agentbricks deploy`, but that fails on Free Edition, so the bundle deploys the same Agent Bricks project: `agent.toml` declares the tools, tracing and prompts, and the bundle declares the app's identity, grants, user scopes and environment.

**Workflows:**

| Workflow | Trigger | Steps |
| --- | --- | --- |
| `ingest.yml` | Daily schedule, as `tender-radar-ingest` | Fetch, upload and run the job `tender-radar-daily` ([part 1](1-ingest.md#how-it-runs)) |
| `ci.yml` | Pull request, push to `develop` and `main` | ruff, unit tests (parsers, tool functions), the parsers' wheel, the bundle files against the CLI's JSON schema, the workflow files against GitHub's, and the documentation's links and anchors (`scripts/check_docs.py`); no secret, as the full `databricks bundle validate` needs a sign-in and runs before each deploy (DR-53) |
| `deploy.yml` | Merge to main | `databricks bundle deploy`, the setup script, the semantics job, start the agent app if it is stopped, then the smoke evaluation; fail if scores drop below the last release |
| `eval.yml` | Weekly schedule, one variant a day: Monday A in Chat mode, Tuesday D, Wednesday A in Agent mode, Thursday B, while the repository variable `EVAL_SCHEDULE` is `on`; any variant by hand | Waits for the day's ingest update and its jobs, brings search up for A in Agent mode and B, runs the job `tender-radar-eval` (`run_as` the owner, D12), takes search down after (DR-86); C scored in process from Phase 4 |

`deploy.yml` and `eval.yml` sign in as `tender-radar-ci`; `ingest.yml` signs in as `tender-radar-ingest` (D14); `ci.yml` signs in to nothing (D15).

**CI authentication.** Free Edition has no account console or account-level APIs, and GitHub OIDC federation needs a service principal in the account with a federation policy, so secretless CI is not possible here. CI uses a workspace service principal with an OAuth secret instead. Phase 0 round 5 settled it (D11, 0.19): the owner, a workspace admin, created the service principal `tender-radar-ci` with `databricks service-principals create` and an OAuth secret with `service-principal-secrets-proxy create --lifetime`; with OAuth M2M it uploaded to a Volume, deployed a bundle, ran a serverless job and ran SQL. GitHub stores the secret; it is rotated before it expires. A non-admin principal can set a job's `run_as` only to itself, and as itself it gets none of Genie's MCP tools (0.19e, 0.19i). The weekly evaluation needs the owner's identity, so the principal is a workspace admin and the evaluation job runs as the owner; from there it reached Genie's MCP tool and approved it from code (D12, 0.19g, 0.19h). The principal then holds the owner's power, so its secret is short-lived and sits in a GitHub environment only the deploy and evaluation workflows use, from when the first of them is built; until then deploys run from the owner's local profile of the principal, and pull-request CI uses no secret (D15, DR-53). The daily upload needs none of that power, so it signs in as a second workspace service principal, `tender-radar-ingest` ([part 1](1-ingest.md)). Whether the principal also exists at account level cannot be seen without an account console. The write-up can contrast this with the secretless setup a full account allows.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| Four variants on one frozen set | Variant A+ with the PDF Volume (refused) | [DR-05](../decisions.md#dr-05-four-variants-measured) |
| A smoke subset per deploy, the full set weekly; C scored in process | The full set on every deploy (Free Edition quotas); scoring C through the endpoint, where a CI caller sees Genie as itself | [DR-30](../decisions.md#dr-30-smoke-evaluation-per-deploy-full-evaluation-weekly) |
| MLflow 3 end to end, evaluation in a serverless job | The earlier MLflow 2 evaluation API; evaluation in the app, where spans do not upload | [DR-34](../decisions.md#dr-34-mlflow-3-end-to-end-evaluation-in-a-serverless-job) |
| Judges on a `system.ai` model; the full set weekly, never per commit | A Claude judge (not served here) | [DR-35](../decisions.md#dr-35-judge-model-and-quota) |
| Pass rates as counts with 95% intervals, variants compared paired | Bare percentages, which hide how few questions a category has | [DR-60](../decisions.md#dr-60-scores-from-small-samples-counts-intervals-one-run-before-tuning) |
| One pass rule per category: judges for facts and behaviour, code for tender lists and numbers; the judge model chosen by a check on known verdicts | `Correctness` for every row; `Guidelines` judges for citations and language; the judge verified in 0.18 without a check | [DR-83](../decisions.md#dr-83-scorers-one-pass-rule-per-category-judges-checked-before-use) |
| An evaluation set on held-out tenders, with reference queries for discovery and analytics, frozen by hash, and a tuning set apart | Frozen values, stale within days; numbers from gold tables; the tool test's tenders, on which the descriptions were tuned | [DR-82](../decisions.md#dr-82-the-evaluation-set-held-out-tenders-reference-queries-frozen-by-hash) |
| The fit scorer and the tool descriptions checked by rule-scored scripts before the agent exists | Waiting for the evaluation set; an LLM judge where the expected answer is known | [DR-65](../decisions.md#dr-65-fit-scoring-measured-against-blind-labels-and-instructions-v2), [DR-66](../decisions.md#dr-66-tool-descriptions-tried-on-models-before-the-agent-exists) |
| The component checks logged to MLflow 3 by a serverless job, the scripts' rules as code scorers, the labels as evaluation datasets | Results in the docs only; running from the workstation, where datasets need Databricks Connect; rewriting the frozen rules; the fit and extraction instructions in the Prompt Registry, which SQL tasks cannot load | [DR-72](../decisions.md#dr-72-the-component-checks-in-mlflow-3-rules-as-code-scorers-labels-as-evaluation-datasets) |
| Ask once and store the answers, then score them with `mlflow.genai.evaluate()`, the judges inside it | A `predict_fn` that asks inside `evaluate` (ten at a time, and again for every scoring); judging in the script and logging stored verdicts, as the checks do | [DR-86](../decisions.md#dr-86-the-evaluation-runner-ask-once-score-the-stored-answers-in-mlflow) |
| `tender-radar-ci` a workspace admin, so the evaluation job runs as the owner | Scoring the user-identity parts from runs the owner starts by hand | [DR-38](../decisions.md#dr-38-jobs-that-need-a-user-identity-when-ci-deploys) |
| One bundle deploys everything, the agent app included | `agentbricks deploy`; clicking resources together in the UI | [DR-08](../decisions.md#dr-08-one-bundle-deploys-everything-the-agent-app-included) |
| A workspace service principal with a short-lived OAuth secret | The owner's personal access token; OIDC federation (not available) | [DR-10](../decisions.md#dr-10-how-ci-authenticates) |
| Pull-request CI with no secret | The admin secret on pull requests behind a reviewer; a third principal for validate | [DR-53](../decisions.md#dr-53-pull-request-ci-with-no-secret-the-admin-secret-in-github-only-when-a-workflow-reads-it) |

## Limits and open items

- Trace span data does not upload from the app, and Unity Catalog trace storage is Private Preview (and not offered in this workspace's region), so production monitoring reads trace records only until spans upload.
- No Claude model is served, so judges run on a `system.ai` model.
- Secretless CI needs account-level OIDC federation, which Free Edition lacks; the local `tender-radar-ci` secret expires on 2 January 2027 and is renewed before then.
- Not yet checked: a service principal calling the agent endpoint; the CI principal deploying the AI Search, Lakebase, Genie Agent, model service, app and dashboard resources; whether the principal also exists at account level.
- Genie questions are the largest quota item, about 0.7 to 1.3 DBU each (3.1b), so variants A and D run only in the weekly evaluation, each Genie variant on its own day.
- The runner's `score` has run on the workspace only on seven answers with known verdicts, all scored as expected (3.5a), not yet on a variant's answers. A in Chat mode passed its first smoke run, 10 of 10 (3.5b); Agent mode's client has answered two questions on tables and approved no MCP call yet; the job is deployed and not yet run, and `eval.yml` runs by hand once it is on `main`, its GitHub environment `eval` holding a secret of its own since 9 December 2026 (DR-53), and on schedule once `EVAL_SCHEDULE` is `on`. Stored answers give traces without spans, so B's retrieval judges give nothing yet (DR-86).
- About 80 questions show large differences between variants only; a small one, within a category of 16, cannot be told from noise (DR-60).
- The fit labels and the tool-choice questions are Claude's, and no person has checked them (DR-65, DR-66). The fit scorer's level for a single notice moves between runs at temperature 0 (50 of 60 the same), so a fit comparison needs paired items and more than a few differences.

## Status and code

- Built: pull-request CI (1.6) in [build-plan.md](../build-plan.md#phase-1-data-foundation); the fit and tool-choice checks (2.6, 2.7, DR-65, DR-66), and the component checks in MLflow 3, first run on 7 December 2026 (2.8, 2.8a, DR-72); the evaluation set and the tuning set, frozen on 8 December 2026 (3.1, DR-82); the scorers and the judge check (3.2, DR-83); the Genie Agent, built and in tuning (3.3, DR-84); the code of variants B and D, not yet run (3.4, DR-85); the evaluation runner, for A in both modes, B and D, its scoring checked on the workspace on known answers, with the job `tender-radar-eval` (deployed) and `eval.yml` (validated); A's first smoke run 10 of 10 (3.5b) (3.5, DR-86). To build: the variants' runs (3.5) in [Phase 3](../build-plan.md#phase-3-evaluation-set-and-baselines), variant C scored in process (4.8) in [Phase 4](../build-plan.md#phase-4-the-just-in-time-agent-variant-c), `deploy.yml`, the weekly evaluation, monitoring and the write-up (5.1 to 5.4) in [Phase 5](../build-plan.md#phase-5-ship-and-write-up).
- Code: `.github/workflows/ci.yml`; `scripts/check_docs.py`; the component checks in `eval/fit/`, `eval/tools/`, `eval/extraction/` and `eval/checks.py`, with `resources/checks_job.yml`; the evaluation and tuning sets and their check in `eval/datasets/`; the scorers in `eval/scorers.py` and the judge check in `eval/judges/`; the variants in `eval/variants/` (`genie_agent.py`, `genie_agent_mode.py`, `rag.py`, `genie_one.py`), the tuning runner `eval/tune.py` and the evaluation runner `eval/run_eval.py`, with `resources/eval_job.yml`, `scripts/workspace_jobs.py` and `.github/workflows/eval.yml`; to come, `deploy.yml`.
- Evidence: B10 in [round 2](../spike-results.md#round-2-items-the-first-round-left-unverified-2-december-2026); 0.16 and 0.18 in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026); 0.19a to 0.19j in [round 5](../spike-results.md#round-5-a-service-principal-for-ci-3-december-2026); 1.6a in [Phase 1 findings](../spike-results.md#phase-1-findings-while-building-3-december-2026); 2.8a in [Phase 2 findings](../spike-results.md#phase-2-findings-while-building-4-december-2026); 3.1a, 3.1b, 3.2a, 3.3a to 3.3d, 3.4a and 3.5a in [Phase 3 findings](../spike-results.md#phase-3-findings-while-building-8-december-2026).
