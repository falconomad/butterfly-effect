"""Extra static files for the public page, made from what the engine has already written.

It only repeats finished results in small files, so that the page can show links between companies, evidence,
planned measures and earlier scores. It calculates no effect and changes no score. Share prices are never read.

A news run has not all of the sources (see docs/hourly.md). A file whose source is missing is not written, and
scripts/publish_dashboard.sh then leaves the published one as it is. docs/design.md lists the files.
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from .events import SHOCKS
from .storylines import measures_of

QUOTE = 420         # characters of a quote on a company's page; the source has the rest
SHORT = 200         # and in the list of all evidence
OVER = ("Withdrawn", "Ended")
STATES = ("escalating", "new", "developing", "de-escalating", "dormant")   # a storyline takes the first that fits


def tight(body: object) -> str:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def state(status: str) -> str:
    """The state of a measure in one word. Only `active` counts in the scores."""
    if status in OVER:
        return "ended"
    if status == "In force":
        return "active"
    return "suspended" if status == "On hold" else "planned"


def cut(text: str | None, most: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …"


def web(url: str | None) -> str | None:
    return url if url and url.startswith(("https://", "http://")) else None


def explore(data: Path, cards: dict, names: dict) -> dict | None:
    """Every measure and every storyline in one list, also those that reach no company."""
    site = data / "site"
    impacts, events = read(site / "impacts.json"), read(site / "events.json")
    lines = read(site / "storylines.json")
    if impacts is None or events is None or lines is None:
        return None
    found = {e["event_id"]: e for e in events["events"]}
    pending: dict[str, list] = defaultdict(list)
    for card in cards["cards"]:
        for case in card["could_come_next"]:
            if case["kind"] == "measure":
                pending[case["event_id"]].append(
                    [card["ticker"], round(case["up"][1] - case["down"][1], 5), case["score_if"]])
    out: dict = {"window_days": events.get("window_days"),
                 "documents": events.get("coverage", {}).get("documents"),
                 "languages": events.get("coverage", {}).get("languages"),
                 "levels": events.get("evidence_levels", {}), "measures": [], "lines": [],
                 "table": {c["ticker"]: [c["change"], c["confidence"], c["score_low"], c["score_high"],
                                         c["positive"]["pct_sales"], c["negative"]["pct_sales"],
                                         c["positive"]["magnitude"], c["negative"]["magnitude"],
                                         c["drivers_total"]] for c in cards["cards"]}}
    for m in impacts["impacts"]:
        about = read(data / "shocks" / f"{m['impact_id']}.json") or read(SHOCKS / f"{m['impact_id']}.json") or {}
        ways = about.get("channels") or [{}]
        named = dict.fromkeys(c for w in ways for c in w.get("countries", []) if c.isalpha())
        out["measures"].append({
            "k": ways[0].get("type"), "at": list(named), "all": any("*" in w.get("countries", []) for w in ways),
            "id": m["impact_id"], "t": names.get(m["impact_id"], m["title"]), "full": m["title"],
            "status": m["status"], "state": state(m["status"]), "since": m["first"], "sum": m["summary"],
            "usd": m["totals"], "hit": pending.get(m["impact_id"], []) if state(m["status"]) != "active" else None})
    for line in lines["storylines"]:
        inside = [found[i] for i in line["events"] if i in found]
        if not inside:
            continue
        states = {e["status"] for e in inside}
        out["lines"].append({
            "id": line["storyline_id"], "t": line["title"], "kind": line["kind"], "at": line["countries"],
            "since": line["first_seen"][:10], "last": line["latest_development"],
            "pub": line["independent_sources"], "ids": line["events"],
            "cat": Counter(e["category"] for e in inside).most_common(1)[0][0],
            "state": next((s for s in STATES if s in states), "developing"),
            "lvl": min(e.get("evidence_level") or 3 for e in inside),
            "to": sorted(measures_of(inside))})
    return out


def news(site: Path) -> dict | None:
    """What is known about each news event: sources, what the reader took from it, how it is followed."""
    events = read(site / "events.json")
    if events is None:
        return None
    out = {}
    for e in events["events"]:
        reading = e.get("reading") or {}
        out[e["event_id"]] = {
            "t": e["title"], "cat": e["category"], "state": e["status"], "at": e["countries"],
            "who": (e.get("actors") or [])[:6], "org": (e.get("organisations") or [])[:6],
            "place": e.get("location"), "since": e["first_seen"], "last": e["latest_development"],
            "pub": e["independent_sources"], "docs": e.get("documents"),
            "langs": len(e.get("languages") or []),
            "kinds": e.get("publisher_kinds"), "dim": e.get("dimensions") or {},
            "lvl": e.get("evidence_level"),
            "to": e.get("impact_id"),
            "stage": {k: e["stage"].get(k) for k in ("stage", "headline", "votes", "of")} if e.get("stage") else None,
            "named": [{k: n.get(k) for k in ("ticker", "kind", "why", "amount_musd", "headline")}
                      for n in e.get("named") or []],
            "read": [{k: t.get(k) for k in ("country", "sign", "why", "headline", "sure", "text_confirms")}
                     for t in reading.get("touches", [])[:6]],
            "src": [[s["publisher"], s["title"], s["url"], (s.get("published_at") or "")[:16],
                     s.get("language"), 1 if s.get("official") else 0]
                    for s in e["sources"] if web(s["url"])][:8]}
    return out


def firms(site: Path, history: dict, parts: dict[str, int]) -> dict[int, dict] | None:
    """What a company sells, where, and whom it depends on, each link with its quote and source."""
    about, links = read(site / "companies.json"), read(site / "links.json")
    if about is None or links is None:
        return None
    own, named = defaultdict(list), defaultdict(list)
    for n in links["links"]:
        source = (n["sources"] or [{}])[0]
        row = [n["kind"], n["to"], n["link"], n["confidence"], n.get("share"), n.get("as_of"), cut(n.get("quote"), QUOTE),
               source.get("publisher"), source.get("title"), web(source.get("url")), n.get("status")]
        own[n["from"]].append(row)
        if n["to"] in parts:
            named[n["to"]].append([n["from"], *row])
    days, out = sorted(history), defaultdict(dict)
    for c in about["companies"]:
        if c["ticker"] not in parts:
            continue
        t, money = c["ticker"], c.get("accounts") or {}
        out[parts[t]][t] = {
            "sub": c.get("sub_industry"), "home": c.get("home"),
            "industries": [[i["name"], i["weight"]] for i in c.get("industries") or []],
            "segments": [[s["name"], s["share"], s.get("as_of")] for s in c.get("segments") or []],
            "us": c.get("us_share"), "us_range": c.get("us_share_range"), "us_as_of": c.get("us_share_as_of"),
            "us_basis": c.get("us_share_basis"),
            "sales": [[s["country"], s["share"], s.get("as_of")] for s in c.get("sales_in") or []],
            "assets": [[s["country"], s["share"], s.get("as_of")] for s in c.get("assets_in") or []],
            "revenue": money.get("revenue"), "revenue_as_of": money.get("as_of"),
            "missing": c.get("missing") or [], "known": c.get("known"), "links": own[t], "named_by": named[t],
            "history": [[d, history[d][t]] for d in days if history[d].get(t) is not None]}
    return out


def measures(data: Path) -> dict[str, dict]:
    """How a measure travels, from the event to the companies, with assumptions, checks and conditional cases."""
    site, out = data / "site", {}
    paths, cases = read(site / "channels.json"), read(site / "scenarios.json")
    if paths is None or cases is None:    # half of a page would be worse than the page of yesterday
        return out
    could = defaultdict(list)
    for s in cases["scenarios"]:
        if s["impact_id"]:
            could[s["impact_id"]] += [
                {"kind": c["kind"], "t": c["title"], "horizon": c["horizon"], "needs": c["needs"],
                 "for": c["evidence_for"], "against": c["invalidated_by"], "usd": c["totals"]} for c in s["cases"]]
    for e in paths["events"]:
        if e["scenario"]:
            continue
        key = e["event_id"]
        about = read(data / "shocks" / f"{key}.json") or read(SHOCKS / f"{key}.json") or {}
        out[key] = {
            "nodes": [[n["id"], n["kind"], n["name"], n["usd_m"]] for n in e["nodes"]],
            "edges": [[x["from"], x["to"], x["usd_m"], x["effect"], x["measure"], x["evidence_class"],
                       x.get("link")] for x in e["edges"]],
            "hidden": {k: [v["count"], v["usd_m"]] for k, v in e["not_shown"].items()},
            "checks": [{**{k: c[k] for k in ("mechanism", "claim", "finding", "check")},
                        "src": [[s["publisher"], s["title"], s["url"]] for s in c["sources"] if web(s["url"])]}
                       for c in e["conditions"]],
            "assumptions": about.get("assumptions", []), "as_of": about.get("as_of"),
            "src": [[urlsplit(s["url"]).netloc.removeprefix("www."), s["what it shows"], s["url"]]
                    for s in about.get("sources", []) if web(s["url"])], "cases": could.get(key, [])}
    return out


def evidence(site: Path) -> list | None:
    links = read(site / "links.json")
    if links is None:
        return None
    rows = []
    for n in links["links"]:
        s = (n["sources"] or [{}])[0]
        rows.append([n["from"], n["kind"], n["to"], n["link"], n["confidence"], cut(n["quote"], SHORT),
                     s.get("publisher"), s.get("title"), (s.get("published_at") or "")[:10], web(s.get("url")),
                     n.get("status")])
    return rows


def places(site: Path) -> dict | None:
    about = read(site / "relations.json")
    if about is None:
        return None
    out = {}
    for c in about["countries"]:
        trade, listed = c.get("us_trade") or {}, c.get("sanctions") or {}
        out[c["iso2"]] = {
            "name": c["name"], "year": trade.get("year"), "blocs": [b["id"] for b in c.get("blocs") or []],
            **{side: {"usd_m": trade[side]["usd_m"], "share": trade[side]["share_of_us_total"],
                      "top": [[g["good"], g["usd_m"], g["share_of_us_total_of_this_good"]]
                              for g in trade[side]["top"]]}
               for side in ("imports", "exports") if trade.get(side)},
            "listed": listed.get("ofac_names"), "listed_year": listed.get("ofac_net_12m"),
            "makes": [[r["resource"], r["share"], r["year"]] for r in sorted(
                (r for r in c.get("resources") or [] if r["share"]), key=lambda r: -r["share"])[:6]]}
    return out


def about(site: Path) -> dict | None:
    """Which sources were read, and when. Error texts stay out: they can hold addresses of the machine."""
    if health := read(site / "health.json"):
        held = {"at": health["generated_at"], "sources": [
            [s["name"], s["status"], s["last_success"], s["expected_every_hours"], s["seen"]]
            for s in health["sources"]], "documents": health["documents"]}
    else:
        held = read(site / "about_daily.json")    # in an hourly run: what the daily run left
    if not held:
        return None
    if now := read(site / "freshness.json"):
        newer = {s["name"]: [s["name"], s["status"], s["last_success"], s["expected_every_hours"], s["seen"]]
                 for s in now["sources"] if s["last_success"]}
        held |= {"at": max(held["at"], now["generated_at"]),
                 "sources": [newer.pop(s[0]) if s[0] in newer and newer[s[0]][2] >= (s[2] or "") else s
                             for s in held["sources"]] + list(newer.values()),
                 "steps": now["steps"], "reports": now["reports"]}
        # what only the daily run reads, such as prices, is not in freshness.json
        read_now = {s["name"] for s in now["sources"]}
        held["alarms"] = now["alarms"] + [
            f"{name}: failing, last success {(last or 'never')[:10]}"
            for name, status, last, *_ in held["sources"] if status == "failing" and name not in read_now]
    return held


def write(data: Path, out: Path, cards: dict, parts: dict[str, int], names: dict) -> list[str]:
    """Writes what it can and returns the names of the files."""
    site, done = data / "site", []

    def put(name: str, body: object) -> None:
        if body:
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            (out / name).write_text(tight(body), encoding="utf-8")
            done.append(name)

    for folder in ("firms", "measures"):
        shutil.rmtree(out / folder, ignore_errors=True)
    for name in ("explore", "news", "evidence", "places", "about"):
        (out / f"{name}.json").unlink(missing_ok=True)
    makers = {
        "explore.json": lambda: explore(data, cards, names), "news.json": lambda: news(site),
        "firms": lambda: firms(site, read(data / "score_history.json") or {}, parts),
        "measures": lambda: measures(data), "evidence.json": lambda: evidence(site),
        "places.json": lambda: places(site), "about.json": lambda: about(site)}
    for name, make in makers.items():
        try:
            body = make()
        except (KeyError, TypeError, ValueError) as e:    # the scores and the news must go out all the same
            print(f"warning: {name} of the page was left out: {type(e).__name__} {e}")
            continue
        if name.endswith(".json"):
            put(name, body)
        else:
            for part, one in (body or {}).items():
                put(f"{name}/{part}.json", one)
    return done
