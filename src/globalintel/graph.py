"""Company intelligence graph: who supplies whom, where plants are, and what each company needs.

    python -m globalintel.graph build --data DIR
    python -m globalintel.graph ask "Taiwan semiconductors" --data DIR
    python -m globalintel.graph ask "supplier outage TSMC" --data DIR

`build` reads the evidence files in the repository's data folder and writes DATA/site/links.json
and DATA/site/companies.json, plus a history in DATA/graph/history.jsonl that is only added to.
`ask` walks up to two steps and gives the path and its evidence class for each company.
No link is made here: each one has a quote and a source in data/links.csv. Method: docs/graph.md.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from . import known

ROOT = Path(__file__).parents[2]
EVIDENCE = ROOT / "data"
DATA = Path("/home/user/kgi-data/live")
OFFICIAL = re.compile(r"annual report|supplier list|^(Apple|AMD|Micron|NVIDIA)$")
SAME_COMPANY = {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA"}  # second share class
SAME_INDUSTRY = {"33441S": "334413"}  # the tables of the impact model join two semiconductor rows
# Chip makers and chip packagers with their main plants in Taiwan. General knowledge, not a quote.
TAIWAN_CHIPS = ("TSMC", "UMC", "ASE", "Vanguard International Semiconductor")
MIDDLE_EAST = ("SA", "AE", "QA", "KW", "OM", "IQ", "IR", "BH")
GULF_GOODS = ("crude_oil", "natural_gas", "diesel_and_fuel")
MEANING = {
    "confirmed_direct": "A company document or a named source states the link.",
    "confirmed_indirect": "A document states it, but through a contractor, joint venture or dealer.",
    "industry_level": "True for the industry on average, not checked for the company.",
    "inferred": "We join two or more stated links. No document states the whole path.",
    "unverified": "Named by one automatic source, not checked.",
}


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def number(text) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def full_date(text: str) -> str | None:
    """A date as the contract asks for it. A month or a year stands for its last day."""
    if re.fullmatch(r"\d{4}", text):
        return f"{text}-12-31"
    if re.fullmatch(r"\d{4}-\d\d", text):
        return f"{text}-{calendar.monthrange(int(text[:4]), int(text[5:]))[1]}"
    return text or None


def source(row: dict) -> dict:
    """The source of one row, in the form of docs/contracts.md."""
    by = row.get("publisher") or None
    title = f"Filing {row['accession']}" if row.get("accession") else None
    return {"url": row["source_url"], "publisher": by, "title": title,
            "published_at": full_date(row.get("published_at") or ""), "retrieved_at": "2026-12-26",
            "official": bool(OFFICIAL.search(by or "")), "language": "en"}


def load_links(folder: Path = EVIDENCE) -> list[dict]:
    """Links from data/links.csv. A later check on the web is added as a second source."""
    checks = defaultdict(list)
    for row in read_csv(folder / "link_checks.csv"):
        checks[row["from"], row["to"], row["kind"]].append(row)
    again = {(r["from"], r["to"], r["kind"]): r["named_again"]
             for r in read_csv(folder / "links_named_again.csv")}
    out = []
    for row in read_csv(folder / "links.csv"):
        link = {k: row[k] for k in ("from", "to", "kind", "link", "confidence")}
        link |= {"as_of": full_date(row["as_of"]),
                 "status": row.get("status") or "current",
                 "newest_report": row.get("newest_report") or None, "valid_from": None,
                 "share": number(row["share"]), "quote": row["quote"],
                 "sources": [source(row)]}
        for check in checks[row["from"], row["to"], row["kind"]]:
            if check["source_url"] != row["source_url"]:
                link["sources"].append(source(check) | {"quote": check["quote"]})
                link["checked_as_of"] = check["as_of"]
        # The date of a newer filing in which an automatic reader (Sampoq) found the same name.
        link["named_again"] = again.get((row["from"], row["to"], row["kind"]))
        out.append(link)
    return out


# --- history ---------------------------------------------------------------------------------


def key(link: dict) -> str:
    return "|".join((link["from"], link["kind"], link["to"]))


def add_history(path: Path, links: list[dict], now: str) -> dict[str, str]:
    """Append what is new, changed or gone since the last build. Returns when we first saw each."""
    first, last = {}, {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            first.setdefault(row["key"], row["at"])
            last[row["key"]] = row
    rows, held = [], set()
    for link in links:
        name = key(link)
        held.add(name)
        state = {k: link[k] for k in ("link", "confidence", "share", "as_of", "quote")}
        state |= {"status": link["status"]} if link.get("status") else {}
        old = last.get(name)
        if old is None or old["change"] == "gone" or old["state"] != state:
            change = "new" if old is None else "back" if old["change"] == "gone" else "changed"
            rows.append({"at": now, "key": name, "change": change, "state": state})
        first.setdefault(name, now)
    rows += [{"at": now, "key": name, "change": "gone", "state": row["state"]}
             for name, row in last.items() if name not in held and row["change"] != "gone"]
    if rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    return first


# --- profiles --------------------------------------------------------------------------------


def fact(row: dict, value=None) -> dict:
    return {"value": number(row["value"]) if value is None else value, "as_of": row["as_of"],
            "source": row["source_url"]}


def ratio(part, whole) -> float | None:
    part, whole = number(part), number(whole)
    return round(part / whole, 4) if part is not None and whole else None


def energy(industries: list[dict], table: dict[str, dict]) -> dict | None:
    """Energy bought per dollar of output, from the industries the company is in."""
    found = [(i["weight"], table[c]) for i in industries
             if (c := SAME_INDUSTRY.get(i["code"], i["code"])) in table]
    total = sum(w for w, _ in found)
    if not total:
        return None
    kinds = [k for k in found[0][1] if k not in ("bea_code", "industry")]
    return {"link": "industry_level", "as_of": "2017", "source": "BEA use table 2017, detail",
            "share_of_output": {k: round(sum(w * float(r[k]) for w, r in found) / total, 4)
                                for k in kinds}}


def profiles(links: list[dict], evidence: Path, impact: Path, debt_file: Path) -> list[dict]:
    names = json.loads((impact / "names.json").read_text()) if (impact / "names.json").exists() else {}
    accounts = {r["ticker"]: r for r in read_csv(impact / "accounts.csv")}
    for r in read_csv(evidence / "accounts_added.csv"):
        accounts.setdefault(r["ticker"], {})
        if not accounts[r["ticker"]].get("revenue"):
            accounts[r["ticker"]] |= {"revenue": r["revenue"], "fiscal_year_end": r["fiscal_year"]}
    debts = {r["ticker"]: r for r in read_csv(debt_file)}
    us = {r["ticker"]: r for r in read_csv(evidence / "us_sales.csv")}
    fuels = {r["ticker"]: r for r in read_csv(evidence / "fuel_costs.csv")}
    table = {r["bea_code"]: r for r in read_csv(evidence / "energy_inputs.csv")}
    industries, facts, by = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in read_csv(evidence / "mapping.csv"):
        industries[r["ticker"]].append({"code": r["bea_code"], "name": names.get(r["bea_code"]),
                                        "weight": float(r["weight"]), "role": r["role"],
                                        "reason": r["reason"]})
    for r in read_csv(evidence / "company_facts.csv"):
        facts[r["ticker"], r["measure"]].append(r)
    for link in links:
        by[link["from"]].append(link)
    out = []
    for m in read_csv(impact / "members.csv"):
        ticker = m["Symbol"]
        t = SAME_COMPANY.get(ticker, ticker)
        own, a, d = by[t] or by[ticker], accounts.get(ticker, {}), debts.get(ticker, {})

        def one(measure: str, t: str = t, ticker: str = ticker) -> dict | None:
            rows = facts[ticker, measure] or facts[t, measure]
            return fact(rows[0]) if rows else None

        def pick(kind: str, own: list = own) -> list[dict]:
            return sorted((x for x in own if x["kind"] == kind), key=lambda x: -(x["share"] or 0))

        sold = us.get(ticker, us.get(t, {}))
        limits = [number(sold.get("us_low")), number(sold.get("us_high"))]
        fuel = fuels.get(ticker, {})

        def said(measure: str, t: str = t, ticker: str = ticker) -> dict | None:
            rows = facts[ticker, measure] or facts[t, measure]
            return {k: rows[0][k] for k in ("quote", "as_of")} | {
                "source": rows[0]["source_url"]} if rows else None

        share = number(sold.get("us_share"))
        government = next((x for x in own if x["to"] == "US government"), None)
        profile = {
            "ticker": ticker, "name": m["Security"], "sector": m["GICS Sector"],
            "sub_industry": m["GICS Sub-Industry"], "home": m["Headquarters Location"],
            "industries": industries[ticker] or industries[t],
            "segments": [{"name": r["label"], "share": number(r["value"]), "as_of": r["as_of"]}
                         for r in facts[t, "segment"]],
            "us_share": share, "non_us_share": None if share is None else round(1 - share, 4),
            "us_share_range": limits if limits[0] is not None else None,
            "us_share_as_of": sold.get("fiscal_year") or None,
            "us_share_basis": sold.get("basis") or None,
            "us_share_measured_by": sold.get("measured_by") or None,
            "us_share_before": number(sold.get("us_share_before")),
            "sales_in": [{"country": x["to"][8:], "share": x["share"], "as_of": x["as_of"]}
                         for x in pick("sells_in")],
            "assets_in": [{"country": r["label"], "share": number(r["value"]), "as_of": r["as_of"]}
                          for r in facts[t, "assets_in"]],
            "plants_in": [x["to"][8:] for x in pick("plant_in")],
            "commodities_used": [x["to"][10:] for x in pick("uses_commodity")],
            "commodities_made": [x["to"][10:] for x in pick("makes_commodity")],
            "us_government": government and {"share": government["share"],
                                             "as_of": government["as_of"]},
            "accounts": {k: number(a.get(k)) for k in ("revenue", "cost_of_sales",
                                                       "operating_income", "net_income")}
            | {"as_of": a.get("fiscal_year_end") or None},
            "debt": {k: number(d.get(k)) for k in ("total_debt", "debt_due_1y", "interest_expense")}
            | {"as_of": d.get("as_of") or None},
            "floating_rate_debt": said("floating_rate_debt"),
            "regulation": said("regulation"), "hedging": said("hedging"),
            "main_plant_output": said("main_plant_output"),
            "fuel_cost": {"value": number(fuel["fuel_cost_usd"]),
                          "share_of_revenue": ratio(fuel["fuel_cost_usd"], fuel["revenue_usd"]),
                          "as_of": fuel["fiscal_year"], "source": fuel["source"],
                          "quote": fuel["quote"]} if fuel else None,
            "capital_spending": one("capital_spending"), "stocks_of_goods": one("stocks_of_goods"),
            "energy": energy(industries[ticker] or industries[t], table),
            "links": {k: n for k in ("supplier", "contract_manufacturer", "customer")
                      if (n := len(pick(k)))},
            "links_under": t if t != ticker else None,
            "text_as_of": max((x["as_of"] for x in own if "annual report (" in
                               (x["sources"][0]["publisher"] or "")), default=None),
        }
        profile["missing"] = [k for k in ("us_share", "sales_in", "plants_in", "commodities_used",
                                          "links", "segments")
                              if profile[k] in (None, [], {})
                              and not (k == "us_share" and profile["us_share_range"])]
        out.append(profile)
    return out


# --- questions -------------------------------------------------------------------------------


class Graph:
    """Two readings of the same links: who depends on a supply, and who lives from its orders."""

    def __init__(self, links: list[dict], members: dict[str, dict] | None = None) -> None:
        self.links, self.members = links, members or {}
        self.needs, self.sells = defaultdict(list), defaultdict(list)
        for x in links:
            kind, a, b = x["kind"], x["from"], x["to"]
            if kind in ("supplier", "contract_manufacturer", "plant_in", "uses_commodity"):
                self.needs[b].append((a, x))
            if kind in ("supplier", "contract_manufacturer"):
                self.sells[a].append((b, x))
            if kind == "customer":
                self.needs[a].append((b, x))
                self.sells[b].append((a, x))
            if kind == "sells_in":
                self.sells[b].append((a, x))
            if kind == "makes_commodity":
                self.needs[a].append((b, x))

    def walk(self, starts: dict[str, dict], side: str = "needs", steps: int = 2,
             keep=lambda link: True) -> list[dict]:
        """Each company once, by its shortest path. `starts` maps a node to why it is a start.

        A path of one stated link has the class of that link. Longer paths, and paths from a start
        that we chose ourselves, are inferred: no document states them as a whole.
        """
        table = getattr(self, side)
        found: dict[str, dict] = {}
        edge = [(node, [], why) for node, why in starts.items()]
        for step in range(1, min(steps, 2) + 1):
            following = []
            for node, path, why in edge:
                for other, link in table.get(node, []):
                    if other in starts or not (step > 1 or keep(link)):
                        continue
                    new = [*path, link]
                    whole = link["link"] if step == 1 and why.get("stated", True) else "inferred"
                    weakest = max((trust(x) for x in new), key=RANK.index)
                    row = {"company": other, "steps": step, "link": whole,
                           "evidence_class": "inference" if whole == "inferred" else
                           "fact" if link["sources"][0]["official"] else "reported",
                           "confidence": weakest, "start": node, "why_start": why["why"],
                           "share": link["share"] if step == 1 else None, "path": new}
                    old = found.get(other)
                    if old is None:
                        found[other] = row
                        if other in self.members or not self.members:
                            following.append((other, new, why))
                    elif (old["steps"] == step
                          and (old["link"] == "inferred", RANK.index(old["confidence"]),
                               -(old["share"] or 0))
                          > (whole == "inferred", RANK.index(weakest), -(row["share"] or 0))):
                        found[other] = row
            edge = following
        rows = [r for r in found.values() if not self.members or r["company"] in self.members]
        return sorted(rows, key=lambda r: (r["steps"], r["link"] == "inferred",
                                           RANK.index(r["confidence"]), -(r["share"] or 0),
                                           r["company"]))


RANK = ["high", "medium", "low"]


def trust(link: dict) -> str:
    """Confidence today: one step lower if the newest report does not name the link again."""
    level = RANK.index(link["confidence"])
    return RANK[min(level + (link.get("status", "current") != "current"), 2)]


def stated(*nodes: str) -> dict[str, dict]:
    return {n: {"why": "named in the question"} for n in nodes}


def taiwan_chips(graph: Graph) -> dict:
    chips = {n: {"why": "makes or packages chips mainly in Taiwan", "stated": True}
             for n in TAIWAN_CHIPS}
    return {
        "question": "Which companies depend on chips made in Taiwan?",
        "supply_at_risk": graph.walk(chips),
        "own_or_contract_plants_in_taiwan": graph.walk(stated("country:TW"), steps=1),
        "orders_at_risk": graph.walk(chips | stated("country:TW"), "sells", steps=1),
        "note": "The link to the chip maker is stated. That its plants are mainly in Taiwan is "
                "general knowledge. We do not know which orders could move to plants elsewhere."}


def middle_east(graph: Graph) -> dict:
    places = stated(*(f"country:{c}" for c in MIDDLE_EAST))
    goods = {f"commodity:{g}": {"why": "world price depends on Middle East supply", "stated": False}
             for g in GULF_GOODS}
    makes = {x["from"]: x for x in graph.links
             if x["kind"] == "makes_commodity" and x["to"] in goods}
    return {
        "question": "Which companies are exposed to Middle East energy?",
        "plants_in_the_region": graph.walk(places, steps=1),
        "sales_in_the_region": graph.walk(places, "sells", steps=1),
        "buys_oil_gas_or_fuel": graph.walk(goods, steps=1,
                                           keep=lambda x: x["kind"] == "uses_commodity"),
        "makes_oil_or_gas": [{"company": x["from"], "steps": 1, "link": "inferred",
                              "evidence_class": "inference", "confidence": trust(x),
                              "start": x["to"], "why_start": "a higher price can raise its sales",
                              "share": None, "path": [x]} for x in makes.values()],
        "note": "Buying fuel is stated by the company. That the price depends on the Middle East "
                "is our inference. Few filings say how much is hedged or passed on."}


def us_defence(graph: Graph) -> dict:
    def defence(link: dict) -> bool:
        who = graph.members.get(link["from"], {}).get("GICS Sub-Industry", "")
        return who == "Aerospace & Defense" or bool(re.search(
            r"Department of Defense|\bDoD\b|Navy|Army|Air Force|military|defense", link["quote"]))

    start = stated("US government")
    return {
        "question": "Which companies live from US defence spending?",
        "sells_to_government": graph.walk(start, "sells", keep=defence),
        "other_government_sales": graph.walk(start, "sells", steps=1,
                                             keep=lambda x: not defence(x)),
        "note": "The share is all sales to the US government, not only defence. The second list "
                "is mostly health plans paid by Medicare and technology suppliers."}


def outage(graph: Graph, node: str) -> dict:
    return {"question": f"Who is affected if {node} cannot deliver?",
            "supply_at_risk": graph.walk(stated(node)),
            "orders_at_risk": graph.walk(stated(node), "sells", steps=1),
            "note": "The first list needs what it delivers. The second list sells to it."}


def commodity(graph: Graph, name: str) -> dict:
    node = f"commodity:{name}"
    makers = [x["from"] for x in graph.links if x["to"] == node and x["kind"] == "makes_commodity"]
    return {"question": f"Who needs {name.replace('_', ' ')}?",
            "uses_it": graph.walk(stated(node), keep=lambda x: x["kind"] == "uses_commodity"),
            "makes_it": makers,
            "note": "A company is missing if its report does not name the commodity. Filings give "
                    "no amounts, so the list is not in order of size."}


def country(graph: Graph, code: str) -> dict:
    node = f"country:{code}"
    return {"question": f"Who depends on {code}?", "plants": graph.walk(stated(node)),
            "sales": graph.walk(stated(node), "sells", steps=1),
            "note": "Companies must name a country only when it is large for them."}


def resolve(graph: Graph, text: str) -> dict:
    """Turn a short question into one of the fixed questions."""
    from globalintel.graph_links import COMMODITIES, COUNTRIES

    low = text.lower()
    if "taiwan" in low and re.search(r"chip|semi|foundr", low):
        return taiwan_chips(graph)
    if re.search(r"middle east|gulf|hormuz", low):
        return middle_east(graph)
    if re.search(r"defen[cs]e|military|pentagon", low):
        return us_defence(graph)
    nodes = {n.lower(): n for x in graph.links for n in (x["from"], x["to"]) if ":" not in n}
    for ticker, m in graph.members.items():
        short = re.sub(r",? (Inc\.?|Corp\w*\.?|Company|plc|Ltd\.?|Group|Holdings?)$|\(.*\)", "",
                       m["Security"]).strip()
        nodes.setdefault(short.lower(), ticker)
    for name in sorted(COMMODITIES, key=len, reverse=True):
        if name.replace("_", " ") in low or re.fullmatch(COMMODITIES[name], low, re.IGNORECASE):
            return commodity(graph, name)
    words = [w for w in re.split(r"[^\w.&-]+", text) if w]
    for size in range(len(words), 0, -1):
        for i in range(len(words) - size + 1):
            part = " ".join(words[i:i + size])
            if part.lower() in nodes and (len(part) > 2 or part.isupper()):
                return outage(graph, nodes[part.lower()])
    for n in sorted(nodes, key=len):
        if len(n) > 3 and any(n.startswith(w.lower()) for w in words if len(w) > 3):
            return outage(graph, nodes[n])
    for code, pattern in COUNTRIES.items():
        if re.search(pattern, text, re.IGNORECASE) or text.strip() == code:
            return country(graph, code)
    raise SystemExit("Not understood. Name a company, supplier, country or commodity, or ask about "
                     "Taiwan semiconductors, Middle East energy or US defence.")


# --- files and command -----------------------------------------------------------------------


def coverage(links: list[dict], companies: list[dict]) -> dict:
    kinds = defaultdict(set)
    for x in links:
        kinds[x["kind"]].add(x["from"])
    states = defaultdict(int)
    for x in links:
        states[x.get("status", "current")] += 1
    return {"companies": len(companies), "by_status": dict(sorted(states.items())),
            "by_kind": {k: {"companies": len(v), "links": sum(x["kind"] == k for x in links)}
                        for k, v in sorted(kinds.items())},
            "any_link": len(set().union(*kinds.values())) if kinds else 0,
            "us_share_range_only": sum(bool(c["us_share_range"]) and c["us_share"] is None
                                       for c in companies),
            "by_field": {f: sum(c[f] not in (None, [], {}) for c in companies)
                         for f in ("segments", "us_share", "sales_in", "assets_in", "plants_in",
                                   "commodities_used", "us_government", "floating_rate_debt",
                                   "regulation", "hedging", "fuel_cost", "capital_spending", "stocks_of_goods", "energy")}}


def save(path: Path, body: dict) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    part = path.with_suffix(".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)
    return len(text.encode())


def build(data: Path, evidence: Path = EVIDENCE, impact: Path | None = None) -> dict:
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    links = load_links(evidence)
    first = add_history(data / "graph" / "history.jsonl", links, now)
    for link in links:
        link["first_seen"] = first[key(link)]
    companies = profiles(links, evidence, impact or data.parent / "impact", data / "debt.csv")
    counts = coverage(links, companies)
    view = known.overview(companies, links)
    for c in companies:
        c["known"] = view["companies"][c["ticker"]]
    counts |= {k: view[k] for k in ("classes", "links_by_class", "companies_by_class")}
    head = {"generated_at": now, "meaning": MEANING,
            "note": "Most quotes come from annual reports for 2025 and 2026. A link that the newest "
                    "report does not name again has the status 'not named again'. See as_of."}
    sizes = {"links.json": save(data / "site" / "links.json", head | {"links": links}),
             "companies.json": save(data / "site" / "companies.json", {
                 "generated_at": now, "coverage": counts, "companies": companies})}
    return counts | {"bytes": sizes}


def late(link: dict) -> str:
    status = link.get("status", "current")
    return "" if status == "current" else f", {status}"


def show(answer: dict, limit: int) -> None:
    print(answer["question"])
    for name, rows in answer.items():
        if name in ("question", "note"):
            continue
        print(f"\n{name.replace('_', ' ')}: {len(rows)} companies")
        for r in rows[:limit]:
            if isinstance(r, str):
                print(f"  {r}")
                continue
            path = "; ".join(f"{x['from']} {x['kind'].replace('_', ' ')} {x['to']} "
                             f"({x['as_of']}{late(x)})" for x in r["path"])
            share = f", {r['share']:.0%} of sales" if r["share"] and r["steps"] == 1 else ""
            print(f"  {r['company']}: {r['steps']} step, {r['link']}, {r['evidence_class']}, "
                  f"{r['confidence']}{share}. Path: {path}")
        if len(rows) > limit:
            print(f"  and {len(rows) - limit} more")
    print(f"\n{answer['note']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "ask"):
        command = commands.add_parser(name)
        command.add_argument("--data", type=Path, default=DATA)
        if name == "ask":
            command.add_argument("question", nargs="+")
            command.add_argument("--limit", type=int, default=15)
            command.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "build":
        print(json.dumps(build(args.data), indent=1))
        return 0
    members = {r["Symbol"]: r for r in read_csv(args.data.parent / "impact" / "members.csv")}
    answer = resolve(Graph(load_links(), members), " ".join(args.question))
    if args.json:
        json.dump(answer, sys.stdout, ensure_ascii=False, indent=1)
    else:
        show(answer, args.limit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
