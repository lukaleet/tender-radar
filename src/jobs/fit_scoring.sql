-- Fit scoring (build plan 2.6, D4, DR-18, DR-63). Scores the open tenders of the target CPV
-- divisions (72 and 48, D6) against the company profile with ai_query, a fixed prompt and a
-- JSON schema, from the notice text in silver: the procurement documents come later (2.2).
-- Each run sends at most max_notices notices that have no score yet, newest first, and
-- appends every answer to silver fit_score_log, so each notice is paid for once. A notice
-- whose call failed is tried again in the next runs, three times at most. With rescore set to
-- true a run also rescores notices last scored with another profile, prompt or model: the
-- manual rescore all, run after the profile changes. Gold fit_scores is the latest good
-- score of each notice. The scores are not a MERGE target: a MERGE may read its source
-- twice, which would call the model twice.
-- Job parameters arrive as named markers (max_notices, rescore and model, see
-- resources/fit_scoring_job.yml). The SQL file task splits this file at every semicolon, in
-- comments and strings too, so semicolons end statements only (2.5c).

CREATE TABLE IF NOT EXISTS tender_radar_silver.tenders.fit_score_log (
  publication_number STRING NOT NULL COMMENT 'TED publication number of the scored notice',
  fit STRING COMMENT 'The answer: strong, possible, weak or none. Null when the call failed',
  reason STRING COMMENT 'One or two sentences on why, in English',
  matching_lots ARRAY<STRING> COMMENT 'Lot IDs whose scope fits the company',
  blockers ARRAY<STRING> COMMENT 'Conditions the notice states that the profile does not meet',
  conditions_stated BOOLEAN COMMENT 'Whether the notice states participation conditions (turnover, references, certificates, staff)',
  response STRING COMMENT 'The model answer as returned, JSON',
  error STRING COMMENT 'The ai_query error, or a note that the answer did not parse. Null for a good answer',
  input_text STRING COMMENT 'The notice text sent after the instructions and the profile, cut at 20,000 characters',
  profile_version STRING COMMENT 'profile_version of gold company_profile at the time',
  prompt_version STRING COMMENT 'First 12 hex digits of the SHA-256 of the instructions',
  model STRING COMMENT 'The model service called, for example system.ai.qwen35-122b-a10b',
  scored_at TIMESTAMP COMMENT 'When the run made its calls, the same for every row of one run'
)
COMMENT 'Every fit scoring answer, one row per notice and call, kept as history (DR-63). Gold fit_scores reads it';

CREATE OR REPLACE VIEW tender_radar_gold.tenders.fit_scores (
  publication_number COMMENT 'TED publication number of the notice',
  fit COMMENT 'How well the tender fits the company: strong (its kind of work, nothing in the notice rules out a bid alone), possible (fits, but a stated condition needs a partner or is not met, or only some lots fit), weak (mostly outside its work) or none',
  fit_score COMMENT 'fit as a number for sorting: 3 strong, 2 possible, 1 weak, 0 none',
  reason COMMENT 'One or two sentences on why, in English',
  matching_lots COMMENT 'Lot IDs whose scope fits the company',
  blockers COMMENT 'Conditions the notice states that the profile does not meet. Conditions only in the procurement documents are not judged',
  conditions_stated COMMENT 'Whether the notice states participation conditions. When false, read the procurement documents before deciding',
  profile_version COMMENT 'Version of the company profile the score was made with',
  prompt_version COMMENT 'Version of the scoring instructions',
  model COMMENT 'The model that scored it',
  scored_at COMMENT 'When it was scored'
)
COMMENT 'Fit of each scored open tender (CPV divisions 72 and 48) with the fictional company Radarek Software, judged by a model from the notice text: the latest good answer per notice from silver fit_score_log (DR-63). A score is a shortlist hint, not a bid decision'
AS SELECT
  publication_number,
  fit,
  CASE fit WHEN 'strong' THEN 3 WHEN 'possible' THEN 2 WHEN 'weak' THEN 1 ELSE 0 END AS fit_score,
  reason,
  matching_lots,
  blockers,
  conditions_stated,
  profile_version,
  prompt_version,
  model,
  scored_at
FROM tender_radar_silver.tenders.fit_score_log
WHERE error IS NULL
QUALIFY row_number() OVER (PARTITION BY publication_number ORDER BY scored_at DESC) = 1;

SELECT assert_true(
  count(*) = 1,
  'gold company_profile must hold exactly one row. Upload docs/company-profile.md to the bronze profile Volume and run the pipeline'
) AS profile_check
FROM tender_radar_gold.tenders.company_profile;

INSERT INTO tender_radar_silver.tenders.fit_score_log
WITH profile AS (
  SELECT profile_text, profile_version FROM tender_radar_gold.tenders.company_profile
),
prompt AS (
  SELECT instructions, left(sha2(instructions, 256), 12) AS prompt_version
  FROM (SELECT concat(
    'You judge whether a public tender fits one company, for a bid-or-no-bid shortlist. ',
    'Read the company profile and the tender notice below and answer in English, in the JSON format required.\n\n',
    'fit is one of:\n',
    '- strong: the scope is the kind of work the company does, as its profile describes it, and nothing the notice states rules out a bid alone.\n',
    '- possible: the scope fits, but a condition the notice states is not met or needs a partner (a reference, a certificate, staff, a value above what the company bids alone, the language), or only some lots fit.\n',
    '- weak: the scope is mostly outside what the company does, and only a small part is its kind of work.\n',
    '- none: outside what the company does, for example hardware supply only, on-site staffing or another field.\n\n',
    'The kind of work the company does is the work its profile names in its business and its references, not IT in general: a CPV code for software or IT services does not make a tender fit. ',
    'Unless the profile says the company does them, these are outside its work: reselling or renewing licences, subscriptions or vendor support for products of other makers, maintaining, developing or extending the commercial product of another maker (a named hospital, ERP or cloud system, for example), which needs the rights of that maker, security operations and security products, and infrastructure, servers, storage and networks and their service. Taking over a system built for the buyer is not the product of another maker. ',
    'A tender whose only software is licences or subscriptions supplied with hardware is none. ',
    'A partner or a consortium can make a fitting scope possible, but it never makes an outside scope possible.\n\n',
    'Rules: judge from the notice only. The procurement documents usually hold the detailed conditions and are not given here, so a condition the notice does not state is unknown, not a blocker. ',
    'blockers lists only conditions the notice states that the profile does not meet, each in a few words. ',
    'matching_lots lists the lot IDs whose scope fits (all lots when every lot fits, none when fit is none). ',
    'conditions_stated is true when the notice states participation conditions such as turnover, references, certificates or staff. ',
    'reason is one or two sentences a bid manager can act on.'
  ) AS instructions)
),
open_target AS (
  SELECT publication_number, max(publication_date) AS published
  FROM tender_radar_gold.tenders.open_tenders
  WHERE cpv_division IN ('72', '48')
  GROUP BY publication_number
),
history AS (
  SELECT
    publication_number,
    count_if(error IS NULL) AS answers,
    count_if(error IS NOT NULL) AS failures,
    max_by(struct(profile_version, prompt_version, model), scored_at) FILTER (WHERE error IS NULL) AS last_good
  FROM tender_radar_silver.tenders.fit_score_log
  GROUP BY publication_number
),
target AS (
  SELECT o.publication_number
  FROM open_target o
  CROSS JOIN profile p
  CROSS JOIN prompt q
  LEFT JOIN history h ON h.publication_number = o.publication_number
  WHERE (coalesce(h.answers, 0) = 0 AND coalesce(h.failures, 0) < 3)
    OR (:rescore = 'true' AND h.answers > 0 AND (
      h.last_good.profile_version <> p.profile_version
      OR h.last_good.prompt_version <> q.prompt_version
      OR h.last_good.model <> :model))
  ORDER BY o.published DESC, o.publication_number
  LIMIT CAST(:max_notices AS INT)
),
lots AS (
  SELECT t.publication_number,
    concat_ws('\n', transform(array_sort(collect_list(struct(t.lot_id, concat(
      '- Lot ', t.lot_id, ': ', coalesce(t.lot_title, t.notice_title),
      ' | CPV ', coalesce(t.main_cpv, '?'), ' (', coalesce(t.cpv_division_name, '?'), ')',
      CASE WHEN t.estimate_status = 'ok' THEN concat(' | estimate ', format_number(t.estimated_value_pln, 0), ' PLN without VAT') ELSE '' END,
      CASE WHEN t.framework THEN ' | framework agreement' ELSE '' END,
      CASE WHEN t.duration_value IS NOT NULL THEN concat(' | duration ', t.duration_value, ' ', t.duration_unit) ELSE '' END
    ) AS line))), x -> x.line)) AS lot_lines,
    first(t.notice_title) AS notice_title, first(t.buyer_name) AS buyer_name, first(t.buyer_type) AS buyer_type,
    first(t.voivodeship_en) AS voivodeship, first(t.procedure_type) AS procedure_type,
    first(t.contract_nature) AS contract_nature, min(t.deadline) AS deadline
  FROM tender_radar_gold.tenders.tender_lots t JOIN target USING (publication_number)
  GROUP BY t.publication_number
),
texts AS (
  SELECT s.publication_number,
    concat_ws('\n\n', transform(array_sort(collect_list(struct(
      CASE s.key WHEN 'notice' THEN 0 WHEN 'lot' THEN 1 WHEN 'selection_criteria' THEN 2 WHEN 'guarantee' THEN 3 ELSE 4 END AS k,
      coalesce(s.lot_id, '') AS lot, s.position AS pos,
      concat('[', s.key, CASE WHEN s.lot_id IS NOT NULL THEN concat(', lot ', s.lot_id) ELSE '' END, '] ',
        CASE WHEN length(s.text) > 3000 THEN concat(left(s.text, 3000), ' [cut]') ELSE s.text END) AS t))), x -> x.t)) AS body
  FROM tender_radar_silver.tenders.sections s JOIN target USING (publication_number)
  WHERE s.key IN ('notice', 'lot', 'selection_criteria', 'guarantee', 'options', 'lot_note', 'notice_note')
  GROUP BY s.publication_number
),
inputs AS (
  SELECT l.publication_number, left(concat(
    'Notice ', l.publication_number, ': ', l.notice_title,
    '\nBuyer: ', coalesce(l.buyer_name, '?'), ' (', coalesce(l.buyer_type, '?'), ', ', coalesce(l.voivodeship, '?'), ')',
    '\nProcedure: ', coalesce(l.procedure_type, '?'), ', contract: ', coalesce(l.contract_nature, '?'),
    ', deadline: ', coalesce(cast(l.deadline AS STRING), '?'),
    '\nLots:\n', l.lot_lines,
    '\n\nNotice text:\n', coalesce(x.body, '(none)')), 20000) AS notice_text
  FROM lots l LEFT JOIN texts x USING (publication_number)
),
answers AS (
  SELECT
    i.publication_number,
    i.notice_text,
    p.profile_version,
    q.prompt_version,
    ai_query(
      :model,
      concat(q.instructions, '\n\n# Company profile\n', p.profile_text, '\n\n# Tender notice\n', i.notice_text),
      responseFormat => '{"type": "json_schema", "json_schema": {"name": "fit", "strict": true, "schema": {"type": "object", "additionalProperties": false, "required": ["fit", "reason", "matching_lots", "blockers", "conditions_stated"], "properties": {"fit": {"type": "string", "enum": ["strong", "possible", "weak", "none"]}, "reason": {"type": "string"}, "matching_lots": {"type": "array", "items": {"type": "string"}}, "blockers": {"type": "array", "items": {"type": "string"}}, "conditions_stated": {"type": "boolean"}}}}}',
      modelParameters => named_struct('temperature', 0.0, 'max_tokens', 4000),
      failOnError => false
    ) AS r
  FROM inputs i
  CROSS JOIN profile p
  CROSS JOIN prompt q
),
parsed AS (
  SELECT
    a.*,
    from_json(a.r.result, 'STRUCT<fit STRING, reason STRING, matching_lots ARRAY<STRING>, blockers ARRAY<STRING>, conditions_stated BOOLEAN>') AS j
  FROM answers a
)
SELECT
  publication_number,
  j.fit,
  j.reason,
  j.matching_lots,
  j.blockers,
  j.conditions_stated,
  r.result AS response,
  coalesce(
    r.errorMessage,
    CASE WHEN j.fit IS NULL OR j.fit NOT IN ('strong', 'possible', 'weak', 'none') THEN 'the answer did not parse' END
  ) AS error,
  notice_text AS input_text,
  profile_version,
  prompt_version,
  :model AS model,
  current_timestamp() AS scored_at
FROM parsed;
