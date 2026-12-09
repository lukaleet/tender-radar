"""The `ai_extract` schema and instructions for procurement documents (build plan 2.2; DR-15,
DR-60, DR-67).

Both live in `data/` beside this module, so they ship in the wheel the pipeline installs and
every change goes through a pull request:

- `extraction_schema.json`: the schema in the format `ai_extract` 2.x takes, one entry per field
  with its type and a description. The seven labelled fields of `eval/labels/extraction.jsonl`
  keep their names, list items carry the part (`lot`) they apply to, and each list field has a
  flag beside it that says whether the document asks for it, so "the SWZ asks for none" and
  "the SWZ does not say" stay apart.
- `extraction_instructions.md`: how Polish SWZ documents phrase each field, sent as the
  `instructions` option.

They were written from the labelling rules in `eval/labels/README.md` and committed before any
extraction output was read: the first run on the 35 labelled documents is the headline score
(D22, DR-60). `version()` names the schema, instructions and options together, so every
extracted row can say which ones produced it.

Standard library only: the pipeline calls these loaders, and the tests run without Spark. Each
loader checks its file against the limits the `ai_extract` documentation states and raises
`ValueError` on the first problem, so a bad edit fails the pipeline update.
"""

from __future__ import annotations

import hashlib
import json
from importlib import resources

# The options of DR-15, as `ai_extract` takes them (a map of strings).
OPTIONS = {
    "version": "2.1",
    "enableCitations": "true",
    "enableConfidenceScores": "true",
    "mode": "precision",
}

# Each labelled list or text field and the flag beside it that says whether the document asks
# for it: true, false (the document says there is none) or empty (it does not say).
FLAGS = {
    "min_annual_turnover": "turnover_required",
    "required_references": "references_required",
    "required_certificates": "certificates_required",
    "wadium_amount": "wadium_required",
    "subcontracting_limits": "subcontracting_limited",
}

# Limits from the ai_extract documentation (checked 6 December 2026).
TYPES = {"string", "integer", "number", "boolean", "enum", "object", "array"}
MAX_FIELDS = 256
MAX_NAME = 150
MAX_DEPTH = 12
MAX_ENUM = 500
MAX_INSTRUCTIONS = 20_000


def _read(name: str) -> str:
    return resources.files("tender_radar").joinpath("data", name).read_text("utf-8")


def _check(node: object, path: str, depth: int, names: list[str], named: bool = True) -> None:
    if depth > MAX_DEPTH:
        raise ValueError(f"{path}: nested deeper than {MAX_DEPTH} levels")
    if not isinstance(node, dict):
        raise ValueError(f"{path}: expected an object with a type")
    kind = node.get("type")
    if kind not in TYPES:
        raise ValueError(f"{path}: type {kind!r} is not one of {sorted(TYPES)}")
    allowed = {"type", "description"} | {
        "enum": {"labels"},
        "object": {"properties"},
        "array": {"items"},
    }.get(kind, set())
    extra = set(node) - allowed
    if extra:
        raise ValueError(f"{path}: unexpected keys {sorted(extra)}")
    if named and not str(node.get("description", "")).strip():
        raise ValueError(f"{path}: no description")
    if kind == "enum":
        labels = node.get("labels")
        if not isinstance(labels, list) or not labels or len(labels) > MAX_ENUM:
            raise ValueError(f"{path}: an enum needs 1 to {MAX_ENUM} labels")
        if len(set(labels)) != len(labels) or not all(isinstance(x, str) for x in labels):
            raise ValueError(f"{path}: enum labels must be distinct strings")
    elif kind == "object":
        _fields(node.get("properties"), path, depth + 1, names)
    elif kind == "array":
        _check(node.get("items"), f"{path}[]", depth + 1, names, named=False)


def _fields(props: object, path: str, depth: int, names: list[str]) -> None:
    if not isinstance(props, dict) or not props:
        raise ValueError(f"{path or 'schema'}: expected a non-empty object of fields")
    for name, node in props.items():
        if not name or len(name) > MAX_NAME:
            raise ValueError(f"{path}.{name}: a field name needs 1 to {MAX_NAME} characters")
        names.append(name)
        _check(node, f"{path}.{name}" if path else name, depth, names)
    if len(names) > MAX_FIELDS:
        raise ValueError(f"more than {MAX_FIELDS} fields")


def schema(text: str | None = None) -> dict:
    """The extraction schema, checked."""
    data = json.loads(_read("extraction_schema.json") if text is None else text)
    _fields(data, "", 1, [])
    return data


def schema_json(text: str | None = None) -> str:
    """The schema as the compact JSON string `ai_extract` takes."""
    return json.dumps(schema(text), ensure_ascii=False, separators=(",", ":"))


def instructions(text: str | None = None) -> str:
    """The instructions, checked: `ai_extract` takes fewer than 20,000 characters."""
    value = (_read("extraction_instructions.md") if text is None else text).strip()
    if not value:
        raise ValueError("extraction instructions: empty")
    if len(value) >= MAX_INSTRUCTIONS:
        raise ValueError(f"extraction instructions: {len(value)} characters, the limit is 20,000")
    return value


def version(schema_text: str | None = None, instructions_text: str | None = None) -> str:
    """A short name for the schema, instructions and options together: the first 12 hex
    characters of a SHA-256 over all three."""
    payload = json.dumps(
        {
            "schema": schema(schema_text),
            "instructions": instructions(instructions_text),
            "options": OPTIONS,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
