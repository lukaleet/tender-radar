-- The scorer's answers the fit labels are compared with (build plan 2.6, DR-65): the latest good
-- answer of the first instructions (7d6643dfe2fc) for every notice scored by 6 December 2026, the
-- population the sample (sample.sql) was drawn from. score.py reads them as answers.csv; the counts
-- per level weight the sample's strata. Only the level and the versions are exported: the reasons
-- stay in silver.
SELECT publication_number,
  max_by(fit, scored_at) AS fit,
  max_by(profile_version, scored_at) AS profile_version,
  max_by(prompt_version, scored_at) AS prompt_version,
  max_by(model, scored_at) AS model
FROM tender_radar_silver.tenders.fit_score_log
WHERE error IS NULL AND prompt_version = '7d6643dfe2fc' AND scored_at < TIMESTAMP '2026-12-07'
GROUP BY publication_number
ORDER BY publication_number
