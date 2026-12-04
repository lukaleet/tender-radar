"""The bronze landing Volumes, through the Databricks CLI: what has landed, and the upload.

A local `<out>/<source>/<folder>/` goes to `/Volumes/<catalog>/<source>/landing/<folder>/`.
The CLI signs in from the environment (GitHub Actions: DATABRICKS_HOST, DATABRICKS_CLIENT_ID
and DATABRICKS_CLIENT_SECRET for tender-radar-ingest, D14) or from `--profile`. `fs cp` creates
no folders in a Volume (0.19c), so each folder is made first. The manifest is copied last:
a folder whose manifest is there is complete, and that is what the daily run checks.
"""

import datetime as dt
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from ingest.landing import MANIFEST_FILE

# What the CLI (v1.29.0) prints for a missing file or folder (1.3a).
MISSING = ("file does not exist", "no such directory", "no such file")


class CliError(RuntimeError):
    pass


class Cli:
    def __init__(
        self,
        profile: str | None = None,
        run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    ) -> None:
        self.profile = profile
        self._run = run

    def __call__(self, *args: str) -> subprocess.CompletedProcess:
        command = ["databricks", *args]
        if self.profile:
            command += ["--profile", self.profile]
        return self._run(command, capture_output=True, text=True, check=False)

    def check(self, *args: str) -> str:
        result = self(*args)
        if result.returncode != 0:
            raise CliError(f"databricks {' '.join(args)}: {result.stderr.strip()[:500]}")
        return result.stdout


def volume_folder(catalog: str, source: str, folder: str) -> str:
    return f"/Volumes/{catalog}/{source}/landing/{folder}"


def read_manifest(cli: Cli, folder: str) -> dict | None:
    """The manifest of a landed folder, or None when it has not landed."""
    result = cli("fs", "cat", f"dbfs:{folder}/{MANIFEST_FILE}")
    if result.returncode == 0:
        return json.loads(result.stdout)
    if any(text in result.stderr.lower() for text in MISSING):
        return None
    raise CliError(f"databricks fs cat {folder}/{MANIFEST_FILE}: {result.stderr.strip()[:500]}")


def has_landed(cli: Cli, folder: str, day: dt.date | None = None) -> bool:
    """Whether a folder has landed and needs no new fetch.

    A folder lands when its manifest is there and its check did not fail: a failed check
    is fetched again. TED publishes OJ S on weekdays only (an issue each weekday except
    holidays, 1.2b), so a weekday that landed without an issue is fetched again too: the
    search may simply not have had it yet. A holiday then costs two search requests a run.
    """
    manifest = read_manifest(cli, folder)
    if manifest is None or manifest.get("complete") is False:
        return False
    no_issue = manifest.get("source") == "ted" and manifest.get("ojs_issue") is None
    return not (no_issue and day is not None and day.weekday() < 5)


def upload(cli: Cli, out: Path, catalog: str, log: Callable[[str], None] | None = None) -> int:
    """Upload every finished local folder (one with a manifest). Returns the folders uploaded."""
    log = log or (lambda message: print(message, file=sys.stderr, flush=True))
    uploaded = 0
    for source in sorted(p for p in out.iterdir() if p.is_dir()) if out.exists() else []:
        for folder in sorted(p for p in source.iterdir() if p.is_dir()):
            manifest = folder / MANIFEST_FILE
            if not manifest.exists():
                log(f"{source.name}/{folder.name}: no manifest, not uploaded")
                continue
            remote = volume_folder(catalog, source.name, folder.name)
            cli.check("fs", "mkdir", f"dbfs:{remote}")
            files = sorted(
                f
                for f in folder.iterdir()
                if f.is_file() and f.name != MANIFEST_FILE and not f.name.endswith(".part")
            )
            for path in [*files, manifest]:
                cli.check("fs", "cp", str(path), f"dbfs:{remote}/{path.name}", "--overwrite")
            log(f"{source.name}/{folder.name}: {len(files) + 1} files to {remote}")
            uploaded += 1
    return uploaded
