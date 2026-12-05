-- The Domain's assets (build plan 2.5, DR-20). Runs after the metric views in the job
-- tender-radar-semantics, so every run tags again the views it has just replaced: CREATE OR
-- REPLACE VIEW drops a view's tags. An asset joins the Domain by carrying the governed tag
-- public_procurement, which scripts/setup_semantics.py creates once, with the Domain, before
-- this job first runs. tender-radar-ci created the tag, so it may assign it. In the Domain:
-- the two metric views and the public gold tables.
SET TAG ON TABLE tender_radar_gold.tenders.mv_tenders `public_procurement`;
SET TAG ON TABLE tender_radar_gold.tenders.mv_awards `public_procurement`;
SET TAG ON TABLE tender_radar_gold.tenders.tender_lots `public_procurement`;
SET TAG ON TABLE tender_radar_gold.tenders.awarded_lots `public_procurement`;
SET TAG ON TABLE tender_radar_gold.tenders.open_tenders `public_procurement`;
SET TAG ON TABLE tender_radar_gold.tenders.buyer_spend `public_procurement`;
SET TAG ON TABLE tender_radar_gold.tenders.fx_rates `public_procurement`;
