-- The extraction answers that eval/extraction/score.py reads (DR-68, DR-69): every row of
-- silver documents.extraction_log for the labelled SWZ files, with the number of lots in the
-- tender's notice. The documents were downloaded under the publication number of the notice
-- current at the time, which a change notice may since have replaced (777986-2026 is now
-- 833977-2026), so the lots are found through earlier_versions too.
-- Run as the owner by eval/extraction/fetch.py.
WITH lots AS (
  SELECT
    publication_number,
    earlier_versions,
    count(DISTINCT lot_id) AS lot_count
  FROM tender_radar_gold.tenders.tender_lots
  GROUP BY publication_number, earlier_versions
)
SELECT
  e.publication_number,
  e.file,
  e.extraction_version AS version,
  concat(date_format(e.extracted_at, 'yyyy-MM-dd'), 'T', date_format(e.extracted_at, 'HH:mm:ss'), 'Z') AS extracted_at,
  max(l.lot_count) AS lot_count,
  coalesce(e.error, e.result:error_message::string) AS error,
  to_json(e.result:response) AS response
FROM tender_radar_silver.documents.extraction_log AS e
JOIN tender_radar_silver.documents.parse_log AS p ON p.parse_id = e.parse_id AND p.role = 'swz'
LEFT JOIN lots AS l
  ON l.publication_number = e.publication_number
  OR array_contains(l.earlier_versions, e.publication_number)
GROUP BY ALL
ORDER BY e.publication_number, extracted_at
