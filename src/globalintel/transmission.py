"""How an event travels: event -> country -> goods -> industry -> company. Method: docs/transmission.md.

    python -m globalintel.transmission        # writes DATA/site/channels.json

Every dollar figure comes from the same tables and functions as the numbers per stock.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np

from globalintel import impact as im

LIVE = Path("/home/user/kgi-data/live")
TOP = {"country": 8, "goods": 10, "industry": 12, "company": 15}
FAN = 3  # edges kept into each node, and out of it
FLOOR = 0.05  # $m: smaller edges are dropped
OFFICIAL = (".gov", ".europa.eu", ".gc.ca", ".gov.uk", ".go.jp", ".gov.cn", ".mil")
NOT_YET = {"proposed", "passed, not signed", "becomes law without signature", "suspended", "withdrawn",
           "ended"}
GUESSES = {  # further steps that we name but do not put a number on
    "cost": [("inflation", "Higher consumer prices"), ("rates", "Interest rates stay higher")],
    "supply": [("scarcity", "Higher prices for what is still for sale"),
               ("inflation", "Higher consumer prices")],
    "sales": [("retaliation", "Answer from the other country"),
              ("rivals", "Foreign rivals take the sales")],
    "rates": [("spending", "Less borrowing and investment")],
    "orders": [("crowding", "Workers and parts become scarce for others")],
}


def is_official(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return host.endswith(OFFICIAL)


class Graph:
    """Sums edges, then keeps the largest."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple, dict] = {}

    def node(self, kind: str, code: str, name: str) -> str:
        key = f"{kind}:{code}"
        self.nodes.setdefault(key, {"id": key, "kind": kind, "name": name})
        return key

    def edge(self, a: str, b: str, value: float | None, effect: str, evidence: str,
             measure: str = "cost", link: str | None = None) -> None:
        if value is not None and not abs(value) >= FLOOR:
            return
        held = self.edges.setdefault((a, b, effect, measure), {
            "from": a, "to": b, "usd_m": None if value is None else 0.0, "effect": effect,
            "measure": measure, "evidence_class": evidence, "link": link})
        if value is not None:
            held["usd_m"] += float(value)

    def compact(self) -> dict:
        into: dict[str, float] = defaultdict(float)
        out: dict[str, float] = defaultdict(float)
        for e in self.edges.values():
            into[e["to"]] += abs(e["usd_m"] or 0)
            out[e["from"]] += abs(e["usd_m"] or 0)
        size = {key: max(into[key], out[key]) for key in {*into, *out}}
        keep, dropped = {k for k in size if k.split(":")[0] not in TOP}, {}
        for kind, most in TOP.items():
            ranked = sorted((k for k in size if k.startswith(kind + ":")), key=lambda k: -size[k])
            keep |= set(ranked[:most])
            if ranked[most:]:
                dropped[kind] = {"count": len(ranked) - most,
                                 "usd_m": _short(sum(size[k] for k in ranked[most:]))}
        edges = [e for e in self.edges.values() if e["from"] in keep and e["to"] in keep]
        edges.sort(key=lambda e: -abs(e["usd_m"] or 0))
        chosen, used_in, used_out = [], defaultdict(int), defaultdict(int)
        for e in edges:
            a, b = e["from"], e["to"]
            if e["usd_m"] is None or used_in[b] < FAN or used_out[a] < FAN:
                chosen.append({k: _short(v) if k == "usd_m" else v for k, v in e.items()
                               if not (k == "link" and v is None)})
                used_in[b] += 1
                used_out[a] += 1
        seen = {x for e in chosen for x in (e["from"], e["to"])}
        nodes = [self.nodes[k] | {"usd_m": _short(size[k])} for k in self.nodes if k in seen]
        return {"nodes": nodes, "edges": chosen, "not_shown": dropped}


def _short(value: float | None) -> float | None:
    return None if value is None else float(f"{value:.3g}")


def border(g: Graph, t: im.Tables, start: str, channels: list[dict], evidence: str) -> dict:
    """Duties and freight: who sends the goods, what they are, who buys them."""
    shock = im.duty_costs(t, channels)
    trade, extra = t.trade, np.zeros(len(t.trade))
    for channel in channels:
        c = {"exclude_hs": im.NOT_BY_SEA} | channel if channel["type"] == "freight" else channel
        share = im.sea_share(trade, c) if channel["type"] == "freight" else 1.0
        extra += im.levels(c, "rate")[1] * im.covers(trade, c) * share
    paid = trade.assign(paid=extra * trade["imports"])
    word = "extra freight" if channels[0]["type"] == "freight" else "duty"
    for country, value in paid.groupby("country")["paid"].sum().items():
        g.edge(start, g.node("country", country, country), value, "direct", evidence, word)
    pairs = paid.groupby(["country", "commodity"])["paid"].sum()
    for (country, code), value in pairs[pairs > FLOOR].items():
        g.edge(f"country:{country}", g.node("goods", code, t.names.get(code, code)), value,
               "direct", "inference", word)
    users(g, t, shock, im.by_commodity(t, paid["paid"].to_numpy())[0], word)
    return shock


def users(g: Graph, t: im.Tables, shock: dict, by_goods: np.ndarray, word: str) -> None:
    """From goods to the industries that buy them, to households, and on to their customers."""
    whole = np.where(t.imports_total > 0, t.imports_total, np.inf)
    for c in np.flatnonzero(by_goods > FLOOR):
        good = f"goods:{t.c[c]}"
        for j in np.argsort(-t.imported[c])[:15]:
            g.edge(good, g.node("industry", t.j[j], t.names.get(t.j[j], t.j[j])),
                   by_goods[c] * max(t.imported[c, j], 0) / whole[c], "direct", "inference", word)
        g.edge(good, g.node("buyers", "households", "US households"),
               by_goods[c] * t.consumer_imported[c] / whole[c], "downstream", "hypothesis", word)
    chain(g, t, shock)


def chain(g: Graph, t: im.Tables, shock: dict) -> None:
    """Cost that an industry may pass to the industries that buy from it: half of it."""
    full = shock["direct"][1] + shock["indirect"][1]
    for i in np.argsort(-shock["direct"][1] * t.output)[:20]:
        sold = (t.market[i][:, None] * t.b_dom).sum(axis=0) * t.output * full[i]
        for j in np.argsort(-sold)[:6]:
            if i != j:
                a = g.node("industry", t.j[i], t.names.get(t.j[i], t.j[i]))
                b = g.node("industry", t.j[j], t.names.get(t.j[j], t.j[j]))
                g.edge(a, b, im.SUPPLIER_PASS[1] * sold[j], "indirect", "inference", "passed on")


def companies(g: Graph, t: im.Tables, shock: dict, world: bool, firms: list, cap) -> None:
    for firm in firms:
        if not firm.revenue > 0:
            continue
        for segment in firm.segments:
            role, code, weight = segment
            found = {k: v[1] * firm.revenue / 1e6
                     for k, v in im.segment_costs(t, shock, firm, segment, world, cap).items()}
            if not any(found.values()):
                continue
            end = g.node("company", firm.ticker, firm.name)
            if role in ("importer", "reseller"):
                goods = im.imported_goods(t, firm, role, code, weight)[1] * shock["rate"][1]
                total = goods.sum()
                for c in np.argsort(-goods)[:4]:
                    if goods[c] > 0:
                        g.edge(g.node("goods", t.c[c], t.names.get(t.c[c], t.c[c])), end,
                               found["direct"] * goods[c] / total, "direct", "inference", "cost",
                               "industry_level")
                g.edge(g.node("industry", "suppliers", "US suppliers of shops"), end,
                       found["suppliers"], "indirect", "inference", "passed on", "industry_level")
            else:
                a = g.node("industry", code, t.names.get(code, code))
                g.edge(a, end, found["direct"], "direct", "inference", "cost", "industry_level")
                g.edge(a, end, found["suppliers"], "indirect", "inference", "passed on",
                       "industry_level")
                g.edge(a, end, found["gain"], "direct", "inference", "gain", "industry_level")


def prices(g: Graph, t: im.Tables, start: str, channels: list[dict], evidence: str) -> dict:
    shock = im.price_costs(t, channels)
    for channel in channels:
        hit = im.starts(im.pd.Series(t.c), channel["bea"])
        buyers = im.starts(im.pd.Series(t.j), channel.get("users", ["*"]))
        change = im.levels(channel, "change")[1]
        sold = im.levels(channel, "makers_share")[1] if "makers_share" in channel else 1.0
        for c in np.flatnonzero(hit):
            good = g.node("goods", t.c[c], t.names.get(t.c[c], t.c[c]))
            cost = change * t.use[c] * buyers
            g.edge(start, good, cost.sum() + change * t.consumer[c], "direct", evidence, "cost")
            for j in np.argsort(-cost)[:15]:
                g.edge(good, g.node("industry", t.j[j], t.names.get(t.j[j], t.j[j])), cost[j],
                       "direct", "inference", "cost")
            for j in np.flatnonzero(t.make[:, c] > 0):
                g.edge(good, g.node("industry", t.j[j], t.names.get(t.j[j], t.j[j])),
                       change * sold * t.make[j, c], "direct", "inference", "gain")
            g.edge(good, g.node("buyers", "households", "US households"), change * t.consumer[c],
                   "downstream", "hypothesis", "cost")
    chain(g, t, shock)
    return shock


def blocked_sales(g: Graph, t: im.Tables, start: str, channel: dict, firms: list,
                  evidence: str) -> None:
    limit, share = im.sales_limit(t, channel), im.levels(channel, "share")[1]
    hit = im.covers(t.trade, channel)
    lost = t.trade.assign(lost=t.trade["exports"] * hit * share)
    for country, value in lost.groupby("country")["lost"].sum().items():
        g.edge(start, g.node("country", country, country), value, "direct", evidence, "sales")
    for (country, code), value in lost.groupby(["country", "commodity"])["lost"].sum().items():
        if value > FLOOR:
            good = g.node("goods", code, t.names.get(code, code))
            g.edge(f"country:{country}", good, value, "direct", "inference", "sales")
    totals = lost.groupby("commodity")["lost"].sum()
    for code, value in totals[totals > FLOOR].items():
        for j in np.argsort(-t.market[:, t.ci[code]])[:4]:
            g.edge(f"goods:{code}", g.node("industry", t.j[j], t.names.get(t.j[j], t.j[j])),
                   value * t.market[j, t.ci[code]], "direct", "inference", "sales")
    for firm in firms:
        value, source = im.company_sales(t, limit, firm)
        if firm.revenue > 0 and value[1] > 0:
            known = source == "company filing"
            code = max((s for s in firm.segments if s[1] in t.ji), key=lambda s: s[2],
                       default=("", "other", 0))[1]
            a = g.node("industry", code, t.names.get(code, code))
            g.edge(a, g.node("company", firm.ticker, firm.name), value[1] * firm.revenue / 1e6,
                   "direct", "inference", "sales", "confirmed_direct" if known else "industry_level")


def shortage(g: Graph, t: im.Tables, start: str, channel: dict, firms: list, evidence: str) -> None:
    loss = im.supply_loss(t, channel)
    hit = im.covers(t.trade, channel)
    gone = t.trade.assign(gone=t.trade["imports"] * hit * loss["severity"][1])
    for (country, code), value in gone.groupby(["country", "commodity"])["gone"].sum().items():
        if value > FLOOR:
            place = g.node("country", country, country)
            g.edge(start, place, value, "direct", evidence, "missing imports")
            g.edge(place, g.node("goods", code, t.names.get(code, code)), value, "direct",
                   "inference", "missing imports")
    goods = [t.c[c] for c in np.argsort(-loss["value"][1]) if loss["value"][1, c] > 0][:3]
    for key, effect in (("first", "direct"), ("second", "indirect")):
        value = loss[key][1] * t.output
        for j in np.argsort(-value)[:TOP["industry"]]:
            if value[j] > 0 and goods:
                g.edge(f"goods:{goods[0]}", g.node("industry", t.j[j], t.names.get(t.j[j], t.j[j])),
                       value[j], effect, "inference", "output at risk")
    for firm in firms:
        for segment in firm.segments if firm.revenue > 0 else []:
            first, second, source = im.segment_supply(t, loss, firm, segment)
            role, code, _ = segment
            end = g.node("company", firm.ticker, firm.name)
            maker = role in ("producer", "service")
            a = g.node("industry", code, t.names.get(code, code)) if maker or not goods else (
                f"goods:{goods[0]}")
            link = "inferred" if source == "company link" else "industry_level"
            g.edge(a, end, first[1] * firm.revenue / 1e6, "direct", "inference",
                   "sales at risk", link)
            g.edge(a, end, second[1] * firm.revenue / 1e6, "indirect", "inference",
                   "sales at risk", link)


def other(g: Graph, t: im.Tables, start: str, channel: dict, firms: list, evidence: str) -> None:
    """Interest rates, currencies and demand, which do not pass through a border."""
    kind = channel["type"]
    single = {"id": "x", "channels": [channel]}
    if kind == "demand":
        order = im.demand_change(t, channel)
        buyer = g.node("buyers", channel["buyer"], channel["buyer"].replace("_", " ").capitalize())
        g.edge(start, buyer, order["value"][1], "direct", evidence, "orders")
        for key, effect in (("first", "direct"), ("second", "indirect")):
            value = order[key][1] * t.output
            for j in np.argsort(-np.abs(value))[:TOP["industry"]]:
                g.edge(buyer, g.node("industry", t.j[j], t.names.get(t.j[j], t.j[j])), value[j],
                       effect, "inference", "orders")
    else:
        name = "Debt due soon or floating" if kind == "interest_rate" else "Sales in other currencies"
        middle = g.node("channel", kind, name)
        g.edge(start, middle, None, "direct", evidence, "not estimated")
    frame, _ = im.evaluate(t, single, [replace(f, note="") for f in firms])
    column = "profit_effect_central_usd" if kind == "interest_rate" else "sales_change_central_usd"
    for firm, value, source in zip(firms, frame[column] / 1e6, frame["evidence"], strict=True):
        if not np.isfinite(value) or not value:
            continue
        end = g.node("company", firm.ticker, firm.name)
        link = "confirmed_direct" if source == "company filing" else "industry_level"
        if kind != "demand":
            g.edge(middle, end, value, "direct", "inference",
                   "interest" if kind == "interest_rate" else "translated sales", link)
            continue
        for _, code, weight in firm.segments:
            g.edge(g.node("industry", code, t.names.get(code, code)), end, value * weight,
                   "direct", "inference", "orders", link)


def trace(t: im.Tables, event: dict, firms: list, cap, scenario: bool = False) -> dict:
    """The steps of one event as nodes and edges."""
    g = Graph()
    start = g.node("event", event["id"], event.get("title", event["id"]))
    addresses = [s.get("url", "") for s in event.get("sources", [])]
    evidence = "fact" if any(map(is_official, addresses)) else "reported"
    if scenario or event.get("status") in NOT_YET:
        evidence = "scenario"
    kinds = defaultdict(list)
    for channel in event["channels"]:
        kinds[channel["type"]].append(channel)
    groups = set()
    for kind in ("import_duty", "freight"):
        if kinds[kind]:
            companies(g, t, border(g, t, start, kinds[kind], evidence), False, firms, cap)
            groups.add("cost")
    if kinds["input_price"]:
        companies(g, t, prices(g, t, start, kinds["input_price"], evidence), True, firms, cap)
        groups.add("cost")
    for channel in kinds["export_limit"] + kinds["foreign_sales_limit"]:
        blocked_sales(g, t, start, channel, firms, evidence)
        groups.add("sales")
    for channel in kinds["supply_loss"]:
        shortage(g, t, start, channel, firms, evidence)
        groups.add("supply")
    for kind, group in (("interest_rate", "rates"), ("currency", ""), ("demand", "orders")):
        for channel in kinds[kind]:
            other(g, t, start, channel, firms, evidence)
            groups |= {group} - {""}
    for group in sorted(groups):
        last = "buyers:households" if "buyers:households" in g.nodes else start
        for code, name in GUESSES[group]:
            step = g.node("further", code, name)
            g.edge(last, step, None, "speculative", "hypothesis", "not estimated")
            last = step
    return {"event_id": event["id"], "title": event.get("title", event["id"]),
            "status": event.get("status", ""), "scenario": scenario,
            "channels": sorted({c["type"] for c in event["channels"]}), **g.compact()}


def read_mechanisms(path: Path) -> list[dict]:
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def conditions(mechanisms: list[dict], kinds: list[str]) -> list[dict]:
    """What would weaken the link, for the kinds of channel an event has."""
    out = []
    for m in mechanisms:
        if set(m["channels"].split(";")) & set(kinds):
            out.append({"mechanism": m["mechanism"], "claim": m["claim"], "finding": m["finding"],
                        "check": m["what_to_check"], "sources": [{
                            "url": m["source_url"], "publisher": m["publisher"],
                            "title": m["source_title"], "published_at": None,
                            "retrieved_at": m["opened_on"] + "T00:00:00Z",
                            "official": m["source_type"] == "official", "language": "en"}]})
    return out


def add_inputs(parser: argparse.ArgumentParser) -> None:
    data = Path("/home/user/kgi-data")
    parser.add_argument("--tables", type=Path, default=data / "impact")
    parser.add_argument("--accounts", type=Path, default=data / "impact/accounts.csv")
    parser.add_argument("--exposures", type=Path, default=data / "exposures/exposures.parquet")
    parser.add_argument("--debt", type=Path, default=LIVE / "debt.csv")
    parser.add_argument("--mapping", type=Path, default=Path("data/mapping.csv"))
    parser.add_argument("--us-sales", type=Path, default=Path("data/us_sales.csv"))
    parser.add_argument("--shocks", type=Path, default=Path("shocks"))
    parser.add_argument("--scenarios", type=Path, default=Path("scenarios"))
    parser.add_argument("--mechanisms", type=Path, default=Path("data/mechanisms.csv"))
    parser.add_argument("--out", type=Path, default=LIVE / "site")


def inputs(args: argparse.Namespace) -> tuple[im.Tables, list]:
    t = im.load(args.tables)
    return t, im.read_companies(args.accounts, args.mapping, args.us_sales, args.exposures,
                                args.debt)


def main() -> None:
    from globalintel.scenarios import as_event, read_scenarios

    parser = argparse.ArgumentParser()
    add_inputs(parser)
    args = parser.parse_args()
    t, firms = inputs(args)
    cap, mechanisms = im.import_cap(t, firms), read_mechanisms(args.mechanisms)
    events = [(json.loads(p.read_text()), False) for p in sorted(args.shocks.glob("*.json"))]
    for scenario in read_scenarios(args.scenarios, args.shocks):
        events += [(as_event(scenario, case), True) for case in scenario["cases"]
                   if case["channels"]]
    found = []
    for event, scenario in events:
        one = trace(t, event, firms, cap, scenario)
        found.append(one | {"conditions": conditions(mechanisms, one["channels"])})
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / "channels.json"
    target.write_text(json.dumps(
        {"version": 1, "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "unit": "millions of dollars a year, central figure", "events": found},
        ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    print(f"{len(found)} events, {target.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
