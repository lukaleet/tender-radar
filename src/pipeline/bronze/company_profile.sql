-- Bronze: the company profile file as uploaded (build plan 2.6, D6, DR-63).
-- The owner uploads docs/company-profile.md by hand into a folder named by the upload date,
-- profile/landing/<date>/company-profile.md, so each upload is a new file that Auto Loader
-- reads once. Gold company_profile keeps the latest.
CREATE OR REFRESH STREAMING TABLE ${bronze_catalog}.profile.profile_raw (
  text STRING COMMENT 'The whole uploaded file, Markdown',
  source_file STRING COMMENT 'Landing file the row was read from',
  file_modified_at TIMESTAMP COMMENT 'When the file was uploaded',
  ingested_at TIMESTAMP COMMENT 'When the pipeline read the file'
)
COMMENT 'Uploads of the fictional company profile (docs/company-profile.md), one row per file'
AS SELECT
  value AS text,
  _metadata.file_path AS source_file,
  _metadata.file_modification_time AS file_modified_at,
  current_timestamp() AS ingested_at
FROM STREAM read_files(
  '/Volumes/${bronze_catalog}/profile/landing/*/company-profile.md',
  format => 'text',
  wholeText => true
);
