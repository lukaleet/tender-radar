"""Score the extraction of procurement documents against the labels (build plan 2.2; DR-60,
DR-67, DR-68).

Reads eval/labels/extraction.jsonl and the extraction answers, one JSON line per document and
extraction version (eval/extraction/answers.jsonl by default, exported from the pipeline's
extraction table):

    {"publication_number": "777986-2026", "file": "SWZ.pdf", "version": "74e546a5080b",
     "extracted_at": "2026-12-08T09:00:00Z", "lot_count": 1, "error": null, "response": {...}}

`response` is the `response` of `ai_extract`: with citations and confidence on, every value is
`{"value", "citation_ids", "confidence_score"}`, which is unwrapped here. `lot_count` is the
number of lots in the tender's notice, or null. `error` is `ai_extract`'s error message.

These rules were committed before any extraction output was read (DR-60, DR-68):

- Lots. A lot becomes the set of part numbers it names (`1,3` is 1 and 3); empty means the whole
  tender, and so does a set that names every lot of the notice (`1` in a one-lot tender).
- Amounts match when they differ by less than 1; an amount with no currency is in PLN.
- An item matches a label item on these keys; text is not scored, and matched pairs are listed
  side by side for reading:
  - `min_annual_turnover`, `wadium_amount`: lots, amount, currency;
  - `required_references`: lots, count, minimum value with its currency and VAT basis, years
    back, and whether the item belongs to an alternative group; `value_per` only where the label
    asks for more than one contract and says each or in total;
  - `required_certificates`: lots, holder, and a shared identifier in the names: a word with a
    digit (27001, PRINCE2) if the label's name has one, else an acronym (ITIL, IPMA); a label
    name with neither matches on lots and holder alone;
  - `award_criteria`: lots, kind, weight.
- A list field is right on a document when its items and the label's pair off one to one. Items
  are also counted: label items found, and extracted items that match a label item.
- A flag beside a list (DR-67) is right when it equals the label's: true when the label has a
  value, false when the label states there is none, empty when the label says it is not stated.
- `subcontracting_limits` is right when the extraction and the label agree on whether there is
  a limit (false and empty both mean none); `consortium_allowed` when the booleans are equal. It
  is reported but left out of the gate, as every label is true.
- A document with no answer, or with an error, is wrong on every field.
- The earliest version is the headline. A later one is compared with it, paired per field and
  document, with an exact sign test, and reported as tuned on these documents. Label fields
  corrected since the first run are counted.

Counts come with 95% Wilson intervals.

    uv run python eval/extraction/score.py [--answers FILE]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from tender_radar.extraction import FLAGS

ROOT = Path(__file__).resolve().parents[2]
FIELDS = [
    "min_annual_turnover",
    "required_references",
    "required_certificates",
    "wadium_amount",
    "consortium_allowed",
    "subcontracting_limits",
    "award_criteria",
]
LISTS = [f for f in FIELDS if f not in ("consortium_allowed", "subcontracting_limits")]
GATE = [f for f in FIELDS if f != "consortium_allowed"]
# Text shown beside its label for reading, per list field.
TEXT = {
    "min_annual_turnover": "basis",
    "required_references": "scope",
    "required_certificates": "name",
}
Z = 1.959964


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


def count(k: int, n: int) -> str:
    if n == 0:
        return "none"
    lo, hi = wilson(k, n)
    return f"{k} of {n} ({100 * lo:.0f}% to {100 * hi:.0f}%)"


def unwrap(node):
    """Drop the citations and confidence `ai_extract` 2.1 puts around every value."""
    if isinstance(node, dict):
        if "value" in node and set(node) <= {"value", "citation_ids", "confidence_score"}:
            return unwrap(node["value"])
        return {k: unwrap(v) for k, v in node.items()}
    if isinstance(node, list):
        return [unwrap(x) for x in node]
    return node


def confidences(node) -> list[float]:
    if isinstance(node, dict):
        own = [node["confidence_score"]] if node.get("confidence_score") is not None else []
        return own + [c for v in node.values() for c in confidences(v)]
    if isinstance(node, list):
        return [c for x in node for c in confidences(x)]
    return []


def lots(value, lot_count: int | None):
    if value is None or not str(value).strip():
        return "*"
    numbers = frozenset(int(x) for x in re.findall(r"\d+", str(value)))
    if not numbers:
        return str(value).strip().lower()
    if lot_count and numbers == frozenset(range(1, lot_count + 1)):
        return "*"
    return numbers


def same_amount(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 1


def currency(code, amount):
    return None if amount is None else (code or "PLN")


def identifiers(name: str | None) -> tuple[set[str], set[str]]:
    """Words with a digit, and acronyms of two or more capitals, lower-cased."""
    words = re.findall(r"[0-9A-Za-zÀ-ſ]+(?:-[0-9A-Za-z]+)*", name or "")
    digits = {w.lower() for w in words if any(c.isdigit() for c in w)}
    acronyms = {w.lower() for w in words if sum(c.isupper() for c in w) >= 2} - digits
    return digits, acronyms


def label_vat_and_per(item: dict) -> tuple[str | None, str | None]:
    basis = item.get("value_basis") or ""
    vat = basis.split(",")[0].strip() or None
    per = "each" if "each" in basis else "together" if "in total" in basis else None
    return vat, per


def same_item(field: str, lab: dict, ext: dict, lot_count: int | None) -> bool:
    if lots(lab.get("lot"), lot_count) != lots(ext.get("lot"), lot_count):
        return False
    if field in ("min_annual_turnover", "wadium_amount"):
        return same_amount(lab.get("amount"), ext.get("amount")) and currency(
            lab.get("currency"), lab.get("amount")
        ) == currency(ext.get("currency"), ext.get("amount"))
    if field == "required_references":
        vat, per = label_vat_and_per(lab)
        value = lab.get("min_value")
        checks = [
            lab.get("count") == ext.get("count"),
            same_amount(value, ext.get("min_value")),
            currency(lab.get("currency"), value) == currency(ext.get("currency"), value),
            value is None or vat == ext.get("vat"),
            lab.get("years_back") == ext.get("years_back"),
            (lab.get("alternative") is None) == (ext.get("alternative") is None),
            not ((lab.get("count") or 0) > 1 and per) or per == ext.get("value_per"),
        ]
        return all(checks)
    if field == "required_certificates":
        if lab.get("holder") != ext.get("holder"):
            return False
        lab_digits, lab_acronyms = identifiers(lab.get("name"))
        ext_digits, ext_acronyms = identifiers(ext.get("name"))
        if lab_digits:
            return bool(lab_digits & ext_digits)
        if lab_acronyms:
            return bool(lab_acronyms & ext_acronyms)
        return True
    if field == "award_criteria":
        a, b = lab.get("weight_pct"), ext.get("weight_pct")
        same_weight = a is not None and b is not None and abs(float(a) - float(b)) < 0.01
        return lab.get("kind") == ext.get("kind") and same_weight
    raise ValueError(field)


def pair(field: str, labelled: list, extracted: list, lot_count: int | None):
    """Pair label items with extracted items, first match first."""
    left = list(range(len(extracted)))
    pairs, missed = [], []
    for lab in labelled:
        hit = next((j for j in left if same_item(field, lab, extracted[j], lot_count)), None)
        if hit is None:
            missed.append(lab)
        else:
            left.remove(hit)
            pairs.append((lab, extracted[hit]))
    return pairs, missed, [extracted[j] for j in left]


def expected_flag(field: str, label: dict) -> bool | None:
    value = label["value"]
    if field == "subcontracting_limits":
        has = not str(value).strip().lower().startswith("none")
    else:
        has = bool(value)
    if has:
        return True
    return False if label["stated"] else None


def score_field(field: str, label: dict, response: dict | None, lot_count: int | None) -> dict:
    out = {"right": False, "flag": None, "pairs": [], "missed": [], "extra": [], "labelled": 0}
    if isinstance(label["value"], list):
        out["labelled"] = len(label["value"])
        out["missed"] = list(label["value"])
    if field in FLAGS:
        out["flag"] = False
    if response is None:
        return out
    flag = FLAGS.get(field)
    if flag:
        out["flag"] = response.get(flag) == expected_flag(field, label)
    if field == "consortium_allowed":
        out["right"] = response.get(field) == label["value"]
    elif field == "subcontracting_limits":
        out["right"] = bool(response.get(flag)) == bool(expected_flag(field, label))
    else:
        extracted = [x for x in (response.get(field) or []) if isinstance(x, dict)]
        pairs, missed, extra = pair(field, label["value"], extracted, lot_count)
        out.update(pairs=pairs, missed=missed, extra=extra, right=not missed and not extra)
    return out


def prepare(row: dict) -> dict:
    """Unwrap an answer's response and keep each field's lowest confidence, its flag's
    included."""
    raw = row.get("response") or {}
    row["confidence"] = {}
    for f in FIELDS:
        scores = confidences(raw.get(f)) + confidences(raw.get(FLAGS.get(f, "")))
        row["confidence"][f] = min(scores) if scores else None
    row["response"] = unwrap(raw) if raw else None
    return row


def load_answers(path: Path) -> list[dict]:
    lines = path.read_text().splitlines()
    return [prepare(json.loads(line)) for line in lines if line.strip()]


def score_version(labels: list[dict], answers: dict[str, dict]) -> dict[str, dict[str, dict]]:
    """{publication_number: {field: result}} for one version."""
    out = {}
    for doc in labels:
        number = doc["publication_number"]
        row = answers.get(number)
        response = None if row is None or row.get("error") else row["response"]
        lot_count = row.get("lot_count") if row else None
        out[number] = {f: score_field(f, doc["fields"][f], response, lot_count) for f in FIELDS}
    return out


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)[:400]


def groups(labels: list[dict]) -> dict[str, list[str]]:
    per_lot, alternatives, scans = [], [], []
    for doc in labels:
        number, fields = doc["publication_number"], doc["fields"]
        items = [i for f in LISTS for i in fields[f]["value"]]
        if any(i.get("lot") is not None for i in items):
            per_lot.append(number)
        if any("alternative" in i for i in fields["required_references"]["value"]):
            alternatives.append(number)
        evidence = [e for f in FIELDS for e in fields[f]["evidence"]]
        if any(str(e.get("checked", "")).startswith("by eye") for e in evidence):
            scans.append(number)
    return {
        "values per lot": per_lot,
        "alternative references": alternatives,
        "scans": scans,
    }


def field_table(labels: list[dict], results: dict) -> list[str]:
    numbers = [d["publication_number"] for d in labels]
    label = {d["publication_number"]: d["fields"] for d in labels}
    out = [
        "| Field | Right | Right where the label has a value | Label items found "
        "| Extracted items that match | Flag right |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for f in FIELDS:
        rs = [results[n][f] for n in numbers]
        with_value = [n for n in numbers if expected_flag(f, label[n][f])]
        found = sum(len(r["pairs"]) for r in rs)
        extracted = found + sum(len(r["extra"]) for r in rs)
        labelled = sum(r["labelled"] for r in rs)
        name = f if f in GATE else f"{f} (not in the gate)"
        items = (count(found, labelled), count(found, extracted)) if f in LISTS else ("", "")
        flag = count(sum(bool(r["flag"]) for r in rs), len(rs)) if f in FLAGS else ""
        out.append(
            f"| {name} | {count(sum(r['right'] for r in rs), len(rs))} "
            f"| {count(sum(results[n][f]['right'] for n in with_value), len(with_value))} "
            f"| {items[0]} | {items[1]} | {flag} |"
        )
    return out


def report(labels: list[dict], rows: list[dict]) -> str:
    versions: dict[str, dict[str, dict]] = {}
    started: dict[str, str] = {}
    for row in sorted(rows, key=lambda r: r.get("extracted_at") or ""):
        versions.setdefault(row["version"], {})[row["publication_number"]] = row
        started.setdefault(row["version"], row.get("extracted_at") or "")
    if not versions:
        return "No extraction answers."
    first = next(iter(versions))
    scored = {v: score_version(labels, answers) for v, answers in versions.items()}
    results = scored[first]
    numbers = [d["publication_number"] for d in labels]
    label = {d["publication_number"]: d for d in labels}
    answers = versions[first]
    missing = [n for n in numbers if n not in answers]
    failed = [n for n in numbers if n in answers and answers[n].get("error")]
    out = [
        "# Extraction against the labels",
        "",
        f"Headline: version `{first}`, first run {started[first]}. {len(numbers)} labelled "
        f"documents; no answer for {len(missing)}, an error for {len(failed)}"
        + (f" ({', '.join(missing + failed)})" if missing or failed else "")
        + ".",
        "",
    ]
    out += field_table(labels, results)
    out += ["", "## Cases the sample has few of", ""]
    for name, members in groups(labels).items():
        right = ", ".join(f"{f} {sum(results[n][f]['right'] for n in members)}" for f in GATE)
        out.append(f"- {name} ({len(members)} documents): right {right}.")
    first_day = started[first][:10]
    corrected = sum(
        1
        for d in labels
        for f in FIELDS
        if d["fields"][f].get("corrected_on") and d["fields"][f]["corrected_on"] >= first_day
    )
    out += ["", f"Label fields corrected since the first run: {corrected}."]
    for version in list(versions)[1:]:
        later = scored[version]
        out += ["", f"## Version `{version}` against the headline (tuned on these documents)", ""]
        for f in GATE:
            better = sum(later[n][f]["right"] and not results[n][f]["right"] for n in numbers)
            worse = sum(results[n][f]["right"] and not later[n][f]["right"] for n in numbers)
            out.append(
                f"- {f}: right {sum(later[n][f]['right'] for n in numbers)} of {len(numbers)}; "
                f"better on {better}, worse on {worse}, sign test p = "
                f"{sign_test(better, worse):.3f}."
            )
    out += ["", "## Confidence and review", ""]
    out += [
        "Fields of the gate whose lowest confidence is below a threshold would go to review: "
        "how many of the wrong ones that catches, and how many right ones it sends too.",
        "",
        "| Threshold | Wrong fields caught | Right fields sent to review |",
        "| --- | --- | --- |",
    ]
    cells = [
        (results[n][f]["right"], (answers.get(n) or {}).get("confidence", {}).get(f))
        for n in numbers
        for f in GATE
        if n in answers and not answers[n].get("error")
    ]
    wrong = [c for right, c in cells if not right]
    right_ = [c for right, c in cells if right]
    for t in (0.5, 0.7, 0.8, 0.9, 0.95):
        caught = sum(c is not None and c < t for c in wrong)
        sent = sum(c is not None and c < t for c in right_)
        out.append(f"| {t} | {caught} of {len(wrong)} | {sent} of {len(right_)} |")
    out += ["", "## Misses", ""]
    for n in numbers:
        row = answers.get(n) or {}
        for f in FIELDS:
            r = results[n][f]
            flag_wrong = f in FLAGS and not r["flag"]
            if r["right"] and not flag_wrong:
                continue
            lab = label[n]["fields"][f]
            quote = next(iter(lab["evidence"]), {})
            response = row.get("response") or {}
            out.append(
                f"- {n} {f}: label {compact(lab['value'])}, stated {lab['stated']}; extracted "
                f"{compact(response.get(f))}"
                + (f", {FLAGS[f]} {compact(response.get(FLAGS[f]))}" if f in FLAGS else "")
                + f"; lowest confidence {row.get('confidence', {}).get(f)}"
                + (
                    f'; quote p. {quote.get("page")}: "{quote.get("quote", "")[:200]}"'
                    if quote
                    else ""
                )
            )
    out += ["", "## Matched text, for reading", ""]
    for n in numbers:
        for f, key in TEXT.items():
            for lab, ext in results[n][f]["pairs"]:
                out.append(f'- {n} {f}: label "{lab.get(key)}"; extracted "{ext.get(key)}"')
        response = (answers.get(n) or {}).get("response") or {}
        lab = label[n]["fields"]["subcontracting_limits"]
        if response.get("subcontracting_limits") or expected_flag("subcontracting_limits", lab):
            out.append(
                f'- {n} subcontracting_limits: label "{lab["value"]}"; extracted '
                f'"{response.get("subcontracting_limits")}"'
            )
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--answers", type=Path, default=ROOT / "eval/extraction/answers.jsonl")
    args = ap.parse_args()
    if not args.answers.exists():
        print(f"No answers file: {args.answers}", file=sys.stderr)
        return 1
    labels_path = ROOT / "eval/labels/extraction.jsonl"
    labels = [json.loads(line) for line in labels_path.read_text().splitlines()]
    print(report(labels, load_answers(args.answers)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
