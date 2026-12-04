# Test fixtures for the fetchers

Recorded on 3 December 2026.

- `ted/daily/20261203_235/` and `ted/monthly/<date>_<issue>/`: real notices from TED's daily
  package for 3 December 2026 and its monthly package for January 2024, kept in their package
  folders so the tests can rebuild a package around them. They cover eForms contract, award
  and prior information notices, old-schema (`TED_EXPORT` R2.0.9) notices, a notice with
  buyers in Luxembourg and Poland, notices with no Polish buyer, and the unpadded folder and
  file names of 2 January 2024. Contact names, e-mail addresses, phone and fax numbers are
  replaced by `Redacted`, `redacted@example.invalid` and `+48 000000000`; nothing else is
  changed.
- `ted/search-page.json`: one real answer from the TED search API (v3) for
  `buyer-country=POL AND publication-date=20261203`, limit 3.
- `ecb/exr-pln-usd-2026-11-27_2026-12-03.csv`: one real answer from the ECB data API for the
  PLN and USD euro reference rates of that week.

The notices are public data published by TED (ted.europa.eu); the rates are published by the
European Central Bank.
