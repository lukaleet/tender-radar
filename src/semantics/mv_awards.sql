-- Metric view over every lot won in a Polish TED result notice (build plan 2.5, DR-19,
-- DR-56). Awarded value counts plausible values only (value_status ok in awarded_lots) of
-- notices led from Poland (D36, DR-80), and the lots it leaves out are a measure of their
-- own, so every answer can say how many.
-- Applied by the job tender-radar-semantics as tender-radar-ci, like mv_tenders.
CREATE OR REPLACE VIEW tender_radar_gold.tenders.mv_awards
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
source: tender_radar_gold.tenders.awarded_lots
comment: >-
  Lots won in Polish TED result notices since January 2024, one row per lot. Spend means
  awarded value in TED result notices, without VAT. TED covers tenders above the EU
  thresholds, not Polish below-threshold ones. Some published values are publisher errors
  (a lost decimal point can turn 113,000 PLN into 11 billion), so Awarded value counts only
  lots whose value is plausible. Results led by a buyer seated abroad (EU bodies, OCRE,
  foreign companies), which TED lists under Poland because a Polish buyer joins them, count
  in Awarded lots but not in Awarded value. Lots left out says how many lots with a value
  it leaves out. Give that count, and the median, with every sum.
dimensions:
  - name: Voivodeship
    expr: voivodeship
    comment: Voivodeship (province) of the lead buyer, in Polish, for example Śląskie
    synonyms: [region, province, województwo, wojewodztwo]
  - name: Voivodeship (English)
    expr: voivodeship_en
    comment: The voivodeship in English, for example Silesian
  - name: Buyer
    expr: buyer_label
    comment: The lead buyer (contracting authority) as one organisation, whichever of its registration numbers and spellings a notice gives, named as it most often names itself, with its city added when another buyer has the same name. Units of one organisation under one tax number (NIP), such as regional offices, are one buyer
    synonyms: [contracting authority, zamawiający, zamawiajacy]
  - name: Buyer group
    expr: buyer_group
    comment: Central government, Regional authority, Local authority, Body governed by public law, Public undertaking, Subsidised organisation, International or Other
    synonyms: [buyer type, type of buyer]
  - name: CPV division
    expr: cpv_division
    comment: First two digits of the lot's main CPV code, for example 72 for IT services or 48 for software
    synonyms: [CPV, dział CPV, sector]
  - name: CPV division name
    expr: cpv_division_name
    comment: Name of the CPV division
    synonyms: [category, sector name]
  - name: Contract nature
    expr: contract_nature
    comment: Lowercase code. services (usługi), supplies (dostawy) or works (roboty budowlane)
  - name: Procedure type
    expr: procedure_type
    comment: eForms procedure type code. open is przetarg nieograniczony (open procedure), restricted is przetarg ograniczony, neg-w-call is negocjacje z ogłoszeniem (negotiation with a call), neg-wo-call is negocjacje bez ogłoszenia or zamówienie z wolnej ręki (negotiated without a call, only in award notices), comp-dial is dialog konkurencyjny, innovation is partnerstwo innowacyjne, oth-single and oth-mult are other procedures
  - name: Award month
    expr: "DATE_TRUNC('MONTH', publication_date)"
    comment: Month the result notice was published on TED
    synonyms: [month awarded, result month]
  - name: Award year
    expr: YEAR(publication_date)
    comment: Year the result notice was published on TED
    synonyms: [year]
  - name: Value status
    expr: value_status
    comment: ok (counted in Awarded value unless led from abroad), implausible (a rule or a review rejected it), unreviewed (over 1 billion PLN, or over 100 million PLN with nothing to check it against, waiting for a verdict) or no value
  - name: Led from abroad
    expr: "CASE WHEN led_from_abroad THEN 'yes' ELSE 'no' END"
    comment: yes when the lead buyer is seated outside Poland, for example an EU body in Brussels or OCRE, and TED lists the result under Poland because a Polish buyer joins it. Awarded value leaves these lots out
    synonyms: [foreign buyer, foreign-led, joint procurement led abroad]
  - name: Single bid
    expr: "CASE WHEN bids_received = 1 THEN 'yes' WHEN bids_received > 1 THEN 'no' END"
    comment: yes when the lot received exactly one tender, null when the count is not published
    synonyms: [one bidder, jedna oferta]
  - name: Won by an SME
    expr: "CASE WHEN sme_winner THEN 'yes' WHEN NOT sme_winner THEN 'no' END"
    comment: yes when at least one winner is a small or medium-sized enterprise, null when no winner states its size
    synonyms: [SME winner, MŚP]
  - name: Framework agreement
    expr: "CASE WHEN framework THEN 'yes' ELSE 'no' END"
    comment: yes when the lot is a framework agreement
  - name: Value basis
    expr: value_basis
    comment: tenders (the awarded value is the sum of the winning tenders) or framework maximum (the sum of a framework's offers exceeded its maximum value, which caps it)
measures:
  - name: Awarded lots
    expr: COUNT(1)
    comment: Number of lots won
    synonyms: [contracts awarded, awards, udzielone zamówienia]
  - name: Awarded value (PLN)
    expr: "SUM(awarded_value_pln) FILTER (WHERE value_status = 'ok' AND NOT led_from_abroad)"
    comment: Sum of plausible awarded values of results led from Poland, in Polish zloty at the ECB rate of the publication date, without VAT. Leaves out the lots counted in Lots left out and the lots without a value
    synonyms: [spend, awarded value, total awarded, wartość udzielonych zamówień, contract value]
    format:
      type: currency
      currency_code: PLN
      abbreviation: compact
  - name: Awarded value (EUR)
    expr: "SUM(awarded_value_eur) FILTER (WHERE value_status = 'ok' AND NOT led_from_abroad)"
    comment: Sum of plausible awarded values of results led from Poland, in euros, without VAT
    format:
      type: currency
      currency_code: EUR
      abbreviation: compact
  - name: Lots in the sum
    expr: "COUNT(1) FILTER (WHERE value_status = 'ok' AND NOT led_from_abroad)"
    comment: Lots whose awarded value Awarded value counts, the plausible ones led from Poland
  - name: Lots left out
    expr: "COUNT(1) FILTER (WHERE value_status IN ('implausible', 'unreviewed') OR (value_status = 'ok' AND led_from_abroad))"
    comment: Lots with a published value that Awarded value leaves out, as implausible, not yet reviewed, or led from abroad. Say this number with every sum
    synonyms: [excluded lots, implausible lots]
  - name: Lots without a value
    expr: "COUNT(1) FILTER (WHERE value_status = 'no value')"
    comment: Lots whose awarded value is not published, is 0 or negative, or is in a currency with no ECB rate
  - name: Median awarded value (PLN)
    expr: "MEDIAN(awarded_value_pln) FILTER (WHERE value_status = 'ok' AND NOT led_from_abroad)"
    comment: Median of the plausible awarded values, in Polish zloty, less sensitive than the sum to the largest contracts
    synonyms: [typical contract value, median contract]
    format:
      type: currency
      currency_code: PLN
      abbreviation: compact
  - name: Average bids
    expr: AVG(bids_received)
    comment: Average number of tenders received per lot, over the lots that publish it
    synonyms: [bids per lot, competition, liczba ofert]
    format:
      type: number
      decimal_places:
        type: max
        places: 1
  - name: Single-bid share
    expr: COUNT(1) FILTER (WHERE bids_received = 1) / COUNT(bids_received)
    comment: Share of lots that received exactly one tender, over the lots that publish the count
    synonyms: [single bidding, one-bid rate]
    format:
      type: percentage
      decimal_places:
        type: max
        places: 1
  - name: SME share of awards
    expr: COUNT(1) FILTER (WHERE sme_winner) / COUNT(sme_winner)
    comment: Share of lots won by at least one small or medium-sized enterprise, over the lots whose winners state their size
    format:
      type: percentage
      decimal_places:
        type: max
        places: 1
$$;
