"""Builds the app: copies app/ and cuts the site files into small ones, so that a phone loads little.

    python -m globalintel.app_build --data DATA --results RESULTS --out OUT

DATA is the live folder (it reads DATA/site), RESULTS holds one CSV per event with numbers per
stock, and OUT gets index.html, app.js, app.css, world.json and data/. Run it from the repository.

A site file that is missing or damaged does not stop the build. The app then says so in its place.
What each output file holds is described in docs/app.md. The page reads every string as text.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from globalintel import impact_page as ip

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
APP_FILES = ("index.html", "app.css", "app.js", "world.json")
SITE_FILES = ("events", "series", "relations", "companies", "links", "channels", "scenarios",
              "hypotheses", "reactions", "forecasts", "whatif", "health")
PACK_BYTES = 250_000
MOST_FILES, MOST_BYTES, FIRST_LOAD = 250, 20_000_000, 250_000
SAFE_ID = re.compile(r"[A-Za-z0-9-]+")
STRIP = ("brent", "henry_hub", "copper", "ust_10y", "eurusd", "ships_hormuz", "us_cpi",
         "us_unemployment")
SERIES_GROUPS = ("energy", "currency", "rates", "commodity", "shipping", "macro")


def log(text: str) -> None:
    print(f"warning: {text}", file=sys.stderr)


def tight(body: object) -> str:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def rounded(value: object, digits: int = 4) -> object:
    """Shorter numbers, at any depth. Whole numbers and texts stay as they are."""
    if isinstance(value, float):
        return ip.plain(value, digits)
    if isinstance(value, list):
        return [rounded(v, digits) for v in value]
    if isinstance(value, dict):
        return {k: rounded(v, digits) for k, v in value.items()}
    return value


def web(url: object) -> str:
    """The address if it is a plain web link, else nothing."""
    try:
        parts = urlsplit(str(url or ""))
        return str(url) if parts.scheme in ("http", "https") and parts.hostname else ""
    except ValueError:
        return ""


def source(item: dict) -> list:
    """[address, publisher, title, published, official 0 or 1, language]"""
    return [web(item.get("url")), item.get("publisher") or "", item.get("title") or "",
            item.get("published_at") or "", int(bool(item.get("official"))),
            item.get("language") or ""]


def sources(item: dict) -> list[list]:
    return [source(s) for s in item.get("sources") or [] if isinstance(s, dict)]


def with_sources(item: dict) -> dict:
    return item | {"sources": sources(item)}


def pick(item: dict, *names: str) -> dict:
    return {n: item[n] for n in names if item.get(n) not in (None, [], {}, "")}


class Out:
    """The output folder. Remembers what it wrote, so that old files can be removed."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.sizes = folder, {}
        self.waiting: dict[str, str] = {}  # small files, put together by pack()

    def write(self, name: str, body: object) -> None:
        text = body if isinstance(body, str) else tight(body)
        if name.count("/") > 1:
            self.waiting[name.removeprefix("data/").removesuffix(".json")] = text
            return
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        self.sizes[name] = ip.save(path, text + "\n")

    def buckets(self, name: str, items: dict[str, object], count: int) -> dict[str, int]:
        """Spread many small records over a few files. Returns which file holds which record."""
        parts: list[dict] = [{} for _ in range(min(count, max(1, len(items))))]
        where = {}
        for n, (key, body) in enumerate(items.items()):
            where[key] = n % len(parts)
            parts[where[key]][key] = body
        for n, part in enumerate(parts):
            self.write(f"data/{name}/{n}.json", part)
        return where

    def pack(self) -> None:
        """Join the small files into some 40 larger ones, so that an update of the page is quick."""
        packs, size = [{}], 0
        for name, text in self.waiting.items():
            if packs[-1] and size + len(text) > PACK_BYTES:
                packs.append({})
                size = 0
            packs[-1][name] = text
            size += len(text)
        for n, pack in enumerate(packs):
            self.write(f"data/pack-{n}.json",
                       "{" + ",\n".join(f"{json.dumps(k)}:{v}" for k, v in pack.items()) + "}")
        self.write("data/packs.json", {k: n for n, pack in enumerate(packs) for k in pack})

    def clean(self) -> None:
        for old in (self.folder / "data").rglob("*.json"):
            if old.relative_to(self.folder).as_posix() not in self.sizes:
                old.unlink()


def read_site(site: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    """Every site file that can be read, and what we know about each of them."""
    found, files = {}, {}
    for name in SITE_FILES:
        path, state, at = site / f"{name}.json", "ok", None
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(body, dict):
                raise TypeError("not an object")
            found[name] = body
            at = body.get("generated_at") or body.get("built_at")
        except FileNotFoundError:
            state = "missing"
        except (OSError, TypeError, ValueError) as error:
            state = "unreadable"
            log(f"{path.name}: {error}")
        files[name] = {"status": state, "at": at}
    return found, files


# ------------------------------------------------------------------ the parts


def impacts(results: Path, data: Path, out: Out, companies: dict[str, list]) -> list[dict]:
    """The same event files as the impact page, one for each CSV."""
    made = []
    for path in sorted(results.glob("*.csv")):
        if not SAFE_ID.fullmatch(path.stem):
            log(f"{path.name} was left out: only letters, digits and hyphens are allowed")
            continue
        about = next((p for p in (data / "shocks" / f"{path.stem}.json",
                                  ROOT / "shocks" / f"{path.stem}.json",
                                  data / "drafts" / "published" / f"{path.stem}.json")
                      if p.exists()), None)
        try:
            shock = json.loads(about.read_text()) if about else {}
            made.append(ip.event_data(ip.read_results(path), shock, companies, path.stem))
        except (ValueError, KeyError, TypeError) as error:
            log(f"{path.name} was left out: {error}")
    # The events that move the most money come first, within each status.
    made.sort(key=lambda e: max(abs(e["totals"][k][1] or 0) for k in e["totals"]), reverse=True)
    made.sort(key=lambda e: e["order"])
    for event in made:
        out.write(f"data/impacts/{event['id']}.json", ip.dump(event).rstrip("\n"))
    return made


def largest(event: dict, most: int = 3) -> list[list]:
    """[ticker, central $m, 'profit' or 'sales'] of the stocks with the largest figures."""
    kind, column = (("profit", 3) if event["totals"]["cost"][2] or event["totals"]["gain"][2]
                    else ("sales", 4))
    rows = [(r[0], r[column][0][1]) for r in event["rows"] if r[column] and r[column][0]]
    rows.sort(key=lambda r: -abs(r[1] or 0))
    return [[t, v, kind] for t, v in rows[:most] if v]


def cases(site: Path, body: dict, out: Out) -> tuple[list[dict], dict[str, dict]]:
    """Scenario texts, and the case files with numbers per stock."""
    listed, numbers = [], {}
    for item in body.get("scenarios") or []:
        kept = []
        for case in item.get("cases") or []:
            name = Path(str(case.get("file") or "")).stem
            path = site / "scenarios" / f"{name}.json"
            if SAFE_ID.fullmatch(name or "") and path.is_file():
                try:
                    numbers[name] = json.loads(path.read_text(encoding="utf-8"))
                    out.write(f"data/cases/{name}.json", ip.dump(numbers[name]).rstrip("\n"))
                except (ValueError, KeyError) as error:
                    log(f"{path.name}: {error}")
                    name = ""
            else:
                name = ""
            kept.append({k: v for k, v in case.items()
                         if k not in ("file", "top_profit", "top_sales_at_risk")} | {"file": name})
        listed.append(with_sources(item) | {"cases": kept})
    if listed:
        out.write("data/scenarios.json", {"note": body.get("note"), "scenarios": listed})
    return listed, numbers


def spread_and_prices(channels: dict, reactions: dict, out: Out) -> list[str]:
    """One file per event: how it spreads, and what prices did."""
    more: dict[str, dict] = defaultdict(dict)
    for item in channels.get("events") or []:
        more[item["event_id"]]["spread"] = item | {
            "conditions": [with_sources(c) for c in item.get("conditions") or []]}
    for item in reactions.get("events") or []:
        more[item["event_id"]]["prices"] = with_sources(item) | {
            "limits": reactions.get("limits") or []}
    for name, body in more.items():
        if SAFE_ID.fullmatch(name):
            out.write(f"data/more/{name}.json", rounded(body))
    return sorted(more)


EVENT_FIELDS = ("id", "file", "title", "language", "category", "countries", "status",
                "verification", "evidence_class", "first_public", "latest", "changed_at",
                "changed_kind", "dims", "impact_id", "companies")
DIMENSIONS = ("severity", "novelty", "escalation", "credibility", "uncertainty",
              "economic_significance")


def minute(value: object) -> object:
    """2026-12-26T12:19:00+00:00 becomes 2026-12-26T12:19Z. Anything else stays."""
    return re.sub(r"(T\d\d:\d\d):\d\d(\.\d+)?(\+00:00|Z)$", r"\1Z", str(value)) if value else None


def events(body: dict, known: set[str], out: Out) -> list[list]:
    """A light line per event for the lists, and the full event in a few larger files."""
    light, full = [], {}
    for item in body.get("events") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("event_id")
        if not name or not SAFE_ID.fullmatch(name):
            continue
        history = [with_sources(h) for h in item.get("history") or []]
        news = [h for h in history if h.get("kind") not in ("new_event", "repeat")]
        number = item.get("impact_id") if item.get("impact_id") in known else None
        full[name] = {k: v for k, v in item.items() if v not in (None, [], {}, "")} | {
            "history": history, "sources": sources(item), "impact_id": number}
        last = news[-1] if news else {}
        dims = item.get("dimensions") or {}
        language = item.get("title_language")
        light.append([
            name, 0, item.get("title") or "", "" if language == "en" else language or "",
            item.get("category"), item.get("countries") or [], item.get("status"),
            item.get("verification"), item.get("evidence_class"),
            minute(item.get("first_public")), minute(item.get("latest_development")),
            minute(last.get("at")), last.get("kind"), [dims.get(k) for k in DIMENSIONS], number,
            item.get("companies") or []])
    where = out.buckets("events", full, 20)
    for row in light:
        row[1] = where[row[0]]
    return light


def link_row(link: dict, other: str) -> list:
    """[other, kind, link, confidence, as_of, share, quote, source, named again, checked]"""
    first = next(iter(sources(link)), None)
    return [other, link.get("kind"), link.get("link"), link.get("confidence"), link.get("as_of"),
            link.get("share"), link.get("quote"), first and first[:5], link.get("named_again"),
            link.get("checked_as_of")]


def companies_out(body: dict, links: list[dict], members: dict[str, list], made: list[dict],
                  numbers: dict[str, dict], out: Out) -> dict[str, list]:
    """One record per company with its links and its number in every event."""
    own, named = defaultdict(list), defaultdict(list)
    for link in links:
        a, b = str(link.get("from")), str(link.get("to"))
        own[a].append(link_row(link, b))
        if b in members:
            named[b].append(link_row(link, a))
    effect = defaultdict(lambda: {"impacts": [], "cases": []})
    for group, items in (("impacts", made), ("cases", list(numbers.values()))):
        for event in items:
            for ticker, proof, _, profit, risk in event["rows"]:
                if profit or risk:
                    effect[ticker][group].append(
                        [event["id"], (event["evidence"][proof] or [""])[0], profit, risk])
    profiles = {c.get("ticker"): c for c in body.get("companies") or []}
    drop = {"ticker", "links", "links_under", "missing", "non_us_share"}
    full = {}
    for ticker in members:
        profile = {k: v for k, v in (profiles.get(ticker) or {}).items()
                   if k not in drop and v not in (None, [], {}, "")}
        full[ticker] = rounded(profile) | {
            "links": own[ticker], "named_by": named[ticker], **effect[ticker]}
    where = out.buckets("companies", full, 40)
    return {t: [*row, (profiles.get(t) or {}).get("sub_industry") or "", where[t]]
            for t, row in members.items()}


def relations(body: dict, links: list[dict], out: Out) -> None:
    here = defaultdict(lambda: defaultdict(list))
    for link in links:
        to = str(link.get("to"))
        if to.startswith("country:"):
            here[to[8:]][link.get("kind")].append(
                [link.get("from"), rounded(link.get("share")), link.get("as_of")])
    pairs = {p["id"]: with_sources(p) | {"known": [with_sources(k) for k in p.get("known") or []]}
             for p in body.get("pairs") or [] if SAFE_ID.fullmatch(str(p.get("id")))}
    pair_file = out.buckets("pairs", rounded(pairs), 12)
    actors = defaultdict(list)
    for actor in body.get("actors") or []:
        actors[actor.get("country")].append(with_sources(actor))
    blocs = {b["id"]: b.get("name") for b in body.get("blocs") or []}
    countries = {c["iso2"]: with_sources(c) | {
        "companies": here[c["iso2"]], "actors": actors[c["iso2"]],
        "blocs": [b | {"name": blocs.get(b.get("id"), b.get("id"))} for b in c.get("blocs") or []]}
        for c in body.get("countries") or []}
    country_file = out.buckets("countries", rounded(countries), 8)
    out.write("data/world.json", {
        "at": body.get("generated_at"), "rule": body.get("status_rule"),
        "gdelt": pick(body.get("gdelt") or {}, "last_day", "balance", "citation", "sampling"),
        "months": body.get("months") or [],
        "readings": body.get("readings"), "sanctions_window": body.get("sanctions_window"),
        "pairs": [pick(p, "id", "a", "b", "name", "status", "level", "confidence", "reading",
                       "stories_last_month") | {"f": pair_file[i]} for i, p in pairs.items()],
        "countries": [[c["iso2"], c.get("name"), country_file[c["iso2"]]]
                      for c in countries.values()]})


def series(body: dict, out: Out) -> list[dict]:
    """The latest value of every series, and the lines in one file per group."""
    light, lines = [], defaultdict(dict)
    for item in body.get("series") or []:
        group = item.get("group") if item.get("group") in SERIES_GROUPS else "other"
        points = [p for p in item.get("points") or [] if len(p) == 2]
        lines[group][item["series_id"]] = points
        light.append(pick(item, "series_id", "name", "unit", "frequency", "latest_date", "source",
                          "licence", "note", "changes", "change_unit", "change_steps",
                          "evidence_class") | {
            "group": group, "latest": item.get("latest"), "stale": bool(item.get("stale")),
            "url": next((s[0] for s in sources(item)), "")})
    for group, body_ in lines.items():
        out.write(f"data/series/{group}.json", body_)
    if light:
        out.write("data/series.json", {
            "at": body.get("generated_at"), "alert_rule": body.get("alert_rule"), "series": light})
    return light


def whatif(body: dict, out: Out) -> None:
    """One file per country, so that a question about one country loads one small file."""
    goods, firms = body["goods"], body["companies"]
    n, tickers = len(goods), list(firms)
    for p, (code, _) in enumerate(body["partners"]):
        if SAFE_ID.fullmatch(code.replace("_", "-")):
            out.write(f"data/whatif/{code.replace('_', '-')}.json",
                      [firms[t]["duty"][p * n:(p + 1) * n] for t in tickers])
    out.write("data/whatif.json", {
        k: body.get(k) for k in ("built_at", "partners", "goods", "steps", "groups", "notes",
                                 "range_error")} | {
        "tickers": tickers, "range": [firms[t]["range"] for t in tickers],
        "effects": [firms[t]["steps"] for t in tickers]})


def evaluation(path: Path) -> list[dict]:
    """The hand-kept tables of docs/evaluation.md: measure, how, result."""
    if not path.exists():
        return []
    out, title = [], ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            title = line[3:].strip()
        elif line.startswith("|") and not set(line) <= set("|-: "):
            cells = [re.sub(r"[`*]", "", c).strip() for c in line.strip("| ").split(" | ")]
            if len(cells) == 3 and cells[0] != "Measure":
                out.append({"part": title, "measure": cells[0], "how": cells[1], "now": cells[2]})
    return out


def health_out(found: dict, files: dict, out: Out) -> None:
    body = found.get("health") or {}
    kept = pick(body, "generated_at", "model_version", "commit", "changed_since_commit", "status",
                "problems", "collected_at", "sources", "failures", "files", "steps", "documents",
                "missing")
    out.write("data/health.json", {
        "health": kept or None, "files": files,
        "markets": (found.get("series") or {}).get("source_status") or {},
        "coverage": (found.get("events") or {}).get("coverage") or {},
        "graph": (found.get("companies") or {}).get("coverage") or {},
        "gdelt": pick((found.get("relations") or {}).get("gdelt") or {}, "last_day", "days_used",
                      "sampling", "missing_days"),
        "evaluation": evaluation(ROOT / "docs" / "evaluation.md")})


# ------------------------------------------------------------------ all of it


def part(name: str, files: dict, work, otherwise):
    """Run one part. If its data has an unexpected form, the app shows that part as missing."""
    try:
        return work()
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as error:
        log(f"{name}: unexpected form ({type(error).__name__}: {error})")
        if name in files:
            files[name]["status"] = "unreadable"
        return otherwise


def build(data: Path, results: Path, folder: Path, members: Path | None = None,
          accounts: Path | None = None) -> Out:
    out = Out(folder)
    found, files = read_site(data / "site")
    home = results.resolve().parent
    firms = ip.read_companies(members or home / "members.csv", accounts or home / "accounts.csv")
    get = {name: found.get(name) or {} for name in SITE_FILES}
    links = get["links"].get("links") or []

    made = impacts(results, data, out, firms)
    listed, numbers = part("scenarios", files, lambda: cases(data / "site", get["scenarios"], out),
                           ([], {}))
    more = part("channels", files,
                lambda: spread_and_prices(get["channels"], get["reactions"], out), [])
    light = part("events", files,
                 lambda: events(get["events"], {e["id"] for e in made}, out), [])
    rows = companies_out(get["companies"], links, firms, made, numbers, out)
    out.write("data/names.json", rows)
    if "relations" in found:
        part("relations", files, lambda: relations(get["relations"], links, out), None)
    prices = part("series", files, lambda: series(get["series"], out), [])
    if "whatif" in found:
        part("whatif", files, lambda: whatif(get["whatif"], out), None)
    if "hypotheses" in found or "forecasts" in found:
        out.write("data/research.json", {
            "hypotheses": [with_sources(h) for h in get["hypotheses"].get("hypotheses") or []],
            "rule": get["hypotheses"].get("rule"),
            "forecasts": {k: v for k, v in get["forecasts"].items()} or None})
    health_out(found, files, out)

    by_id = {s["series_id"]: s for s in prices}
    dates = get["series"]
    out.write("data/today.json", {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tiny": [ip.TINY_USD_M, ip.TINY_PCT], "files": files, "more": more,
        "coverage": pick(get["events"].get("coverage") or {}, "documents", "languages",
                         "events_shown", "oldest_document"),
        "event_fields": EVENT_FIELDS, "events": light,
        "alerts": [pick(with_sources(a), "series_id", "name", "as_of", "kind", "text", "sources")
                   for a in dates.get("alerts") or []],
        "calendar": dates.get("calendar") or [], "calendar_note": dates.get("calendar_note"),
        "strip": [pick(by_id[k], "series_id", "name", "unit", "latest_date", "changes",
                       "change_unit", "change_steps", "frequency") | {
            "latest": by_id[k]["latest"], "stale": by_id[k]["stale"], "group": by_id[k]["group"]}
            for k in STRIP if k in by_id],
        "impacts": [{k: e[k] for k in ("id", "title", "status", "date", "first", "totals")}
                    | {"top": largest(e)} for e in made],
        "scenarios": [pick(s, "id", "title", "summary", "impact_id", "as_of") | {
            "cases": [pick(c, "id", "title", "kind", "totals", "file") for c in s["cases"]]}
            for s in listed]})

    for name in APP_FILES:
        shutil.copyfile(HERE / "app" / name, folder / name)
        out.sizes[name] = (folder / name).stat().st_size
    out.pack()
    out.clean()
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--members", type=Path, help="default: members.csv beside the results")
    parser.add_argument("--accounts", type=Path, help="default: accounts.csv beside the results")
    args = parser.parse_args()
    out = build(args.data, args.results, args.out, args.members, args.accounts)
    first = sum(out.sizes[n] for n in (*APP_FILES, "data/today.json"))
    total = sum(out.sizes.values())
    print(f"{len(out.sizes)} files, {total / 1e6:.1f} MB, first load {first / 1000:.0f} kB "
          f"in {args.out}")
    for name, size in sorted(out.sizes.items(), key=lambda s: -s[1])[:5]:
        print(f"  {size / 1000:6.0f} kB  {name}")
    if first > FIRST_LOAD:
        log("the first load is over 250 kB; the app still works, but opens more slowly")
    over = [text for bad, text in (
        (len(out.sizes) >= MOST_FILES, f"more than {MOST_FILES} files"),
        (total > MOST_BYTES, "more than 20 MB")) if bad]
    for text in over:
        log(text)
    return 1 if over else 0


if __name__ == "__main__":
    raise SystemExit(main())
