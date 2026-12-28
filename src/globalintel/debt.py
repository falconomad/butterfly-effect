"""Debt of each S&P 500 company, from the SEC's free XBRL frames. Method: docs/impact.md.

    python -m globalintel.debt        # writes DATA/debt.csv

A frame holds one figure per company for one date. We take, for each company, the newest quarter
end that has both its debt due within a year and its later debt, or else its total. What a company
does not tag stays empty: nothing is guessed here.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from globalintel.accounts import is_bank
from globalintel.http import Client

BASE = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"
QUARTERS = ["CY2026Q3I", "CY2026Q2I", "CY2026Q1I", "CY2025Q4I"]
YEARS = ["CY2025"]
# Each list is in order of preference: the first tag that a company uses counts.
SOON_ALL = ["DebtCurrent"]
SOON_LONG = ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"]
SOON_SHORT = ["ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings"]
LATER = ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"]
WHOLE = ["DebtLongtermAndShorttermCombinedAmount", "LongTermDebt", "SeniorNotes", "NotesPayable"]
NEXT_YEAR = ["LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"]
INTEREST = ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt",
            "InterestExpenseOperating", "InterestPaidNet"]
CASH_ALL = ["CashCashEquivalentsAndShortTermInvestments"]
CASH = ["CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]
PAPERS = ["ShortTermInvestments", "MarketableSecuritiesCurrent",
          "AvailableForSaleSecuritiesDebtSecuritiesCurrent"]  # what it could sell within a year
COLUMNS = ["ticker", "total_debt", "debt_due_1y", "cash", "interest_expense", "as_of", "bank", "tags"]


def frame(client: Client, tag: str, period: str, cache: Path) -> dict[int, tuple[float, str]]:
    """cik -> value and date. A frame that does not exist is empty."""
    path = cache / f"{tag}_{period}.json"
    if not path.exists():
        try:
            path.write_bytes(client.get(BASE.format(tag=tag, period=period)).content)
        except Exception as error:  # a tag without figures in a quarter answers 404
            if getattr(getattr(error, "response", None), "status_code", 0) != 404:
                raise
            path.write_text('{"data": []}')
    return {r["cik"]: (float(r["val"]), r["end"]) for r in json.loads(path.read_text())["data"]}


def pick(held: dict[str, dict], tags: list[str], cik: int) -> tuple[float, str, str] | None:
    return next(((*held[t][cik], t) for t in tags if cik in held.get(t, {})), None)


def balance(held: dict[str, dict], cik: int) -> dict | None:
    """Total debt and the part due within a year from the figures of one quarter."""
    tags, soon = [], None
    if found := pick(held, SOON_ALL, cik):
        soon = found[0]
        tags.append(found[2])
    else:
        parts = [p for p in (pick(held, SOON_LONG, cik), pick(held, SOON_SHORT, cik)) if p]
        if parts:
            soon = sum(p[0] for p in parts)
            tags += [p[2] for p in parts]
    later, whole = pick(held, LATER, cik), pick(held, WHOLE, cik)
    if later:
        total, end = later[0] + (soon or 0.0), later[1]
        tags.append(later[2])
        # LongTermDebtNoncurrent alone may hide the current part: use the full figure if larger.
        if soon is None and whole and whole[0] >= total:
            soon, total = whole[0] - total, whole[0]
            tags.append(whole[2])
    elif whole:
        short = pick(held, SOON_SHORT, cik) if whole[2] == "LongTermDebt" else None
        total, end = whole[0] + (short[0] if short else 0.0), whole[1]
        tags.append(whole[2])
        due = pick(held, NEXT_YEAR, cik)
        if soon is None and due:
            soon = due[0]
            tags.append(due[2])
    else:
        return None
    if soon is not None and soon > total:
        total = soon
    return {"total_debt": total, "debt_due_1y": "" if soon is None else soon, "as_of": end,
            "tags": "+".join(dict.fromkeys(tags))}


def money(held: dict[str, dict], cik: int) -> float | None:
    """Cash and short-term investments of one quarter."""
    if found := pick(held, CASH_ALL, cik):
        return found[0]
    cash, papers = pick(held, CASH, cik), pick(held, PAPERS, cik)
    return cash[0] + (papers[0] if papers else 0.0) if cash else None


def collect(client: Client, companies: list[dict], cache: Path) -> list[dict]:
    cache.mkdir(parents=True, exist_ok=True)
    stock = [*SOON_ALL, *SOON_LONG, *SOON_SHORT, *LATER, *WHOLE, *NEXT_YEAR,
             *CASH_ALL, *CASH, *PAPERS]
    quarters = [{t: frame(client, t, q, cache) for t in stock} for q in QUARTERS]
    years = [{t: frame(client, t, y, cache) for t in INTEREST} for y in YEARS]
    rows = []
    for c in companies:
        cik = int(c["cik"])
        found = [b for q in quarters if (b := balance(q, cik))]
        best = next((b for b in found if b["debt_due_1y"] != ""), found[0] if found else {})
        paid = next((p for y in years if (p := pick(y, INTEREST, cik))), None)
        cash = next((m for q in quarters if (m := money(q, cik)) is not None), "")
        rows.append(dict.fromkeys(COLUMNS, "") | best | {
            "ticker": c["ticker"], "cash": cash, "interest_expense": abs(paid[0]) if paid else "",
            "bank": "yes" if is_bank(c["sub_industry"]) else ""})
    return rows


def main() -> None:
    data = Path("/home/user/kgi-data")
    parser = argparse.ArgumentParser()
    parser.add_argument("--accounts", type=Path, default=data / "impact/accounts.csv")
    parser.add_argument("--cache", type=Path, default=data / "live/debt_frames")
    parser.add_argument("--out", type=Path, default=data / "live/debt.csv")
    args = parser.parse_args()
    with args.accounts.open() as file:
        companies = list(csv.DictReader(file))
    rows = collect(Client(), companies, args.cache)
    with args.out.open("w", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} companies, total debt for {sum(r['total_debt'] != '' for r in rows)}, "
          f"due within a year for {sum(r['debt_due_1y'] != '' for r in rows)}")


if __name__ == "__main__":
    main()
