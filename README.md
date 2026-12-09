# Tender Radar

A GenAI assistant over public tenders from TED, the EU's tender journal, starting with Polish buyers, built end to end on Databricks Free Edition with current building blocks wherever Free Edition allows them, and a recorded fallback where it does not.

It structures tender documents at ingest, so most questions become SQL. A single Agent Bricks agent retrieves the rest just in time through four retrieval tools, plus one tool for the user's long-term memory, and the same questions can be asked of a Genie Agent or Genie One. Metric views are the single source of truth for every number. Four variants are compared with MLflow 3 to answer "classic RAG or just-in-time retrieval?" with evidence. The demo company is fictional: Radarek Software, a software house bidding on IT tenders (CPV divisions 72 and 48).

![Tender Radar reference architecture](docs/reference-architecture.png)

## Status

Planning done, and the verification spike ran in five rounds on 2 and 3 December 2026; every check passed or has a chosen fallback. Phase 1, the data foundation, is built: the daily fetch and upload, the pipeline from bronze to gold with both XML parsers, pull-request CI, and a backfill of 330,708 Polish notices from 1 January 2024; its gate, seven green daily runs in a row, is being counted. Phase 2, document intelligence and search, is under way: the metric views, the fit scoring of every open target tender, the two table functions, and a documents job that extracts requirements from the notice of every open target tender and from procurement documents into gold `tender_requirements` are running; chunks and the search index come next (see [docs/build-plan.md](docs/build-plan.md)).

## Documents

Each fact lives in one place; the documents link to each other.

- [docs/plan.md](docs/plan.md): the overview and the source of truth for decisions: goals, principles, Free Edition constraints, governance, the delivery plan and open questions.
- [docs/architecture/](docs/architecture/README.md): the reference architecture, its actors and use cases, how the parts connect and who runs what, and one document per numbered part: where it sits, how it runs, its design, why each choice was made, its limits and its status. The diagram's source is there too; `scripts/render_architecture.sh` renders the image.
- [docs/decisions.md](docs/decisions.md): why each design and implementation choice was made, what was rejected, and the evidence.
- [docs/build-plan.md](docs/build-plan.md): owner decisions, open items and the ordered work, phase by phase.
- [docs/spike-results.md](docs/spike-results.md): what was verified in the workspace, with evidence.
- [docs/company-profile.md](docs/company-profile.md): the fictional demo company.

## Stack at a glance

| Layer | What |
| --- | --- |
| Ingest | GitHub Actions fetches TED notices and ECB rates into `landing` Volumes in the bronze catalog, signed in as a workspace service principal |
| Pipeline | Lakeflow Spark Declarative Pipeline, bronze to gold, one catalog per layer, two XML parsers (eForms and the old TED schema), declared in a bundle |
| Document intelligence | `ai_parse_document` and `ai_extract` with citations and confidence, on procurement documents and on the requirement sections of every open target tender's notice, in a capped daily job; `ai_prep_search` |
| Semantics | Metric views, a Unity Catalog Domain and glossary Page, certification, Genie Ontology |
| Context services | Hybrid AI Search index, UC table functions, a curated Genie Agent |
| Agent | LangGraph agent on the Agent Bricks default template, deployed as a Databricks App by the bundle: UC function and Genie bindings in `agent.toml`, local search and memory tools, a UC model service, the template's chat UI; run state, sessions and memory on Lakebase |
| Genie doors | The Genie Agent with the same UC functions and metric views, searching document text in Agent mode; Genie One over Genie Ontology, also through its MCP server |
| Quality | MLflow 3: tracing, `mlflow.genai.evaluate()` of variants A, B, C and D, evaluation datasets, Prompt Registry, feedback, monitoring |
| Delivery | One Declarative Automation Bundle with one target, GitHub Actions |

Personal, non-commercial project. Not an official Databricks document.
