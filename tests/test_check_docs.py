"""Tests for scripts/check_docs.py, the link check CI runs on the documentation (DR-57)."""

from pathlib import Path

import pytest

from scripts import check_docs


@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        ("Where it sits", "where-it-sits"),
        (
            "DR-16 Chunking with `ai_prep_search`, pinned",
            "dr-16-chunking-with-ai_prep_search-pinned",
        ),
        (
            "DR-42 The bundle's target, root path and identities",
            "dr-42-the-bundles-target-root-path-and-identities",
        ),
        (
            "Round 1: installed tooling vs plan (2 December 2026)",
            "round-1-installed-tooling-vs-plan-2-december-2026",
        ),
        ("Parts 5 and 6: the agent and its chat app", "parts-5-and-6-the-agent-and-its-chat-app"),
        ("**Bold** and [a link](x.md)", "bold-and-a-link"),
        ("Zażółć gęślą jaźń", "zażółć-gęślą-jaźń"),
    ],
)
def test_slug_follows_github(heading, anchor):
    assert check_docs.slug(heading) == anchor


def _write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_repeated_headings_are_numbered_and_code_is_skipped(tmp_path):
    doc = _write(
        tmp_path,
        "a.md",
        '# Title\n## Limits\n## Limits\n```\n## Not a heading\n```\n<a id="custom"></a>\n',
    )
    assert check_docs.anchors(doc) == {"title", "limits", "limits-1", "custom"}


def test_good_links_pass(tmp_path):
    _write(tmp_path, "docs/b.md", "# B\n## Design\n")
    _write(tmp_path, "src/tool.py", "")
    doc = _write(
        tmp_path,
        "docs/a.md",
        "# A\n"
        "[b](b.md), [design](b.md#design), [here](#a), [code](../src/tool.py), [root](/docs/b.md)\n"
        "[web](https://example.com/x.md#nowhere), [mail](mailto:someone@example.com)\n"
        "`[not a link](missing.md)`\n"
        "```\n[not a link](missing.md)\n```\n"
        "[ref]: b.md#design\n",
    )
    assert check_docs.check(doc, tmp_path) == []


def test_broken_links_are_reported_with_their_line(tmp_path):
    _write(tmp_path, "docs/b.md", "# B\n")
    doc = _write(
        tmp_path,
        "docs/a.md",
        "# A\n[gone](gone.md)\n[anchor](b.md#nowhere)\n[self](#nowhere)\n[out](../../x.md)\n",
    )
    assert check_docs.check(doc, tmp_path) == [
        "docs/a.md:2: gone.md: no such file",
        "docs/a.md:3: b.md#nowhere: no heading with anchor #nowhere",
        "docs/a.md:4: #nowhere: no heading with anchor #nowhere",
        "docs/a.md:5: ../../x.md: no such file",
    ]
