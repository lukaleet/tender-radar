# Tender Radar

A GenAI assistant over EU public tenders (TED), built end to end on Databricks Free Edition with current, non-legacy building blocks.

It structures tender documents at ingest, so most questions become SQL. A single code-first agent retrieves the rest just in time through four tools. Metric views are the single source of truth for every number. Five variants are compared with MLflow 3 to answer "classic RAG or just-in-time retrieval?" with evidence.

## Status

Planning done; build not started. Next: Phase 0, the verification spike (see the delivery plan).

## Documents

- [docs/plan.md](docs/plan.md): the full design, with every choice justified and sourced. Exported 2 December 2026; the living version is the [design doc](https://claude.ai/artifact/5Rw25fudAxRMARdvG9hVky).
- [docs/architecture-legend.md](docs/architecture-legend.md): the numbered data flow for the [reference architecture canvas](https://claude.ai/artifact/KcQNcntSrtkbnAEqGzyd5n).

## Stack at a glance

| Layer | What |
| --- | --- |
| Ingest | GitHub Actions fetches TED notices into a Unity Catalog Volume |
| Pipeline | Lakeflow Spark Declarative Pipeline, bronze to gold, declared in a bundle |
| Document intelligence | `ai_parse_document`, `ai_extract`, `ai_classify`, `ai_prep_search` |
| Semantics | Metric views, a Unity Catalog Domain and glossary Page, Genie Ontology |
| Context services | Hybrid AI Search index, UC functions, Genie Agent, all through managed MCP servers |
| Agent | LangGraph agent from the Agent Bricks CLI on Agent Runtime; sessions and memory on Lakebase |
| Quality | MLflow 3 evaluation of variants A, A+, B, C and D; same judges on production traces |
| Delivery | Declarative Automation Bundles, `agentbricks deploy`, GitHub Actions |

Personal, non-commercial project. Not an official Databricks document.
