"""Exchange rates and raw material prices against a year ago, as events with real figures.

    python -m globalintel.swings --data DATA      # writes DATA/swings/*.json

It reads the series that `markets` collects: reference rates of the European Central Bank, monthly
prices of the World Bank and the US gas price of the EIA. Nothing is forecast. An average over a
window is compared with the same window a year earlier, because companies compare their results that
way too. The smallest and the largest change inside the window are the low and the high case. A price
that moved less than `LEAST` gives no event. What it means for a company: docs/impact.md, and which
materials are left out, with the reason: docs/swings.md.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from .markets import ECB_ZIP, EIA_PAGE, PINK

DAYS = 30  # window for prices of each day
MONTHS = 3  # window for monthly prices
FRESH = 100  # a series that is older than this many days gives no event
LEAST = 0.05  # smallest change of a raw material that counts
GRAIN = ["112", "3111", "311210", "311230", "3114", "3115", "3116", "3118", "3119", "312120", "312140"]
DOLLAR = "us-dollar-exchange-rates"
EURO = ["AT", "BE", "BG", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT", "LU",
        "LV", "MT", "NL", "PT", "SI", "SK"]
MONEY = {"eurusd": ("euro", EURO), "usdcny": ("yuan", ["CN"]), "usdjpy": ("yen", ["JP"]),
         "usdgbp": ("pound", ["GB"]), "usdcad": ("Canadian dollar", ["CA"]),
         "usdmxn": ("Mexican peso", ["MX"]), "usdkrw": ("won", ["KR"]), "usdinr": ("rupee", ["IN"]),
         "usdchf": ("Swiss franc", ["CH"]), "usdbrl": ("real", ["BR"]),
         "usdtry": ("lira", ["TR"])}  # fmt: skip
USERS = "Only the price of the material itself is counted. Makers are assumed to sell all of it at the new price, " \
        "and buyers to pay it. Contracts and hedges made earlier delay both."
MATERIALS = {
    "copper": ("copper-price", "Copper", PINK, [
        {"bea": ["212230"], "users": []},
        {"bea": ["331410"], "users": ["331420"], "makers_share": 0.0}], [
        "Copper mills pay the new price, and their customers, such as makers of wire, pay it through them.",
        "All sales of the industry 'copper, nickel, lead and zinc mining' count as copper."], []),
    "aluminium": ("aluminium-price", "Aluminium", PINK, [{"bea": ["331313"], "passes_on": ["BALL"]}], [
        "Ball gets no cost: its annual report says that most contracts pass the aluminium price on.",
        "Steel Dynamics gets no gain: it rolls aluminium and does not smelt it."], ["STLD"]),
    "gold": ("gold-price", "Gold", PINK, [{"bea": ["2122A0"], "users": []}], [
        ("Only miners are counted. All sales of the industry 'iron, gold, silver and other ore mining' "
        "count as gold.")], []),
    "maize": ("maize-price", "Maize", PINK, [{"bea": ["1111B0"], "users": GRAIN}], [
        "Maize stands for all grain, because it is by far the largest grain crop of the United States.",
        "Mills for sweeteners and soybeans are left out: they sell their products at new prices too.",
        "Food makers pay the world price. The price that US farmers get can differ."], ["VYLR"]),
    "coffee": ("coffee-price", "Coffee", PINK, [
        {"bea": ["111300"], "users": ["311920"], "makers_share": 0.0}], [
        "Coffee beans are the only crop of the group 'fruit and nuts' that coffee makers are taken to buy.",
        "Tea makers are in the same industry."], []),
    "henry_hub": ("us-natural-gas-price", "US natural gas", EIA_PAGE.format("ng", "RNGWHHDD"), [
        {"bea": ["211000"], "users": ["325", "327", "331", "311", "312", "322"],
         "makers_share": 0.0, "makers_share_of": {"EQT": 0.9, "EXE": 0.9}}], [
        ("Gas is taken as 90% of the sales of EQT and Expand Energy, which sell almost only gas. This is our "
        "estimate, not a filing figure. Other producers also sell gas, but we have no share for them."),
        "Sales of gas at a price fixed earlier are not known to us. They can make the effect much smaller.",
        ("The industry table holds oil and gas together. Chemical, food, paper, glass and metal makers "
        "are taken to buy gas. Refineries buy oil and are left out."),
        "Power and gas utilities are left out, because regulators let them pass fuel costs on to customers."],
        []),
}  # fmt: skip


def yearly(values: pd.Series, today: date) -> tuple[float, float, float, pd.Timestamp] | None:
    """Change against a year ago as (low, central, high) and the last day. `values` is ordered by day."""
    values = values.dropna()
    if values.empty or (pd.Timestamp(today) - values.index[-1]).days > FRESH:
        return None
    end, year = values.index[-1], pd.DateOffset(years=1)
    monthly = values.index.to_series().diff().median() > pd.Timedelta(days=20)
    span = pd.DateOffset(months=MONTHS) if monthly else pd.Timedelta(days=DAYS)
    now, then = values[values.index > end - span], values[
        (values.index > end - year - span) & (values.index <= end - year)]
    if len(now) < 3 or len(then) < 0.7 * len(now):
        return None
    if monthly:
        each = [v / then.get(day - year) - 1 for day, v in now.items() if day - year in then.index]
    else:
        each = [now.min() / then.mean() - 1, now.max() / then.mean() - 1]
    middle = now.mean() / then.mean() - 1
    return min([middle, *each]), middle, max([middle, *each]), end


def word(change: float) -> str:
    return f"{abs(change):.0%} {'higher' if change > 0 else 'lower'}"


def body(name: str, title: str, summary: str, end: pd.Timestamp, today: date, url: str, shows: str,
         notes: list[str], channels: list[dict]) -> dict:
    return {"id": name, "title": title, "summary": summary, "status": "in force",
            "first_public": end.date().isoformat(), "as_of": today.isoformat(),
            "sources": [{"url": url, "what it shows": shows}], "assumptions": notes, "channels": channels}


def dollar(series: dict[str, pd.Series], today: date) -> dict | None:
    channels, words, last = [], [], None
    for key, (name, countries) in MONEY.items():
        values = series.get(key)
        found = yearly(1 / values if key == "eurusd" else values, today) if values is not None else None
        if found is None:
            continue
        low, middle, high, end = found
        channels.append({"type": "currency", "countries": countries, "change_low": round(low, 4),
                         "change": round(middle, 4), "change_high": round(high, 4)})
        words.append(f"{word(middle)} against the {name}")
        last = max(last, end) if last is not None else end
    if not channels:
        return None
    return body(
        DOLLAR, "The US dollar against other currencies, compared with a year ago",
        "Sales in other countries are worth more or fewer dollars than a year ago. The dollar is "
        + ", ".join(words) + ".", last, today, ECB_ZIP,
        f"Reference rates of each day. Average of the last {DAYS} days against the same days a year ago.", [
            "Countries with other currencies are left out. No free official rate is collected for them.",
            ("Part of the sales abroad is priced in dollars: 20% for most goods, half for software, data and "
            "computers, 90% for oil, metals, chips, storage and aircraft. These shares are our judgement."),
            "Costs in the same country fall and rise with the sales, so profit changes with the usual margin.",
            ("If a company does not report its sales in a country, its region or the exports of its industry "
            "stand in, with a wide range."),
            "Hedges are not counted. They delay the effect.",
            ("News of interest rates in other countries belongs here, because the exchange rate is the way "
            "we can measure how it reaches a US company. A rate decision is not the only reason for a "
            "change of the dollar.")], channels)


def material(key: str, values: pd.Series | None, today: date) -> dict | None:
    found = yearly(values, today) if values is not None else None
    if found is None or abs(found[1]) < LEAST:
        return None
    low, middle, high, end = found
    name, label, url, channels, notes, not_makers = MATERIALS[key]
    size = {"change_low": round(low, 4), "change": round(middle, 4), "change_high": round(high, 4)}
    window = f"{DAYS} days" if key == "henry_hub" else f"{MONTHS} months"
    return body(
        name, f"{label} price {word(middle)} than a year ago",
        f"The average price of the last {window} is {word(middle)} than in the same time a year ago. "
        "Those who sell it and those who buy it are touched in opposite ways.", end, today, url,
        f"Prices up to {end.date().isoformat()}. We compare the average of {window} with a year earlier.",
        [*notes, USERS], [{"type": "input_price"} | c | size | (
            {"not_makers": not_makers} if not_makers else {}) for c in channels])


def events(table: pd.DataFrame, today: date) -> list[dict]:
    rows = table.assign(date=pd.to_datetime(table["date"])).sort_values(["date", "received_at"])
    series = {k: g.groupby("date")["value"].last() for k, g in rows.groupby("series_id")}
    found = [dollar(series, today), *(material(k, series.get(k), today) for k in MATERIALS)]
    return [e for e in found if e]


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__)
    ask.add_argument("--data", type=Path, required=True)
    data = ask.parse_args().data
    found = events(pd.read_parquet(data / "series.parquet"), datetime.now(UTC).date())
    if not found:
        raise SystemExit("No series is recent enough. The old files stay.")
    folder = data / "swings"
    folder.mkdir(parents=True, exist_ok=True)
    for event in found:
        new = folder / f"{event['id']}.new"
        new.write_text(json.dumps(event, indent=1, ensure_ascii=False), encoding="utf-8")
        new.replace(folder / f"{event['id']}.json")
        print(event["title"])
    for old in folder.glob("*.json"):  # this folder is ours alone
        if old.stem not in {e["id"] for e in found}:
            old.unlink()


if __name__ == "__main__":
    main()
