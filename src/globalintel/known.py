"""What we know and do not know about each company. Method: docs/graph.md, "What is known".

Two things: how well each single relationship is shown (classes 1 to 6), and, for each company, which
of ten kinds of exposure we know at all. Nothing is filled in: an unknown stays unknown."""

from collections import defaultdict

CLASSES = {
    1: "directly disclosed",            # the company, or its partner, says it in an own report
    2: "independently corroborated",    # disclosed, and the other side says the same
    3: "strongly supported indirect",   # a filing shows it in other words
    4: "industry-level inference",      # official statistics of its industry
    5: "hypothesis",                    # our estimate, not shown by a source
    6: "unknown",
}
OF_LINK = {"confirmed_direct": 1, "confirmed_indirect": 3, "industry_level": 4}
MIRROR = {"customer": {"supplier", "contract_manufacturer"}, "supplier": {"customer"},
          "contract_manufacturer": {"customer"}}
TRADE = ("supplier", "contract_manufacturer")


def current(link: dict, day: str | None = None) -> bool:
    """Whether the newest report still names it. On an earlier day: the newest report of that day."""
    if link.get("status") != "not named again":
        return True
    return bool(day and link.get("newest_report") and day < link["newest_report"])


def word(publisher: str | None) -> str:
    """The first word of a publisher's name, enough to see that two are the same company."""
    return ((publisher or "").replace(",", " ").split() or [""])[0].casefold()


def classify(links: list[dict]) -> dict[tuple[str, str, str], int]:
    """The class of each link. A second witness is the partner's own report or another official paper.
    Two reports of one company, or a blog that repeats it, are not."""
    said = {(x["from"], x["to"], x["kind"]) for x in links if current(x)}
    out = {}
    for x in links:
        a, b, kind = x["from"], x["to"], x["kind"]
        found = OF_LINK.get(x["link"], 5)
        if found == 1:
            first, *more = x.get("sources") or [{}]
            second = any(s.get("official") and word(s.get("publisher")) != word(first.get("publisher"))
                         for s in more)
            if second or any((b, a, k) in said for k in MIRROR.get(kind, ())):
                found = 2
        out[a, b, kind] = found
    return out


def on_day(link: dict, day: str | None) -> bool:
    """Whether the link could be read on that day. Without a date of publication: no."""
    if not day:
        return True
    out = link.get("sources") or [{}]
    published = out[0].get("published_at")
    return bool(published) and published <= day


def named(links: list[dict], ticker: str) -> dict[str, list[dict]]:
    """The current partners, plants and goods of one company, from both sides of a link."""
    out = defaultdict(list)
    for x in links:
        if not current(x):
            continue
        kind = "supplier" if x["kind"] in TRADE else x["kind"]
        if x["from"] == ticker:
            out[kind].append(x)
        elif x["to"] == ticker and kind in ("supplier", "customer"):
            out["customer" if kind == "supplier" else "supplier"].append(x)
    return out


def dimension(name: str, best: int, count: int | None = None, share: float | None = None,
              as_of: str | None = None) -> dict:
    return {"name": name, "class": best, "count": count,
            "share_known": round(share, 3) if share is not None else None, "as_of": as_of}


def newest(rows: list[dict]) -> str | None:
    return max((r["as_of"] for r in rows if r.get("as_of")), default=None)


def company(firm: dict, links: list[dict], classes: dict) -> dict:
    """Ten kinds of exposure of one company, each with the best class of evidence that we hold."""
    parts = named(links, firm["ticker"])

    def of(name: str, kind: str) -> dict:
        rows = parts.get(kind, [])
        best = min((classes[x["from"], x["to"], x["kind"]] for x in rows), default=6,
                   key=lambda c: (c != 2, c))
        return dimension(name, best, len(rows), as_of=newest(rows))

    abroad = [s for s in firm.get("sales_in") or [] if s["country"] != "US" and s.get("share")]
    home, filed = firm.get("us_share"), "from filing" in f"from {firm.get('us_share_basis')}"
    share = min(1.0, (home or 0) + sum(s["share"] for s in abroad)) if home or abroad else None
    ranged = bool(firm.get("us_share_range"))
    sales = 1 if filed and home is not None or abroad else 1 if filed and ranged else (
        5 if home is not None or ranged else 6)
    segments, assets = firm.get("segments") or [], firm.get("assets_in") or []
    debt, books = firm.get("debt") or {}, firm.get("accounts") or {}
    materials = of("materials", "uses_commodity")
    if materials["class"] == 6 and (firm.get("energy") or {}).get("share_of_output"):
        materials |= {"class": 4, "as_of": str(firm["energy"].get("as_of") or "") or None}
    rows = [
        dimension("sales by place", sales, len(abroad), share,
                  newest(abroad) or firm.get("us_share_as_of")),
        dimension("sales by segment", 1 if segments else 6, len(segments), as_of=newest(segments)),
        of("suppliers", "supplier"), of("customers", "customer"), of("plants", "plant_in"),
        dimension("assets by country", 1 if assets else 6, len(assets),
                  min(1.0, sum(a.get("share") or 0 for a in assets)) if assets else None,
                  newest(assets)),
        materials,
        dimension("costs", 1 if books.get("cost_of_sales") else 6, as_of=books.get("as_of")
                  if books.get("cost_of_sales") else None),
        dimension("debt", 1 if debt.get("total_debt") else 6,
                  as_of=debt.get("as_of") if debt.get("total_debt") else None),
        dimension("regulation", 1 if firm.get("regulation") else 6,
                  as_of=(firm.get("regulation") or {}).get("as_of")),
    ]
    return {"shown_by_documents": sum(r["class"] <= 3 for r in rows), "of": len(rows),
            "estimated": sum(r["class"] in (4, 5) for r in rows),
            "unknown": [r["name"] for r in rows if r["class"] == 6],
            "last_evidence": max((r["as_of"] for r in rows if r["as_of"] and len(r["as_of"]) == 10),
                                 default=None),
            "exposures": rows}


def overview(firms: list[dict], links: list[dict]) -> dict:
    """The same for the whole index: how many companies have each kind, and by which evidence."""
    classes = classify(links)
    every = {f["ticker"]: company(f, links_of, classes)
             for f, links_of in ((f, [x for x in links if f["ticker"] in (x["from"], x["to"])])
                                 for f in firms)}
    kinds = {}
    for body in every.values():
        for row in body["exposures"]:
            kinds.setdefault(row["name"], dict.fromkeys(CLASSES, 0))[row["class"]] += 1
    count = dict.fromkeys(CLASSES, 0)
    for x in links:
        if current(x):
            count[classes[x["from"], x["to"], x["kind"]]] += 1
    return {"classes": CLASSES, "links_by_class": count, "companies_by_class": kinds,
            "companies": every}
