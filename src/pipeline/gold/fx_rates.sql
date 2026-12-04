-- Gold: one exchange rate per currency and calendar day (build plan 1.5, DR-46, DR-52).
-- The ECB publishes on working days; weekends and holidays take the last published rate, so a
-- value converts with an equi-join on its date. EUR is a row of its own (rate 1).
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.fx_rates (
  currency STRING COMMENT 'ISO currency code; EUR is included with rate 1',
  day DATE COMMENT 'Calendar day the rate applies to, weekends and holidays included, up to today',
  rate_date DATE COMMENT 'ECB publication date of the rate used: the day itself or the last working day before it',
  units_per_eur DECIMAL(18,6) COMMENT 'Units of the currency for one euro (ECB euro reference rate)',
  eur_per_unit DECIMAL(24,12) COMMENT 'Euros for one unit of the currency: multiply an amount by this to get euros',
  pln_per_unit DECIMAL(24,12) COMMENT 'Polish zloty for one unit of the currency, through the euro: multiply an amount by this to get PLN'
)
COMMENT 'ECB euro reference rates for EUR and ten currencies, one row per currency and calendar day, for converting tender values to EUR and PLN (DR-46)'
AS WITH latest AS (
  SELECT currency, rate_date, units_per_base AS units_per_eur
  FROM ${bronze_catalog}.fx.rates_raw
  WHERE base_currency = 'EUR' AND rate_date IS NOT NULL AND units_per_base > 0
  QUALIFY row_number() OVER (
    PARTITION BY currency, rate_date ORDER BY ingested_at DESC, source_file DESC
  ) = 1
),
published AS (
  SELECT currency, rate_date, units_per_eur FROM latest
  UNION ALL
  SELECT DISTINCT 'EUR' AS currency, rate_date, CAST(1 AS DECIMAL(18,6)) AS units_per_eur FROM latest
),
days AS (
  SELECT explode(sequence(min(rate_date), greatest(max(rate_date), current_date()), INTERVAL 1 DAY)) AS day
  FROM published
),
grid AS (
  SELECT c.currency, d.day, p.rate_date, p.units_per_eur
  FROM days AS d
  CROSS JOIN (SELECT DISTINCT currency FROM published) AS c
  LEFT JOIN published AS p ON p.currency = c.currency AND p.rate_date = d.day
),
filled AS (
  SELECT
    currency,
    day,
    last_value(rate_date, true) OVER (
      PARTITION BY currency ORDER BY day ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS rate_date,
    last_value(units_per_eur, true) OVER (
      PARTITION BY currency ORDER BY day ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS units_per_eur
  FROM grid
)
SELECT
  f.currency,
  f.day,
  f.rate_date,
  f.units_per_eur,
  CAST(1 / f.units_per_eur AS DECIMAL(24,12)) AS eur_per_unit,
  CAST(pln.units_per_eur / f.units_per_eur AS DECIMAL(24,12)) AS pln_per_unit
FROM filled AS f
LEFT JOIN filled AS pln ON pln.currency = 'PLN' AND pln.day = f.day
WHERE f.units_per_eur IS NOT NULL;
