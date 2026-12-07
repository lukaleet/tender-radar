-- tenders_find: the agent's and the Genie Agent's tool for finding tenders (build plan 2.7,
-- DR-23, DR-64). A SQL table function in tender_radar_gold.agent, which holds only the two
-- tool functions because the UC functions MCP server exposes every function in a schema. The
-- function COMMENT is the tool description and the parameter comments are its arguments.
-- One row per tender, 10 a page, from gold tender_lots and fit_scores. Wrong arguments,
-- no match and a page past the end each return one row whose message says what to change.
-- Parameters are written as tenders_find.<name> because a column of the same name would
-- win. The SQL file task splits files at every semicolon, so this file has one, at the end.
CREATE OR REPLACE FUNCTION tender_radar_gold.agent.tenders_find(
  keywords STRING DEFAULT NULL COMMENT 'Exact words that must all appear in the title, a lot title, the buyer name, the buyer reference or the TED number, in any case, with or without Polish letters: for a tender you can name by its reference, its TED number or words of its title. Tenders with the words as one phrase come first. Polish stems work best, for example szpital or oprogramowanie. Examples: ZP 59/26, 777986-2026, elektronicznego obiegu dokumentow. Not for a subject or a requirement in your own words, such as tenders asking for ISO 27001: the text search tool searches the notice and document text by meaning',
  cpv STRING DEFAULT NULL COMMENT 'CPV code prefixes of 2 to 8 digits, separated by commas, matched against the main CPV of each lot. Examples: 72 (IT services), 72,48 (IT services and software), 33 (medical equipment)',
  voivodeship STRING DEFAULT NULL COMMENT 'Voivodeship (province) of the buyer, in Polish or English, or its start. Examples: Mazowieckie, Masovian, Silesian, slaskie',
  buyer STRING DEFAULT NULL COMMENT 'Part of the buyer name. Example: Szpital Uniwersytecki',
  min_value_pln DOUBLE DEFAULT NULL COMMENT 'Lowest estimated value of the whole tender in PLN without VAT. Most notices publish no estimate, so a value filter leaves those out',
  max_value_pln DOUBLE DEFAULT NULL COMMENT 'Highest estimated value of the whole tender in PLN without VAT',
  deadline_from DATE DEFAULT NULL COMMENT 'Earliest deadline for tenders, as a date. Example: 2027-01-01',
  deadline_to DATE DEFAULT NULL COMMENT 'Latest deadline for tenders, as a date, the whole day included. Example: 2027-01-31',
  published_from DATE DEFAULT NULL COMMENT 'Earliest date the tender was published or last changed on TED, for new tenders. Example: 2026-11-30 for this week. Use it with sort_by newest',
  min_fit STRING DEFAULT NULL COMMENT 'Lowest fit with the company to return: strong, possible or weak. Only when the user asks for tenders that fit the company: it leaves out every tender without a score, which is all but the open tenders of CPV divisions 72 and 48',
  status STRING DEFAULT 'open' COMMENT 'open (default): only tenders still taking bids. any: also closed and awarded ones',
  sort_by STRING DEFAULT 'fit' COMMENT 'fit (default: best fit first, then nearest deadline), deadline (earliest first), value (largest estimate first) or newest (latest published first)',
  page INT DEFAULT 1 COMMENT 'Page of 10 tenders, from 1',
  response_format STRING DEFAULT 'concise' COMMENT 'concise (default) or detailed, which adds the fit reason, the main CPV, the procedure type and the documents link'
)
RETURNS TABLE (
  rank INT COMMENT 'Position in the whole sorted result',
  tender_id STRING COMMENT 'TED publication number, the ID for tenders_get and for citing, for example 833977-2026',
  title STRING COMMENT 'Title of the procedure',
  buyer STRING COMMENT 'Lead buyer and its city',
  voivodeship STRING COMMENT 'Voivodeship of the buyer',
  deadline TIMESTAMP COMMENT 'Earliest deadline for tenders or requests to participate, UTC',
  estimated_value_pln DECIMAL(20,2) COMMENT 'Sum of the plausible lot estimates in PLN without VAT, null when no lot publishes one. Not spend',
  lots INT COMMENT 'Number of lots',
  fit STRING COMMENT 'Fit with the company from the notice text: strong, possible, weak or none, or null when not scored (only open tenders of CPV divisions 72 and 48 are)',
  fit_reason STRING COMMENT 'Why, in one or two sentences (detailed only)',
  main_cpv STRING COMMENT 'Main CPV code of the first lot and its division (detailed only)',
  procedure_type STRING COMMENT 'eForms procedure type, for example open (detailed only)',
  ted_url STRING COMMENT 'The notice on TED, to give with the answer',
  documents_url STRING COMMENT 'Where the procurement documents are (detailed only)',
  total_matches INT COMMENT 'Number of tenders that match the filters',
  message STRING COMMENT 'On the last row of a page, how to get the next page. On a single row with no tender, what to change'
)
COMMENT 'Find Polish public tenders published on TED (tenders above the EU thresholds, from January 2024) by filters. Returns one row per tender, 10 per page, by default the open ones with the best fit for the company first. Use it to list or shortlist tenders by what is known about them, for example open IT tenders in a voivodeship, tenders of one buyer, tenders closing in a given month, tenders published since a date, or a tender by its buyer reference such as ZP 59/26, its TED number or words of its title. To find tenders by a subject or a requirement described in words, use the text search tool, then filter or read them here. Every filter is optional and filters combine with AND. Then call tenders_get with a tender_id for the details and the text. fit is a model judgement from the notice text for open tenders of CPV divisions 72 and 48 only: a shortlist hint, so check the conditions with tenders_get before calling a tender a match. Do not add up rows for totals or statistics: use the analytics tool. Cite tenders by tender_id with ted_url. message says how to get the next page, or what to change when nothing matches'
RETURN
WITH args AS (
  SELECT
    lower(trim(coalesce(tenders_find.response_format, 'concise'))) AS fmt,
    lower(trim(coalesce(tenders_find.sort_by, 'fit'))) AS sort_key,
    lower(trim(coalesce(tenders_find.status, 'open'))) AS status_key,
    lower(trim(tenders_find.min_fit)) AS fit_key,
    coalesce(tenders_find.page, 1) AS page_no,
    nullif(regexp_replace(tenders_find.cpv, '\\s', ''), '') AS cpv_list,
    nullif(regexp_replace(translate(lower(trim(tenders_find.keywords)), 'ąćęłńóśźż', 'acelnoszz'), '\\s+', ' '), '') AS phrase,
    nullif(translate(lower(trim(tenders_find.voivodeship)), 'ąćęłńóśźż', 'acelnoszz'), '') AS region,
    nullif(translate(lower(trim(tenders_find.buyer)), 'ąćęłńóśźż', 'acelnoszz'), '') AS buyer_part,
    filter(
      split(translate(lower(trim(coalesce(tenders_find.keywords, ''))), 'ąćęłńóśźż', 'acelnoszz'), '\\s+'),
      w -> w <> ''
    ) AS words
),
known_region AS (
  SELECT count(*) > 0 AS found
  FROM (SELECT DISTINCT voivodeship, voivodeship_en FROM tender_radar_gold.tenders.tender_lots) AS v
  CROSS JOIN args AS a
  WHERE translate(lower(v.voivodeship), 'ąćęłńóśźż', 'acelnoszz') LIKE concat(a.region, '%')
    OR lower(v.voivodeship_en) LIKE concat(a.region, '%')
),
checks AS (
  SELECT
    a.*,
    CASE
      WHEN a.fmt NOT IN ('concise', 'detailed') THEN
        concat('response_format must be concise or detailed, not ', tenders_find.response_format, '.')
      WHEN a.sort_key NOT IN ('fit', 'deadline', 'value', 'newest') THEN
        concat('sort_by must be fit, deadline, value or newest, not ', tenders_find.sort_by, '.')
      WHEN a.status_key NOT IN ('open', 'any') THEN
        concat('status must be open or any, not ', tenders_find.status, '.')
      WHEN a.fit_key IS NOT NULL AND a.fit_key NOT IN ('strong', 'possible', 'weak') THEN
        concat('min_fit must be strong, possible or weak, not ', tenders_find.min_fit, '.')
      WHEN a.page_no < 1 THEN 'page starts at 1.'
      WHEN a.cpv_list IS NOT NULL AND NOT a.cpv_list RLIKE '^[0-9]{2,8}(,[0-9]{2,8})*$' THEN
        concat('cpv takes CPV code prefixes of 2 to 8 digits separated by commas, for example 72 or 72,48, not ', tenders_find.cpv, '.')
      WHEN tenders_find.min_value_pln > tenders_find.max_value_pln THEN 'min_value_pln is above max_value_pln.'
      WHEN tenders_find.deadline_from > tenders_find.deadline_to THEN 'deadline_from is after deadline_to.'
      WHEN a.region IS NOT NULL AND NOT k.found THEN
        concat('No voivodeship starts with ', tenders_find.voivodeship, '. Use a Polish or English name, for example Slaskie or Silesian, Mazowieckie or Masovian.')
    END AS error
  FROM args AS a
  CROSS JOIN known_region AS k
),
tenders AS (
  SELECT
    l.publication_number,
    first(l.notice_title) AS title,
    first(concat_ws(', ', l.buyer_name, l.buyer_city)) AS buyer,
    first(l.voivodeship) AS voivodeship,
    first(translate(lower(l.voivodeship), 'ąćęłńóśźż', 'acelnoszz')) AS region_pl,
    first(lower(l.voivodeship_en)) AS region_en,
    first(translate(lower(l.buyer_name), 'ąćęłńóśźż', 'acelnoszz')) AS buyer_folded,
    regexp_replace(translate(lower(concat_ws(' ',
      first(l.notice_title), concat_ws(' ', collect_list(l.lot_title)), first(l.buyer_name), first(l.buyer_reference),
      l.publication_number, array_join(first(l.earlier_versions), ' ')
    )), 'ąćęłńóśźż', 'acelnoszz'), '\\s+', ' ') AS search_text,
    min(l.deadline) AS deadline,
    sum(l.estimated_value_pln) FILTER (WHERE l.estimate_status = 'ok') AS estimated_value_pln,
    CAST(count(*) AS INT) AS lots,
    collect_set(l.main_cpv) AS cpvs,
    min_by(concat_ws(' ', l.main_cpv, l.cpv_division_name), l.lot_id) AS main_cpv,
    first(l.procedure_type) AS procedure_type,
    first(l.ted_url) AS ted_url,
    first(l.documents_url) AS documents_url,
    max(l.publication_date) AS published
  FROM tender_radar_gold.tenders.tender_lots AS l
  CROSS JOIN checks AS c
  WHERE c.error IS NULL AND (c.status_key = 'any' OR l.is_open)
  GROUP BY l.publication_number
),
matches AS (
  SELECT
    t.*,
    f.fit,
    f.fit_score,
    f.reason AS fit_reason,
    coalesce(instr(t.search_text, c.phrase) > 0, false) AS phrase_match,
    c.sort_key,
    c.status_key,
    c.fmt,
    c.page_no
  FROM tenders AS t
  CROSS JOIN checks AS c
  LEFT JOIN tender_radar_gold.tenders.fit_scores AS f ON f.publication_number = t.publication_number
  WHERE forall(c.words, w -> instr(t.search_text, w) > 0)
    AND (c.cpv_list IS NULL OR exists(split(c.cpv_list, ','), p -> exists(t.cpvs, x -> startswith(x, p))))
    AND (c.region IS NULL OR t.region_pl LIKE concat(c.region, '%') OR t.region_en LIKE concat(c.region, '%'))
    AND (c.buyer_part IS NULL OR instr(t.buyer_folded, c.buyer_part) > 0)
    AND (tenders_find.min_value_pln IS NULL OR t.estimated_value_pln >= tenders_find.min_value_pln)
    AND (tenders_find.max_value_pln IS NULL OR t.estimated_value_pln <= tenders_find.max_value_pln)
    AND (tenders_find.deadline_from IS NULL OR t.deadline >= CAST(tenders_find.deadline_from AS TIMESTAMP))
    AND (tenders_find.deadline_to IS NULL OR t.deadline < CAST(date_add(tenders_find.deadline_to, 1) AS TIMESTAMP))
    AND (tenders_find.published_from IS NULL OR t.published >= tenders_find.published_from)
    AND (c.fit_key IS NULL OR f.fit_score >= CASE c.fit_key WHEN 'strong' THEN 3 WHEN 'possible' THEN 2 ELSE 1 END)
),
ranked AS (
  SELECT
    m.*,
    CAST(row_number() OVER (ORDER BY
      CASE WHEN m.phrase_match THEN 0 ELSE 1 END,
      CASE WHEN m.sort_key = 'fit' THEN coalesce(m.fit_score, -1) END DESC,
      CASE WHEN m.sort_key = 'value' THEN m.estimated_value_pln END DESC NULLS LAST,
      CASE WHEN m.sort_key = 'newest' THEN m.published END DESC,
      CASE WHEN m.sort_key = 'deadline' OR m.status_key = 'open' THEN m.deadline END ASC NULLS LAST,
      m.published DESC,
      m.publication_number ASC
    ) AS INT) AS rank,
    CAST(count(*) OVER () AS INT) AS total_matches
  FROM matches AS m
)
SELECT
  r.rank,
  r.publication_number AS tender_id,
  r.title,
  r.buyer,
  r.voivodeship,
  r.deadline,
  CAST(r.estimated_value_pln AS DECIMAL(20,2)) AS estimated_value_pln,
  r.lots,
  r.fit,
  CASE WHEN r.fmt = 'detailed' THEN r.fit_reason END AS fit_reason,
  CASE WHEN r.fmt = 'detailed' THEN r.main_cpv END AS main_cpv,
  CASE WHEN r.fmt = 'detailed' THEN r.procedure_type END AS procedure_type,
  r.ted_url,
  CASE WHEN r.fmt = 'detailed' THEN r.documents_url END AS documents_url,
  r.total_matches,
  CASE
    WHEN r.rank = least(r.page_no * 10, r.total_matches) AND r.total_matches > r.page_no * 10 THEN
      concat('Tenders ', (r.page_no - 1) * 10 + 1, ' to ', r.page_no * 10, ' of ', r.total_matches,
        '. For more, call again with page ', r.page_no + 1, '.')
    WHEN r.rank = r.total_matches AND r.total_matches = 1 THEN 'The one matching tender is shown.'
    WHEN r.rank = r.total_matches THEN
      concat('All ', r.total_matches, ' matching tenders shown.')
  END AS message
FROM ranked AS r
WHERE r.rank > (r.page_no - 1) * 10 AND r.rank <= r.page_no * 10
UNION ALL
SELECT
  CAST(NULL AS INT), CAST(NULL AS STRING), CAST(NULL AS STRING), CAST(NULL AS STRING),
  CAST(NULL AS STRING), CAST(NULL AS TIMESTAMP), CAST(NULL AS DECIMAL(20,2)), CAST(NULL AS INT),
  CAST(NULL AS STRING), CAST(NULL AS STRING), CAST(NULL AS STRING), CAST(NULL AS STRING),
  CAST(NULL AS STRING), CAST(NULL AS STRING),
  CAST(coalesce(n.total, 0) AS INT),
  CASE
    WHEN c.error IS NOT NULL THEN c.error
    WHEN coalesce(n.total, 0) = 0 THEN
      concat('No ', CASE WHEN c.status_key = 'open' THEN 'open ' ELSE '' END,
        'tender matches these filters. Loosen one: fewer keywords or a shorter stem, a shorter CPV prefix, no value filter (most notices publish no estimate)',
        CASE WHEN c.status_key = 'open' THEN ', or status any to include closed tenders' ELSE '' END,
        CASE WHEN c.fit_key IS NOT NULL THEN ', or no min_fit (only open tenders of CPV 72 and 48 have a fit)' ELSE '' END,
        '.')
    ELSE concat('Page ', c.page_no, ' is past the last page, ', CAST(ceil(n.total / 10.0) AS INT),
      ' (', n.total, ' matching tenders).')
  END
FROM checks AS c
LEFT JOIN (SELECT count(*) AS total FROM matches) AS n ON TRUE
WHERE c.error IS NOT NULL
  OR coalesce(n.total, 0) = 0
  OR (c.page_no - 1) * 10 >= n.total;
