# Part 1: ingest outside the platform

GitHub Actions fetches each day's TED notices and the ECB's exchange rates, checks them, uploads them to the bronze `landing` Volumes and starts the pipeline job. Free Edition limits outbound internet, so this part runs outside Databricks. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    TED[("TED<br/>daily and monthly XML packages,<br/>search API v3")]
    ECB[("ECB Data API<br/>euro reference rates")]
    BUY[("Buyer e-procurement platforms<br/>procurement documents (SWZ)")]
    PROF[("Company profile<br/>docs/company-profile.md")]

    subgraph P1["1 Ingest outside Databricks"]
        GH["ingest.yml<br/>GitHub Actions, daily 05:17 UTC,<br/>as tender-radar-ingest"]
        FE["python -m ingest<br/>ted-daily, ted-monthly, ecb, upload"]
        MAN["Manual upload<br/>by the owner"]
    end

    subgraph BRONZE["2 Lakehouse: tender_radar_bronze"]
        VT[("ted.landing")]
        VF[("fx.landing")]
        VD[("docs.landing")]
        VP[("profile.landing")]
    end
    JOB["Job tender-radar-daily<br/>the pipeline, parts 2 and 3"]

    TED --> FE
    ECB --> FE
    GH --> FE
    FE -->|"notices.jsonl.gz, manifest.json"| VT
    FE -->|"rates CSV, manifest.json"| VF
    BUY --> MAN
    PROF --> MAN
    MAN --> VD
    MAN --> VP
    GH -->|"run and wait"| JOB

    classDef neighbour fill:#f2f2f2,stroke:#b0b0b0,color:#707070
    class VT,VF,VD,VP,JOB neighbour
    style BRONZE fill:#fafafa,stroke:#c8c8c8,color:#707070
```

## How it runs

Each run covers the seven publication dates before today and skips those whose manifest is already in the Volume, so a missed run heals itself (DR-47). The backfill runs the same code on monthly packages, which are tars of the daily ones (`ted-monthly --from/--to`), and checks each month's total against search (DR-44).

```mermaid
sequenceDiagram
    autonumber
    participant GH as GitHub Actions<br/>ingest.yml, daily, as tender-radar-ingest
    participant TED as TED search API v3<br/>and XML packages
    participant ECB as ECB Data API
    participant VOL as Bronze landing Volumes
    participant DBX as Job tender-radar-daily

    GH->>VOL: databricks fs cat ted/landing/<date>/manifest.json, the seven dates before today
    VOL-->>GH: landed dates are skipped, but a failed check or a weekday with no issue is fetched again
    GH->>TED: POST /v3/notices/search, Polish buyers, each date still to fetch
    Note over GH,TED: about three requests, one a second, back off on 429 (0.12b)
    TED-->>GH: the day's Polish notices and the OJ S issue (ojs-number)
    GH->>TED: GET packages/daily/<year><issue>, one download (15 to 20 MB)
    TED-->>GH: every notice of the issue (eForms, or TED_EXPORT in early 2024)
    GH->>GH: keep buyers in Poland, check against the search list (1.2a)
    GH->>GH: write ted/<date>/notices.jsonl.gz and manifest.json (DR-45)
    GH->>ECB: GET ten currencies against the euro, last 10 days, as CSV (DR-46)
    GH->>VOL: databricks fs mkdir for the date folders (fs cp creates none, 0.19c)
    GH->>VOL: databricks fs cp to ted/landing/<date> and fx/landing/<date>, the manifest last
    GH->>DBX: run the job and wait, so a failed update fails the run (DR-52)
    Note over GH: a failed check fails the run (exit code 3) after the upload, and the next run fetches that date again
```

## Design

**Source: TED (Tenders Electronic Daily).** TED publishes every notice in a daily XML package, one per Official Journal S issue, and in monthly packages that bundle a month's daily ones ([TED reusers page](https://ted.europa.eu/en/simap/developers-corner-for-reusers)); the [TED Search API](https://docs.ted.europa.eu/api/latest/index.html) (v3, `api.ted.europa.eu/v3/notices/search`) answers anonymous queries. The fetcher (`ingest/`, DR-44) downloads the day's package, 15 to 20 MB with 3,500 to 4,000 notices, and keeps those with a buyer in Poland, 450 to 600 a day; the backfill reads the monthly packages, about 300 MB each, with the same code. Search gives the package's issue number and the list of the day's Polish notices, and the run checks the package against it: on 3 December 2026 both held the same 575 notices, and in January 2024 the same 9,303 (1.2a, 1.2b). The check leaves out business registration notices, which search counts under the company's country but which name no buyer, and the reader accepts the few packages that name their folder with the year (DR-54). A day therefore takes one download and about three searches, not hundreds of requests: search returned `429` at about one request a second although the published limit is 700 a minute (0.12b), and single-notice downloads (600 per IP in 6 minutes) would have taken about 50 hours for the backfill (0.12c).

**Two corpora.** A TED notice is a structured eForms record; the full procurement documents (in Poland, the SWZ) usually live on the buyer's own e-procurement platform, and I found no uniform API for them.

- **Notices** (all of them): structured XML. The PDF that TED renders repeats it, so it is not fetched; answers link to the notice on TED. Free-text fields in the notice (lot descriptions, notes, selection and award criteria) carry requirements for under half of open tenders: in a sample of 50, 10 had selection criteria in the notice and 12 more stated a concrete requirement in a lot note or description; the other 28 point to the procurement documents only (spike 0.13). Whatever the notice states, the documents job extracts for every open target tender (DR-70). Estimated value is in about one notice in seven.
- **Procurement documents** (a sample of 40 tenders drawn at random within platform groups, `eval/documents/sample.csv`, downloaded by hand into the bronze `docs` Volume; D20, DR-59): these exercise document parsing on real PDFs and DOCX files and measure extraction. They sit on many platforms: in the sample, platformazakupowa.pl and ezamowienia.gov.pl host about half, and some 20 other platforms the rest (0.13c); of the open target tenders on 6 December 2026, the two largest hosts are the two that refuse fetching (2.2c). So nothing is fetched by script: every open target tender gets its requirements from the notice, and a bid manager who downloads an SWZ drops it into `<publication number>/swz/` in the same Volume, which the next documents run reads ([part 3](3-document-intelligence.md), DR-70).

The company profile ([company-profile.md](../company-profile.md)) is uploaded by hand by the owner to the bronze `profile` Volume, into a folder named by the upload date, so that Auto Loader reads each upload once: `databricks fs mkdir dbfs:/Volumes/tender_radar_bronze/profile/landing/<date>`, then `databricks fs cp docs/company-profile.md dbfs:/Volumes/tender_radar_bronze/profile/landing/<date>/company-profile.md`. The next pipeline update loads it into gold `company_profile`; after a change, a fit scoring run with `rescore=true` scores the open tenders again ([part 3](3-document-intelligence.md#daily-fit-scoring)). The first upload was on 5 December 2026.

**Why GitHub Actions does the fetching.** Free Edition limits outbound internet to trusted domains, so a notebook cannot rely on reaching TED. A scheduled workflow fetches the day's notices and uploads them with the Databricks CLI into the `landing` Volume of the source's schema in the bronze catalog, for example `/Volumes/tender_radar_bronze/ted/landing/`. Each publication date gets one folder with `notices.jsonl.gz`, one notice per line with its raw XML as text, and `manifest.json`, the counts and the check, so the backfill landed as 740 date folders (1,480 files) rather than 330,708 files (DR-45). The same workflow fetches ECB reference exchange rates for ten currencies against the euro (DR-46) into `/Volumes/tender_radar_bronze/fx/landing/` for the EUR and PLN measures. This also keeps API calls out of Databricks compute quota.

**The daily run.** `ingest.yml` runs at 05:17 UTC as `tender-radar-ingest`, a workspace service principal that is not an admin and may only write the `ted` and `fx` landing Volumes and run the job `tender-radar-daily` (D14). It fetches the dates still to land and the ECB's last 10 days, makes the date folders (`fs cp` creates none, 0.19c), uploads each folder with the manifest last, so a folder whose manifest is there is complete, runs the job and waits for it. A failed check against search fails the run after the upload, and the next run fetches that date again (DR-47). The workflow names the project in its User-Agent; local runs send no project name (DR-48).

**History.** One backfill run, on 4 December 2026, loaded the 330,708 Polish notices published from 1 January 2024 to 3 December 2026, each month equal to TED search, and the ECB rates since 2 January 2024 (DR-55, 1.7a). It ran from the owner's workstation as `tender-radar-ingest` with a secret that lived one day, in three batches, each followed by the job (D16). XML parsing is cheap, so the backfill covers all CPV codes; AI extraction runs only on open tenders in the target CPV divisions (DR-12).

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| Fetch in GitHub Actions, upload with the Databricks CLI | A Databricks job, which cannot reach TED | [DR-09](../decisions.md#dr-09-ted-fetching-runs-in-github-actions) |
| TED's daily and monthly XML packages, with search as the check | Search paging and single-notice downloads, about 600 requests a day | [DR-44](../decisions.md#dr-44-ted-packages-for-the-daily-run-and-the-backfill-search-as-the-check), superseding [DR-11](../decisions.md#dr-11-ted-search-with-back-off-monthly-packages-for-bulk) |
| Checks leave out business registration notices; issue folders may carry the year | A tolerance in the check, which would hide a lost package | [DR-54](../decisions.md#dr-54-teds-checks-leave-out-business-registration-notices-issue-folders-may-carry-the-year) |
| One gzip JSON-lines file and a manifest per publication date | One XML file per notice; uploading the packages (Spark reads no tar files) | [DR-45](../decisions.md#dr-45-one-gzip-json-lines-file-per-publication-date-in-the-landing-volume) |
| ECB rates for ten named currencies, last 10 days | Asking for every currency (the API does not answer, 1.2d) | [DR-46](../decisions.md#dr-46-ecb-rates-for-a-fixed-list-of-currencies) |
| The seven dates before today, skipping what has landed | Fetching today; a state file in the repo or a table | [DR-47](../decisions.md#dr-47-the-daily-run-the-seven-publication-dates-before-today-skipping-what-has-landed) |
| The project named in the workflow's User-Agent only | A project name in local runs too | [DR-48](../decisions.md#dr-48-the-workflow-names-the-project-in-its-user-agent) |
| Upload as `tender-radar-ingest`, not an admin | Reusing the admin principal `tender-radar-ci` | [DR-49](../decisions.md#dr-49-the-daily-upload-signs-in-as-its-own-principal-not-an-admin) |
| Backfill from 1 January 2024, all CPV codes; once, from a workstation, in batches | AI on every notice; a backfill workflow | [DR-12](../decisions.md#dr-12-backfill-from-1-january-2024-ai-only-on-target-tenders), [DR-55](../decisions.md#dr-55-the-backfill-once-from-a-workstation-as-the-upload-identity-in-batches) |
| Procurement documents: a hand-curated sample first | Scraping every buyer platform now | [DR-14](../decisions.md#dr-14-procurement-documents-a-curated-sample-first) |

## Limits and open items

- TED search answers `429` at about one request a second, far below its published limit, so the fetcher backs off (0.12b).
- Polish tenders below the EU thresholds are published nationally, not on TED, so the data covers TED notices only ([part 2](2-lakehouse.md#coverage-and-value-status)).
- Procurement documents have no uniform API, and they are not fetched by script (DR-59, DR-70). Two platforms rule it out in `robots.txt`: platformazakupowa.pl disallows its file path (`/file/get_new/`, crawl delay 900 seconds) and logintrade its attachments (`/zalaczniki/`); e-Zamówienia's tender pages are a JavaScript client (2.1a).
- An ECB fetch on a day that already has an `fx` folder keeps the earlier rate files (their names carry the date range) but replaces the day's `manifest.json`; it happened once, when the first workflow run followed the backfill on the same day (1.3e).
- Seven green daily runs in a row are the first part of the Phase 1 gate; the first run, by hand on 4 December 2026, was green (1.3e), and the schedule takes over from 5 December.
- The `tender-radar-ingest` secret expires on 3 March 2027 and is rotated before then.

## Status and code

- Built in Phase 1: the fetchers (1.2), the daily workflow (1.3) and the backfill (1.7) in [build-plan.md](../build-plan.md#phase-1-data-foundation).
- Code: `ingest/` (`ted.py`, `ecb.py`, `landing.py`, `volume.py`, `http.py`, `__main__.py`) with its tests in `ingest/tests/`; `.github/workflows/ingest.yml`.
- Resources: the `ted`, `fx`, `docs` and `profile` schemas with their `landing` Volumes in `resources/schemas.yml`, and the upload principal's grants there and on the job in `resources/pipeline.yml`.
- Evidence: 0.12 and 0.13 in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026), 0.19c in [round 5](../spike-results.md#round-5-a-service-principal-for-ci-3-december-2026), 1.2a to 1.3d and 1.7a to 1.7c in [Phase 1 findings](../spike-results.md#phase-1-findings-while-building-3-december-2026).
