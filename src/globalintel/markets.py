"""Prices, rates, macro figures and ship traffic from free official sources. See docs/markets.md.

    uv run python -m globalintel.markets collect --data DIR   # fetch, append to series.parquet
    uv run python -m globalintel.markets site --data DIR      # write site/series.json, no network

A value that a source later changes is stored again with a new received_at. Nothing is overwritten.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import time
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
from lxml import html

from globalintel.http import Client
from globalintel.store import utcnow

DATA = Path("/home/user/kgi-data/live")
FIRST = "2010-01-01"  # older values are not stored
COLUMNS = ["series_id", "date", "value", "received_at"]
SITE_DAYS, SITE_MONTHS = 400, 120
Z_LIMIT, SHIP_DROP = 3.0, -20.0  # alert rules, docs/markets.md
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


@dataclass(frozen=True)
class Series:
    id: str
    name: str
    unit: str
    group: str  # energy, currency, rates, commodity, macro, shipping
    source: str
    key: str  # what the source calls it
    freq: str = "daily"
    change: str = "percent"  # or "points", for rates and shares
    note: str = ""


@dataclass(frozen=True)
class Source:
    publisher: str
    url: str
    licence: str
    stale_days: int  # older than this and the series is marked stale
    fetch: Callable[..., Iterable[tuple[str, str, float]]] = field(repr=False, default=None)


# ---------------------------------------------------------------- the list

EIA_PAGE = "https://www.eia.gov/dnav/{}/hist/{}.htm"
ECB_ZIP = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
H15 = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15"
       "&series=bf17364827e38702b42a58cf8eaa3f78&lastobs=&from=&to=&filetype=csv"
       "&label=include&layout=seriescolumn")
# The folder name changes about once a year, when the World Bank starts a new volume.
PINK = ("https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
        "related/CMO-Historical-Data-Monthly.xlsx")
PORTWATCH = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
             "Daily_Chokepoints_Data/FeatureServer/0/query")
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
FOMC = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
ECB_CALENDAR = "https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html"
BEA_DATES = "https://apps.bea.gov/API/signup/release_dates.json"

FX = {"CNY": "Chinese yuan", "JPY": "Japanese yen", "GBP": "British pounds", "CAD": "Canadian dollars",
      "MXN": "Mexican pesos", "KRW": "South Korean won", "INR": "Indian rupees",
      "CHF": "Swiss francs", "BRL": "Brazilian reais", "TRY": "Turkish lira"}  # fmt: skip
COMMODITIES = [  # World Bank column, our id, name
    ("Copper", "copper", "Copper"), ("Aluminum", "aluminium", "Aluminium"),
    ("Iron ore, cfr spot", "iron_ore", "Iron ore"), ("Nickel", "nickel", "Nickel"),
    ("Zinc", "zinc", "Zinc"), ("Tin", "tin", "Tin"), ("Gold", "gold", "Gold"),
    ("Silver", "silver", "Silver"), ("Platinum", "platinum", "Platinum"),
    ("Wheat, US HRW", "wheat", "Wheat, US hard red winter"), ("Maize", "maize", "Maize"),
    ("Soybeans", "soybeans", "Soybeans"), ("Palm oil", "palm_oil", "Palm oil"),
    ("Rice, Thai 5%", "rice", "Rice, Thai 5%"), ("Beef", "beef", "Beef"),
    ("Sugar, world", "sugar", "Sugar, world"), ("Coffee, Arabica", "coffee", "Coffee, arabica"),
    ("Cocoa", "cocoa", "Cocoa"), ("Cotton, A Index", "cotton", "Cotton"),
    ("Rubber, TSR20", "rubber", "Rubber"), ("Urea", "urea", "Urea fertiliser"),
    ("DAP", "dap", "DAP fertiliser"), ("Potassium chloride", "potash", "Potash"),
    ("Phosphate rock", "phosphate", "Phosphate rock"), ("Coal, Australian", "coal", "Coal, Australia"),
    ("Natural gas, Europe", "gas_europe", "Natural gas, Europe"),
    ("Liquefied natural gas, Japan", "lng_japan", "Liquefied natural gas, Japan"),
]  # fmt: skip
STRAITS = {"chokepoint1": ("suez", "Suez Canal"), "chokepoint4": ("bab_el_mandeb", "Bab el-Mandeb"),
           "chokepoint6": ("hormuz", "Strait of Hormuz"), "chokepoint2": ("panama", "Panama Canal"),
           "chokepoint5": ("malacca", "Strait of Malacca"),
           "chokepoint11": ("taiwan", "Taiwan Strait"), "chokepoint3": ("bosporus", "Bosporus"),
           "chokepoint7": ("good_hope", "Cape of Good Hope"),
           "chokepoint8": ("gibraltar", "Strait of Gibraltar"),
           "chokepoint9": ("dover", "Dover Strait")}  # fmt: skip

SERIES = [
    Series("brent", "Brent crude oil", "US dollars per barrel", "energy", "eia", "pet/RBRTED"),
    Series("wti", "WTI crude oil", "US dollars per barrel", "energy", "eia", "pet/RWTCD"),
    Series("henry_hub", "US natural gas, Henry Hub", "US dollars per million Btu", "energy", "eia",
           "ng/RNGWHHDD"),
    Series("jet_fuel", "Jet fuel, US Gulf Coast", "US dollars per gallon", "energy", "eia",
           "pet/EER_EPJK_PF4_RGC_DPGD"),
    Series("diesel", "Diesel, New York Harbor", "US dollars per gallon", "energy", "eia",
           "pet/EER_EPD2DXL0_PF4_Y35NY_DPGD"),
    Series("gasoline", "Petrol, New York Harbor", "US dollars per gallon", "energy", "eia",
           "pet/EER_EPMRU_PF4_Y35NY_DPGD"),
    Series("eurusd", "Euro in US dollars", "US dollars per euro", "currency", "ecb", "USD"),
    *(Series(f"usd{c.lower()}", f"US dollar in {n}", f"{n} per US dollar", "currency", "ecb", c,
             note="Worked out from two ECB rates.") for c, n in FX.items()),
    *(Series(i, n, "percent a year", "rates", "fed", k, change="points") for i, n, k in [
        ("ust_3m", "US Treasury yield, 3 months", "RIFLGFCM03_N.B"),
        ("ust_2y", "US Treasury yield, 2 years", "RIFLGFCY02_N.B"),
        ("ust_5y", "US Treasury yield, 5 years", "RIFLGFCY05_N.B"),
        ("ust_10y", "US Treasury yield, 10 years", "RIFLGFCY10_N.B"),
        ("ust_30y", "US Treasury yield, 30 years", "RIFLGFCY30_N.B")]),
    Series("ust_10y_2y", "10-year minus 2-year US yield", "percentage points", "rates", "fed",
           "10y-2y", change="points", note="Worked out from two yields."),
    *(Series(i, n, "", "commodity", "worldbank", k, "monthly", note="Monthly average.")
      for k, i, n in COMMODITIES),
    *(Series(f"ships_{i}", f"Ships through {n}", "ships a day", "shipping", "portwatch",
             f"{k}/n_total") for k, (i, n) in STRAITS.items()),
    *(Series(f"tankers_{STRAITS[k][0]}", f"Tankers through {STRAITS[k][1]}", "ships a day",
             "shipping", "portwatch", f"{k}/n_tanker")
      for k in ("chokepoint6", "chokepoint4", "chokepoint1")),
    Series("us_cpi", "US consumer prices", "index, 1982-84 = 100", "macro", "bls", "CUSR0000SA0",
           "monthly"),
    Series("us_core_cpi", "US consumer prices without food and energy", "index, 1982-84 = 100",
           "macro", "bls", "CUSR0000SA0L1E", "monthly"),
    Series("us_unemployment", "US unemployment rate", "percent", "macro", "bls", "LNS14000000",
           "monthly", "points"),
    Series("us_payrolls", "US jobs outside farming", "thousands", "macro", "bls", "CES0000000001",
           "monthly"),
]  # fmt: skip


def of(source: str) -> list[Series]:
    return [s for s in SERIES if s.source == source]


# ---------------------------------------------------------------- sources


def parse_eia(page: str) -> list[tuple[str, float]]:
    """A history page: one row per week, Monday to Friday, starting '2026 Dec-14 to Dec-18'."""
    out = []
    for row in html.fromstring(page).iter("tr"):
        cells = [c.text_content().replace("\xa0", " ").strip() for c in row.iterchildren("td")]
        head = re.match(r"(\d{4}) ([A-Z][a-z]{2})- ?(\d+) to ", cells[0]) if cells else None
        if not head or len(cells) != 6:
            continue
        monday = datetime.strptime(" ".join(head.groups()), "%Y %b %d").date()
        for n, cell in enumerate(cells[1:]):
            if re.fullmatch(r"-?[\d,]*\.?\d+", cell):
                out.append(((monday + timedelta(n)).isoformat(), float(cell.replace(",", ""))))
    if not out:
        raise ValueError("no prices found on the EIA page")
    return out


def fetch_eia(client: Client, _first: bool):
    for s in of("eia"):
        folder, name = s.key.split("/")
        for day, value in parse_eia(client.get(EIA_PAGE.format(folder, name)).text):
            yield s.id, day, value


def parse_ecb(text: str):
    for row in csv.DictReader(io.StringIO(text)):
        rates = {k.strip(): float(v) for k, v in row.items()
                 if k and v and re.fullmatch(r"[\d.]+", v.strip())}
        if "USD" not in rates:
            continue
        day = row["Date"].strip()
        yield "eurusd", day, rates["USD"]
        for code in FX:
            if code in rates:
                yield f"usd{code.lower()}", day, round(rates[code] / rates["USD"], 6)


def fetch_ecb(client: Client, _first: bool):
    with zipfile.ZipFile(io.BytesIO(client.get(ECB_ZIP).content)) as archive:
        yield from parse_ecb(archive.read(archive.namelist()[0]).decode())


def parse_h15(text: str):
    rows = list(csv.reader(io.StringIO(text)))
    head = next(r for r in rows if r and r[0] == "Time Period")
    place = {s.id: head.index(s.key) for s in of("fed") if s.key in head}
    for row in rows[rows.index(head) + 1 :]:
        got = {}
        for name, at in place.items():
            if at < len(row) and re.fullmatch(r"-?\d*\.?\d+", row[at]):
                got[name] = float(row[at])
                yield name, row[0], got[name]
        if {"ust_10y", "ust_2y"} <= got.keys():
            yield "ust_10y_2y", row[0], round(got["ust_10y"] - got["ust_2y"], 2)


def fetch_fed(client: Client, _first: bool):
    yield from parse_h15(client.get(H15).text)


def clean(label) -> str:
    return re.sub(r"\s*\*+\s*$", "", str(label or "")).strip()


def parse_pink(content: bytes):
    """Returns the values and the units, which the sheet states under each name."""
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    rows = list(book["Monthly Prices"].iter_rows(values_only=True))
    top = next(i for i, r in enumerate(rows) if "Copper" in map(clean, r))
    place = {clean(c): n for n, c in enumerate(rows[top])}
    values = []
    for s in of("worldbank"):
        at = place[s.key]  # a renamed column must fail loudly
        for row in rows[top + 1 :]:
            month = re.fullmatch(r"(\d{4})M(\d{2})", str(row[0]))
            if month and isinstance(row[at], int | float):
                values.append((s.id, f"{month[1]}-{month[2]}-01", float(row[at])))
    return values, {s.id: str(rows[top + 1][place[s.key]]).strip("()") for s in of("worldbank")}


UNITS = {"$/mt": "US dollars per tonne", "$/kg": "US dollars per kg", "$/dmtu": "US dollars per tonne",
         "$/troy oz": "US dollars per troy ounce", "$/mmbtu": "US dollars per million Btu"}  # fmt: skip
COMMODITY_UNITS = {
    **dict.fromkeys(["iron_ore", "copper", "aluminium", "nickel", "zinc", "tin", "wheat", "maize",
                     "soybeans", "palm_oil", "rice", "urea", "dap", "potash", "phosphate", "coal"],
                    UNITS["$/mt"]),
    **dict.fromkeys(["gold", "silver", "platinum"], UNITS["$/troy oz"]),
    **dict.fromkeys(["beef", "sugar", "coffee", "cocoa", "cotton", "rubber"], UNITS["$/kg"]),
    **dict.fromkeys(["gas_europe", "lng_japan"], UNITS["$/mmbtu"]),
}  # fmt: skip


def fetch_worldbank(client: Client, _first: bool):
    values, units = parse_pink(client.get(PINK).content)
    for name, unit in units.items():
        if UNITS.get(unit) != COMMODITY_UNITS[name]:
            raise ValueError(f"{name}: the unit is now {unit}")
    yield from values


def fetch_portwatch(client: Client, first: bool):
    """The whole history once, then the last 120 days, because recent counts get revised."""
    start = "2019-01-01" if first else (date.today() - timedelta(120)).isoformat()
    names = ",".join(f"'{k}'" for k in STRAITS)
    wanted = {s.key: s.id for s in of("portwatch")}
    offset, waits = 0, 0
    while True:
        body = client.get(PORTWATCH, params={
            "where": f"date >= DATE '{start}' AND portid IN ({names})",
            "outFields": "date,portid,n_total,n_tanker", "orderByFields": "date,portid",
            "resultOffset": offset, "resultRecordCount": 1000, "f": "json"}).json()
        if (body.get("error") or {}).get("code") == 429 and waits < 3:
            waits += 1    # all users share one limit a minute, and the answer asks to wait 60 seconds
            time.sleep(65)
            continue
        if "features" not in body:
            raise ValueError(f"PortWatch: {body.get('error')}")
        for feature in body["features"]:
            a = feature["attributes"]
            for column in ("n_total", "n_tanker"):
                name = wanted.get(f"{a['portid']}/{column}")
                if name and a[column] is not None:
                    yield name, str(a["date"])[:10], float(a[column])
        offset += len(body["features"])
        if not body["features"] or not body.get("exceededTransferLimit"):
            return


def fetch_bls(client: Client, _first: bool):
    """No key: 25 requests a day for each address, which others may have used up."""
    for s in of("bls"):
        body = client.get(BLS + s.key).json()
        if body.get("status") != "REQUEST_SUCCEEDED" or not body["Results"].get("series"):
            raise ValueError("BLS: " + "; ".join(body.get("message", [])))
        for row in body["Results"]["series"][0]["data"]:
            if re.fullmatch(r"M(0[1-9]|1[0-2])", row["period"]) and row["value"] != "-":
                yield s.id, f"{row['year']}-{row['period'][1:]}-01", float(row["value"])


SOURCES = {
    "eia": Source("US Energy Information Administration", "https://www.eia.gov/dnav/pet/hist/RBRTED.htm",
                  "US government work, free to reuse with credit.", 10, fetch_eia),
    "ecb": Source("European Central Bank", ECB_ZIP,
                  "Free to reuse with credit to the ECB. Reference rates, not for trading.", 6,
                  fetch_ecb),
    "fed": Source("US Federal Reserve, H.15", "https://www.federalreserve.gov/releases/h15/",
                  "US government work, free to reuse with credit.", 7, fetch_fed),
    "worldbank": Source("World Bank, Pink Sheet", PINK,
                        "The file states no licence. World Bank data is normally CC BY 4.0; some "
                        "prices come from third parties. Credit the World Bank.", 75,
                        fetch_worldbank),
    "portwatch": Source("IMF PortWatch and UN Global Platform", "https://portwatch.imf.org",
                        "IMF statistical data: free to reuse with credit (IMF terms of use).", 16,
                        fetch_portwatch),
    "bls": Source("US Bureau of Labor Statistics", "https://www.bls.gov/data/",
                  "US government work, free to reuse with credit.", 85, fetch_bls),
}  # fmt: skip


# ---------------------------------------------------------------- calendar


def parse_fomc(page: str):
    for panel in html.fromstring(page).xpath("//div[contains(@class,'panel-default')]"):
        title = re.search(r"(\d{4}) FOMC Meetings", panel.text_content())
        if not title:
            continue
        for row in panel.xpath(".//div[contains(@class,'fomc-meeting ') or "
                               "contains(concat(' ',@class,' '),' fomc-meeting ')]"):
            month = row.xpath(".//div[contains(@class,'fomc-meeting__month')]")
            days = row.xpath(".//div[contains(@class,'fomc-meeting__date')]")
            if not month or not days:
                continue
            found = re.fullmatch(r"(\d+)(?:-(\d+))?(\*?)", days[0].text_content().strip())
            if not found:  # a cancelled meeting or a vote between meetings
                continue
            name = month[0].text_content().strip().split("/")[-1][:3]
            number = next(n for n, m in enumerate(MONTHS, 1) if m.startswith(name))
            day = date(int(title[1]), number, int(found[2] or found[1]))
            extra = " with new forecasts" if found[3] else ""
            yield {"date": day.isoformat(), "time_utc": None, "title": f"Fed rate decision{extra}",
                   "publisher": "US Federal Reserve", "url": FOMC}


def parse_ecb_calendar(page: str):
    for mark in html.fromstring(page).iter("dt"):
        text = mark.getnext().text_content() if mark.getnext() is not None else ""
        if "monetary policy meeting" in text and "non-monetary" not in text and "Day 2" in text:
            day = datetime.strptime(mark.text_content().strip(), "%d/%m/%Y").date()
            yield {"date": day.isoformat(), "time_utc": None, "title": "ECB rate decision",
                   "publisher": "European Central Bank", "url": ECB_CALENDAR}


BEA_TITLES = {"Gross Domestic Product": "US GDP",
              "Personal Income and Outlays": "US personal income, spending and PCE prices",
              "U.S. International Trade in Goods and Services": "US trade in goods and services",
              "Corporate Profits": "US corporate profits"}  # fmt: skip


def parse_bea(body: dict):
    for name, title in BEA_TITLES.items():
        for stamp in sorted(set(body[name]["release_dates"])):
            yield {"date": stamp[:10], "time_utc": stamp, "title": title,
                   "publisher": "US Bureau of Economic Analysis",
                   "url": "https://www.bea.gov/news/schedule"}


def fetch_calendar(client: Client) -> tuple[list[dict], list[dict]]:
    events, failed = [], []
    for name, job in {
        "fomc": lambda: parse_fomc(client.get(FOMC).text),
        "ecb_calendar": lambda: parse_ecb_calendar(client.get(ECB_CALENDAR).text),
        "bea_calendar": lambda: parse_bea(client.get(BEA_DATES).json()),
    }.items():
        try:
            found = list(job())
            if not found:
                raise ValueError("no dates found")
            events += found
        except Exception as error:  # noqa: BLE001  one source must not stop the others
            failed.append({"source": name, "error": f"{type(error).__name__}: {error}"[:300]})
    return sorted(events, key=lambda e: (e["date"], e["title"])), failed


# ---------------------------------------------------------------- store


def latest(table: pd.DataFrame) -> pd.DataFrame:
    """The newest version of each value."""
    return table.sort_values("received_at", kind="stable").drop_duplicates(
        ["series_id", "date"], keep="last").sort_values(["series_id", "date"], ignore_index=True)


def add(stored: pd.DataFrame, rows: list[tuple[str, str, float]], now: str) -> pd.DataFrame:
    """Append values that are new or differ from the newest stored version."""
    new = pd.DataFrame(rows, columns=COLUMNS[:3]).drop_duplicates(["series_id", "date"], keep="last")
    new = new[(new["date"] >= FIRST) & np.isfinite(new["value"])]
    if stored.empty:
        return new.assign(received_at=now)
    known = latest(stored).set_index(["series_id", "date"])["value"]
    old = known.reindex(pd.MultiIndex.from_frame(new[["series_id", "date"]])).to_numpy()
    fresh = new[~np.isclose(old, new["value"], rtol=1e-9, atol=1e-9)]
    return stored if fresh.empty else pd.concat(
        [stored, fresh.assign(received_at=now)], ignore_index=True)


def replace_file(path: Path, write: Callable[[Path], object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    write(temporary)
    os.replace(temporary, path)


def collect(data: Path, client: Client | None = None, only: list[str] | None = None) -> dict:
    client = client or Client()
    path, status_path = data / "series.parquet", data / "markets_status.json"
    table = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=COLUMNS)
    state = json.loads(status_path.read_text()) if status_path.exists() else {}
    status = state.get("sources", {})
    for name, source in SOURCES.items():
        if only and name not in only:
            continue
        now, before = utcnow(), len(table)
        entry = status.setdefault(name, {"last_success": None})
        entry |= {"last_try": now, "error": None, "added": 0}
        first = not table["series_id"].isin([s.id for s in of(name)]).any()
        try:
            rows = list(source.fetch(client, first))
            if not rows:
                raise ValueError("the source sent no values")
            table = add(table, rows, now)
            entry |= {"last_success": now, "added": len(table) - before}
        except Exception as error:  # noqa: BLE001  one source must not stop the others
            entry["error"] = f"{type(error).__name__}: {error}"[:300]
    replace_file(path, lambda p: table.to_parquet(p, index=False))
    state["sources"] = status
    if not only:
        events, failed = fetch_calendar(client)
        lost = {f["source"] for f in failed}
        kept = {"fomc": FOMC, "ecb_calendar": ECB_CALENDAR,
                "bea_calendar": "https://www.bea.gov/news/schedule"}
        events += [e for e in state.get("calendar", []) if e["url"] in {kept[n] for n in lost}]
        state |= {"calendar": sorted(events, key=lambda e: (e["date"], e["title"])),
                  "calendar_errors": failed}
    replace_file(status_path, lambda p: p.write_text(json.dumps(state, indent=1) + "\n"))
    return state


# ---------------------------------------------------------------- changes and alerts


def moves(values: pd.Series, steps: int, kind: str) -> pd.Series:
    if kind == "points":
        return values - values.shift(steps)
    before = values.shift(steps)
    return 100 * (values / before.where(before > 0) - 1)


def robust_z(change: pd.Series, steps: int, window: int, least: int) -> float | None:
    """The newest change against the `window` changes before it, by median and spread (MAD).

    Changes that share days with the newest one are left out of the comparison."""
    change = change.dropna()
    if len(change) < steps + least:
        return None
    past = change.iloc[-(window + steps) : -steps]
    middle = past.median()
    spread = 1.4826 * (past - middle).abs().median()
    if not spread > 0:
        return None
    # A price that hardly ever moved has almost no spread: more than 10 says nothing extra.
    return float(np.clip((change.iloc[-1] - middle) / spread, -10, 10))


def same_weeks(values: pd.Series, days: int = 14) -> tuple[float, float] | None:
    """Mean of the last `days` days and of the same weekdays 52 weeks earlier."""
    end = values.index[-1]
    now = values[values.index > end - pd.Timedelta(days=days)]
    past_end = end - pd.Timedelta(days=364)
    past = values[(values.index > past_end - pd.Timedelta(days=days)) & (values.index <= past_end)]
    if len(now) < days - 3 or len(past) < days - 3 or past.mean() <= 0:
        return None
    return float(now.mean()), float(past.mean())


def plain(number: float | None, digits: int = 2) -> float | None:
    return None if number is None or not np.isfinite(number) else round(float(number), digits) + 0.0


def alerts_for(s: Series, values: pd.Series) -> list[dict]:
    out = []
    base = {"series_id": s.id, "name": s.name, "as_of": values.index[-1].date().isoformat()}
    if s.group == "shipping":
        pair = same_weeks(values)
        if pair:
            change = 100 * (pair[0] / pair[1] - 1)
            if change <= SHIP_DROP:
                out.append(base | {
                    "kind": "ships_down", "days": 14, "change": plain(change, 1),
                    "change_unit": "percent", "z": None,
                    "text": f"{s.name}: {pair[0]:.0f} a day in the last two weeks, against "
                            f"{pair[1]:.0f} in the same weeks last year ({change:.0f}%)."})
        return out
    monthly = s.freq == "monthly"
    for steps in (1, 3) if monthly else (5, 20):
        change = moves(values, steps, s.change)
        z = robust_z(change, steps, *((60, 36) if monthly else (504, 250)))
        if z is None or abs(z) < Z_LIMIT or not np.isfinite(change.iloc[-1]):
            continue
        size = change.iloc[-1]
        word = "rose" if size > 0 else "fell"
        amount = f"{abs(size):.1f}%" if s.change == "percent" else f"{abs(size):.2f} points"
        span = (f"{steps} month{'s' if steps > 1 else ''}" if monthly else f"{steps} working days")
        out.append(base | {
            "kind": "unusual_move", "days": None if monthly else steps,
            "months": steps if monthly else None, "change": plain(size),
            "change_unit": s.change, "z": plain(z, 1),
            "text": f"{s.name} {word} {amount} in {span}. That is unusual against its last "
                    f"{'five' if monthly else 'two'} years."})
    return out


# ---------------------------------------------------------------- what the interface reads


def series_record(s: Series, values: pd.Series, status: dict, today: date) -> dict:
    source, monthly = SOURCES[s.source], s.freq == "monthly"
    last = values.index[-1].date()
    start = values.index[-1] - (pd.DateOffset(months=SITE_MONTHS) if monthly
                                else pd.Timedelta(days=SITE_DAYS))
    shown = values[values.index > start]
    record = {
        "series_id": s.id, "name": s.name, "group": s.group,
        "unit": s.unit or COMMODITY_UNITS[s.id], "frequency": s.freq,
        "evidence_class": "fact", "source": source.publisher, "licence": source.licence,
        "note": s.note or None, "latest_date": last.isoformat(), "latest": plain(values.iloc[-1], 4),
        "change_unit": s.change, "change_steps": "months" if monthly else "observations",
        "changes": {str(k): plain(moves(values, k, s.change).iloc[-1])
                    for k in ((1, 3, 12) if monthly else (1, 5, 20))},
        "stale": (today - last).days > source.stale_days,
        "points": [[d.date().isoformat(), plain(v, 4)] for d, v in shown.items()],
        "sources": [{"url": EIA_PAGE.format(*s.key.split("/")) if s.source == "eia" else source.url,
                     "publisher": source.publisher, "title": s.name, "published_at": None,
                     "retrieved_at": status.get("last_success"), "official": True,
                     "language": "en"}],
    }
    if s.group == "shipping":
        pair = same_weeks(values)
        record["two_week_mean"] = plain(pair[0], 1) if pair else None
        record["same_weeks_last_year"] = plain(pair[1], 1) if pair else None
        record["year_change_percent"] = plain(100 * (pair[0] / pair[1] - 1), 1) if pair else None
    return record


def site(data: Path, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    table = latest(pd.read_parquet(data / "series.parquet"))
    state = json.loads((data / "markets_status.json").read_text())
    groups = {k: pd.Series(g["value"].to_numpy(), index=pd.to_datetime(g["date"]))
              for k, g in table.groupby("series_id")}
    records, alerts = [], []
    for s in SERIES:
        if s.id not in groups:
            continue
        record = series_record(s, groups[s.id], state["sources"].get(s.source, {}), today)
        records.append(record)
        if not record["stale"]:  # an old move is not news
            alerts += [a | {"sources": record["sources"]} for a in alerts_for(s, groups[s.id])]
    order = {"ships_down": 0, "unusual_move": 1}
    alerts.sort(key=lambda a: (order[a["kind"]], -abs(a["z"] or a["change"])))
    calendar = [e for e in state.get("calendar", [])
                if today.isoformat() <= e["date"] <= (today + timedelta(120)).isoformat()]
    out = {
        "generated_at": utcnow(), "series": records, "alerts": alerts,
        "alert_rule": "A 5 or 20 day move at least 3 robust standard deviations from the middle "
                      "of the last two years (monthly series: 1 or 3 months, five years). Ships: "
                      "last two weeks at least 20% below the same weeks last year.",
        "missing": [{"series_id": s.id, "name": s.name,
                     "error": state["sources"].get(s.source, {}).get("error")}
                    for s in SERIES if s.id not in groups],
        "calendar": calendar,
        "calendar_note": "US jobs and inflation dates are missing: the BLS schedule page cannot be "
                         "reached from here.",
        "calendar_errors": state.get("calendar_errors", []),
        "source_status": state["sources"],
    }
    replace_file(data / "site/series.json", lambda p: p.write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="globalintel.markets")
    parser.add_argument("command", choices=["collect", "site"])
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--only", nargs="*", choices=list(SOURCES))
    args = parser.parse_args()
    if args.command == "collect":
        state = collect(args.data, only=args.only)
        for name, entry in state["sources"].items():
            print(f"{name}: {entry['error'] or 'ok, {} added'.format(entry['added'])}")
        for entry in state.get("calendar_errors", []):
            print(f"{entry['source']}: {entry['error']}")
    else:
        out = site(args.data)
        for r in out["series"]:
            print(f"{r['series_id']:<18}{r['latest_date']}{r['latest']:>12} "
                  f"{'STALE ' if r['stale'] else ''}{list(r['changes'].values())}")
        print("\n".join(a["text"] + f" z={a['z']}" for a in out["alerts"]))


if __name__ == "__main__":
    main()
