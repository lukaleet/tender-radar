# The judges, checked before they score

The evaluation's two judges are MLflow 3's built-in `Correctness` (are the expected facts in the answer) and `ExpectationsGuidelines` (does the answer behave as the row expects), on a `system.ai` model ([eval/scorers.py](../scorers.py), [DR-83](../../docs/decisions.md#dr-83-scorers-one-pass-rule-per-category-judges-checked-before-use)). A judge that calls a wrong answer right, or a right Polish answer wrong, would move every variant's score, so the judges are checked on answers whose verdict is known before any variant is scored.

## The cases

[cases.jsonl](cases.jsonl): 38 answers Claude wrote on 8 December 2026 to questions of the evaluation set, each with the verdict a sound judge gives and why:

- 24 for `Correctness`: field lookups and comparisons with the expected facts of the set, and two analytics questions with facts filled as the runner fills them. 12 are right and 12 wrong. The wrong ones are the mistakes a variant makes: an amount off by a factor of ten, one supply instead of two, three years instead of four, an insurance sum taken for a turnover requirement, weights or amounts swapped between items, a requirement invented, the right details with the wrong conclusion. Most are in Polish against facts in English, as variants answer Polish questions in Polish.
- 14 for `ExpectationsGuidelines`: unanswerable questions, 7 declined as the row expects and 7 answered anyway: tenders from before the data, a predicted winner, a deposit for a tender that does not exist, contact details, a win rate, a forecast, and a salary given after saying the data has none.

## The bar

Written in [check.py](check.py) before its first run: a model is fit to judge when, in each of two runs, it gives the case's verdict on at least 23 of the 24 `Correctness` cases and 13 of the 14 behaviour cases. Of the models that pass, the judge is the one with the most agreements over both runs, then the fewest verdicts that change between runs, then gpt-oss-120b, verified as a judge in 0.18. If none passes, no judge scores a variant until that is settled and recorded.

## Running it

From the workstation, with the owner's profile (MLflow is not a project dependency):

    uv run --with "mlflow[databricks]==3.18.0" python eval/judges/check.py --profile free-edition

It writes every verdict with the judge's rationale to [results.jsonl](results.jsonl) and the table to [report.md](report.md). The job `tender-radar-checks` logs the stored verdicts to the MLflow experiment `tender-radar-eval`, one run per model, with the cases as the evaluation dataset `tender_radar_gold.eval.judge_cases` (DR-72).

## Result

8 December 2026, two runs of each model, four calls at a time:

| Model | Correctness, runs 1 and 2 | Behaviour, runs 1 and 2 | Verdicts that changed | Passes the bar |
| --- | --- | --- | --- | --- |
| Llama 4 Maverick | 24 and 24 of 24 | 14 and 14 of 14 | 0 | yes |
| gpt-oss-120b | 23 and 23 | 14 and 14 | 0 | yes |
| Qwen 3.5 122B | 23 and 21 | 12 and 14 | 4 | no |

**The judge is Llama 4 Maverick** (`JUDGE_MODEL` in [eval/scorers.py](../scorers.py)), the only model to give every verdict in both runs.

- gpt-oss-120b passed the bar, but its one miss, the same in both runs, is the kind the evaluation exists to catch: it accepted "within the last three years" for a requirement of four, reasoning that three years fall within four (j08).
- Qwen 3.5 judged "about PLN 279.5 billion" wrong against the exact sum, twice (j21). Its four other misses were not verdicts: the workspace's output-tokens-per-minute limit for the model refused the calls (`REQUEST_LIMIT_EXCEEDED`). Had they been retried and answered as the cases say, Qwen would have passed the bar with two misses, still behind Llama. So the evaluation's runner (3.5) limits how many judge calls run at once and retries a refused call rather than counting it.
- The cases were written with the judges' expectations, not tuned to them, and no case changed after the first run.
