-- Gold: every lot of every Polish TED tender, open or closed (build plan 2.5, DR-19).
-- The latest version of each contract notice (form type competition), one row per lot, with
-- the labels the semantic layer needs: voivodeship, buyer type, CPV division name. A lot is
-- open when its deadline is still ahead and its procedure has no result notice yet, as of the
-- last pipeline update; open_tenders is this table's open lots. mv_tenders reads it.
-- Estimated values carry a status like awarded values in awarded_lots (D17, D23): silver
-- keeps each as published, and sums count ok estimates only:
--   ok           at most 100 million PLN and no rule fires, or a review found it plausible
--   implausible  more than 1.25 times the procedure's estimate in the same currency (a lot
--                cannot be worth more than its whole procedure; most are a decimal point
--                shifted in one of the two figures, which cannot tell which), or a review in
--                tender_radar/data/estimated_value_reviews.csv rejected it
--   unreviewed   over 100 million PLN with no rule firing and no verdict yet, or a verdict of
--                unsure. Nothing in a notice checks an estimate's size: the procedure's
--                estimate is the lot's own figure, the lots' sum or missing for 120 of the 124
--                lots reviewed between 100 million and 1 billion PLN on 7 December 2026, 22 of
--                which were wrong (DR-62)
--   no value     no estimate is published, it is 0 or below, or its currency has no ECB rate
-- A verdict covers the value it reviewed: one whose estimated_value and currency differ from
-- the lot's no longer applies. A review whose lot_id is * covers every lot of the notice, for
-- the value of its largest lot estimate. An estimate far above the award of the same lot is
-- not a rule: it is as often a correct estimate beside an award stated as a unit price
-- (DR-62).
-- A tender whose lead buyer is seated abroad is in TED's Polish list because a Polish buyer
-- joins it (EU bodies, OCRE, foreign companies): led_from_abroad marks its lots, which
-- counts and the tools keep and sums of estimated value leave out (D36, DR-80).
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.tender_lots (
  publication_number STRING COMMENT 'TED publication number of the contract notice',
  lot_id STRING COMMENT 'Lot identifier within the notice (LOT-0001 in eForms, the lot number in the old schema)',
  ted_url STRING COMMENT 'The notice on TED, the link to give with every answer',
  notice_title STRING COMMENT 'Title of the procedure',
  buyer_reference STRING COMMENT 'Reference the buyer gives the procedure, for example ZP 59/26',
  earlier_versions ARRAY<STRING> COMMENT 'Publication numbers of earlier versions of this contract notice that change notices replaced, for example 777986-2026 for 833977-2026',
  lot_title STRING COMMENT 'Title of the lot',
  buyer_id STRING COMMENT 'The lead buyer as one organisation, the same across notices that spell its name differently or give its other number: NIP <number> (its tax number), REGON <number> where no NIP can be linked to it, or name <name>, <city> where it gives neither (DR-76)',
  buyer_label STRING COMMENT 'The lead buyer as it most often names itself, with its city (and its ID where needed) added when another buyer has the same name: one label per buyer_id, to group and show buyers by',
  buyer_name STRING COMMENT 'Lead buyer, as this notice names it',
  buyer_city STRING COMMENT 'City of the lead buyer, as this notice gives it',
  buyer_nuts STRING COMMENT 'NUTS region code of the lead buyer, for example PL213',
  buyer_country STRING COMMENT 'Country of the lead buyer, as an ISO 3166 three-letter code, for example POL or BEL',
  led_from_abroad BOOLEAN COMMENT 'True when the lead buyer is seated outside Poland, for example an EU body in Brussels or OCRE: TED lists the tender under Poland because a Polish buyer joins it. Sums of estimated value leave these lots out and count them as left out; counts, the tools and search keep them (D36)',
  voivodeship STRING COMMENT 'Voivodeship (province) of the lead buyer, from its NUTS code, for example Śląskie; null when the code names no voivodeship or the buyer is abroad',
  voivodeship_en STRING COMMENT 'The voivodeship in English, for example Silesian',
  buyer_legal_type STRING COMMENT 'eForms buyer legal type code, for example body-pl or la',
  buyer_type STRING COMMENT 'The buyer legal type in words, for example Local authority',
  buyer_group STRING COMMENT 'Coarse buyer group: Central government, Regional authority, Local authority, Body governed by public law, Public undertaking, Subsidised organisation, International or Other',
  notice_subtype STRING COMMENT 'eForms notice subtype, for example 16 (contract notice, standard regime)',
  procedure_type STRING COMMENT 'eForms procedure type code. open is przetarg nieograniczony (open procedure), restricted is przetarg ograniczony, neg-w-call is negocjacje z ogłoszeniem (negotiation with a call), neg-wo-call is negocjacje bez ogłoszenia or zamówienie z wolnej ręki (negotiated without a call, only in award notices), comp-dial is dialog konkurencyjny, innovation is partnerstwo innowacyjne, oth-single and oth-mult are other procedures',
  contract_nature STRING COMMENT 'Lowercase code. services (usługi), supplies (dostawy) or works (roboty budowlane)',
  main_cpv STRING COMMENT 'Main CPV code of the lot',
  cpv_division STRING COMMENT 'First two digits of the main CPV code, for example 72 for IT services',
  cpv_division_name STRING COMMENT 'Name of the CPV division, for example IT services: consulting, software development, Internet and support',
  place_nuts ARRAY<STRING> COMMENT 'NUTS codes of the place of performance',
  publication_date DATE COMMENT 'Date the notice was published on TED',
  deadline TIMESTAMP COMMENT 'Deadline for tenders, or for requests to participate in two-stage procedures (UTC)',
  deadline_kind STRING COMMENT 'tenders or participation: what the deadline is for',
  has_result BOOLEAN COMMENT 'True when a result notice for the procedure has been published',
  is_open BOOLEAN COMMENT 'True when the deadline is still ahead and the procedure has no result yet, as of the last pipeline update',
  estimated_value DECIMAL(20,2) COMMENT 'Estimated value of the lot without VAT, in its own currency, as published; null when not published. Estimated value is not spend',
  estimated_currency STRING COMMENT 'Currency of the estimated value',
  estimated_value_eur DECIMAL(20,2) COMMENT 'Estimated value in euros at the ECB rate of the publication date',
  estimated_value_pln DECIMAL(20,2) COMMENT 'Estimated value in Polish zloty at the ECB rate of the publication date, whatever its estimate status',
  estimate_status STRING COMMENT 'Whether sums may include the estimated value: ok (they do), implausible (above 1.25 times the procedure estimate, or a review rejected it), unreviewed (over 100 million PLN, waiting for a verdict) or no value. Sums of estimated value count ok lots only',
  estimate_check STRING COMMENT 'The rule that fired, if any: above 1.25 times the procedure estimate (the lot estimate exceeds the estimate of its whole procedure in the same currency)',
  estimate_review_verdict STRING COMMENT 'Verdict of the review for estimates over 100 million PLN: plausible, implausible or unsure; null when not reviewed or when the reviewed value is no longer the lot''s',
  estimate_review_reason STRING COMMENT 'Short reason for the review verdict',
  duration_value DECIMAL(20,2) COMMENT 'Contract duration, in duration_unit',
  duration_unit STRING COMMENT 'Unit of the duration, for example MONTH or DAY',
  framework BOOLEAN COMMENT 'True when the lot is a framework agreement',
  eu_funded BOOLEAN COMMENT 'True when EU funds finance the lot',
  documents_url STRING COMMENT 'Where the procurement documents are published',
  lot_count INT COMMENT 'Number of lots in the notice'
)
COMMENT 'Lots of Polish TED tenders, open or closed: the latest version of each contract notice, one row per lot. TED covers tenders above the EU thresholds and some voluntary ones, not Polish below-threshold tenders'
AS WITH awarded_procedures AS (
  SELECT DISTINCT procedure_id
  FROM current_notices
  WHERE form_type = 'result' AND procedure_id IS NOT NULL
),
lead_buyers AS (
  SELECT * FROM ${silver_catalog}.tenders.buyers WHERE position = 0
),
largest_estimate AS (
  SELECT publication_number, max(estimated_value) AS largest
  FROM ${silver_catalog}.tenders.lots
  GROUP BY publication_number
),
-- A change notice replaces the contract notice of the same procedure, so a TED number from an
-- earlier alert names a version this table leaves out (74,634 of 177,259 contract notices
-- change another, 6 December 2026). tenders_get and tenders_find accept those numbers.
earlier AS (
  SELECT c.publication_number, array_sort(collect_set(o.publication_number)) AS earlier_versions
  FROM current_notices AS c
  JOIN ${silver_catalog}.tenders.notices AS o
    ON o.procedure_id = c.procedure_id
    AND o.form_type = 'competition'
    AND o.publication_number <> c.publication_number
    AND o.publication_date <= c.publication_date
  LEFT ANTI JOIN current_notices AS k ON k.publication_number = o.publication_number
  WHERE c.form_type = 'competition'
  GROUP BY c.publication_number
)
SELECT
  n.publication_number,
  l.lot_id,
  n.ted_url,
  n.title AS notice_title,
  n.internal_id AS buyer_reference,
  coalesce(e.earlier_versions, array()) AS earlier_versions,
  l.title AS lot_title,
  bi.buyer_id,
  bi.buyer_label,
  b.name AS buyer_name,
  b.city AS buyer_city,
  b.nuts AS buyer_nuts,
  b.country AS buyer_country,
  coalesce(b.country <> 'POL', false) AS led_from_abroad,
  v.voivodeship,
  v.voivodeship_en,
  b.legal_type AS buyer_legal_type,
  t.label AS buyer_type,
  t.buyer_group,
  n.notice_subtype,
  n.procedure_type,
  l.contract_nature,
  l.main_cpv,
  left(l.main_cpv, 2) AS cpv_division,
  c.name AS cpv_division_name,
  l.place_nuts,
  n.publication_date,
  coalesce(l.submission_deadline, l.participation_deadline) AS deadline,
  CASE WHEN l.submission_deadline IS NOT NULL THEN 'tenders' ELSE 'participation' END AS deadline_kind,
  a.procedure_id IS NOT NULL AS has_result,
  a.procedure_id IS NULL
    AND coalesce(coalesce(l.submission_deadline, l.participation_deadline) >= current_timestamp(), false)
    AS is_open,
  l.estimated_value,
  l.estimated_currency,
  CAST(l.estimated_value * fx.eur_per_unit AS DECIMAL(20,2)) AS estimated_value_eur,
  CAST(l.estimated_value * fx.pln_per_unit AS DECIMAL(20,2)) AS estimated_value_pln,
  CASE
    WHEN l.estimated_value * fx.pln_per_unit IS NULL OR l.estimated_value <= 0 THEN 'no value'
    WHEN r.verdict = 'plausible' THEN 'ok'
    WHEN r.verdict = 'implausible' THEN 'implausible'
    WHEN l.estimated_currency = n.estimated_currency
      AND l.estimated_value > 1.25 * n.estimated_value THEN 'implausible'
    WHEN l.estimated_value * fx.pln_per_unit > 100000000 THEN 'unreviewed'
    ELSE 'ok'
  END AS estimate_status,
  CASE
    WHEN l.estimated_currency = n.estimated_currency
      AND l.estimated_value > 1.25 * n.estimated_value THEN 'above 1.25 times the procedure estimate'
  END AS estimate_check,
  r.verdict AS estimate_review_verdict,
  r.reason AS estimate_review_reason,
  l.duration_value,
  l.duration_unit,
  l.framework,
  l.eu_funded,
  l.documents_url,
  n.lot_count
FROM current_notices AS n
JOIN ${silver_catalog}.tenders.lots AS l ON l.publication_number = n.publication_number
LEFT JOIN lead_buyers AS b ON b.publication_number = n.publication_number
LEFT JOIN buyer_identities AS bi ON bi.publication_number = n.publication_number
LEFT JOIN earlier AS e ON e.publication_number = n.publication_number
LEFT JOIN voivodeships AS v ON v.nuts2 = left(b.nuts, 4)
LEFT JOIN buyer_legal_types AS t ON t.code = b.legal_type
LEFT JOIN cpv_divisions AS c ON c.division = left(l.main_cpv, 2)
LEFT JOIN ${gold_catalog}.tenders.fx_rates AS fx
  ON fx.currency = l.estimated_currency AND fx.day = n.publication_date
LEFT JOIN awarded_procedures AS a ON a.procedure_id = n.procedure_id
LEFT JOIN largest_estimate AS g ON g.publication_number = l.publication_number
-- A verdict covers the value it reviewed (for a * row, the notice's largest lot estimate).
LEFT JOIN estimated_value_reviews AS r
  ON r.publication_number = l.publication_number
  AND r.currency = l.estimated_currency
  AND (
    (r.lot_id = l.lot_id AND r.estimated_value = l.estimated_value)
    OR (r.lot_id = '*' AND r.estimated_value = g.largest)
  )
WHERE n.form_type = 'competition';
