# Part 3: extract-first document intelligence

Requirements and every other field a question can ask about are extracted into typed, cited columns at ingest, so the agent answers "what does this tender require?" from a table instead of from retrieved chunks. Two deterministic parsers structure the TED XML; AI Functions structure the procurement documents; a job scores new tenders against the company profile. This is the biggest single accuracy lever in the design. [Back to the architecture](README.md)

## Where it sits

```mermaid
flowchart LR
    BR["2 Bronze<br/>notices_raw, docs landing Volume"]
    PROF[("Company profile<br/>gold tenders.company_profile")]

    subgraph P3["3 Extract-first document intelligence, inside the pipeline and one job"]
        XP["XML parsers<br/>eForms and TED_EXPORT,<br/>plain Python in a UDF"]
        EX["Expectations and quarantine"]
        DP["ai_parse_document 2.0<br/>procurement documents only"]
        AE["ai_extract 2.1<br/>citations, confidence"]
        CK["ai_prep_search<br/>context-enriched chunks"]
        RQ["Review queue<br/>low-confidence values"]
        SEC["Sections table<br/>notice and document sections"]
        FIT["Daily fit scoring job<br/>ai_query, MERGE new notices"]
    end

    SI["2 Silver and gold tables"]
    IDX["4 AI Search index"]

    BR --> XP
    XP --> EX
    BR --> DP
    DP --> AE
    DP --> CK
    XP -->|"notice free text"| AE
    AE --> RQ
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

The XML parsers run in every pipeline update ([part 2](2-lakehouse.md#how-it-runs)). The AI steps run in the same pipeline as streaming tables with the reset guard, so each document is paid for once (DR-17). SQL filters first: open tenders, target divisions, not yet processed, under the daily cap.

```mermaid
flowchart TD
    D0[("docs.landing Volume<br/>hand-curated SWZ files (D8)")]
    N0["silver notices<br/>free-text fields"]
    F{"open, CPV 72 or 48,<br/>not processed, under cap?"}
    D1["docs_parsed<br/>ai_parse_document 2.0<br/>elements with page boxes"]
    D2["docs_extracted<br/>ai_extract 2.1, citations, confidence,<br/>precision mode, Polish instructions"]
    D3["docs_chunks<br/>ai_prep_search, pinned<br/>chunk_to_embed, chunk_to_retrieve"]
    R["review schema<br/>low-confidence values"]
    GQ["gold requirements<br/>one value per field, source page"]
    D0 --> F
    N0 --> F
    F -->|"yes"| D1
    F -->|"no: skipped, counted"| X(["no AI spend"])
    D1 --> D2
    D1 --> D3
    N0 -->|"notice text only"| D2
    D2 -->|"confidence below threshold"| R
    D2 --> GQ
    D3 -->|"change data feed on"| IDX[("AI Search index<br/>part 4")]
```

Fit scoring runs as a job task after the pipeline, not inside it:

```mermaid
flowchart LR
    F1["open tenders with no score"] --> F2["ai_query with the company profile<br/>and a fixed prompt"] --> F3["MERGE into gold fit_scores"]
    PROF[("company_profile")] --> F2
    RS["manual task: rescore all,<br/>when the profile changes"] -.-> F2
```

## Design

**Why extract first.** Questions about tenders are mostly about fields: deadline, value, minimum turnover, required references, certificates. Extracting once at ingest gives the agent exact answers it can filter and compare across thousands of tenders, which retrieval of top-k chunks cannot do. It also moves token cost out of the interactive loop into a one-off batch step (P2).

### The XML parsers

Plain Python, standard library only, so the pipeline calls them from a Python UDF and the tests run anywhere. `notices.parse` picks the parser by the root element, and both fill the same records (`records.py`), with the same rules: codes stay as eForms publishes them and gold maps them to labels; placeholders (zero estimates, the award date 2000-01-01) become null; awarded value is the sum of the winners' tender values only when every one states it, never a partial sum; contact details stay out, and a natural person's name, company ID and website are masked.

- **eForms** (`eforms.py`, DR-50): the notice, its buyers (the contracting parties that name an organisation, numbered from 0, the lead buyer; a party that only wraps the TED eSender is not a buyer, 1.7f), lots with selection and award criteria, results, bid counts and winners, CPV codes, and text sections under fixed keys. Parsed all 596 notices of 2 December 2026 without an error in 6.3 seconds (1.4a).
- **The old TED schema** (`ted_export.py`, DR-51): January 2024 still has 4,153 Polish notices in `TED_EXPORT` R2.0.9 (mostly award results) and February 582; from March 2024 there are fewer than 10 a month (0.13b). The parser reads every 2014 standard form, F01 to F22, into the same records with eForms codes where the Publications Office's converter has them, and sets `schema_family` and `legacy_form`, so the history from 1 January 2024 is complete (D7). Defence and `MOVE` forms are refused and go to quarantine.

### Procurement documents

**The chain, all in SQL inside the pipeline:**

1. `ai_parse_document(content, map('version','2.0'))` turns PDFs and DOCX files into a VARIANT of typed elements (titles, section headers, tables as HTML, footnotes) with page bounding boxes. Limits: 500 pages and 100 MB per file; use `pageRange` for longer ones. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_parse_document)
2. `ai_extract(parsed, schema, map('version','2.1', ...))` fills a JSON schema. Version 2.1 adds per-field citations (bounding boxes for parsed PDFs) and confidence scores; v1 is legacy. Pin the version explicitly, and use `mode = precision` for long documents. [Docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_extract)
3. Fields with confidence below a threshold go to a review table instead of gold.

Only procurement documents go through `ai_parse_document`. The notice PDF that TED renders repeats the XML, so parsing it would pay for text the parser already has.

**Extraction schema (first version):**

| Field | Type | Notes |
| --- | --- | --- |
| `min_annual_turnover` | number | With `currency` as an enum |
| `required_references` | array of objects | Each with `scope`, `min_value`, `years_back` |
| `required_certificates` | array of strings | For example ISO 9001, ISO 27001 |
| `wadium_amount` | number | Bid security deposit |
| `consortium_allowed` | boolean |  |
| `subcontracting_limits` | string | Free text, cited. In the spike this came back null although the SWZ allows subcontracting (0.3), so the `instructions` spell out how SWZ documents phrase it |
| `award_criteria` | array of objects | `criterion`, `weight_pct` |

The `instructions` option (up to 20,000 characters) carries domain guidance, for example how Polish SWZ documents phrase financial standing.

**What is deliberately not done.** CPV codes, buyer, country and dates come from the XML parser, not from an LLM (P1). `ai_classify` is used only for a custom label the source lacks, such as the company's own service lines.

**Validation.** The Document Parsing UI checks parse results by eye, and a labelled sample of 35 documents measures extraction accuracy per field before the schema is trusted. The labels were written before extraction runs, by Claude end to end at the owner's request: every value with a page and a quote, each quote checked by script against the text of its page, or by eye on the two scans ([labels](../../eval/labels/README.md), [DR-59](../decisions.md#dr-59-the-document-sample-and-its-labels)). No person checked the values, so where extraction and a label disagree the evaluation shows both with the quote, and a wrong label is found by reading it. Scores are counts with their 95% intervals, per field and for the cases the sample has few of; the first run, on a schema and instructions committed before any output is read, is the headline, and later tuning on the same documents is reported as such ([DR-60](../decisions.md#dr-60-scores-from-small-samples-counts-intervals-one-run-before-tuning)). The sample is 40 tenders drawn at random within platform groups ([eval/documents](../../eval/documents/README.md)). The labels are also the ground truth for field-lookup questions in the evaluation set ([part 8](8-quality-and-delivery.md#evaluation-set)).

**Cost.** AI Functions cost about 0.4 to 0.8 DBU per document parsed and extracted once (0.6), and a Free Edition quota stop would take the agent and Genie down for the rest of the day, so the pipeline sends at most 10 new documents a day, chosen in SQL before any AI call; notices are not capped, as their XML needs no AI (DR-41).

### Chunks and sections

**Chunking: `ai_prep_search` (Beta).** It takes `ai_parse_document` output and produces semantic chunks with two texts: `chunk_to_retrieve` (raw text shown to the model) and `chunk_to_embed` (the chunk enriched with title, section header, page and a one-sentence document summary). Embedding the enriched text while returning the raw text is the current Databricks way to give each chunk its document context. On the spike's SWZ the chunks averaged about 2,600 characters; on a table-heavy DOCX they averaged 8,500 and reached 18,900, because whole tables stay in one chunk (0.3), so chunk length is checked before indexing. The output is written to a Delta table with `chunk_id` as primary key and change data feed on, which the AI Search index syncs from ([part 4](4-context-services.md#search-index)) ([ai\_prep\_search docs](https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_prep_search)).

**Sections table.** One table holds the notice sections from the XML parsers and the document sections from parsing alike, keyed by tender and section, so `tenders_get` can return only the sections the agent asks for ([part 4](4-context-services.md#uc-table-functions)).

### Daily fit scoring

Fit scoring stays a workflow. A job step scores open notices that have no score yet with `ai_query` and a fixed prompt, and MERGEs the result into a gold table, so each notice is paid for once; a manual "rescore all" task runs when the company profile changes. It is not a materialized view, because a refresh could recompute every score. This is a well-defined task, so Databricks' design-pattern guidance and Anthropic's both point to a deterministic chain, not an agent (P1). The scores land in gold, so `tenders_find` returns them without any agent work at query time. Only the target divisions (CPV 72 and 48, D6) are scored.

## Why this way

| Choice | Instead of | Decision |
| --- | --- | --- |
| Extract first: structure at ingest | Retrieval over raw text as the main path (kept as variant B) | [DR-02](../decisions.md#dr-02-extract-first) |
| A second parser for the old TED schema, every 2014 standard form | Skipping early 2024; F02 and F03 only | [DR-13](../decisions.md#dr-13-two-parsers-eforms-and-the-old-ted-schema), [DR-51](../decisions.md#dr-51-the-old-schema-parser-every-2014-standard-form-with-eforms-codes) |
| eForms codes kept, placeholders null, strict awarded value, winners from signed contracts | Labels in the parser; zero estimates as values; a lot's listed tenders as winners | [DR-50](../decisions.md#dr-50-the-eforms-parser-what-it-reads-and-how-it-settles-unclear-cases) |
| `ai_parse_document` 2.0 and `ai_extract` 2.1 with citations and confidence | `ai_query` with a hand-written prompt | [DR-15](../decisions.md#dr-15-ai-functions-for-parsing-and-extraction) |
| `ai_prep_search`, version pinned | Fixed-size chunking in SQL (kept as the fallback) | [DR-16](../decisions.md#dr-16-chunking-with-ai_prep_search-pinned) |
| Streaming tables with a reset guard | A job with a processed-files table | [DR-17](../decisions.md#dr-17-streaming-tables-with-a-reset-guard-for-ai-work) |
| At most 10 new documents a day, to start | No cap | [DR-41](../decisions.md#dr-41-a-daily-cap-of-10-procurement-documents-to-start) |
| A hand-curated document sample | Scraping every buyer platform now | [DR-14](../decisions.md#dr-14-procurement-documents-a-curated-sample-first) |
| 40 tenders drawn at random within platform groups; the 35 with an SWZ labelled by Claude, a quote per value checked against its page | Documents chosen by hand; the owner labelling all 35, or 5 blind and checking Claude's drafts of the rest (D21) | [DR-59](../decisions.md#dr-59-the-document-sample-and-its-labels) |
| Scores as counts with 95% intervals; one run on a committed schema before any tuning | Bare percentages; tuning on all 35 and reporting the best score; more documents before knowing which fields need them | [DR-60](../decisions.md#dr-60-scores-from-small-samples-counts-intervals-one-run-before-tuning) |
| Fit scoring as an incremental job with MERGE | `ai_query` in a materialized view, which could recompute every score | [DR-18](../decisions.md#dr-18-fit-scoring-as-an-incremental-job) |

## Limits and open items

- `ai_prep_search` is Beta: its output schema may change on a major version, so the version is pinned, chunk length is checked, and fixed-size chunking stays as the fallback.
- The daily cap of 10 documents is checked against billing after the first week of Phase 2 (`system.billing.usage` lags by up to a day).
- Requirements are in the notice for under half of open tenders (0.13), so documents carry most extraction, and the sample is curated by hand (D8).
- Not yet tried: `ai_classify`.
- 35 documents tell a field that works from one that does not, not 85% from 92%, and the rare cases rest on fewer (a minimum turnover in 1 document, values per lot in 7, alternative references in 2). Documents are added, as a separate set, only if a field's result is borderline or the rare cases go wrong (DR-60).
- The labels (2.1c) show that the schema above is too flat for 2.2, which settles it before extraction runs:
  - values differ by lot in 7 of 35 documents (deposits, references, criteria), so list items need a lot, and the deposit and turnover become lists per lot;
  - two documents accept one set of references or another, so references need an alternative group;
  - a certificate belongs to the bidder, its staff or a service provider, and certificates about the product are not conditions for participation;
  - a minimum turnover is asked for in 1 of 35 documents; most ask for liability insurance or for nothing, and the `instructions` must keep insurance out of turnover;
  - every document allows joint bids (art. 58 Pzp), so `consortium_allowed` carries little signal;
  - a clarification made a certificate optional in one document, and another had eight changes to its SWZ; the extraction reads the SWZ only, so such values stay wrong until changes and clarifications are read too.
- Not yet built: everything after the XML parsers (Phase 2).

## Status and code

- Built: the eForms parser (1.4), the old-schema parser (1.4b) and the eSender fix (1.7f) in [build-plan.md](../build-plan.md#phase-1-data-foundation). Done: the document sample and its labels (2.1). To build: the AI tables (2.2), sections and chunks (2.3), the company profile and fit scoring (2.6) in [build-plan.md](../build-plan.md#phase-2-document-intelligence-and-search).
- Code: `src/tender_radar/` (`eforms.py`, `ted_export.py`, `records.py`, `notices.py`, `rows.py`) with tests and redacted fixtures in `tests/`; from Phase 2, the AI steps in `src/pipeline/`, the labels in `eval/labels/extraction.jsonl`, the scoring job in `src/jobs/` and `resources/fit_scoring_job.yml`.
- Evidence: 0.3 to 0.6 and 0.13 in [round 3](../spike-results.md#round-3-remaining-phase-0-checks-3-december-2026); 1.4a, 1.4b and 1.7f in [Phase 1 findings](../spike-results.md#phase-1-findings-while-building-3-december-2026).
