# Tender Radar: decision record

One entry per design or implementation choice: what was decided, why, what was rejected, and the evidence. [plan.md](plan.md) and the part documents in [architecture/](architecture/README.md) describe the current design and [build-plan.md](build-plan.md) the ordered work; this file explains how each choice was reached. IDs in brackets point to those files: decisions 1 to 12 and D1 to D20 in `build-plan.md`, spike rows (A, B, 0.x) in [spike-results.md](spike-results.md).

Add an entry whenever a choice is made or changed. Change the status of an old entry instead of deleting it.

Status values: **Accepted**, **Open** (waiting for the owner), **Superseded** (with a pointer to the entry that replaced it).

## Contents

| Area | Entries |
| --- | --- |
| Product and scope | DR-01 to DR-05 |
| Platform and deployment | DR-06 to DR-10, DR-38, DR-42 to DR-43, DR-49, DR-53 |
| Ingestion | DR-11 to DR-14, DR-44 to DR-48, DR-50 to DR-52, DR-54 to DR-55, DR-73 |
| Document intelligence | DR-15 to DR-18, DR-41, DR-59, DR-63, DR-65, DR-67, DR-69 to DR-71 |
| Semantics | DR-19 to DR-20, DR-56, DR-61 to DR-62 |
| Search | DR-21 to DR-22 |
| Agent | DR-23 to DR-30, DR-39, DR-64, DR-66 |
| Genie doors | DR-31 to DR-33, DR-58 |
| Quality | DR-34 to DR-35, DR-60, DR-68, DR-72 |
| Paths not taken | DR-36 to DR-37 |
| Documentation | DR-40, DR-57 |

## Product and scope

### DR-01 One domain: Polish public tenders on TED, for one fictional company
- **Decision:** Tender Radar answers "should we bid?" and "what does the market look like?" for Polish public tenders published on TED, on behalf of one fictional software house (Radarek Software, [company-profile.md](company-profile.md)) whose target CPV divisions are 72 and 48.
- **Why:** One domain keeps the system small (P1). The company matches the hand-curated SWZ sample, and its fit there is borderline on purpose (2 of 3 required references), which tests reasoning, not lookup. Two divisions give about 390 open tenders a month, enough for analytics and cheap enough for the AI quota.
- **Rejected:** a generic IT services firm with divisions 72, 48 and 30 (division 30 is mostly hardware: 187 of 206 in group 302); a real company (impersonation, and no profile data).
- **Evidence:** 0.12, 0.3. **Status:** Accepted, 3 December 2026 (D6, the owner asked for a proposal).

### DR-02 Extract-first
- **Decision:** Structure notices and documents at ingest, so that questions about fields (deadline, value, deposit, references, certificates) become SQL.
- **Why:** Most tender questions are about fields. Extracting once is cheaper and more exact than retrieving and reading text at question time, and the same tables serve all three doors.
- **Rejected:** retrieval over raw text as the main path (classic RAG); it stays as variant B for comparison.
- **Evidence:** 0.3 (8 of 9 fields right on a real SWZ, each with a page citation). **Status:** Accepted, 1 December 2026 (plan decision 1).

### DR-03 Hybrid context
- **Decision:** The company profile and a short glossary go into the context up front; tenders are filtered, searched, then read just in time through tools.
- **Why:** The profile is small and always relevant; tender text is long and only a few sections matter per question (P2, P3).
- **Rejected:** pre-stuffing chunks into the prompt; a pure tool-only agent with no profile in context.
- **Evidence:** design guidance (Anthropic, Effective context engineering). **Status:** Accepted, 1 December 2026 (plan decision 2).

### DR-04 Three doors to the same context
- **Decision:** Users can ask in the agent's chat app, in the curated Genie Agent, or in Genie One. All three read the same UC functions, metric views and extracted tables.
- **Why:** Users can stay in Genie without the app, and the evaluation can say which door suits which question.
- **Rejected:** the agent app as the only door.
- **Evidence:** B12, B13, 0.8, 0.17e. **Status:** Accepted, 2 December 2026 (decision 11).

### DR-05 Four variants, measured
- **Decision:** Score A (Genie Agent), B (classic RAG chain), C (just-in-time agent) and D (Genie One) on the same frozen question set with MLflow 3.
- **Why:** Answers "RAG or just-in-time?" with evidence on this data.
- **Rejected:** variant A+ (Genie with the PDF Volume): refused here with `REQUIRED_MODEL_NOT_AVAILABLE`.
- **Evidence:** B4. **Status:** Accepted, 1 December 2026 (plan decision 6); A+ dropped 2 December 2026.

## Platform and deployment

### DR-06 Databricks Free Edition, one bundle target
- **Decision:** Build on Free Edition with one Declarative Automation Bundle and one target.
- **Why:** Free Edition has one workspace whose permissions cannot be varied; a second target would only duplicate AI Function spend.
- **Rejected:** dev and prod targets in one workspace.
- **Evidence:** environment facts in `CLAUDE.md`. **Status:** Accepted, 2 December 2026 (decision 1).

### DR-07 One catalog per medallion layer
- **Decision:** `tender_radar_bronze`, `tender_radar_silver`, `tender_radar_gold`; in bronze one schema per source with a `landing` Volume. In gold, `agent` holds only the two tool functions, `genie` holds `search_documents`, and `ai` holds the Prompt Registry prompts and the model service, because the UC functions MCP server exposes every function in a schema. The company profile is `tender_radar_gold.tenders.company_profile`, loaded from the bronze `profile` landing Volume. The owner runs a one-time SQL bootstrap that creates the catalogs and grants `tender-radar-ci` `USE CATALOG` and `CREATE SCHEMA`; the bundle creates schemas and Volumes.
- **Why:** The owner's choice of layout. It also lets grants follow the layers: the upload principal holds `USE CATALOG` on bronze alone (DR-49), and a reader can be given gold without the raw files. One catalog with a schema per layer could do the same with schema grants, so this is a preference of layout more than a need. The bundle's `catalogs` resource and the catalogs API fail on Default Storage, while `CREATE CATALOG` in SQL works, hence the bootstrap.
- **Rejected:** one catalog with a schema per layer (the fallback, not needed).
- **Evidence:** B1, B2. **Status:** Accepted, 2 December 2026 (decision 2); the gold `ai` schema, the company profile table and all catalog and schema names accepted 3 December 2026.

### DR-08 One bundle deploys everything, the agent app included
- **Decision:** The bundle declares schemas, Volumes, pipeline, jobs, AI Search, the Genie Agent, the Lakebase project, the model service and the agent app with its resources, grants, user scopes and environment. Scripts cover what the bundle cannot: catalogs (bootstrap), certification tags, the Domain and the Page (setup), and the prompt grants.
- **Why:** Reproducible and reviewable: Databricks presents bundles as the way to bring "source control, code review, testing, and continuous integration and delivery (CI/CD)" to jobs, pipelines and other resources ([What are Declarative Automation Bundles?](https://docs.databricks.com/aws/en/dev-tools/bundles/), read 7 December 2026). `agentbricks deploy`, the documented way to deploy an agent, fails on Free Edition (DR-37).
- **Rejected:** `agentbricks deploy` for the agent (A7); clicking resources together in the UI.
- **Evidence:** B5 to B9, 0.8, 0.16. **Status:** Accepted, 2 December 2026 (decision 3, plan decision 7).

### DR-09 TED fetching runs in GitHub Actions
- **Decision:** A scheduled GitHub Actions workflow fetches notices and uploads them to the bronze `landing` Volume with the Databricks CLI, signed in as `tender-radar-ci` (DR-10). It makes each date folder with `fs mkdir` first, because `fs cp` creates no folders in a Volume (0.19c).
- **Why:** Free Edition limits outbound internet to trusted domains, so a notebook cannot rely on reaching TED.
- **Rejected:** fetching from a Databricks job.
- **Evidence:** Free Edition limits; the TED and ECB APIs answered from an ordinary machine (0.12, B3). **Status:** Accepted, 1 December 2026. The upload's identity was changed to `tender-radar-ingest` by DR-49.

### DR-10 How CI authenticates
- **Decision:** GitHub Actions signs in as the workspace service principal `tender-radar-ci` with an OAuth secret (OAuth M2M), kept as a GitHub encrypted secret with a limited lifetime and rotated before it expires.
- **Why:** GitHub OIDC federation needs account-level setup, which Free Edition lacks. A workspace admin can create a service principal and its secret here, and the principal did everything CI needs: upload to a Volume, deploy a bundle, run a serverless job, run SQL. A separate identity is narrower and easier to revoke than the owner's token.
- **Rejected:** the owner's personal access token (the fallback, not needed); OIDC federation (not available).
- **Known limits:** a non-admin principal can set a job's `run_as` only to itself, so it is a workspace admin (DR-38); whether the principal also exists at account level cannot be checked without an account console.
- **Evidence:** 0.19a to 0.19f. **Status:** Accepted, 3 December 2026 (D11; the owner approved the test).

### DR-38 Jobs that need a user identity when CI deploys
- **Decision:** `tender-radar-ci` is a member of the workspace `admins` group, so the bundle sets the weekly evaluation job's `run_as` to the owner. Every job sets `run_as` explicitly, and the bundle's top-level `permissions` give the owner `CAN_VIEW` on the deployed files.
- **Why:** Jobs deployed by a non-admin principal run as that principal. Genie's MCP tools never run for service principals, so variant A's Agent mode text search (DR-32) cannot be scored as the principal, and user-auth tools would answer with its grants. As an admin it holds the same power the owner's token would, but stays a separate, revocable identity; its secret is short-lived and only the deploy and evaluation workflows can read it.
- **Rejected:** keeping the principal non-admin and scoring the user-identity parts from runs the owner starts by hand (more moving parts, and variant A's Agent mode would drop out of the weekly run).
- **Evidence:** 0.19e ("Non-admins can set run_as to themselves only"); 0.19g (admin deploy with `run_as` the owner); 0.19h (the job reached `system.ai.dbsql` as the owner and approved it from code); 0.19i (as the principal, no MCP); 0.19j (removing `run_as` keeps the old value). **Status:** Accepted, 3 December 2026 (D12; the owner chose (a) on condition that it works).

### DR-42 The bundle's target, root path and identities
- **Decision:** One target, `prod`, in `mode: production`, with an explicit `root_path` in the deploying identity's home folder. The bundle finds `tender-radar-ci` with a `service_principal` lookup and gives it `CAN_MANAGE`; the owner's user name comes from the `owner` variable, set outside the repo (`BUNDLE_VAR_owner`, or a local `variable-overrides.json`), and gets `CAN_VIEW`. `scripts/bootstrap.py` runs `bootstrap.sql` one statement at a time and fills in the principal's application ID when it runs.
- **Why:** Production mode deploys resources under their own names, without the development prefix and paused schedules, and asks for an explicit root path so only one copy exists. The repo is public, so neither the owner's user name nor the principal's ID may be written in it; a lookup and a variable keep both out.
- **Rejected:** a root path under `/Workspace/Shared` (every user could change the deployment state); writing the IDs into `databricks.yml`; running the bootstrap SQL by hand in the SQL editor (the ID would have to be pasted each time).
- **Evidence:** `bundle validate` resolves both lookups, 12 schemas and 4 Volumes; validating as the owner leaves only the expected notes that the owner is not the deploying identity. The bootstrap ran on 3 December 2026: three catalogs, and `USE CATALOG` and `CREATE SCHEMA` for the principal on each. **Status:** Accepted, 3 December 2026.

### DR-43 The owner's grants come from the bundle
- **Decision:** Every schema grants the owner `USE_SCHEMA`, `SELECT`, `EXECUTE` and `READ_VOLUME` (the `owner_read` variable). The bronze `docs` and `profile` schemas add `WRITE_VOLUME` for the hand uploads, and gold `eval` adds `CREATE_TABLE` and `MODIFY` for the evaluation job, which runs as the owner (D12).
- **Why:** `tender-radar-ci` owns what it creates, and owning the catalogs gave the owner no privileges inside them (1.1d). Without grants the owner could not read the data, upload the document sample or let the evaluation job write its results. In the bundle, the grants are reviewed with the code.
- **Rejected:** `ALL_PRIVILEGES` for the owner (more than any of these uses needs, and the evaluation job gets whatever the owner has); the owner granting themselves by hand as catalog owner (outside the code); the owner owning the schemas (then CI could not manage them).
- **Evidence:** 1.1d, 1.1e. **Status:** Accepted, 3 December 2026.

### DR-49 The daily upload signs in as its own principal, not an admin
- **Decision:** `ingest.yml` signs in as a second workspace service principal, `tender-radar-ingest` (D14), with OAuth M2M. Its rights: `USE CATALOG` on bronze (from the bootstrap), and from the bundle `USE_SCHEMA` on the `ted` and `fx` schemas and `READ_VOLUME`, `WRITE_VOLUME` on their two landing Volumes. In 1.5 it also gets `CAN_MANAGE_RUN` on the pipeline job, which runs as `tender-radar-ci`. Its secret lasts 90 days (until 3 March 2027) and lives only in the GitHub environment `ingest`, which only `main` can use; there is no local copy.
- **Why:** The build plan had the daily upload sign in as `tender-radar-ci`, but that principal is a workspace admin (D12), and D12 keeps its secret to the deploy and evaluation workflows. A job that runs unattended every day and handles downloaded data needs only to write two Volumes. A narrow principal also lets the admin secret stay short-lived (30 days) without daily ingest stopping each time it lapses.
- **Rejected:** reusing `tender-radar-ci` with its secret in an environment shared by three workflows (it would amend D12 and give the daily job admin power).
- **Evidence:** 1.3d. **Status:** Accepted, 3 December 2026 (the owner chose the separate uploader).

### DR-53 Pull-request CI with no secret; the admin secret in GitHub only when a workflow reads it
- **Decision:** `.github/workflows/ci.yml` runs on pull requests and on pushes to `develop` and `main` with no secret. Its steps: ruff (format and lint), pytest, the parsers' wheel (`uv build`, as the bundle builds it), the bundle files (`databricks.yml`, `resources/*.yml`) against the JSON schema of the pinned CLI (`databricks bundle schema`, checked with `check-jsonschema`), and the workflow files against GitHub's workflow schema (vendored in `check-jsonschema`). Actions are pinned by commit. The full `databricks bundle validate` and `plan` run before each deploy, as `tender-radar-ci`: from the owner's local profile until `deploy.yml` (5.1). The `tender-radar-ci` secret goes into GitHub with the first workflow that reads it (the evaluation in 3.5 or `deploy.yml` in 5.1), in an environment only `main` can use. Until then the local secret is renewed before it expires (2 January 2027).
- **Why:** `bundle validate` signs in: it resolves the principal and warehouse lookups and the current user, and without credentials it stops at "cannot configure default credentials" (1.6a). The only principal that could sign in is a workspace admin (D12), and on a pull request its secret would reach the branch's code. The schema check needs no sign-in. It rejected a misspelled key, a wrong type and a misspelled resource kind (1.6a). An admin secret that no workflow reads is risk with no use.
- **Rejected:** the admin secret on pull requests behind a required reviewer; a third, read-only principal only for validate; the secret in GitHub now, unused (build plan 1.6 as first written); a minimal `deploy.yml` now (pulled forward from 5.1, with a monthly rotation). Known gap: the schema check does not resolve `${...}` references, which the full validate before each deploy does.
- **Evidence:** 1.6a. **Status:** Accepted, 4 December 2026 (the owner chose the offline check and the later secret, D15; amends build plan 1.6).

## Ingestion

### DR-11 TED search with back-off; monthly packages for bulk
- **Decision:** Daily runs page the v3 search API at about one request a second and back off on 429; the backfill reads monthly bulk packages and keeps Polish buyers.
- **Why:** Search returned 429 at a 0.3 s pause although the published limit is 700 requests a minute. Per-notice downloads (600 per 6 minutes) would take about 50 hours for the backfill.
- **Rejected:** trusting the published rate; downloading notice by notice for the backfill.
- **Evidence:** 0.12b, 0.12c. **Status:** Superseded by DR-44 on 3 December 2026: the daily run reads packages too.

### DR-12 Backfill from 1 January 2024; AI only on target tenders
- **Decision:** Parse the XML of all Polish notices since 1 January 2024, all CPV codes; run AI extraction only on open tenders in the target divisions.
- **Why:** The owner chose the start date: analytics such as buyer spend need history, almost three years of it by December 2026. Parsing the XML needs no AI, so the whole history costs pipeline time only; AI extraction is the quota cost, so it runs on the target tenders only.
- **Rejected:** no other start date was weighed. An earlier one would add more notices in the old TED schema (DR-13). AI extraction on every notice: at about 1.1 DBU a notice (2.2e), the 330,708 notices of the backfill would cost many times the daily quota.
- **Measured (1.7, 4 December 2026):** 330,708 notices from 2 January 2024; one pipeline update parsed 231,972 of them in under 7 minutes, and rebuilding every silver table from bronze takes about 9.
- **Evidence:** 0.12, 1.7d, 1.7f. **Status:** Accepted, 2 December 2026 (D5).

### DR-13 Two parsers: eForms and the old TED schema
- **Decision:** Besides the eForms parser, a second parser maps the old `TED_EXPORT` R2.0.9 forms (F02 contract notices, F03 award notices) into the same silver tables, with a `schema_family` column.
- **Why:** January and February 2024 hold about 4,700 Polish notices in the old schema, mostly award results; skipping them would leave a hole in early 2024 analytics.
- **Rejected:** skipping and counting them; starting the backfill on 1 March 2024.
- **Evidence:** 0.13b. **Status:** Accepted, 3 December 2026 (D7). Widened by DR-51 the same day: every 2014 standard form, not only F02 and F03.

### DR-14 Procurement documents: a curated sample first
- **Decision:** A hand-curated SWZ sample carries document extraction and its evaluation. The agent says when a tender's requirements exist only in its documents and gives the link. Automatic SWZ fetching from the two largest platforms (platformazakupowa.pl, ezamowienia.gov.pl) is a later step, after checking their terms.
- **Why:** 28 of 50 notices state no requirement themselves, and the documents sit on about 20 platforms with no common API.
- **Rejected:** scraping all platforms now.
- **Evidence:** 0.13, 0.13c; 2.1a (the platforms' `robots.txt`: platformazakupowa.pl disallows its file path and logintrade its attachments, so automatic fetching from them needs their consent, not only a reading of their terms). **Status:** Accepted, 3 December 2026 (D8). Settled by DR-59 and DR-70: the largest platforms refuse fetching, so nothing is fetched by script; every open target tender gets requirements from its notice, and an SWZ a person drops into a `swz/` folder adds the rest.

### DR-44 TED packages for the daily run and the backfill; search as the check
- **Decision:** The fetcher (`ingest/`, `python -m ingest`) reads TED's daily XML package for each publication date and, for the backfill, the monthly packages, which are tars of the daily ones. It keeps notices with a buyer in Poland: for eForms, the country of a buyer organisation (the `ContractingParty` ID looked up in `efac:Organizations`) is POL; for the old schema, `ISO_COUNTRY` is PL. Search still runs, about three requests a day: its `ojs-number` names the package, and its list of the day's Polish notices is the check the manifest records (the month's total for the backfill). A failed check exits with code 3 after the files are written. The PDF that TED renders is not fetched: it repeats the XML.
- **Why:** On 3 December 2026 the filter kept exactly the 575 notices that search listed, and for January 2024 exactly the 9,303 that search counted (5,150 eForms, 4,153 old schema); a live run for 30 November to 3 December matched every day. One code path serves both runs, with one download a day instead of about 575, so TED's rate limits (0.12b) no longer shape the daily run, and a date fetched from either package gives a byte-identical file.
- **Rejected:** search paging plus single-notice downloads for the daily run (DR-11: about 600 requests and 10 minutes a day, and a second code path); reading a country inside `ContractingParty` (there is none: the party points to an organisation, which holds the address).
- **Evidence:** 1.2a, 1.2b, 1.2c, 1.2e. **Status:** Accepted, 3 December 2026 (the owner chose it); amended by DR-54 (issue folders with the year, business registration notices out of the checks).

### DR-45 One gzip JSON-lines file per publication date in the landing Volume
- **Decision:** For each publication date the fetcher writes `ted/<date>/notices.jsonl.gz`, one notice per line (publication number and date, OJ S issue, schema family, root element, buyer countries, package member, size, SHA-256, and the raw XML as text, decoded by its declared encoding), and `ted/<date>/manifest.json` (counts, the check, file hashes). The files are deterministic: records sorted, no time or name in the gzip header.
- **Why:** The backfill is about 350,000 notices. One file per notice means as many uploads (the CLI copies 8 at a time) and as many small files for Auto Loader, against about 770 files here. The files are about 11 times smaller than the XML (about 4 MB a day), Auto Loader reads gzip JSON lines natively, and bronze still keeps the raw XML. Deterministic files make a re-run or an overlap with the backfill harmless.
- **Rejected:** one XML file per notice (the spike's layout); uploading the packages and unpacking them in the pipeline (Spark does not read tar files).
- **Evidence:** 1.2b, 1.2f. **Status:** Accepted, 3 December 2026 (the owner chose it).

### DR-46 ECB rates for a fixed list of currencies
- **Decision:** The ECB fetcher asks for ten currencies against the euro (PLN, USD, GBP, CHF, CZK, HUF, RON, SEK, NOK, DKK), by default for the last 10 days, and keeps the CSV as fetched, with a manifest; a missing currency exits with code 3. The overlap between days lets a missed run heal; silver keeps one rate per currency and day.
- **Why:** Asking for every currency (`D..EUR.SP00.A`) did not answer within five minutes, while the ten from January 2024 to December 2026 answered in seconds. Polish notices use PLN and EUR, and rarely HUF, USD, RON, GBP and PEN; the ECB publishes no rate for PEN.
- **Rejected:** every currency in one request (no answer within five minutes).
- **Evidence:** 1.2d. **Status:** Accepted, 3 December 2026.

### DR-47 The daily run: the seven publication dates before today, skipping what has landed
- **Decision:** `ingest.yml` runs at 05:17 UTC every day. It fetches the seven publication dates before today (`ted-daily --recent 7 --skip-landed`) and the ECB's last 10 days, then uploads with `python -m ingest upload`: `fs mkdir` for each folder, then each file with `fs cp --overwrite`, the manifest last. A date counts as landed when its manifest is in the Volume, unless its check failed or it is a weekday that landed without an OJ S issue; those dates are fetched again. A failed check (exit 3) is uploaded, then fails the run. A package not out yet (exit 4) is a warning. A manual run takes `from`, `to` and `refetch`.
- **Why:** Leaving today out means a run never races TED's publication: a search that has nothing yet for today would write a manifest with no issue and mark the date landed. A week's window heals missed runs and outages, and the Volume itself is the state, so nothing else keeps track. Copying the manifest last means a half-done upload counts as not landed. OJ S appears on weekdays only (January 2024 has 22 daily packages, one for each weekday except New Year's Day, 1.2b, 1.3c), so a weekday without an issue gets checked again, for two search requests. A failed check still uploads: one missing notice should not hold back hundreds. The notices come from the package, so a fetch repeated on the same package writes the same bytes and only the manifest changes.
- **Rejected:** fetching today (a race with publication); a state file in the repository or a table (the Volume already holds the state); holding back folders whose check failed.
- **Consequence for 1.5:** Auto Loader reads a file once, and by default (`cloudFiles.allowOverwrites` false) does not read it again when it is overwritten. If TED ever changes a package and a refetch rewrites `notices.jsonl.gz` with other bytes, the pipeline has to notice; the manifests' SHA-256 values show it.
- **Evidence:** 1.3a to 1.3c. **Status:** Accepted, 3 December 2026.

### DR-48 The workflow names the project in its User-Agent
- **Decision:** `ingest.yml` sets `INGEST_USER_AGENT` to `tender-radar/0.1 (+<repository URL>)`, built from the workflow's own context. The code's default stays neutral (`python-urllib ingest/0.1`), so local runs send no project name.
- **Why:** An automated client of a public API should say who it is, so TED or the ECB can see whose traffic it is and find the project if they need to. The repository is public, so this reveals nothing private.
- **Rejected:** a neutral User-Agent in the workflow too (the APIs could not tell whose traffic it is); the project name in the code's default (local runs would send it).
- **Status:** Accepted, 3 December 2026 (the owner agreed).

### DR-50 The eForms parser: what it reads and how it settles unclear cases
- **Decision:** `src/tender_radar/eforms.py` turns one notice's XML into plain records, standard library only (ElementTree), so the pipeline can call it from a Python UDF: the notice, its buyers, its lots (each with selection and award criteria, result, bid counts and winners), its CPV codes and its text sections. The parser settles these cases one way:
  - **Codes** stay as eForms publishes them (notice type and form type, procedure, result, criterion and weight codes); gold maps them to labels.
  - **Text** comes in the notice's language when an element is repeated in several; amounts are `Decimal` with their currency; deadlines are timezone-aware, built from the date and the time with its offset.
  - **Placeholders are not values:** an estimate of zero or less and the award date 2000-01-01 become null.
  - **Buyers** are the contracting parties that name an organisation, numbered from 0 in notice order (0 is the lead buyer). A contracting party with no organisation of its own is not a buyer: some 2024 notices add one that only wraps the TED eSender as a service provider (1.7f, added 4 December 2026).
  - **Winners** of a lot are its own tenders that a signed contract names. With no contract, a lot whose result is `selec-w` falls back to its listed tenders ranked first or unranked.
  - **Awarded value** is the sum of the winners' tender values, and only when every winning tender states one, in one currency; otherwise null, never a partial sum.
  - **Change notices** name the changed notice by publication number or by notice UUID with a version suffix; the parser fills `changed_publication_number` or `changed_notice_uuid`, so silver can keep the latest version per procedure.
  - **Sections** are the text `tenders_get` returns and search indexes, with fixed keys: `notice`, `notice_note`, `procedure`, `exclusion_grounds`, `justification`, `change`, `modification` for the notice, and `lot`, `lot_note`, `selection_criteria`, `award_criteria`, `contract_conditions`, `guarantee`, `options`, `payment_terms` for each lot. A lot's text that repeats the notice's own is not stored again (most single-lot notices); lots that share text each keep a copy.
  - **Personal data** is left out: contact points are not read; an organisation marked as a natural person keeps only its city, region, country and size; e-mail addresses and phone numbers in free text become `[e-mail]` and `[phone]`. The TED link in every answer leads to the full notice.
- **Why:** The plan asks for exact, deterministic parsing in silver (P1). Every rule above comes from the 596 notices of 2 December 2026 (1.4a):
  - **Placeholders:** 121 of 786 lot estimates were 0, and 297 notices carried 2000-01-01, a value eSenders put in a mandatory field. Kept, they would pull averages down and date awards to 2000.
  - **Winners:** a lot result can also list the tenders ranked after the winner (14 lots that day), and one contract can cover several lots (93), so neither list alone names the winners.
  - **Awarded value:** a partial sum would understate spend without saying so.
  - **Change notices:** 116 change notices named the earlier notice by publication number and 9 by UUID.
  - **Personal data:** the text held 75 e-mail addresses and 17 phone numbers, and 13 of the addresses looked like a person's name. The agent needs neither, and the index and the model's context should not hold them.
- **Rejected:** mapping codes to labels in the parser (labels belong to gold and the glossary); treating a lot result's listed tenders as the winners; keeping zero estimates as values; keeping contact details in the text.
- **Evidence:** 1.4a; 36 test cases on eight redacted fixtures (`tests/fixtures/eforms/`). **Status:** Accepted, 3 December 2026. Since 1.4b the record classes and the rules both parsers follow are in `src/tender_radar/records.py` (DR-51).

### DR-51 The old-schema parser: every 2014 standard form, with eForms codes
- **Decision:** `src/tender_radar/ted_export.py` reads `TED_EXPORT` R2.0.9 notices into the same records as `eforms.py`. `records.py` holds the record classes and the rules both follow (placeholders, strict awarded value, masked contact details), and `notices.py` picks the parser by the root element, so silver calls one function. The parser covers every 2014 standard form, F01 to F22, not only F02 and F03; the defence forms (R2.0.8) and the `MOVE` form raise `ParseError` and go to quarantine. The parser settles these cases one way:
  - **Codes** are eForms codes wherever the Publications Office's TED XML to eForms converter (`OP-TED/ted-xml-data-converter`) maps an old value: notice subtype, notice type and form type (per form, and for F01, F08, F13, F15, F20, F21 and F22 per legal basis or notice kind), buyer legal type and activity, procedure type, result, non-award reason, award criterion type and weight code. Where the converter has no mapping the field stays null and the text keeps the information: corrigenda (F14, which the converter refuses, so no subtype), F20 modification reasons, the kind of framework agreement, company size. New fields, filled by both parsers: `legacy_form` (`F03`; null for eForms), `framework` and `sme` (the old schema says only whether there is a framework agreement and whether a contractor is an SME), and `non_award_reason`.
  - **Language:** the original form is read (`CATEGORY="ORIGINAL"`, in the notice's original language); translations are ignored.
  - **Lots and awards:** lots are the `OBJECT_DESCR` items. An award goes to a lot by its lot number, else by the numbers in it (`Część 2`, `II`, `1,2`, `1-3`; Roman numerals only as whole words and only with no Arabic digit, since `i` is Polish for "and"), else by a lot named in its title, else by an identical title, else by order when no award gives a lot number and there are as many awards as lots. A notice with one lot takes all its awards. An award naming several lots goes to each, and those lots' awarded value stays null because it cannot be split. An award that matches no lot becomes a lot of its own (its lot number, or `award <n>`), so no result is lost; a lot number given twice makes a second lot `<number> (item <n>)`.
  - **Values:** a lot's estimate is `VAL_OBJECT`, else the initial estimate in its award (V.2.3). The awarded value follows DR-50: every contract of the lot states a value, in one currency. A range (`VAL_RANGE_TOTAL`) fills the lowest and highest tender, not the awarded value.
  - **Weights:** `40%` and `40/100` are percentages (`per-exa`), `40 pkt` points (`poi-exa`); bare numbers are percentages when a lot's weights add up to 100 and plain numbers (`dec-exa`) otherwise, as the converter does. A weight that is not a number (`ocena punktowa`) keeps no weight and its text becomes the criterion's description.
  - **Deadlines:** the old schema gives a date and a local time with no offset; every buyer here is Polish, so both are read in Europe/Warsaw. The time is read as `10:00` or `10.00`, seconds optional, and anything else gives midnight; a pattern reads it because `time.fromisoformat` accepts `10.00` up to Python 3.13 and rejects it from 3.14, which made a test pass locally and fail in CI on 4 December 2026 (the backfill's 243 old-schema deadlines all read `HH:MM`). Open procedures fill the submission deadline; restricted, negotiated with a call, competitive dialogue and innovation partnership fill the participation deadline.
  - **Notice-level parts:** selection criteria, contract performance conditions and the tender guarantee belong to the notice in the 2014 forms, so each is one section without a lot, and every lot lists the selection criteria.
  - **Personal data** as in DR-50, except that the old schema does not mark natural persons, so contractor names stay as TED publishes them.
- **Why:** January 2024 holds 4,153 old-schema Polish notices (1.4b). F02 and F03 are 3,090 of them; F20 (418 contract modifications), F06 (374 utilities awards), F14 (158 corrigenda) and seven smaller forms are another 1,030, mostly results that analytics needs. The converter's mappings are the Publications Office's own, so silver stays one set of tables with codes nobody here invented. Award notices name their lots loosely: of the F03 awards, 15,980 by the exact lot number, 2,290 by none (1,537 of them in single-lot notices) and 658 by another spelling (`I` against `1`, `1,2`). With the rules above, 601 of 19,943 lots in award notices (F03, F06, F21, F22) have no award, and 80 awards that match no lot (24 notices) become lots of their own.
- **Rejected:** F02 and F03 only (D7 as first written: a quarter of the notices lost, among them every modification and utilities award); an eForms subtype for F14 (the converter has none); guessing natural persons from names; the converter's ordinal weight of 1 for a weight that is not a number (it would invent an equal weighting); splitting a shared award's value between its lots.
- **Evidence:** 1.4b; 79 test cases on fourteen redacted fixtures (`tests/fixtures/ted_export/`). **Status:** Accepted, 3 December 2026 (the owner chose all 2014 forms; widens DR-13 and D7).

### DR-52 The pipeline: parse once, unpack, quarantine; parsers as a hashed wheel
- **Decision:** One serverless pipeline, `tender-radar` (`resources/pipeline.yml`, source in `src/pipeline/`), bronze and gold in SQL, silver in Python. The job `tender-radar-daily` runs it, and `ingest.yml` starts that job after the upload.
  - **Bronze:** `ted.notices_raw` reads `ted/landing/*/notices.jsonl.gz` with Auto Loader and a fixed schema: one row per notice with its XML, the landing folder's date, the file and the ingest time. `fx.rates_raw` reads the ECB CSV files as text and types the columns it keeps. `cloudFiles.allowOverwrites` stays false, so a file is read once (DR-47).
  - **Silver:** each notice is parsed once, by `tender_radar.rows.parse_row` in a row-at-a-time Python UDF, into the private streaming table `notices_parsed`. The UDF's return type is built from the record classes (`rows.PARSED_DDL`): money and durations `DECIMAL(20,2)`, weights `DECIMAL(9,4)`, and a value too large for its column becomes null. The published streaming tables unpack it: `notices`, `buyers`, `lots`, `selection_criteria`, `award_criteria`, `winners`, `cpv_codes` and `sections`. `quarantine` takes, with the reason, what the parsers refuse (`refused`: defence and `MOVE` forms, malformed XML), any parser exception (`crash`) and a notice with no publication date (`invalid`). The expectations (a title, a main CPV code, publication date equal to the landing date, a buyer name, a lot id) warn and count; they do not drop.
  - **Gold:** the private view `current_notices` keeps the notices that no later notice changes, by publication number or by UUID. `fx_rates` holds one rate per currency and calendar day: the latest copy of each ECB rate, weekends and holidays at the last published rate, EUR as a row of its own and a PLN rate through the euro. `open_tenders` holds the lots of competition notices with the deadline ahead and no result notice for the procedure, with values in EUR and PLN at the publication date's rate. `buyer_spend` holds won lots (`selec-w`) of result notices per lead buyer and month; the buyer key is the digits of the registration number, else the name in lower case. Every gold column has a comment.
  - **The parsers reach the pipeline as a wheel** that the bundle builds (`artifacts`, `uv build --wheel --clear`) and uploads, and the pipeline's environment installs it. Its version is 0.1.0 plus a hash of the package's source (`scripts/wheel_version.py`), so the wheel's path changes when the parsers change, and only then.
  - **The job** runs as `tender-radar-ci` (D12) with one pipeline task, one run at a time (later runs queue), and grants `tender-radar-ingest` `CAN_MANAGE_RUN` (D14). `ingest.yml` finds it by name and waits for it (60 minutes at most), so a failed update fails the workflow.
- **Why:** The medallion table in the plan. Parsing is the costly step (one notice of 2 December has 309 lots) and eight tables read its output, so it runs once. A quarantine instead of a failed update means one odd notice cannot stop a day. A notice that misses an expectation is still a real tender, so it is counted, not dropped. Getting the parsers in took three tries (1.5a):
  1. The CLI's pipeline template uses `--editable ${workspace.file_path}`. The pipeline installed it, but `import tender_radar` failed. The pipeline runs `%pip install` inside a Python that is already running, and an editable install works through a `.pth` file, which Python reads only at startup.
  2. An `-e` entry for the `src` folder fails in pip: that folder has no `pyproject.toml`.
  3. A wheel goes into site-packages, so the driver and the UDF's workers both import it. The bundle uploads a wheel named in a pipeline's environment and rewrites its path.

  The bundle's `dynamic_version` patches a copy of the wheel, but the pipeline is handed the unpatched one. The pipeline also keeps its environment between updates. So the version carries the source hash instead.
- **Rejected:**
  - the template's editable install, and `-e` on the `src` folder (see Why);
  - `dynamic_version` (CLI v1.29.0 gives the pipeline the unpatched wheel);
  - putting `src` on `sys.path`, through the pipeline's root folder or `sys.path.append`, which the driver would see but the UDF's workers might not;
  - an Arrow or pandas UDF (the return type is a deep nested struct, and a day is about 600 notices);
  - parsing once per silver table;
  - dropping rows on a failed expectation.
- **Evidence:** 1.5a to 1.5c. **Status:** Accepted, 4 December 2026.

### DR-54 TED's checks leave out business registration notices; issue folders may carry the year
- **Decision:** Two fixes to the fetcher (DR-44), found in the backfill:
  - **Issue folders with the year.** A package member may be named `<date>_<year><issue>/<number>_<year>.xml` (`20240221_2024037/00108796_2024.xml`) as well as `<date>_<issue>/...`. The reader accepts the year before a three-digit issue when it is the year of the date, and skips the member otherwise ("bad issue in member name").
  - **Business registration notices out of the checks.** The day and month queries end with `AND NOT notice-type IN (brin-ecs brin-eeig)`. Those notices register a European company (SE) or a European economic interest grouping (EEIG). They name no buyer (root `BusinessRegistrationInformationNotice`, no contracting party), so the filter drops them, but search counts them under `buyer-country=POL`.
- **Why:** The first monthly run failed the check for four 2024 months. For 21 February and 23 September 2024 the reader skipped every member of the package (3,204 and 3,332, all "unexpected member name") and wrote no notices: those two daily packages name their folder with the year. For 7 June and 25 July 2024, search listed 1 and 3 notices more than the packages held, and each was a `brin-ecs` or `brin-eeig` notice; the package did hold the first one, which the filter rightly dropped. With both fixes the four months pass, and the 50 dates that passed before give byte-identical files.
- **Rejected:** keeping business registration notices (they are not procurement and have no buyer to file them under); a tolerance in the check (it would hide a lost package like 21 February); any `issue` pattern wider than the year of the date.
- **Evidence:** 1.7b, 1.7c. **Status:** Accepted, 4 December 2026 (amends DR-44).

### DR-55 The backfill: once, from a workstation, as the upload identity, in batches
- **Decision:** The backfill (D5) ran once, on 4 December 2026, from the owner's workstation, because Free Edition compute cannot reach TED (DR-11). It fetched `ted-monthly` for January 2024 to November 2026, `ted-daily` for 1 and 3 December 2026 (2 December had landed in 1.3), and `ecb --from 2024-01-01`.
  - **Identity:** `tender-radar-ingest`, the identity that writes the landing Volumes (D14), with a second OAuth secret that lived one day, kept only in a local profile and deleted with the profile afterwards (D16). The secret was never printed.
  - **Batches:** three uploads, each followed by the job `tender-radar-daily`: January 2024; February to December 2024; January 2025 to 3 December 2026. Before the next batch, each run's silver counts were checked against the parsers run locally on the same files.
  - **Only passed checks land:** a month whose search check failed was fetched again with the fixed fetcher (DR-54), and only folders whose check passed were uploaded.
- **Why:** The upload stays with the identity whose rights are only the landing Volumes, and no secret outlives the job. Batches kept each pipeline update far below the job's 60-minute timeout, and each was checked before the next went up. January alone first measured how long an update takes on a month (9,303 notices).
- **Rejected:**
  - `tender-radar-ci`'s local profile: no new secret, but an admin would write the landing files, outside D14's split.
  - `ingest.yml` by hand after the merge: daily packages only (about 700 downloads, 12 GB), several runs within its 90-minute limit, and nothing would land before the merge.
  - One upload and one pipeline run for the whole range.
- **Evidence:** 1.7a, 1.7d. **Status:** Accepted, 4 December 2026 (the owner chose the temporary secret, D16).

### DR-73 The gate's count check accounts for every TED notice of a day
- **Decision:** the Phase 1 gate's "gold row counts match TED search counts for three sampled days" is checked by `scripts/gate_counts.py`, which takes TED search's list of a day's notices (the upload's query, `day_query`) and accounts for each one by publication number: the same set in bronze, then silver or quarantine, then gold, where a notice is a current contract notice in `tender_lots`, a current result notice with a won lot in `awarded_lots`, replaced by a later notice, or left out by design (another form, a contract notice with no lot, a result notice with no won lot). It fails on any notice unaccounted, including a current notice that gold should hold and does not, and on any notice in only one of TED and bronze.
- **Why:** gold holds lots of the latest version of each notice, not notices, so no count of gold rows equals TED's count; the gate's wording needed a check that keeps its intent, that nothing TED published is lost on the way to gold. Comparing sets, not counts, catches a missing notice that an extra one would hide. The upload already compares packages with search (DR-44), and on 4 December 2026 bronze and silver counts were compared with TED's for three days (23 January 2024, 21 November 2025, 17 September 2026), so this goes on to gold, which the gate names.
- **Rejected:** a count of gold rows against TED's count (lots against notices, never equal); the silver count only (it stops before gold, where notices are dropped on purpose); counts without the sets (a missing and an extra notice cancel out); a job in the workspace (TED search is outside, and outbound internet is restricted on Free Edition).
- **Evidence:** 1.8a. **Status:** Accepted by Claude, 7 December 2026, when the owner asked for the gate's count check.

## Document intelligence

### DR-15 AI Functions for parsing and extraction
- **Decision:** `ai_parse_document` version 2.0 on procurement documents only; `ai_extract` version 2.1 with `enableCitations`, `enableConfidenceScores`, `mode` = `precision` and Polish-procurement `instructions`; low-confidence values go to a `review` schema.
- **Why:** Typed output with page citations and confidence, in SQL, with no endpoint to run. Databricks recommends the task-specific functions "for getting started" and keeps `ai_query` as "the general-purpose function" ([AI Functions](https://docs.databricks.com/aws/en/large-language-models/ai-functions), read 7 December 2026).
- **Rejected:** `ai_query` with a hand-written prompt (the fallback, not needed).
- **Evidence:** 0.3. **Status:** Accepted, 3 December 2026.

### DR-16 Chunking with `ai_prep_search`, pinned
- **Decision:** Chunk parsed documents with `ai_prep_search` (Beta, version pinned); embed `chunk_to_embed`, return `chunk_to_retrieve`.
- **Why:** Semantic chunks with title and section context; ran in a serverless pipeline in the spike (0.3). It is an AI call on every parse, so under DR-69 it belongs in the documents job rather than the pipeline; settled when 2.3 is built.
- **Rejected:** fixed-size chunking in SQL (kept as the fallback). Known limit: table-heavy DOCX chunks run long (up to 18,900 characters).
- **Evidence:** 0.3, 0.4. **Status:** Accepted, 3 December 2026.

### DR-17 Streaming tables with a reset guard for AI work
- **Decision:** AI Function tables are streaming tables with `pipelines.reset.allowed = false`, so each document is paid for once.
- **Why:** A full refresh would otherwise re-run every AI call. In practice a full refresh is accepted but leaves these tables as they are, which is the outcome wanted.
- **Rejected:** a job with a processed-files table (the fallback, not needed).
- **Evidence:** 0.5. **Status:** Accepted, 3 December 2026. Superseded on 6 December 2026 by DR-69 (D26): a pipeline update reads every file that is waiting, so streaming tables could not keep to the daily cap of DR-41, and documents are parsed and extracted in a job of their own with append-only logs.

### DR-41 A daily cap of 10 procurement documents, to start
- **Decision:** At most 10 new procurement documents a day go to `ai_parse_document` and `ai_extract`, chosen before any AI call: first in the pipeline, since 6 December 2026 in the documents job (`max_documents`, DR-69), counted across runs and retries. Parsing the notices' XML needs no AI; extracting their requirement sections, added on 6 December 2026, has a cap of its own, 40 a day (`max_notices`, DR-70).
- **Why:** A document costs about 0.4 to 0.8 DBU when parsed and extracted once (0.6), so 10 cost at most about 8 DBU, roughly what the SQL warehouse used on 3 December. That day came to about 48 DBU with no quota stop, but Free Edition does not publish its quota in DBU, and a stop would take the agent and Genie down for the rest of the day too. Repeated calls cost far more than single ones (12.3 DBU of test parsing on 3 December), which the reset guard (DR-17) prevents.
- **Rejected:** no cap (one large batch could stop compute for the day).
- **Measured (2.2e, 6 December 2026):** the estimate was about six times too low for a real SWZ under the 2.2 schema. The documents job's first run used 66.0 DBU: `ai_parse_document` 25.95 for 20 files (769 pages, about 0.034 DBU a page, as in 0.6) and `ai_extract` 40.0 for 16 extractions and one cut off (1.71 million characters), so about 1.3 DBU to parse and 2.4 to extract an SWZ, about 3.7 in all, and a day of 10 about 37 DBU. Extraction on the 35 sample notices used 38.3 DBU, about 1.1 a notice. The day used about 150 DBU (AI Functions 104.8, fit scoring 27, SQL 13) with no quota stop, and a pipeline update after about 95 DBU ran normally.
- **Next:** the cap stays at 10: the sample ends on 8 December, and afterwards only uploaded files (DR-70) use it. Check billing again once the notices of the open tenders are worked through (DR-70). The cap is the documents job's `max_documents` parameter (DR-69).
- **Evidence:** 0.6, 2.2e. **Status:** Accepted, 3 December 2026 (set from the measurement, as the build plan asked); cost measured on 6 December 2026, cap kept.

### DR-18 Fit scoring as an incremental job
- **Decision:** A job step scores open notices that have no score yet with `ai_query` and a fixed prompt and MERGEs the result; a manual "rescore all" exists.
- **Why:** An `ai_query` inside a materialized view could recompute everything.
- **Rejected:** scoring in a materialized view (DR-63 lists the alternatives rejected when the job was built).
- **Built (2.6, 5 December 2026):** the job appends each answer to a log and gold reads the latest answer per notice, instead of a MERGE, and "rescore all" is a run with `rescore=true` (DR-63).
- **Evidence:** design, 2.6a to 2.6e. **Status:** Accepted, 2 December 2026 (D4); built 5 December 2026.

### DR-63 Fit scoring from the notice text, in a job of its own
- **Decision:**
  - The job `tender-radar-fit-scoring` runs `src/jobs/fit_scoring.sql` on the SQL warehouse as `tender-radar-ci`, apart from `tender-radar-daily`, started by a table update trigger whenever the pipeline updates gold `open_tenders`.
  - Each run scores open tenders with a lot in CPV division 72 or 48 that have no score yet, newest first, at most 30 (`max_notices`), from the notice text in silver: title, buyer, procedure, deadline, lots with CPV division, plausible estimate, framework and duration, and the text sections, cut at 20,000 characters.
  - The model is `system.ai.qwen35-122b-a10b`, a job parameter, called through `ai_query` with temperature 0 and a strict JSON schema in `responseFormat`: `fit` in four levels (`strong`, `possible`, `weak`, `none`) defined in fixed instructions, a reason, the matching lots, the blockers the notice states, and whether it states any participation conditions. The instructions are versioned by a hash, not kept in the Prompt Registry.
  - Every answer is appended to silver `fit_score_log` with its input and versions, and gold `fit_scores` is a view of the latest good answer per notice, with `fit_score` from 3 to 0. A failed call is retried in later runs, three times at most: 2 of the first 63 answers came back empty with no error, and both were good when sent again (2.6e). A run with `rescore=true` also rescores notices last scored with another profile, prompt or model.
  - Gold `company_profile` keeps only the Profile and References sections of the uploaded `company-profile.md`, with a version hash. The owner uploads the file to the bronze `profile` Volume in a folder per upload date.
- **Why:**
  - A task of `tender-radar-daily` would fail the upload's workflow run whenever the model or a quota fails, and the Phase 1 gate counts those runs. A trigger on the table the pipeline updates follows the upload whenever it lands: GitHub started the 05:17 UTC upload at 14:24 on its first scheduled day, so a fixed time would often score a day late. The trigger started a run about 90 seconds after a pipeline update (2.6e); the job completion trigger would do the same but is Beta.
  - Every tender has a notice, while procurement documents are read for a sample only (2.2); so the instructions say that a condition the notice does not state is unknown, not a blocker.
  - On the same ten notices Qwen 3.5 122B named the exact unmet conditions; gpt-oss-120b was generous and Llama 3.3 70B missed a stated reference requirement (2.6b).
  - Four defined levels are steadier from a model than a number from 0 to 100, and `fit_score` still gives `tenders_find` an order.
  - Appending calls the model once per notice, where a MERGE may read its source twice; the log keeps inputs and answers for the evaluation and for comparing prompts and models.
  - The cap bounds a day's AI spend while the cost per notice is unknown: `system.billing.usage` lags by up to a day, so the cap is checked after the first week, as for documents (DR-41). 30 notices took about 75 seconds.
  - Measured on 7 December 2026 (2.6g): about 0.05 DBU a notice, so a run of 30 costs about 1.5 DBU. The cap stays, as it bounds a rescore, which is the only large run.
  - The file also explains why the company was chosen and states the expected verdict on the demo tender, which neither the scorer nor the agent may see.
  - The instructions are a literal inside one SQL statement that the job runs; the agent's prompt, which people edit and evaluate, uses the Prompt Registry (4.5).
- **Rejected:** a task in `tender-radar-daily`; a fixed schedule (the upload's start moves by hours); the job completion trigger (Beta); a MERGE into a `fit_scores` table; a score from 0 to 100; gpt-oss-120b and Llama 3.3 70B; sending the whole profile file; a materialized view (DR-18).
- **Evidence:** 2.6a to 2.6e, 2.6g. **Status:** Accepted by Claude, 5 December 2026, while building 2.6 (D4, D6). Measured against blind labels and the instructions revised on 6 December 2026 (DR-65).

### DR-65 Fit scoring measured against blind labels, and instructions v2
- **Decision:**
  - The fit scorer is measured against labels written without seeing its answers, on notices drawn by a seeded hash from the 90 scored by 6 December 2026: a sample of 10 for each level the scorer gave (`eval/fit/sample.sql`), so the precision of `strong` and `possible` is measured on 10 notices each, and a held-out set of 20 drawn from the other 50 (`eval/fit/holdout.sql`). Figures for all scored notices weight each level by its share of them. Claude wrote the 60 labels in `eval/labels/fit.jsonl` from the same notice text the scorer read, with a reason each; `eval/fit/score.py` scores them (DR-60).
  - The first instructions (`7d6643dfe2fc`) are the headline: the same level as the label on 20 of 40 (35% to 65%), within one level on 33 of 40, and higher than the label in all 20 disagreements. Weighted over the 90 scored notices, 46% (35% to 57%) the same level and 88% (81% to 94%) within one. Of the 20 sample notices on the shortlist (`strong` or `possible`), the label agrees for 9 (26% to 66%), and no notice the labels shortlist was left off it.
  - Instructions v2 (`0e2076a8f97d`) were written from the sample's errors only and fixed before the held-out notices were labelled. They add that the company's kind of work is the work its profile names, not IT in general (a CPV code for software does not make a tender fit). Unless the profile says otherwise, these are outside it: reselling or renewing licences, subscriptions or vendor support, maintaining or extending another maker's commercial product (a named hospital, ERP or cloud system), security operations and products, and infrastructure. Taking over a system built for the buyer is not another maker's product. Licences supplied with hardware only are `none`. A partner or consortium can make a fitting scope possible, never an outside one.
  - On the 20 held-out notices v2 gives the label's level for 17 (64% to 95%), v1 for 8: v2 is right where v1 is wrong on 9 and wrong where v1 is right on none (exact sign test p = 0.004). The job's own v2 run gives 18 (10 and 0, p = 0.002). On the 40 it was written from, v2 gives 28 (55% to 82%), reported as tuned.
  - v2 is deployed, and two runs with `rescore=true` rescored all 210 open target tenders on 6 December 2026: 11 strong, 37 possible, 22 weak, 140 none. `eval/fit/rescore.py` scores the labelled notices with the instructions in the working tree, through `ai_query` on the warehouse and the inputs the log stored, so a prompt change is measured before it is deployed, and writes nothing to the log.
- **Why:**
  - `tenders_find` sorts by fit by default, so an unmeasured scorer decides what the agent shows first.
  - A random 40 of the 90 would hold few `strong` notices; 10 per level measures the shortlist where it matters, and weighting by level gives the figures for all notices back.
  - Every v1 error was upward, and the reasons show why: v1 took any software or IT scope as the company's work, so licence renewals, a SOC service and maintenance of another maker's ERP came out `weak` to `strong`. A shortlist with 11 wrong of 20 costs the user a read of each.
  - Labels written before v2 ran cannot lean toward it, and only notices not used to write v2 can confirm it is better (DR-60).
- **Limits:** No person checked the labels, as for extraction (D21). The same labeller wrote v2's rules, so v2 and the labels share one view of what fits: the held-out gain shows that v2 follows that view better, not that the view is right; the owner, who wrote the profile, is the one to check it. Two v2 runs on the same inputs at temperature 0 gave the same level for 50 of 60 notices, and the label's level for 45 and 46, so a single notice's level moves between runs about one time in six. On the sample the job's run kept 8 of the 9 notices the labels shortlist (835135-2026 dropped to `weak`).
- **Rejected:** tuning on all 60 and reporting the best; a simple random sample; a numeric threshold in place of the rules (the errors were about the kind of work, not the size); scoring each notice twice to smooth the noise (twice the cost for a hint).
- **Evidence:** 2.6f. **Status:** Accepted by Claude, 6 December 2026, while reviewing the design with the owner (item 1 of the review).

### DR-59 The document sample and its labels
- **Decision:** The sample is 40 tenders: open tenders in CPV 72 and 48 with at least 7 days to their deadline and a link to their documents, 39 picked by a seeded hash within four groups by the platform hosting the documents (platformazakupowa.pl 12, e-Zamówienia 12, the ezamawiajacy.pl platforms 8, the rest 7), plus ZP 59/26, whose documents came from the spike. The owner downloads them by hand, even for this one-off sample: platformazakupowa.pl's `robots.txt` disallows its file path (`/file/get_new/`, with a crawl delay of 900 seconds), logintrade's disallows its attachments (`/zalaczniki/`), and e-Zamówienia's tender pages are a JavaScript client. Claude unpacks the downloads, keeps the SWZ and the annexes that state requirements, and fills in the sample's status. A tender whose documents cannot be used is replaced by the next pick in its group. They are uploaded to the bronze `docs` landing Volume, never to git. Labels for every document with an SWZ (35 came down) are written before extraction runs, following `eval/labels/README.md`. Claude labels all 35 end to end, at the owner's request (D21): each of the seven fields gets a value, whether the SWZ states it, and a page and a quote for every value; a script checks each quote against the text of the page it names before the label is written, and the quotes of the two scans, which have no text layer, are read from the page images and marked as checked by eye. List values carry the lot they apply to, alternatives where the SWZ accepts one set of references or another, and the final value where a change or clarification altered it. Each label records who wrote it.
- **Why:** A random pick within platform groups covers the platforms and document styles the agent will meet, without anyone choosing easy documents. Labelling 35 SWZ documents of 15 to 162 pages by hand is days of work. The extraction runs on Databricks-hosted models, not on Claude, so Claude's labels do not share its errors by construction. A quote checked against its page makes every value traceable: a reader can confirm any field in a minute, and a value with no support on its page cannot get in. The cost, accepted by the owner: no person checked the values, so agreement with a human labeller is not measured, and Claude's judgement calls (what counts as turnover, which reading of a self-contradicting SWZ) stand unless someone checks them. The evaluation reports a disagreement between extraction and label per field with both values and the quote, so a wrong label shows up when it is read.
- **Rejected:** choosing the documents by hand (biased toward clean ones); fetching them from code (DR-14: the platforms' terms come first); the owner labelling all 35 unaided (slow); the first plan of 4 December 2026, in which the owner labelled 5 blind, Claude drafted all 35 and the owner checked every field (the owner preferred to hand the labelling to Claude, D21); labels without a quote per value (nothing to check them against). After the `robots.txt` finding the owner weighed two smaller options and kept all 40 documents (4 December 2026): requirements extracted from notice text plus about 10 documents (the measure of the document path would rest on 10), and notices only (no PDF path at all).
- **Evidence:** `eval/documents/sample.csv` and `sample.sql`, drawn on 4 December 2026 from gold `open_tenders`; `eval/labels/extraction.jsonl`, 35 documents and 259 quotes (2.1c). **Status:** Accepted, 4 December 2026 (D20); labelling by Claude end to end, the same day (D21).

### DR-67 The extraction schema: per lot, a flag beside each list, in the parsers' wheel
- **Decision:** `ai_extract` reads each SWZ with the schema in `src/tender_radar/data/extraction_schema.json` and the instructions in `extraction_instructions.md`, both shipped in the parsers' wheel and checked by `tender_radar.extraction`.
  - The seven labelled fields keep the labels' names and shapes: every list item carries `lot`, references carry `alternative`, certificates `holder` and criteria `kind`.
  - Each list field, and subcontracting, has a boolean beside it: true, false when the SWZ says there is none, or empty when it does not say.
  - The labels' free-text `value_basis` becomes two enums, `vat` (gross, net) and `value_per` (each, together); sub-criteria count as their criterion's total weight.
  - Text values are in Polish, condensed from the SWZ.
  - Every extracted row carries `version()`, a hash of the schema, the instructions and the options of DR-15.
- **Why:**
  - The labels (2.1c) showed that the first schema was too flat: values per lot in 7 documents, alternative references in 2, certificates held by the bidder, its staff or a service provider.
  - With the labels' names and shapes, scoring compares field by field, and a test checks that every label item fits the schema.
  - With citations on, an empty list cites nothing, so the flag carries "the SWZ asks for no deposit" with its citation, apart from "not found"; the labels' `stated` records the same thing.
  - Enums can be filtered in SQL and compared exactly; a free-text value basis could not.
  - Polish keeps the values close to the SWZ's wording, which the citation backs, where translating while extracting would add an error. The labels' `scope` and certificate names are in English, so those are compared by meaning.
  - In the wheel, like the reference files (DR-61): the pipeline reads exactly the committed text, the wheel's version changes with it, and tests check it against the limits `ai_extract` documents (its types, enums as `labels`, 12 levels, 256 fields, instructions under 20,000 characters) without Spark. The build plan had named `src/semantics/extraction/`, which holds what the semantics job applies and which the pipeline does not read.
- **Rejected:** the first, flat schema; English text values; a free-text value basis; a status enum with a "not stated" value (an empty value says that, and a label to pick invites a guess); the schema inline in the pipeline's SQL.
- **Evidence:** the `ai_extract` documentation (schema format, options and limits, read 6 December 2026); 2.1c; first run on 6 December 2026 (2.2b, version `74e546a5080b`). **Status:** Accepted, 6 December 2026: the first run went ahead with it unchanged, as the owner let it (D22); changes after any output is read count as tuning (DR-60).

### DR-69 Documents parsed and extracted in a job of its own, the file list in the wheel
- **Decision:** The job `tender-radar-documents` (`src/jobs/documents.py`, `resources/documents_job.yml`) parses and extracts procurement documents, not the pipeline. It runs as `tender-radar-ci`, a Python file on serverless compute with the parsers' wheel installed, started by the same table update trigger as fit scoring.
  - Parse: at most `max_documents` (10) SWZ files a day (UTC) that have no good parse and fewer than three failed ones, counting the rows that earlier runs and attempts wrote that day, because serverless retries a failed task on its own and a retry would otherwise take the next files (2.2b); each file's SHA-256 is checked against the file list before `ai_parse_document` reads it, and the output is appended to silver `documents.parse_log`.
  - Extract: at most as many a day of the good parses with no good extraction under the current version (DR-67), appended to silver `documents.extraction_log`. The schema and instructions go to `ai_extract` as named parameters (2.2a).
  - Both logs are only appended to, and the AI output is stored as returned and referenced once per statement; whether a row is good is read from it. New instructions extract again from the stored parse and pay for `ai_extract` alone.
  - Which file is the SWZ comes from `src/tender_radar/data/document_files.csv`, moved from `eval/documents/files.csv` into the wheel: every downloaded file with its role, size, SHA-256 and whether it was uploaded.
- **Why:**
  - A triggered pipeline update reads every file that is waiting: Auto Loader's file limit sets the size of each batch, not the total (Auto Loader documentation, read 6 December 2026), so streaming tables could not keep to the cap of DR-41, and all 35 SWZ files would go in one update, about 14 to 28 DBU.
  - A quota stop or a model error inside the pipeline would fail the daily run that the Phase 1 gate counts; in a job of its own it fails that job only, as with fit scoring (DR-63).
  - Append-only logs keep each document paid for once, which was DR-17's aim, and keep every version's answers for evaluation.
  - A Python task, not a SQL file task: the schema and instructions live in the wheel, and a SQL file task splits at every semicolon, which the instructions contain.
  - The file list in the wheel: documents are downloaded by hand (D8) and a person decides each file's role, so a new tender's files come in through a reviewed commit, like the value reviews (DR-61), and the SHA-256 catches a file that changed in the Volume.
- **Rejected:** streaming tables in the pipeline with a reset guard (DR-17: no cap, and a failure fails the gated run); a SQL file task; a manifest per tender folder in the Volume (its own reader and checks); `ai_classify` to find the SWZ (420 files parsed instead of 35).
- **Evidence:** the Auto Loader and trigger documentation; 2.2a; the first run, 2.2b (the cap moved from per run to per day after a retry doubled it). **Status:** Accepted, 6 December 2026 (the owner accepted the recommendation, D26).

### DR-70 Requirements from the notice for every target tender, the SWZ where someone uploads it
- **Decision:** The documents job extracts the same fields, with the same schema, instructions and version, from two inputs:
  - **Notices:** the requirement sections of the latest contract notice (gold `tender_sections`: the notice and lot descriptions and notes, selection and award criteria, contract conditions, guarantee, options, payment terms; not change history or exclusion grounds), at most `max_notices` (40) a day, into silver `documents.notice_extraction_log` with the text read. `notice_scope` sets which: `sample`, the notices of the 35 labelled tenders, until their score shows what a notice alone gives (2.2d); then `open`, also every open tender of CPV divisions 72 and 48, newest first, as fit scoring takes them.
  - **SWZ files:** the labelled sample from `document_files.csv` as before, and any PDF or DOCX a person uploads to `<publication number>/swz/` in the `docs` landing Volume, with no commit: such a file has no SHA-256 to check, and its SHA-256 is stored when it is parsed.
  - Gold requirements (still to build) will say which input each value came from, and the SWZ wins where both give one.
- **Why:**
  - Procurement documents cannot be fetched by script (DR-59), and of the 212 open target tenders on 6 December 2026 the two largest document hosts are the two that refuse it (2.2c). Requirements only from hand-loaded SWZ files would cover the 35 of the sample, so questions on fields across open tenders would answer for almost none of them.
  - The notice already holds part of the answer: award criteria in 201 of the 212, a guarantee section in 97 and selection criteria in 66, and conditions also sit in the notes, as the reference condition of ZP 59/26 does (2.2c).
  - A bid manager downloads the SWZ of a tender they consider anyway; a drop into a folder, read by the next run, keeps that step to one action.
  - Same schema and version on both inputs: one scorer, one gold table, and the labels measure the notice too, as the share of each tender's requirements its notice states.
- **Rejected:** fetching documents by script (DR-59, 2.2c); extraction for every Polish notice (quota; the use case is CPV 72 and 48); separate notice labels (the SWZ labels are the truth for the tender); a file list entry and a commit for every new SWZ (kept for the labelled sample only, whose checksums keep the measurement fixed); `ai_classify` for file roles.
- **Evidence:** 2.2c; 2.2d: the notices of the 35 labelled tenders give award criteria and the deposit nearly as well as the SWZ, references half as often and certificates rarely, and a silent notice mostly comes back as unknown, not as "not required". 2.2e: about 1.1 DBU a notice. **Status:** Accepted, 6 December 2026 (the owner accepted the recommendation, D27). `notice_scope: open` since 7 December 2026, with `max_notices` kept at 40: about 44 DBU a day, so the 175 open target notices not yet read are worked through in about six days, net of the 10 or so new ones a day, which then cost about 13 DBU a day (2.2e).

### DR-71 Gold tender_requirements: one row per value, the SWZ first, a view of the logs
- **Decision:**
  - Gold `tenders.tender_requirements` is a view of the two extraction logs. Each tender takes its latest good answer from each input, the SWZ and the notice, mapped to its current notice through `earlier_versions`.
  - One row per value: each item of a list field (a reference, a certificate, a deposit, a minimum turnover, an award criterion) with typed columns, or, where a list is empty, one row that says whether the requirement applies; `subcontracting` and `joint_bids` have one row each. Every tender with an answer has every requirement, so `applies` false (the source says no) and null (the source does not say) stay apart.
  - For each tender and requirement the SWZ wins where it gives an answer, and the notice fills in where the SWZ is silent or missing (DR-70).
  - Each row says where it was read: the SWZ pages (a citation's `page_id` plus 1) or the notice's own words (adjacent citation spans merged, the section headings the job adds removed), and carries the lowest confidence of its values.
  - `lot` is the part number as the source gives it. A notice calls the one lot of an undivided tender 1 where an SWZ leaves it empty, so a tender with one lot gets none.
  - A second task of `tender-radar-documents`, a SQL file task (`src/jobs/requirements.sql`), replaces the view after every documents task, as the fit scoring job does with `fit_scores`.
  - `tenders_get` takes `requirements` as a section name and returns one `requirement` row per value, in words, with its source, pages or quote and confidence; the first call lists how many values there are and from which input. A lot asked for keeps the rows of the whole tender and of part N for `LOT-000N`.
- **Why:**
  - Questions compare tenders ("which ask for references over 1 million PLN?"), which needs typed columns, and Genie Chat mode answers from tables (D9).
  - A view reads the logs live: each day's extractions appear with no refresh, and appending stays the only write (DR-69).
  - Rows per value, not one wide row per tender: lists differ in length and by lot, and arrays of structs are hard to filter from Genie.
  - "Not stated" is the commonest answer from a notice (2.2d); read as "not required" it would make a tender look easier than it is.
- **Rejected:** a table the job refreshes (a copy to keep in step); a materialized view in the pipeline (the pipeline would wait on AI output, and changing it touches the Phase 1 gate); one view per requirement (seven objects to curate and join); both inputs side by side in gold (the logs keep both, and the scorer compares them); mapping part numbers to TED lot IDs (each source numbers its own parts).
- **Open:** the review threshold: values below it go to `review` instead of gold, set from the score of the 35 (8 December 2026); until then every value is in gold with its confidence. `tenders_get`'s description changed after the tool test of 2.7d, so that test ran again on 7 December 2026 with six questions on requirements (2.7e, DR-66): a question about one tender's requirements reaches `tenders_get`, but no model routes a question that compares tenders by a requirement's amount to a tool that can answer it, which is open for the owner.
- **In the Domain, not certified (7 December 2026):** the view carries the governed tag `public_procurement`, set by the same SQL file after the view on every run, since `CREATE OR REPLACE VIEW` drops a view's tags (2.5c), so Genie One and the Domain find it beside the metric views. It is not certified: its values come from a model and no review stands between them and gold until the review threshold is set (2.2).
  - Rejected: the tag in the semantics job's `domain.sql` (the documents job replaces the view every day, which would drop it until the next semantics run); certifying it with the other gold tables (certification tells users a person stands behind the values).
- **Evidence:** 2.2f. **Status:** Accepted by Claude, 7 December 2026: the owner chose to build gold requirements that day, before the score of the 35, and Claude settled the shape while building.

## Semantics

### DR-19 Metric views are the single source of truth for numbers
- **Decision:** Every measure goes through a metric view (YAML 1.1 with synonyms, display names and formats) and `MEASURE()`; no `SELECT *`; no LLM adds numbers up. A job SQL task applies the views. No window measures in v1.
- **Why:** One definition per number for all doors. Window measures need YAML 0.1, while synonyms and formats need 1.1. Metric views are not a bundle resource type.
- **Rejected:** each door with its own sums (Genie writing SQL over the gold tables, a total inside a table function), which can define the same number in different ways; the model adding numbers up; window measures in v1 (YAML 0.1 has no synonyms or formats).
- **Built (2.5, 4 December 2026):** `mv_tenders` over `tender_lots` and `mv_awards` over `awarded_lots`, applied by the job `tender-radar-semantics` after a deploy that changes them, not after every pipeline update, because a metric view reads its source live. The SQL file task splits a file at every semicolon, in comments and inside the `$$` YAML too, so the files keep semicolons for statement ends only; the catalog is written out, as a task parameter cannot reach inside the YAML. `MEDIAN` and `FILTER (WHERE ...)` work as measures (2.5c).
- **Evidence:** 0.7 (totals match a plain `SUM` exactly; a SQL table function can query the view). **Status:** Accepted, 2 December 2026 (decision 6, D1).

### DR-20 Certification, a Domain and a Page, by script
- **Decision:** Certify the metric views and gold tables (`system.certification_status` tag), create the Domain "Public procurement" (after its governed tag) and the glossary Page, from a setup script after each deploy. `deploy.yml` runs it as `tender-radar-ci`; Domains and Pages as a principal are untested, and the owner runs the script if they are refused.
- **Why:** They turn the definitions into modeled knowledge for Genie Ontology; none of them is a bundle resource.
- **Rejected:** comments and synonyms only (the fallback, not needed).
- **Built (2.5, 4 December 2026):** `scripts/setup_semantics.py`, run as `tender-radar-ci`, creates the governed tag `public_procurement`, the Domain on it and the Page "Tender Radar glossary" from `src/semantics/glossary.md`; it is safe to run again and updates the Page. The tags moved into the semantics job, because `CREATE OR REPLACE VIEW` drops a view's tags (a pipeline update keeps them on gold tables): its task `domain` tags the views and gold tables into the Domain as `tender-radar-ci`, and its task `certify` starts the job `tender-radar-certify`, which certifies the views and the two tables they read. That job runs as the owner (as in DR-38): the principal may assign the tag it created, but not `system.certification_status`, even on objects it owns, because certifying needs the ASSIGN permission on the governed tag besides rights on the object. The owner holds it and cannot grant it here; the docs give only a UI path, which the owner does not see (2.5d, 2.5e).
- **Rejected for certification:** the owner certifying by hand after each run (it lapses when forgotten); creating the views only when missing so a one-time certification lasts (a changed view would have to be dropped first).
- **Evidence:** 0.8 (Genie One then found the certified view and cited the Page with no table named); 2.5d, 2.5e. **Status:** Accepted, 3 December 2026; changed 4 December 2026 (tags by the jobs, certification as the owner, which the owner chose).

### DR-56 Awarded values that are publisher errors: flag, never change, review the large ones
- **Decision:** silver keeps every awarded value as published; gold and the metric views decide what a sum may include.
  - Gold gives each won lot a value status: `ok`, `implausible` (with the rule that fired) or `unreviewed` (over 1 billion PLN until a person has looked). The rules, as refined on 4 December 2026 (below): worth more than 1.25 times the notice's total (same currency), more than 10 times the lot's own estimate, more than 10 times the lot's lowest tender, or, with several winning tenders, more than 1.5 times the estimate. A total or lowest tender of 0 or below is a placeholder and ignored, and an awarded value of 0 or below counts as `no value`.
  - A review file in the repo holds a verdict per lot over 1 billion PLN, plausible or not, with a short reason: 160 lots now, about 5 a month from the daily run. Claude makes a first pass from the title against the amount; the owner spot-checks it.
  - The metric views, and `buyer_spend`, sum `ok` values and those reviewed as plausible, give the count of lots left out alongside, and put medians and counts beside every sum. The agent and Genie say how many lots a sum leaves out.
- **Why:** measured on 4 December 2026 over the 455,509 won lots with a value (1.7e):
  - Raw, the three years sum to 264,770 billion PLN, almost all of it one notice (235172-2026, rail grinding, lots of up to 101 trillion PLN) whose own notice total repeats the error. Smaller errors are common: apples at 11.3 billion PLN (a lost decimal point), potatoes for an army depot at 4.6 billion, one street in Leszno at 36.9 billion.
  - The three rules flag 6,147 lots but miss the worst ones: the estimate is there for 21% of lots and the lowest tender for 27%, and an extreme value usually comes with a wrong notice total. Hence the review above 1 billion PLN.
  - Real contracts over 1 billion PLN exist (expressway sections, rolling stock, power plants), so a plain ceiling would drop them.
  - With the flagged lots out and the 160 lots over 1 billion PLN held back, the sums are 220, 266 and 336 billion PLN for 2024, 2025 and 2026 (to 3 December); the median lot is 107,779, 112,961 and 129,600 PLN.
- **Rejected:** rules alone (they miss the worst); a plain ceiling (it drops real contracts); medians alone (they do not answer "how much"); changing or dropping values in silver; a margin of 2 times the notice's total (it would return 28.5 billion PLN, but also pass frameworks whose value adds up two suppliers' offers).
- **Built (2.5, 4 December 2026):** the table `awarded_lots` holds the status, `buyer_spend` and `mv_awards` read it, and the review file is `src/tender_radar/data/awarded_value_reviews.csv` (DR-61).
  - Gold counts the latest version of each result notice, so 139 lots over 1 billion PLN pass the rules, not 160: later versions corrected 19.
  - Claude's first pass on the 139, spot-checked by the owner on 4 December 2026: 47 plausible (rolling stock, rail lines, expressways, power plants, defence supplies, national postal and ambulance services), 89 implausible, 3 unsure. A verdict of `unsure` keeps a lot `unreviewed`, out of the sums until a person decides; a status `no value` marks lots with no value, a value of 0 or below, or no ECB rate.
  - At first, sums of `ok` values were 239.9, 294.7 and 358.9 billion PLN for 2024, 2025 and 2026 (to 3 December), with 6,071 lots left out (2.5b).
- **Rules refined (4 December 2026, D24, 2.5g):** a recheck recomputed every status apart from gold and found the same, but the rules flagged real contracts and let some errors through. The owner chose Claude's recommendation:
  - a margin of 1.25 times the notice's total instead of 1%: of the 4,620 lots the old rule flagged, 2,283 were within 1.25 times, 962 of them at exactly 1.08 or 1.23 times (one figure stated with VAT), and 74 were flagged only because the notice's total is 0;
  - placeholders of 0 or below: such totals and lowest tenders are ignored, and such awarded values count as `no value` (54 awards of -1 or below took 323 million PLN off the sums, and 276 of 0 lowered the medians);
  - `winner_count` counts winning tenders, not companies, so a consortium is one;
  - a fourth rule for frameworks whose awarded value adds up several suppliers' offers: several winning tenders and more than 1.5 times the lot's estimate (for example police SUVs at 117 million PLN against an estimate of 23 million, with five suppliers).
  - The rules now flag 3,834 lots (notice total 2,263, estimate 485, lowest tender 798, several offers 288) and reviews 89 more. The refined rules let 3 more lots over 1 billion PLN through, and Claude reviewed them (a city's public-private partnership plausible, two implausible), so the file holds 142 verdicts: 48 plausible, 91 implausible, 3 unsure.
  - Sums of `ok` values: 242.4, 299.4 and 360.9 billion PLN for 2024, 2025 and 2026 (to 3 December): 211.2, 259.3 and 308.1 billion from lots up to 1 billion PLN plus 31.2, 40.1 and 52.8 billion from the plausible ones; medians 105,810, 110,089 and 125,653 PLN. 3,926 lots are left out and 9,017 have no value. `buyer_spend` also leaves out the 2 lots whose lead buyer has neither a registration number nor a name (12.6 million PLN), which `mv_awards` counts.
  - Known limit: an award stated as a unit or monthly price (common for drugs) is too small and still summed; no rule tells it from a real small award.
- **The three `unsure` lots settled (7 December 2026):** Claude reviewed them again with comparisons in gold, for the owner to spot-check:
  - Łódź's selective waste (449661-2025, 1.71 billion PLN) is plausible: the contract runs from 1 July 2025 to 31 December 2050, about 67 million PLN a year.
  - A university hospital's drug-programme lot (130017-2026, 1.14 billion PLN) is implausible: one 12-month lot above all the hospital's drug-programme awards of 2026 (831 million PLN), whose other lots in the notice reach 28.7 million at most; read as grosze it is 11.4 million.
  - A military private cloud (241852-2026, 3.19 billion PLN) is implausible, the least certain of the three: 4.4 times the buyer's largest other award and 66 times its other awards for the same cloud (8.6 to 48.3 million PLN); read as grosze it is 31.9 million.
  - The file holds 142 verdicts: 49 plausible, 93 implausible, none unsure. The Łódź lot adds 1.71 billion PLN to the 2025 sum.
- **Rules extended (7 December 2026, D28):** the owner asked for accurate results and left the rules to Claude. The rules can only check a value against a notice total or an estimate in its currency or a lowest tender; 1,487 summed lots had none of them (12.9 billion PLN, 1.4% of the sums), 28 of them over 100 million PLN, which Claude reviewed with each winner's own tender value:
  - 15 were frameworks with several winning tenders whose lot value adds up the suppliers' offers for the whole scope (police vans: 5 offers of 31 to 37 million PLN for at most 110 vans) or repeats one figure per winner (10 times 17.6 million PLN for mowing riverbanks in one district). All 15 had no estimate, so the fourth rule could not fire. A fifth rule now flags a framework with several winning tenders and no estimate in the same currency, `several offers, no estimate`: 594 lots, 10.5 billion PLN, leave the sums.
  - 4 were notices of one procedure, the armed forces' sea freight framework for 2025 to 2032, which publishes one result notice per supplier, each with that supplier's offer for the same scope (59.5 to 797.5 million PLN for task 2). All six of its notices are `implausible` by review; no rule sees across notices.
  - 9 were single contracts that fit their scope (trams, regional trains, a town's buses for ten years, ambulance services, a solar plant, offshore support vessels): `plausible`.
  - A lot over 100 million PLN that no rule can check is now `unreviewed` until it has a verdict, as one over 1 billion PLN is. The file holds 157 verdicts: 58 plausible, 99 implausible.
  - Rejected: a 100 million PLN line for every lot (it would hold back about 1,000 lots the rules already check); counting the largest single offer of a framework instead of the sum (it changes a published value, against D17, and the framework's real ceiling is not published); leaving the lots summed (the review found 19 of 28 overstated).
- **Evidence:** 1.7e, 2.5b, 2.5g, 2.5h. **Status:** Accepted, 4 December 2026 (the owner chose the recommendation, D17); built with the metric views (2.5); rules refined the same day (D24); extended on 7 December 2026 (D28).

### DR-61 Reference data and reviews ship in the parsers' wheel
- **Decision:** the CPV division names, the voivodeship of each Polish NUTS 2 region, labels and groups for the eForms buyer legal types, and the two value review files are CSV files in `src/tender_radar/data/`. `tender_radar.reference` loads and checks each one (columns, keys, verdicts, dates, no lot reviewed twice), with tests, and the pipeline file `src/pipeline/gold/reference.py` publishes them as private materialized views that gold joins. The wheel's version hashes every file of the package, not only the Python source, so a changed CSV changes the wheel's name and the pipeline installs it (DR-52).
- **Why:** a verdict on a value is a judgement that should be read before it changes a sum, so it goes through a pull request and its history stays in git; the loader fails the pipeline update on a bad edit instead of letting it reach gold. The same path suits the small, fixed lookups.
- **Rejected:** files uploaded to a Volume (no review, no tests, and a second path to deploy); a table edited by hand (no history); the values written into the SQL as `VALUES` (long and untested).
- **Evidence:** 2.5a. **Status:** Accepted, 4 December 2026.

### DR-62 Estimated values get the same status and review as awarded values
- **Decision:** each lot in `tender_lots` gets an estimate status (`ok`, `implausible`, `unreviewed`, `no value`) like the value status of DR-56, from a review file of estimates over 1 billion PLN (`estimated_value_reviews.csv`), and an estimate of 0 or below counts as `no value` (none occur). There is no rule: contract notices carry no total value in silver, so there is nothing to compare a lot's estimate with, and the award of the same lot cannot tell which figure is wrong (below). A review row whose `lot_id` is `*` covers every lot of a notice, and the loader then refuses a row for one of its lots, so a lot gets one verdict at most; the awarded review file accepts it too. `mv_tenders` sums and averages `ok` estimates only and adds `Estimates left out`; `open_tenders` carries the status.
- **Why:** with `mv_tenders` built, the estimated value of all lots summed to 7,160 billion PLN: 502 lots over 1 billion PLN, in 17 notices, held 7,030 billion of it, and the plausible remainder is 130 billion. Two are platform test notices (250 identical lots of 22.2 billion PLN, 230 of 6 billion PLN); others are a heavy fire engine at 1.7 billion PLN or one lot of drugs for a hospital at 8 billion. A measure that is 98% errors would break the rule that every number comes from a metric view.
- **Verdicts:** Claude's first pass, spot-checked by the owner on 4 December 2026, 18 rows: three whole notices and 8 lots implausible, 6 plausible (frameworks of EU bodies), 1 unsure. Left out: 507 lots (506 implausible, 1 unsure), 7,024 billion PLN; counted: 135 billion PLN (2.5f).
  - The `unsure` estimate settled on 7 December 2026 (Claude, for the owner to spot-check): the framework for AI lab kits that NASK runs, naming the Ministry of Digital Affairs as the buyer (710257-2025, 1.65 billion PLN), is plausible, 12,000 kits for schools at about 137,000 PLN each, and the 7 tenders in its result notice (364311-2026) were 2.02 to 2.07 billion PLN. It adds 1.65 billion PLN to the counted estimates.
- **Rejected:** leaving estimates as published (the sum is meaningless); a ceiling without review (it drops real frameworks of EU bodies); a rule flagging an estimate over 10 times the award of the same lot, which the owner approved with D24 but Claude dropped after measuring it: it fires on 585 of the 48,067 lots that can be matched (10.5 billion PLN of estimates against 0.16 billion awarded), and in a sample of 16 the award was a unit or monthly price in 8 (drugs, card transaction fees, a line lease), the estimate inflated in 1 or 2, and the rest unclear (2.5g). So some inflated estimates below 1 billion PLN stay in the sums, and the glossary says so.
- **Evidence:** 2.5f, 2.5g. **Status:** Accepted, 4 December 2026: applied by Claude while building 2.5 and confirmed by the owner after the recheck (D23).

## Search

### DR-21 One AI Search endpoint, one hybrid index
- **Decision:** A STANDARD endpoint and a Delta Sync `HYBRID` index with Databricks-managed `databricks-qwen3-embedding-0-6b` embeddings, declared in the bundle, created in Phase 2. No `columns_to_sync`.
- **Why:** Tender text is full of identifiers (tender numbers, CPV codes, lot numbers), and the docs call hybrid search "particularly useful in RAG applications where source data has unique keywords such as SKUs or identifiers" ([AI Search](https://docs.databricks.com/aws/en/ai-search/ai-search), read 7 December 2026). Free Edition allows one endpoint. Qwen3 is the only served multilingual embedding model and ranked Polish and cross-language queries correctly. With `columns_to_sync`, CLI v1.29.0 plans to recreate the index on every redeploy.
- **Rejected:** a storage-optimized endpoint (no continuous sync or column selection); the English-only embedding models.
- **Evidence:** the embedding test in spike-results, Other facts; B8, 0.17b. **Status:** Accepted, 2 and 3 December 2026 (decisions 8 and 10).
- **Proposed, 6 December 2026:** the query asks for the built-in reranker (`reranker` with `columns_to_rerank`, or `DatabricksReranker` in the `databricks-ai-search` client), which per the docs re-scores the hybrid results in under a second and gains about 10 to 15%. The docs state no language support, price or release status for it, so 2.4 measures it on Polish against hybrid alone with the known-item queries of the gate; it stays optional, as the API returns the unreranked results with a warning when the reranker is unavailable (2.4a). `tenders_find` stays an exact SQL filter: a ranking model would not help a reference or a date range, and Genie's SQL cannot call `vector_search()` (0.17).

### DR-22 The agent's search tool is a local tool over the query API
- **Decision:** `tenders_search_text` is a small tool in `agent/tools/` that calls the index query API with `query_type = HYBRID`, a low `num_results` and metadata filters that the model sets as typed arguments: `tender_id` (one or several), `cpv`, `deadline_from`, `deadline_to`, `status` (`open` by default), `source` (notice, documents or both), `num_results` and `response_format`. The tool turns them into the query's filters, adds the built-in reranker if 2.4 shows it helps (DR-21), and traces its call as a retriever span, so MLflow's retrieval judges can read the passages.
- **Why:**
  - On 2 December 2026 the managed AI Search MCP tool took a query string only, no filters (A2b).
  - On 6 December 2026 the docs gave the managed tool filters, `num_results`, `HYBRID` and reranking as `_meta` parameters that the client sets, and recommended the AI Bridge `VectorSearchRetrieverTool` for Python agents (2.4a), so the choice was reopened. Tried on models (2.4b), the AI Bridge filter format, where the model writes each filter as a key with its operator and a value, gave 29 of 34 right for Qwen 3.5 122B and gpt-oss-120b against 33 of 34 with typed arguments, and 34 of 34 for Llama 4 Maverick with both: wrong where the typed tool was right on 8 calls and never the other way round. Qwen wrote "open" as a deadline equal to today, which returns only tenders closing that day, and gpt-oss filtered on a column the index does not have; typed arguments, turned into filters by code, cannot express either.
  - The tool also answers in the project's shape: results per tender ID, section and page, `concise` or `detailed`, and a message saying what to change when nothing matches.
  - The managed tool with `_meta` set by code would need as much code as this tool, on a Public Preview path, and the template's `mcp` binding passes `_meta` only to its sandbox tool.
- **Rejected:** the managed MCP search tool with the model's query only (no filters); the same tool with `_meta` filters set by code; the AI Bridge `VectorSearchRetrieverTool` with `dynamic_filter=True` (more filter errors, 2.4b). Two ideas came from the AI Bridge tool: several tender IDs in one call, and the retriever span.
- **Evidence:** A2b, B8, 2.4a, 2.4b. **Status:** Accepted, 2 December 2026 (decision 4). Reopened when the docs changed, and confirmed by the owner on 6 December 2026 after the model test (D25).

## Agent

### DR-23 One agent, four retrieval tools, no raw SQL
- **Decision:** One LangGraph agent with `tenders_find` and `tenders_get` (`uc_function` bindings, app auth), `tenders_analytics` (`genie_agent` binding, user auth) and `tenders_search_text` (local). No raw SQL tool.
- **Why:** Few, consolidated tools (P5); analytics through curated semantics instead of model-written SQL (P4); prompt injection inside a PDF cannot reach other tables.
- **Rejected:** multi-agent designs; a generic SQL tool; the `system.ai.dbsql` MCP for the agent.
- **Evidence:** B6, B7, B8. **Status:** Accepted, 2 December 2026 (decision 4). A fifth tool for memory, `memory_update`, was added on 3 December (DR-27).

### DR-64 The two table functions: owner's rights, a long-format `tenders_get`, earlier TED numbers
- **Decision:**
  - `tenders_find` and `tenders_get` are SQL table functions in `tender_radar_gold.agent`, owned by `tender-radar-ci` and applied by two SQL file tasks of `tender-radar-semantics` from `src/sql/agent_tools/`. They read gold `tender_lots`, `tender_sections` and `fit_scores` only.
  - `tenders_find` returns one row per tender, 10 a page, open tenders with the best fit first by default, with optional filters on keywords, CPV prefixes, voivodeship, buyer, estimated value, deadline, fit and status, four sort orders, and a message row for the next page or for what to change.
  - `tenders_get` returns rows of `part`, `lot_id`, `name` and `content`: without `sections`, an overview, the fit, the lots and the list of sections with their sizes; with `sections`, the text of those sections only, cut at 2,000 characters (`concise`) or 20,000 (`detailed`).
  - Gold `tender_lots` gains `buyer_reference` and `earlier_versions`, the contract notices of the same procedure that change notices replaced; `tenders_get` answers an earlier number with the current version and says so, and `tenders_find` finds a tender by any of its numbers. Gold `tender_sections` publishes the silver sections of the notices in `tender_lots`.
- **Why:**
  - A caller needs only `EXECUTE` on a SQL function, which reads its tables with its owner's rights (2.7a), so the app and Genie users get no `SELECT` on gold for these tools, and the injection boundary of DR-23 holds.
  - A long format lets the extracted requirements (2.2) and document sections (2.3) join as further parts without changing the signature the agent and the Genie Agent were tuned on.
  - Listing the sections first and returning only those asked for is the progressive disclosure of part 4: a notice's text runs to tens of thousands of characters, and a 309-lot tender has 619 sections.
  - 74,634 of 177,259 contract notices change another one, so a TED number from an alert, an e-mail or the evaluation labels is often an earlier version: the demo tender's label, 777986-2026, was replaced by 833977-2026 on 1 December 2026.
  - Ranking a whole-phrase match first lets a buyer reference such as `ZP 59/26` find its tender, though its words alone also match other references.
  - Gold `tender_sections` keeps the functions inside gold, so their owner's rights never reach silver.
- **Rejected:** grants of `SELECT` on gold to the app (the functions need none); a fixed set of wide columns for `tenders_get` (each new part would change the signature); returning all sections by default; refusing an earlier TED number; reading silver from the functions.
- **Evidence:** 2.7a to 2.7c. **Status:** Accepted by Claude, 6 December 2026, while building 2.7. `published_from` and the wording of `keywords` and `min_fit` were added the same day (DR-66).

### DR-66 Tool descriptions tried on models before the agent exists
- **Decision:**
  - `eval/tools/run.py` sends 24 questions (`eval/tools/questions.jsonl`, Polish and English, six kinds: filters, references, reading one tender, topics in words, numbers, memory; 10 more for search filters in `questions_search.jsonl`, 2.4b) to chat models through the Unity Gateway chat completions API with the five tools, and checks the first call: is it a tool the question accepts, and do its arguments pass the question's checks. `tenders_find` and `tenders_get` are read from the UC functions MCP server (`tools/list`), as the agent will see them; `tenders_search_text`, `tenders_analytics` and `memory_update` are drafts in `eval/tools/draft_tools.json` until Phase 4 builds them. `--sql-ref` replaces the two functions' text with that of a git ref, to compare two wordings paired.
  - What it changed in `tenders_find`: `keywords` is for exact words of a tender the user can name (its reference, TED number or title words), and a subject or requirement in the user's own words goes to the text search tool; `min_fit` is used only when the user asks for tenders that fit, because it leaves out every tender without a score; a new `published_from` finds tenders published or changed since a date; and the description calls fit a shortlist hint to check with `tenders_get`.
  - The test runs once per change of a description, before the deploy (about 72 model calls for three models).
- **Why:**
  - The descriptions are the prompt for tool choice, and Anthropic's tool-design guidance is to try them with a model and read the calls. Before this, no model had seen them.
  - With the first wording all three models picked the right tool for 71 of 72 questions, but reading the arguments showed two faults the first checks let pass: gpt-oss-120b added `min_fit: possible` to a request for all IT tenders in a voivodeship and to the lookup of ZP 59/26, which would hide that tender if it scored `weak` or had no score, and "published this week" had no filter, so Llama 4 Maverick sent deadline dates and the keyword `nowe`.
  - With the final wording Qwen 3.5 122B and Llama 4 Maverick pass 24 of 24 (86% to 100%) and gpt-oss-120b 23 of 24; its miss sends a request for an e-services platform for a city office to `tenders_find` as keywords. Paired against the committed wording, the new one fixes 2, 1 and 1 questions and breaks none, too few to call significant (p of 0.5 and 1).
- **Limits:** One turn, first call only, temperature 0: it tests the choice of tool and arguments, not the agent's answer. Claude wrote the questions, and the argument checks were tightened after reading the first run's calls; the questions of real users come with the evaluation set (Phase 3). The three draft tools are not yet the built ones, and the Genie binding's real tool interface is not known yet. The MCP server marks both read-only functions `destructiveHint: true` and `openWorldHint: true`, so a client that asks for approval before destructive tools would ask before these: the approval middleware has to name `memory_update` alone (D13), which Phase 4 checks.
- **Rejected:** an LLM judge (the expected tool is known, so a rule checks it); waiting for the agent before testing the descriptions; `min_fit` with a default.
- **Run again on 7 December 2026 (2.7e), after `tenders_get` gained the `requirements` section (DR-71):** six questions on requirements joined the set (40 in all, a seventh kind). On the 34 earlier questions the new wording breaks none against the 6 December one. All three models read one tender's requirements with `tenders_get` or, where accepted, a search within it (15 of 15), but only 2 of those calls asked for `requirements`; the rest asked for the notice sections, which lack the SWZ. No model sent a question comparing tenders by an amount ("which open IT tenders ask for references over 1 million PLN?") to `tenders_analytics`: gpt-oss-120b listed all open IT tenders with `tenders_find`, and Qwen and Llama searched text for the amount, which search cannot compare. Which tool answers that question is open for the owner.
- **Evidence:** 2.7d. **Status:** Accepted by Claude, 6 December 2026, while reviewing the design with the owner (items 2 and 3 of the review).

### DR-24 Agent Bricks default template, LangGraph
- **Decision:** The agent is the Agent Bricks default template (`DurableAgentServer`, LangGraph); `agent.toml` declares tools, tracing and prompts; the CLI (pinned 0.11.0, runtime library pinned too) scaffolds, binds, runs locally and inspects.
- **Why:** "For new agents written in code, Databricks recommends the Agent Bricks CLI, which serves your agent with DurableAgentServer" ([legacy agent offerings](https://docs.databricks.com/aws/en/agents/legacy/), read 7 December 2026). Required by the owner. Request-user auth and a chat UI come with the template.
- **Rejected:** the custom server template (refuses `agent.toml` bindings, ships no chat UI); Model Serving agents ([Deploy agents](https://docs.databricks.com/aws/en/agents/deploy/) keeps Model Serving for agents already deployed there, with a guide to move them, and runs new agents on Agent Runtime on Databricks Apps).
- **Evidence:** A7, B5 to B9. **Status:** Accepted, 2 December 2026 (decision 3).

### DR-25 Runtime Store on the project's Lakebase
- **Decision:** The bundle gives the app the project's Lakebase database as a `postgres` resource (`CAN_CONNECT_AND_CREATE`) and sets `DATABRICKS_AGENTBRICKS_RUNTIME_STORE_LAKEBASE_ENDPOINT` and `..._SCHEMA`.
- **Why:** The in-process store drops runs on an app restart; the managed Runtime Store cannot be created here (it needs scale-to-zero, which this tier does not give it).
- **Rejected:** the template's in-process store; the managed Runtime Store (fails here, DR-37).
- **Evidence:** 0.15 (invocations and events kept across a stop and start). **Status:** Accepted, 3 December 2026.

### DR-26 Conversation state in a Postgres checkpointer on Lakebase
- **Decision:** LangGraph `AsyncPostgresSaver` on the app's Postgres resource, in its own schema, with a fresh token from `generate_database_credential` for each new connection.
- **Why:** The template's checkpointer is in-process unless the managed Session Store exists, which Free Edition lacks. The app's role cannot create tables in `public`.
- **Current practice:** Databricks lists the self-managed Lakebase approach used here as legacy: "Use agent memory and agent sessions instead" ([legacy agent offerings](https://docs.databricks.com/aws/en/agents/legacy/), read 7 December 2026). Agent sessions are Beta and switched on from the Previews page (Agent Memory Sessions), which this workspace does not have, so this is the fallback for a Free Edition limit, not a preference. Moving over binds the managed stores in place of the checkpointer and store, with the graph and tools unchanged ([part 5](architecture/5-agent-and-chat-app.md)).
- **Rejected:** the template's in-process checkpointer (conversations lost on a restart); managed agent sessions (not available here).
- **Evidence:** 0.10c (a conversation resumed after an app stop and start). **Status:** Accepted, 3 December 2026.

### DR-27 Long-term memory in a Postgres store on Lakebase
- **Decision:** LangGraph `AsyncPostgresStore`, one namespace per actor (the signed-in user). The user's memories are loaded into the context up front with the company profile, so reading needs no tool; one tool, `memory_update`, remembers or forgets a fact (five tools in all).
- **Why:** Agent Memory Sessions is off on Free Edition, and the template's four memory tools talk only to the managed memory store.
- **Current practice:** as for DR-26: Databricks' current path for long-term memory is Agent memory ([Agent memory](https://docs.databricks.com/aws/en/agents/agent-memory/managed-memory), Beta, switched on from the Previews page), and the self-managed Lakebase approach is listed as legacy. This store is the fallback for a Free Edition limit.
- **Rejected:** managed Agent memory (not available here); the template's memory tools (they need the managed store); four custom memory tools (eight tools in all, against P5).
- **Guardrail:** `memory_update` is the agent's only write tool. It writes the signed-in user's own namespace in Lakebase, nothing in Unity Catalog, and stores only what the user said, never text from tool results. Every write needs the user's approval in the chat (DR-39), and the evaluation set includes a tender document with injected instructions to test it.
- **Evidence:** the template's `memory.py`; not yet run here (build step 4.4). **Status:** Accepted, 3 December 2026 (D10).

### DR-39 Memory writes need the user's approval
- **Decision:** `memory_update` is on the template's approval list (`REQUIRE_APPROVAL` in `agent.py`, LangChain's `HumanInTheLoopMiddleware`), restricted to approve and reject. When the agent wants to remember or forget something, the run pauses, the chat UI shows the exact tool call under "Approval required", and nothing is written until the signed-in user clicks Approve; Reject drops it. The pending call waits in the conversation checkpointer on Lakebase, and only the same signed-in user can resume it. The evaluation job answers approvals from code: it approves where a row expects a memory write and rejects otherwise, and a scorer counts unexpected write proposals, such as one after the tender document with injected instructions.
- **Why:** Text from a tender document then cannot become a memory unless the user accepts it, whatever the model is told. It is the template's own mechanism, so the project writes almost no code, keeps D10's five tools and follows current Agent Bricks practice. The memory can be a clean one-line summary, because the user sees it before it is saved.
- **Fallback:** if approval does not work in the bundle-deployed app (not yet tried there; build step 4.4 checks it), a quote check in code: `memory_update` takes an exact quote from a message the user typed in the current conversation, and the code stores that quote and refuses one it cannot find there.
- **Rejected:** the system prompt rule alone (a request, not a control); the quote check as the main control (memories keep the user's raw wording, and the model must pick the right quote); memory written outside the agent by a separate step that reads only the user's messages (an extra model call per turn on the quota, and it changes D10); fixed preference fields (a planted value can still be valid); switching the tool off once tool output is in the conversation (after the first search no memory could be saved in that session); a second model judging each write (it can be fooled the same way, and costs quota); the Unity Gateway Jailbreak guardrail (not available here, below).
- **Unity Gateway guardrails: not available here.** The owner found no Policies tab in the Unity Gateway UI (3 December 2026), so service policies are off, and Free Edition has no Previews page to switch them on. As documented: built-in Unsafe Content, Jailbreak (`system.ai.block_jailbreak`, "detects jailbreak and prompt-injection content", model input only), Hallucination (output only) and Sensitive Data Detection, plus custom LLM-judge, SQL-function and external guardrails. Service policies are Beta, and a workspace admin enables "Unity Gateway Service Policies" on the Previews page (on by default for accounts enrolled in Enhanced Unity Gateway, which this one evidently is not). They are attached in the UI only: the CLI v1.29.0 and the bundle's `model_services` resource have no guardrail fields, and the CLI's `policies` commands are ABAC grant, deny, row filter and column mask policies. Even where available, the guardrail judges everything sent to the model, so it cannot tell the user's words from document text, and a DENY ends the turn.
- **Evidence:** the template's `agent.py`, `runtime/adapter.py` and `ui/app.js` (scaffolded in round 1) and `AGENTKIT_CONTRACT.md` ("Interactive approval with user authentication"); Databricks docs, [Guardrails for AI services](https://docs.databricks.com/aws/en/data-governance/unity-catalog/service-policies/) and [built-in guardrails](https://docs.databricks.com/aws/en/data-governance/unity-catalog/service-policies/built-in-guardrails); no Policies tab in the UI (owner). **Status:** Accepted, 3 December 2026 (D13).

### DR-28 Model calls through a UC model service with a fallback
- **Decision:** The bundle declares a model service (`model_services`, in `tender_radar_gold.ai`) with a `system.ai` primary model, a fallback and a per-user rate limit; the app reads it from `AGENT_MODEL_SERVICE_AGENT`, which `agentbricks experimental models bind` and `status` also show. The model is chosen by evaluation.
- **Why:** Swapping or upgrading the model needs no code change; the fallback and rate limit protect the quota. The runtime reads only the environment variable.
- **Rejected:** a model name hard-coded in the graph.
- **Evidence:** 0.16a, 0.16. **Status:** Accepted, 3 December 2026 (decision 7).

### DR-29 The system prompt in the Prompt Registry, loaded by the agent
- **Decision:** The prompt lives in the UC Prompt Registry (`tender_radar_gold.ai`), is bound in `agent.toml` with `agentbricks experimental prompts bind`, and the agent loads it at the `production` alias. The bundle or setup script grants the app `USE CATALOG` and `USE SCHEMA`, `EXECUTE`, `CREATE FUNCTION`, `MANAGE` on the prompt schema.
- **Why:** Versioned prompts that evaluation can compare and promote. The runtime does not read the binding itself.
- **Rejected:** the prompt in code (the fallback, not needed).
- **Evidence:** 0.16. **Status:** Accepted, 3 December 2026.

### DR-30 Smoke evaluation per deploy, full evaluation weekly
- **Decision:** Deploys run about 10 questions that need only app-auth tools; the full set and all variants run weekly; variant C is scored in process in a serverless job that runs as the owner (DR-38).
- **Why:** Free Edition quotas; user-auth tools run as whoever calls the endpoint, so a CI caller would see Genie as its own identity; span data uploads from a job but not from the app.
- **Rejected:** the full set per commit or per deploy (it would spend the day's quota); scoring variant C through the deployed endpoint as the CI principal (Genie would answer as the principal, not as a user).
- **Evidence:** B7, B10, 0.18. **Status:** Accepted, 2 December 2026 (D3).

## Genie doors

### DR-31 The Genie Agent from the bundle
- **Decision:** Declare the Genie Agent with the bundle's `genie_spaces` resource from an exported `.geniespace.json`, with `tenders_find` and `tenders_get` as SQL functions next to the metric views and extracted tables.
- **Why:** The newer `genie_agents` resource calls an endpoint that returns 404 here. Genie picks a table function from its comment by itself.
- **Rejected:** the bundle's `genie_agents` resource (404 here); a Genie Agent made by hand in the UI (not reproducible, DR-08).
- **Evidence:** B12. **Status:** Accepted, 2 December 2026 (decision 5).

### DR-32 Document questions in Genie: tables in Chat mode, MCP search in Agent mode
- **Decision:** In Chat mode, and in Genie One, document questions are answered from the extracted tables, which carry the source page of each value. In Agent mode the Genie Agent also searches document text: `system.ai.dbsql` in `data_sources.mcp_connections`, with guidance to call one governed table function, `tender_radar_gold.genie.search_documents` (over `vector_search()`, with filters), kept in its own schema.
- **Why:** `vector_search()` gets 403 inside Genie's own SQL, so Chat mode cannot search. Through the dbsql MCP the SQL runs with the user's own permissions and works; it stores no credential and supports filters. Costs: one approval per conversation, Beta, Agent mode only, no service principals.
- **Rejected:** a keyword-search function (Genie ignored it in Chat mode, used it in Agent mode, but it has no ranking or stemming); the managed AI Search MCP registered as an MCP service in Unity Gateway (works, but stores a token, takes no filters and is documented as unsupported; kept on file).
- **Evidence:** 0.17, 0.17c to 0.17g. **Status:** Accepted, 3 December 2026 (D9, D9b).

### DR-33 Genie One through the ontology, no documents in Genie
- **Decision:** Genie One answers from Genie Ontology: certified metric views, the Domain, the Page and the tables. No Volume on the Genie Agent.
- **Why:** Workspace-wide door with no curation of its own; attaching a Volume is refused here.
- **Rejected:** a Volume of documents on the Genie Agent (variant A+, refused with `REQUIRED_MODEL_NOT_AVAILABLE`, DR-05); `vector_search()` in Genie's own SQL (403 on the index, DR-32).
- **Evidence:** B4, B13, 0.8. **Status:** Accepted, 2 December 2026.

### DR-58 One AI/BI dashboard over the metric views, from the bundle
- **Decision:** Step 5.5 builds one AI/BI dashboard over `mv_tenders` and `mv_awards`: spend of plausible awarded values with the number of lots left out, open tenders and their fit. Every number goes through `MEASURE()`. The bundle declares it with the `dashboards` resource from a `.lvdash.json` file in `src/semantics/`, on the project's SQL warehouse.
- **Why:** The reference architecture shows dashboards in part 7, but no step built them (found while writing the part documents). A dashboard on the metric views gives the same numbers as Genie and the agent (DR-19), and the bundle declares it like every other resource (DR-08). It comes in Phase 5 because it needs the metric views (2.5) and adds nothing the evaluation measures.
- **Rejected:** taking dashboards out of the diagram (part 7 would lose its third consumer of the metric views); a dashboard built by hand in the UI (outside the code; kept as the fallback if the resource fails here).
- **Evidence:** the `dashboards` resource is in the v1.29.0 bundle schema (`file_path`, `warehouse_id`, `dataset_catalog`); not yet deployed in this workspace. **Status:** Accepted, 4 December 2026 (D19).

## Quality

### DR-34 MLflow 3 end to end, evaluation in a serverless job
- **Decision:** Tracing to the bundle's experiment; `mlflow.genai.evaluate()` with built-in judges, a custom judge and code scorers in a serverless job; the frozen set as a UC evaluation dataset; a LoggedModel per deploy linked to traces; labeling sessions for expert review; the Prompt Registry.
- **Why:** One quality loop for every door, on `mlflow.genai.evaluate()`, the entry point of the current evaluation guide ([Evaluate and improve](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor), read 7 December 2026; the address of the earlier migration guide from Agent Evaluation now serves a page of the same title). Spans upload from a job, not from the app.
- **Rejected:** the earlier MLflow 2 Agent Evaluation API, which the current guide does not use (no page read on 7 December 2026 calls it legacy); evaluation in the app, from which span data does not upload.
- **Evidence:** B10, 0.18. **Status:** Accepted, 2 and 3 December 2026 (decision 12).

### DR-35 Judge model and quota
- **Decision:** Judges run on a `system.ai` model through `databricks:/system.ai.<model>`; the full set runs weekly, never per commit.
- **Why:** No Claude model is served here; Free Edition stops compute for the day when the quota runs out.
- **Rejected:** a Claude judge (not served here); the full set per commit (quota).
- **Evidence:** 0.18 (`make_judge` on `gpt-oss-120b`). **Status:** Accepted, 3 December 2026.

### DR-60 Scores from small samples: counts, intervals, one run before tuning
- **Decision:** Every score from the 35 labelled documents or from the evaluation set is reported as a count with its 95% Wilson interval ("31 of 35, 74% to 95%"), never as a bare percentage.
  - Extraction is scored per field per document, and for the list fields (references, criteria, certificates) also per item. Each field also says on how many documents its value is not empty, and the cases the sample has few of are shown on their own: documents with values per lot, alternative references, the two scans. A field with no variation in the sample is reported but left out of the gate, because a constant answer would score full marks: `consortium_allowed`, as every document allows joint bids.
  - The first extraction run is the headline score. The `ai_extract` schema and instructions are written from the labelling rules in `eval/labels/README.md` and committed before any extraction output is read, then run once on all 35. A later version tuned on the same documents is reported as tuned on them, and an improvement claimed from tuning is confirmed on documents not used for it.
  - Two versions, or two variants, are compared paired on the same items: count the items each gets right that the other gets wrong, and call the difference real only when an exact sign test on those items gives p below 0.05 (with nothing made worse, that takes 6 fixed).
  - A label changed after extraction output has been read needs a quote on its page that supports the new value, and the number of such changes is reported with the scores.
  - Documents added later for cases the random sample has few of form a separate set, reported on its own and never pooled with the 35.
- **Why:** 35 documents catch errors that repeat and tell a field that works from one that does not, but no finer: 31 of 35 right means a true rate between about 74% and 95%, and 12 of 16 questions in one category of the evaluation set means 50% to 90%. Some fields rest on far fewer cases (a minimum turnover in 1 document, values per lot in 7, alternative references in 2). Tuning on the documents that then score the result makes it look better than it is. No person checked the labels (D21), so changing them while reading extraction output could pull them toward the model. Each added document costs a hand download, labelling and 0.4 to 0.8 DBU (DR-41).
- **Rejected:** bare percentages (they hide how little some fields rest on); more documents now (cost, before knowing which fields need them); splitting the 35 into a tuning half and a test half (both too small to use); tuning freely on all 35 and reporting the best score.
- **Evidence:** 2.1c. **Status:** Accepted, 4 December 2026 (the owner accepted the recommendation, D22).

### DR-68 Extraction scored by rules written before the first run
- **Decision:** `eval/extraction/score.py` scores `ai_extract` against `eval/labels/extraction.jsonl` with rules committed before any output is read.
  - A list item matches a label item on structured keys: lots, amount and currency for turnover and the deposit; lots, count, minimum value with its currency and VAT basis, years back and membership of an alternative group for references, with `value_per` only where the label asks for several contracts and says each or in total; lots, holder and a shared identifier in the name for certificates (a word with a digit if the label's name has one, else an acronym); lots, kind and weight for award criteria.
  - Lots compare as sets of part numbers, and a set that names every lot of the notice counts as the whole tender. Amounts match within 1; an amount with no currency is in PLN.
  - A list field is right on a document when its items and the label's pair off one to one; items found and extracted items that match are counted too. Flags are right when they equal the label's true, false or empty. Subcontracting is right when both agree whether there is a limit; `consortium_allowed` is reported and left out of the gate.
  - Text (reference scope, turnover basis, certificate names, subcontracting limits) is listed beside its label for reading, not scored.
  - A document with no answer or an error is wrong on every field. The earliest version is the headline; later ones are compared with it paired, with an exact sign test, as tuned. Label fields corrected since the first run (`corrected_on`) are counted.
  - The report shows what each confidence threshold would send to review: wrong fields caught against right fields sent.
- **Why:**
  - DR-60 commits the schema and instructions before the first run; rules written after reading the output could lean toward it in the same way.
  - The structured keys carry what a bidder decides on (how many references of what value, the deposit, the weights), compare exactly, and need no model. The labels write scope and certificate names in English and the extraction in Polish (DR-67), so string comparison of text would score the language, not the content; a judge would add calls, cost and its own variance to 35 documents, where reading the pairs takes minutes.
  - "All lots" and "the whole tender" mean the same, and the labels use either; the notice's lot count settles it without a judgement call.
  - The review threshold for low confidence (DR-15) is set from the first run's numbers, before any value reaches gold.
- **Rejected:** an LLM judge for text equivalence (cost and variance, and nothing it decides is in the gate); exact string comparison of text (it would score the language); lots compared as written (a right answer written "1,2" for a two-lot tender would count as wrong).
- **Evidence:** tests on answers made from the labels themselves, all 35 right, and on small changes to them (`tests/test_extraction_score.py`); first used on the 16 SWZ extractions and the 35 notices of 6 December 2026 (2.2b, 2.2d). **Status:** Accepted, 6 December 2026, with DR-67: the first run went ahead with the rules unchanged.

### DR-72 The component checks in MLflow 3: rules as code scorers, labels as evaluation datasets
- **Decision:** The three checks that run before the evaluation set exists (fit scoring against blind labels, tool choice, extraction against the labels) are logged to MLflow 3 by a serverless job, `tender-radar-checks` (`eval/checks.py`, `resources/checks_job.yml`), run as `tender-radar-ci`:
  - Their labels become MLflow evaluation datasets in Unity Catalog, `tender_radar_gold.eval.fit_labels`, `tool_questions` and `extraction_labels`, merged from the repository's label files on every run.
  - Each version of a scored thing is one run of `mlflow.genai.evaluate()` on its stored answers in the experiment `tender-radar-eval`, which the bundle declares and Phase 3 adds the variants to: each fit prompt, each model and tool description variant, each extraction version per input. The answers are the outputs, the labels the expectations, and a code scorer per check returns one assessment per rule.
  - The rules stay in the scripts (`eval/fit/score.py`, `eval/tools/run.py`, `eval/extraction/score.py`), which the scorers call; each run also logs the counts with 95% intervals and the paired sign tests (DR-60) as metrics, and the script's Markdown report as `report.md`. Tests check that the scorers' assessments add up to the metrics and that the metrics are the numbers the reports print.
  - A run is logged once per check, version and digest of answers, labels and rules, so the job can run again after any change; an extraction version waits until every labelled document has an answer, so the headline is scored on all 35 (DR-68).
- **Why:** DR-34 commits the project to MLflow 3 end to end, and these checks were plain scripts whose results lived only in the docs. In MLflow, each version's result sits in one experiment, comparable with the next and with the variants of Phase 3, and the labels sit in Unity Catalog where the evaluation set will. The current evaluation guide runs `mlflow.genai.evaluate()` on evaluation datasets with scorers ([Evaluate and improve](https://docs.databricks.com/aws/en/mlflow3/genai/eval-monitor), read 7 December 2026). The expected answers are labels and tool names, so rules score them and no judge is needed, and no model is called, so a run costs only the job's serverless compute.
- **Rejected:**
  - Keeping the scripts with their results in the docs only (against DR-34; no comparison across versions).
  - Running the checks from the workstation: evaluation datasets need a Spark session, which locally means Databricks Connect matched to the serverless version, while a serverless job is the path verified in 0.18.
  - Rewriting the rules as scorers: the rules of DR-68 were committed before the first extraction output was read, so the scorers call them unchanged.
  - The fit and extraction instructions in the Prompt Registry: both run in SQL tasks (`ai_query`, `ai_extract`), which cannot load a registered prompt; they ship in the wheel with a version hash, which each run records. The agent's prompt goes to the registry as planned (DR-29).
  - LLM judges for these checks: the expected answers are known, and a judge would add cost and its own errors.
- **Evidence:** 0.18 (MLflow 3.18 in a serverless job: a UC evaluation dataset, `evaluate()`, span upload); `tests/test_checks.py`; a dry run reproduced the recorded results (fit instructions v2 17 of 20 held out, DR-65; tool choice 34, 33 and 33 of 34, DR-66; the notice extraction of 2.2d). **Status:** Accepted, 7 December 2026 (the owner agreed to move the checks into MLflow 3 before the extraction headline).

## Paths not taken

### DR-36 Legacy and out-of-reach paths avoided
- **Decision:** No Model Serving agents, Knowledge Assistant, Supervisor Agent or MLflow 2 Agent Evaluation; no Genie Search, external knowledge sources or OIDC federation (account admin needed); no Agent Memory Sessions (off).
- **Why**, item by item:
  - Knowledge Assistant and Supervisor Agent: legacy. The legacy page points to Genie Agents for low-code agents and to the Agent Bricks CLI for agents in code ([legacy agent offerings](https://docs.databricks.com/aws/en/agents/legacy/), read 7 December 2026).
  - Model Serving agents: [Deploy agents](https://docs.databricks.com/aws/en/agents/deploy/) keeps Model Serving for agents already deployed there, with a guide to move them to Apps, and runs new agents on Agent Runtime on Databricks Apps. Not called legacy there, but not the path for a new agent (DR-24).
  - MLflow 2 Agent Evaluation: the earlier API; the current evaluation guide uses `mlflow.genai.evaluate()` (DR-34).
  - Genie Search, external knowledge sources and OIDC federation: they need an account admin, which this workspace does not have.
  - Agent Memory Sessions: Beta, switched on from the Previews page, which this workspace does not have; the self-managed fallback is in DR-26 and DR-27.
- **Rejected:** building on Knowledge Assistant, Supervisor Agent or Model Serving, which Free Edition would allow: each is a path Databricks no longer recommends for new agents.
- **Evidence:** the pages above; the environment facts in `CLAUDE.md` (no account admin, no Previews page). **Status:** Accepted, 1 December 2026; reasons per item and sources added 7 December 2026.

### DR-37 `agentbricks deploy` not used
- **Decision:** The bundle deploys the Agent Bricks project; `agentbricks deploy` is not used.
- **Why:** CLI 0.11.0 always creates a managed Runtime Store, which fails with "Scale-to-zero must be enabled for this workspace tier". If a later CLI supports Free Edition, it can take over without changes to the graph or tools.
- **Rejected:** `agentbricks deploy`, the documented way to deploy to Agent Runtime ([Deploy agents](https://docs.databricks.com/aws/en/agents/deploy/)), as it fails here; the bundle deploys the same project as a Databricks App instead (DR-08).
- **Evidence:** A7. **Status:** Accepted, 2 December 2026.

## Documentation

### DR-40 The reference architecture lives in the repo as code
- **Decision:** The diagram's source is `docs/architecture/reference-architecture.html`, with its 27 icons in `docs/architecture/icons/`. `scripts/render_architecture.sh` renders `docs/reference-architecture.png` with headless Chromium at 2560 x 1508. The diagram is changed there; the Claude canvas it was drawn on is retired.
- **Why:** The README pointed readers of a public repo at a private canvas, and the PNG had fallen behind it (it still showed the text of 2 December). With the source in the repo, a design change and its diagram go into the same commit and review, and anyone can rebuild the image.
- **Rejected:** keeping the canvas as the source with a hand-exported PNG (the image drifts and the source stays out of reach); redrawing in Mermaid or another tool (loses the layout and icons for no gain).
- **Evidence:** the 27 icons match the canvas assets byte for byte (sha256), and the rendered image shows the canvas text of 3 December 2026. **Status:** Accepted, 3 December 2026 (the owner's choice).

### DR-57 Documentation: an overview, a document per architecture part, one fact in one place
- **Decision:** `plan.md` is the overview: goals, principles, Free Edition constraints, governance, repo layout, the delivery plan, open questions and sources, with one line and a link per part. The design of each numbered part of the reference architecture is in its own document in `docs/architecture/` (`1-ingest.md`, `2-lakehouse.md`, `3-document-intelligence.md`, `4-context-services.md`, `5-agent-and-chat-app.md` for parts 5 and 6, `7-genie-and-dashboards.md`, `8-quality-and-delivery.md`), each with the same six sections: where it sits (a Mermaid diagram with its neighbours in grey), how it runs (sequence or flow diagrams), design, why this way (choice, what it replaced, the decision record), limits and open items, status and code. `docs/architecture/README.md` explains the picture: the parts with their key choices, actors and use cases, how the parts connect, who runs what, what the first version got wrong, and how to render the diagram. `flows.md` and `architecture-legend.md` are merged into these and removed. A part document changes in the same commit as its code. `scripts/check_docs.py` (standard library only) checks every relative link and heading anchor in the repo's Markdown files, and `ci.yml` runs it. The root `README.md` is the map of the documents. The design doc mirrors only the overview, with links to the part documents on GitHub.
- **Why:** The plan had grown to about 600 lines that mixed cross-cutting rules with the design of every part, and three files described the same parts at three levels (plan, flows, legend), so the diagram and the legend had drifted from the build: they did not show the upload starting the pipeline job, the backfill, pull-request CI with no secret, or the value status of awarded values. One document per part, in the diagram's numbering, gives a reader who looks at a box in the picture one place to read, with the reasons and the evidence one link away, and keeps the number of documents small (eight in `architecture/`, five beside them). Links between documents break silently when a heading changes, so CI checks them.
- **Rejected:** one document per component or per decision (dozens of files); keeping `plan.md` whole and adding part documents beside it (the same facts twice); arc42 or C4 in full, with a section or a diagram level per template slot (most slots would be empty or repeat the overview); a separate `docs/README.md` index (the root README already lists the documents); an external link checker in CI (a dependency where a short script does).
- **Evidence:** the drift listed under Why, found on 4 December 2026 against the build. **Status:** Accepted, 4 December 2026 (the owner asked for part documents and accepted the recommendation, D18).
