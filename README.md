# Tender Radar

A GenAI assistant over EU public tenders (TED), built end to end on Databricks Free Edition with current, non-legacy building blocks.

It structures tender documents at ingest, so most questions become SQL. A single Agent Bricks agent retrieves the rest just in time through four tools, and the same questions can be asked of a Genie Agent or Genie One. Metric views are the single source of truth for every number. Four variants are compared with MLflow 3 to answer "classic RAG or just-in-time retrieval?" with evidence.

![Tender Radar reference architecture](docs/reference-architecture.png)

## Status

Planning done; two rounds of the verification spike ran on 2 December 2026, and the architecture docs were updated to match. Next: the remaining Phase 0 checks (see [docs/build-plan.md](docs/build-plan.md)).

## Documents

- [docs/plan.md](docs/plan.md): the full design, with every choice justified and sourced. The source of truth; the [design doc](https://claude.ai/artifact/5Rw25fudAxRMARdvG9hVky) mirrors it (synced 3 December 2026).
- [docs/build-plan.md](docs/build-plan.md): decisions, open items and the ordered work, phase by phase.
- [docs/spike-results.md](docs/spike-results.md): what was verified in the workspace, with evidence.
- [docs/architecture-legend.md](docs/architecture-legend.md): the numbered data flow for the [reference architecture canvas](https://claude.ai/artifact/KcQNcntSrtkbnAEqGzyd5n), and what the first version got wrong.

## Stack at a glance

| Layer | What |
| --- | --- |
| Ingest | GitHub Actions fetches TED notices and ECB rates into `landing` Volumes in the bronze catalog |
| Pipeline | Lakeflow Spark Declarative Pipeline, bronze to gold, one catalog per layer, declared in a bundle |
| Document intelligence | `ai_parse_document`, `ai_extract`, `ai_classify`, `ai_prep_search` |
| Semantics | Metric views, a Unity Catalog Domain and glossary Page, Genie Ontology |
| Context services | Hybrid AI Search index, UC table functions, a curated Genie Agent |
| Agent | LangGraph agent on the Agent Bricks default template, deployed as a Databricks App by the bundle: UC function and Genie bindings in `agent.toml`, a local filtered search tool, the template's chat UI; sessions and memory on Lakebase |
| Genie doors | The Genie Agent with the same UC functions and metric views; Genie One over Genie Ontology, also through its MCP server |
| Quality | MLflow 3: tracing, `mlflow.genai.evaluate()` of variants A, B, C and D, Prompt Registry, feedback, monitoring |
| Delivery | One Declarative Automation Bundle with one target, GitHub Actions |

Personal, non-commercial project. Not an official Databricks document.
