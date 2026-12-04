# Test fixtures for the old-schema parser

Recorded on 3 December 2026: fourteen real notices of Polish buyers in TED's old XML schema
(`TED_EXPORT` R2.0.9), from TED's monthly package of January 2024 as `python -m ingest
ted-monthly` landed it, one file per notice, named by publication number. Each file is the
whole notice as TED publishes it; none of them has a translated version of its form (the
parser reads the original, tested with a made-up one).

| File | Form | What it covers |
|---|---|---|
| `2469-2024.xml` | F02, subtype 16 | five lots, notice-level selection criteria, bare weights adding up to 100, a deadline, a documents URL |
| `25320-2024.xml` | F05, subtype 17 | a utilities contract notice (rail), a tender guarantee, contract performance conditions, start and end dates |
| `1029-2024.xml` | F03, subtype 29 | five lots whose awards give no lot number: matched by their order; SME and non-SME winners, one from Germany |
| `25308-2024.xml` | F03, subtype 29 | awards matched by the lot in their title (`Część II`), an accelerated procedure |
| `9220-2024.xml` | F03, subtype 29 | an award that matches no lot (kept as lot `award 1`), an annex D justification, a negotiated procedure without a call |
| `9498-2024.xml` | F03, subtype 29 | a lot number given twice, a contract won by three companies, an award for a lot with no description, discontinued |
| `62530-2024.xml` | F03, subtype 29 | IT (CPV 72263000, 48000000), a lot estimate in the award section, a range but no value, two winners, EU funds |
| `9768-2024.xml` | F06, subtype 30 | a utilities award notice (electricity) of two buyers, one lot won and one with every tender rejected |
| `12519-2024.xml` | F21, subtype 33 | a social services award notice, four lots, three of them unsuccessful |
| `2665-2024.xml` | F13, subtype 36 | a design contest result: a prize, participants, an SME winner |
| `3120-2024.xml` | F01, subtype 4 | a prior information notice with two lots |
| `14827-2024.xml` | F14 | a corrigendum (no eForms subtype): the changed notice, what was and what is now |
| `19862-2024.xml` | F20, subtype 39 | a contract modification under the utilities directive, the original contract won by two companies |
| `21381-2024.xml` | F15, subtype 27 | a voluntary ex ante notice under the defence directive, its procedure type inside `DIRECTIVE_2009_81_EC` |

Every contractor and prize winner in these files is a company or a public body: the old
schema does not mark natural persons, so notices with a person among the winners were not
chosen.

Redaction, as in the fetcher fixtures (`ingest/tests/fixtures/README.md`): the contents of
`CONTACT_POINT`, `PHONE`, `FAX` and `E_MAIL` are replaced by `Redacted`, `+48 000000000`
and `redacted@example.invalid`, and any other e-mail address in the text by
`redacted@example.invalid`. Nothing else is changed.

The defence forms (R2.0.8) and the `MOVE` form are not here: the parser refuses them, and
the tests use small made-up notices for that.

The notices are public data published by TED (ted.europa.eu).
