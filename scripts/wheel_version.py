"""The version of the tender_radar wheel: 0.1.0 plus a hash of the package's files (DR-52).

hatchling reads `__version__` from this file when it builds the wheel (pyproject.toml,
`tool.hatch.version`). The pipeline installs the wheel by its path and keeps its environment
between updates, so the file name has to change whenever the package changes, and only then:
its Python source and the reference data in `data/` (DR-61), not the bytecode caches.
"""

import hashlib
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "tender_radar"

_digest = hashlib.sha256()
_FILES = [p for p in PACKAGE.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
for _path in sorted(_FILES):
    _digest.update(_path.relative_to(PACKAGE).as_posix().encode() + b"\0")
    _digest.update(_path.read_bytes() + b"\0")

__version__ = f"0.1.0+{_digest.hexdigest()[:12]}"
