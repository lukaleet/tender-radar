# Tuning the Genie Agent

The Genie Agent (variant A, [DR-84](../../../docs/decisions.md#dr-84-the-genie-agent-curated-on-the-tuning-set-scored-by-the-evaluations-rules)) is curated on the 30 questions of the tuning set ([eval/datasets/tuning_set.jsonl](../../../eval/datasets/tuning_set.jsonl)), never on the frozen evaluation set. Each round asks every question in Chat mode through the Conversation API as the owner and scores the answer by the pass rule of its category (DR-83):

    uv run --with "mlflow[databricks]==3.18.0" python eval/tune.py --variant genie \
        --profile free-edition --out <folder outside the repo>

The answers stay outside the repository, as they quote the procurement documents. A change is made only where a failure shows its cause, and in general terms: an instruction about a kind of question, never about one tuning question's tender, buyer or answer. Where a value is missing from the data's own descriptions, the description is fixed at its source (the metric view or the table comment), which Genie One and the dashboards read too.

## Round 1: baseline, 8 December 2026

22 of 30: field lookups 5 of 6, discovery 4 of 6, comparisons 5 of 6, analytics 4 of 6, unanswerable 4 of 6. Genie answered field lookups through `tenders_get`, comparisons from `tender_requirements`, analytics from the metric views (never from `tender_lots`) and discovery through `tenders_find` or `tender_lots`.

| Row | What happened | Cause | Change |
| --- | --- | --- | --- |
| tf5 | Read the notice's selection criteria through `tenders_get`; joint bids are not there | Requirements are rows of `tender_requirements`, which it did not read | Instruction: a tender's requirements, named as users name them, are rows of `tender_requirements` |
| td3 | `tenders_find` with an English ministry name and open tenders only: nothing | Buyer names are Polish; `tenders_find` lists open tenders unless `status => 'any'` | Instruction: match a buyer's Polish words; list a period's tenders from `tender_lots` |
| td6 | `tenders_find` from 1 January 2024 with no end: three open tenders of 2025 | `tenders_find` has no end date for publication and lists open tenders | The same |
| tc3 | Both tenders give price 60%, which is right; failed on the other criteria | The reference query returned every award criterion, more than the question asks | The reference query now returns the price criteria only |
| ta4 | `Contract nature = 'Services'`: no median | The dimension holds lowercase codes, and its comment did not say so | Metric views and gold tables: the codes with their Polish names |
| ta6 | `Procedure type = 'negocjacje bez ogłoszenia'`: 0 | The code is `neg-wo-call`, which no comment named with its Polish name | The same |
| tu1 | Queried 2021 and said nothing was found | The answer did not say the data starts in January 2024 | Instruction: for a period outside the data, or a budget, say what it covers instead of querying |
| tu4 | Gave Toruń's 2027 "budget" from estimates | The data holds no budgets | The same, and the data quality note says so |

The instruction was rewritten to fit the new lines in under 2,000 characters (1,933).

## Round 2: 8 December 2026

24 of 30: field lookups 5 of 6, discovery 4 of 6, comparisons 6 of 6, analytics 4 of 6, unanswerable 5 of 6. Fixed: td3 (the Polish name of an English-named buyer), tc3 (the narrower reference query), tu1 and tu4 (the data's period, no budgets). Regressed: td2, which went from `tender_lots` to `tenders_find`.

| Row | What happened | Cause | Next |
| --- | --- | --- | --- |
| tf5 | `tenders_get` again, with the notice's selection criteria | Genie prefers the function to the table for one tender, and its `requirements` section holds joint bids | Instruction: for one tender's requirements, `tenders_get` with `sections => 'requirements'` |
| td2, td6 | `tenders_find` from the period's start, with no end date | Genie prefers the function despite the instruction, and the function cannot close a period; the agent's tool has the same gap | `tenders_find` gets `published_to`; the tool test runs again |
| ta2 | Passed, but counted through `tenders_find`'s `total_matches`, not the metric view | The same preference | Watch: a count should come from `mv_tenders` |
| ta4, ta6 | `ILIKE '%usług%'` and `ILIKE '%negocjacje bez ogłoszenia%'`: nothing | Genie read the Polish names in the comments as values, not as names of the codes | An example query that filters a coded dimension by its code |
| tu5 | Genie said the data covers TED only, which is right | Judge error: its rationale says the answer is right, then judges whether the question complies with the guideline; the same answer passed in round 1 | Phrase each behaviour guideline as what the response does, and check the judges again before use |

## Changes for round 3, 9 December 2026

- `tenders_find` gains `published_to`; a period that ends before today with the default `status => 'open'` lists the tenders still open and says that closed ones were left out. The agent's tool had the same gap, so the tool test ran again with two period questions (3.3c).
- The instruction: for a past period, `tenders_find` with `status => 'any'` and both dates, or `tender_lots`; one tender's requirements through `tenders_get` with `sections => 'requirements'`, the function Genie prefers. 1,981 characters.
- One example query filters both coded dimensions by their codes (`'supplies'`, `'neg-w-call'`), on awards of 2026, a slice neither set asks about.
- The behaviour judge reads each guideline as what the response does; the judge check gained a terse refusal and its opposite and ran again (3.3c).

## Round 3: 9 December 2026

24 of 30: field lookups 5 of 6, discovery 3 of 6, comparisons 6 of 6, analytics 6 of 6, unanswerable 4 of 6. Run from 11:38 UTC, before the day's ingest update at the owner's request; the gold tables still had round 2's column comments, the metric views the new ones. Fixed: ta4 and ta6, which filtered by the codes, as the new example does. Regressed: td3 and tu1.

| Row | What happened | Cause | Next |
| --- | --- | --- | --- |
| td2, td3, td6 | `tenders_find` with `published_from` and `published_to`, now right, but without `status => 'any'`: no tender, and the last row says to add it, which Genie in Chat mode does not act on | `status` defaults to `open` whatever the period, so a past period lists the few tenders still open; the agent's tool shares it (Qwen once, 3.3c) | `status` defaults to `any` when `published_to` is before today; the tool test runs again |
| td3 | Also passed the ministry's English name as `buyer` | The parameter does not say that names are Polish; the instruction does, and Genie did not apply it to the argument | The `buyer` comment: the name as published, in Polish, translated first |
| tf5 | `tenders_get` with `sections => 'selection_criteria'`, which has no joint bids | The `sections` comment calls `selection_criteria` the conditions for taking part, and does not say what `requirements` holds | The `sections` comment lists what `requirements` holds: deposit, turnover, references, certificates, joint bids, subcontracting, award criteria |
| tu6 | Divided the awarded values by the estimates and called it an average margin of 387% | Nothing stops a computed ratio from being presented as a figure the data does not hold | Instruction: never present a ratio you computed as a figure the data does not hold |
| tu1 | Said the data covers tenders from January 2024 onwards, which is right | Judge error: it read the guideline "from January 2024 only" as "January 2024 alone"; the frozen set's u01 and u08 use the same words | The tuning row's guideline says "since January 2024"; the judge check gains a terse right answer and a wrong one to u08 |

## Changes for round 4, 9 December 2026

- `tenders_find`: `status` left empty means `any` for a period that ended before today (checked on the warehouse: one university's 2025 IT tenders, 5 left empty, none with `status => 'open'`, which still says the closed ones were left out); `buyer` says to pass the name as published, in Polish, translated first. The function's description says what the default lists.
- `tenders_get`: the `sections` comment lists what `requirements` holds, from the bid deposit to joint bids, subcontracting and award criteria with their weights.
- The instruction: the period line now only names the two dates, as the default does the rest; a new line says never to present a computed ratio as a figure the data does not hold. 1,993 characters.
- tu1's guideline says "published since January 2024"; the judge check gained a right and a wrong answer to the frozen set's u08, which keeps "from January 2024 only".
- The tool test and the judge check ran again before the round (3.3d).

## Round 4: 9 December 2026

28 of 30: field lookups 6 of 6, discovery 6 of 6, unanswerable 6 of 6, comparisons 5 of 6, analytics 5 of 6. Run from 17:46 UTC, after the day's ingest update (started by hand at 17:14, as the scheduled run had not come) and its jobs; about 20 seconds a question. Fixed: tf5, td2, td3, td6, tu1 and tu6, each by its change. Regressed: tc6 and ta2.

| Row | What happened | Cause | Next |
| --- | --- | --- | --- |
| ta2 | Counted 2026's CPV 72 tenders with `tenders_find` from 1 January to 31 December, `status` left empty: 87, the open ones, against 1,031 | Round 4's default gave `any` only for a period that ended before today, and this year's has not; round 3 had passed `status => 'any'` because the instruction said so, a line round 4 removed | `status` left empty means `any` whenever `published_from` or `published_to` is given |
| tc6 | Asked which of two named tenders closes later, ordered by deadline with `LIMIT 1`, then said the other had no deadline, which is wrong | Genie varies: round 3 asked for both rows; nothing in the instruction speaks of comparing named tenders | One instruction line: to compare named tenders, give each one's value, no `LIMIT` |

## Changes for round 5, 9 December 2026

- `tenders_find`: `status` left empty means `any` whenever `published_from` or `published_to` is given, otherwise `open` (checked on the warehouse: CPV 72 in 2026, 1,031 left empty, as `mv_tenders` counts, and 87 with `status => 'open'`, which now says so for any period; 91 open with no dates). A question about new tenders now also lists the few published or changed in its period whose deadline has passed: 1,086 since 2 December against 1,035 open, 48 of the 51 others past their deadline.
- The instruction: one line for comparisons of named tenders; five lines shortened to stay under 2,000 characters (1,993).
- The tool test ran again on the new descriptions, and the five rows the changes touch were asked again: all five passed (3.3e).
- After the first smoke run and Agent mode's first questions (3.5b): the last line says to answer in the question's language also when the data is Polish, as td5 came back in Polish to an English question in rounds 3 and 4 (and passed in English when asked again); the buyer example folds Polish letters on both sides, as Agent mode matched `uniwersytet gdanski` against Uniwersytet Gdański and found nothing (td2 in Agent mode then found all five). Three more lines shortened: 1,995 characters.
- The next full round is round 5.
