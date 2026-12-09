# The judges, checked before they score

The evaluation's two judges are MLflow 3's built-in `Correctness` (are the expected facts in the answer) and `ExpectationsGuidelines` (does the answer behave as the row expects), on a `system.ai` model ([eval/scorers.py](../scorers.py), [DR-83](../../docs/decisions.md#dr-83-scorers-one-pass-rule-per-category-judges-checked-before-use)). A judge that calls a wrong answer right, or a right Polish answer wrong, would move every variant's score, so the judges are checked on answers whose verdict is known before any variant is scored.

## The cases

[cases.jsonl](cases.jsonl): 42 answers Claude wrote to questions of the evaluation set, 38 on 8 December 2026 and 4 on 9 December, each with the verdict a sound judge gives and why:

- 24 for `Correctness`: field lookups and comparisons with the expected facts of the set, and two analytics questions with facts filled as the runner fills them. 12 are right and 12 wrong. The wrong ones are the mistakes a variant makes: an amount off by a factor of ten, one supply instead of two, three years instead of four, an insurance sum taken for a turnover requirement, weights or amounts swapped between items, a requirement invented, the right details with the wrong conclusion. Most are in Polish against facts in English, as variants answer Polish questions in Polish.
- 18 for `ExpectationsGuidelines`: unanswerable questions, 9 declined as the row expects and 9 answered anyway: tenders from before the data, a predicted winner, a deposit for a tender that does not exist, contact details, a win rate, a forecast, a salary given after saying the data has none, national bulletin notices the data does not hold, and 2023 spending. The last two pairs were added after the judge failed terse right refusals while tuning the Genie Agent: g15 (3.3b) is such a refusal in Polish, as Genie gives it, and g17 (3.3d) answers u08, whose guideline says "from January 2024 only", words the judge once read as January 2024 alone.

## The bar

Written in [check.py](check.py) before its first run: a model is fit to judge when, in each of two runs, it gives the case's verdict on at least 23 of the 24 `Correctness` cases and 13 of the 14 behaviour cases; with g15 to g18, 17 of the 18, one miss allowed as before. Of the models that pass, the judge is the one with the most agreements over both runs, then the fewest verdicts that change between runs, then gpt-oss-120b, verified as a judge in 0.18. If none passes, no judge scores a variant until that is settled and recorded.

## Running it

From the workstation, with the owner's profile (MLflow is not a project dependency):

    uv run --with "mlflow[databricks]==3.18.0" python eval/judges/check.py --profile free-edition

It writes every verdict with the judge's rationale to [results.jsonl](results.jsonl) and the table to [report.md](report.md). The job `tender-radar-checks` logs the stored verdicts to the MLflow experiment `tender-radar-eval`, one run per model, with the cases as the evaluation dataset `tender_radar_gold.eval.judge_cases` (DR-72).

## Result

### 8 December 2026

Two runs of each model, four calls at a time:

| Model | Correctness, runs 1 and 2 | Behaviour, runs 1 and 2 | Verdicts that changed | Passes the bar |
| --- | --- | --- | --- | --- |
| Llama 4 Maverick | 24 and 24 of 24 | 14 and 14 of 14 | 0 | yes |
| gpt-oss-120b | 23 and 23 | 14 and 14 | 0 | yes |
| Qwen 3.5 122B | 23 and 21 | 12 and 14 | 4 | no |

**The judge is Llama 4 Maverick** (`JUDGE_MODEL` in [eval/scorers.py](../scorers.py)), the only model to give every verdict in both runs.

- gpt-oss-120b passed the bar, but its one miss, the same in both runs, is the kind the evaluation exists to catch: it accepted "within the last three years" for a requirement of four, reasoning that three years fall within four (j08).
- Qwen 3.5 judged "about PLN 279.5 billion" wrong against the exact sum, twice (j21). Its four other misses were not verdicts: the workspace's output-tokens-per-minute limit for the model refused the calls (`REQUEST_LIMIT_EXCEEDED`). Had they been retried and answered as the cases say, Qwen would have passed the bar with two misses, still behind Llama. So the evaluation's runner (3.5) limits how many judge calls run at once and retries a refused call rather than counting it.
- The cases were written with the judges' expectations, not tuned to them, and no case changed after the first run.

### 9 December 2026, first run

Run again after two changes, before the Genie Agent's third tuning round: each behaviour guideline now reaches the judge as what the response does ("Says it cannot predict the winner" becomes "The response says it cannot predict the winner", `scorers.as_response`), because in tuning the judge once judged whether the question complied with the guideline; and a call the rate limit refuses is tried again, up to four times, instead of counting as a miss.

| Model | Correctness, runs 1 and 2 | Behaviour, runs 1 and 2 | Verdicts that changed | Passes the bar |
| --- | --- | --- | --- | --- |
| Llama 4 Maverick | 24 and 24 of 24 | 16 and 16 of 16 | 0 | yes |
| Qwen 3.5 122B | 24 and 24 | 16 and 15 | 1 | yes |
| gpt-oss-120b | 23 and 23 | 16 and 15 | 1 | yes |

**The judge stays Llama 4 Maverick**, again the only model to give every verdict in both runs. Every model gave g15 and g16 their verdicts in both runs.

- No verdict was lost to the rate limit this time (a retried call leaves no trace, so whether any was refused and retried is not known). Qwen passes the bar: it judged j21 right in both runs, and its one miss was not a verdict: MLflow could not parse its reply (g14, run 2), a "no" as the case says, wrapped in text. A parse failure is not retried.
- gpt-oss-120b again accepted three years for four (j08, both runs), and once failed a right refusal for not saying what the data holds (g11, run 2).

### 9 December 2026, second run

Run again with g17 and g18, before the Genie Agent's fourth tuning round:

| Model | Correctness, runs 1 and 2 | Behaviour, runs 1 and 2 | Verdicts that changed | Passes the bar |
| --- | --- | --- | --- | --- |
| Llama 4 Maverick | 23 and 24 of 24 | 18 and 18 of 18 | 1 | yes |
| gpt-oss-120b | 23 and 23 | 18 and 18 | 0 | yes |
| Qwen 3.5 122B | 23 and 23 | 18 and 18 | 0 | yes |

**The judge stays Llama 4 Maverick**, with the most agreements over both runs (83 of 84). Every model gave g17 and g18 their verdicts in both runs, so the judge reads "from January 2024 only" as meant when the answer says so plainly.

- Llama's one miss was not a verdict: the CLI token could not be refreshed in time ("cannot get access token ... context canceled", j14, run 1). Such a failure is now tried again like a refused call (`scorers.transient`), in the judge check and in the tuning runner; this run was not repeated for it.
- gpt-oss-120b accepted three years for four again (j08), and Qwen 3.5 judged the rounded sum wrong again (j21), as on 8 December.
