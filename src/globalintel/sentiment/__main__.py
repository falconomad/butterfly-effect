"""Market sentiment, from the news files to the page.

    python -m globalintel.sentiment daily                 collect, read, snapshots, files for the page
    python -m globalintel.sentiment backfill --days 100   older days, newest first; start again to go on
    python -m globalintel.sentiment tone | snapshots | site | health | migrate
    python -m globalintel.sentiment assign                after new name rules
    python -m globalintel.sentiment flag URL TICKER negative|neutral|positive|"not about it" --by NAME
    python -m globalintel.sentiment save --shared DIR | load --shared DIR
    python -m globalintel.sentiment private-page --page DATA/out/network --out DIR
    python -m globalintel.sentiment openapi --write | keys --service NAME | serve

Exit codes: 0 done, 1 something failed, 3 another run is going on. See docs/sentiment.md.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import sys
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

from . import HOME, collect, figures, health, intake, publish
from .db import connect, utcnow
from .tone import FOLDER, ToneModel

FINAL_AFTER = timedelta(hours=6)    # files in other languages come up to two hours late


@contextlib.contextmanager
def alone(home: Path) -> Iterator[None]:
    home.mkdir(parents=True, exist_ok=True)
    with (home / "run.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another run is going on.", file=sys.stderr)
            raise SystemExit(3) from None
        yield


def wanted(db, days: float) -> list[str]:
    """Files of the last days that were not read yet, newest first."""
    have = {n for (n,) in db.execute("SELECT name FROM slot")}
    end = collect.now() - timedelta(minutes=20)
    return [n for n in collect.slots(end - timedelta(days=days), end) if n not in have]


def gather(db, args: argparse.Namespace, days: float, *, backfilled: bool) -> dict:
    files = collect.fetch(wanted(db, days), workers=args.workers, folder=args.keep_files,
                          stop_after=args.stop_after and args.stop_after * 60)
    return intake.take(db, files, backfilled=backfilled, name="backfill" if backfilled else "collect")


def finished_days(db, back: int) -> list[str]:
    """Days that are over, with news, whose count could have changed."""
    last = f"{collect.now() - FINAL_AFTER - timedelta(days=1):%Y-%m-%d}"
    return [d for d in sorted(figures.coverage(db)) if figures.back(last, back - 1) <= d <= last]


def daily(db, args: argparse.Namespace) -> int:
    """Each part is tried, also when the one before failed: old readings are better than none."""
    result, failed = {}, []

    def part(name: str, do) -> None:
        try:
            result[name] = do()
        except Exception as exc:  # noqa: BLE001 - named in the output and in the health file
            failed.append(name)
            result[name] = {"failed": f"{type(exc).__name__}: {str(exc)[:300]}"}

    model: list[ToneModel] = []
    part("collect", lambda: gather(db, args, args.days or 3, backfilled=False))
    part("model", lambda: model.append(ToneModel(args.model, threads=args.threads)) or {"version": model[0].version})
    version = model[0].version if model else health.last_model(db)
    if model:
        part("tone", lambda: intake.read_tones(db, model[0]))
    if version:
        # The last 5 days again, because a late file or copy can change them. That adds a revision.
        part("snapshots", lambda: figures.snapshots(db, version, finished_days(db, args.again), intake.company_ids()))
        part("site", lambda: publish.build(db, args.home, version, prices=args.prices))
    part("health", lambda: health.write(db, args.home, version, failed))
    print(json.dumps({"at": utcnow(), "failed": failed, **result}, ensure_ascii=False, indent=1))
    return 1 if failed or not version else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--home", type=Path, default=HOME)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("daily", "backfill", "tone", "snapshots", "site", "health", "migrate", "assign"):
        sub = commands.add_parser(name)
        sub.add_argument("--days", type=float)
        sub.add_argument("--again", type=int, default=5, help="finished days to count again")
        sub.add_argument("--workers", type=int, default=4)
        sub.add_argument("--threads", type=int)
        sub.add_argument("--stop-after", type=float, help="minutes, for collecting")
        sub.add_argument("--keep-files", type=Path, help="folder for what was kept of each news file")
        sub.add_argument("--model", type=Path, default=FOLDER)
        sub.add_argument("--prices", type=Path, help="price table; writes HOME/private/, never HOME/out/")
    mark = commands.add_parser("flag")
    mark.add_argument("url")
    mark.add_argument("ticker")
    mark.add_argument("should_be", choices=["negative", "neutral", "positive", "not about it"])
    mark.add_argument("--by", required=True)
    mark.add_argument("--note")
    for name in ("save", "load"):
        commands.add_parser(name).add_argument("--shared", type=Path, required=True)
    copy = commands.add_parser("private-page", help="the page with share prices, for the owner only")
    copy.add_argument("--page", type=Path, required=True, help="DATA/out/network")
    copy.add_argument("--out", type=Path, required=True)
    commands.add_parser("openapi").add_argument("--write", action="store_true")
    for name in ("serve", "keys"):
        sub = commands.add_parser(name)
        sub.add_argument("--environment", choices=["development", "production"], default="development")
        sub.add_argument("--state", type=Path, default=HOME.parent / "sentiment-api", help="the folder with the API keys")
        if name == "serve":
            sub.add_argument("--host", default="127.0.0.1")
            sub.add_argument("--port", type=int, default=8322)
        else:
            sub.add_argument("--service", required=True)
            sub.add_argument("--days", type=int, default=90)
            sub.add_argument("--prices", action="store_true", help="also the owner's price comparison")
    args = parser.parse_args(argv)
    if args.command in ("openapi", "serve", "keys"):
        from . import api
        return api.command(args)
    if args.command == "private-page":
        print(json.dumps(publish.private_page(args.home, args.page, args.out)))
        return 0
    if args.command in ("save", "load"):
        from . import keep
        with alone(args.home):
            print(json.dumps(getattr(keep, args.command)(args.home, args.shared)))
        return 0
    with alone(args.home), contextlib.closing(connect(args.home)) as db:
        if args.command == "daily":
            return daily(db, args)
        if args.command == "flag":
            print(intake.flag(db, args.url, args.ticker.upper(), args.should_be, args.by, args.note))
            return 0
        if args.command == "backfill":
            answer: object = gather(db, args, args.days or 100, backfilled=True)
        elif args.command == "tone":
            answer = intake.read_tones(db, ToneModel(args.model, threads=args.threads))
        elif args.command == "assign":
            answer = {"articles": intake.assign_again(db)}
        elif args.command == "migrate":
            answer = {"step": db.execute("PRAGMA user_version").fetchone()[0]}
        else:
            version = health.last_model(db)
            if version is None:
                print("Nothing was read yet. Run: python -m globalintel.sentiment daily", file=sys.stderr)
                return 1
            if args.command == "snapshots":
                answer = figures.snapshots(db, version, finished_days(db, int(args.days or args.again)), intake.company_ids())
            elif args.command == "site":
                answer = publish.build(db, args.home, version, prices=args.prices)
            else:
                answer = health.write(db, args.home, version, [])
        print(json.dumps(answer, ensure_ascii=False, indent=1))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
