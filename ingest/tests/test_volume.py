import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from ingest import __main__ as main
from ingest import volume
from ingest.landing import write_manifest

FRIDAY, SATURDAY = dt.date(2026, 12, 4), dt.date(2026, 12, 5)
TED = "/Volumes/tender_radar_bronze/ted/landing"


class FakeVolume:
    """Stands in for `databricks fs`: files by path, folders made by mkdir, every call kept."""

    def __init__(self, files: dict[str, str] | None = None, fail_on: str | None = None):
        self.files = dict(files or {})
        self.folders: set[str] = set()
        self.calls: list[list[str]] = []
        self.fail_on = fail_on

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        verb, *rest = command[2:]
        if self.fail_on and self.fail_on in command:
            return subprocess.CompletedProcess(command, 1, "", "Error: Unauthorized")
        if verb == "cat":
            path = rest[0].removeprefix("dbfs:")
            if path in self.files:
                return subprocess.CompletedProcess(command, 0, self.files[path], "")
            return subprocess.CompletedProcess(
                command, 1, "", f"Error: file does not exist: {path}"
            )
        if verb == "mkdir":
            self.folders.add(rest[0].removeprefix("dbfs:"))
        elif verb == "cp":
            target = rest[1].removeprefix("dbfs:")
            if target.rsplit("/", 1)[0] not in self.folders:
                return subprocess.CompletedProcess(command, 1, "", "Error: no such directory")
            self.files[target] = Path(rest[0]).read_text(encoding="utf-8", errors="replace")
        return subprocess.CompletedProcess(command, 0, "", "")


def manifest(**fields) -> str:
    return json.dumps({"source": "ted", "ojs_issue": "236/2026", "complete": True, **fields})


@pytest.mark.parametrize(
    ("stored", "day", "landed"),
    [
        (None, FRIDAY, False),
        (manifest(), FRIDAY, True),
        (manifest(complete=False), FRIDAY, False),
        (manifest(complete=None), FRIDAY, True),
        (manifest(ojs_issue=None), SATURDAY, True),
        (manifest(ojs_issue=None), FRIDAY, False),
        (manifest(ojs_issue=None), None, True),
    ],
)
def test_has_landed(stored, day, landed):
    folder = f"{TED}/{(day or FRIDAY).isoformat()}"
    files = {f"{folder}/manifest.json": stored} if stored else {}
    cli = volume.Cli(run=FakeVolume(files))
    assert volume.has_landed(cli, folder, day) is landed


def test_read_manifest_raises_on_other_errors():
    cli = volume.Cli(run=FakeVolume(fail_on="cat"))
    with pytest.raises(volume.CliError, match="Unauthorized"):
        volume.read_manifest(cli, f"{TED}/2026-12-04")


def test_cli_passes_the_profile():
    fake = FakeVolume()
    volume.Cli(profile="some-profile", run=fake)("fs", "ls", "dbfs:/Volumes")
    assert fake.calls == [["databricks", "fs", "ls", "dbfs:/Volumes", "--profile", "some-profile"]]


def test_upload_makes_the_folder_and_copies_the_manifest_last(tmp_path):
    day = tmp_path / "ted" / "2026-12-04"
    day.mkdir(parents=True)
    (day / "notices.jsonl.gz").write_bytes(b"data")
    (day / "notices.jsonl.gz.part").write_bytes(b"half")
    write_manifest(day, {"complete": True})
    unfinished = tmp_path / "fx" / "2026-12-04"
    unfinished.mkdir(parents=True)
    (unfinished / "rates.csv").write_text("x")
    fake = FakeVolume()
    logged = []
    assert volume.upload(volume.Cli(run=fake), tmp_path, "tender_radar_bronze", logged.append) == 1
    verbs = [(c[2], c[-2] if c[2] == "cp" else c[3]) for c in fake.calls]
    assert verbs == [
        ("mkdir", f"dbfs:{TED}/2026-12-04"),
        ("cp", f"dbfs:{TED}/2026-12-04/notices.jsonl.gz"),
        ("cp", f"dbfs:{TED}/2026-12-04/manifest.json"),
    ]
    assert all("--overwrite" in c for c in fake.calls if c[2] == "cp")
    assert "fx/2026-12-04: no manifest, not uploaded" in logged


def test_upload_stops_on_a_failed_copy(tmp_path):
    day = tmp_path / "ted" / "2026-12-04"
    day.mkdir(parents=True)
    write_manifest(day, {"complete": True})
    with pytest.raises(volume.CliError):
        volume.upload(volume.Cli(run=FakeVolume(fail_on="cp")), tmp_path, "c", lambda m: None)


def test_ted_daily_skips_landed_dates(monkeypatch, tmp_path):
    landed = {f"{TED}/2026-12-03/manifest.json": manifest()}
    fake = FakeVolume(landed)
    real_cli = volume.Cli
    monkeypatch.setattr(main.volume, "Cli", lambda profile=None: real_cli(profile, run=fake))
    fetched = []
    monkeypatch.setattr(
        main.ted,
        "fetch_day",
        lambda http, day, out, workdir: fetched.append(day) or {"complete": True},
    )
    monkeypatch.setattr(main, "_summary", lambda manifest: "")
    argv = ["ted-daily", "--from", "2026-12-03", "--to", "2026-12-04", "--skip-landed"]
    argv += ["--out", str(tmp_path)]
    main.main(argv)
    assert fetched == [FRIDAY]


def test_recent_ends_yesterday(monkeypatch):
    class Today(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 4, 6, 0, tzinfo=dt.UTC)

    monkeypatch.setattr(main.dt, "datetime", Today)
    args = main.parser().parse_args(["ted-daily", "--recent", "7"])
    assert main._daily_range(args) == (dt.date(2026, 11, 27), dt.date(2026, 12, 3))


def test_recent_refuses_other_dates():
    with pytest.raises(SystemExit):
        main.main(["ted-daily", "--recent", "7", "--from", "2026-12-01"])
