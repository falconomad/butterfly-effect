"""The daily run, saving its state, and collecting the files for the page.

    python -m globalintel.pipeline unpack --data DIR --shared DIR   newest saved state into DIR
    python -m globalintel.pipeline daily --data DIR                 every step, in order
    python -m globalintel.pipeline pack --data DIR --shared DIR     save the state, keep the last 3
    python -m globalintel.pipeline site --data DIR --out DIR        files for the page, with index
    python -m globalintel.pipeline steps                            what the daily run would do

Every step is its own process with a time limit. One that fails does not stop the others.
Exit codes of `daily`: 0 done (sources that failed are named), 1 a building step failed or no source
worked, 3 another run holds the lock, 75 stopped at --stop-after: start it again to go on.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import health
from .health import DATA, DB, ROOT, moment, read_json, save, stamp, utcnow

RESUME_HOURS = 12
KEEP_VERSIONS, KEEP_LOGS = 3, 14
GOOD = ("ok", "partial")
SETTLED = (*GOOD, "not installed", "not due")  # not repeated when a run is resumed
# Not saved: logs, results that can be built again, downloads that can be fetched again.
NOT_SAVED = {"logs", "out", "cache", "tmp"}
NOT_SAVED_ENDINGS = ("-wal", "-shm", "-journal", ".lock", ".part")
# Slow-moving inputs that the modules read from folders next to DATA.
BESIDE = ("impact/*.*", "impact/results/*.csv", "exposures/exposures.parquet", "prices/*.parquet", "prices_live/*.parquet",
          "graph/*.*")
NAME = re.compile(r"state-(\d{8}T\d{6}Z)\.json")


class Stop(Exception):
    """Ends the command with a message and an exit code."""

    def __init__(self, text: str, code: int = 1) -> None:
        super().__init__(text)
        self.code = code


# ---------------------------------------------------------------- the steps


@dataclass(frozen=True)
class Context:
    data: Path
    db: Path

    @property
    def site(self) -> Path:
        return self.data / "site"

    @property
    def impact(self) -> Path:
        return self.data.parent / "impact"


@dataclass(frozen=True)
class Step:
    name: str
    module: str
    args: Callable[[Context], list]
    minutes: float
    kind: str = "build"  # collect: outside sources. build: our own work
    needs: Callable[[Context], list[Path]] = field(default=lambda c: [])
    after: Callable[[Context], None] | None = None
    days: int = 0  # run only when it last worked this many days ago
    makes: tuple[str, ...] = ()  # files in DATA/site that must be new after the step


def _plain(*words: str) -> Callable[[Context], list]:
    return lambda c: [*words, "--data", c.data]


def _shocks(c: Context) -> list:
    """The event files written by hand together with the published automatic ones."""
    return ["--shocks", c.data / "shocks"]


def _impact_args(c: Context) -> list:
    return ["run", "--prune", *_shocks(c), "--tables", c.impact, "--accounts", c.impact / "accounts.csv",
            "--exposures", c.data.parent / "exposures" / "exposures.parquet",
            "--debt", c.data / "debt.csv", "--out", c.impact / "results"]


def _table_args(c: Context) -> list:
    """The two steps that trace figures through the same tables as the numbers per stock."""
    return [*_shocks(c), "--tables", c.impact, "--accounts", c.impact / "accounts.csv",
            "--exposures", c.data.parent / "exposures" / "exposures.parquet",
            "--debt", c.data / "debt.csv", "--out", c.site]


def _page_args(c: Context) -> list:
    return [*_shocks(c), "--results", c.impact / "results", "--out", c.data / "impact_page",
            "--members", c.impact / "members.csv", "--accounts", c.impact / "accounts.csv"]


STEPS = [
    Step("official collect", "cli", lambda c: ["daily", "--db", c.db], 20, "collect"),
    Step("events collect", "events", _plain("collect"), 30, "collect"),
    Step("events build", "events", _plain("build"), 45, makes=("events.json", "storylines.json")),
    Step("markets collect", "markets", _plain("collect"), 30, "collect"),
    Step("markets site", "markets", _plain("site"), 5, makes=("series.json",)),
    Step("geopolitics collect", "geopolitics", _plain("collect"), 30, "collect"),
    Step("geopolitics build", "geopolitics", _plain("build"), 10, makes=("relations.json",)),
    Step("drafts find", "drafts", lambda c: ["find", "--db", c.db, "--data", c.data], 10),
    Step("drafts check", "drafts",
         lambda c: ["check", "--data", c.data, "--home", c.data.parent], 10),
    Step("drafts auto", "drafts",
         lambda c: ["auto", "--data", c.data, "--home", c.data.parent], 10),
    Step("us rates", "rates", _plain(), 2, "collect"),
    Step("year changes", "swings", _plain(), 2),
    Step("gather events", "pipeline", _plain("gather"), 2),
    Step("debt", "debt", lambda c: ["--accounts", c.impact / "accounts.csv", "--cache",
         c.data / "debt_frames", "--out", c.data / "debt.csv"], 10, "collect", days=30),
    Step("impact run", "impact", _impact_args, 10, needs=lambda c: [
        c.impact / "tables.npz", c.impact / "trade.parquet", c.impact / "accounts.csv"]),
    Step("impact page", "impact_page", _page_args, 5,
         needs=lambda c: [c.impact / "members.csv", c.impact / "results"],
         after=lambda c: publish_impacts(c)),
    Step("transmission", "transmission", _table_args, 10, makes=("channels.json",)),
    Step("scenarios", "scenarios",
         lambda c: [*_table_args(c), "--members", c.impact / "members.csv"], 10, makes=("scenarios.json",)),
    Step("whatif", "whatif", _table_args, 10, makes=("whatif.json",)),
    Step("graph build", "graph", _plain("build"), 15, makes=("companies.json", "links.json")),
    Step("chains", "chains", _plain("build"), 5, makes=("chains.json",)),
    Step("scorecard", "scorecard", _plain("build"), 5, makes=("scorecards.json",)),
    Step("reactions", "reactions", lambda c: ["site", "--data", c.data, *_shocks(c)], 15, makes=("reactions.json",)),
    Step("hypotheses page", "hypotheses", _plain("page"), 5, makes=("hypotheses.json",)),
    # The ledger itself compares with what it wrote before: only new or changed numbers are added.
    Step("ledger freeze", "ledger", lambda c: ["freeze", "--data", c.data, *_shocks(c)], 10),
    # Asks the SEC for new accounts. A failure costs nothing: it is tried again the next day.
    Step("ledger due", "ledger", _plain("due"), 15, "collect", days=7),
    Step("ledger score", "ledger", _plain("score"), 5, makes=("forecasts.json",)),
    Step("health", "health", lambda c: ["--data", c.data, "--db", c.db], 5,
         makes=("health.json",)),
    Step("freshness", "freshness", _plain(), 5, makes=("freshness.json",)),
    # Last, so that the app also shows the state of this run.
    Step("market view", "market_view", _plain("build"), 5, makes=("market_view.json",)),
    Step("network page", "network_page", _plain(), 5),
    Step("app", "app_build", lambda c: ["--data", c.data, "--results", c.impact / "results",
                                        "--out", c.data / "out" / "app"], 10),
]


def installed(module: str) -> bool:
    return importlib.util.find_spec(f"globalintel.{module}") is not None


def begun(event: dict, today: str) -> dict:
    """A signed order is in force from its stated day. Bills are not: they can still be stopped."""
    if event.get("status") == "signed, not in force yet" and event.get("in_force_from", "9999") <= today:
        return event | {"status": "in force"}
    return event


def gather(data: Path) -> list[str]:
    """Put the event files of the repository and the published drafts into DATA/shocks."""
    target = data / "shocks"
    target.mkdir(parents=True, exist_ok=True)
    names = []
    for path in sorted((ROOT / "shocks").glob("*.json")):
        save(target / path.name, begun(json.loads(path.read_text(encoding="utf-8")), stamp(utcnow())[:10]))
        names.append(path.name)
    for path in sorted((data / "drafts" / "published").glob("*.json")):
        if path.name in names:  # an event written by hand always wins
            continue
        event = json.loads(path.read_text(encoding="utf-8"))
        seen = event.get("review")
        words = (f"Found by the program and accepted by {seen['by']} on {seen['at'][:10]}."
                 if isinstance(seen, dict) else
                 "Found by the program and accepted by fixed rules. No person has checked it.")
        event["assumptions"] = [words, *event.get("assumptions", [])]
        save(target / path.name, event)
        names.append(path.name)
    for path in sorted([*(data / "rates").glob("*.json"), *(data / "swings").glob("*.json")]):
        copy_file(path, target / path.name)
        names.append(path.name)
    for old in target.glob("*.json"):  # this folder is ours alone
        if old.name not in names:
            old.unlink()
    return names


def publish_impacts(c: Context) -> None:
    """Copy the numbers per event to DATA/site/impacts and write the list impacts.json."""
    source, target = c.data / "impact_page" / "data", c.site / "impacts"
    target.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in sorted(source.glob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        copy_file(path, target / path.name)
        rows.append({"impact_id": path.stem, **{k: body.get(k) for k in (
            "title", "status", "first", "summary", "totals", "sources")},
            "companies": len(body.get("rows", [])), "file": f"impacts/{path.name}"})
    if not rows:
        raise ValueError("no event numbers were written")
    kept = {r["impact_id"] for r in rows}
    for old in target.glob("*.json"):  # this folder is ours alone
        if old.stem not in kept:
            old.unlink()
    save(c.site / "impacts.json", {
        "schema_version": "v1", "generated_at": stamp(utcnow()),
        "model_version": health.engine_version()["model_version"], "impacts": rows})


# ---------------------------------------------------------------- running


@contextlib.contextmanager
def lock(data: Path) -> Iterator[int]:
    """One run at a time. The system frees the lock when the last holder ends, also after a crash."""
    data.mkdir(parents=True, exist_ok=True)
    with (data / "pipeline.lock").open("a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.seek(0)
            raise Stop(f"Another run holds the lock ({f.read().strip() or 'unknown'}).", 3) from None
        f.seek(0)
        f.truncate()
        f.write(f"process {os.getpid()} since {stamp(utcnow())}")
        f.flush()
        yield f.fileno()


def log_line(data: Path, entry: dict) -> None:
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with (data / "runs.jsonl").open("a+b") as f:
        # After a crash the last line may be cut off. Start on a new line, so only that one is lost.
        if f.seek(0, os.SEEK_END):
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                line = "\n" + line
        f.write(line.encode())
        f.flush()
        os.fsync(f.fileno())


class Signals:
    """Turns a stop signal into an exit, but not in the short time in which a step is started:
    a step that is not yet known here could not be ended."""

    starting = asked = False

    def stop(self, *_: object) -> None:
        self.asked = True
        if not self.starting:
            sys.exit(143)


SIGNALS = Signals()


def _end(process: subprocess.Popen) -> None:
    """Stop the step and everything it started."""
    for sign, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, sign)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(wait)


def jobs_since(c: Context, begun: str) -> tuple[list[str], list[str]]:
    """Sources that worked and that failed since a time, from the database and status files."""
    tried: dict[str, bool] = {}
    if c.db.exists():
        with contextlib.suppress(sqlite3.Error), contextlib.closing(
                health.read_only(c.db)) as con:
            for row in con.execute("SELECT job, finished_at, error FROM job_run"
                                   " WHERE started_at >= ? ORDER BY id", (begun,)):
                tried[row["job"]] = bool(row["finished_at"] and not row["error"])
    start = moment(begun)
    for name, entry in health.status_files(c.data).items():
        at = moment(entry.get("last_try"))
        if at and start and at >= start:
            tried[name] = not entry.get("error")
    return (sorted(j for j, good in tried.items() if good),
            sorted(j for j, good in tried.items() if not good))


def tail(path: Path, lines: int = 3) -> str:
    found = [x for x in path.read_text(encoding="utf-8", errors="replace").splitlines()
             if x.strip(" ~^")]
    return health.safe(" | ".join(found[-lines:]))


def last_success(data: Path, name: str) -> datetime | None:
    rows = health.step_rows(health.run_log(data / "runs.jsonl"))
    return next((moment(r["last_success"]) for r in rows if r["step"] == name), None)


def run_step(step: Step, c: Context, log: Path, lock_fd: int | None = None) -> dict:
    began, begun = time.monotonic(), stamp(utcnow())

    def result(status: str, note: str | None = None, **more) -> dict:
        return {"step": step.name, "step_kind": step.kind, "status": status, "started_at": begun,
                "finished_at": stamp(utcnow()), "seconds": round(time.monotonic() - began, 1),
                "note": note, **more}

    if not installed(step.module):
        return result("not installed")
    if step.days and (last := last_success(c.data, step.name)) and (
            utcnow() - last < timedelta(days=step.days, hours=-6)):
        return result("not due", f"It worked on {last:%Y-%m-%d}. It runs every {step.days} days.")
    if gone := [p for p in step.needs(c) if not p.exists()]:
        where = ", ".join(p.relative_to(c.data.parent).as_posix() for p in gone)
        return result("blocked", f"Missing: {where}")
    command = [sys.executable, "-m", f"globalintel.{step.module}", *map(str, step.args(c))]
    paths = [str(ROOT / "src"), os.environ.get("PYTHONPATH", "")]
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as out:
        # The step keeps the lock open too: if this program is killed, a step that still runs
        # goes on holding the lock, so a second run cannot start next to it.
        SIGNALS.starting = True
        process = subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
            start_new_session=True, pass_fds=[lock_fd] if lock_fd is not None else [],
            env={**os.environ, "PYTHONUNBUFFERED": "1",
                 "PYTHONPATH": os.pathsep.join(filter(None, paths))})
        try:
            SIGNALS.starting = False
            if SIGNALS.asked:
                sys.exit(143)
            code = process.wait(step.minutes * 60)
        except subprocess.TimeoutExpired:
            _end(process)
            return result("timed out", f"Stopped after {step.minutes:g} minutes. {tail(log)}")
        except BaseException:
            _end(process)
            raise
    worked, broken = jobs_since(c, begun) if step.kind == "collect" else ([], [])
    if code:
        if step.kind == "collect" and worked:
            named = f"Failed: {', '.join(broken)}." if broken else tail(log)
            return result("partial", named, exit_code=code, sources_failed=broken)
        return result("failed", tail(log), exit_code=code, sources_failed=broken)
    if step.after:
        try:
            step.after(c)
        except (OSError, ValueError) as exc:
            return result("failed", health.safe(f"{type(exc).__name__}: {exc}"), exit_code=0)
    start = moment(begun)
    if old := [n for n in step.makes if not (c.site / n).exists() or (
            start and (c.site / n).stat().st_mtime < start.timestamp())]:
        return result("failed", f"It ended without an error but did not write {', '.join(old)}.",
                      exit_code=0)
    if broken:
        return result("partial" if worked else "failed", f"Failed: {', '.join(broken)}.",
                      sources_failed=broken)
    return result("ok")


def verdict(steps: dict[str, dict]) -> tuple[str, int]:
    """The state of a run and its exit code."""
    collect = [s["status"] for s in steps.values() if s["step_kind"] == "collect"
               and s["status"] not in ("not installed", "not due")]
    bad = [s for s in steps.values() if s["status"] in ("failed", "timed out", "blocked")]
    if (collect and not any(s in GOOD for s in collect)) or any(
            s["step_kind"] == "build" for s in bad):
        return "failed", 1
    lacking = any(s["status"] in ("partial", "not installed") for s in steps.values())
    return ("partial" if bad or lacking else "ok"), 0


def daily(c: Context, *, fresh: bool = False, only: list[str] | None = None,
          stop_after: float | None = None, steps: list[Step] | None = None) -> int:
    steps = STEPS if steps is None else steps
    names = [s.name for s in steps]
    if only and (wrong := [n for n in only if n not in names]):
        raise Stop(f"Unknown step: {', '.join(wrong)}. Known: {', '.join(names)}", 2)
    with lock(c.data) as held:
        now, clock = utcnow(), time.monotonic()
        state_file = c.data / "state" / "pipeline.json"
        old = read_json(state_file)
        begun = moment(old.get("started_at")) if isinstance(old, dict) else None
        go_on = bool(not fresh and not only and begun and not old.get("finished_at")
                     and now - begun < timedelta(hours=RESUME_HOURS))
        state = old if go_on else {"run_id": now.strftime("%Y%m%dT%H%M%SZ"),
                                   "started_at": stamp(now), "finished_at": None, "steps": {}}
        done: dict[str, dict] = state["steps"]
        if go_on:
            print(f"Going on with run {state['run_id']}: {len(done)} steps have a result.")
        for old_logs in sorted((c.data / "logs").glob("*"))[:-KEEP_LOGS]:
            shutil.rmtree(old_logs, ignore_errors=True)
        ran = []
        for number, step in enumerate(steps, 1):
            if only and step.name not in only:
                continue
            # Health describes this run, so it is always made again.
            if step.name != "health" and done.get(step.name, {}).get("status") in SETTLED:
                continue
            if stop_after is not None and time.monotonic() - clock > stop_after * 60:
                print(f"Stopped before '{step.name}' as asked. Start the command again to go on.")
                return 75
            file = c.data / "logs" / state["run_id"] / f"{number:02}-{step.name.replace(' ', '-')}.log"
            result = run_step(step, c, file, held)
            done[step.name] = result
            ran.append(result)
            log_line(c.data, {"kind": "step", "run_id": state["run_id"], **result})
            if not only:
                save(state_file, state)
            print(f"{result['status']:>13}  {step.name}  {result['seconds']:.0f}s"
                  + (f"  {result['note']}" if result["note"] else ""), flush=True)
        shown = {r["step"]: r for r in ran} if only else done
        status, code = verdict(shown)
        finished = stamp(utcnow())
        counts = dict(Counter(s["status"] for s in shown.values()))
        log_line(c.data, {"kind": "run", "run_id": state["run_id"], "status": status,
                          "started_at": stamp(now), "finished_at": finished, "only": only,
                          "seconds": round(time.monotonic() - clock, 1), "counts": counts})
        if not only:
            save(state_file, state | {"finished_at": finished, "status": status})
        print(f"\nRun {state['run_id']}: {status}. "
              + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())) + ".")
        lost = sorted({j for s in shown.values() for j in s.get("sources_failed") or []})
        if lost:
            print(f"Sources that failed: {', '.join(lost)}. The other sources are up to date.")
        return code


# ---------------------------------------------------------------- saving and loading the state


def file_hash(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def copy_file(source: Path, target: Path) -> None:
    """Copy so that a reader sees the old file or the new one, never half of it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    shutil.copy2(source, part)
    with part.open("rb+") as f:
        os.fsync(f.fileno())
    part.replace(target)


def is_sqlite(path: Path) -> bool:
    with path.open("rb") as f:
        return f.read(16) == b"SQLite format 3\0"


def snapshot(source: Path, target: Path) -> None:
    """A consistent copy of a database, also while another program has it open."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(health.read_only(source)) as a, contextlib.closing(
            sqlite3.connect(target)) as b:
        a.backup(b)
        b.execute("PRAGMA journal_mode=DELETE")
        if (found := b.execute("PRAGMA quick_check").fetchone()[0]) != "ok":
            raise Stop(f"{source.name} is damaged: {found}")


def documents(db: Path) -> int | None:
    if not db.exists():
        return None
    with contextlib.closing(health.read_only(db)) as con:
        try:
            return con.execute("SELECT count(*) FROM document").fetchone()[0]
        except sqlite3.OperationalError:
            return None


def saved_files(data: Path) -> dict[str, Path]:
    """Name in the archive: file. data/ is DATA itself, beside/ are the folders next to it."""
    out = {}
    for path in sorted(data.rglob("*")):
        if not NOT_SAVED & set(path.relative_to(data).parts[:-1]):
            out[f"data/{path.relative_to(data).as_posix()}"] = path
    for pattern in BESIDE:
        for path in sorted(data.parent.glob(pattern)):
            out[f"beside/{path.relative_to(data.parent).as_posix()}"] = path
    return {name: path for name, path in out.items() if path.is_file() and not path.is_symlink()
            and not path.name.endswith(NOT_SAVED_ENDINGS)}


def versions(shared: Path) -> list[dict]:
    """Complete saved versions, newest first. A version without its description is not complete."""
    out = []
    for path in shared.glob("state-*.json") if shared.exists() else []:
        body = read_json(path)
        if NAME.fullmatch(path.name) and isinstance(body, dict) and (
                shared / str(body.get("archive"))).is_file():
            out.append(body)
    return sorted(out, key=lambda b: b["version"], reverse=True)


def pack(data: Path, shared: Path, *, force: bool = False) -> dict:
    """Write one compressed archive of the state and its description to the shared folder."""
    with lock(data):
        db, mark = data / DB, data / "state" / "saved.json"
        count = documents(db)
        if not count:
            raise Stop("There is no database with documents. Nothing was saved.")
        found = versions(shared)
        based = (read_json(mark) or {}).get("version")
        if found and not force:
            newest = found[0]
            if newest["version"] != based:
                raise Stop(f"The newest saved state is {newest['version']}, but this one started "
                           f"from {based}. Another machine may have saved in between. "
                           "Use --force only if this state is the right one.")
            if count < newest["documents"]:
                raise Stop(f"This database has {count} documents, the saved one has "
                           f"{newest['documents']}. Documents are never deleted, so this is wrong.")
        shared.mkdir(parents=True, exist_ok=True)
        now = utcnow()
        while (name := now.strftime("%Y%m%dT%H%M%SZ")) <= (found[0]["version"] if found else ""):
            now += timedelta(seconds=1)
        save(mark, {"version": name, "at": stamp(now)})
        archive = f"state-{name}.tar.gz"
        try:
            with tempfile.TemporaryDirectory(prefix="pack-") as folder:
                local, size = Path(folder) / archive, 0
                with gzip.open(local, "wb", compresslevel=6) as zipped, tarfile.open(
                        fileobj=zipped, mode="w") as tar:
                    files = saved_files(data)
                    for inside, path in files.items():
                        if is_sqlite(path):
                            copy = Path(folder) / "db" / inside
                            snapshot(path, copy)
                            shutil.copystat(path, copy)
                            path = copy
                        size += path.stat().st_size
                        tar.add(path, arcname=inside, recursive=False)
                mark_sum = file_hash(local)
                copy_file(local, shared / archive)
                if file_hash(shared / archive) != mark_sum:
                    (shared / archive).unlink()
                    raise Stop("The copy in the shared folder differs from the original.")
                about = {"version": name, "archive": archive, "sha256": mark_sum,
                         "saved_at": stamp(now), "based_on": based, "documents": count,
                         "files": len(files), "bytes": size,
                         "archive_bytes": local.stat().st_size,
                         "model_version": health.engine_version()["model_version"]}
                save(shared / f"state-{name}.json", about)  # last: makes the version complete
        except BaseException:
            save(mark, {"version": based, "at": None})
            raise
        for old in versions(shared)[KEEP_VERSIONS:]:
            (shared / f"state-{old['version']}.json").unlink()
            (shared / old["archive"]).unlink()
        return about


def unpack(data: Path, shared: Path, *, force: bool = False) -> dict:
    """Bring the newest sound version into the data folder."""
    found = versions(shared)
    if not found:
        raise Stop(f"No saved state in {shared}. Save one first with the command pack.", 4)
    data.parent.mkdir(parents=True, exist_ok=True)
    has_state = (data / DB).exists()
    if has_state and not force:
        have = (read_json(data / "state" / "saved.json") or {}).get("version")
        if have == found[0]["version"]:
            return found[0] | {"already_here": True}
        raise Stop(f"{data} already holds a state ({have or 'never saved'}). "
                   "Use --force to put it aside and load the saved one.")
    with lock(data):
        for about in found:
            archive = shared / about["archive"]
            if file_hash(archive) != about["sha256"]:
                print(f"warning: {archive.name} is damaged, trying the one before it",
                      file=sys.stderr)
                continue
            fresh = Path(tempfile.mkdtemp(prefix=f".{data.name}-new-", dir=data.parent))
            try:
                with tarfile.open(archive, "r:gz") as tar:
                    tar.extractall(fresh, filter="data")
                if documents(fresh / "data" / DB) != about["documents"]:
                    print(f"warning: {archive.name} does not hold what it says", file=sys.stderr)
                    continue
                aside = None
                if any(p.name != "pipeline.lock" for p in data.iterdir()):
                    aside = data.with_name(f"{data.name}.before-{time.time_ns()}")
                    data.rename(aside)
                else:
                    shutil.rmtree(data)
                for path in sorted((fresh / "beside").rglob("*")):
                    target = data.parent / path.relative_to(fresh / "beside")
                    if not path.is_file():
                        continue
                    if target.exists():
                        if file_hash(target) == file_hash(path):
                            continue
                        target.rename(f"{target}.before-{time.time_ns()}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    path.rename(target)
                (fresh / "data").rename(data)
                return about | {"put_aside": str(aside) if aside else None}
            finally:
                shutil.rmtree(fresh, ignore_errors=True)
    raise Stop("Every saved version is damaged. Nothing was changed.")


# ---------------------------------------------------------------- files for the page

MOST_FILES, MOST_FILE_BYTES, MOST_BYTES = 256, 32 * 2**20, 64 * 2**20


def site(data: Path, out: Path) -> dict:
    """Copy DATA/site/**.json to OUT/data and write OUT/index.json with size, hash and time."""
    source = data / "site"
    found = sorted(p for p in source.rglob("*.json") if p.is_file() and not p.is_symlink())
    if not found:
        raise Stop(f"There is no file in {source}.")
    before = read_json(out / "index.json")
    files, warnings = [], []
    for path in found:
        name = f"data/{path.relative_to(source).as_posix()}"
        body = read_json(path)
        if body is None:
            warnings.append(f"{name} is not valid JSON and was left out.")
            continue
        copy_file(path, out / name)
        size = path.stat().st_size
        if size > MOST_FILE_BYTES:
            warnings.append(f"{name} has {size / 2**20:.0f} MB. The page host allows 32 MB a file.")
        files.append({"file": name, "bytes": size, "sha256": file_hash(out / name),
                      "generated_at": stamp(at) if (at := health.made_at(body)) else None})
    if len(files) >= MOST_FILES or sum(f["bytes"] for f in files) > MOST_BYTES:
        warnings.append("The page host allows 256 files and 64 MB in one upload.")
    index = {"schema_version": "v1", "generated_at": stamp(utcnow()),
             "model_version": health.engine_version()["model_version"],
             "total_bytes": sum(f["bytes"] for f in files), "warnings": warnings, "files": files}
    save(out / "index.json", index)
    kept = {f["file"] for f in files}
    old = before.get("files", []) if isinstance(before, dict) else []
    for entry in old:  # only files that this command wrote before
        path = out / str(entry.get("file"))
        if entry.get("file") not in kept and path.resolve().is_relative_to((out / "data").resolve()):
            path.unlink(missing_ok=True)
    return index


# ---------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("daily", "gather", "pack", "unpack", "site", "steps"):
        sub = commands.add_parser(name)
        if name != "steps":
            sub.add_argument("--data", type=Path, default=DATA)
        if name == "daily":
            sub.add_argument("--fresh", action="store_true", help="do not go on with an old run")
            sub.add_argument("--only", nargs="+", metavar="STEP")
            sub.add_argument("--stop-after", type=float, metavar="MINUTES",
                             help="start no new step after this time")
        if name in ("pack", "unpack"):
            sub.add_argument("--shared", type=Path, required=True)
            sub.add_argument("--force", action="store_true")
        if name == "site":
            sub.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    # A step runs in the repository folder, so a relative path would mean something else there.
    data = args.data.resolve() if "data" in args else DATA
    # A stop signal must also end the step that runs.
    signal.signal(signal.SIGTERM, SIGNALS.stop)
    try:
        if args.command == "daily":
            return daily(Context(data, data / DB), fresh=args.fresh, only=args.only,
                         stop_after=args.stop_after)
        if args.command == "gather":
            print(f"{len(gather(data))} events with a description")
            return 0
        if args.command == "steps":
            for step in STEPS:
                print(f"{step.name:18} {step.module:13} {step.minutes:3g} min  "
                      f"{'ready' if installed(step.module) else 'not installed'}")
        elif args.command == "pack":
            about = pack(data, args.shared.resolve(), force=args.force)
            print(f"Saved {about['version']}: {about['files']} files, "
                  f"{about['bytes'] / 1e6:.0f} MB as {about['archive_bytes'] / 1e6:.0f} MB, "
                  f"{about['documents']} documents.")
        elif args.command == "unpack":
            about = unpack(data, args.shared.resolve(), force=args.force)
            print(f"State {about['version']} "
                  + ("is already here." if about.get("already_here") else "loaded.")
                  + (f" The old folder is now {about['put_aside']}." if about.get("put_aside")
                     else ""))
        else:
            index = site(data, args.out.resolve())
            print(f"{len(index['files'])} files, {index['total_bytes'] / 1e6:.1f} MB in {args.out}")
            for line in index["warnings"]:
                print(f"warning: {line}")
    except Stop as stop:
        print(stop, file=sys.stderr)
        return stop.code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
