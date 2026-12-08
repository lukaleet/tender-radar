# Part 3: extract-first document intelligence

Requirements and every other field a question can ask about are extracted into typed, cited columns at ingest, so the agent answers "what does this tender require?" from a table instead of from retrieved chunks. Two deterministic parsers structure the TED XML; AI Functions structure the procurement documents; a job scores new tenders against the company profile. This is the biggest single accuracy lever in the design. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    BR["2 Bronze<br/>notices_raw, docs landing Volume"]
    PROF[("Company profile<br/>gold tenders.company_profile")]

    subgraph P3["3 Extract-first document intelligence: parsers in the pipeline, AI in two jobs"]
        XP["XML parsers<br/>eForms and TED_EXPORT,<br/>plain Python in a UDF"]
        EX["Expectations and quarantine"]
        DP["ai_parse_document 2.0<br/>SWZ files, in the documents job"]
        AE["ai_extract 2.1<br/>citations, confidence"]
        CK["ai_prep_search<br/>context-enriched chunks"]
        TR["tender_requirements view<br/>one row per value, the SWZ first,<br/>source and confidence, no review queue"]
        SEC["Sections table<br/>notice and document sections"]
        FIT["Daily fit scoring job<br/>ai_query on new notices,<br/>appended to a log"]
    end

    SI["2 Silver and gold tables"]
    IDX["4 AI Search index"]

    BR --> XP
    XP --> EX
    BR --> DP
    DP --> AE
    DP --> CK
    XP -->|"notice free text"| AE
    AE --> TR
    TR --> SI
    XP --> SEC
    DP --> SEC
    EX --> SI
    AE --> SI
    SEC --> SI
    CK -->|"change data feed"| IDX
    PROF --> FIT
    SI -->|"open tenders with no score"| FIT
    FIT -->|"fit_scores"| SI

    classDef neighbour fill:#f2f2f2,stroke:#b0b0b0,color:#707070
    class BR,PROF,SI,IDX neighbour
```

## How it runs

The XML parsers run in every pipeline update ([part 2](2-lakehouse.md#how-it-runs)). The AI steps run in a job of their own, `tender-radar-documents`, which each pipeline update starts, as it starts fit scoring: at most 10 SWZ files a run, chosen before any AI call, each parsed once and extracted once per schema version into logs that are only appended to. A pipeline update reads every file that is waiting, so it could not keep to the cap, and a quota stop inside it would fail the daily run (DR-69). The same job extracts the same fields from the requirement sections of contract notices, so every open target tender gets requirements without a document, and an SWZ adds the rest with page citations: a person loads it by dropping the file into `<publication number>/swz/` in the Volume, which the next run reads (DR-70).

```mermaid
flowchart TD
    D0[("docs.landing Volume<br/>hand-curated files (D8),<br/>uploads to swz/ folders")]
    L0["document_files.csv in the wheel<br/>the labelled sample: role and SHA-256"]
    N0["silver notices<br/>free-text fields"]
    F{"SWZ, not parsed yet,<br/>fewer than 3 failures,<br/>within max_documents?"}
    D1["parse_log<br/>ai_parse_document 2.0<br/>elements with page boxes"]
    D2["extraction_log<br/>ai_extract 2.1, citations, confidence,<br/>precision mode, schema from the wheel"]
    D3["chunk_log (2.3)<br/>ai_prep_search 1.0, pinned,<br/>up to 40 files a day"]
    GQ["gold tender_requirements view<br/>one row per value, the SWZ first,<br/>SWZ pages or notice quotes, confidence"]
    D0 --> F
    L0 --> F
    F -->|"yes, SHA-256 matches if listed"| D1
    F -->|"no: waits for a later run"| X(["no AI spend"])
    D1 --> D2
    D1 --> D3
    N0 -->|"requirement sections, up to 40 a day:<br/>the sample, then open CPV 72 and 48"| DN["notice_extraction_log<br/>same schema and version"]
    DN --> GQ
    D2 --> GQ
    D3 --> PS["gold search.passages<br/>document chunks and notice passages,<br/>change data feed on"]
    N0 -->|"notice sections of the tenders in scope"| PS
    PS -->|"triggered sync"| IDX[("AI Search index<br/>part 4")]
```

Fit scoring runs in a job of its own after the pipeline, not inside it:

```mermaid
flowchart LR
    TR["pipeline update of gold open_tenders<br/>(table update trigger)"] --> F1
    F1["open tenders of CPV 72 and 48<br/>with no score, newest first,<br/>at most 30 a run"] --> F2["ai_query, Qwen 3.5 122B,<br/>fixed instructions, JSON schema"] --> F3["append to silver<br/>fit_score_log"] --> F4["gold fit_scores view:<br/>latest good answer per notice"]
    PROF[("gold company_profile")] --> F2
    NT[("silver notice text<br/>sections, lots")] --> F2
    RS["manual run with rescore=true,<br/>after the profile changes"] -.-> F1
```

## Design

**Why extract first.** Questions about tenders are mostly about fields: deadline, value, minimum turnover, required references, certificates. Extracting once at ingest gives the agent exact answers it can filter and compare across thousands of tenders, which retrieval of top-k chunks cannot do. It also moves token cost out of the interactive loop into a one-off batch step (P2).

### The XML parsers

Plain Python, standard library only, so the pipeline calls them from a Python UDF and the tests run anywhere. `notices.parse` picks the parser by the root element, and both fill the same records (`records.py`), with the same rules: codes stay as eForms publishes them and gold maps them to labels; placeholders (zero estimates, the award date 2000-01-01) become null; awarded value is the sum of the winners' tender values only when every one states it, never a partial sum, and the eForms parser also reads a framework's maximum value (BT-709), which gold caps the sum at (DR-74); contact details stay out, and a natural person's name, company ID and website are masked.

- **eForms** (`eforms.py`, DR-50): the notice, its buyers (the contracting parties that name an organisation, numbered from 0, the lead buyer; a party that only wraps the TED eSender is not a buyer, 1.7f), lots with selection and award criteria, results, bid counts and winners, CPV codes, and text sections under fixed keys. Parsed all 596 notices of 2 December 2026 without an error in 6.3 seconds (1.4a).
- **The old TED schema** (`ted_export.py`, DR-51): January 2024 still has 4,153 Polish notices in `TED_EXPORT` R2.0.9 (mostly award results) and February 582; from March 2024 there are fewer than 10 a month (0.13b). The parser reads every 2014 standard form, F01 to F22, into the same records with eForms codes where the Publications Office's converter has them, and sets `schema_family` and `legacy_form`, so the history from 1 January 2024 is complete (D7). Defence and `MOVE` forms are refused and go to quarantine.

### Procurement documents

**The chain, in the documents job ([DR-69](../decisions.md#dr-69-documents-parsed-and-extracted-in-a-job-of-its-own-the-file-list-in-the-wheel)):**

1. `ai_parse_document(content, map('version','2.0'))` turns PDFs and DOCX files into a VARIANT of typed elements (titles, section headers, tables as HTML, footnotes) with page bounding boxes. Limits: 500 pages and 100 MB per file; use `pageRange` for longer ones. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_parse_document)
2. `ai_extract(parsed, schema, map('version','2.1', ...))` fills a JSON schema. Version 2.1 adds per-field citations (bounding boxes for parsed PDFs) and confidence scores; v1 is legacy. Pin the version explicitly, and use `mode = precision` for long documents. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_extract)
3. Gold `tender_requirements`, a view of both logs, gives one row per value with its source, the SWZ first ([DR-71](../decisions.md#dr-71-gold-tender_requirements-one-row-per-value-the-swz-first-a-view-of-the-logs)). Every value goes to the view with its confidence, and no review queue stands in front of it: on the 35, a confidence cut caught 2 of the 15 wrong fields at every level, and a disagreement with the notice 5 ([DR-78](../decisions.md#dr-78-extracted-values-reach-gold-with-their-source-and-accuracy-with-no-review-queue), 2.2g, 2.2h). The view joins the Domain by the tag `public_procurement`, set again after each replace, and is not certified.

Only procurement documents go through `ai_parse_document`. The notice PDF that TED renders repeats the XML, so parsing it would pay for text the parser already has.

**Extraction schema.** In `src/tender_radar/data/extraction_schema.json`, with the instructions in `extraction_instructions.md` beside it. Both ship in the parsers' wheel, so the pipeline reads exactly the committed text; `tender_radar.extraction` checks them against the limits `ai_extract` documents and names them with a version, a hash of the schema, the instructions and the options, which every extracted row carries. They were written from the labelling rules and committed before any extraction output is read (DR-60, DR-67).

| Field | Type | Notes |
| --- | --- | --- |
| `turnover_required`, `min_annual_turnover` | boolean; list of `{lot, amount, currency, basis}` | Turnover only: liability insurance and available funds are not turnover |
| `references_required`, `required_references` | boolean; list of `{lot, alternative, count, scope, min_value, currency, vat, value_per, years_back}` | `alternative` numbers the sets where the SWZ accepts one set of references or another; `vat` is gross or net, `value_per` each or together |
| `certificates_required`, `required_certificates` | boolean; list of `{lot, name, holder}` | `holder` is bidder, staff or service provider; certificates about the product are left out |
| `wadium_required`, `wadium_amount` | boolean; list of `{lot, amount, currency}` | The bid deposit, not the performance security |
| `consortium_allowed` | boolean | Every labelled document allows joint bids, so it is reported but left out of the gate (DR-60) |
| `subcontracting_limited`, `subcontracting_limits` | boolean; text | Key tasks reserved to the bidder (art. 121 Pzp) or another limit; rules for the contract stage are not limits. Null in the spike although the SWZ addressed it (0.3), so the instructions spell out how SWZ documents phrase it |
| `award_criteria` | list of `{lot, criterion, kind, weight_pct}` | `kind` is price, quality, time, warranty, staff, experience or other; sub-criteria count as their criterion's total weight |

`lot` is empty for the whole tender, a part's number, or several numbers that share a value (`1,3`). Each flag is true, false when the SWZ says there is none, or empty when it does not say: with citations on, an empty list cites nothing, so the flag carries the answer "no deposit" and its citation, and matches the labels' `stated`. Text values are in Polish, condensed from the SWZ. With citations and confidence on, every value comes back with its citations and a confidence score.

The `instructions` option (fewer than 20,000 characters; this one has about 8,200) says how Polish SWZ documents phrase each field: where the conditions for participation sit, what is and is not turnover, references against the experience of staff, certificates of the bidder against those of the product, the deposit against the performance security, and which kind each award criterion is.

**What is deliberately not done.** CPV codes, buyer, country and dates come from the XML parser, not from an LLM (P1). `ai_classify` is used only for a custom label the source lacks, such as the company's own service lines.

**Validation.** The Document Parsing UI checks parse results by eye, and a labelled sample of 35 documents measures extraction accuracy per field before the schema is trusted. The labels were written before extraction runs, by Claude end to end at the owner's request: every value with a page and a quote, each quote checked by script against the text of its page, or by eye on the two scans ([labels](../../eval/labels/README.md), [DR-59](../decisions.md#dr-59-the-document-sample-and-its-labels)). No person checked the values, so where extraction and a label disagree the evaluation shows both with the quote, and a wrong label is found by reading it. Scores are counts with their 95% intervals, per field and for the cases the sample has few of; the first run, on a schema and instructions committed before any output is read, is the headline, and later tuning on the same documents is reported as such ([DR-60](../decisions.md#dr-60-scores-from-small-samples-counts-intervals-one-run-before-tuning)). The sample is 40 tenders drawn at random within platform groups ([eval/documents](../../eval/documents/README.md)). `eval/extraction/score.py` compares extraction with the labels by rules committed before the first run: each list item matches on its structured keys (lots, amounts with their currency and VAT basis, counts, years, holder, kind, weight), a lot that names every part of the tender counts as the whole tender, and text is listed beside its label for reading rather than scored; it also shows what each confidence threshold would send to review, and `eval/extraction/agreement.py` what a disagreement with the notice would ([DR-68](../decisions.md#dr-68-extraction-scored-by-rules-written-before-the-first-run)). The labels are also the ground truth for field-lookup questions in the evaluation set ([part 8](8-quality-and-delivery.md#evaluation-set)).

**Cost.** Parsing and extracting an SWZ once costs about 3.7 DBU (1.3 to parse, 2.4 to extract), not the 0.4 to 0.8 that 0.6 estimated, and extracting the requirement sections of a notice about 1.1, most of it per call rather than per character (2.2e). A Free Edition quota stop would take the agent and Genie down for the rest of the day, so the documents job takes at most 10 SWZ files and 40 notices a day, chosen before any AI call and counted across runs and retries: about 37 and 44 DBU. Parsing the notices' XML needs no AI and has no cap (DR-41, DR-70).

### Chunks and sections

**Chunking: `ai_prep_search` (Beta), version 1.0 pinned.** It takes `ai_parse_document` output and produces semantic chunks with two texts: `chunk_to_retrieve` (raw text shown to the model) and `chunk_to_embed` (the chunk with the document title, section header, page header and footer in front). Embedding the enriched text while returning the raw text is the current Databricks way to give each chunk its document context ([ai\_prep\_search docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_prep_search)). It is an AI Function on every parse, so it runs in the documents job, not the pipeline: the job's third step chunks the latest good parse of each file, once per version, into silver `documents.chunk_log`, appended to like the other logs, at most 40 files a day (DR-16, DR-69). On the spike's SWZ the chunks averaged about 2,600 characters; on a table-heavy DOCX they averaged 8,500 and reached 18,900, because whole tables stay in one chunk (0.3).

**Passages for search.** The job's last task, `passages`, builds gold `search.passages`, the AI Search index's source ([part 4](4-context-services.md#search-index)), and asks the index to sync: each document's chunks as `ai_prep_search` returned them (a chunk over 5,000 characters split into pieces), and passages of notice text packed from gold `tender_sections`, with the tender, buyer and lot or document in front of the text the index embeds. It covers the open target tenders and every tender with chunked documents, and a MERGE writes only the passages that changed (DR-77).

**Sections table.** Gold `tender_sections` holds the notice sections from the XML parsers, keyed by tender, lot and section, so `tenders_get` can return only the sections the agent asks for ([part 4](4-context-services.md#uc-table-functions)). A document's text is read through search with the tender's ID, and its requirement values through `tenders_get`'s `requirements` section: an SWZ runs to dozens of pages, and its headings are each buyer's own (DR-77).

### Daily fit scoring

Fit scoring stays a workflow. This is a well-defined task, so Databricks' design-pattern guidance and Anthropic's both point to a deterministic chain, not an agent (P1). The job `tender-radar-fit-scoring` (`src/jobs/fit_scoring.sql`, `resources/fit_scoring_job.yml`) runs on the SQL warehouse as `tender-radar-ci`, started by a table update trigger whenever the pipeline updates gold `open_tenders`. So it follows the daily upload whenever that lands: GitHub started the 05:17 UTC upload at 14:24 on its first scheduled day (2.6e). It is a job of its own, so a model or quota failure never fails the upload's run, which the Phase 1 gate counts. It is not a materialized view, because a refresh could recompute every score (DR-18, DR-63).

- **What is scored.** Open tenders with a lot in CPV division 72 or 48 (D6) that have no score yet, newest first, at most 30 a run (the job parameter `max_notices`). About 9 new ones arrive a day, and the first runs work off the 210 that were open on 5 December 2026. A notice whose call failed is tried again in the next runs, three times at most: 2 of the first 63 answers came back empty, and both were good when sent again (2.6e).
- **What the model reads.** Fixed instructions, the company profile and the notice. The profile comes from gold `company_profile`, which keeps only the Profile and References sections of [company-profile.md](../company-profile.md), so the expected verdict on the demo tender reaches neither the scorer nor the agent. The notice is its title, the buyer with its type and voivodeship, procedure and deadline, each lot with its CPV division, plausible estimate, framework and duration, and the text sections from silver (description, lots, selection criteria, deposit, options and notes, each cut at 3,000 characters, the whole at 20,000). Procurement documents are read only for a sample (2.2), so the instructions say that a condition the notice does not state is unknown, not a blocker.
- **What it answers.** A JSON schema enforced through `responseFormat`: `fit` (`strong`, `possible`, `weak` or `none`, each defined in the instructions), a reason in one or two sentences, the matching lots, the blockers the notice states and the profile does not meet, and whether the notice states participation conditions at all.
- **What counts as the company's work.** Since 6 December 2026 (instructions v2, `0e2076a8f97d`) the instructions say that the company's kind of work is the work its profile names, not IT in general, so a software CPV code alone does not make a tender fit. Unless the profile says otherwise, reselling or renewing licences and vendor support, maintaining another maker's commercial product, security operations and products, and infrastructure are outside it; taking over a system built for the buyer is not another maker's product. Licences supplied with hardware only are `none`, and a partner can make a fitting scope possible but never an outside one (DR-65).
- **How good it is.** Claude labelled 60 scored notices without seeing the answers: 10 per level the scorer gave, and 20 held out. The first instructions gave the label's level for 20 of 40, every error upward; v2, written from those errors, gives it for 17 of the 20 held-out notices against 8 (p = 0.004). `eval/fit/rescore.py` scores the labelled notices with the instructions in the working tree before a change is deployed, and `eval/fit/score.py` reports against the labels (DR-60, DR-65).
- **The model.** `system.ai.qwen35-122b-a10b`, a job parameter. On the same ten notices it named the exact unmet conditions, where gpt-oss-120b rated a SOC service and a call centre `possible` and Llama 3.3 70B missed a requirement for two references over 1 million PLN (2.6b).
- **Where answers go.** Every answer is appended to silver `fit_score_log` with its input, the raw response and the profile, prompt and model versions; gold `fit_scores` is a view of the latest good answer per notice, with `fit_score` (3 for strong down to 0) for sorting. Appending calls the model once per notice, where a MERGE may read its source twice, and the log keeps the history for evaluation.
- **Rescore all.** A run with `rescore=true` also rescores notices last scored with another profile, prompt or model, at most `max_notices` a run (one run with 210 rescored every open target tender on 6 December 2026): after the profile changes, upload it ([part 1](1-ingest.md)), let the pipeline run, then start the job with that parameter.

The scores land in gold, so `tenders_find` returns them without any agent work at query time.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| Extract first: structure at ingest | Retrieval over raw text as the main path (kept as variant B) | [DR-02](../decisions.md#dr-02-extract-first) |
| A second parser for the old TED schema, every 2014 standard form | Skipping early 2024; F02 and F03 only | [DR-13](../decisions.md#dr-13-two-parsers-eforms-and-the-old-ted-schema), [DR-51](../decisions.md#dr-51-the-old-schema-parser-every-2014-standard-form-with-eforms-codes) |
| eForms codes kept, placeholders null, strict awarded value, winners from signed contracts | Labels in the parser; zero estimates as values; a lot's listed tenders as winners | [DR-50](../decisions.md#dr-50-the-eforms-parser-what-it-reads-and-how-it-settles-unclear-cases) |
| `ai_parse_document` 2.0 and `ai_extract` 2.1 with citations and confidence | `ai_query` with a hand-written prompt | [DR-15](../decisions.md#dr-15-ai-functions-for-parsing-and-extraction) |
| `ai_prep_search`, version pinned | Fixed-size chunking in SQL (kept as the fallback) | [DR-16](../decisions.md#dr-16-chunking-with-ai_prep_search-pinned) |
| Search passages of notices and documents with the tender in front, built by the documents job, written by a MERGE | One passage per section; chunk text with no context; a pipeline materialized view as the source; every open notice from the start | [DR-77](../decisions.md#dr-77-the-indexs-source-passages-of-notices-and-documents-built-by-the-documents-job) |
| A job of its own with logs that are only appended to, at most 10 SWZ files a day, the file list in the wheel for the labelled sample | Streaming tables in the pipeline with a reset guard (DR-17, superseded), which cannot keep to the cap; a manifest per tender folder | [DR-69](../decisions.md#dr-69-documents-parsed-and-extracted-in-a-job-of-its-own-the-file-list-in-the-wheel) |
| Requirements from the notice for every target tender, and from the SWZ where someone uploads one to `swz/` | Requirements from hand-loaded SWZ files only; fetching documents by script; extraction for every Polish notice | [DR-70](../decisions.md#dr-70-requirements-from-the-notice-for-every-target-tender-the-swz-where-someone-uploads-it) |
| Gold `tender_requirements`: a view of both logs, one row per value, every requirement for every tender read, the SWZ first, with pages or quotes | A table the job refreshes; a materialized view in the pipeline; one view per requirement; both inputs side by side | [DR-71](../decisions.md#dr-71-gold-tender_requirements-one-row-per-value-the-swz-first-a-view-of-the-logs) |
| Extracted values reach gold with their source and confidence; no review queue | A confidence threshold; a disagreement between the SWZ and the notice as the signal; a person reviewing every value; a second extraction with another model | [DR-78](../decisions.md#dr-78-extracted-values-reach-gold-with-their-source-and-accuracy-with-no-review-queue) |
| At most 10 new documents a day, to start | No cap | [DR-41](../decisions.md#dr-41-a-daily-cap-of-10-procurement-documents-to-start) |
| A hand-curated document sample | Scraping every buyer platform now | [DR-14](../decisions.md#dr-14-procurement-documents-a-curated-sample-first) |
| 40 tenders drawn at random within platform groups; the 35 with an SWZ labelled by Claude, a quote per value checked against its page | Documents chosen by hand; the owner labelling all 35, or 5 blind and checking Claude's drafts of the rest (D21) | [DR-59](../decisions.md#dr-59-the-document-sample-and-its-labels) |
| The extraction schema per lot, a flag beside each list, enums for kinds, Polish text values, shipped in the parsers' wheel | The first, flat schema; English text values; a free-text value basis; the schema inline in the pipeline's SQL | [DR-67](../decisions.md#dr-67-the-extraction-schema-per-lot-a-flag-beside-each-list-in-the-parsers-wheel) |
| Scores as counts with 95% intervals; one run on a committed schema before any tuning | Bare percentages; tuning on all 35 and reporting the best score; more documents before knowing which fields need them | [DR-60](../decisions.md#dr-60-scores-from-small-samples-counts-intervals-one-run-before-tuning) |
| Fit scoring as an incremental job | `ai_query` in a materialized view, which could recompute every score | [DR-18](../decisions.md#dr-18-fit-scoring-as-an-incremental-job) |
| Fit from the notice text, Qwen 3.5, four levels, answers appended to a log, 30 a run, a job of its own started by a table update trigger | A task of the daily job; a fixed schedule; a MERGE; a score from 0 to 100; gpt-oss-120b or Llama 3.3; the whole profile file | [DR-63](../decisions.md#dr-63-fit-scoring-from-the-notice-text-in-a-job-of-its-own) |
| Fit measured against blind labels, 10 per level and 20 held out; instructions v2 that say what the company's work is | Tuning on all 60 and reporting the best; a simple random sample; a size threshold; scoring twice to smooth the noise | [DR-65](../decisions.md#dr-65-fit-scoring-measured-against-blind-labels-and-instructions-v2) |

## Limits and open items

- `ai_prep_search` is Beta: its output schema may change on a major version, so the version (1.0) is pinned, a chunk over 5,000 characters is split before it is indexed, and fixed-size chunking stays as the fallback.
- The caps come from billing (2.2e): 6 December 2026 used about 150 DBU with no quota stop, but Free Edition does not publish its quota, so a day above that is untried. `system.billing.usage` lags by up to a day.
- The notice states award criteria for nearly every open target tender but selection criteria for about a third (2.2c), and gives references half as often as the SWZ (2.2d), so for a tender with no SWZ loaded most conditions come back unknown. SWZ files come only by hand: the sample is curated (D8) and nothing is fetched by script (DR-59).
- Not yet tried: `ai_classify`.
- About 1 gate field in 14 is wrong on the 35 (15 of 210), most in references (30 of 35 right) and certificates (29 of 35), and nothing marks which: confidence caught 2 of the 15 and a disagreement with the notice 5 (2.2g, 2.2h, DR-78). The agent's evaluation measures what that does to answers.
- 35 documents tell a field that works from one that does not, not 85% from 92%, and the rare cases rest on fewer (a minimum turnover in 1 document, values per lot in 7, alternative references in 2). Documents are added, as a separate set, only if a field's result is borderline or the rare cases go wrong (DR-60).
- The labels (2.1c) showed that the first schema was too flat, and the schema above settles it before extraction runs (DR-67):
  - values differ by lot in 7 of 35 documents (deposits, references, criteria), so every list item carries `lot`, and the deposit and turnover are lists;
  - two documents accept one set of references or another, so references carry `alternative`;
  - a certificate belongs to the bidder, its staff or a service provider (`holder`), and certificates about the product are not conditions for participation;
  - a minimum turnover is asked for in 1 of 35 documents; most ask for liability insurance or for nothing, and the instructions keep insurance out of turnover;
  - every document allows joint bids (art. 58 Pzp), so `consortium_allowed` carries little signal;
  - a clarification made a certificate optional in one document, and another had eight changes to its SWZ; the extraction reads the SWZ only, so such values stay wrong until changes and clarifications are read too.
- Fit scores judge the notice only, and a score is a shortlist hint, not a bid decision. With v2, 17 of 20 held-out notices get the label's level, but Claude wrote both the labels and v2's rules and no person has checked them, so the owner, who wrote the profile, is the one to confirm what fits (DR-65). The level of a single notice moves between runs: two v2 runs on identical inputs at temperature 0 agree on 50 of 60.
- Fit scoring costs about 0.05 DBU a notice, about 1.5 DBU for a run of 30 (2.6g, DR-63).
- Running: the documents job (2.2, DR-69), deployed on 6 December 2026; its first run parsed 20 of the 35 SWZ files and extracted 16, all without error (2.2b), and it takes 10 a day until all 35 are done (30 parsed and 26 extracted on 7 December, all 35 on 8 December). The headline on all 35: 195 of the 210 gate fields right, against 172 from the notice alone; references 30 and certificates 29 of 35 are the weakest, and confidence flags 2 of the 15 wrong fields at any threshold (2.2g). The notices of the 35 tenders were extracted the same evening (2.2d): award criteria and the deposit nearly as well as from the SWZ, references half as often, certificates rarely; since 7 December every open target tender follows, newest first, 40 a day (about 1.1 DBU each, 2.2e). Built on 7 December: gold `tender_requirements` and the `requirements` section of `tenders_get` (DR-71, 2.2f). No review queue: neither confidence nor a disagreement with the notice marks the wrong values, so values reach gold with their source and confidence (2.2h, DR-78, 8 December 2026). Chunks of every good parse since 7 December (2.3).

## Status and code

- Built: the eForms parser (1.4), the old-schema parser (1.4b) and the eSender fix (1.7f) in [build-plan.md](../build-plan.md#phase-1-data-foundation). Done: the document sample and its labels (2.1), the company profile and fit scoring (2.6). Written: the extraction schema and instructions, the scorer, the documents job and gold `tender_requirements` (2.2; DR-67 to DR-71). Built on 7 December 2026: the chunks and the search passages (2.3; 2.3a, 2.3b). The review queue (2.2) was dropped on 8 December 2026 ([DR-78](../decisions.md#dr-78-extracted-values-reach-gold-with-their-source-and-accuracy-with-no-review-queue)); nothing of Phase 2 is left to build here ([build-plan.md](../build-plan.md#phase-2-document-intelligence-and-search)).
- Code: `src/tender_radar/` (`eforms.py`, `ted_export.py`, `records.py`, `notices.py`, `rows.py`; `extraction.py` with `data/extraction_schema.json` and `data/extraction_instructions.md`, scored by `eval/extraction/score.py`, compared with the notice by `eval/extraction/agreement.py`) with tests; the documents job in `src/jobs/documents.py` and `resources/documents_job.yml` with gold `tender_requirements` in `src/jobs/requirements.sql`, its file list in `src/tender_radar/data/document_files.csv` and redacted fixtures in `tests/`; from Phase 2, the AI steps in `src/pipeline/`, the labels in `eval/labels/extraction.jsonl`, the company profile in `src/pipeline/bronze/company_profile.sql` and `src/pipeline/gold/company_profile.sql`, the scoring job in `src/jobs/fit_scoring.sql` and `resources/fit_scoring_job.yml`, its labels in `eval/labels/fit.jsonl` and its evaluation in `eval/fit/`; the passages task in `src/jobs/passages.py` with `src/tender_radar/passages.py`.
- Evidence: 0.3 to 0.6 and 0.13 in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026); 1.4a, 1.4b and 1.7f in [Phase 1 findings](../spike-results.md#phase-1-findings-while-building-3-december-2026); 2.2a to 2.2h, 2.3a, 2.3b and 2.6a to 2.6f in [Phase 2 findings](../spike-results.md#phase-2-findings-while-building-4-december-2026).
