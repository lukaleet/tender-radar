"""The ai_extract schema and instructions load, pass the documented limits, and can be compared
with the extraction labels field by field (build plan 2.2, DR-67)."""

import json
import re
from pathlib import Path

import pytest

from tender_radar import extraction

LABELS = Path(__file__).resolve().parents[1] / "eval/labels/extraction.jsonl"
# Keys of a label's list item that the schema names differently or leaves out. The labels' free
# text `value_basis` ("gross, each", "net, in total") becomes two enums, `vat` and `value_per`;
# `parts` lists sub-criteria, which the schema folds into the criterion's total weight.
LABEL_ONLY = {"required_references": {"value_basis"}, "award_criteria": {"parts"}}


def labels():
    return [json.loads(line) for line in LABELS.read_text().splitlines()]


def test_schema_and_instructions_load():
    data = extraction.schema()
    assert json.loads(extraction.schema_json()) == data
    assert len(extraction.instructions()) < 20_000


def test_schema_holds_the_labelled_fields_and_their_flags():
    labelled = set(labels()[0]["fields"])
    assert set(extraction.schema()) == labelled | set(extraction.FLAGS.values())
    assert set(extraction.FLAGS) <= labelled
    for flag in extraction.FLAGS.values():
        assert extraction.schema()[flag]["type"] == "boolean"


def test_every_list_item_names_its_part():
    for name, node in extraction.schema().items():
        if node["type"] == "array":
            assert next(iter(node["items"]["properties"])) == "lot", name


def test_label_items_fit_the_schema():
    data = extraction.schema()
    for row in labels():
        for name, field in row["fields"].items():
            if not isinstance(field["value"], list):
                continue
            props = data[name]["items"]["properties"]
            for item in field["value"]:
                unknown = set(item) - set(props) - LABEL_ONLY.get(name, set())
                assert not unknown, (row["publication_number"], name, unknown)
                for key, value in item.items():
                    if key in props and props[key]["type"] == "enum" and value is not None:
                        assert value in props[key]["labels"], (name, key, value)
                lot = item.get("lot")
                assert lot is None or re.fullmatch(r"\d+(,\d+)*", lot), lot


def test_label_value_basis_maps_to_the_two_enums():
    for row in labels():
        for item in row["fields"]["required_references"]["value"]:
            basis = item["value_basis"]
            if basis is None:
                assert item["min_value"] is None
                continue
            assert basis.split(",")[0] in {"gross", "net"}, basis


def test_instructions_cover_every_field():
    text = extraction.instructions()
    for name in extraction.schema():
        assert f"`{name}`" in text, name


@pytest.mark.parametrize("name", ["extraction_schema.json", "extraction_instructions.md"])
def test_no_dashes(name):
    text = (Path(extraction.__file__).parent / "data" / name).read_text()
    assert chr(0x2014) not in text and chr(0x2013) not in text  # em and en dash


def test_version_is_stable_and_changes_with_the_instructions():
    first = extraction.version()
    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert extraction.version() == first
    assert extraction.version(instructions_text=extraction.instructions() + " x") != first


@pytest.mark.parametrize(
    ("schema", "message"),
    [
        ('{"a": {"type": "date", "description": "d"}}', "is not one of"),
        ('{"a": {"type": "string"}}', "no description"),
        ('{"a": {"type": "enum", "labels": [], "description": "d"}}', "labels"),
        ('{"a": {"type": "string", "enum": ["x"], "description": "d"}}', "unexpected keys"),
        ('{"a": {"type": "array", "description": "d"}}', "expected an object"),
        ('{"' + "a" * 151 + '": {"type": "string", "description": "d"}}', "characters"),
        ("{}", "non-empty"),
    ],
)
def test_bad_schemas_are_refused(schema, message):
    with pytest.raises(ValueError, match=message):
        extraction.schema(schema)


def test_too_deep_and_too_many_fields_are_refused():
    node = {"type": "string", "description": "d"}
    for _ in range(12):
        node = {"type": "object", "description": "d", "properties": {"x": node}}
    with pytest.raises(ValueError, match="deeper"):
        extraction.schema(json.dumps({"a": node}))
    wide = {f"f{i}": {"type": "string", "description": "d"} for i in range(257)}
    with pytest.raises(ValueError, match="more than 256"):
        extraction.schema(json.dumps(wide))


def test_long_instructions_are_refused():
    with pytest.raises(ValueError, match="20,000"):
        extraction.instructions("x" * 20_000)
