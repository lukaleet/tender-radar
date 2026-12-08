-- search_documents: text search for the Genie Agent's Agent mode (build plan 2.7, D9b, DR-32).
-- Genie cannot call vector_search() from its own SQL (403, 0.17), but through the
-- system.ai.dbsql MCP it runs this function with the user's permissions (0.17e). The function
-- reads the index with its owner's rights, so it lives in tender_radar_gold.genie, apart from
-- the agent's two tools: the UC functions MCP server exposes every function in a schema.
--
-- vector_search() takes no filters during its Public Preview and returns at most 100 rows
-- (2.4f), so the filters apply after the search: the function asks for the 100 best passages
-- and keeps those that pass. To find a tender's passages among them, the query text also
-- carries its TED number, which starts every passage's embedded text, so the keyword half of
-- the hybrid search ranks that tender's passages first (2.4f). An earlier TED number leads to
-- the current version, as in tenders_get. Without tender_ids it returns the best passage of
-- each tender, as the agent's search tool does (D33).
--
-- The result columns come from the index, so the function can be created only while the
-- index exists: the job tender-radar-search-up applies this file after creating it. Called
-- while search is down, it fails with UC_DEPENDENCY_DOES_NOT_EXIST (the function is invalid
-- because the index it reads does not exist), which its COMMENT explains (2.4g).
-- Parameters are written as search_documents.<name>. The SQL file task splits files at every
-- semicolon, so this file has one, at the end.
CREATE OR REPLACE FUNCTION tender_radar_gold.genie.search_documents(
  query STRING COMMENT 'What to look for, in the words the documents use, mostly Polish, for example wadium, kary umowne, doświadczenie w realizacji systemów, or a question',
  tender_ids STRING DEFAULT NULL COMMENT 'TED publication numbers separated by commas, for example 833977-2026, to search only the text of those tenders. The number of an earlier version that a change notice replaced also works. Leave it empty to find tenders by topic',
  source STRING DEFAULT NULL COMMENT 'document for the procurement documents (SWZ) only, notice for the notice text only, or empty for both',
  max_results INT DEFAULT 5 COMMENT 'How many passages to return, 1 to 20'
)
RETURNS TABLE (
  rank INT COMMENT 'Position in the results, 1 the best match. 0 on a message row',
  tender_id STRING COMMENT 'TED publication number of the tender, current version',
  notice_title STRING COMMENT 'Title of the tender',
  source STRING COMMENT 'document (a procurement document such as the SWZ) or notice (the TED notice text)',
  file STRING COMMENT 'For a document passage, the file name',
  pages STRING COMMENT 'For a document passage, its page or pages in the file, for example 12 or 12-13',
  lot_id STRING COMMENT 'For a notice passage, the lot, or null for the whole tender',
  sections STRING COMMENT 'For a notice passage, the notice sections it holds, for example selection_criteria,guarantee. For a document passage, the heading it falls under',
  text STRING COMMENT 'The passage as published, mostly in Polish',
  score DOUBLE COMMENT 'Relevance from the hybrid search, higher is better, comparable within one call only',
  message STRING COMMENT 'On a single row with no passage, what to change'
)
COMMENT 'Search the text of open Polish IT tenders (CPV divisions 72 and 48) and of the procurement documents (SWZ) collected for some of them, by meaning and by keyword. Use it to find or quote what a notice or an SWZ says, for example about the bid deposit (wadium), contractual penalties (kary umowne), required experience or staff. Without tender_ids it returns the best passage of each tender, so it finds tenders by a topic. With tender_ids it returns the best passages of those tenders. Each row gives the tender, the file and pages of a document passage or the lot and sections of a notice passage, and the text as published. Quote the text you rely on and cite the tender_id with the file and pages. For counts, sums or lists of tenders by fields, use the metric views and tenders_find, not this text. If the call fails with UC_DEPENDENCY_DOES_NOT_EXIST or says an underlying resource does not exist, document search is switched off to save cost: say so, and that the job tender-radar-search-up turns it on in about half an hour'
RETURN
WITH args AS (
  SELECT
    trim(coalesce(search_documents.query, '')) AS q,
    filter(split(regexp_replace(coalesce(search_documents.tender_ids, ''), '\\s', ''), ','), x -> x <> '') AS given,
    nullif(lower(trim(coalesce(search_documents.source, ''))), '') AS src,
    least(greatest(coalesce(search_documents.max_results, 5), 1), 20) AS k
),
current AS (
  -- A change notice replaces the notice it changes, so an earlier TED number leads to the
  -- current version of the same tender (2.7c).
  SELECT g.id AS given_id, coalesce(max_by(l.publication_number, l.publication_date), g.id) AS id
  FROM (SELECT explode(a.given) AS id FROM args AS a) AS g
  LEFT JOIN tender_radar_gold.tenders.tender_lots AS l
    ON l.publication_number = g.id OR array_contains(l.earlier_versions, g.id)
  GROUP BY g.id
),
ids AS (
  SELECT coalesce(collect_set(c.id), array()) AS ids FROM current AS c
),
hits AS (
  SELECT
    v.tender_id, v.notice_title, v.source, v.file, v.first_page, v.last_page, v.lot_id,
    v.sections, v.text, CAST(v.search_score AS DOUBLE) AS score,
    row_number() OVER (ORDER BY v.search_score DESC, v.passage_id) AS r
  FROM (
    -- Never empty: an empty query returns a message row below, and is not searched for.
    SELECT coalesce(nullif(concat_ws(' ', a.q, array_join(i.ids, ' ')), ''), 'zamówienie') AS text
    FROM args AS a CROSS JOIN ids AS i
  ) AS s,
  LATERAL vector_search(
    index => 'tender_radar_gold.search.passages_index',
    query_text => s.text,
    num_results => 100,
    query_type => 'HYBRID'
  ) AS v
),
kept AS (
  SELECT h.*, row_number() OVER (PARTITION BY h.tender_id ORDER BY h.r) AS in_tender
  FROM hits AS h
  CROSS JOIN args AS a
  CROSS JOIN ids AS i
  WHERE a.q <> ''
    -- A source other than document or notice matches nothing, and the message says so.
    AND (a.src IS NULL OR h.source = a.src)
    AND (size(i.ids) = 0 OR array_contains(i.ids, h.tender_id))
),
ranked AS (
  -- Without tender_ids, the best passage of each tender (D33).
  SELECT k.*, row_number() OVER (ORDER BY k.r) AS out_rank
  FROM kept AS k
  CROSS JOIN ids AS i
  WHERE size(i.ids) > 0 OR k.in_tender = 1
),
absent AS (
  -- Tenders asked for that have no passage in the index at all.
  SELECT array_join(collect_list(c.given_id), ', ') AS missing
  FROM current AS c
  WHERE NOT EXISTS (
    SELECT 1 FROM tender_radar_gold.search.passages AS p WHERE p.tender_id = c.id
  )
)
SELECT
  CAST(r.out_rank AS INT) AS rank, r.tender_id, r.notice_title, r.source, r.file,
  CASE
    WHEN r.first_page IS NULL THEN NULL
    WHEN r.last_page IS NULL OR r.last_page = r.first_page THEN CAST(r.first_page AS STRING)
    ELSE concat(r.first_page, '-', r.last_page)
  END AS pages,
  r.lot_id, r.sections, r.text, r.score, CAST(NULL AS STRING) AS message
FROM ranked AS r
CROSS JOIN args AS a
WHERE r.out_rank <= a.k
UNION ALL
SELECT
  0, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
  CASE
    WHEN a.q = '' THEN 'Give query: the words to look for, as the documents write them, mostly Polish, for example wadium or kary umowne'
    WHEN a.src IS NOT NULL AND a.src NOT IN ('document', 'notice') THEN 'source takes document, notice or nothing'
    WHEN b.missing <> '' THEN concat('No text to search for ', b.missing, ': the index holds the open IT tenders (CPV 72 and 48) and the procurement documents collected. Use tenders_get for the notice text of other tenders')
    ELSE 'Nothing among the 100 best matches passes the filters: try other words, the Polish terms of the documents, or no source'
  END
FROM args AS a
CROSS JOIN absent AS b
WHERE NOT EXISTS (SELECT 1 FROM ranked AS r2 CROSS JOIN args AS a2 WHERE r2.out_rank <= a2.k)
  OR a.q = ''
  OR (a.src IS NOT NULL AND a.src NOT IN ('document', 'notice'))
  OR b.missing <> '';
