-- Tender Radar bootstrap: run once by the workspace owner, before the first bundle deploy,
-- with `python3 scripts/bootstrap.py --profile <profile>`.
--
-- The bundle's `catalogs` resource fails on Free Edition's Default Storage ("Metastore
-- storage root URL does not exist", B1), so the three catalogs come from here; the bundle
-- creates everything inside them. The CI identity tender-radar-ci deploys the bundle and
-- owns what it creates (D11); here it gets only what it needs to create schemas. Workspace
-- admin membership (D12) gives it no data rights. The daily upload signs in as
-- tender-radar-ingest, not an admin (D14); here it gets only USE CATALOG on bronze, and the
-- bundle grants it the two landing Volumes it writes to.
--
-- ${ci_principal} and ${ingest_principal} are the application IDs of the two principals.
-- The runner looks them up and fills them in, so the IDs never land in this public repo.
-- Every statement is idempotent, so the whole file can run again.

CREATE CATALOG IF NOT EXISTS tender_radar_bronze
  COMMENT 'Tender Radar bronze: raw data as fetched, one schema per source, each with a landing Volume';

CREATE CATALOG IF NOT EXISTS tender_radar_silver
  COMMENT 'Tender Radar silver: parsed notices, AI extractions, chunks, the review queue';

CREATE CATALOG IF NOT EXISTS tender_radar_gold
  COMMENT 'Tender Radar gold: tables, metric views and functions that the agent and Genie read';

GRANT USE CATALOG, CREATE SCHEMA ON CATALOG tender_radar_bronze TO `${ci_principal}`;

GRANT USE CATALOG, CREATE SCHEMA ON CATALOG tender_radar_silver TO `${ci_principal}`;

GRANT USE CATALOG, CREATE SCHEMA ON CATALOG tender_radar_gold TO `${ci_principal}`;

GRANT USE CATALOG ON CATALOG tender_radar_bronze TO `${ingest_principal}`;
