-- Gold: the text sections of every lot of the latest contract notices (build plan 2.7, DR-64).
-- tenders_get returns the sections an agent asks for, and only those. The sections come from
-- the XML parsers with fixed keys (DR-50); procurement document sections join in 2.3.
CREATE OR REFRESH MATERIALIZED VIEW ${gold_catalog}.tenders.tender_sections (
  publication_number STRING COMMENT 'TED publication number of the contract notice',
  lot_id STRING COMMENT 'Lot the section belongs to; null for a section of the whole notice',
  section STRING COMMENT 'Section key: notice, notice_note, procedure, exclusion_grounds, justification, change or modification for the notice, lot, lot_note, selection_criteria, award_criteria, contract_conditions, guarantee, options or payment_terms for a lot',
  position INT COMMENT 'Order of the section within its key',
  title STRING COMMENT 'Heading of the section, when the notice gives one',
  text STRING COMMENT 'Text of the section as published, with e-mail addresses and phone numbers masked',
  chars INT COMMENT 'Length of the text in characters'
)
COMMENT 'Text sections of the latest Polish TED contract notices, one row per section and lot. tenders_get reads them'
AS SELECT
  s.publication_number,
  s.lot_id,
  s.key AS section,
  s.position,
  s.title,
  s.text,
  length(s.text) AS chars
FROM ${silver_catalog}.tenders.sections AS s
JOIN (
  SELECT DISTINCT publication_number FROM ${gold_catalog}.tenders.tender_lots
) AS t ON t.publication_number = s.publication_number;
