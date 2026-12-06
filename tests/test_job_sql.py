"""Checks on the SQL files that job SQL file tasks run, and on the profile the pipeline loads.

A SQL file task splits its file at every semicolon, even inside comments and string
literals, so a semicolon anywhere but at the end of a statement breaks the task (2.5c).
Gold company_profile keeps the sections of docs/company-profile.md whose headings start with
"Profile" or "References" and nothing else (src/pipeline/gold/company_profile.sql).
"""

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TASK_SQL = sorted([*ROOT.glob("src/semantics/*.sql"), *ROOT.glob("src/jobs/*.sql")])


@pytest.mark.parametrize("path", TASK_SQL, ids=lambda p: p.name)
def test_semicolons_only_end_statements(path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if ";" not in line:
            continue
        stripped = line.strip()
        assert not stripped.startswith("--"), f"{path.name}:{number}: semicolon in a comment"
        assert stripped.count(";") == 1 and stripped.endswith(";"), (
            f"{path.name}:{number}: a semicolon that does not end the line"
        )


def test_task_sql_files_found():
    assert any(p.name == "fit_scoring.sql" for p in TASK_SQL)


def _kept_sections(text):
    """The same rule as gold company_profile: split before each level-2 heading, keep two."""
    parts = re.split(r"\n(?=## )", text)
    return [p for p in parts if re.match(r"^## (Profile|References)", p)]


def test_profile_keeps_profile_and_references_only():
    text = (ROOT / "docs" / "company-profile.md").read_text(encoding="utf-8")
    kept = _kept_sections(text)
    assert [p.splitlines()[0] for p in kept] == ["## Profile", "## References (last three years)"]
    joined = "\n\n".join(kept)
    assert "| Name | Radarek Software" in joined
    # The demo tender's expected verdict must not reach the agent or the scorer.
    assert "777986-2026" not in joined and "Expected verdict" not in joined
