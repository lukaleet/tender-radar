-- Gold tender_requirements (build plan 2.2, DR-70, DR-71): the requirements the documents job
-- extracted, one row per value, for every tender with an extraction. Two inputs give the same
-- fields with the same schema: the requirement sections of the contract notice
-- (silver documents.notice_extraction_log) and the SWZ (documents.extraction_log). Each
-- tender takes its latest good answer from each input, mapped to the current notice through
-- earlier_versions, as a change notice replaces the number the answer was made under (2.7c).
-- For each requirement the SWZ wins where it gives an answer, and the notice fills in where
-- the SWZ is silent or missing. Every requirement has at least one row per tender, also when
-- neither input says anything, so "not required" (applies false) and "not stated" (applies
-- null) stay apart. A view reads the logs live, so this task only has to run after a change
-- to it: it is the second task of tender-radar-documents, as fit_scores is created by the fit
-- scoring job. The view joins the Domain by the governed tag public_procurement, which the
-- second statement sets again on every run: CREATE OR REPLACE VIEW drops a view's tags (2.5c).
-- It is not certified, as its values come from a model (DR-71). The SQL file task splits this
-- file at every semicolon, so each statement ends at one and no comment holds one.
CREATE OR REPLACE VIEW tender_radar_gold.tenders.tender_requirements (
  publication_number COMMENT 'TED publication number of the tender: its current contract notice, as in tender_lots',
  requirement COMMENT 'Which requirement the row is about: turnover (a minimum turnover), references (contracts the bidder must have performed), certificates, deposit (the bid deposit, wadium), subcontracting (key tasks the bidder must do itself, or another limit on subcontractors), joint_bids (whether bidders may bid together) or award_criterion (one criterion by which bids are scored)',
  applies COMMENT 'true: the tender sets this requirement (for joint_bids: joint bids are allowed), false: the source says it does not, null: the source does not say. Always true on an award_criterion row that names a criterion',
  lot COMMENT 'The parts of the tender the row applies to, as the source numbers them (część, pakiet, zadanie): 2, or 1,3 for several parts with the same value. Null for the whole tender. Part 2 is usually the lot LOT-0002 of tender_lots, but the source decides',
  alternative COMMENT 'For references only: null unless the tender accepts one set of references or another, then the number of the set this row belongs to',
  reference_count COMMENT 'For references only: how many such contracts the bidder must show',
  amount COMMENT 'For turnover: the minimum turnover. For references: the lowest value a contract, or all of them together, must reach. For deposit: the deposit. Null when not stated. In currency, not converted',
  currency COMMENT 'Currency of amount: PLN, EUR or USD',
  amount_pln COMMENT 'amount in Polish zloty at the ECB rate of the tender''s publication date, to compare amounts across currencies. Null when amount is null or its currency has no ECB rate',
  vat COMMENT 'For references only: whether min_value includes VAT (gross) or not (net)',
  value_per COMMENT 'For references only: whether the amount applies to each contract (each) or to all of them together (together)',
  years_back COMMENT 'For references only: how many years back the contracts may be, counted from the bid deadline',
  description COMMENT 'Text of the requirement, in Polish as the source words it, condensed: for references the scope of each contract, for certificates the certificate, for turnover what the amount measures, for subcontracting the limits, for award_criterion the criterion',
  holder COMMENT 'For certificates only: who must hold it, bidder, staff or service provider',
  criterion_kind COMMENT 'For award_criterion only: price, quality, time, warranty, staff, experience or other',
  weight_pct COMMENT 'For award_criterion only: the weight in percent, sub-criteria summed into their criterion',
  source COMMENT 'Where the row comes from: swz (the procurement document, the fuller source) or notice (the requirement sections of the TED contract notice)',
  source_document COMMENT 'The SWZ file name, or the TED number of the notice read (an earlier version when the current one is not read yet)',
  pages COMMENT 'For swz rows: the pages of the SWZ the values were read from',
  quotes COMMENT 'For notice rows: the notice text the values were read from, word for word',
  confidence COMMENT 'The lowest confidence score, from 0 to 1, of the values on the row, as ai_extract reports it. Null when the row has no value',
  extraction_version COMMENT 'Version of the extraction schema and instructions (a hash)',
  extracted_at COMMENT 'When the values were extracted'
)
COMMENT 'Requirements of public tenders extracted by a model (ai_extract) from the TED contract notice of every open tender of CPV divisions 72 and 48 and from the procurement documents (SWZ) loaded for some of them (DR-70, DR-71). One row per value: a reference, a certificate, a deposit, a minimum turnover, an award criterion, or the answer whether the requirement applies. Where both give an answer the SWZ wins. A notice often leaves conditions to the SWZ, so applies null means not stated, not absent. amount is as published and amount_pln converts it to compare. Amounts are not to be added up across tenders'
AS
WITH versions AS (
  SELECT l.publication_number AS tender, v.number, count(DISTINCT l.lot_id) AS lot_count,
    max(l.publication_date) AS published
  FROM tender_radar_gold.tenders.tender_lots AS l
  LATERAL VIEW explode(array_union(array(l.publication_number), l.earlier_versions)) v AS number
  GROUP BY l.publication_number, v.number
),
swz AS (
  SELECT
    v.tender,
    v.lot_count,
    v.published,
    'swz' AS source,
    e.file AS source_document,
    e.result,
    CAST(NULL AS STRING) AS content,
    e.extraction_version,
    e.extracted_at
  FROM tender_radar_silver.documents.extraction_log AS e
  JOIN tender_radar_silver.documents.parse_log AS p ON p.parse_id = e.parse_id AND p.role = 'swz'
  JOIN versions AS v ON v.number = e.publication_number
  WHERE e.error IS NULL
    AND e.result:response IS NOT NULL
    AND NOT is_variant_null(e.result:response)
    AND e.result:error_message::string IS NULL
  QUALIFY row_number() OVER (PARTITION BY v.tender ORDER BY e.extracted_at DESC) = 1
),
notice AS (
  SELECT
    v.tender,
    v.lot_count,
    v.published,
    'notice' AS source,
    n.publication_number AS source_document,
    n.result,
    n.content,
    n.extraction_version,
    n.extracted_at
  FROM tender_radar_silver.documents.notice_extraction_log AS n
  JOIN versions AS v ON v.number = n.publication_number
  WHERE n.error IS NULL
    AND n.result:response IS NOT NULL
    AND NOT is_variant_null(n.result:response)
    AND n.result:error_message::string IS NULL
  QUALIFY row_number() OVER (
    PARTITION BY v.tender ORDER BY n.publication_number = v.tender DESC, n.extracted_at DESC
  ) = 1
),
answers AS (
  SELECT * FROM swz
  UNION ALL
  SELECT * FROM notice
),
-- One row per list item, or one row with no item when the list is empty. nodes holds the
-- answer's value nodes on the row, each {value, confidence_score, citation_ids}.
raw AS (
  SELECT a.*, 'turnover' AS requirement, a.result:response:turnover_required AS flag, i.value AS item,
    i.value:amount:value::double AS amount, i.value:currency:value::string AS currency,
    i.value:basis:value::string AS description,
    CAST(NULL AS INT) AS alternative, CAST(NULL AS INT) AS reference_count, CAST(NULL AS STRING) AS vat,
    CAST(NULL AS STRING) AS value_per, CAST(NULL AS INT) AS years_back, CAST(NULL AS STRING) AS holder,
    CAST(NULL AS STRING) AS criterion_kind, CAST(NULL AS DOUBLE) AS weight_pct,
    array(a.result:response:turnover_required, i.value:lot, i.value:amount, i.value:currency, i.value:basis) AS nodes
  FROM answers AS a, LATERAL variant_explode_outer(a.result:response:min_annual_turnover) AS i
  UNION ALL
  SELECT a.*, 'references', a.result:response:references_required, i.value,
    i.value:min_value:value::double, i.value:currency:value::string, i.value:scope:value::string,
    i.value:alternative:value::int, i.value:count:value::int, i.value:vat:value::string,
    i.value:value_per:value::string, i.value:years_back:value::int, NULL, NULL, NULL,
    array(a.result:response:references_required, i.value:lot, i.value:alternative, i.value:count, i.value:scope,
      i.value:min_value, i.value:currency, i.value:vat, i.value:value_per, i.value:years_back)
  FROM answers AS a, LATERAL variant_explode_outer(a.result:response:required_references) AS i
  UNION ALL
  SELECT a.*, 'certificates', a.result:response:certificates_required, i.value,
    NULL, NULL, i.value:name:value::string,
    NULL, NULL, NULL, NULL, NULL, i.value:holder:value::string, NULL, NULL,
    array(a.result:response:certificates_required, i.value:lot, i.value:name, i.value:holder)
  FROM answers AS a, LATERAL variant_explode_outer(a.result:response:required_certificates) AS i
  UNION ALL
  SELECT a.*, 'deposit', a.result:response:wadium_required, i.value,
    i.value:amount:value::double, i.value:currency:value::string, NULL,
    NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
    array(a.result:response:wadium_required, i.value:lot, i.value:amount, i.value:currency)
  FROM answers AS a, LATERAL variant_explode_outer(a.result:response:wadium_amount) AS i
  UNION ALL
  SELECT a.*, 'award_criterion', NULL, i.value,
    NULL, NULL, i.value:criterion:value::string,
    NULL, NULL, NULL, NULL, NULL, NULL, i.value:kind:value::string, i.value:weight_pct:value::double,
    array(i.value:lot, i.value:criterion, i.value:kind, i.value:weight_pct)
  FROM answers AS a, LATERAL variant_explode_outer(a.result:response:award_criteria) AS i
  UNION ALL
  SELECT a.*, 'subcontracting', a.result:response:subcontracting_limited, NULL,
    NULL, NULL, a.result:response:subcontracting_limits:value::string,
    NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
    array(a.result:response:subcontracting_limited, a.result:response:subcontracting_limits)
  FROM answers AS a
  UNION ALL
  SELECT a.*, 'joint_bids', a.result:response:consortium_allowed, NULL,
    NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
    array(a.result:response:consortium_allowed)
  FROM answers AS a
),
valued AS (
  SELECT
    r.*,
    CASE
      WHEN r.item IS NOT NULL AND NOT is_variant_null(r.item) THEN coalesce(r.flag:value::boolean, true)
      WHEN r.requirement = 'subcontracting' AND r.description IS NOT NULL THEN coalesce(r.flag:value::boolean, true)
      ELSE r.flag:value::boolean
    END AS applies,
    -- A notice calls the one lot of an undivided tender 1, where an SWZ leaves it empty.
    CASE WHEN r.lot_count > 1 THEN nullif(trim(r.item:lot:value::string), '') END AS lot,
    filter(r.nodes, n -> n IS NOT NULL AND n:value IS NOT NULL AND NOT is_variant_null(n:value)) AS given,
    flatten(transform(filter(r.nodes, n -> n IS NOT NULL),
      n -> coalesce(CAST(n:citation_ids AS ARRAY<INT>), CAST(array() AS ARRAY<INT>)))) AS cited,
    CAST(r.result:metadata:citations AS ARRAY<VARIANT>) AS citations
  FROM raw AS r
),
cited AS (
  SELECT
    v.*,
    array_min(transform(v.given, n -> n:confidence_score::double)) AS confidence,
    filter(v.citations, c -> array_contains(v.cited, c:id::int)) AS used
  FROM valued AS v
),
located AS (
  SELECT
    c.*,
    CASE WHEN c.source = 'swz' THEN array_sort(array_distinct(flatten(
      transform(c.used, u -> transform(CAST(u:bbox AS ARRAY<VARIANT>), b -> b:page_id::int + 1))
    ))) END AS pages,
    -- Adjacent spans of the notice text are one passage: merge them before quoting.
    CASE WHEN c.source = 'notice' THEN filter(transform(
      aggregate(
        array_sort(transform(c.used, u -> named_struct('s', u:start::int, 'e', u:stop::int))),
        CAST(array() AS ARRAY<STRUCT<s: INT, e: INT>>),
        (acc, x) -> CASE
          WHEN size(acc) > 0 AND x.s <= acc[size(acc) - 1].e + 2 THEN concat(
            slice(acc, 1, size(acc) - 1),
            array(named_struct('s', acc[size(acc) - 1].s, 'e', greatest(acc[size(acc) - 1].e, x.e))))
          ELSE concat(acc, array(x))
        END
      ),
      -- The job heads each section of the notice text with a line of its own (## Lot ...),
      -- which is not the notice's wording.
      m -> trim(regexp_replace(substring(c.content, m.s + 1, m.e - m.s), '(?m)^## [^\n]*\n?', ''))
    ), q -> q <> '') END AS quotes,
    size(c.given) > 0 AS gives,
    -- At the rate of the tender's publication date, as tender_lots converts its estimates.
    CAST(c.amount * fx.pln_per_unit AS DECIMAL(20,2)) AS amount_pln
  FROM cited AS c
  LEFT JOIN tender_radar_gold.tenders.fx_rates AS fx ON fx.currency = c.currency AND fx.day = c.published
),
-- The SWZ wins for each requirement where it gives an answer, the notice where the SWZ is
-- silent or missing. With no answer from either, the row of the SWZ, if there is one, says so.
chosen AS (
  SELECT
    l.*,
    max(CASE WHEN l.source = 'swz' AND l.gives THEN 1 ELSE 0 END) OVER w AS swz_gives,
    max(CASE WHEN l.source = 'notice' AND l.gives THEN 1 ELSE 0 END) OVER w AS notice_gives,
    max(CASE WHEN l.source = 'swz' THEN 1 ELSE 0 END) OVER w AS has_swz
  FROM located AS l
  WINDOW w AS (PARTITION BY l.tender, l.requirement)
)
SELECT
  tender AS publication_number,
  requirement,
  applies,
  lot,
  alternative,
  reference_count,
  amount,
  currency,
  amount_pln,
  vat,
  value_per,
  years_back,
  description,
  holder,
  criterion_kind,
  weight_pct,
  source,
  source_document,
  pages,
  quotes,
  confidence,
  extraction_version,
  extracted_at
FROM chosen
WHERE source = CASE
  WHEN swz_gives = 1 THEN 'swz'
  WHEN notice_gives = 1 THEN 'notice'
  WHEN has_swz = 1 THEN 'swz'
  ELSE 'notice'
END;

SET TAG ON TABLE tender_radar_gold.tenders.tender_requirements `public_procurement`;
