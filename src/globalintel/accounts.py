"""Latest full-year accounts of each S&P 500 company, from the SEC's free XBRL data."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from pathlib import Path

from globalintel.http import Client

BASE = "https://data.sec.gov/"


def fetch(client: Client, cik: int, cache: Path) -> tuple[dict, dict]:
    """The company's profile and all its undimensioned XBRL facts; downloaded once per cache."""
    out = []
    for kind, url in (("profile", f"submissions/CIK{cik:010}.json"),
                      ("facts", f"api/xbrl/companyfacts/CIK{cik:010}.json")):
        path = cache / f"{kind}_{cik}.json"
        if not path.exists():
            path.write_bytes(client.get(BASE + url).content)
        out.append(json.loads(path.read_bytes()))
    return out[0], out[1]


CUTOFF = "2026-12-26"
ANNUAL_FORMS = {"10-K", "10-K/A", "10-KT", "20-F", "20-F/A", "40-F", "40-F/A"}

REVENUE = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
           "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
           "RegulatedAndUnregulatedOperatingRevenue", "RegulatedOperatingRevenue",
           "ifrs-full:Revenue"]
WITHOUT_DEPRECIATION = [
    "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
    "CostOfRevenueExcludingDepreciationAndAmortization",
    "CostOfServicesExcludingDepreciationDepletionAndAmortization",
]
COST = ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
        *WITHOUT_DEPRECIATION, "ifrs-full:CostOfSales"]
OPERATING = ["OperatingIncomeLoss", "ifrs-full:ProfitLossFromOperatingActivities"]
_PRETAX = "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
PRETAX = [_PRETAX + "ExtraordinaryItemsNoncontrollingInterest",
          _PRETAX + "MinorityInterestAndIncomeLossFromEquityMethodInvestments",
          "ifrs-full:ProfitLossBeforeTax"]
NET = ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic",
       "ifrs-full:ProfitLossAttributableToOwnersOfParent", "ifrs-full:ProfitLoss"]

# The listed company is a new legal entity; the accounts are under its predecessor's number.
PREDECESSOR = {2115436: 34088}  # Exxon Mobil

COLUMNS = ["ticker", "cik", "company", "sector", "sub_industry", "sic", "fiscal_year_end",
           "revenue", "cost_of_sales", "operating_income", "pretax_income", "net_income",
           "tags", "note"]


def annual(facts: dict, cutoff: str = CUTOFF) -> dict[str, dict[str, tuple[float, str]]]:
    """{year end: {tag: (value, currency)}} from annual reports; the latest filing wins."""
    best: dict = {}
    for space, tags in facts.get("facts", {}).items():
        if space not in ("us-gaap", "ifrs-full"):
            continue
        for tag, body in tags.items():
            name = tag if space == "us-gaap" else f"{space}:{tag}"
            for unit, rows in body["units"].items():
                if len(unit) != 3:  # not a currency
                    continue
                for r in rows:
                    if (r["form"] in ANNUAL_FORMS and "start" in r and r["filed"] <= cutoff
                            and 350 <= _days(r["start"], r["end"]) <= 380):
                        slot = best.setdefault(r["end"], {})
                        rank = (r["filed"], unit == "USD")
                        if name not in slot or rank >= slot[name][0]:
                            slot[name] = (rank, r["val"], unit)
    return {end: {t: v[1:] for t, v in slot.items()} for end, slot in best.items()}


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 0.001 * max(abs(a), abs(b))


def _first(year: dict, tags: list[str]) -> tuple[str, float] | None:
    return next(((t, year[t]) for t in tags if t in year), None)


def pick_revenue(year: dict) -> tuple[str, float] | None:
    """Total revenue. A tag may cover only part of it, so prefer one that the statement adds up to."""
    if "RevenuesNetOfInterestExpense" in year:
        return _first(year, ["RevenuesNetOfInterestExpense"])
    for interest in ("InterestIncomeExpenseNet", "InterestRevenueExpenseNet"):
        if interest in year and "NoninterestIncome" in year:
            return f"{interest}+NoninterestIncome", year[interest] + year["NoninterestIncome"]
    found = [(t, year[t]) for t in REVENUE if t in year]
    totals = []
    if "OperatingIncomeLoss" in year and "CostsAndExpenses" in year:
        totals.append(year["OperatingIncomeLoss"] + year["CostsAndExpenses"])
    if "GrossProfit" in year:
        totals += [year["GrossProfit"] + year[t] for t in COST if t in year]
    for total in totals:
        for item in found:
            if _close(item[1], total):
                return item
    largest = max(found, key=lambda item: item[1], default=None)
    if "Revenues" in year and year["Revenues"] >= 0.95 * largest[1]:
        return "Revenues", year["Revenues"]
    return largest


def pick_cost(year: dict, revenue: float | None) -> tuple[str, float] | None:
    """Cost of sales; the one that agrees with gross profit when gross profit is reported."""
    found = [(t, year[t]) for t in COST if t in year]
    if revenue and "GrossProfit" in year:
        implied = revenue - year["GrossProfit"]
        for item in found:
            if _close(item[1], implied):
                return item
        if implied > 0:
            return "revenue-GrossProfit", implied
    return max(found, key=lambda item: item[1], default=None)


def pick_pretax(year: dict) -> tuple[str, float] | None:
    """Pretax income; else its US and foreign parts, or the US part if it is proven to be all."""
    home, abroad = _PRETAX + "Domestic", _PRETAX + "Foreign"
    if direct := _first(year, PRETAX):
        return direct
    if home in year and abroad in year:
        return f"{home}+{abroad}", year[home] + year[abroad]
    if home in year and "IncomeTaxExpenseBenefit" in year:
        for t in ("ProfitLoss", "NetIncomeLoss"):
            if t in year and _close(year[home], year[t] + year["IncomeTaxExpenseBenefit"]):
                return home, year[home]
    return None


def pick_net(year: dict) -> tuple[str, float] | None:
    """Net income of the parent company's owners, before preferred dividends where possible."""
    minority = "NetIncomeLossAttributableToNoncontrollingInterest"
    if "NetIncomeLoss" not in year and "ProfitLoss" in year and minority in year:
        return f"ProfitLoss-{minority}", year["ProfitLoss"] - year[minority]
    return _first(year, NET)


def pick_operating(year: dict, revenue: float | None) -> tuple[str, float] | None:
    """Operating income, unless it is far above revenue less expenses: then it is a segment sum."""
    item = _first(year, OPERATING)
    if item and revenue:
        expected = [revenue - year[t] for t in ("CostsAndExpenses", "OperatingExpenses")
                    if t in year]
        if expected and item[1] > max(expected) + 0.3 * revenue:
            return None
    return item


def later_report(profile: dict, end: str, cutoff: str) -> str:
    """Period end of a filed full-year report that is newer than the accounts, if there is one."""
    recent = profile.get("filings", {}).get("recent", {})
    ends = [period for form, filed, period in
            zip(recent.get("form", []), recent.get("filingDate", []), recent.get("reportDate", []))
            if form in ("10-K", "20-F", "40-F") and filed <= cutoff and _days(end, period) > 15]
    return max(ends, default="")


def why_no_cost(member: dict, tag: str) -> str:
    """Reason not to use a cost of sales figure in industries where it is absent or partial."""
    industry = member["GICS Sub-Industry"]
    if is_insurer(industry):
        return "insurer: no cost of sales"
    if is_bank(industry):
        return "bank or lender: no cost of sales"
    if "REIT" in industry and industry != "Timber REITs" and tag not in (
            "", "CostOfRevenue", *WITHOUT_DEPRECIATION):
        return f"REIT: {tag} covers only part of costs, left out"
    if tag and member["GICS Sector"] == "Utilities" and "Independent" not in industry:
        return f"utility: {tag} covers only fuel and purchased power or other parts, left out"
    if tag and industry == "Oil & Gas Exploration & Production":
        return f"oil producer: {tag} covers only part of costs, left out"
    return "" if tag else "no cost of sales reported in XBRL"


def is_insurer(industry: str) -> bool:
    return ("Insurance" in industry and industry != "Insurance Brokers"
            or industry in ("Reinsurance", "Managed Health Care"))


def is_bank(industry: str) -> bool:
    return "Banks" in industry or industry in ("Consumer Finance", "Investment Banking & Brokerage",
                                               "Commercial & Residential Mortgage Finance")


def account(member: dict, profile: dict, facts: dict, cutoff: str = CUTOFF) -> dict:
    """One output row. Values that the company did not tag stay empty."""
    row = dict.fromkeys(COLUMNS, "")
    row |= {"ticker": member["Symbol"], "cik": int(member["CIK"]), "company": member["Security"],
            "sector": member["GICS Sector"], "sub_industry": member["GICS Sub-Industry"],
            "sic": profile.get("sic", "")}
    years = {e: y for e, y in annual(facts, cutoff).items() if any(t in y for t in NET + PRETAX)}
    if not years:
        return row | {"note": "no annual report with XBRL accounts under this CIK"}
    end = max(years)
    currencies = {years[end][t][1] for t in REVENUE + NET if t in years[end]}
    row["fiscal_year_end"] = end
    if currencies != {"USD"}:
        return row | {"note": f"accounts in {', '.join(sorted(currencies))}, not converted"}
    year = {t: v for t, (v, unit) in years[end].items() if unit == "USD"}

    notes, tags = [], []
    industry = member["GICS Sub-Industry"]
    revenue = pick_revenue(year)
    cost, net = pick_cost(year, revenue and revenue[1]), pick_net(year)
    if revenue and "REIT" in industry and "Contract" in revenue[0] and any(
            item and item[1] > revenue[1] for item in (cost, net)):
        notes.append(f"REIT: {revenue[0]} leaves out rent, so revenue is empty")
        revenue = None
    total = revenue and revenue[1]
    if reason := why_no_cost(member, cost[0] if cost else ""):
        notes.append(reason)
        cost = None
    elif cost[0] in WITHOUT_DEPRECIATION:
        notes.append("cost of sales leaves out depreciation")
    elif industry == "Integrated Oil & Gas":
        notes.append("cost of sales is mostly purchased crude and products, not production costs")
    operating = pick_operating(year, total)
    if is_bank(industry) or is_insurer(industry) and industry != "Managed Health Care":
        operating = None  # what is tagged there is a segment measure
        notes.append("operating income is not a statement line for banks and insurers")
    elif not operating:
        notes.append("no usable operating income in XBRL")
    if net and net[0] == "ProfitLoss":
        notes.append("net income may include minority interests")
    pretax = pick_pretax(year)
    notes += [f"{name} not in XBRL" for name, item in
              (("revenue", revenue), ("pretax income", pretax)) if not item]
    if total and cost and cost[1] > total:
        notes.append("cost of sales is above revenue")
    if _days(end, cutoff) > 540:
        notes.append("old: no later full year in the data")
    if later := later_report(profile, end, cutoff):
        notes.append(f"stale: the annual report for {later} is missing from the SEC's data")
    picked = {"revenue": revenue, "cost_of_sales": cost, "operating_income": operating,
              "pretax_income": pretax, "net_income": net}

    for column, item in picked.items():
        if item:
            row[column] = int(item[1])
            tags.append(f"{column}={item[0]}")
    row["tags"] = "; ".join(tags)
    row["note"] = "; ".join(notes)
    return row


def build(members: Path, out: Path, cache: Path) -> list[dict]:
    cache.mkdir(parents=True, exist_ok=True)
    client = Client(spacing=0.25)
    with members.open() as f:
        rows = []
        for member in csv.DictReader(f):
            cik = int(member["CIK"])
            source = PREDECESSOR.get(cik, cik)
            row = account(member, *fetch(client, source, cache))
            if source != cik:
                extra = f"accounts filed under predecessor CIK {source}"
                row["note"] = "; ".join(filter(None, [row["note"], extra]))
            rows.append(row)
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--members", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True, help="folder for SEC downloads")
    args = parser.parse_args()
    result = build(args.members, args.out, args.cache)
    print({c: sum(r[c] != "" for r in result) for c in COLUMNS[6:12]}, "of", len(result))
