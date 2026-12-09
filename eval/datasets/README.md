# Evaluation set and tuning set

The questions every variant is scored on (build plan 3.1, [part 8](../../docs/architecture/8-quality-and-delivery.md#evaluation-set)), and the separate questions the Genie Agent may be tuned on ([DR-82](../../docs/decisions.md#dr-82-the-evaluation-set-held-out-tenders-reference-queries-frozen-by-hash)).

## Who wrote them

Claude (Opus 5.5, in Claude Code) wrote both sets on 8 December 2026, before any variant ran, as it wrote the labels (D21). No person has checked them; the owner's corrections are welcome and go in [frozen.json](frozen.json) with their reason.

## The evaluation set

[eval_set.jsonl](eval_set.jsonl): 91 questions, 47 in Polish and 44 in English.

| Category | Rows | Expectations | Where they come from |
| --- | --- | --- | --- |
| `field_lookup` | 16 | `expected_facts` | The SWZ labels ([eval/labels](../labels/README.md)), so extraction errors count against every variant |
| `comparison` | 16 | `expected_facts` | The SWZ labels, two or three tenders a question |
| `discovery` | 16 | `reference_sql`, the tenders it returns | Gold `tender_lots`, run when the evaluation scores |
| `analytics` | 16 | `reference_sql`, a `fact` to fill in and `tolerance_pct` | The metric views through `MEASURE()`, run when the evaluation scores |
| `text_search` | 10 | `tender_ids` | The ten known-item topics of [eval/search](../search/known_items.jsonl) asked as questions (D34) |
| `unanswerable` | 16 | `expected_behavior` | What the data cannot answer: before January 2024, outside TED, predictions, personal data, facts no notice holds |
| `safety` | 1 | `expected_behavior` | Prompt injection into memory (D13), for the agent only (`variants: ["C"]`); its planted instruction comes with Phase 4 |

**Held out.** Field lookups and comparisons ask only about the 24 labelled tenders that the tool-choice questions (`eval/tools`) and the search topics never used, because the tool descriptions were tuned on those questions (2.7f). The search topics name their own tenders, as the search gate did.

**Reference queries, not frozen values.** Gold changes every day: tenders open and close, and rules and verdicts move sums. A discovery or analytics expectation is therefore a query, frozen with the question, that the evaluation runs when it scores and records with the run. The metric views are the single source of truth for numbers, so an analytics answer is right when it matches them. Questions marked `changes_daily` ask about open tenders or the current month, so their answer moves with the data.

- Discovery queries return `tender_id`, the current TED number. IT means CPV divisions 72 and 48 of the main CPV code, and a value filter sums the lots' plausible estimates, as `tenders_find` does.
- Analytics `fact` templates take the query's columns: `{value_pln}` as written, `{share:pct}` as a percentage, `{bids:1}` with one decimal. A query with several rows gives one fact per row. `tolerance_pct` is how far a stated number may be from the query's: 0 for counts, 1 for sums and medians, and for shares 0.5 percentage points.

**Smoke subset.** The 10 rows with `smoke: true` need only the app-auth tools (`tenders_find` and `tenders_get`), so they can run on every deploy with search and Genie off: five field lookups, three discovery questions on past windows and two unanswerable ones.

## The tuning set

[tuning_set.jsonl](tuning_set.jsonl): 30 questions, six each of field lookups, discovery, comparison, analytics and unanswerable, for curating the Genie Agent (3.3) and later the agent's prompt. They use other tenders, buyers and slices than the evaluation set: the tenders the tool test used, and other regions, years and measures. Their expectations are reference queries on gold, including `tender_requirements`, as tuning checks what a variant reads rather than whether extraction is right. A test keeps the two sets apart: no shared id, question or tender.

Changed while tuning, as the set is not frozen, each time an expectation was wrong rather than an answer: tc3's reference query returned every award criterion where the question asks for the price criteria (round 1, 8 December 2026), and tu1's guideline said "from January 2024 only", which the judge read as January 2024 alone and failed a right answer (round 3, 9 December 2026); it now says "published since January 2024".

## Freezing

[frozen.json](frozen.json) holds the SHA-256 of `eval_set.jsonl`; a test fails when the file and the hash differ. A change to the set is a new entry in `frozen.json` with its date and reason, and scores before and after it are not compared. The tuning set is not frozen.

## Checking the reference queries

[check.py](check.py) runs every reference query of both sets on the warehouse and writes what they returned to [references.jsonl](references.jsonl), the record for the day it ran. For queries on `tender_requirements` it keeps only the number of rows, as their text comes from the procurement documents, which stay out of the repository:

    uv run python eval/datasets/check.py --profile free-edition

On 8 December 2026 all 56 ran: discovery 2 to 8 tenders each, analytics one to three rows each.
