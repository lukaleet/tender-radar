-- The procurement document sample (build plan 2.1, D20, DR-59), drawn on 4 December 2026.
-- Open tenders in CPV divisions 72 and 48 whose deadline was at least 7 days away and that
-- link to their documents, grouped by the platform that hosts the documents. Within each group
-- a seeded hash orders the tenders, so the pick is random but repeatable on the same data, and
-- nobody chooses which documents look easy. ZP 59/26 (777986-2026) is added as pick 0: its
-- documents were downloaded in the spike (0.3) and the demo company is built around it.
-- A tender whose documents cannot be used is replaced by the next pick in its group.
WITH t AS (
  SELECT
    publication_number,
    any_value(notice_title) AS title,
    any_value(buyer_name) AS buyer,
    any_value(buyer_city) AS city,
    any_value(cpv_division) AS division,
    any_value(contract_nature) AS nature,
    any_value(procedure_type) AS procedure,
    min(deadline) AS deadline,
    sum(estimated_value_pln) AS estimated_pln,
    count(*) AS lots,
    any_value(documents_url) AS documents_url,
    any_value(ted_url) AS ted_url
  FROM tender_radar_gold.tenders.open_tenders
  WHERE cpv_division IN ('72', '48') AND documents_url IS NOT NULL
  GROUP BY publication_number
),
grouped AS (
  SELECT
    *,
    CASE
      WHEN documents_url RLIKE '^https?://([^/]*\\.)?platformazakupowa\\.pl' THEN 'platformazakupowa'
      WHEN documents_url RLIKE '^https?://([^/]*\\.)?ezamowienia\\.gov\\.pl' THEN 'ezamowienia'
      WHEN documents_url RLIKE '^https?://[^/]*\\.ezamawiajacy\\.pl' THEN 'ezamawiajacy'
      ELSE 'other'
    END AS platform
  FROM t
  WHERE deadline >= current_date() + INTERVAL 7 DAYS
)
SELECT
  *,
  row_number() OVER (
    PARTITION BY platform ORDER BY xxhash64(publication_number, 'tender-radar-sample-1')
  ) AS pick
FROM grouped
WHERE publication_number <> '777986-2026'
-- Quotas: 12 platformazakupowa, 12 ezamowienia, 8 ezamawiajacy, 7 other (39, plus ZP 59/26).
QUALIFY pick <= CASE platform
  WHEN 'platformazakupowa' THEN 12
  WHEN 'ezamowienia' THEN 12
  WHEN 'ezamawiajacy' THEN 8
  ELSE 7
END
ORDER BY platform, pick;
