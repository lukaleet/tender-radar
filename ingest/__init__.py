"""Fetchers that GitHub Actions runs: TED notice packages and ECB euro reference rates.

Free Edition limits outbound internet, so fetching runs outside Databricks; the workflow
uploads the output to the bronze `landing` Volumes (docs/plan.md, Ingestion and pipelines).
Standard library only. Run `python -m ingest --help`.
"""

__version__ = "0.1.0"
