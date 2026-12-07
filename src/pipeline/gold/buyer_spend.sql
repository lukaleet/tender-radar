-- Gold: what each buyer awarded, by month (build plan 1.5 and 2.5; DR-52, DR-56).
-- "Spend" is awarded value in TED result notices (plan, Coverage): lots won (selec-w) in the
-- latest version of each result notice, from awarded_lots. A notice of several buyers counts
-- for its lead buyer. The sums count lots whose value_status is ok only, and the columns
-- beside them say how many lots were left out and why (D17). Lots whose lead buyer has
-- neither a registration number nor a name (2 on 4 December 2026) have no buyer_key and are
-- not here; awarded_lots and mv_awards keep them.
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.buyer_spend (
  buyer_key STRING COMMENT 'Buyer identity: the digits of its national registration number (NIP or REGON) when published, else its name in lower case',
  buyer_name STRING COMMENT 'Buyer name as last published that month',
  buyer_city STRING COMMENT 'City of the buyer',
  buyer_nuts STRING COMMENT 'NUTS region code of the buyer',
  voivodeship STRING COMMENT 'Voivodeship (province) of the buyer, for example Śląskie',
  month DATE COMMENT 'First day of the month the result notices were published',
  awarded_lots BIGINT COMMENT 'Lots awarded (result selec-w) in result notices published that month',
  lots_with_value BIGINT COMMENT 'Of the awarded lots, those whose value_status is not no value: the awarded value is known, above 0 and in a currency the ECB publishes',
  lots_in_sums BIGINT COMMENT 'Of the lots with a value, those the sums count (value_status ok)',
  lots_left_out BIGINT COMMENT 'Lots with a value that the sums leave out: implausible, or not yet reviewed (over 1 billion PLN, or over 100 million PLN with nothing to check it against)',
  awarded_value_eur DECIMAL(24,2) COMMENT 'Sum of the awarded values the sums count, in euros at the ECB rate of each publication date',
  awarded_value_pln DECIMAL(24,2) COMMENT 'Sum of the awarded values the sums count, in Polish zloty at the ECB rate of each publication date',
  median_awarded_value_pln DECIMAL(24,2) COMMENT 'Median awarded value of the lots the sums count, in Polish zloty'
)
COMMENT 'Awarded lots and their value per Polish buyer and month, from TED result notices. Values without VAT; sums count plausible values only (value_status ok in awarded_lots), and lots_left_out says how many they leave out'
AS SELECT
  buyer_key,
  max_by(buyer_name, publication_date) AS buyer_name,
  max_by(buyer_city, publication_date) AS buyer_city,
  max_by(buyer_nuts, publication_date) AS buyer_nuts,
  max_by(voivodeship, publication_date) AS voivodeship,
  CAST(date_trunc('MONTH', publication_date) AS DATE) AS month,
  count(*) AS awarded_lots,
  count_if(value_status <> 'no value') AS lots_with_value,
  count_if(value_status = 'ok') AS lots_in_sums,
  count_if(value_status IN ('implausible', 'unreviewed')) AS lots_left_out,
  CAST(sum(awarded_value_eur) FILTER (WHERE value_status = 'ok') AS DECIMAL(24,2)) AS awarded_value_eur,
  CAST(sum(awarded_value_pln) FILTER (WHERE value_status = 'ok') AS DECIMAL(24,2)) AS awarded_value_pln,
  CAST(median(awarded_value_pln) FILTER (WHERE value_status = 'ok') AS DECIMAL(24,2)) AS median_awarded_value_pln
FROM ${gold_catalog}.tenders.awarded_lots
WHERE buyer_key IS NOT NULL
GROUP BY buyer_key, CAST(date_trunc('MONTH', publication_date) AS DATE);
