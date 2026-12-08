Terms used by Tender Radar's tables, metric views, Genie Agent and chat app. The data covers notices of Polish buyers on TED (Tenders Electronic Daily) since January 2024, refreshed daily. Every number comes from the metric views `tender_radar_gold.tenders.mv_tenders` and `tender_radar_gold.tenders.mv_awards`, through `MEASURE()`.

## Coverage

TED publishes tenders above the EU thresholds, which the European Commission sets every two years, plus some that buyers publish there voluntarily. Polish tenders below the thresholds are published nationally (in the e-Zamówienia platform's bulletin) and are not in this data. A count or a sum from Tender Radar is therefore a count or a sum of TED notices, not of all Polish public procurement.

TED lists a notice under Poland when any of its buyers is Polish. **Tenders led from abroad**, whose lead buyer is seated outside Poland (EU bodies in Brussels or Luxembourg, OCRE led from the Netherlands, foreign companies such as Ørsted), are in the data because a Polish buyer joins them. They count as tenders and lots and can be found and read, but sums of estimated and awarded value leave them out, as their values are not Polish spending, and count them among the lots left out (`Led from abroad` in both metric views). Bodies seated in Poland, such as Frontex in Warsaw, are Polish here.

## Tender, notice and lot

A **tender** is one procurement procedure, announced by a contract notice (eForms form type `competition`) with a TED publication number such as `777986-2026`. A tender is split into one or more **lots**, each bid for and awarded separately; most numbers in Tender Radar are counted per lot. When a buyer corrects a notice, TED publishes a new notice that replaces it, and Tender Radar keeps only the latest version.

A **result notice** (form type `result`) announces who won each lot, the **awarded value** and how many tenders (bids) each lot received. A lot is **won** when its result is `selec-w` (a winner was chosen).

## Open tender

A lot is **open** when its deadline for tenders, or for requests to participate in two-stage procedures, is still ahead and its procedure has no result notice yet, as of the last daily update.

## CPV code and CPV division

The **CPV** (Common Procurement Vocabulary) classifies what is bought. A code has eight digits and a check digit, for example `72212000-4` (programming services of application software). The **CPV division** is its first two digits, for example 72 (IT services) or 48 (software packages and information systems).

## Voivodeship and buyer group

The **voivodeship** (województwo) is the Polish province of the lead buyer, read from its NUTS code: `PL21` is Małopolskie, `PL22` Śląskie, `PL91` and `PL92` Mazowieckie. The **buyer group** coarsens the eForms buyer legal type: Central government, Regional authority, Local authority, Body governed by public law, Public undertaking, Subsidised organisation, International or Other.

## Buyer

A **buyer** (zamawiający) is the lead contracting authority of a notice, counted as one organisation: by its tax number (NIP) where a notice gives one, so a buyer that gives its NIP in one notice and its statistical number (REGON) in another, or spells its name differently, is one buyer, and regional units under one NIP (for example the water authority's regional boards) are one buyer too. A buyer that gives no number is its name and city. It is shown by the name it most often uses, with its city added where another buyer has the same name. A notice of several buyers counts for its lead buyer.

## Procedure type

The eForms procedure code: `open` (open procedure, most notices), `restricted`, `neg-w-call` (competitive procedure with negotiation), `comp-dial` (competitive dialogue), `innovation` (innovation partnership), `neg-wo-call` (negotiated without prior publication, mostly in result notices), `comp-tend` (a competition under a framework agreement), `oth-single` and `oth-mult` (other single-stage and multi-stage procedures).

## Award criteria

The **award criteria** say how the buyer scores tenders, each with a weight, for example price 60% and delivery time 40%. Tender Radar keeps them per lot as published (silver table `award_criteria`).

## Framework agreement

A **framework agreement** (umowa ramowa) sets terms with one or more suppliers for orders placed later. Its value is a ceiling, not an amount spent. In a framework with several suppliers each supplier offers the whole scope, so adding their offers together counts the scope once per supplier. Where the result notice states the framework's **maximum value** (what may be spent over its whole duration), a won lot's awarded value is the sum of the winning offers capped at that maximum.

## Estimated value is not spend

The **estimated value** is what the buyer expected to pay, as published in the contract notice, without VAT. Most notices publish none, so estimated value measures cover only the lots that do (`Lots with an estimate` in `mv_tenders`). It is not spend. Estimates have the same publisher errors as awarded values (two test notices alone state over 6 trillion PLN), so they carry an **estimate status** with the same meanings as the value status below, and the estimate sums leave out `Estimates left out`. A lot estimate above 1.25 times the estimate of its whole procedure is `implausible` (most are a shifted decimal point in one of the two figures). Nothing else in a notice checks an estimate's size, so every estimate over 100 million PLN waits for a review (`unreviewed`) until a verdict says whether it counts. Estimates below 100 million PLN can be inflated too, and the sums still count them: no rule can tell an inflated estimate from an award stated as a unit price.

## Spend and awarded value

**Spend** in Tender Radar means **awarded value** in TED result notices: the value of the winning tenders of a won lot (for a framework, at most its maximum value), without VAT, converted to PLN and EUR at the European Central Bank rate of the result notice's publication date. Award dates in this data are publication dates. An award that a later result notice publishes again, with the same winners, value and contract date, counts once, in the later notice.

## Value status and lots left out

Some published awarded values are publisher errors large enough to dominate any total: a lost decimal point turns about 113,000 PLN into 11.3 billion, and one notice alone sums to 258 trillion PLN. Tender Radar never changes the published value; each won lot gets a **value status** instead:

- `ok`: counted in `Awarded value`.
- `implausible`: more than 1.25 times the notice's total value (the margin lets through a value stated with VAT), more than 10 times the lot's estimate, more than 10 times its lowest tender, several winning tenders adding up to more than 1.5 times the estimate (a framework that sums every supplier's offer), or a framework with several winning tenders and neither an estimate nor a maximum value to compare (the same error, where nothing shows its size); or found implausible by a review of the lot.
- `unreviewed`: over 1 billion PLN with no rule firing and no verdict yet, or over 100 million PLN with nothing a rule could compare it with (no notice total, no estimate, no lowest tender, no framework maximum the offers stay within), or a verdict of unsure; held out until someone decides. A verdict covers the value it reviewed: if the value changes, the lot is checked again.
- `no value`: no awarded value is published, it is 0 or negative (a placeholder), or its currency has no ECB rate.

So **every sum of awarded value counts plausible values of results led from Poland only**, and `Lots left out` in `mv_awards` says how many lots it leaves out. Give that count, and the median, with every sum. A review can cover one lot or every lot of a notice, for example a platform's test notice.

## Single bid and SME

A **single-bid** lot received exactly one tender, a common sign of weak competition. An **SME** is a small or medium-sized enterprise, as each winner declares; `SME share of awards` counts lots with at least one SME winner, over the lots whose winners state their size.
