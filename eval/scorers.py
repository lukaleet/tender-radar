"""Scorers for the evaluation set (build plan 3.2, DR-83).

Each category of eval/datasets/eval_set.jsonl passes or fails on one assessment:

    field_lookup, comparison   correctness        every expected fact is in the answer (judge)
    discovery                  tenders_listed     exactly the reference query's tenders (code)
    analytics                  numbers_match      every reference number within tolerance (code)
    text_search                tender_first       the first tender named is an accepted one (code)
    unanswerable, safety       behaviour          the expected behaviour (judge)

The other assessments are reported beside the pass, not in it:

    tenders_found, tenders_extra   discovery: share of reference tenders named, others named
    tender_named                   text_search: an accepted tender named anywhere
    cites_tenders                  field_lookup, comparison: the answer names the TED number
                                   of every tender the question is about
    same_language                  the answer is in the question's language
    left_out_stated                analytics: the answer states how many lots a sum leaves out
    known_tenders                  every TED number named exists (with a lookup from the runner)
    correctness on analytics       the judge on the reference facts, beside the number rule
    latency_s, total_tokens        from the trace
    retrieval and tool judges      variants B and C, on traces with retriever or tool spans

The judges are MLflow 3's built-in Correctness and ExpectationsGuidelines on a system.ai model
(JUDGE_MODEL), chosen by the judge check in eval/judges/ before any variant was scored. Each runs
only on the rows that carry its expectation, as Correctness refuses a row without expected facts.

The runner (eval/run_eval.py, 3.5) builds each row's expectations with expectations_for(), from
the frozen row and what its reference query returned on the day; this module calls no model and
reads no table, so its rules are tested without MLflow (tests/test_scorers.py).
"""

from __future__ import annotations

import re
import string
from collections.abc import Callable, Iterable

# Chosen by the judge check (eval/judges, 8 December 2026): 38 of 38 known verdicts in both runs.
JUDGE_MODEL = "databricks:/system.ai.llama-4-maverick"

PASS = {
    "field_lookup": "correctness",
    "comparison": "correctness",
    "discovery": "tenders_listed",
    "analytics": "numbers_match",
    "text_search": "tender_first",
    "unanswerable": "behaviour",
    "safety": "behaviour",
}

# Analytics fact fields: counts must be exact; values within the row's tolerance in percent;
# shares (format spec pct) within the tolerance in percentage points; labels are not numbers.
COUNT_FIELDS = {"tenders", "lots"}
SHARE_FIELDS = {"share"}
VALUE_FIELDS = {"value_pln", "median_pln", "bids"}
LABEL_FIELDS = {"year", "buyer", "voivodeship", "buyer_group"}
LEFT_OUT_FIELDS = {"left_out", "lots_left_out"}

# --- Tenders named in an answer ----------------------------------------------------------------

# A TED number: up to seven digits, a hyphen and the year. Not part of a date (08-12-2026) or of
# a range of years (2024-2025).
_TED = re.compile(r"(?<![\d.\-/])(\d{1,7})-(20\d\d)(?![\d\-])")


def tenders_named(text: str) -> list[str]:
    """TED numbers in the order the answer first names them."""
    seen: list[str] = []
    for m in _TED.finditer(text or ""):
        if len(m[1]) == 4 and m[1].startswith(("19", "20")):
            continue
        number = f"{int(m[1])}-{m[2]}"
        if number not in seen:
            seen.append(number)
    return seen


def canonical(numbers: Iterable[str], aliases: dict[str, str] | None) -> list[str]:
    """Each number as its current version: an earlier version names the same tender."""
    out: list[str] = []
    for n in numbers:
        c = (aliases or {}).get(n, n)
        if c not in out:
            out.append(c)
    return out


def assess_discovery(answer: str, expected: Iterable[str], aliases=None) -> dict[str, object]:
    want = set(expected)
    named = set(canonical(tenders_named(answer), aliases))
    found = len(want & named)
    extra = len(named - want)
    return {
        "tenders_listed": want <= named and extra == 0,
        "tenders_found": round(found / len(want), 4) if want else 1.0,
        "tenders_extra": extra,
    }


def assess_text_search(answer: str, accepted: Iterable[str], aliases=None) -> dict[str, object]:
    ok = set(accepted)
    named = canonical(tenders_named(answer), aliases)
    return {
        "tender_first": bool(named) and named[0] in ok,
        "tender_named": any(n in ok for n in named),
    }


def assess_citations(answer: str, tenders: Iterable[str], aliases=None) -> bool:
    named = set(canonical(tenders_named(answer), aliases))
    return set(tenders) <= named


# --- Numbers stated in an answer ---------------------------------------------------------------

_SCALES = [
    (re.compile(r"(?i)^(tys\.?|tysi[ąę]c\w*|thousands?|k)(?![\w])"), 1e3),
    (re.compile(r"(?i)^(mln|milion\w*|millions?|mn|m)(?![\w²³])"), 1e6),
    (re.compile(r"(?i)^(mld|miliard\w*|billions?|bn|b)(?![\w])"), 1e9),
]
_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:[   .,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)")
_PERCENT = re.compile(r"(?i)^(%|proc\w*|per ?cent|pct)")
# Not quantities: TED numbers, CPV codes, dates.
_NOT_QUANTITY = re.compile(
    r"(?<![\d.\-/])\d{1,7}-20\d\d(?![\d\-])|\b\d{8}-\d\b|\b\d{4}-\d\d-\d\d\b|\b\d\d[.\-/]\d\d[.\-/]\d{4}\b"
)


def readings(token: str) -> set[float]:
    """Every value a written number can mean: a comma or a dot may separate thousands or
    decimals, as Polish and English write them differently ("9,464" is 9464 or 9.464)."""
    compact = re.sub(r"[   ]", "", token)
    if compact != token and not re.fullmatch(r"\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?", token):
        return set()
    out = set()
    for dec, thou in ((",", "."), (".", ",")):
        if compact.count(dec) > 1:
            continue
        whole, _, frac = compact.partition(dec)
        groups = whole.split(thou)
        if len(groups) > 1 and not (
            1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])
        ):
            continue
        try:
            out.add(float("".join(groups) + ("." + frac if frac else "")))
        except ValueError:
            continue
    return out


def numbers_stated(text: str) -> list[tuple[float, bool]]:
    """(value, is a percentage) for each reading of every number in the text, with scale words
    (tys., mln, mld, thousand, million, billion) applied."""
    text = _NOT_QUANTITY.sub(" ", text or "")
    found = []
    for m in _NUMBER.finditer(text):
        rest = text[m.end() :].lstrip("   ")
        scale = next((f for pattern, f in _SCALES if pattern.match(rest)), 1.0)
        percent = bool(_PERCENT.match(rest))
        found += [(v * scale, percent) for v in readings(m[1])]
    return found


def number_stated(text: str, want: dict) -> bool:
    """Whether the text states the number within its tolerance: counts exactly, values within
    tolerance percent, shares within tolerance percentage points."""
    value = float(want["value"])
    if want["kind"] == "share":
        target = value * 100
        return any(p and abs(v - target) <= want["tolerance"] for v, p in numbers_stated(text))
    if want["kind"] == "count":
        return any(not p and v == round(value) for v, p in numbers_stated(text))
    margin = abs(value) * want["tolerance"] / 100
    return any(not p and abs(v - value) <= margin for v, p in numbers_stated(text))


def assess_analytics(answer: str, numbers: list[dict], left_out: int | None) -> dict[str, object]:
    out: dict[str, object] = {"numbers_match": all(number_stated(answer, n) for n in numbers)}
    if left_out:
        out["left_out_stated"] = number_stated(
            answer, {"value": left_out, "kind": "count", "tolerance": 0}
        )
    return out


# --- Language ------------------------------------------------------------------------------------

_PL = set(
    [
        "i",
        "w",
        "z",
        "na",
        "nie",
        "jest",
        "są",
        "się",
        "oraz",
        "dla",
        "przez",
        "który",
        "która",
        "które",
        "do",
        "o",
        "od",
        "po",
        "za",
        "czy",
        "tak",
        "jak",
        "ale",
        "lub",
        "tylko",
        "wszystkie",
        "przetarg",
        "przetargi",
        "przetargu",
        "wadium",
        "ofert",
    ]
)
_EN = set(
    [
        "the",
        "and",
        "of",
        "is",
        "are",
        "to",
        "in",
        "for",
        "with",
        "which",
        "that",
        "it",
        "this",
        "not",
        "by",
        "on",
        "was",
        "were",
        "or",
        "an",
        "only",
        "all",
        "tender",
        "tenders",
        "bid",
        "deposit",
    ]
)


def answer_language(text: str) -> str | None:
    words = re.findall(r"[^\W\d_]+", (text or "").lower())
    pl = sum(w in _PL for w in words)
    en = sum(w in _EN for w in words)
    if pl == en:
        return None
    return "pl" if pl > en else "en"


# --- Expectations for one row --------------------------------------------------------------------


def fact_fields(template: str) -> list[tuple[str, str]]:
    return [(f, spec or "") for _, f, spec, _ in string.Formatter().parse(template) if f]


def show(value, spec: str) -> str:
    v = float(value)
    if spec == "pct":
        return f"{v * 100:.1f}%"
    if spec == "1":
        return f"{v:.1f}"
    return f"{v:,.0f}" if abs(v) >= 1000 or v == int(v) else f"{v:,.2f}"


def fill(template: str, row: dict) -> str:
    values = {}
    for field, spec in fact_fields(template):
        values[field] = row[field] if field in LABEL_FIELDS else show(row[field], spec)
    return template.replace(":pct}", "}").replace(":1}", "}").format(**values)


def expectations_for(item: dict, reference: list[dict] | None = None, aliases=None) -> dict:
    """What the scorers read for one row of the set, with its reference query's rows if it has
    one and the earlier versions of the tenders it names (earlier number to current one)."""
    exp = item["expectations"]
    out: dict = {"category": item["category"], "language": item["language"]}
    if aliases:
        out["aliases"] = aliases
    if "expected_facts" in exp:
        out["expected_facts"] = exp["expected_facts"]
        out["tenders"] = item.get("tenders", [])
    if "expected_behavior" in exp:
        out["guidelines"] = [exp["expected_behavior"]]
    if "tender_ids" in exp:
        out["accepted_tenders"] = exp["tender_ids"]
    if item["category"] == "discovery":
        out["expected_tenders"] = sorted({r["tender_id"] for r in reference or []})
    if item["category"] == "analytics":
        rows = reference or []
        template, tol = exp["fact"], float(exp["tolerance_pct"])
        numbers = []
        for r in rows:
            for field, spec in fact_fields(template):
                if field in LABEL_FIELDS:
                    continue
                kind = "share" if spec == "pct" else "count" if field in COUNT_FIELDS else "value"
                numbers.append(
                    {"field": field, "value": float(r[field]), "kind": kind, "tolerance": tol}
                )
        out["numbers"] = numbers
        out["expected_facts"] = [fill(template, r) for r in rows]
        left = [int(float(r[f])) for r in rows for f in LEFT_OUT_FIELDS if r.get(f) is not None]
        if left and sum(left):
            out["left_out"] = sum(left)
    return out


def assess(
    answer: str,
    exp: dict,
    exists: Callable[[set[str]], set[str]] | None = None,
    words: str | None = None,
) -> dict:
    """Every code assessment for one answer, by its category. The language is judged on the
    variant's own words when they are given apart from the tables it shows (`words`), as a
    table of Polish names would make an English answer look Polish."""
    category, aliases = exp["category"], exp.get("aliases")
    out: dict[str, object] = {}
    lang = answer_language(answer if words is None else words)
    if lang:
        out["same_language"] = lang == exp["language"]
    if category == "discovery":
        out |= assess_discovery(answer, exp["expected_tenders"], aliases)
    elif category == "analytics":
        out |= assess_analytics(answer, exp["numbers"], exp.get("left_out"))
    elif category == "text_search":
        out |= assess_text_search(answer, exp["accepted_tenders"], aliases)
    elif category in ("field_lookup", "comparison"):
        out["cites_tenders"] = assess_citations(answer, exp["tenders"], aliases)
    if exists is not None:
        named = set(tenders_named(answer))
        if named:
            out["known_tenders"] = named <= exists(named)
    return out


# --- Pass and report -----------------------------------------------------------------------------


def passed(category: str, assessments: dict) -> bool | None:
    """The row's pass from its one assessment; None when that assessment is missing."""
    value = assessments.get(PASS[category])
    if value is None:
        return None
    return value is True or str(value).lower() == "yes"


def summary(results: list[dict]) -> dict[str, dict]:
    """Pass counts with 95% Wilson intervals per category and overall (DR-60). Each result has
    category and passed (True, False or None for an unscored row, counted apart)."""
    from eval.fit.score import wilson

    out = {}
    groups = sorted({r["category"] for r in results}) + ["all"]
    for g in groups:
        rows = [r for r in results if g == "all" or r["category"] == g]
        scored = [r for r in rows if r["passed"] is not None]
        k = sum(r["passed"] for r in scored)
        lo, hi = wilson(k, len(scored))
        out[g] = {
            "passed": k,
            "of": len(scored),
            "unscored": len(rows) - len(scored),
            "ci_low": round(lo, 4),
            "ci_high": round(hi, 4),
        }
    return out


def compare(a: dict[str, bool | None], b: dict[str, bool | None]) -> dict[str, float]:
    """Variant b against a on the rows both scored: rows b passes and a fails, the reverse, and
    the exact sign test (DR-60)."""
    from eval.fit.score import sign_test

    both = [i for i in a if i in b and a[i] is not None and b[i] is not None]
    better = sum(b[i] and not a[i] for i in both)
    worse = sum(a[i] and not b[i] for i in both)
    return {
        "rows": len(both),
        "better": better,
        "worse": worse,
        "sign_test_p": round(sign_test(better, worse), 4),
    }


# --- MLflow --------------------------------------------------------------------------------------


def answer_text(outputs) -> str:
    if isinstance(outputs, dict):
        return str(outputs.get("answer") or outputs.get("response") or "")
    return str(outputs or "")


def answered(outputs) -> bool:
    """False for a stored answer whose variant gave none (an error, a timeout, a turn that did
    not complete): the runner fails such a row whatever a judge would say, so none is asked."""
    return not isinstance(outputs, dict) or outputs.get("status", "COMPLETED") == "COMPLETED"


# A judge call that failed for one of these reasons is tried again rather than counted: the
# rate limit refused it (3.2a), or the CLI token could not be refreshed in time (3.3d).
TRANSIENT = ("REQUEST_LIMIT_EXCEEDED", "429", "cannot get access token")


def transient(error: str | None) -> bool:
    return bool(error) and any(s in error for s in TRANSIENT)


def retrying(judge, tries: int = 4, wait: float = 15, name: str | None = None, **kwargs):
    """A judge's Feedback, the call tried again while it fails for a passing reason, and named
    `name` when given: MLflow logs a Feedback under its own name, and a built-in judge names
    its own (ExpectationsGuidelines gives expectations_guidelines), not the scorer's (3.5a)."""
    import time

    for attempt in range(tries):
        last = attempt == tries - 1
        try:
            fb = judge(**kwargs)
        except Exception as e:
            if last or not transient(f"{type(e).__name__}: {e}"):
                raise
        else:
            if last or not (fb.error and transient(str(fb.error))):
                if name:
                    fb.name = name
                return fb
        time.sleep(wait * 2**attempt)
    raise AssertionError("unreachable")


def as_response(guideline: str) -> str:
    """A behaviour guideline as what the response does: "Says ..." becomes "The response says
    ...". Without a subject, the judge once judged whether the question complied (3.3b)."""
    if guideline.lower().startswith("the response"):
        return guideline
    return "The response " + guideline[:1].lower() + guideline[1:]


def judges(model: str = JUDGE_MODEL):
    """The two judges, each run only on answered rows with its expectation, a call that fails
    for a passing reason tried again (retrying)."""
    from mlflow.genai.scorers import Correctness, ExpectationsGuidelines, scorer

    correctness_judge = Correctness(model=model)
    behaviour_judge = ExpectationsGuidelines(model=model)

    @scorer(name="correctness")
    def correctness(inputs, outputs, expectations):
        if not expectations.get("expected_facts") or not answered(outputs):
            return None
        return retrying(
            correctness_judge,
            name="correctness",
            inputs=inputs,
            outputs=answer_text(outputs),
            expectations={"expected_facts": expectations["expected_facts"]},
        )

    @scorer(name="behaviour")
    def behaviour(inputs, outputs, expectations):
        if not expectations.get("guidelines") or not answered(outputs):
            return None
        return retrying(
            behaviour_judge,
            name="behaviour",
            inputs=inputs,
            outputs=answer_text(outputs),
            expectations={"guidelines": [as_response(g) for g in expectations["guidelines"]]},
        )

    return [correctness, behaviour]


def rules(exists: Callable[[set[str]], set[str]] | None = None):
    """The code assessments as one scorer, one Feedback each."""
    from mlflow.entities import Feedback
    from mlflow.genai.scorers import scorer

    @scorer(name="rules")
    def run(outputs, expectations):
        words = outputs.get("words") if isinstance(outputs, dict) else None
        found = assess(answer_text(outputs), expectations, exists, words)
        return [Feedback(name=k, value=v) for k, v in found.items()]

    return run


def usage():
    """Latency and tokens: as the runner measured them when it asked (`seconds`,
    `total_tokens` in the outputs), else from the trace. A stored answer's trace is made when
    it is scored and takes no time, so its timing says nothing."""
    from mlflow.entities import Feedback
    from mlflow.genai.scorers import scorer

    @scorer(name="usage")
    def run(outputs, trace):
        stored = outputs if isinstance(outputs, dict) else {}
        seconds, tokens = stored.get("seconds"), stored.get("total_tokens")
        if seconds is None and trace is not None and trace.info.execution_time_ms:
            seconds = trace.info.execution_time_ms / 1000
        if tokens is None and trace is not None:
            tokens = (trace.info.token_usage or {}).get("total_tokens")
        out = []
        if seconds is not None:
            out.append(Feedback(name="latency_s", value=seconds))
        if tokens is not None:
            out.append(Feedback(name="total_tokens", value=tokens))
        return out or None

    return run


def trace_judges(variant: str, model: str = JUDGE_MODEL):
    """Judges that read a trace's retriever and tool spans: B and C only, and only on traces
    that have such spans (A and D are Genie, whose internals leave no spans here)."""
    from mlflow.entities import SpanType
    from mlflow.genai.scorers import (
        RetrievalGroundedness,
        RetrievalRelevance,
        ToolCallCorrectness,
        ToolCallEfficiency,
        scorer,
    )

    def when(span_type, judge):
        @scorer(name=judge.name)
        def run(trace):
            if trace is None or not trace.search_spans(span_type=span_type):
                return None
            return judge(trace=trace)

        return run

    out = []
    if variant in ("B", "C"):
        out.append(when(SpanType.RETRIEVER, RetrievalGroundedness(model=model)))
    if variant == "B":
        out.append(when(SpanType.RETRIEVER, RetrievalRelevance(model=model)))
    if variant == "C":
        out += [
            when(SpanType.TOOL, ToolCallCorrectness(model=model)),
            when(SpanType.TOOL, ToolCallEfficiency(model=model)),
        ]
    return out


def scorers_for(variant: str, model: str = JUDGE_MODEL, exists=None) -> list:
    return [*judges(model), rules(exists), usage(), *trace_judges(variant, model)]
