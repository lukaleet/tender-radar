"""The version of the tender_radar wheel: 0.1.0 plus a hash of the package's source (DR-52).

hatchling reads `__version__` from this file when it builds the wheel (pyproject.toml,
`tool.hatch.version`). The pipeline installs the wheel by its path and keeps its environment
between updates, so the file name has to change whenever the parsers change, and only then.
"""

import hashlib
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "tender_radar"

_digest = hashlib.sha256()
for _path in sorted(PACKAGE.rglob("*.py")):
    _digest.update(_path.relative_to(PACKAGE).as_posix().encode() + b"\0")
    _digest.update(_path.read_bytes() + b"\0")

__version__ = f"0.1.0+{_digest.hexdigest()[:12]}"
