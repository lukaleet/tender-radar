"""Score the fit scorer against the blind labels (build plan 2.6, DR-65).

Reads eval/labels/fit.jsonl (the labels) and eval/fit/answers.csv (the scorer's answers: the
first prompt for every notice scored by 6 December 2026, from answers.sql, and later prompts for
the labelled notices, from rescore.py) and prints a Markdown report:

- the first prompt on the sample (sample.sql), 10 notices for each level it gave, so precision is
  measured per level, and figures for all scored notices weight each level by its share of them;
- each later prompt against the first on the held-out notices (holdout.sql), paired, with an
  exact sign test (DR-60): the later prompts were written from the sample's errors;
- each later prompt on the sample, reported as tuned on it.

Counts come with 95% Wilson intervals (DR-60).

    uv run python eval/fit/score.py
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

LEVELS = ["strong", "possible", "weak", "none"]
RANK = {"none": 0, "weak": 1, "possible": 2, "strong": 3}
SHORTLIST = {"strong", "possible"}
FIRST_PROMPT = "7d6643dfe2fc"
Z = 1.959964

ROOT = Path(__file__).resolve().parents[2]


def wilson(k: int, n: int) -> tuple[float, float]:
    """The 95% Wilson score interval for k successes in n trials."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + Z * Z / n
    centre = (p + Z * Z / (2 * n)) / d
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def sign_test(better: int, worse: int) -> float:
    """Two-sided exact sign test on the items where two versions differ."""
    n = better + worse
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(better, worse) + 1)) / 2**n
    return min(1.0, 2 * tail)


def stratified(hits: Counter, sizes: Counter, pop: Counter) -> tuple[float, float, float]:
    """A population share from per-stratum counts, with a normal interval and the finite
    population correction (the sample is most of some strata)."""
    total = sum(pop.values())
    est = sum(pop[h] / total * hits[h] / sizes[h] for h in sizes)
    var = 0.0
    for h in sizes:
        n, big_n = sizes[h], pop[h]
        p = hits[h] / n
        fpc = (big_n - n) / (big_n - 1) if big_n > 1 else 0.0
        var += (big_n / total) ** 2 * fpc * p * (1 - p) / max(n - 1, 1)
    half = Z * math.sqrt(var)
    return est, max(0.0, est - half), min(1.0, est + half)


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def count(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k} of {n} ({pct(lo)} to {pct(hi)})"


def near(a: str, b: str) -> bool:
    return abs(RANK[a] - RANK[b]) <= 1


def confusion(pairs: list[tuple[str, str]]) -> list[str]:
    out = [
        "| Scorer \\ label | " + " | ".join(LEVELS) + " |",
        "| --- | " + " | ".join("---" for _ in LEVELS) + " |",
    ]
    for level in LEVELS:
        cells = [str(sum(1 for s, lab in pairs if s == level and lab == x)) for x in LEVELS]
        out.append(f"| {level} | " + " | ".join(cells) + " |")
    return out


def summary(pairs: list[tuple[str, str]]) -> list[str]:
    n = len(pairs)
    short = [lab for s, lab in pairs if s in SHORTLIST]
    worthy = [s for s, lab in pairs if lab in SHORTLIST]
    return [
        f"- Same level as the label: {count(sum(s == lab for s, lab in pairs), n)}; "
        f"within one level: {count(sum(near(s, lab) for s, lab in pairs), n)}.",
        f"- Higher than the label in {sum(RANK[s] > RANK[lab] for s, lab in pairs)}, "
        f"lower in {sum(RANK[s] < RANK[lab] for s, lab in pairs)}.",
        f"- Shortlist (strong or possible): the label agrees for "
        f"{count(sum(lab in SHORTLIST for lab in short), len(short))} of the notices put on it, "
        f"and {count(sum(s in SHORTLIST for s in worthy), len(worthy))} of the notices the labels "
        "shortlist are on it.",
    ]


def first_prompt_report(pairs: list[tuple[str, str]], pop: Counter, scored: int) -> list[str]:
    sizes = Counter(s for s, _ in pairs)
    exact, close = Counter(), Counter()
    for s, lab in pairs:
        exact[s] += s == lab
        close[s] += near(s, lab)
    out = [
        "| Scorer said | Scored | Labelled | Label agrees | Label one level away | Labels |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for level in LEVELS:
        got = Counter(lab for s, lab in pairs if s == level)
        spread = ", ".join(f"{got[x]} {x}" for x in LEVELS if got[x])
        out.append(
            f"| {level} | {pop[level]} | {sizes[level]} | {count(exact[level], sizes[level])} "
            f"| {count(close[level], sizes[level])} | {spread} |"
        )
    est, lo, hi = stratified(exact, sizes, pop)
    nest, nlo, nhi = stratified(close, sizes, pop)
    worth = Counter(s for s, lab in pairs if lab in SHORTLIST)
    est_worth = {h: pop[h] * worth[h] / sizes[h] for h in sizes}
    found = sum(v for h, v in est_worth.items() if h in SHORTLIST)
    total_worth = sum(est_worth.values())
    out += (
        [""]
        + summary(pairs)
        + [
            f"- Over all {scored} scored notices, each level weighted by its share: same level "
            f"{pct(est)} ({pct(lo)} to {pct(hi)}), within one level {pct(nest)} ({pct(nlo)} to "
            f"{pct(nhi)}); normal intervals with the finite population correction. About "
            f"{found:.0f} of the {total_worth:.0f} notices the labels would shortlist are on the "
            "scorer's shortlist.",
            "",
        ]
    )
    return out + confusion(pairs)


def paired_report(label: dict, first: dict, later: dict, numbers: list[str]) -> list[str]:
    a = [(first[n], label[n]) for n in numbers]
    b = [(later[n], label[n]) for n in numbers]
    better = sum(later[n] == label[n] and first[n] != label[n] for n in numbers)
    worse = sum(first[n] == label[n] and later[n] != label[n] for n in numbers)
    return (
        ["First prompt:", ""]
        + summary(a)
        + ["", "Later prompt:", ""]
        + summary(b)
        + [
            "",
            f"Paired on the same notices: the later prompt is right where the first is wrong on "
            f"{better}, and wrong where the first is right on {worse}; exact sign test p = "
            f"{sign_test(better, worse):.3f} (a difference is called real below 0.05).",
            "",
        ]
        + confusion(b)
    )


def main() -> int:
    labels = [
        json.loads(line) for line in (ROOT / "eval/labels/fit.jsonl").read_text().splitlines()
    ]
    label = {r["publication_number"]: r["fit"] for r in labels}
    sets = {
        s: [r["publication_number"] for r in labels if r["set"] == s] for s in ("sample", "holdout")
    }
    with (ROOT / "eval/fit/answers.csv").open() as f:
        rows = list(csv.DictReader(f))
    by_prompt: dict[str, dict[str, str]] = {}
    for r in rows:
        by_prompt.setdefault(r["prompt_version"], {})[r["publication_number"]] = r["fit"]
    if {r["profile_version"] for r in rows} != {r["profile_version"] for r in labels}:
        print("The answers and the labels use different company profiles", file=sys.stderr)
        return 1
    first = by_prompt.get(FIRST_PROMPT, {})
    missing = sorted(set(label) - set(first))
    if missing:
        print(f"Labels with no first-prompt answer: {', '.join(missing)}", file=sys.stderr)
        return 1

    pop = Counter(first.values())
    model = {r["model"] for r in rows}
    out = [
        "# Fit scorer against blind labels",
        "",
        f"Model `{', '.join(sorted(model))}`, profile `{labels[0]['profile_version']}`. "
        f"{len(first)} notices scored by 6 December 2026; {len(sets['sample'])} labelled in the "
        f"sample and {len(sets['holdout'])} held out.",
        "",
        f"## First prompt `{FIRST_PROMPT}` on the sample",
        "",
    ]
    out += first_prompt_report([(first[n], label[n]) for n in sets["sample"]], pop, len(first))
    for version, answers in by_prompt.items():
        if version == FIRST_PROMPT:
            continue
        held = [n for n in sets["holdout"] if n in answers]
        tuned = [n for n in sets["sample"] if n in answers]
        out += ["", f"## Prompt `{version}` against the first, on the held-out notices", ""]
        out += paired_report(label, first, answers, held)
        out += ["", f"## Prompt `{version}` on the sample it was written from (tuned)", ""]
        out += paired_report(label, first, answers, tuned)
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
