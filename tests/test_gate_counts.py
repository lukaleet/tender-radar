"""The gate's count check (scripts/gate_counts.py): where each TED notice of a day ends up."""

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("gate_counts", ROOT / "scripts" / "gate_counts.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def notice(number="1-2026", **fields):
    row = {
        "publication_number": number,
        "quarantined": False,
        "in_silver": True,
        "form_type": "competition",
        "replaced": False,
        "has_lots": True,
        "has_won_lot": False,
        "in_tender_lots": True,
        "in_awarded_lots": False,
        "copied_later": False,
    }
    return row | fields


def test_current_notices_are_found_in_gold():
    assert gate.place(notice()) == "gold tender_lots"
    won = notice(form_type="result", has_won_lot=True, in_tender_lots=False, in_awarded_lots=True)
    assert gate.place(won) == "gold awarded_lots"


def test_notices_gold_leaves_out_by_design():
    assert gate.place(notice(replaced=True, in_tender_lots=False)) == "replaced by a later notice"
    assert (
        gate.place(notice(form_type="planning", in_tender_lots=False)) == "left out: another form"
    )
    assert (
        gate.place(notice(has_lots=False, in_tender_lots=False))
        == "left out: contract notice with no lot"
    )
    unwon = notice(form_type="result", in_tender_lots=False)
    assert gate.place(unwon) == "left out: result notice with no won lot"
    copy = notice(form_type="result", has_won_lot=True, in_tender_lots=False, copied_later=True)
    assert gate.place(copy) == "left out: same award in a later notice"
    assert (
        gate.place(notice(quarantined=True, in_silver=False, in_tender_lots=False)) == "quarantine"
    )


def test_a_notice_missing_from_gold_or_there_by_mistake_fails():
    assert gate.place(notice(in_tender_lots=False)) == "unaccounted"
    assert gate.place(notice(form_type="result", has_won_lot=True, in_tender_lots=False)) == (
        "unaccounted"
    )
    assert gate.place(notice(replaced=True)) == "unaccounted"
    # Every won lot counted in a later notice and here too: gold holds those awards twice.
    twice = notice(form_type="result", has_won_lot=True, in_tender_lots=False, copied_later=True)
    assert gate.place(twice | {"in_awarded_lots": True}) == "unaccounted"
    assert gate.place(notice(form_type="planning")) == "unaccounted"
    assert gate.place(notice(in_silver=False, in_tender_lots=False)) == "unaccounted"


def test_tally_compares_the_sets():
    counts, failed = gate.tally({"1-2026", "2-2026"}, [notice("1-2026"), notice("3-2026")])
    assert counts["gold tender_lots"] == 2 and counts["not in bronze"] == 1
    assert failed == ["2-2026", "3-2026 (not in TED)"]
    counts, failed = gate.tally({"1-2026"}, [notice("1-2026")])
    assert failed == [] and sum(counts.values()) == 1
