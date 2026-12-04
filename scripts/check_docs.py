"""Check the relative links and heading anchors in the repo's Markdown files.

Every link to a file in the repo must point to a file or folder that exists, and every
`#anchor`, in the same file or another Markdown file, must match a heading there, named the
way GitHub names heading anchors. Links to web pages are not fetched. Standard library only,
so CI runs it without installing anything (DR-57).

Usage: python scripts/check_docs.py [FILE.md ...]   (default: every Markdown file in the repo)
Exit code 0 when every link resolves, 1 otherwise, with one line per broken link.
"""

import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "dist",
    "build",
    ".databricks",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
}

FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
# [text](target) and ![alt](target); the target may be <bracketed> and may carry a "title".
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*(<[^>]*>|[^\s)]+)(?:\s+\"[^\"]*\")?\s*\)")
REFERENCE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(\S+)")
HTML_ID = re.compile(r"<a\s+(?:id|name)=\"([^\"]+)\"")
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading: rendered text, lower case, punctuation dropped,
    each space a hyphen."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("`", "").replace("*", "").strip().lower()
    text = "".join(c for c in text if c in " -_" or unicodedata.category(c)[0] in "LNM")
    return text.replace(" ", "-")


def _lines_outside_code(text: str):
    """(line number, line) for every line outside fenced code blocks."""
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = marker
                continue
            if marker[0] == fence[0] and len(marker) >= len(fence):
                fence = None
                continue
        if fence is None:
            yield number, line


def anchors(path: Path) -> set[str]:
    """Every anchor a Markdown file has: its headings (numbered on repeats) and HTML ids."""
    seen: dict[str, int] = {}
    found: set[str] = set()
    for _, line in _lines_outside_code(path.read_text(encoding="utf-8")):
        found.update(HTML_ID.findall(line))
        match = HEADING.match(line)
        if not match:
            continue
        base = slug(match.group(2))
        count = seen.get(base, 0)
        seen[base] = count + 1
        found.add(base if count == 0 else f"{base}-{count}")
    return found


def links(path: Path):
    """(line number, target) for every link in a Markdown file, code left out."""
    for number, line in _lines_outside_code(path.read_text(encoding="utf-8")):
        bare = INLINE_CODE.sub("", line)
        for match in LINK.finditer(bare):
            yield number, match.group(1).strip("<>")
        match = REFERENCE.match(bare)
        if match:
            yield number, match.group(1).strip("<>")


def check(path: Path, root: Path = ROOT, cache: dict[Path, set[str]] | None = None) -> list[str]:
    """One message per broken link in the file."""
    cache = {} if cache is None else cache
    problems = []
    for number, target in links(path):
        if SCHEME.match(target):
            continue
        location, _, anchor = target.partition("#")
        location = unquote(location)
        if not location:
            resolved = path
        elif location.startswith("/"):
            resolved = root / location.lstrip("/")
        else:
            resolved = path.parent / location
        resolved = resolved.resolve()
        where = f"{path.relative_to(root)}:{number}"
        if not resolved.exists():
            problems.append(f"{where}: {target}: no such file")
            continue
        if root not in resolved.parents and resolved != root:
            problems.append(f"{where}: {target}: outside the repo")
            continue
        if anchor and resolved.suffix == ".md":
            if resolved not in cache:
                cache[resolved] = anchors(resolved)
            if unquote(anchor) not in cache[resolved]:
                problems.append(f"{where}: {target}: no heading with anchor #{anchor}")
    return problems


def markdown_files(root: Path = ROOT) -> list[Path]:
    return sorted(
        p
        for p in root.rglob("*.md")
        if not any(part in SKIP_DIRS for part in p.relative_to(root).parts)
    )


def main(argv: list[str]) -> int:
    files = [Path(a).resolve() for a in argv] or markdown_files()
    cache: dict[Path, set[str]] = {}
    problems = [problem for path in files for problem in check(path, ROOT, cache)]
    for problem in problems:
        print(problem)
    print(f"{len(files)} Markdown files, {len(problems)} broken links", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
