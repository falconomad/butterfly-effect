"""What we said, when, and how it turned out. Method: docs/validation.md.

    python -m globalintel.ledger freeze      # writes down today's numbers of every live event
    python -m globalintel.ledger due         # what can be checked now, with SEC accounts
    python -m globalintel.ledger outcome ... # enters a cost that a company stated
    python -m globalintel.ledger score       # compares, once per outcome, and writes the page file
    python -m globalintel.ledger verify      # checks that no entry was changed

DATA/ledger.jsonl only grows. Every line holds the hash of the line before it, so a later change
to an old line, or a removed line, breaks the chain. Someone who rewrites the whole file can rebuild
the chain: publish the last hash somewhere else to rule that out.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import subprocess
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from globalintel.http import Client

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/user/kgi-data")
DATA = Path(os.environ.get("DATA", BASE / "live"))
START = "0" * 64
LEVELS = ("low", "central", "high")
LIVE = ("in force", "signed, not in force yet", "becomes law without signature",
        "passed, not signed", "proposed", "suspended")
INPUTS = ("mapping.csv", "us_sales.csv", "import_shares.csv", "country_sales.csv",
          "accounts_added.csv")
FRAMES = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"
REVENUE = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
           "RevenueFromContractWithCustomerIncludingAssessedTax")
EMPTY = "Nothing has come due yet."


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def file_hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def stamp(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False)


class Ledger:
    """An append-only file of hash-linked entries."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self.path.open() as f:
            return [json.loads(line) for line in f]

    @staticmethod
    def seal(entry: dict) -> str:
        return hashlib.sha256(canonical({k: v for k, v in entry.items() if k != "hash"}).encode()
                              ).hexdigest()

    def verify(self) -> list[dict]:
        """All entries, or ValueError naming the first line that does not fit the chain."""
        before, out = START, self.entries()
        for n, e in enumerate(out):
            if e["seq"] != n or e["prev"] != before or e["hash"] != self.seal(e):
                raise ValueError(f"ledger line {n + 1} was changed, moved or removed")
            before = e["hash"]
        return out

    def append(self, kind: str, body: dict, at: str | None = None) -> dict:
        """Adds one entry. Refuses to add to a broken chain."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            old = self.verify()
            entry = {"seq": len(old), "at": at or now(), "kind": kind, "body": body,
                     "prev": old[-1]["hash"] if old else START}
            entry["hash"] = self.seal(entry)
            f.write(canonical(entry) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return entry

    def plans(self) -> set[str]:
        return {e["body"]["sha256"] for e in self.verify() if e["kind"] == "plan"}


# ------------------------------------------------------------------ freeze


def engine(root: Path = ROOT) -> dict:
    """Which program made the numbers. `changed` lists engine files that differ from the commit."""
    def git(*args: str) -> str:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                              check=False)
        return done.stdout.strip() if done.returncode == 0 else ""

    watched = ["src/globalintel/impact.py", "data", "shocks"]
    return {"commit": git("rev-parse", "HEAD") or None,
            "changed": [x[3:] for x in git("status", "--porcelain", "--", *watched).splitlines()],
            "impact_py_sha256": file_hash(root / "src/globalintel/impact.py"),
            "impact_py_changed_at": stamp(root / "src/globalintel/impact.py")}


def event_type(shock: dict) -> str:
    kinds = {c["type"] for c in shock["channels"]}
    if kinds == {"import_duty"} and "freight" in shock["id"]:
        return "freight"  # freight is written as a duty rate in that file
    return "+".join(sorted(kinds))


def rounded(value: float) -> float | None:
    return float(f"{value:.6g}") if math.isfinite(value) else None


def statement(row: dict) -> dict | None:
    """The numbers for one stock: cost (positive is a loss) and sales at risk, low to high."""
    out = {}
    for name, column, sign in (("cost_usd", "profit_effect_{}_usd", -1),
                               ("cost_pct_revenue", "profit_effect_{}_pct_revenue", -1),
                               ("sales_at_risk_usd", "sales_at_risk_{}_usd", 1),
                               ("sales_at_risk_pct_revenue", "sales_at_risk_{}_pct_revenue", 1)):
        values = [rounded(sign * float(row[column.format(n)])) for n in LEVELS]
        if any(values):
            out[name] = values
    return out | {"evidence": row["evidence"]} if out else None


def freeze(ledger: Ledger, results: Path, shocks: Path, inputs: dict[str, str | None],
           program: dict, at: str | None = None) -> list[dict]:
    """One entry per live event whose numbers are new. The same numbers are not written twice."""
    last = {e["body"]["event_id"]: e["body"]["numbers_sha256"]
            for e in ledger.verify() if e["kind"] == "freeze"}
    made = []
    for path in sorted(shocks.glob("*.json")):
        shock = json.loads(path.read_text())
        source = results / f"{shock['id']}.csv"
        if shock["status"] not in LIVE or not source.exists():
            continue
        frame = pd.read_csv(source, keep_default_na=False, na_values=[""])
        stocks = {r["ticker"]: s for r in frame.to_dict("records") if (s := statement(r))}
        body = {"event_id": shock["id"], "title": shock["title"], "status": shock["status"],
                "event_type": event_type(shock), "first_public": shock["first_public"],
                "stocks": stocks, "stocks_checked": len(frame)}
        body["numbers_sha256"] = hashlib.sha256(canonical(body).encode()).hexdigest()
        if last.get(shock["id"]) == body["numbers_sha256"]:
            continue
        body |= {"shock_sha256": file_hash(path), "results_sha256": file_hash(source),
                 "results_made_at": stamp(source),
                 "inputs": inputs, "engine": program}
        made.append(ledger.append("freeze", body, at))
    return made


# ------------------------------------------------------------------ outcomes


def add_outcome(ledger: Ledger, row: dict) -> dict | None:
    """A cost that a company stated. The same statement is entered once; corrections are added."""
    need = ("ticker", "events", "amount_low_usd", "amount_high_usd", "period", "public_at", "basis",
            "url", "publisher")
    if missing := [k for k in need if row.get(k) in (None, "", [])]:
        raise ValueError(f"missing {missing}")
    if not row["url"].startswith("https://"):
        raise ValueError("url must start with https://")
    if not 0 <= row["amount_low_usd"] <= row["amount_high_usd"]:
        raise ValueError("amounts must be positive, low first")
    if row["public_at"][:10] > now()[:10]:
        raise ValueError("public_at is in the future")
    old = ledger.verify()
    known = {e["body"]["event_id"] for e in old if e["kind"] == "freeze"}
    if unknown := set(row["events"]) - known:
        raise ValueError(f"never frozen: {sorted(unknown)}")
    body = row | {"measure": "reported_cost"}
    if any(e["kind"] == "outcome" and e["body"] == body for e in old):
        return None
    return ledger.append("outcome", body)


def compare(low: float, central: float, high: float, seen_low: float, seen_high: float) -> dict:
    """Error of the central figure and whether the outcome touches our range."""
    seen = (seen_low + seen_high) / 2
    return {"said": [low, central, high], "outcome": [seen_low, seen_high],
            "error_usd": central - seen, "ratio": central / seen if seen else None,
            "inside_range": bool(seen_high >= low and seen_low <= high),
            "side": "inside" if seen_high >= low and seen_low <= high
            else "above our range" if seen_low > high else "below our range"}


def before(entries: list[dict], event: str, day: str) -> dict | None:
    """The newest frozen numbers from before the day the outcome became public."""
    found = [e for e in entries if e["kind"] == "freeze" and e["body"]["event_id"] == event
             and e["at"][:10] < day[:10]]
    return found[-1] if found else None


def score(ledger: Ledger) -> list[dict]:
    """Scores each outcome once. Several events in one outcome are added up."""
    entries = ledger.verify()
    done = {e["body"]["outcome_seq"] for e in entries if e["kind"] == "score"}
    made = []
    for e in entries:
        if e["kind"] != "outcome" or e["seq"] in done:
            continue
        o = e["body"]
        held = {event: before(entries, event, o["public_at"]) for event in o["events"]}
        body = {"outcome_seq": e["seq"], "ticker": o["ticker"], "events": o["events"],
                "measure": o["measure"], "basis": o["basis"], "period": o["period"],
                "public_at": o["public_at"]}
        if not all(held.values()):
            body |= {"forecast": False,
                     "reason": "The outcome was public before we wrote our numbers down."}
        else:
            said = [f["body"]["stocks"].get(o["ticker"], {}).get("cost_usd", [0.0] * 3)
                    for f in held.values()]
            if any(v is None for row in said for v in row):
                body |= {"forecast": False, "reason": "We had no dollar figure for this company."}
            else:
                totals = [sum(col) for col in zip(*said, strict=True)]
                totals = [min(totals), totals[1], max(totals)]
                body |= {"forecast": True, "freeze_seqs": [f["seq"] for f in held.values()],
                         "said_at": max(f["at"] for f in held.values()),
                         "event_type": "+".join(sorted({f["body"]["event_type"]
                                                        for f in held.values()}))}
                body |= compare(*totals, o["amount_low_usd"], o["amount_high_usd"])
        made.append(ledger.append("score", body))
    return made


# ------------------------------------------------------------------ what can be checked


def periods(first: str, today: str) -> list[str]:
    """SEC names of quarters and years that ended after our first freeze and at least 30 days ago."""
    start, stop, out = date.fromisoformat(first[:10]), date.fromisoformat(today[:10]), []
    for year in range(start.year, stop.year + 1):
        for q in range(1, 5):
            end = date(year + q // 4, q * 3 % 12 + 1, 1) - timedelta(days=1)
            if start < end <= stop - timedelta(days=30):
                out.append(f"CY{year}Q{q}")
                if q == 4:
                    out.append(f"CY{year}")
    return out


def year_before(period: str) -> str:
    return f"CY{int(period[2:6]) - 1}{period[6:]}"


def frame(client: Client, tag: str, period: str) -> dict[int, dict]:
    """One SEC frame: each company's value of a tag for a period. Empty while nobody has filed."""
    import httpx

    try:
        rows = client.get(FRAMES.format(tag=tag, period=period)).json()["data"]
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            return {}
        raise
    return {r["cik"]: r for r in rows}


def margin_changes(client: Client, period: str, ciks: dict[int, str]) -> list[dict]:
    """Gross margin against the same period a year before, for companies that tag gross profit."""
    margin = defaultdict(dict)
    for p in (period, year_before(period)):
        gross = frame(client, "GrossProfit", p)
        sales: dict[int, float] = {}
        for tag in REVENUE:
            for cik, r in frame(client, tag, p).items():
                sales[cik] = max(sales.get(cik, 0.0), r["val"])
        for cik, r in gross.items():
            if cik in ciks and sales.get(cik, 0) > 0 and r["val"] <= sales[cik]:
                margin[cik][p] = (100 * r["val"] / sales[cik], r["end"], r["accn"])
    return [{"ticker": ciks[cik], "period": period, "period_end": m[period][1],
             "change_points": m[period][0] - m[year_before(period)][0], "accession": m[period][2]}
            for cik, m in margin.items() if len(m) == 2]


def due(ledger: Ledger, today: str, client: Client | None, members: Path, reported: Path) -> dict:
    """Statements that can be checked now. Company costs need a person; accounts are fetched."""
    entries = ledger.verify()
    frozen = [e for e in entries if e["kind"] == "freeze"]
    out = {"checked_at": now(), "reported_costs": [], "accounts": [], "waiting_for": None,
           "costs_not_scored": sum(e["kind"] == "outcome" for e in entries)
           - sum(e["kind"] == "score" for e in entries)}
    if not frozen:
        return out | {"message": "Nothing has been frozen yet."}
    first = frozen[0]["at"]
    entered = {(e["body"]["ticker"], e["body"]["url"]) for e in entries if e["kind"] == "outcome"}
    if reported.exists():
        for r in pd.read_csv(reported, dtype=str, keep_default_na=False).to_dict("records"):
            if r["said_on"] > first[:10] and (r["ticker"], r["url"]) not in entered:
                out["reported_costs"].append({k: r[k] for k in ("ticker", "event", "said_on",
                                                                "period", "url")})
    ready = periods(first, today)
    if not ready:
        out["waiting_for"] = ("The first full quarter that ends after our first entry. "
                              "Companies file about 30 to 60 days after it ends.")
    if client and ready:
        table = pd.read_csv(members, keep_default_na=False)
        ciks = dict(zip(table["CIK"].astype(int), table["Symbol"], strict=True))
        have = {(e["body"]["ticker"], e["body"]["period"]) for e in entries
                if e["kind"] == "accounts"}
        for period in ready:
            for r in margin_changes(client, period, ciks):
                if (r["ticker"], period) not in have:
                    out["accounts"].append(r)
    return out


def store_accounts(ledger: Ledger, rows: list[dict]) -> int:
    """Keeps the published margin change next to the sum of costs we had written down before."""
    entries = ledger.verify()
    for r in rows:
        said: list[list[float]] = []
        for event in sorted({e["body"]["event_id"] for e in entries if e["kind"] == "freeze"}):
            f = before(entries, event, r["period_end"])
            if f and f["body"]["status"] == "in force":
                said.append(f["body"]["stocks"].get(r["ticker"], {})
                            .get("cost_pct_revenue", [0.0] * 3))
        if said:
            ledger.append("accounts", r | {"cost_pct_revenue": [
                sum(v or 0.0 for v in col) for col in zip(*said, strict=True)]})
    return len(rows)


# ------------------------------------------------------------------ the page file


def calibration(scores: list[dict]) -> dict:
    n = len(scores)
    ratios = pd.Series([s["ratio"] for s in scores if s["ratio"] is not None], dtype=float)
    sides = [s["side"] for s in scores]
    return {"checked": n, "inside_range": sides.count("inside"),
            "above_our_range": sides.count("above our range"),
            "below_our_range": sides.count("below our range"),
            "share_inside": sides.count("inside") / n if n else None,
            "median_ratio": float(ratios.median()) if len(ratios) else None,
            "enough_to_judge": n >= 20}


def rank_link(rows: list[dict]) -> float | None:
    """Rank link between the cost we wrote down and the margin change. We expect it below zero."""
    if len(rows) < 30:
        return None
    x = pd.Series([r["cost_pct_revenue"][1] for r in rows]).rank()
    y = pd.Series([r["change_points"] for r in rows]).rank()
    value = x.corr(y)
    return float(value) if math.isfinite(value) else None


def site(ledger: Ledger, last_due: dict | None = None) -> dict:
    entries = ledger.verify()
    scored = [e["body"] | {"seq": e["seq"]} for e in entries if e["kind"] == "score"]
    forecasts = [s for s in scored if s["forecast"]]
    outcomes = {e["seq"]: e["body"] for e in entries if e["kind"] == "outcome"}
    events: dict[str, dict] = {}
    for e in entries:
        if e["kind"] != "freeze":
            continue
        b = e["body"]
        costs = [s["cost_usd"][1] for s in b["stocks"].values()
                 if s.get("cost_usd") and s["cost_usd"][1] is not None]
        item = events.setdefault(b["event_id"], {"event_id": b["event_id"], "versions": []})
        item |= {k: b[k] for k in ("title", "status", "event_type", "first_public")}
        item["versions"].append({
            "seq": e["seq"], "said_at": e["at"], "stocks_with_a_number": len(b["stocks"]),
            "stocks_checked": b["stocks_checked"], "net_cost_central_usd": sum(costs),
            "engine_commit": b["engine"]["commit"], "engine_changed": b["engine"]["changed"],
            "shock_sha256": b["shock_sha256"], "hash": e["hash"]})
        item["outcomes"] = sum(b["event_id"] in s["events"] for s in forecasts)
    by_type = defaultdict(list)
    for s in forecasts:
        by_type[s["event_type"]].append(s)
    rows = [s | {"source": {"url": outcomes[s["outcome_seq"]]["url"],
                            "publisher": outcomes[s["outcome_seq"]]["publisher"],
                            "quote": outcomes[s["outcome_seq"]].get("quote")}} for s in scored]
    accounts = defaultdict(list)
    for e in entries:
        if e["kind"] == "accounts":
            accounts[e["body"]["period"]].append(e["body"])
    return {
        "generated_at": now(),
        "message": None if forecasts or accounts else EMPTY,
        "ledger": {"entries": len(entries), "chain_ok": True,
                   "last_hash": entries[-1]["hash"] if entries else None,
                   "first_entry_at": entries[0]["at"] if entries else None},
        "statements": sorted(events.values(), key=lambda i: i["event_id"]),
        "outcomes": rows,
        "calibration": calibration(forecasts),
        "by_event_type": {k: calibration(v) for k, v in sorted(by_type.items())},
        "margins": [{"period": p, "companies": len(v), "rank_link": rank_link(v)}
                    for p, v in sorted(accounts.items())],
        "due": last_due,
        "reading": ("Our figures are gross: before a company raises prices or changes suppliers. "
                    "Our low and high are assumptions, not a tested error margin."),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["freeze", "due", "outcome", "score", "verify"])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--results", type=Path, default=BASE / "impact/results")
    parser.add_argument("--shocks", type=Path, default=ROOT / "shocks")
    parser.add_argument("--members", type=Path, default=BASE / "impact/members.csv")
    parser.add_argument("--offline", action="store_true", help="due: do not ask the SEC")
    one = parser.add_argument_group("outcome")
    one.add_argument("--ticker")
    one.add_argument("--events", help="event ids, separated by commas; their costs are added")
    one.add_argument("--low", type=float, help="dollars")
    one.add_argument("--high", type=float, help="dollars; the same as --low when left out")
    one.add_argument("--period", help="for example FY2027")
    one.add_argument("--public-at", help="day on which the company said it, YYYY-MM-DD")
    one.add_argument("--basis", choices=["gross before mitigation", "net after mitigation",
                                         "unclear"])
    for name in ("url", "publisher", "quote"):
        one.add_argument(f"--{name}")
    args = parser.parse_args()
    ledger = Ledger(args.data / "ledger.jsonl")
    note = args.data / "ledger_due.json"
    if args.command == "freeze":
        inputs = {n: file_hash(ROOT / "data" / n) for n in INPUTS}
        inputs |= {n: file_hash(BASE / "impact" / n)
                   for n in ("accounts.csv", "tables.npz", "trade.parquet")}
        inputs["exposures.parquet"] = file_hash(BASE / "exposures/exposures.parquet")
        made = freeze(ledger, args.results, args.shocks, inputs, engine())
        print(f"{len(made)} new entries:", ", ".join(e["body"]["event_id"] for e in made) or "none")
    elif args.command == "due":
        found = due(ledger, now(), None if args.offline else Client(spacing=0.3), args.members,
                    ROOT / "data/reported_costs.csv")
        print("accounts stored:", store_accounts(ledger, found["accounts"]))
        found["accounts"] = len(found["accounts"])
        note.write_text(json.dumps(found, indent=1))
        print(json.dumps(found, indent=1))
    elif args.command == "outcome":
        if args.low is None:
            parser.error("--low is needed")
        entry = add_outcome(ledger, {
            "ticker": args.ticker, "events": [x for x in (args.events or "").split(",") if x],
            "amount_low_usd": args.low,
            "amount_high_usd": args.low if args.high is None else args.high,
            "period": args.period, "public_at": args.public_at, "basis": args.basis,
            "url": args.url or "", "publisher": args.publisher, "quote": args.quote})
        print("entered" if entry else "already there")
    elif args.command == "score":
        print(len(score(ledger)), "outcomes scored")
    print(len(ledger.verify()), "entries, chain intact")
    if args.command != "verify":
        folder = args.data / "site"
        folder.mkdir(parents=True, exist_ok=True)
        body = site(ledger, json.loads(note.read_text()) if note.exists() else None)
        (folder / "forecasts.json").write_text(
            json.dumps(body, indent=1, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
