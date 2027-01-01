"""Builds the small dashboard: one page with a network of the events that reach a company.

    python -m globalintel.network_page --data DATA --out OUT

The network comes from DATA/site/scorecards.json, the same file that the API serves. The list of the
main stories comes from DATA/site/storylines.json. It also names what reaches no company, and says so.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from . import event_rules, page_files, scorecard
from .events import SHOCKS
from .health import DATA
from .storylines import measures_of

HERE = Path(__file__).parent / "network"
LABELS = Path("data/signals.json")    # made by study/signals/trial.py
OLD = 45    # days after which labels for the next month are no longer shown
PARTS = 24  # files with full cards, so that a phone loads one small file per company
LINES = 24  # storylines in the list of the news
TECH_LINES = 12     # and so many on technology at least, which loud wars would crowd out
RECENT, FRESH = timedelta(days=2), timedelta(days=3)    # last report, and first report, not older


def tight(body: object) -> str:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def small(driver: dict) -> dict:
    return {"id": driver["event_id"], "t": driver["title"], "k": driver["kind"],
            "up": driver["up"][1], "down": driver["down"][1],
            "r": [round(driver["up"][0] - driver["down"][2], 5), round(driver["up"][2] - driver["down"][0], 5)],
            "path": driver["path"][1:],
            "why": driver["why"], "basis": driver["basis"], "sure": driver["confidence"],
            "part": driver["counted"]}


def why_none(event: dict, words: list) -> str:
    """Why a world event reaches no company, in one sentence."""
    if event.get("impact_id"):
        return "It belongs to a measure that is not in force, so it does not count."
    if event["status"] in ("reversed", "resolved"):
        return "It is over or was taken back, so it does not count."
    if not scorecard.reading(event, words):
        return ("Our reader found no clear effect on business in its headlines. That does not mean that"
                " there is none.")
    return ("No company in our data reports enough business there. Wider effects, for"
            " example on oil prices or on markets, are not measured by this rule.")

OFFICIAL = re.compile(r"(?:\.gov|\.gov\.\w\w|\.mil|\.europa\.eu|\.gc\.ca)$")


def links(event: dict) -> list[list[str]]:
    """Up to four English sources: publisher, headline, address."""
    return [[s["publisher"], s["title"], s["url"]] for s in event["sources"]
            if s.get("language") == "en" and s["url"].startswith(("https://", "http://"))][:4]


def press(event: dict) -> dict:
    """How the press follows it, and how well it is proven. Apart from every score."""
    told = event.get("attention") or {}
    names = {"speed": "speed", "now": "publishers_last_day", "before": "publishers_day_before",
             "spread": "spread", "lands": "countries_of_publishers", "days": "days_with_reports",
             "of": "days_since_start", "gap": "longest_gap"}
    texts = sum(t.get("text_confirms", 0) for t in (event.get("reading") or {}).get("touches", []))
    return {"lvl": event.get("evidence_level"), "texts": texts,
            "press": {short: told.get(name) for short, name in names.items()} if told else None}


def describe(events: dict[str, dict], news: list[dict], data: Path, now: datetime) -> None:
    """Adds to each event what its page shows: a short name, a summary, dates and sources."""
    names = json.loads((HERE / "names.json").read_text(encoding="utf-8"))
    found, latest = {e["event_id"]: e for e in news}, {}
    for event in sorted(news, key=lambda e: (e["independent_sources"], e["event_id"])):
        if event.get("impact_id") and age(event, "latest_development", now) <= RECENT:
            latest[event["impact_id"]] = event
    for key, held in events.items():
        if key in found:
            event = found[key]
            held |= {"since": event["first_seen"][:10], "last": event["latest_development"], "pub": event["independent_sources"],
                     "src": links(event)} | press(event)
            continue
        paths = (data / "shocks" / f"{key}.json", SHOCKS / f"{key}.json")
        path = next((p for p in paths if p.exists()), None)
        about = json.loads(path.read_text(encoding="utf-8")) if path else {}
        held |= {"full": held["t"], "t": names.get(key, held["t"]), "sum": about.get("summary"),
                 "since": about.get("first_public"),
                 "src": [[urlsplit(s["url"]).netloc.removeprefix("www."), s["what it shows"], s["url"]]
                         for s in about.get("sources", [])[:4]]}
        if key in latest:
            held |= {"head": latest[key]["title"], "pub": latest[key]["independent_sources"],
                     "last": latest[key]["latest_development"]} | press(latest[key])
        if any(OFFICIAL.search(urlsplit(s["url"]).netloc) for s in about.get("sources", [])):
            held["lvl"] = 1    # the measure itself has official papers, whatever the news says


def age(event: dict, field: str, now: datetime) -> timedelta:
    when = datetime.fromisoformat(event[field])
    return now - (when if when.tzinfo else when.replace(tzinfo=now.tzinfo))


def on_technology(line: dict, found: dict[str, dict]) -> bool:
    """More than half of the events of the storyline are about technology, by category or by headline."""
    inside = [found[i] for i in line["events"] if i in found]
    said = sum(e["category"] == "technology" or event_rules.technology(e["title"]) for e in inside)
    return said > len(inside) / 2


def stories(lines: list[dict], news: list[dict], reached: dict[str, dict], now: datetime) -> list[dict]:
    """The main storylines, latest report first. Each holds all of its events, so that none is repeated."""
    words, found = scorecard.goods_words(), {e["event_id"]: e for e in news}
    rows = sorted((s for s in lines if age(s, "latest_development", now) <= RECENT),
                  key=lambda s: (-s["independent_sources"], s["storyline_id"]))
    tech = [s for s in rows if on_technology(s, found)]
    named = [s for s in tech if any(found[i]["title_from"] != "data" for i in s["events"] if i in found)]
    rows = rows[:LINES] + [s for s in named[:TECH_LINES] if s not in rows[:LINES]]
    rows.sort(key=lambda s: (age(s, "latest_development", now), s["storyline_id"]))
    out = []
    for line in rows:
        inside = [found[i] for i in line["events"] if i in found]
        if not inside:
            continue
        # News on a measure is counted there, with real figures. So the list leads to the measure.
        about = measures_of(inside)
        leads = {e["event_id"]: e["impact_id"] if e.get("impact_id") in about & reached.keys() else e["event_id"]
                 for e in inside}
        effect = sorted((i for i in dict.fromkeys(leads.values()) if i in reached),
                        key=lambda i: -reached[i]["n"])
        out.append({
            "id": line["storyline_id"], "t": line["title"], "kind": line["kind"],
            "last": line["latest_development"], "since": line["first_seen"][:10],
            "new": age(line, "first_seen", now) <= FRESH, "pub": line["independent_sources"],
            "tech": line in tech, "at": line["countries"], "ids": line["events"], "effect": effect,
            "n": len({ticker for i in effect for ticker, _ in reached[i]["hit"]}),
            "why": None if effect else why_none(inside[0], words),
            "dev": [{"at": d["at"], "t": d["title"], "by": d["publisher"], "url": d["url"],
                     "part": d["part"], "who": d["speaker"], "id": leads.get(d["event_id"]),
                     "pub": d["sources"]} for d in line["developments"]]} | press(inside[0]))
    return out


def sentiment(out: Path, home: Path) -> bool:
    """Copies the finished files of the sentiment module, which is apart from this page. Without them the page
    says that they are missing. An hourly run has none, and leaves those of the daily run as they are."""
    made = home / "out"
    if not (made / "overview.json").exists():
        return False
    shutil.rmtree(out / "sentiment", ignore_errors=True)
    shutil.copytree(made, out / "sentiment")
    return True


def labels(out: Path, now: datetime, path: Path | None = None) -> bool:
    """Copies the buy and sell labels. Only with the name of the person who stands for them and a word on
    what they hold: EU rules ask for both on a public page (docs/signals.md), and only for OLD days. Else the page shows none."""
    (out / "signals.json").unlink(missing_ok=True)
    path = path or LABELS
    book = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    by = book.get("by") or {}
    if not (by.get("name", "").strip() and by.get("holdings", "").strip()):
        return False
    if (now.date() - date.fromisoformat(book["day"])).days > OLD:
        return False
    shutil.copy(path, out / "signals.json")
    return True


def build(data: Path, out: Path) -> dict:
    cards = json.loads((data / "site" / "scorecards.json").read_text(encoding="utf-8"))
    about = json.loads((data / "site" / "relations.json").read_text(encoding="utf-8")
                       ) if (data / "site" / "relations.json").exists() else {}
    view = data / "site" / "market_view.json"  # words and ranks only. Never percents: see docs
    mood = json.loads(view.read_text(encoding="utf-8"))["companies"] if view.exists() else {}
    news = data / "site" / "events.json"
    news = json.loads(news.read_text(encoding="utf-8"))["events"] if news.exists() else []
    if out.exists():
        shutil.rmtree(out / "cards", ignore_errors=True)
    (out / "cards").mkdir(parents=True, exist_ok=True)
    lines = data / "site" / "storylines.json"
    lines = json.loads(lines.read_text(encoding="utf-8"))["storylines"] if lines.exists() else []
    rows, parts, events = [], defaultdict(dict), {}
    for n, card in enumerate(sorted(cards["cards"], key=lambda c: c["ticker"])):
        rows.append([card["ticker"], card["name"], card["sector"], card["score"], n % PARTS])
        drivers = [small(d) for d in card["drivers"]]
        most = max(drivers, key=lambda d: abs(d["up"] - d["down"]), default=None)
        rows[-1].append(most["id"] if most else None)
        parts[n % PARTS][card["ticker"]] = {
            k: card[k] for k in ("score", "score_low", "score_high", "score_without_news",
                                 "change", "better_than_pct", "positive", "negative",
                                 "part_from_figures", "confidence", "drivers_total")} | {
            "drivers": drivers, "next": [{k: c[k] for k in ("title", "status", "score_if", "why")}
                                         for c in card["could_come_next"]],
            "only": [{k: t[k] for k in ("title", "why", "sign", "stories")}
                     for t in card.get("direction_only", [])],
            "mood": mood.get(card["ticker"], {}).get("reaction")}
        for d in drivers:
            if d["up"] == d["down"]:
                continue    # a driver without an effect is on the card only
            kind = d["path"][0].partition(":")[2] if d["k"] == "measure" and d["path"] else "news"
            held = events.setdefault(d["id"], {"t": d["t"], "k": kind, "n": 0, "hit": []})
            held["n"] += 1
            held["hit"].append([card["ticker"], round(d["up"] - d["down"], 5)])
    now = datetime.fromisoformat(cards["generated_at"])
    describe(events, news, data, now)
    for n, part in parts.items():
        (out / "cards" / f"{n}.json").write_text(tight(part), encoding="utf-8")
    (out / "start.json").write_text(tight({
        "at": cards["generated_at"], "compared_with": cards["compared_with"],
        "coverage": cards["coverage"], "labels": labels(out, now), "companies": rows, "events": events,
        "stories": stories(lines, news, events, now),
        "countries": {c["iso2"]: c["name"] for c in about.get("countries", [])}}),
        encoding="utf-8")
    names = json.loads((HERE / "names.json").read_text(encoding="utf-8"))
    page_files.write(data, out, cards, {row[0]: row[4] for row in rows}, names)
    for file in (*sorted(HERE.glob("*.html")), *sorted(HERE.glob("*.js")), *sorted(HERE.glob("*.css")),
                 *sorted((HERE / "icons").iterdir()), *sorted((HERE / "fonts").glob("*"))):
        shutil.copy(file, out / file.name)
    shutil.copytree(HERE / "pictures", out / "pictures", dirs_exist_ok=True)
    sentiment(out, data.parent / "sentiment")
    return {"companies": len(rows), "events": len(events),
            "bytes": sum(p.stat().st_size for p in out.rglob("*") if p.is_file())}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.data, args.out or args.data / "out" / "network")))


if __name__ == "__main__":
    main()
