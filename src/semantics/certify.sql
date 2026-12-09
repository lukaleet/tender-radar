-- Certification of the semantic layer (build plan 2.5, DR-20): the two metric views and the
-- gold tables they read. Run by the job tender-radar-certify, which tender-radar-semantics
-- starts after it replaces the views, because CREATE OR REPLACE VIEW drops their tags.
-- Applying the system tag needs the ASSIGN permission on the governed tag
-- system.certification_status: the owner holds it and tender-radar-ci does not, even on
-- objects it owns, so that job runs as the owner (2.5d).
SET TAG ON TABLE tender_radar_gold.tenders.mv_tenders `system.certification_status` = `certified`;
SET TAG ON TABLE tender_radar_gold.tenders.mv_awards `system.certification_status` = `certified`;
SET TAG ON TABLE tender_radar_gold.tenders.tender_lots `system.certification_status` = `certified`;
SET TAG ON TABLE tender_radar_gold.tenders.awarded_lots `system.certification_status` = `certified`;
