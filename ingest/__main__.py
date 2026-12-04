"""Command line: `python -m ingest {ted-daily,ted-monthly,ecb,upload} ...`.

Exit codes: 0 done and checked; 3 written, but a check failed (see the manifests);
4 a package or date not published yet; 1 any other error; 2 a usage error.
"""

import argparse
import datetime as dt
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

from ingest import ecb, ted, volume
from ingest.http import Http, NotAvailable

EXIT_CHECK_FAILED = 3
EXIT_NOT_AVAILABLE = 4
BRONZE_CATALOG = "tender_radar_bronze"


def _date(value: str) -> dt.date:
    return dt.date.fromisoformat(value)


def _month(value: str) -> tuple[int, int]:
    parsed = dt.datetime.strptime(value, "%Y-%m")
    return parsed.year, parsed.month


def _days(first: dt.date, last: dt.date) -> Iterator[dt.date]:
    day = first
    while day <= last:
        yield day
        day += dt.timedelta(days=1)


def _months(first: tuple[int, int], last: tuple[int, int]) -> Iterator[tuple[int, int]]:
    year, month = first
    while (year, month) <= last:
        yield year, month
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _summary(manifest: dict) -> str:
    check = manifest["check"]
    state = {True: "check passed", False: "CHECK FAILED", None: "not checked"}[manifest["complete"]]
    expected = "" if check.get("expected") is None else f" of {check['expected']} expected"
    return (
        f"{manifest['publication_date']}: issue {manifest['ojs_issue']}, "
        f"{manifest['notices_in_package']} notices in the package, "
        f"{manifest['notices_written']} written{expected} ({check['scope']}), {state}"
    )


def _daily_range(args: argparse.Namespace) -> tuple[dt.date, dt.date]:
    today = dt.datetime.now(dt.UTC).date()
    if args.recent:
        return today - dt.timedelta(days=args.recent), today - dt.timedelta(days=1)
    first = args.date or args.first or today
    return first, args.date or args.last or first


def run_ted_daily(args: argparse.Namespace) -> int:
    first, last = _daily_range(args)
    if last < first:
        raise SystemExit("--to is before --from")
    http = Http(min_interval=1.0)
    cli = volume.Cli(profile=args.profile) if args.skip_landed else None
    status = 0
    with tempfile.TemporaryDirectory(prefix="ted-") as workdir:
        for day in _days(first, last):
            folder = volume.volume_folder(args.catalog, "ted", day.isoformat())
            if cli and volume.has_landed(cli, folder, day):
                _log(f"{day}: landed already, skipped")
                continue
            try:
                manifest = ted.fetch_day(http, day, args.out, Path(workdir))
            except NotAvailable as error:
                _log(f"{day}: not published yet ({error})")
                status = max(status, EXIT_NOT_AVAILABLE)
                continue
            _log(_summary(manifest))
            if manifest["complete"] is False:
                status = max(status, EXIT_CHECK_FAILED)
    return status


def run_ted_monthly(args: argparse.Namespace) -> int:
    last = args.last or args.first
    if last < args.first:
        raise SystemExit("--to is before --from")
    http = Http(min_interval=1.0)
    status = 0
    with tempfile.TemporaryDirectory(prefix="ted-") as workdir:
        for year, month in _months(args.first, last):
            try:
                manifests = ted.fetch_month(
                    http, year, month, args.out, Path(workdir), check_total=not args.no_check
                )
            except NotAvailable as error:
                _log(f"{year}-{month:02d}: no monthly package yet ({error})")
                status = max(status, EXIT_NOT_AVAILABLE)
                continue
            check = manifests[0]["check"]
            state = {True: "check passed", False: "CHECK FAILED", None: "not checked"}[
                manifests[0]["complete"]
            ]
            _log(
                f"{year}-{month:02d}: {len(manifests)} publication dates, {check['found']} "
                f"notices written, search counts {check['expected']}, {state}"
            )
            if manifests[0]["complete"] is False:
                status = max(status, EXIT_CHECK_FAILED)
    return status


def run_ecb(args: argparse.Namespace) -> int:
    today = dt.datetime.now(dt.UTC).date()
    last = args.last or today
    first = args.first or last - dt.timedelta(days=10)
    if last < first:
        raise SystemExit("--to is before --from")
    manifest = ecb.fetch_rates(Http(min_interval=1.0), first, last, args.out, run_date=today)
    _log(
        f"ECB {first}..{last}: {manifest['rows']} rates, {manifest['dates']} dates, "
        f"missing currencies {manifest['missing_currencies'] or 'none'}"
    )
    return 0 if manifest["complete"] else EXIT_CHECK_FAILED


def run_upload(args: argparse.Namespace) -> int:
    uploaded = volume.upload(volume.Cli(profile=args.profile), args.out, args.catalog, _log)
    _log(f"{uploaded} folders uploaded")
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="python -m ingest", description=__doc__.splitlines()[0])
    commands = root.add_subparsers(dest="command", required=True)

    daily = commands.add_parser(
        "ted-daily", help="Polish notices of one or more publication dates, from daily packages"
    )
    daily.add_argument("--date", type=_date, help="one publication date (default: today, UTC)")
    daily.add_argument("--from", dest="first", type=_date, help="first publication date")
    daily.add_argument("--to", dest="last", type=_date, help="last publication date")
    daily.add_argument(
        "--recent", type=int, metavar="N", help="the N dates before today, UTC (the daily run)"
    )
    daily.add_argument(
        "--skip-landed",
        action="store_true",
        help="skip dates whose folder has landed in the Volume (needs the Databricks CLI)",
    )
    daily.set_defaults(run=run_ted_daily)

    monthly = commands.add_parser(
        "ted-monthly", help="Polish notices of whole months, from monthly packages (backfill)"
    )
    monthly.add_argument("--from", dest="first", type=_month, required=True, help="YYYY-MM")
    monthly.add_argument("--to", dest="last", type=_month, help="YYYY-MM (default: --from)")
    monthly.add_argument(
        "--no-check", action="store_true", help="skip the month total check against search"
    )
    monthly.set_defaults(run=run_ted_monthly)

    rates = commands.add_parser("ecb", help="ECB euro reference rates")
    rates.add_argument("--from", dest="first", type=_date, help="default: --to minus 10 days")
    rates.add_argument("--to", dest="last", type=_date, help="default: today, UTC")
    rates.set_defaults(run=run_ecb)

    upload = commands.add_parser(
        "upload", help="upload every finished folder under --out to the bronze landing Volumes"
    )
    upload.set_defaults(run=run_upload)

    for command in (daily, monthly, rates, upload):
        command.add_argument(
            "--out", type=Path, default=Path("build/landing"), help="default: build/landing"
        )
    for command in (daily, upload):
        command.add_argument("--catalog", default=BRONZE_CATALOG, help=f"default: {BRONZE_CATALOG}")
        command.add_argument(
            "--profile", help="Databricks CLI profile (default: the environment's credentials)"
        )
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if getattr(args, "date", None) and (args.first or args.last):
        raise SystemExit("use --date or --from/--to, not both")
    if getattr(args, "recent", None) is not None:
        if args.date or args.first or args.last:
            raise SystemExit("use --recent alone, without --date or --from/--to")
        if args.recent < 1:
            raise SystemExit("--recent must be at least 1")
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
