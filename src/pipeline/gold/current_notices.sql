-- Gold, private: the latest version of every notice (build plan 1.5, DR-52).
-- A change notice has its own UUID and names the notice it changes by publication number or
-- by UUID (1.5a); a notice that a later one changes is left out, so a tender or an award is
-- counted once. An old-schema corrigendum (F14) names the notice it changes too.
CREATE OR REFRESH PRIVATE MATERIALIZED VIEW current_notices
COMMENT 'Notices that no later notice changes'
AS SELECT n.*
FROM ${silver_catalog}.tenders.notices AS n
LEFT ANTI JOIN (
  SELECT DISTINCT changed_publication_number AS publication_number
  FROM ${silver_catalog}.tenders.notices
  WHERE changed_publication_number IS NOT NULL
) AS by_number ON by_number.publication_number = n.publication_number
LEFT ANTI JOIN (
  SELECT DISTINCT changed_notice_uuid AS notice_uuid
  FROM ${silver_catalog}.tenders.notices
  WHERE changed_notice_uuid IS NOT NULL
) AS by_uuid ON by_uuid.notice_uuid = n.notice_uuid;
