-- tenders_get: the agent's and the Genie Agent's tool for reading one tender (build plan 2.7,
-- DR-23, DR-64). A SQL table function in tender_radar_gold.agent, whose COMMENT is the tool
-- description. It returns rows of text in a long format (part, lot_id, name, content), so the
-- requirements extracted from procurement documents can join as another part (2.2) without
-- changing the signature. Without sections it returns the overview, the fit, the lots and
-- the list of sections with their sizes, and the agent asks again for the text it needs.
-- Wrong arguments return one message row that says what to change. Parameters are written
-- as tenders_get.<name>. The SQL file task splits files at every semicolon, so this file has
-- one, at the end.
CREATE OR REPLACE FUNCTION tender_radar_gold.agent.tenders_get(
  tender_id STRING COMMENT 'TED publication number, as tenders_find returns it, for example 833977-2026. The number of an earlier version that a change notice replaced also works',
  sections STRING DEFAULT NULL COMMENT 'Names of the sections whose text to return, separated by commas, or all. Leave it empty first: the answer lists the sections with their sizes. For the whole tender: notice, notice_note, procedure, exclusion_grounds, justification, change, modification. For each lot: lot, lot_note, selection_criteria (conditions for taking part such as turnover, references, staff), award_criteria (how bids are scored), contract_conditions, guarantee (bid deposit), options, payment_terms. Example: selection_criteria,guarantee',
  lot STRING DEFAULT NULL COMMENT 'One lot ID, for example LOT-0002, to return only that lot and its sections',
  response_format STRING DEFAULT 'concise' COMMENT 'concise (default): each section cut at 2,000 characters and at most 20 lots. detailed: each section up to 20,000 characters and every lot'
)
RETURNS TABLE (
  tender_id STRING COMMENT 'TED publication number of the tender',
  part STRING COMMENT 'What the row holds: overview, fit, lot, sections (the list of sections and sizes), section (the text of one section) or message',
  lot_id STRING COMMENT 'The lot the row is about, null for the whole tender',
  name STRING COMMENT 'For a lot its title, for a section its name, for fit the level',
  content STRING COMMENT 'The text of the row'
)
COMMENT 'Get one Polish TED tender by its tender_id (from tenders_find): an overview with title, buyer, buyer reference, procedure, deadline, estimated value and links, the fit with the company and why, its lots, and the text of the notice sections you ask for. First call it without sections, which lists the sections and their sizes, then call again with only the sections you need, for example selection_criteria for the conditions for taking part, guarantee for the bid deposit, award_criteria for how bids are scored. The text is the notice as published, mostly in Polish. The procurement documents (SWZ) at the documents link often hold more detail than the notice. Quote the section you rely on and cite the tender_id with the TED link'
RETURN
WITH args AS (
  SELECT
    trim(tenders_get.tender_id) AS id,
    upper(trim(tenders_get.lot)) AS lot_key,
    lower(trim(coalesce(tenders_get.response_format, 'concise'))) AS fmt,
    filter(split(lower(regexp_replace(coalesce(tenders_get.sections, ''), '\\s', '')), ','), x -> x <> '') AS requested,
    array(
      'notice', 'notice_note', 'procedure', 'exclusion_grounds', 'justification', 'change', 'modification',
      'lot', 'lot_note', 'selection_criteria', 'award_criteria', 'contract_conditions', 'guarantee',
      'options', 'payment_terms'
    ) AS known
),
version AS (
  -- A change notice replaces the notice it changes, so an earlier TED number leads to the
  -- current version of the same tender.
  SELECT max_by(l.publication_number, l.publication_date) AS current_id
  FROM tender_radar_gold.tenders.tender_lots AS l
  CROSS JOIN args AS a
  WHERE l.publication_number = a.id OR array_contains(l.earlier_versions, a.id)
),
lots AS (
  SELECT
    l.publication_number, l.lot_id, l.lot_title, l.notice_title, l.buyer_reference, l.buyer_name,
    l.buyer_city, l.voivodeship, l.buyer_type, l.procedure_type, l.contract_nature, l.main_cpv,
    l.cpv_division_name, l.publication_date, l.deadline, l.deadline_kind, l.is_open, l.has_result,
    l.estimated_value_pln, l.estimate_status, l.duration_value, l.duration_unit, l.framework,
    l.eu_funded, l.ted_url, l.documents_url, a.lot_key
  FROM tender_radar_gold.tenders.tender_lots AS l
  CROSS JOIN args AS a
  CROSS JOIN version AS v
  WHERE l.publication_number = v.current_id
),
tender AS (
  SELECT
    first(notice_title) AS title,
    first(buyer_reference) AS buyer_reference,
    first(concat_ws(', ', buyer_name, buyer_city)) AS buyer,
    first(voivodeship) AS voivodeship,
    first(buyer_type) AS buyer_type,
    first(procedure_type) AS procedure_type,
    first(contract_nature) AS contract_nature,
    first(publication_date) AS published,
    min(deadline) AS deadline,
    first(deadline_kind) AS deadline_kind,
    bool_or(is_open) AS is_open,
    bool_or(has_result) AS has_result,
    sum(estimated_value_pln) FILTER (WHERE estimate_status = 'ok') AS estimate,
    count_if(estimate_status = 'ok') AS lots_with_estimate,
    count(*) AS lot_total,
    first(ted_url) AS ted_url,
    first(documents_url) AS documents_url,
    array_join(slice(array_sort(collect_list(lot_id)), 1, 30), ', ') AS lot_ids,
    count_if(upper(lot_id) = lot_key) AS lot_matches
  FROM lots
),
checks AS (
  SELECT
    a.*,
    t.*,
    coalesce(v.current_id, a.id) AS tid,
    CASE
      WHEN a.id IS NULL OR NOT a.id RLIKE '^[0-9]{1,8}-[0-9]{4}$' THEN
        'tender_id must be a TED publication number such as 833977-2026. Find one with tenders_find.'
      WHEN a.fmt NOT IN ('concise', 'detailed') THEN
        concat('response_format must be concise or detailed, not ', tenders_get.response_format, '.')
      WHEN size(filter(a.requested, x -> x <> 'all' AND NOT array_contains(a.known, x))) > 0 THEN
        concat('Unknown section name: ',
          array_join(filter(a.requested, x -> x <> 'all' AND NOT array_contains(a.known, x)), ', '),
          '. Use ', array_join(a.known, ', '), ', or all.')
      WHEN coalesce(t.lot_total, 0) = 0 THEN
        concat('No contract notice ', a.id, ' in Tender Radar. It may be a result notice or another kind of notice: find the tender with tenders_find by its title or buyer reference.')
      WHEN a.lot_key IS NOT NULL AND t.lot_matches = 0 THEN
        concat('Tender ', v.current_id, ' has no lot ', tenders_get.lot, '. Its lots: ', t.lot_ids, '.')
    END AS error
  FROM args AS a
  CROSS JOIN tender AS t
  CROSS JOIN version AS v
),
shown_lots AS (
  SELECT
    l.*,
    row_number() OVER (ORDER BY l.lot_id) AS lot_no
  FROM lots AS l
  CROSS JOIN checks AS c
  WHERE c.error IS NULL AND (c.lot_key IS NULL OR upper(l.lot_id) = c.lot_key)
  QUALIFY c.fmt = 'detailed' OR row_number() OVER (ORDER BY l.lot_id) <= 20
),
tender_text AS (
  SELECT s.publication_number, s.lot_id, s.section, s.position, s.title, s.text, s.chars
  FROM tender_radar_gold.tenders.tender_sections AS s
  CROSS JOIN checks AS c
  WHERE s.publication_number = c.tid
    AND c.error IS NULL
    AND (c.lot_key IS NULL OR s.lot_id IS NULL OR upper(s.lot_id) = c.lot_key)
),
section_list AS (
  SELECT
    count(*) AS n,
    array_join(transform(array_sort(collect_list(struct(z.k, z.section, z.lots, z.chars))),
      x -> concat(x.section, ' (',
        CASE WHEN x.lots > 0 THEN concat(CAST(x.lots AS STRING), CASE WHEN x.lots = 1 THEN ' lot, ' ELSE ' lots, ' END) ELSE '' END,
        format_number(x.chars, 0), ' characters)')
    ), ', ') AS list
  FROM (
    SELECT array_position(a.known, t.section) AS k, t.section, count(DISTINCT t.lot_id) AS lots, sum(t.chars) AS chars
    FROM tender_text AS t
    CROSS JOIN args AS a
    GROUP BY a.known, t.section
  ) AS z
),
present AS (
  SELECT collect_set(section) AS have FROM tender_text
),
out_rows AS (
  SELECT 1 AS block, '' AS lot_order, 0 AS item, c.tid AS tender_id, 'message' AS part,
    CAST(NULL AS STRING) AS lot_id, 'error' AS name, c.error AS content
  FROM checks AS c
  WHERE c.error IS NOT NULL
  UNION ALL
  SELECT 0, '', 0, c.tid, 'message', NULL, 'later version',
    concat(c.id, ' is an earlier version of this tender: change notice ', c.tid,
      ' replaced it. The rows below are the current version, ', c.tid, ', so cite that number.')
  FROM checks AS c
  WHERE c.error IS NULL AND c.tid <> c.id
  UNION ALL
  SELECT 1, '', 0, c.tid, 'overview', NULL, c.title,
    concat_ws('\n',
      concat('Title: ', c.title),
      concat('Buyer: ', c.buyer, ' (', coalesce(c.voivodeship, 'voivodeship unknown'), '), ', c.buyer_type),
      concat('Buyer reference: ', c.buyer_reference),
      concat('Procedure: ', c.procedure_type, ', ', c.contract_nature),
      concat('Published: ', CAST(c.published AS STRING), '. Deadline for ', c.deadline_kind, ': ',
        date_format(c.deadline, 'yyyy-MM-dd HH:mm'), ' UTC'),
      concat('Status: ', CASE WHEN c.is_open THEN 'open, taking bids' WHEN c.has_result THEN 'closed, result published' ELSE 'closed' END),
      CASE
        WHEN c.estimate IS NULL THEN 'Estimated value: not published'
        ELSE concat('Estimated value: ', format_number(c.estimate, 0), ' PLN without VAT',
          CASE WHEN c.lots_with_estimate < c.lot_total
            THEN concat(', from ', CAST(c.lots_with_estimate AS STRING), ' of ', CAST(c.lot_total AS STRING), ' lots') ELSE '' END)
      END,
      concat('Lots: ', CAST(c.lot_total AS STRING)),
      concat('TED: ', c.ted_url),
      concat('Documents: ', c.documents_url)
    )
  FROM checks AS c
  WHERE c.error IS NULL
  UNION ALL
  SELECT 2, '', 0, c.tid, 'fit', NULL, coalesce(f.fit, 'not scored'),
    CASE
      WHEN f.fit IS NULL THEN 'Not scored: only open tenders of CPV divisions 72 and 48 get a fit.'
      ELSE concat(regexp_replace(trim(f.reason), '([^.!?])$', '$1.'),
        ' Blockers the notice states: ', CASE WHEN size(f.blockers) = 0 THEN 'none' ELSE array_join(f.blockers, ', ') END, '.',
        ' Matching lots: ', CASE WHEN size(f.matching_lots) = 0 THEN 'none' ELSE array_join(f.matching_lots, ', ') END, '.',
        ' The notice ', CASE WHEN f.conditions_stated THEN 'states' ELSE 'does not state' END, ' conditions for taking part.',
        ' Judged by a model from the notice text on ', CAST(CAST(f.scored_at AS DATE) AS STRING),
        ', not from the procurement documents.')
    END
  FROM checks AS c
  LEFT JOIN tender_radar_gold.tenders.fit_scores AS f ON f.publication_number = c.tid
  WHERE c.error IS NULL
  UNION ALL
  SELECT 3, l.lot_id, 0, l.publication_number, 'lot', l.lot_id, coalesce(l.lot_title, l.notice_title),
    concat_ws(' | ',
      concat('CPV ', l.main_cpv, ' ', l.cpv_division_name),
      CASE l.estimate_status
        WHEN 'ok' THEN concat('estimate ', format_number(l.estimated_value_pln, 0), ' PLN without VAT')
        WHEN 'no value' THEN 'no estimate published'
        ELSE concat('estimate published but ', l.estimate_status, ', left out of sums')
      END,
      CASE WHEN l.duration_value IS NOT NULL THEN concat('duration ',
        regexp_replace(CAST(l.duration_value AS STRING), '\\.?0+$', ''), ' ', lower(l.duration_unit),
        CASE WHEN l.duration_value = 1 THEN '' ELSE 's' END) END,
      CASE WHEN l.framework THEN 'framework agreement' END,
      CASE WHEN l.eu_funded THEN 'EU funded' END,
      concat('deadline ', date_format(l.deadline, 'yyyy-MM-dd HH:mm'), ' UTC')
    )
  FROM shown_lots AS l
  UNION ALL
  SELECT 4, '', 0, c.tid, 'message', NULL, 'more lots',
    concat('Lots 21 to ', CAST(c.lot_total AS STRING), ' are not listed. Ask for one with lot, or for all with response_format detailed.')
  FROM checks AS c
  WHERE c.error IS NULL AND c.fmt = 'concise' AND c.lot_key IS NULL AND c.lot_total > 20
  UNION ALL
  SELECT 5, '', 0, c.tid, 'sections', NULL, 'available',
    concat('Sections: ', CASE WHEN sl.n = 0 THEN 'none' ELSE sl.list END,
      '. Call again with sections set to the ones you need, separated by commas.')
  FROM checks AS c
  CROSS JOIN section_list AS sl
  WHERE c.error IS NULL
  UNION ALL
  SELECT 6, coalesce(s.lot_id, ''), array_position(c.known, s.section) * 1000 + s.position, s.publication_number,
    'section', s.lot_id, s.section,
    CASE
      WHEN s.chars <= CASE WHEN c.fmt = 'detailed' THEN 20000 ELSE 2000 END THEN s.text
      ELSE concat(left(s.text, CASE WHEN c.fmt = 'detailed' THEN 20000 ELSE 2000 END),
        ' [cut at ', CASE WHEN c.fmt = 'detailed' THEN '20,000' ELSE '2,000' END, ' of ', format_number(s.chars, 0), ' characters',
        CASE WHEN c.fmt = 'concise' THEN ', response_format detailed returns up to 20,000' ELSE '' END, ']')
    END
  FROM tender_text AS s
  CROSS JOIN checks AS c
  WHERE (array_contains(c.requested, 'all') OR array_contains(c.requested, s.section))
    AND (s.lot_id IS NULL OR c.fmt = 'detailed' OR c.lot_key IS NOT NULL
      OR s.lot_id IN (SELECT lot_id FROM shown_lots))
  UNION ALL
  SELECT 7, '', 0, c.tid, 'message', NULL, 'missing sections',
    concat('This notice has none of these sections: ',
      array_join(filter(c.requested, x -> x <> 'all' AND NOT array_contains(p.have, x)), ', '),
      '. Other sections may hold the same, for example lot_note or notice_note, and the procurement documents often do: ',
      coalesce(c.documents_url, c.ted_url), '.')
  FROM checks AS c
  CROSS JOIN present AS p
  WHERE c.error IS NULL AND size(filter(c.requested, x -> x <> 'all' AND NOT array_contains(p.have, x))) > 0
)
SELECT tender_id, part, lot_id, name, content
FROM out_rows
ORDER BY block, lot_order, item;
