-- Bronze: TED notices of Polish buyers as landed (build plan 1.5, DR-45, DR-52).
-- One row per notice from the ted/<date>/notices.jsonl.gz files that GitHub Actions uploads.
-- Auto Loader reads each file once. A file overwritten later is not read again
-- (cloudFiles.allowOverwrites stays false): refetched files hold the same bytes (DR-47).
CREATE OR REFRESH STREAMING TABLE notices_raw (
  publication_number STRING COMMENT 'TED publication number, for example 835259-2026',
  landing_date DATE COMMENT 'Publication date of the landing folder the notice came in',
  ojs_issue STRING COMMENT 'Official Journal S issue, for example 234/2026',
  schema_family STRING COMMENT 'eforms, or ted_export for the old TED schema of early 2024',
  root_element STRING COMMENT 'Root element of the XML, for example ContractNotice or TED_EXPORT',
  buyer_countries ARRAY<STRING> COMMENT 'Buyer countries the fetcher found (always POL here)',
  source_member STRING COMMENT 'File of the notice inside the TED package',
  xml_bytes BIGINT COMMENT 'Size of the XML in bytes',
  xml_sha256 STRING COMMENT 'SHA-256 of the XML bytes',
  xml STRING COMMENT 'The notice XML as published, decoded as text',
  source_file STRING COMMENT 'Landing file the row was read from',
  ingested_at TIMESTAMP COMMENT 'When the pipeline read the row'
)
COMMENT 'TED notices of Polish buyers as landed: one row per notice with its raw XML (DR-45)'
AS SELECT
  publication_number,
  try_cast(publication_date AS DATE) AS landing_date,
  ojs_issue,
  schema_family,
  root_element,
  buyer_countries,
  source_member,
  xml_bytes,
  xml_sha256,
  xml,
  _metadata.file_path AS source_file,
  current_timestamp() AS ingested_at
FROM STREAM read_files(
  '/Volumes/${bronze_catalog}/ted/landing/*/notices.jsonl.gz',
  format => 'json',
  schema => 'publication_number STRING, publication_date STRING, ojs_issue STRING, schema_family STRING, root_element STRING, buyer_countries ARRAY<STRING>, source_member STRING, xml_bytes BIGINT, xml_sha256 STRING, xml STRING'
);
