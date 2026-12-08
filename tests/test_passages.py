"""The passages the AI Search index is built from (src/tender_radar/passages.py, DR-77)."""

import datetime as dt

from tender_radar import passages

TENDER = {
    "tender_id": "833977-2026",
    "notice_title": "ZP 59/26 Zakup i wdrożenie systemu SEOD",
    "buyer_name": "Wojewódzki Specjalistyczny Szpital",
    "main_cpv": "48000000",
    "deadline": dt.datetime(2026, 12, 10, 9),
    "publication_date": dt.date(2026, 12, 4),
}


def section(lot_id, key, position, text, title=None, lot_title=None):
    return TENDER | {
        "lot_id": lot_id,
        "section": key,
        "position": position,
        "title": title or key,
        "text": text,
        "lot_title": lot_title,
    }


def test_split_text_keeps_every_word_and_respects_the_limit():
    text = ("Zdanie pierwsze jest krótkie. " * 40 + "\n\n") * 3 + "x" * 700
    pieces = passages.split_text(text, 500)
    assert all(0 < len(p) <= 500 for p in pieces)
    assert "".join(pieces).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(
        " ", ""
    )
    assert passages.split_text("  krótki  ", 500) == ["krótki"]
    assert passages.split_text("   ", 500) == []


def test_split_text_prefers_paragraph_ends():
    first, second = "a " * 100, "b " * 100
    assert passages.split_text(f"{first}\n\n{second}", 250) == [first.strip(), second.strip()]


def test_notice_passages_pack_sections_per_lot_and_leave_out_exclusion_grounds():
    rows = [
        section(None, "notice", 0, "Opis zamówienia SEOD.", "Description"),
        section(None, "exclusion_grounds", 1, "Art. 108 ust. 1 Pzp. " * 50, "Exclusion grounds"),
        section("LOT-0001", "lot", 3, "Wdrożenie SEOD.", "Lot LOT-0001", "SEOD"),
        section(
            "LOT-0001",
            "guarantee",
            6,
            "Wadium 20.000,00 zł",
            "Lot LOT-0001: tender guarantee",
            "SEOD",
        ),
        section(
            "LOT-0001", "award_criteria", 5, "Cena 60%", "Lot LOT-0001: award criteria", "SEOD"
        ),
    ]
    out = passages.notice_passages(rows)
    assert [p["passage_id"] for p in out] == [
        "notice|833977-2026|-|0",
        "notice|833977-2026|LOT-0001|0",
    ]
    whole, lot = out
    assert "Art. 108" not in whole["text"] and whole["sections"] == "notice"
    # In the notice's own order: the lot, then award criteria, then the guarantee.
    assert lot["sections"] == "lot,award_criteria,guarantee"
    assert lot["text"].index("Cena 60%") < lot["text"].index("Wadium")
    assert lot["text_to_embed"].startswith(
        "Tender 833977-2026: ZP 59/26 Zakup i wdrożenie systemu SEOD\n"
        "Buyer: Wojewódzki Specjalistyczny Szpital\nLot LOT-0001: SEOD\n\n## Lot LOT-0001\n"
    )
    assert lot["cpv_division"] == "48" and lot["cpv_class"] == "4800"
    assert lot["chars"] == len(lot["text"]) and lot["source"] == "notice"


def test_a_long_section_becomes_several_passages_each_with_its_heading():
    long = "\n\n".join(f"Akapit {i}. " + "słowo " * 60 for i in range(30))
    out = passages.notice_passages([section("LOT-0001", "lot_note", 4, long, "Lot note")])
    assert len(out) > 3
    assert all(p["chars"] <= passages.MAX_CHARS for p in out)
    assert all(p["text"].startswith("## Lot note\n") for p in out)
    assert len({p["passage_id"] for p in out}) == len(out)


def test_document_passages_keep_short_chunks_and_split_long_ones():
    embed = (
        "The following passage represents a chunk of content from a document.\n"
        "Document Title: POSTANOWIENIA SWZ\nSection Header: 5. WARUNKI UDZIAŁU\n"
        "Content:\n"
    )
    short = "Wykonawca wykaże 3 wdrożenia SEOD."
    table = "| wiersz | wartość |\n" * 400
    rows = [
        TENDER
        | {
            "folder": "777986-2026",
            "file": "ZP_59_26_SWZ.pdf",
            "chunk_position": position,
            "chunk_to_retrieve": text,
            "chunk_to_embed": embed + text,
            "first_page": 4,
            "last_page": 5,
        }
        for position, text in ((1, table), (0, short))
    ]
    out = passages.document_passages(rows)
    first = out[0]
    assert first["passage_id"] == "document|777986-2026|ZP_59_26_SWZ.pdf|0|0"
    assert first["tender_id"] == "833977-2026" and first["source"] == "document"
    assert first["sections"] == "5. WARUNKI UDZIAŁU" and first["first_page"] == 4
    assert first["text"] == short
    assert first["text_to_embed"].endswith(embed + short)
    assert "Document: ZP_59_26_SWZ.pdf\n" in first["text_to_embed"]
    pieces = out[1:]
    assert len(pieces) > 1 and all(p["chars"] <= passages.MAX_CHARS for p in pieces)
    assert all(p["text_to_embed"].endswith(p["text"]) for p in pieces)
    assert all("Section Header: 5. WARUNKI UDZIAŁU" in p["text_to_embed"] for p in pieces)


def test_every_passage_has_every_column_and_the_rules_version():
    out = passages.notice_passages([section(None, "notice", 0, "Opis.")])
    names = [name for name, _ in passages.COLUMNS]
    assert list(out[0]) == names
    assert out[0]["passage_version"] == passages.version()
    assert passages.SCHEMA.startswith("passage_id STRING, tender_id STRING")
