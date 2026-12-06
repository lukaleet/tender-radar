-- The notice extraction answers that eval/extraction/score.py reads (DR-70, 2.2d): every row of
-- silver documents.notice_extraction_log, with the number of lots in the notice, listed under
-- the notice's publication number and each earlier version, so the labels' numbers (those the
-- documents were downloaded under, 777986-2026 for 833977-2026) find their answer. The scorer
-- ignores numbers it has no label for. Run as the owner by eval/extraction/fetch.py.
WITH lots AS (
  SELECT
    publication_number,
    max(earlier_versions) AS earlier_versions,
    count(DISTINCT lot_id) AS lot_count
  FROM tender_radar_gold.tenders.tender_lots
  GROUP BY publication_number
)
SELECT
  explode(array_union(array(n.publication_number), coalesce(l.earlier_versions, array(n.publication_number)))) AS publication_number,
  concat('notice ', n.publication_number) AS file,
  n.extraction_version AS version,
  concat(date_format(n.extracted_at, 'yyyy-MM-dd'), 'T', date_format(n.extracted_at, 'HH:mm:ss'), 'Z') AS extracted_at,
  l.lot_count,
  coalesce(n.error, n.result:error_message::string) AS error,
  to_json(n.result:response) AS response
FROM tender_radar_silver.documents.notice_extraction_log AS n
LEFT JOIN lots AS l ON l.publication_number = n.publication_number
ORDER BY extracted_at
