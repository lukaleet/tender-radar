"""Landing files: deterministic gzip JSON lines, raw files as fetched, and a manifest per folder.

The local output folder mirrors the bronze Volumes: `<out>/ted/<publication date>/` goes to
`/Volumes/tender_radar_bronze/ted/landing/<publication date>/`, and `<out>/fx/<fetch date>/`
to the `fx` landing Volume. Same input, same bytes: gzip headers carry no time or name, and
records are sorted, so a re-run rewrites identical files.
"""

import datetime as dt
import gzip
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

MANIFEST_FILE = "manifest.json"


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def file_entry(path: Path, **extra: object) -> dict:
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": sha256_file(path), **extra}


def write_jsonl_gz(path: Path, records: Iterable[dict]) -> dict:
    """Write one JSON object per line, gzip-compressed, atomically. Returns the file entry."""
    partial = path.with_name(path.name + ".part")
    count = 0
    with (
        partial.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz,
    ):
        for record in records:
            line = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            gz.write(line.encode("utf-8") + b"\n")
            count += 1
    partial.replace(path)
    return file_entry(path, records=count)


def write_bytes(path: Path, data: bytes) -> dict:
    partial = path.with_name(path.name + ".part")
    partial.write_bytes(data)
    partial.replace(path)
    return file_entry(path)


def write_manifest(folder: Path, manifest: dict) -> Path:
    path = folder / MANIFEST_FILE
    partial = path.with_name(path.name + ".part")
    partial.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)
    return path
