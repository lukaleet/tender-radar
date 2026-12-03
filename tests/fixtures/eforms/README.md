# Test fixtures for the eForms parser

Recorded on 3 December 2026: eight real eForms notices of Polish buyers from TED's daily
package of 2 December 2026 (OJ S 234/2026), one file per notice, named by publication number.

| File | Notice | What it covers |
|---|---|---|
| `835542-2026.xml` | cn-standard, subtype 16 | three lots, selection criteria, weighted award criteria, a zero estimate, an accelerated procedure, a change by publication number |
| `837222-2026.xml` | cn-standard, subtype 16 | IT services (CPV 72591000), an estimated value, criteria weighted in points |
| `837236-2026.xml` | cn-standard, subtype 17 | a change notice with two changes, a tender guarantee, two selection criteria |
| `836666-2026.xml` | can-standard, subtype 29 | two lots, one won (`selec-w`) and one with no tenders (`clos-nw`), bid statistics, company size |
| `837303-2026.xml` | can-standard, subtype 29 | a winner who is a natural person (redacted, see below), a negotiated procedure |
| `838708-2026.xml` | pin-buyer, subtype 2 | a prior information notice with no lots |
| `835622-2026.xml` | can-modif, subtype 38 | a contract modification, a winning tender from a group of two companies |
| `835490-2026.xml` | veat, subtype 25 | a voluntary ex ante notice, a direct award justification, a winner with no value |

Redaction, as in the fetcher fixtures (`ingest/tests/fixtures/README.md`): contact names,
e-mail addresses, phone and fax numbers are replaced by `Redacted`,
`redacted@example.invalid` and `+48 000000000`. An organisation marked as a natural person
(`efbc:NaturalPersonIndicator` true) also has its name, company ID, street, postal code,
endpoint and website replaced by `Redacted` wherever they appear. Any other e-mail address in
the text is replaced too. Nothing else is changed.

The notices are public data published by TED (ted.europa.eu).
