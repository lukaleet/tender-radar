-- The held-out fit sample (build plan 2.6, DR-65): 20 notices drawn at random from those scored
-- with the first instructions by 6 December 2026 that are not in the first sample (sample.sql),
-- labelled blind after the second prompt was written and before it ran. The second prompt was
-- written from the first sample's errors, so only these notices can confirm it is better (DR-60).
-- Like sample.sql, it returns the scorer's input only, never an answer.
WITH latest AS (
  SELECT publication_number,
    max_by(struct(fit, input_text, profile_version, prompt_version, model), scored_at) AS a
  FROM tender_radar_silver.tenders.fit_score_log
  WHERE error IS NULL AND prompt_version = '7d6643dfe2fc' AND scored_at < TIMESTAMP '2026-12-07'
  GROUP BY publication_number
),
first_sample AS (
  SELECT publication_number,
    row_number() OVER (PARTITION BY a.fit ORDER BY sha2(concat('fit-eval-2026-12-06/', publication_number), 256)) AS n
  FROM latest
)
SELECT l.publication_number, l.a.profile_version, l.a.prompt_version, l.a.model,
  length(l.a.input_text) AS chars, l.a.input_text
FROM latest l
JOIN first_sample f ON f.publication_number = l.publication_number AND f.n > 10
ORDER BY sha2(concat('fit-holdout-2026-12-06/', l.publication_number), 256)
LIMIT 20
