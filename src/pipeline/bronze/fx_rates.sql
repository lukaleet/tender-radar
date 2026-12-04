-- Bronze: ECB euro reference rates as landed (build plan 1.5, DR-46, DR-52).
-- Each daily fetch covers the last 10 days, so a rate comes in up to 10 times; gold keeps the
-- latest copy of each currency and day.
CREATE OR REFRESH STREAMING TABLE ${bronze_catalog}.fx.rates_raw (
  currency STRING COMMENT 'ISO currency code, for example PLN',
  base_currency STRING COMMENT 'The currency the rate is quoted against: EUR',
  rate_date DATE COMMENT 'ECB publication date of the rate',
  units_per_base DECIMAL(18,6) COMMENT 'Units of the currency for one euro',
  obs_status STRING COMMENT 'ECB observation status, A for normal',
  series_key STRING COMMENT 'ECB series key, for example EXR.D.PLN.EUR.SP00.A',
  source_file STRING COMMENT 'Landing file the row was read from',
  ingested_at TIMESTAMP COMMENT 'When the pipeline read the row'
)
COMMENT 'ECB euro reference rates for ten currencies as landed, with repeats from overlapping fetches (DR-46)'
AS SELECT
  CURRENCY AS currency,
  CURRENCY_DENOM AS base_currency,
  try_cast(TIME_PERIOD AS DATE) AS rate_date,
  try_cast(OBS_VALUE AS DECIMAL(18,6)) AS units_per_base,
  OBS_STATUS AS obs_status,
  KEY AS series_key,
  _metadata.file_path AS source_file,
  current_timestamp() AS ingested_at
FROM STREAM read_files(
  '/Volumes/${bronze_catalog}/fx/landing/*/ecb_exr_*.csv',
  format => 'csv',
  header => true,
  inferColumnTypes => false
);
