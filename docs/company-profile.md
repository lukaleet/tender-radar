# Demo company profile (fictional)

Tender Radar answers "should we bid?" for one company. This is that company. **It is fictional**: the name, numbers and references are invented for the demo and describe no real firm. Step 2.6 loads the Profile and References sections below into a Unity Catalog table (`tender_radar_gold.tenders.company_profile`, through the bronze `profile` landing Volume), because both the agent (up-front context) and the fit scoring job read it. The other sections stay out: they explain the choice and state the expected verdict on the demo tender, which the agent and the scorer must reach on their own. Gold picks the sections by their headings, so keep those two (`tests/test_job_sql.py` checks).

Decision D6, 3 December 2026: the owner asked for a proposal; this one was chosen.

## Why this company

- **It matches the documents already in hand.** The hand-curated SWZ sample (ZP 59/26, a document management system for a Łódź hospital, spike 0.3) is exactly this firm's business, so the demo has a real tender to reason about from day one.
- **Its fit is borderline on purpose.** The firm has two qualifying document-management references where ZP 59/26 asks for three. A good answer says so, notes that the SWZ allows consortia and reliance on another firm's capacity, and suggests a partner. That is harder, and more useful, than a yes or no.
- **It keeps AI cost down.** Two CPV divisions (72 and 48) give about 390 open Polish tenders a month on TED, against 596 with division 30 (spike 0.12). Division 30 is mostly computer hardware (187 of 206 in group 302), which this firm does not sell. All divisions stay in the analytics history; only extraction and fit scoring follow the target divisions.
- **Hospitals are the largest Polish TED buyers** (division 33 leads with 1,309 open tenders in 30 days), and they also buy software, so a firm that serves hospitals and local government sees a steady flow of relevant tenders.

## Profile

| Field | Value |
| --- | --- |
| Name | Radarek Software sp. z o.o. (fictional) |
| Business | Software house for public bodies: electronic document management (EZD), e-services, e-invoicing (KSeF) integration, data platforms and BI; hospitals and local government |
| Target CPV divisions | 72 (IT services), 48 (software packages and information systems) |
| Staff | 42: 3 project managers (2 PRINCE2 Practitioner, 1 PMP), 1 security architect (CISSP), 4 analysts, 26 developers, 8 support and implementation staff |
| Annual turnover | 2023: 11.2 million PLN; 2024: 13.6 million PLN; 2025: 15.9 million PLN |
| Certificates | ISO 9001:2015, ISO/IEC 27001:2022. Not held: ISO/IEC 20000-1, ISO 14001, ISO 22301 |
| Bid deposit (wadium) | Cash up to 50,000 PLN; insurance guarantees up to 300,000 PLN |
| Contract size | Bids alone from 100,000 to 6 million PLN; above that only in a consortium |
| Capacity | At most 4 bids in preparation at once; Polish-language bids only |
| Preferences | Buyers: hospitals, local and regional government. Avoid hardware-only supply and on-site staffing contracts |

## References (last three years)

| # | Year | Buyer type | Scope | Value (gross) | Counts toward |
| --- | --- | --- | --- | --- | --- |
| R1 | 2024 | County office | EZD implementation: registers and workflow for incoming, outgoing and internal mail; ePUAP, Active Directory and qualified signature integration | 480,000 PLN | Document management references |
| R2 | 2025 | Regional hospital | EZD implementation: correspondence registers and workflow; ePUAP, Active Directory, qualified signature, KSeF and PeF integration; invoice register with 5 invoice workflows; contract register; integration with the finance and accounting system | 410,000 PLN | Document management references, including the full-scope one |
| R3 | 2024 | City | Citizen e-services portal with Login.gov.pl sign-in | 1,150,000 PLN | E-services, general IT |
| R4 | 2023 | Voivodeship office | Data warehouse and BI dashboards | 760,000 PLN | Data platforms, general IT |
| R5 | 2023 to 2026 | Three hospitals | Maintenance of integrations with the hospital information system | 290,000 PLN a year | Maintenance |

## The demo tender against this profile

ZP 59/26 (TED 777986-2026) asks for 3 references of at least 350,000 PLN gross each, within 3 years, for licences, configuration, implementation and support of an electronic document workflow system, one of them with ePUAP, Active Directory, qualified signature, KSeF and accounting integration (spike 0.3). R1 and R2 qualify, and R2 also meets the full-scope condition; R3 is the wrong scope, so one reference is missing. Deposit 20,000 PLN is within the cash limit, and ISO 27001 is held. Expected verdict: **bid in a consortium or rely on a partner's third reference** (both allowed by the SWZ), not alone.
