-- Gold: every lot won in a Polish TED result notice, with its value status (build plan 2.5,
-- D17, DR-56). The latest version of each result notice, lots with a winner (selec-w), one
-- row per lot. Silver keeps every awarded value as published; this table says whether a
-- sum may include it:
--   ok           no rule fires and the value is at most 1 billion PLN (100 million PLN when
--                no rule can check it), or a review found it plausible
--   implausible  a rule fires, or a review found it implausible. The rules, in the same
--                currency where two values are compared:
--                - more than 1.25 times the notice's total; the margin lets through a value
--                  one figure states with VAT
--                - more than 10 times the lot's estimate
--                - more than 10 times the lot's lowest tender
--                (a total or lowest tender of 0 or below is a placeholder and ignored)
--                - several winning tenders and more than 1.5 times the lot's estimate: a
--                  framework whose value adds up every supplier's offer for the whole scope
--                - a framework with several winning tenders and no estimate to compare: in
--                  the review of 7 December 2026 all 15 such lots over 100 million PLN added
--                  up or repeated the suppliers' offers (DR-56)
--   unreviewed   over 1 billion PLN with no rule firing and no verdict yet, or over 100
--                million PLN with nothing a rule could compare it with (no notice total or
--                estimate in its currency, no lowest tender), or a verdict of unsure; held
--                out of sums until a person decides
--   no value     the awarded value is not known, is 0 or below (a placeholder, mostly -1), or
--                its currency has no ECB rate
-- The rules were set on 4 December 2026 after a check of what they flagged (DR-56).
-- A review in tender_radar/data/awarded_value_reviews.csv takes precedence over the rules; a
-- review whose lot_id is * covers every lot of the notice (the loader allows no other row for
-- that notice, so a lot gets one verdict at most).
-- mv_awards and buyer_spend read this table.
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.awarded_lots (
  publication_number STRING COMMENT 'TED publication number of the result notice',
  lot_id STRING COMMENT 'Lot identifier within the notice',
  ted_url STRING COMMENT 'The result notice on TED, the link to give with every answer',
  notice_title STRING COMMENT 'Title of the procedure',
  lot_title STRING COMMENT 'Title of the lot',
  buyer_key STRING COMMENT 'Buyer identity: the digits of its national registration number (NIP or REGON) when published, else its name in lower case',
  buyer_name STRING COMMENT 'Lead buyer',
  buyer_city STRING COMMENT 'City of the lead buyer',
  buyer_nuts STRING COMMENT 'NUTS region code of the lead buyer',
  voivodeship STRING COMMENT 'Voivodeship (province) of the lead buyer, for example Śląskie; null when the NUTS code names none or the buyer is abroad',
  voivodeship_en STRING COMMENT 'The voivodeship in English, for example Silesian',
  buyer_legal_type STRING COMMENT 'eForms buyer legal type code',
  buyer_type STRING COMMENT 'The buyer legal type in words, for example Local authority',
  buyer_group STRING COMMENT 'Coarse buyer group, for example Central government or Local authority',
  procedure_type STRING COMMENT 'eForms procedure type code, for example open or neg-wo-call',
  contract_nature STRING COMMENT 'services, supplies or works',
  main_cpv STRING COMMENT 'Main CPV code of the lot',
  cpv_division STRING COMMENT 'First two digits of the main CPV code, for example 72 for IT services',
  cpv_division_name STRING COMMENT 'Name of the CPV division',
  publication_date DATE COMMENT 'Date the result notice was published on TED: the award date this data uses',
  contract_date DATE COMMENT 'Earliest date a contract for the lot was signed, when published',
  framework BOOLEAN COMMENT 'True when the lot is a framework agreement',
  eu_funded BOOLEAN COMMENT 'True when EU funds finance the lot',
  bids_received INT COMMENT 'Number of tenders received for the lot, when published',
  single_bid BOOLEAN COMMENT 'True when the lot received exactly one tender; null when the count is not published',
  winner_count BIGINT COMMENT 'Number of winning tenders a signed contract names: several for a framework with several suppliers, one for a consortium that bid together (old-schema notices count each company)',
  sme_winner BOOLEAN COMMENT 'True when at least one winner is a small or medium-sized enterprise; null when no winner states its size',
  awarded_value DECIMAL(20,2) COMMENT 'Awarded value of the lot without VAT, in its own currency, as published: the sum of the winning tenders, null unless every one states a value in one currency',
  awarded_currency STRING COMMENT 'Currency of the awarded value',
  awarded_value_eur DECIMAL(24,2) COMMENT 'Awarded value in euros at the ECB rate of the publication date, whatever its value status',
  awarded_value_pln DECIMAL(24,2) COMMENT 'Awarded value in Polish zloty at the ECB rate of the publication date, whatever its value status',
  estimated_value DECIMAL(20,2) COMMENT 'Estimated value of the lot as published in the result notice, in estimated_currency',
  estimated_currency STRING COMMENT 'Currency of the estimated value',
  lowest_tender_value DECIMAL(20,2) COMMENT 'Lowest tender received for the lot, when published',
  value_status STRING COMMENT 'Whether sums may include the awarded value: ok (they do), implausible (a rule fired or a review rejected it), unreviewed (over 1 billion PLN, or over 100 million PLN with nothing to check it against, waiting for a verdict) or no value (none published, 0 or below, or no ECB rate). Sums of awarded value count ok lots only',
  value_check STRING COMMENT 'The rule that fired, if any: above 1.25 times the notice total, above 10 times its estimate, above 10 times the lowest tender, several offers added up (several winning tenders and above 1.5 times the estimate), or several offers, no estimate (a framework with several winning tenders and no estimate to compare)',
  review_verdict STRING COMMENT 'Verdict of the review for lots over 1 billion PLN, or over 100 million PLN with nothing to check them against: plausible, implausible or unsure; null when not reviewed',
  review_reason STRING COMMENT 'Short reason for the review verdict'
)
COMMENT 'Lots won in Polish TED result notices, one row per lot, with the awarded value and whether sums may include it (value_status). "Spend" in this project is awarded value in TED result notices, which cover tenders above the EU thresholds; values are without VAT'
AS WITH lead_buyers AS (
  SELECT * FROM ${silver_catalog}.tenders.buyers WHERE position = 0
),
winners AS (
  SELECT
    publication_number,
    lot_id,
    -- A consortium's members share one tender ID; old-schema winners have none.
    count(DISTINCT tender_id) + count_if(tender_id IS NULL) AS winner_count,
    bool_or(sme) AS sme_winner
  FROM ${silver_catalog}.tenders.winners
  GROUP BY publication_number, lot_id
),
won AS (
  SELECT
    n.publication_number,
    l.lot_id,
    n.ted_url,
    n.title AS notice_title,
    l.title AS lot_title,
    coalesce(
      nullif(regexp_replace(b.company_id, '[^0-9]', ''), ''),
      lower(trim(b.name))
    ) AS buyer_key,
    b.name AS buyer_name,
    b.city AS buyer_city,
    b.nuts AS buyer_nuts,
    v.voivodeship,
    v.voivodeship_en,
    b.legal_type AS buyer_legal_type,
    t.label AS buyer_type,
    t.buyer_group,
    n.procedure_type,
    l.contract_nature,
    l.main_cpv,
    left(l.main_cpv, 2) AS cpv_division,
    c.name AS cpv_division_name,
    n.publication_date,
    l.contract_date,
    l.framework,
    l.eu_funded,
    l.bids_received,
    w.winner_count,
    w.sme_winner,
    l.awarded_value,
    l.awarded_currency,
    CAST(l.awarded_value * fx.eur_per_unit AS DECIMAL(24,2)) AS awarded_value_eur,
    CAST(l.awarded_value * fx.pln_per_unit AS DECIMAL(24,2)) AS awarded_value_pln,
    l.estimated_value,
    l.estimated_currency,
    l.lowest_tender_value,
    CASE
      WHEN l.awarded_currency = n.notice_value_currency AND n.notice_value > 0
        AND l.awarded_value > n.notice_value * 1.25 THEN 'above 1.25 times the notice total'
      WHEN l.awarded_currency = l.estimated_currency
        AND l.awarded_value > 10 * l.estimated_value THEN 'above 10 times its estimate'
      WHEN l.lowest_tender_value > 0
        AND l.awarded_value > 10 * l.lowest_tender_value THEN 'above 10 times the lowest tender'
      WHEN w.winner_count > 1 AND l.awarded_currency = l.estimated_currency
        AND l.awarded_value > 1.5 * l.estimated_value THEN 'several offers added up'
      WHEN l.framework AND w.winner_count > 1
        AND NOT coalesce(l.awarded_currency = l.estimated_currency AND l.estimated_value > 0, false)
        THEN 'several offers, no estimate'
    END AS value_check,
    -- Whether any rule above has something to compare the value with. Each test is
    -- NULL-safe: a missing currency would make NOT (...) NULL and drop the lot from the check.
    coalesce(l.awarded_currency = n.notice_value_currency AND n.notice_value > 0, false)
      OR coalesce(l.awarded_currency = l.estimated_currency AND l.estimated_value > 0, false)
      OR coalesce(l.lowest_tender_value > 0, false) AS checkable,
    r.verdict AS review_verdict,
    r.reason AS review_reason
  FROM current_notices AS n
  JOIN ${silver_catalog}.tenders.lots AS l ON l.publication_number = n.publication_number
  LEFT JOIN lead_buyers AS b ON b.publication_number = n.publication_number
  LEFT JOIN voivodeships AS v ON v.nuts2 = left(b.nuts, 4)
  LEFT JOIN buyer_legal_types AS t ON t.code = b.legal_type
  LEFT JOIN cpv_divisions AS c ON c.division = left(l.main_cpv, 2)
  LEFT JOIN winners AS w ON w.publication_number = l.publication_number AND w.lot_id = l.lot_id
  LEFT JOIN ${gold_catalog}.tenders.fx_rates AS fx
    ON fx.currency = l.awarded_currency AND fx.day = n.publication_date
  LEFT JOIN awarded_value_reviews AS r
    ON r.publication_number = l.publication_number AND r.lot_id IN (l.lot_id, '*')
  WHERE n.form_type = 'result' AND l.result_code = 'selec-w'
)
SELECT
  publication_number,
  lot_id,
  ted_url,
  notice_title,
  lot_title,
  buyer_key,
  buyer_name,
  buyer_city,
  buyer_nuts,
  voivodeship,
  voivodeship_en,
  buyer_legal_type,
  buyer_type,
  buyer_group,
  procedure_type,
  contract_nature,
  main_cpv,
  cpv_division,
  cpv_division_name,
  publication_date,
  contract_date,
  framework,
  eu_funded,
  bids_received,
  bids_received = 1 AS single_bid,
  coalesce(winner_count, 0) AS winner_count,
  sme_winner,
  awarded_value,
  awarded_currency,
  awarded_value_eur,
  awarded_value_pln,
  estimated_value,
  estimated_currency,
  lowest_tender_value,
  CASE
    WHEN awarded_value_pln IS NULL OR awarded_value <= 0 THEN 'no value'
    WHEN review_verdict = 'plausible' THEN 'ok'
    WHEN review_verdict = 'implausible' THEN 'implausible'
    WHEN value_check IS NOT NULL THEN 'implausible'
    WHEN awarded_value_pln > 1000000000 THEN 'unreviewed'
    WHEN awarded_value_pln > 100000000 AND NOT checkable THEN 'unreviewed'
    ELSE 'ok'
  END AS value_status,
  value_check,
  review_verdict,
  review_reason
FROM won;
