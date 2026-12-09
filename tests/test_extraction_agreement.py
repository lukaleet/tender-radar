"""The SWZ against notice check (eval/extraction/agreement.py, DR-78)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval" / "extraction"))

import agreement  # noqa: E402


def test_a_silent_notice_gives_no_signal():
    assert agreement.notice_label("required_references", {"references_required": None}) is None
    assert agreement.notice_label("subcontracting_limits", {}) is None
    assert agreement.notice_label("wadium_amount", None) is None


def test_a_notice_that_speaks_becomes_a_label():
    item = {"lot": None, "amount": 20000, "currency": "PLN"}
    label = agreement.notice_label(
        "wadium_amount", {"wadium_required": True, "wadium_amount": [item]}
    )
    assert label == {"value": [item], "stated": True}
    assert agreement.notice_label("subcontracting_limits", {"subcontracting_limited": False}) == {
        "value": "none",
        "stated": True,
    }


def test_references_carry_vat_and_per_as_a_label_does():
    item = agreement.as_label_item("required_references", {"vat": "gross", "value_per": "each"})
    assert item["value_basis"] == "gross, each"
    assert agreement.score.label_vat_and_per(item) == ("gross", "each")
    empty = agreement.as_label_item("required_references", {})
    assert agreement.score.label_vat_and_per(empty) == (None, None)


def test_identical_readings_agree_and_different_ones_are_flagged():
    labels = [{"publication_number": "1-2026", "fields": {}}]
    deposit = {"lot": None, "amount": 20000, "currency": "PLN"}
    swz_resp = {"wadium_required": True, "wadium_amount": [deposit]}
    for f in agreement.score.FIELDS:
        labels[0]["fields"][f] = {
            "value": [] if f in agreement.score.LISTS else "none",
            "stated": False,
        }
    labels[0]["fields"]["consortium_allowed"] = {"value": True, "stated": True}
    swz = {"1-2026": {"response": swz_resp, "lot_count": 1, "confidence": {}}}
    same = {"1-2026": {"response": dict(swz_resp), "lot_count": 1}}
    rows = {r["field"]: r for r in agreement.compare(labels, swz, same)}
    assert rows["wadium_amount"]["notice_speaks"] and not rows["wadium_amount"]["flagged"]
    other = {
        "1-2026": {
            "response": {"wadium_required": True, "wadium_amount": [deposit | {"amount": 5}]}
        }
    }
    rows = {r["field"]: r for r in agreement.compare(labels, swz, other)}
    assert rows["wadium_amount"]["flagged"]
    assert not rows["required_references"]["notice_speaks"]
