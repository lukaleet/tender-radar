-- Metric view over every lot of every Polish TED tender, open or closed (build plan 2.5,
-- DR-19). Every number about tenders that Genie, the dashboard or the agent reports comes
-- from here, through MEASURE(). Applied by the job tender-radar-semantics (resources/
-- semantics_job.yml) as tender-radar-ci, because metric views are not a bundle resource. The
-- catalog is written out because a SQL file task cannot put a parameter inside the YAML. The
-- task splits the file at every semicolon, in comments and inside the YAML too, so the only
-- one is at the end.
CREATE OR REPLACE VIEW tender_radar_gold.tenders.mv_tenders
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
source: tender_radar_gold.tenders.tender_lots
comment: >-
  Tenders (contract notices) of Polish buyers on TED since January 2024, one row per lot.
  TED covers tenders above the EU thresholds and some voluntary ones. Polish below-threshold
  tenders are published nationally and are not here. Estimated value is what the buyer
  expected to pay, as published, and is not spend: for awarded value use mv_awards. Some
  published estimates are publisher errors (one test notice alone states 5.5 trillion PLN),
  so value measures count only plausible estimates. Tenders led by a buyer seated abroad
  (EU bodies, OCRE, foreign companies), which TED lists under Poland because a Polish buyer
  joins them, count in Tenders and Lots but not in value measures. Estimates left out says
  how many lots with an estimate value measures leave out. Give that count with every sum.
dimensions:
  - name: Voivodeship
    expr: voivodeship
    comment: Voivodeship (province) of the lead buyer, in Polish, for example Śląskie or Mazowieckie
    synonyms: [region, province, województwo, wojewodztwo]
  - name: Voivodeship (English)
    expr: voivodeship_en
    comment: The voivodeship in English, for example Silesian or Masovian
    synonyms: [region in English, province name]
  - name: Buyer
    expr: buyer_label
    comment: The lead buyer (contracting authority) as one organisation, whichever of its registration numbers and spellings a notice gives, named as it most often names itself, with its city added when another buyer has the same name. Units of one organisation under one tax number (NIP), such as regional offices, are one buyer
    synonyms: [contracting authority, zamawiający, zamawiajacy, buyer name]
  - name: Buyer group
    expr: buyer_group
    comment: Central government, Regional authority, Local authority, Body governed by public law, Public undertaking, Subsidised organisation, International or Other
    synonyms: [buyer type, type of buyer, authority type]
  - name: Buyer legal type
    expr: buyer_type
    comment: The eForms buyer legal type in words, for example Local authority
  - name: CPV division
    expr: cpv_division
    comment: First two digits of the lot's main CPV code, for example 72 for IT services or 48 for software
    synonyms: [CPV, CPV code division, dział CPV, sector]
  - name: CPV division name
    expr: cpv_division_name
    comment: Name of the CPV division, for example IT services consulting, software development, Internet and support
    synonyms: [category, sector name, what is bought]
  - name: Contract nature
    expr: contract_nature
    comment: Lowercase code. services (usługi), supplies (dostawy) or works (roboty budowlane)
    synonyms: [contract type, rodzaj zamówienia]
  - name: Procedure type
    expr: procedure_type
    comment: eForms procedure type code. open is przetarg nieograniczony (open procedure), restricted is przetarg ograniczony, neg-w-call is negocjacje z ogłoszeniem (negotiation with a call), neg-wo-call is negocjacje bez ogłoszenia or zamówienie z wolnej ręki (negotiated without a call, only in award notices), comp-dial is dialog konkurencyjny, innovation is partnerstwo innowacyjne, oth-single and oth-mult are other procedures
    synonyms: [procedure, tryb]
  - name: Status
    expr: "CASE WHEN is_open THEN 'open' ELSE 'closed' END"
    comment: open when the deadline is still ahead and the procedure has no result yet, as of the last daily update
    synonyms: [open or closed, otwarty]
  - name: Publication month
    expr: "DATE_TRUNC('MONTH', publication_date)"
    comment: Month the contract notice was published on TED
    synonyms: [month published, notice month]
  - name: Publication year
    expr: YEAR(publication_date)
    comment: Year the contract notice was published on TED
  - name: Deadline date
    expr: CAST(deadline AS DATE)
    comment: Day of the deadline for tenders, or for requests to participate in two-stage procedures (UTC)
    synonyms: [closing date, due date, termin składania ofert]
  - name: Framework agreement
    expr: "CASE WHEN framework THEN 'yes' ELSE 'no' END"
    comment: yes when the lot is a framework agreement
    synonyms: [umowa ramowa]
  - name: EU funded
    expr: "CASE WHEN eu_funded THEN 'yes' ELSE 'no' END"
    comment: yes when EU funds finance the lot
  - name: Estimate status
    expr: estimate_status
    comment: ok (counted in the value measures unless the tender is led from abroad), implausible (above 1.25 times the procedure estimate, or a review rejected it), unreviewed (over 100 million PLN, waiting for a verdict) or no value
  - name: Led from abroad
    expr: "CASE WHEN led_from_abroad THEN 'yes' ELSE 'no' END"
    comment: yes when the lead buyer is seated outside Poland, for example an EU body in Brussels or OCRE, and TED lists the tender under Poland because a Polish buyer joins it. Value measures leave these lots out
    synonyms: [foreign buyer, foreign-led, joint procurement led abroad]
measures:
  - name: Tenders
    expr: COUNT(DISTINCT publication_number)
    comment: Number of tenders (contract notices). A tender can have several lots
    synonyms: [number of tenders, tender count, przetargi, notices]
  - name: Lots
    expr: COUNT(1)
    comment: Number of lots
    synonyms: [lot count, części]
  - name: Open lots
    expr: COUNT(1) FILTER (WHERE is_open)
    comment: Lots still open for bids as of the last daily update
  - name: Lots with an estimate
    expr: COUNT(estimated_value_pln)
    comment: Lots whose estimated value is published, plausible or not. Most notices give none, so value measures cover these lots only
  - name: Estimates left out
    expr: "COUNT(1) FILTER (WHERE estimate_status IN ('implausible', 'unreviewed') OR (estimate_status = 'ok' AND led_from_abroad))"
    comment: Lots with a published estimate that the value measures leave out, as implausible, not yet reviewed, or of a tender led from abroad. Say this number with every sum
    synonyms: [excluded estimates, implausible estimates]
  - name: Estimated value (PLN)
    expr: "SUM(estimated_value_pln) FILTER (WHERE estimate_status = 'ok' AND NOT led_from_abroad)"
    comment: Sum of plausible published estimated values of tenders led from Poland, in Polish zloty at the ECB rate of the publication date, without VAT. Not spend. Lots without an estimate add nothing, and Estimates left out are not counted
    synonyms: [estimated value, expected value, wartość szacunkowa]
    format:
      type: currency
      currency_code: PLN
      abbreviation: compact
  - name: Estimated value (EUR)
    expr: "SUM(estimated_value_eur) FILTER (WHERE estimate_status = 'ok' AND NOT led_from_abroad)"
    comment: Sum of plausible published estimated values of tenders led from Poland, in euros, without VAT
    format:
      type: currency
      currency_code: EUR
      abbreviation: compact
  - name: Open estimated value (PLN)
    expr: "SUM(estimated_value_pln) FILTER (WHERE is_open AND estimate_status = 'ok' AND NOT led_from_abroad)"
    comment: Plausible estimated value of the lots still open, in Polish zloty
    synonyms: [open value, value of open tenders]
    format:
      type: currency
      currency_code: PLN
      abbreviation: compact
  - name: Average estimated value (PLN)
    expr: "AVG(estimated_value_pln) FILTER (WHERE estimate_status = 'ok' AND NOT led_from_abroad)"
    comment: Average plausible estimated value of the lots that publish one, in Polish zloty
    format:
      type: currency
      currency_code: PLN
      abbreviation: compact
  - name: Median estimated value (PLN)
    expr: "MEDIAN(estimated_value_pln) FILTER (WHERE estimate_status = 'ok' AND NOT led_from_abroad)"
    comment: Median plausible estimated value of the lots that publish one, in Polish zloty
    format:
      type: currency
      currency_code: PLN
      abbreviation: compact
$$;
