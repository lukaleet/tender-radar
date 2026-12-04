-- Gold: what each buyer awarded, by month (build plan 1.5, DR-52).
-- "Spend" is awarded value in TED result notices (plan, Coverage): lots won (selec-w) in the
-- latest version of each result notice. A notice of several buyers counts for its lead buyer.
-- A lot's awarded value is null unless every winning tender states one (DR-50), so the sums
-- cover lots_with_value lots, not all awarded lots.
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.buyer_spend (
  buyer_key STRING COMMENT 'Buyer identity: the digits of its national registration number (NIP or REGON) when published, else its name in lower case',
  buyer_name STRING COMMENT 'Buyer name as last published that month',
  buyer_city STRING COMMENT 'City of the buyer',
  buyer_nuts STRING COMMENT 'NUTS region code of the buyer',
  month DATE COMMENT 'First day of the month the result notices were published',
  awarded_lots BIGINT COMMENT 'Lots awarded (result selec-w) in result notices published that month',
  lots_with_value BIGINT COMMENT 'Of the awarded lots, those whose awarded value is known and in a currency the ECB publishes',
  awarded_value_eur DECIMAL(24,2) COMMENT 'Sum of known awarded values in euros, each at the ECB rate of its publication date',
  awarded_value_pln DECIMAL(24,2) COMMENT 'Sum of known awarded values in Polish zloty, each at the ECB rate of its publication date'
)
COMMENT 'Awarded lots and their value per Polish buyer and month, from TED result notices. Values without VAT; null values are not counted in the sums'
AS WITH awarded AS (
  SELECT
    coalesce(
      nullif(regexp_replace(b.company_id, '[^0-9]', ''), ''),
      lower(trim(b.name))
    ) AS buyer_key,
    b.name,
    b.city,
    b.nuts,
    n.publication_date,
    l.awarded_value * fx.eur_per_unit AS value_eur,
    l.awarded_value * fx.pln_per_unit AS value_pln
  FROM current_notices AS n
  JOIN ${silver_catalog}.tenders.lots AS l ON l.publication_number = n.publication_number
  JOIN ${silver_catalog}.tenders.buyers AS b
    ON b.publication_number = n.publication_number AND b.position = 0
  LEFT JOIN ${gold_catalog}.tenders.fx_rates AS fx
    ON fx.currency = l.awarded_currency AND fx.day = n.publication_date
  WHERE n.form_type = 'result' AND l.result_code = 'selec-w'
)
SELECT
  buyer_key,
  max_by(name, publication_date) AS buyer_name,
  max_by(city, publication_date) AS buyer_city,
  max_by(nuts, publication_date) AS buyer_nuts,
  CAST(date_trunc('MONTH', publication_date) AS DATE) AS month,
  count(*) AS awarded_lots,
  count(value_eur) AS lots_with_value,
  CAST(sum(value_eur) AS DECIMAL(24,2)) AS awarded_value_eur,
  CAST(sum(value_pln) AS DECIMAL(24,2)) AS awarded_value_pln
FROM awarded
WHERE buyer_key IS NOT NULL
GROUP BY buyer_key, CAST(date_trunc('MONTH', publication_date) AS DATE);
