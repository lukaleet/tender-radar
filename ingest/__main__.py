"""Command line: `python -m ingest {ted-daily,ted-monthly,ecb} ...`.

Exit codes: 0 done and checked; 3 written, but a check failed (see the manifests);
4 a package or date not published yet; 1 any other error; 2 a usage error.
"""

import argparse
import datetime as dt
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

from ingest import ecb, ted
from ingest.http import Http, NotAvailable

EXIT_CHECK_FAILED = 3
EXIT_NOT_AVAILABLE = 4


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


def run_ted_daily(args: argparse.Namespace) -> int:
    first = args.date or args.first or dt.datetime.now(dt.UTC).date()
    last = args.date or args.last or first
    if last < first:
        raise SystemExit("--to is before --from")
    http = Http(min_interval=1.0)
    status = 0
    with tempfile.TemporaryDirectory(prefix="ted-") as workdir:
        for day in _days(first, last):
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


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="python -m ingest", description=__doc__.splitlines()[0])
    commands = root.add_subparsers(dest="command", required=True)

    daily = commands.add_parser(
        "ted-daily", help="Polish notices of one or more publication dates, from daily packages"
    )
    daily.add_argument("--date", type=_date, help="one publication date (default: today, UTC)")
    daily.add_argument("--from", dest="first", type=_date, help="first publication date")
    daily.add_argument("--to", dest="last", type=_date, help="last publication date")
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

    for command in (daily, monthly, rates):
        command.add_argument(
            "--out", type=Path, default=Path("build/landing"), help="default: build/landing"
        )
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if getattr(args, "date", None) and (args.first or args.last):
        raise SystemExit("use --date or --from/--to, not both")
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
