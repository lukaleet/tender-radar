"""The extraction scorer's rules (eval/extraction/score.py, DR-68), on answers made from the
labels themselves and on small changes to them."""

import copy
import json
from pathlib import Path

import pytest

from eval.extraction import score
from tender_radar.extraction import FLAGS

LABELS = Path(__file__).resolve().parents[1] / "eval/labels/extraction.jsonl"


def labels():
    return [json.loads(line) for line in LABELS.read_text().splitlines()]


def as_extraction(doc: dict) -> dict:
    """The answer a perfect extraction would give for a label, in the schema's shape."""
    out = {}
    for field, label in doc["fields"].items():
        if field in FLAGS:
            out[FLAGS[field]] = score.expected_flag(field, label)
        value = copy.deepcopy(label["value"])
        if field == "required_references":
            for item in value:
                item["vat"], item["value_per"] = score.label_vat_and_per(item)
                del item["value_basis"]
        if field == "award_criteria":
            for item in value:
                item.pop("parts", None)
        if field == "subcontracting_limits":
            value = None if str(value).startswith("none") else value
        out[field] = value
    return out


def wrapped(node):
    """The same answer with citations and confidence around every value, as ai_extract 2.1
    returns it."""
    if isinstance(node, dict):
        return {k: wrapped(v) for k, v in node.items()}
    if isinstance(node, list):
        return [wrapped(x) for x in node]
    return {"value": node, "citation_ids": ["c1"], "confidence_score": 0.9}


def row(doc, response, version="v1", at="2026-12-08T09:00:00Z", lot_count=None, error=None):
    return {
        "publication_number": doc["publication_number"],
        "file": doc["main_file"],
        "version": version,
        "extracted_at": at,
        "lot_count": lot_count,
        "error": error,
        "response": response,
    }


def results_for(doc, response, lot_count=None):
    return score.score_version(
        [doc],
        {
            doc["publication_number"]: row(doc, response, lot_count=lot_count)
            | {"response": score.unwrap(response)}
        },
    )[doc["publication_number"]]


def test_a_perfect_extraction_is_right_everywhere():
    docs = labels()
    for doc in docs:
        results = results_for(doc, wrapped(as_extraction(doc)))
        for field, r in results.items():
            assert r["right"], (doc["publication_number"], field)
            assert r["flag"] in (True, None), (doc["publication_number"], field)


def test_an_empty_value_has_no_confidence():
    # ai_extract 2.1 returns an empty value as {"citation_ids": [], "confidence_score": null,
    # "value": null} (2.2a).
    empty = {"citation_ids": [], "confidence_score": None, "value": None}
    answer = {"wadium_amount": [{"lot": empty, "amount": {"value": 5000, "confidence_score": 1}}]}
    assert score.confidences(answer) == [1]
    assert score.unwrap(answer) == {"wadium_amount": [{"lot": None, "amount": 5000}]}


def test_unwrap_and_confidences():
    answer = wrapped({"a": [{"b": 1}], "c": True})
    assert score.unwrap(answer) == {"a": [{"b": 1}], "c": True}
    assert score.confidences(answer) == [0.9, 0.9]


def doc_with(field, value, stated=True):
    doc = copy.deepcopy(labels()[0])
    for name in doc["fields"]:
        doc["fields"][name] = {
            "value": [] if name in score.LISTS else None,
            "stated": False,
            "evidence": [],
            "note": "",
        }
    doc["fields"]["consortium_allowed"]["value"] = True
    doc["fields"]["subcontracting_limits"]["value"] = "none"
    doc["fields"][field] = {"value": value, "stated": stated, "evidence": [], "note": ""}
    return doc


def test_a_lot_naming_every_part_is_the_whole_tender():
    doc = doc_with("wadium_amount", [{"lot": None, "amount": 5000, "currency": "PLN"}])
    answer = as_extraction(doc)
    answer["wadium_amount"] = [{"lot": "1,2", "amount": 5000, "currency": "PLN"}]
    assert results_for(doc, answer, lot_count=2)["wadium_amount"]["right"]
    assert not results_for(doc, answer, lot_count=3)["wadium_amount"]["right"]
    answer["wadium_amount"] = [{"lot": "1", "amount": 5000, "currency": "PLN"}]
    assert results_for(doc, answer, lot_count=1)["wadium_amount"]["right"]


def test_amounts_currency_and_extra_items():
    doc = doc_with("wadium_amount", [{"lot": "2", "amount": 5000, "currency": "PLN"}])
    answer = as_extraction(doc)
    answer["wadium_amount"] = [{"lot": "2", "amount": 5000.4, "currency": None}]
    assert results_for(doc, answer)["wadium_amount"]["right"]
    answer["wadium_amount"] = [{"lot": "2", "amount": 5001, "currency": "PLN"}]
    assert not results_for(doc, answer)["wadium_amount"]["right"]
    answer["wadium_amount"] = [
        {"lot": "2", "amount": 5000, "currency": "PLN"},
        {"lot": "3", "amount": 7000, "currency": "PLN"},
    ]
    r = results_for(doc, answer)["wadium_amount"]
    assert not r["right"] and len(r["pairs"]) == 1 and len(r["extra"]) == 1


def reference(**kw):
    item = {
        "lot": None,
        "count": 1,
        "scope": "x",
        "min_value": 500000,
        "currency": "PLN",
        "value_basis": "gross",
        "years_back": 3,
    }
    return item | kw


def test_reference_value_per_counts_only_for_several_contracts():
    doc = doc_with("required_references", [reference()])
    answer = as_extraction(doc)
    answer["required_references"][0]["value_per"] = "together"
    assert results_for(doc, answer)["required_references"]["right"]
    doc = doc_with("required_references", [reference(count=2, value_basis="gross, each")])
    answer = as_extraction(doc)
    answer["required_references"][0]["value_per"] = "together"
    assert not results_for(doc, answer)["required_references"]["right"]


def test_reference_vat_and_alternative():
    doc = doc_with("required_references", [reference()])
    answer = as_extraction(doc)
    answer["required_references"][0]["vat"] = "net"
    assert not results_for(doc, answer)["required_references"]["right"]
    answer = as_extraction(doc)
    answer["required_references"][0]["alternative"] = 1
    assert not results_for(doc, answer)["required_references"]["right"]


@pytest.mark.parametrize(
    ("label", "extracted", "same"),
    [
        ("ISO/IEC 27001 or an equivalent", "ISO 27001 lub równoważny", True),
        ("ISO 9001:2015 for servicing", "ISO 27001", False),
        ("IPMA level C or equivalent", "certyfikat IPMA poziom C", True),
        ("ITIL 4 Foundation or equivalent (service manager)", "ITIL 4 Foundation", True),
        ("a vendor certificate for the offered system", "certyfikat producenta", True),
    ],
)
def test_certificate_names_share_an_identifier(label, extracted, same):
    lab = {"lot": None, "name": label, "holder": "staff"}
    ext = {"lot": None, "name": extracted, "holder": "staff"}
    assert score.same_item("required_certificates", lab, ext, None) is same
    assert not score.same_item("required_certificates", lab, ext | {"holder": "bidder"}, None)


def test_flags_and_subcontracting():
    doc = doc_with("subcontracting_limits", "none", stated=True)
    answer = as_extraction(doc)
    answer["subcontracting_limited"] = None
    r = results_for(doc, answer)["subcontracting_limits"]
    assert r["right"] and not r["flag"]
    doc = doc_with("wadium_amount", [], stated=False)
    answer = as_extraction(doc)
    answer["wadium_required"] = False
    r = results_for(doc, answer)["wadium_amount"]
    assert r["right"] and not r["flag"]


def test_a_missing_or_failed_document_is_wrong_everywhere():
    doc = labels()[0]
    results = score.score_version([doc], {})[doc["publication_number"]]
    assert not any(r["right"] for r in results.values())
    failed = row(doc, None, error="parse failed")
    results = score.score_version([doc], {doc["publication_number"]: failed})
    assert not any(r["right"] for r in results[doc["publication_number"]].values())


def test_report_with_a_later_version():
    docs = labels()
    rows = [row(d, wrapped(as_extraction(d))) for d in docs]
    worse = copy.deepcopy(rows[0])
    worse["response"] = None
    worse["error"] = "x"
    later = [r | {"version": "v2", "extracted_at": "2026-12-09T09:00:00Z"} for r in rows[1:]]
    later.append(worse | {"version": "v2", "extracted_at": "2026-12-09T09:00:00Z"})
    text = score.report(docs, [score.prepare(r) for r in rows + later])
    assert "Headline: version `v1`" in text
    assert "| wadium_amount | 35 of 35" in text
    assert "## Version `v2` against the headline" in text
    assert "worse on 1" in text
    assert "Label fields corrected since the first run: 0." in text
    assert "| 0.5 | 0 of 0 | 0 of 210 |" in text


def test_prepare_keeps_the_lowest_confidence_per_field():
    doc = next(d for d in labels() if d["fields"]["award_criteria"]["value"])
    answer = wrapped(as_extraction(doc))
    answer["wadium_required"]["confidence_score"] = 0.4
    prepared = score.prepare(row(doc, answer))
    assert prepared["confidence"]["wadium_amount"] == 0.4
    assert prepared["confidence"]["award_criteria"] == 0.9
    assert prepared["response"] == as_extraction(doc)
