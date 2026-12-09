-- The fit evaluation sample (build plan 2.6, DR-65): 10 notices for each fit level the scorer gave,
-- drawn at random from the notices scored with the first instructions by 6 December 2026, so the
-- precision of every level can be measured. It returns the notice numbers and the scorer's input
-- only, never its answer, so the labels are written blind. The hash of a fixed seed makes the draw
-- repeatable.
WITH latest AS (
  SELECT
    publication_number,
    max_by(struct(fit, input_text, profile_version, prompt_version, model), scored_at) AS a
  FROM tender_radar_silver.tenders.fit_score_log
  WHERE error IS NULL AND prompt_version = '7d6643dfe2fc' AND scored_at < TIMESTAMP '2026-12-07'
  GROUP BY publication_number
),
drawn AS (
  SELECT
    publication_number, a.input_text, a.profile_version, a.prompt_version, a.model,
    row_number() OVER (PARTITION BY a.fit ORDER BY sha2(concat('fit-eval-2026-12-06/', publication_number), 256)) AS n
  FROM latest
)
SELECT publication_number, profile_version, prompt_version, model, length(input_text) AS chars, input_text
FROM drawn
WHERE n <= 10
ORDER BY sha2(concat('order/', publication_number), 256)
