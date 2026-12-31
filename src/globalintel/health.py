"""What works, what is late and what is missing. Writes DATA/site/health.json.

    python -m globalintel.health --data DIR [--db FILE]

It only reads: the database, the files in DATA/site, the run log and the study results.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import schema
from .sources.feeds import FEEDS

ROOT = Path(__file__).resolve().parents[2]
DATA = Path("/home/user/kgi-data/live")
DB = "engine.db"


@dataclass(frozen=True)
class Rhythm:
    """How often a source should answer, and how old its newest item may be."""

    label: str
    run_hours: float | None = 36  # None: loaded once, never late
    item_days: float | None = None  # None: the source has no steady flow of dated items
    source: str | None = None  # name in the document table, if it is not the job's name
    never_empty: bool = False  # an answer without any item means that something is wrong


# The Federal Register prints on working days. OFAC and the White House publish when they act.
SOURCES = {
    "fr_bis": Rhythm("Federal Register: BIS", 36, 6, "federal_register"),
    "fr_ofac": Rhythm("Federal Register: OFAC", 36, 6, "federal_register"),
    "fr_ustr": Rhythm("Federal Register: USTR", 36, 6, "federal_register"),
    "fr_president": Rhythm("Federal Register: President", 36, 6, "federal_register"),
    "white_house": Rhythm("White House", 36, 7, None, True),
    "screening_list": Rhythm("US Consolidated Screening List", 36, None, None, True),
    "ofac_sdn": Rhythm("OFAC sanctions list", 36, None, None, True),
    "ofac_consolidated": Rhythm("OFAC other lists", 36, None, None, True),
    "ofac_change": Rhythm("OFAC list changes", 36, 30),
    "ofac_change_text": Rhythm("OFAC change notices, archive", None),
}
# A feed that still answers but has had nothing new for long may have moved: that is "quiet".
SOURCES |= {f"feed_{f.name}": Rhythm(f.publisher, 36, f.quiet_days) for f in FEEDS}
DEFAULT = Rhythm("", 36)

# File in DATA/site: hours until it counts as stale. The API uses the same limits.
MAX_AGE_HOURS = {
    "events": 36, "series": 36, "relations": 36, "companies": 24 * 8, "links": 24 * 8,
    "channels": 36, "impacts": 36, "scenarios": 36, "hypotheses": 24 * 32, "reactions": 24 * 4,
    "forecasts": 36, "health": 36, "scorecards": 36,
}
# Where the list has another name than its file.
LIST_NAME = {"reactions": "events", "relations": "pairs", "forecasts": "statements",
             "channels": "events", "scorecards": "cards"}
FAILURE_DAYS = 14


def utcnow() -> datetime:
    return datetime.now(UTC)


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def moment(value: object) -> datetime | None:
    """A UTC time from an ISO string. None if it is not one."""
    if not isinstance(value, str) or not value:
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        return None
    return (found if found.tzinfo else found.replace(tzinfo=UTC)).astimezone(UTC)


def hours_since(then: datetime | None, now: datetime) -> float | None:
    return None if then is None else round((now - then).total_seconds() / 3600, 2)


def safe(text: object, most: int = 300) -> str:
    """An error message without query strings, tokens or local folders. health.json is public."""
    words = re.sub(r"(https?://[^\s?'\"]+)\?[^\s'\"]*", r"\1", str(text))
    words = re.sub(r"(https?://)[^/\s@]+@", r"\1", words)
    words = re.sub(r"(?i)\b(api[_-]?key|token|secret|password|authorization)\b(\s*[=:]\s*)"
                   r"(bearer\s+)?\S+", r"\1\2(hidden)", words)
    words = re.sub(r"(?<![\w:/])/(?:[\w.@+-]+/)+", "", words)
    return " ".join(words.split())[:most]


def engine_version(root: Path = ROOT) -> dict:
    """Package version, git commit and whether files differ from that commit."""
    try:
        package = version("kaibo-intel")
    except PackageNotFoundError:
        package = "0"

    def git(*args: str) -> str | None:
        try:
            done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                                  timeout=20, check=True)
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip()

    commit = git("rev-parse", "--short=12", "HEAD")
    changed = bool(git("status", "--porcelain", "--", "src", "data", "shocks")) if commit else None
    name = f"{package}+{commit or 'unknown'}{'.changed' if changed else ''}"
    return {"model_version": name, "package": package, "commit": commit,
            "changed_since_commit": changed, "python": sys.version.split()[0]}


def read_json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def made_at(body: object) -> datetime | None:
    """When a contract file says that it was made. Two modules call this built_at."""
    if not isinstance(body, dict):
        return None
    return moment(body.get("generated_at") or body.get("built_at"))


def records(body: object, name: str) -> list | dict | None:
    """The records of a contract file: a plain list, or the list under the file's own name."""
    if isinstance(body, dict):
        return body.get(LIST_NAME.get(name, name))
    return body if isinstance(body, list) else None


def read_only(db: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def source_rows(con: sqlite3.Connection, now: datetime) -> list[dict]:
    """One row per job: when it last worked and whether that is within its rhythm."""
    newest = {r["source"]: r["newest"] for r in con.execute(
        "SELECT source, max(nullif(published_at, '')) newest FROM document GROUP BY source")}
    runs: dict[str, list[sqlite3.Row]] = {}
    for row in con.execute("SELECT * FROM job_run ORDER BY started_at, id"):
        runs.setdefault(row["job"], []).append(row)
    out = []
    for job in [*SOURCES, *sorted(set(runs) - set(SOURCES))]:
        rule, seen = SOURCES.get(job, DEFAULT), runs.get(job, [])
        good = [r for r in seen if r["finished_at"] and not r["error"]]
        last, success = seen[-1] if seen else None, good[-1] if good else None
        worked = moment(success["finished_at"]) if success else None
        item = newest.get(rule.source or job)
        item_age = hours_since(moment(item), now)
        age = hours_since(worked, now)
        begun = moment(last["started_at"]) if last else None
        ended = moment(last["finished_at"]) if last else None
        if last is None:
            state, why = "never_run", "It has never run."
        elif last["error"]:
            state, why = "failing", "The last run failed."
        elif not last["finished_at"]:
            running = begun is not None and now - begun < timedelta(hours=1)
            state = "running" if running else "failing"
            why = "It is running." if running else "The last run did not finish."
        elif rule.run_hours is not None and age is not None and age > rule.run_hours:
            state, why = "stale", f"It last worked {age:.0f} hours ago."
        elif rule.never_empty and not last["seen"]:
            state, why = "failing", "The last run returned nothing. This source is never empty."
        elif rule.item_days and item_age is not None and item_age > rule.item_days * 24:
            state = "quiet"
            why = (f"It answers, but its newest item is {item_age / 24:.0f} days old. "
                   f"We expect one within {rule.item_days:g} days.")
        else:
            state, why = "ok", None
        out.append({
            "job": job, "name": rule.label or job, "status": state, "reason": why,
            "expected_every_hours": rule.run_hours, "last_run": last["started_at"] if last else None,
            "last_success": success["finished_at"] if success else None, "age_hours": age,
            "seen": last["seen"] if last else None, "added": last["added"] if last else None,
            "seconds": (ended - begun).total_seconds() if begun and ended else None,
            "error": safe(last["error"]) if last and last["error"] else None,
            "newest_item": item})
    return out


def status_files(data: Path) -> dict[str, dict]:
    """Sources of modules that keep their own status file, such as markets_status.json."""
    out = {}
    for path in sorted(data.glob("*_status.json")):
        body = read_json(path)
        found = body.get("sources") if isinstance(body, dict) else None
        for name, entry in found.items() if isinstance(found, dict) else []:
            if isinstance(entry, dict):
                out[f"{path.name.removesuffix('_status.json')}: {name}"] = entry
    return out


def status_rows(data: Path, now: datetime) -> list[dict]:
    out = []
    for name, entry in status_files(data).items():
        worked = moment(entry.get("last_success"))
        age = hours_since(worked, now)
        if entry.get("error"):
            state, why = "failing", "The last run failed."
        elif age is None:
            state, why = "never_run", "It has never worked."
        elif age > (DEFAULT.run_hours or 0):
            state, why = "stale", f"It last worked {age:.0f} hours ago."
        else:
            state, why = "ok", None
        added = entry.get("added")
        out.append({
            "job": name, "name": name.capitalize(), "status": state, "reason": why,
            "expected_every_hours": DEFAULT.run_hours,
            "last_run": entry.get("last_try") if moment(entry.get("last_try")) else None,
            "last_success": entry.get("last_success") if worked else None, "age_hours": age,
            "seen": None, "added": added if isinstance(added, int) else None, "seconds": None,
            "error": safe(entry["error"]) if entry.get("error") else None, "newest_item": None})
    return out


def failures(con: sqlite3.Connection, now: datetime) -> list[dict]:
    since = stamp(now - timedelta(days=FAILURE_DAYS))
    return [{"job": r["job"], "at": r["started_at"], "error": safe(r["error"])} for r in con.execute(
        "SELECT job, started_at, error FROM job_run WHERE error IS NOT NULL AND started_at >= ?"
        " ORDER BY started_at DESC LIMIT 50", (since,))]


def file_rows(site: Path, now: datetime) -> list[dict]:
    """Every contract file: age, number of records and whether it fits its schema."""
    out = []
    for name, limit in MAX_AGE_HOURS.items():
        if name == "health":
            continue
        path = site / f"{name}.json"
        row = {"file": path.name, "status": "missing", "bytes": None, "generated_at": None,
               "age_hours": None, "max_age_hours": limit, "records": None, "schema_errors": []}
        out.append(row)
        if not path.exists():
            continue
        body = read_json(path)
        row["bytes"] = path.stat().st_size
        if body is None:
            row["status"] = "unreadable"
            continue
        at = made_at(body) or datetime.fromtimestamp(path.stat().st_mtime, UTC)
        found = records(body, name)
        row |= {"generated_at": stamp(at), "age_hours": hours_since(at, now),
                "records": len(found) if isinstance(found, list | dict) else None,
                "schema_errors": schema.errors(body, name, most=5)}
        row["status"] = ("invalid" if row["schema_errors"]
                         else "stale" if row["age_hours"] > limit else "ok")
    return out


def run_log(path: Path, most: int = 400) -> list[dict]:
    """The newest lines of runs.jsonl. A broken last line, after a crash, is left out."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines()[-most:]:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            out.append(entry)
    return out


def step_rows(log: list[dict]) -> list[dict]:
    """The latest result of every pipeline step."""
    latest: dict[str, dict] = {}
    for e in log:
        if e.get("kind") == "step":
            good = latest.get(e["step"], {}).get("last_success")
            if e["status"] in ("ok", "partial"):
                good = e["finished_at"]
            latest[e["step"]] = {k: e.get(k) for k in
                                 ("step", "status", "finished_at", "seconds", "note")}
            latest[e["step"]]["last_success"] = good
    return list(latest.values())


def _flat(body: object, before: str = "", depth: int = 0) -> dict:
    """Single numbers and short words of a result file, with their place as the name."""
    out: dict = {}
    if isinstance(body, dict) and depth < 4:
        for key, value in body.items():
            name = f"{before}{key}"
            if key == "per_episode":  # a table, not a result
                continue
            if isinstance(value, dict):
                if len(value) <= 25:  # longer ones are tables, such as one number per episode
                    out |= _flat(value, f"{name}.", depth + 1)
            elif isinstance(value, bool | int | float) or (
                    isinstance(value, str) and len(value) <= 80):
                out[name] = round(value, 6) if isinstance(value, float) else value
    return out


def evaluations(root: Path = ROOT) -> list[dict]:
    """The numbers in the result files, as they stand there. Nothing is computed here."""
    out = []
    for path in sorted([*(root / "study").rglob("results*.json"),
                        *(root / "hypotheses" / "results").glob("*.json")]):
        body = read_json(path)
        rows = body if isinstance(body, list) else [body]
        numbers = [found for r in rows[:40] if (found := _flat(r))]
        out.append({"file": path.relative_to(root).as_posix(), "readable": body is not None,
                    "results": numbers})
    return out


def missing_data(inputs: Path, site: Path) -> list[dict]:
    """Known gaps, each with a count and a few examples."""
    out = []

    def gap(what: str, lacking: list[str], total: int) -> None:
        out.append({"what": what, "count": len(lacking), "of": total,
                    "examples": sorted(lacking)[:10]})

    def table(path: Path) -> list[dict]:
        if not path.exists():
            return []
        with path.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    accounts = table(inputs / "impact" / "accounts.csv")
    members = [r.get("Symbol", "") for r in table(inputs / "impact" / "members.csv")]
    known = {r["ticker"]: r for r in accounts}
    tickers = members or list(known)
    if tickers:
        for field, words in (("revenue", "Companies without revenue in our data"),
                             ("cost_of_sales", "Companies without cost of sales in our data"),
                             ("operating_income", "Companies without operating income in our data")):
            gap(words, [t for t in tickers if not known.get(t, {}).get(field)], len(tickers))
        mapped = {r["ticker"] for r in table(ROOT / "data" / "mapping.csv")}
        gap("Companies without an industry", [t for t in tickers if t not in mapped], len(tickers))
        for name, key, words in (("companies", "ticker", "Companies without a profile"),
                                 ("links", "from", "Companies without any link")):
            found = records(read_json(site / f"{name}.json"), name)
            if isinstance(found, list):
                have = {str(r.get(key)) for r in found if isinstance(r, dict)}
                gap(words, [t for t in tickers if t not in have], len(tickers))
    events = records(read_json(site / "events.json"), "events")
    if isinstance(events, list):
        ids = [(str(e.get("event_id")), e) for e in events if isinstance(e, dict)]
        gap("Events without a source", [i for i, e in ids if not e.get("sources")], len(ids))
        gap("Events with a single source",
            [i for i, e in ids if e.get("verification") == "single_source"], len(ids))
        gap("Events without company numbers", [i for i, e in ids if not e.get("impact_id")], len(ids))
    return out


def build(data: Path, db: Path | None = None, now: datetime | None = None,
          root: Path = ROOT) -> dict:
    now = now or utcnow()
    db, site = db or data / DB, data / "site"
    problems: list[str] = []
    sources: list[dict] = []
    recent: list[dict] = []
    counts: dict[str, int] = {}
    try:
        con = read_only(db)
        try:
            sources, recent = source_rows(con, now), failures(con, now)
            counts = {r[0]: r[1] for r in con.execute(
                "SELECT source, count(*) FROM document GROUP BY source ORDER BY source")}
        finally:
            con.close()
    except sqlite3.Error as exc:
        problems.append(f"The database cannot be read ({safe(exc)}).")
    news = list(sources)
    sources += status_rows(data, now)
    files = file_rows(site, now)
    log = run_log(data / "runs.jsonl")
    steps = step_rows(log)
    problems += [f"{s['name']}: {s['reason']}" for s in sources
                 if s["status"] not in ("ok", "running")]
    words = {"missing": "is missing", "unreadable": "cannot be read",
             "invalid": "does not fit its schema", "stale": "is too old"}
    problems += [f"{f['file']} {words[f['status']]}." for f in files if f["status"] != "ok"]
    problems += [f"Step {s['step']}: {s['status']}." for s in steps
                 if s["status"] in ("failed", "timed out", "not installed", "blocked")]
    # The newest success of a news source says how current our events can be.
    worked = [s["last_success"] for s in news
              if s["last_success"] and SOURCES.get(s["job"], DEFAULT).run_hours is not None]
    fresh = [s for s in news if s["status"] in ("ok", "quiet", "running")]
    state = "failed" if not fresh else "degraded" if problems else "ok"
    return {
        "schema_version": "v1", "generated_at": stamp(now), **engine_version(root),
        "status": state, "problems": problems,
        "collected_at": max(worked, key=lambda t: moment(t) or now) if worked else None,
        "sources": sources, "failures": recent, "files": files, "steps": steps,
        "runs": [{k: e.get(k) for k in ("run_id", "started_at", "finished_at", "seconds", "status",
                                        "counts")} for e in log if e.get("kind") == "run"][-14:],
        "documents": counts, "evaluation": evaluations(root),
        "missing": missing_data(data.parent, site)}


def save(path: Path, body: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(body, ensure_ascii=False, indent=1, allow_nan=False),
                    encoding="utf-8")
    part.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--db", type=Path, help="default: DATA/engine.db")
    args = parser.parse_args()
    body = build(args.data, args.db)
    save(args.data / "site" / "health.json", body)
    print(f"health: {body['status']}, {len(body['problems'])} problems")
    for line in body["problems"]:
        print(f"  {line}")


if __name__ == "__main__":
    main()
