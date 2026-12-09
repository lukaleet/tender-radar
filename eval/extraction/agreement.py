"""Does disagreement between the SWZ and the notice point to wrong SWZ values? (DR-78)

A confidence threshold would send to review 2 of the 15 wrong gate fields of the SWZ headline
at every level from 0.5 to 0.95 (2.2g), so it is no review signal. Each of the 35 labelled
tenders also has its notice extracted with the same schema (2.2d), which gives a second reading
of the same requirements. This checks whether the two readings disagreeing marks the wrong
values.

These rules were written on 8 December 2026 before any agreement was computed:

- Per tender and gate field, the SWZ answer of the headline version is scored with the scorer's
  rules (eval/extraction/score.py), the notice's answer standing in for the label: its items,
  and its flag as `stated`.
- The notice speaks on a field when its flag is true or false, or its list has items. Where it
  is silent (no flag and no items) there is no signal, as notices are often silent (2.2d).
- A field is flagged when the notice speaks and the SWZ answer is not right against it.
- Against the labels: how many of the wrong SWZ fields are flagged, how many of the right ones
  are flagged too, and on how many the notice is silent, with 95% Wilson intervals.
- It is worth using as the review signal if it flags at least 8 of the 15 wrong fields, half,
  where confidence flags 2, while flagging at most 39 of the 195 right ones, one in five, a
  load one person can review for 35 tenders.

    uv run python eval/extraction/fetch.py --profile free-edition
    uv run python eval/extraction/fetch.py --profile free-edition --source notice
    uv run python eval/extraction/agreement.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import score  # noqa: E402

ROOT = HERE.parents[1]
WANT_WRONG = 8
MAX_RIGHT = 39


def headline(rows: list[dict]) -> dict[str, dict]:
    """The earliest version's answer per publication number, as the scorer takes it."""
    versions: dict[str, dict[str, dict]] = {}
    for row in sorted(rows, key=lambda r: r.get("extracted_at") or ""):
        versions.setdefault(row["version"], {})[row["publication_number"]] = row
    return next(iter(versions.values())) if versions else {}


def as_label_item(field: str, item: dict) -> dict:
    """An extracted item in the label's shape: references carry VAT and per in value_basis."""
    if field != "required_references":
        return item
    per = {"each": "each", "together": "in total"}.get(item.get("value_per") or "", "")
    return item | {"value_basis": f"{item.get('vat') or ''}, {per}"}


def notice_label(field: str, response: dict | None) -> dict | None:
    """The notice's answer as a label, or None where the notice is silent."""
    if response is None:
        return None
    flag = response.get(score.FLAGS[field]) if field in score.FLAGS else None
    if field == "subcontracting_limits":
        if flag is None:
            return None
        return {"value": "limits" if flag else "none", "stated": True}
    items = [as_label_item(field, x) for x in response.get(field) or [] if isinstance(x, dict)]
    if flag is None and not items:
        return None
    return {"value": items, "stated": flag is not None}


def compare(labels: list[dict], swz: dict[str, dict], notice: dict[str, dict]) -> list[dict]:
    truth = score.score_version(labels, swz)
    out = []
    for doc in labels:
        number = doc["publication_number"]
        s_row, n_row = swz.get(number), notice.get(number)
        s_resp = None if s_row is None or s_row.get("error") else s_row["response"]
        n_resp = None if n_row is None or n_row.get("error") else n_row["response"]
        lot_count = (s_row or {}).get("lot_count")
        for field in score.GATE:
            label = notice_label(field, n_resp)
            flagged = None
            if label is not None:
                flagged = not score.score_field(field, label, s_resp, lot_count)["right"]
            out.append(
                {
                    "publication_number": number,
                    "field": field,
                    "right": truth[number][field]["right"],
                    "notice_speaks": label is not None,
                    "flagged": bool(flagged),
                    "confidence": (s_row or {}).get("confidence", {}).get(field),
                }
            )
    return out


def report(rows: list[dict]) -> str:
    wrong = [r for r in rows if not r["right"]]
    right = [r for r in rows if r["right"]]
    caught = sum(r["flagged"] for r in wrong)
    noise = sum(r["flagged"] for r in right)
    silent_wrong = sum(not r["notice_speaks"] for r in wrong)
    silent_all = sum(not r["notice_speaks"] for r in rows)
    verdict = "worth using" if caught >= WANT_WRONG and noise <= MAX_RIGHT else "not enough"
    lines = [
        "# SWZ against notice: disagreement as a review signal",
        "",
        f"{len(rows)} gate fields of {len(rows) // len(score.GATE)} tenders; the notice is "
        f"silent on {silent_all}.",
        "",
        f"- Wrong SWZ fields flagged: {score.count(caught, len(wrong))}; the notice is silent "
        f"on {silent_wrong} of them.",
        f"- Right SWZ fields flagged: {score.count(noise, len(right))}.",
        f"- Against the bar set beforehand (at least {WANT_WRONG} wrong, at most {MAX_RIGHT} "
        f"right): {verdict}.",
        "",
        "| Field | Wrong flagged | Right flagged | Notice silent |",
        "| --- | --- | --- | --- |",
    ]
    for field in score.GATE:
        f_rows = [r for r in rows if r["field"] == field]
        f_wrong = [r for r in f_rows if not r["right"]]
        f_right = [r for r in f_rows if r["right"]]
        lines.append(
            f"| {field} | {sum(r['flagged'] for r in f_wrong)} of {len(f_wrong)} | "
            f"{sum(r['flagged'] for r in f_right)} of {len(f_right)} | "
            f"{sum(not r['notice_speaks'] for r in f_rows)} of {len(f_rows)} |"
        )
    lines += ["", "Wrong fields, and whether the notice flags them:", ""]
    for r in wrong:
        state = "flagged" if r["flagged"] else "agrees" if r["notice_speaks"] else "silent"
        lines.append(f"- {r['publication_number']} {r['field']}: {state}")
    return "\n".join(lines)


def main() -> int:
    labels = [
        json.loads(line)
        for line in (ROOT / "eval/labels/extraction.jsonl").read_text().splitlines()
    ]
    swz = headline(score.load_answers(HERE / "answers.jsonl"))
    notice = headline(score.load_answers(HERE / "answers_notice.jsonl"))
    print(report(compare(labels, swz, notice)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
