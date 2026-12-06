# Procurement document sample

The documents that extraction (build plan 2.2) is measured on: 40 tenders in [sample.csv](sample.csv), drawn by [sample.sql](sample.sql) on 4 December 2026 (D20, [DR-59](../../docs/decisions.md#dr-59-the-document-sample-and-its-labels)). 35 gave usable documents; those 35 are labelled before extraction runs ([part 3](../../docs/architecture/3-document-intelligence.md#procurement-documents)).

## How the sample was drawn

Open tenders in CPV divisions 72 and 48 whose deadline was at least 7 days away and that link to their documents, in four groups by the platform hosting the documents: platformazakupowa.pl (12), e-Zamówienia (12), the ezamawiajacy.pl platforms (8) and the rest (7). Within each group a seeded hash picks the tenders, so nobody chooses the easy ones. ZP 59/26 (777986-2026) is added as pick 0: its documents came from the spike, and the demo company is built around it. The 40 split evenly between divisions 72 and 48 and between services and supplies.

## Downloading

The owner downloads the documents by hand from each tender's `documents_url`. Even this one-off sample is not fetched by script: platformazakupowa.pl's `robots.txt` disallows its file path (`/file/get_new/`) and asks for 900 seconds between requests, logintrade's disallows its attachments (`/zalaczniki/`), and e-Zamówienia's tender pages are a JavaScript client (checked 4 December 2026, DR-59). `link_kind` says whether the link opens the tender or only the buyer's page; on a buyer's page, find the tender by its case number (`internal_id`) or title, and `note` has a hint where one helps.

1. Save each tender's files in a folder named after its publication number, outside the repository: `~/tender-radar-docs/<publication_number>/`. Take what the platform offers; a "download all" ZIP is fine. On platformazakupowa.pl the "Pobierz wszystkie załączniki" (download all) button needs a login; each attachment downloads as a guest from its own cloud icon.
2. Skip a tender whose documents need a login or a request, and say which.

Claude then unpacks the ZIPs, keeps the SWZ (the terms of reference) and the annexes that state requirements, usually the description of the contract (OPZ), and fills in `status` (`downloaded`, `no SWZ`, `not downloaded`, `not public`), `files` (how many were uploaded) and `note`. A tender that cannot be used may be replaced by the next pick in its group (`sample.sql` with a larger quota for that group); with 35 usable, the owner chose not to replace the five that fell out.

The documents never go into git: they can name the buyer's staff, and this repository is public. They go to the bronze `docs` landing Volume, one folder per publication number. [document_files.csv](../../src/tender_radar/data/document_files.csv), which ships in the parsers' wheel so the documents job can find each SWZ ([DR-69](../../docs/decisions.md#dr-69-documents-parsed-and-extracted-in-a-job-of-its-own-the-file-list-in-the-wheel)), lists every downloaded file with its role (`swz`, `opz`, `change`, `clarification`, `contract`, `annex`, `form`, `espd`, `notice`, `other`), size, SHA-256 and whether it was uploaded. Left out: TED notice and ESPD copies (the notice's XML is in bronze), archives (forms, a contract annex, a copy of a folder), blank downloads, exact duplicates, and appeal filings, which carry a third party's personal data and are not needed. File names garbled by unpacking (UTF-8 read as code page 866) are repaired and normalised to NFC.

**Result (4 December 2026):** 35 tenders have their SWZ (34 downloaded by the owner, ZP 59/26 from the spike), 420 files in all. Three have no SWZ (two folders hold only the TED notice, one only the SWZ's changes), two could not be downloaded, and one needs a login. Two SWZs are scans with no text layer (804666-2026, 842368-2026), and one tender is a dynamic purchasing system in English (552655-2025). Every SWZ was checked against its tender: it names the tender's case number, matches its title, or, for the scans, was read on screen.

## Labels

The 35 documents are labelled in `eval/labels/extraction.jsonl`, written before extraction runs ([DR-59](../../docs/decisions.md#dr-59-the-document-sample-and-its-labels)). At the owner's request Claude labelled all of them, with a page and a quote for every value, each quote checked against its page; the [labels' README](../labels/README.md) gives the format, the rules and what follows from no person having checked them.
