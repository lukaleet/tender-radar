-- Gold: lots that can still be bid for (build plan 1.5, DR-52).
-- The latest version of each contract notice (form type competition) whose procedure has no
-- result notice yet and whose lot deadline is still ahead, as of the last pipeline update.
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.open_tenders (
  publication_number STRING COMMENT 'TED publication number of the contract notice',
  lot_id STRING COMMENT 'Lot identifier within the notice (LOT-0001 in eForms, the lot number in the old schema)',
  ted_url STRING COMMENT 'The notice on TED, the link to give with every answer',
  notice_title STRING COMMENT 'Title of the procedure',
  lot_title STRING COMMENT 'Title of the lot',
  buyer_name STRING COMMENT 'Lead buyer',
  buyer_city STRING COMMENT 'City of the lead buyer',
  buyer_nuts STRING COMMENT 'NUTS region code of the lead buyer, for example PL213',
  buyer_legal_type STRING COMMENT 'eForms buyer legal type code, for example body-pl or ra',
  notice_subtype STRING COMMENT 'eForms notice subtype, for example 16 (contract notice, standard regime)',
  procedure_type STRING COMMENT 'eForms procedure type code, for example open or restricted',
  contract_nature STRING COMMENT 'services, supplies or works',
  main_cpv STRING COMMENT 'Main CPV code of the lot',
  cpv_division STRING COMMENT 'First two digits of the main CPV code, for example 72 for IT services',
  place_nuts ARRAY<STRING> COMMENT 'NUTS codes of the place of performance',
  publication_date DATE COMMENT 'Date the notice was published on TED',
  deadline TIMESTAMP COMMENT 'Deadline for tenders, or for requests to participate in two-stage procedures (UTC)',
  deadline_kind STRING COMMENT 'tenders or participation: what the deadline is for',
  estimated_value DECIMAL(20,2) COMMENT 'Estimated value of the lot without VAT, in its own currency; null when not published',
  estimated_currency STRING COMMENT 'Currency of the estimated value',
  estimated_value_eur DECIMAL(20,2) COMMENT 'Estimated value in euros at the ECB rate of the publication date',
  estimated_value_pln DECIMAL(20,2) COMMENT 'Estimated value in Polish zloty at the ECB rate of the publication date',
  duration_value DECIMAL(20,2) COMMENT 'Contract duration, in duration_unit',
  duration_unit STRING COMMENT 'Unit of the duration, for example MONTH or DAY',
  framework BOOLEAN COMMENT 'True when the lot is a framework agreement',
  eu_funded BOOLEAN COMMENT 'True when EU funds finance the lot',
  documents_url STRING COMMENT 'Where the procurement documents are published',
  lot_count INT COMMENT 'Number of lots in the notice'
)
COMMENT 'Lots of Polish TED tenders still open for bids: the latest version of each contract notice, deadline ahead, no result yet. One row per lot'
AS WITH awarded_procedures AS (
  SELECT DISTINCT procedure_id
  FROM current_notices
  WHERE form_type = 'result' AND procedure_id IS NOT NULL
),
lead_buyers AS (
  SELECT * FROM ${silver_catalog}.tenders.buyers WHERE position = 0
)
SELECT
  n.publication_number,
  l.lot_id,
  n.ted_url,
  n.title AS notice_title,
  l.title AS lot_title,
  b.name AS buyer_name,
  b.city AS buyer_city,
  b.nuts AS buyer_nuts,
  b.legal_type AS buyer_legal_type,
  n.notice_subtype,
  n.procedure_type,
  l.contract_nature,
  l.main_cpv,
  left(l.main_cpv, 2) AS cpv_division,
  l.place_nuts,
  n.publication_date,
  coalesce(l.submission_deadline, l.participation_deadline) AS deadline,
  CASE WHEN l.submission_deadline IS NOT NULL THEN 'tenders' ELSE 'participation' END AS deadline_kind,
  l.estimated_value,
  l.estimated_currency,
  CAST(l.estimated_value * fx.eur_per_unit AS DECIMAL(20,2)) AS estimated_value_eur,
  CAST(l.estimated_value * fx.pln_per_unit AS DECIMAL(20,2)) AS estimated_value_pln,
  l.duration_value,
  l.duration_unit,
  l.framework,
  l.eu_funded,
  l.documents_url,
  n.lot_count
FROM current_notices AS n
JOIN ${silver_catalog}.tenders.lots AS l ON l.publication_number = n.publication_number
LEFT JOIN lead_buyers AS b ON b.publication_number = n.publication_number
LEFT JOIN ${gold_catalog}.tenders.fx_rates AS fx
  ON fx.currency = l.estimated_currency AND fx.day = n.publication_date
LEFT ANTI JOIN awarded_procedures AS a ON a.procedure_id = n.procedure_id
WHERE n.form_type = 'competition'
  AND coalesce(l.submission_deadline, l.participation_deadline) >= current_timestamp();
