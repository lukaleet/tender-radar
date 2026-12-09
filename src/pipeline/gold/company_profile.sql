-- Gold: the company Tender Radar works for, from the latest uploaded profile (build plan 2.6,
-- D6, DR-63). The agent loads it up front and the fit scoring job sends it with every notice.
-- Only the sections "Profile" and "References" are kept: the rest of company-profile.md
-- explains why this fictional company was chosen and states the expected verdict on the demo
-- tender, which must not reach the agent or the scorer.
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.company_profile (
  company_name STRING COMMENT 'Name of the company, from the profile table (fictional)',
  profile_text STRING COMMENT 'The Profile and References sections of company-profile.md, Markdown: business, CPV divisions, staff, turnover, certificates, deposit and contract size limits, capacity, preferences and references',
  profile_version STRING COMMENT 'First 12 hex digits of the SHA-256 of profile_text; fit scores record the version they were made with',
  source_file STRING COMMENT 'The uploaded file this row comes from',
  uploaded_at TIMESTAMP COMMENT 'When that file was uploaded'
)
COMMENT 'The fictional demo company Radarek Software (D6): the profile the agent reads up front and fit scoring compares tenders with. One row, from the latest upload of docs/company-profile.md'
AS WITH latest AS (
  SELECT text, source_file, file_modified_at
  FROM ${bronze_catalog}.profile.profile_raw
  ORDER BY file_modified_at DESC, source_file DESC
  LIMIT 1
),
kept AS (
  SELECT
    trim(regexp_extract(text, '\\| Name \\| ([^|]+)\\|', 1)) AS company_name,
    array_join(
      filter(split(text, '\n(?=## )'), s -> s RLIKE '^## (Profile|References)'),
      '\n\n'
    ) AS profile_text,
    source_file,
    file_modified_at
  FROM latest
)
SELECT
  company_name,
  profile_text,
  left(sha2(profile_text, 256), 12) AS profile_version,
  source_file,
  file_modified_at AS uploaded_at
FROM kept;
