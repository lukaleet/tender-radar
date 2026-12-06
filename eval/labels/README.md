# Labels

Two sets: the extraction labels in [extraction.jsonl](extraction.jsonl) (most of this page) and the fit labels in [fit.jsonl](fit.jsonl) ([at the end](#fit-labels)).

## Extraction labels

The correct values for the seven fields that extraction (build plan 2.2) reads from each SWZ, written before extraction runs ([DR-59](../../docs/decisions.md#dr-59-the-document-sample-and-its-labels)). They measure extraction accuracy per field (the Phase 2 gate) and give the expected facts for the field-lookup questions of the evaluation set ([part 8](../../docs/architecture/8-quality-and-delivery.md#evaluation-set)).

### Who labelled them

Claude (Opus 5.5, in Claude Code) labelled all 35 documents with an SWZ on 4 December 2026, at the owner's request (D21). The first plan had the owner label 5 blind and check Claude's drafts; the owner chose to have Claude do it end to end instead. What follows from that:

- **Every value has a page and a quote** from the SWZ, and a script checked each quote against the text of the page it names before the label was written: 238 of the 259 quotes. A quote that was not on its page stopped the write until the page was corrected.
- **The two scans (804666-2026, 842368-2026) have no text layer**, so their 21 quotes were read from the page images and are marked `"checked": "by eye (scan)"`; they are transcriptions, not copies.
- **No person checked the values.** Agreement with a human labeller is not measured. Anyone can check a field by opening the page it names. Field-level checks by the owner are welcome and should be recorded in `note`.
- **The extraction models are not Claude.** `ai_extract` runs on Databricks-hosted models, so the labels do not share their errors by construction. A judgement call in the labels (below) can still count against a correct extraction; the evaluation reports those cases rather than hiding them.

### The file

[extraction.jsonl](extraction.jsonl) has one line per document:

```json
{"publication_number": "804666-2026", "case_number": "13/UE/PN/D/2026", "language": "pl",
 "main_file": "SWZ z dnia 17.11.2026.pdf",
 "fields": {"wadium_amount": {"value": [], "stated": true,
   "evidence": [{"file": "SWZ z dnia 17.11.2026.pdf", "page": 24,
                 "quote": "Zamawiający nie wymaga wniesienia wadium.", "checked": "by eye (scan)"}],
   "note": ""}, "...": {}},
 "labelled_by": "claude", "labelled_on": "2026-12-04"}
```

`case_number` is the buyer's reference (`null` where the SWZ gives none). `main_file` is the SWZ; evidence may also cite a change or clarification file from the same folder of the `docs` landing Volume. Each field has:

| Key | Meaning |
| --- | --- |
| `value` | The value, in the shape below |
| `stated` | `true` when the SWZ addresses the field explicitly, even to say there is none; `false` when the value is inferred from silence (for example no reservation of key tasks found) |
| `evidence` | A list of `{file, page, quote, checked}`; Word documents add `page_source`, because their page numbers come from a LibreOffice render to PDF |
| `note` | Anything a reader needs: a judgement call, a change that altered the value, a related condition that is not the field |

### The fields

Every item in a list carries `lot`: `null` for the whole tender, `"2"` for one lot, `"1,3"` for several lots with the same value. Lots are the SWZ's parts, `pakiety` or `zadania`.

| Field | `value` | Rules |
| --- | --- | --- |
| `min_annual_turnover` | List of `{lot, amount, currency, basis}`, `basis` saying what the amount measures | Turnover only (`przychód`, `obrót`). Liability insurance (OC), available funds and the client's own revenue are not turnover: the list is empty and `note` says what the economic condition is |
| `required_references` | List of `{lot, count, scope, min_value, currency, value_basis, years_back}`, plus `alternative` (1, 2, ...) where the SWZ accepts one set of references or another | `scope` in English. `value_basis` says what `min_value` measures: `gross, each`, `gross, in total`, `net` and so on; `null` when the SWZ sets no value |
| `required_certificates` | List of `{lot, name, holder}`, `holder` one of `bidder`, `staff`, `service provider` | Conditions for participation only. Certificates and declarations about the product (CE, energy labels, product test reports) are evidence about what is delivered, not about the bidder, so they are left out and noted |
| `wadium_amount` | List of `{lot, amount, currency}` | The bid deposit. Empty with a quote means the SWZ asks for none |
| `consortium_allowed` | `true` or `false` | Joint bids (`wspólne ubieganie się`, art. 58 Pzp). `stated: false` where the SWZ only implies it |
| `subcontracting_limits` | Short text, `none` when nothing is reserved | Tasks the bidder must perform itself (`kluczowe zadania`, art. 121 Pzp), or other limits on subcontracting |
| `award_criteria` | List of `{lot, criterion, kind, weight_pct}`, `kind` one of `price`, `quality`, `time`, `warranty`, `staff`, `experience`, `other` | `criterion` as the SWZ names it. Points out of 100 count as percent |

An empty list with a quote means the SWZ says there is none; an empty list with no quote and `stated: false` means the SWZ does not address the field.

The extraction schema ([DR-67](../../docs/decisions.md#dr-67-the-extraction-schema-per-lot-a-flag-beside-each-list-in-the-parsers-wheel)) keeps these names and shapes, with three differences: a boolean beside each list field and `subcontracting_limits` plays the part of `stated` (true, false when the SWZ says there is none, empty when it does not say); `value_basis` becomes `vat` (gross or net) and `value_per` (each or together); and sub-criteria (`parts`) are not extracted, only the criterion's total weight. Its text values are in Polish, where `scope` and certificate names here are in English.

### Judgement calls

- **Changes and clarifications.** Where a change (`Zmiana`, `Modyfikacja`) or an answer to questions (`Wyjaśnienia`) alters a value, the label holds the final value and `note` says which document changed it (841511-2026); where changes leave a value as it was, `note` says so (836955-2026).
- **An SWZ that contradicts itself** gets the reading its detailed sections support, with the other reading in `note` (785562-2026); the evaluation should accept either.
- **Values that differ by lot** are listed per lot, never merged into one number.
- **Quotes never contain personal names**, telephone numbers or e-mail addresses; where the evidence sits next to them, the quote stops short.

### Adding or correcting a label

The labelling scripts are not in the repository: they read the untrusted documents, and a correction is small enough to make by hand. Change the value, keep or replace the evidence with a quote that is on the page it names, add `"corrected_by"` and `"corrected_on"` (a date) to the field, and say what changed in `note`; `eval/extraction/score.py` counts the fields corrected since the first run. A label changed after extraction output has been read is counted, and the count is reported with the scores ([DR-60](../../docs/decisions.md#dr-60-scores-from-small-samples-counts-intervals-one-run-before-tuning)): a quote on the page is what keeps such a change from leaning toward the model.

## Fit labels

The level of fit with the company that the fit scorer (build plan 2.6) should give each notice, written without seeing the scorer's answers ([DR-65](../../docs/decisions.md#dr-65-fit-scoring-measured-against-blind-labels-and-instructions-v2)). `eval/fit/score.py` compares the scorer with them.

- **Which notices.** 60 of the 90 notices scored by 6 December 2026, drawn by a seeded hash: `"set": "sample"` is 10 for each level the first instructions gave (`eval/fit/sample.sql`), `"set": "holdout"` is 20 more from the rest (`eval/fit/holdout.sql`), labelled after instructions v2 was written and before it ran.
- **What the labeller read.** The scorer's own input from silver `fit_score_log`, the notice text in the shape the scorer gets it, and the Profile and References sections of [company-profile.md](../../docs/company-profile.md). Where the input cut a section that states the conditions, the labeller read it in full.
- **The levels** are those of the scorer's instructions: `strong` (the company's own kind of work and nothing the notice states blocks it), `possible` (its kind of work, but a stated condition or a large part of the scope is uncertain), `weak` (mostly outside its work, a small part fits) and `none`. The company's kind of work is what its profile names: software for public bodies, in electronic document management (EZD), e-services, e-invoicing (KSeF) integration, data platforms and BI, for hospitals and local government. Reselling licences, maintaining another maker's product, security operations and infrastructure are outside it.
- **Who labelled them.** Claude (Opus 5.5, in Claude Code), on 6 December 2026. No person checked them, and Claude also wrote instructions v2, so the labels and v2 share one view of what fits; the owner, who wrote the profile, is the one to confirm or correct them.

Each line holds `publication_number`, `fit`, a short `reason`, `set`, the `profile_version` and `prompt_version` of the answers it was drawn from, `blind: true`, `labelled_by` and `labelled_on`. A correction changes `fit` and `reason` and adds `"corrected_by"` and `"corrected_on"`; the report counts corrections made after reading the scorer's answers (DR-60).
