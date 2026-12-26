"""Relations between countries: trade, sanctions, blocs and what the press reports about them.

    python -m globalintel.geopolitics collect --data DIR   # GDELT day files to country-pair totals
    python -m globalintel.geopolitics build --data DIR     # writes DIR/site/relations.json

GDELT is a machine reading of news. It says what is reported, not what happened.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import time
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import openpyxl
import pandas as pd

from .http import Client
from .store import utcnow

GDELT = "https://data.gdeltproject.org/events"
FULL_FROM = date(2024, 1, 1)  # every day from here on
SAMPLE_FROM = date(2021, 1, 1)  # before that every third day, which visits all weekdays equally
MAX_AGE = 7  # days between the event date and the file date; older ones are mostly date errors

SCHEMA = """
CREATE TABLE IF NOT EXISTS day (
    day TEXT PRIMARY KEY, status TEXT NOT NULL, retrieved_at TEXT NOT NULL,
    events INTEGER, stories INTEGER, balance REAL);
CREATE TABLE IF NOT EXISTS pair_day (
    day TEXT NOT NULL, a TEXT NOT NULL, b TEXT NOT NULL,
    events INTEGER NOT NULL,
    q1 INTEGER NOT NULL, q2 INTEGER NOT NULL, q3 INTEGER NOT NULL, q4 INTEGER NOT NULL,
    stories INTEGER NOT NULL,      -- distinct source addresses
    balance REAL NOT NULL,         -- sum over stories of cooperative minus conflict share
    conflict INTEGER NOT NULL,     -- stories with at least one material conflict event
    articles INTEGER NOT NULL,     -- GDELT NumArticles, summed
    tone REAL NOT NULL,            -- AvgTone times NumArticles, summed
    PRIMARY KEY (day, a, b)) WITHOUT ROWID;
"""


def database(data: Path) -> sqlite3.Connection:
    folder = data / "relations"
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "gdelt_pairs.db")
    db.executescript(SCHEMA)
    return db


def wanted_days(last: date) -> list[date]:
    """Every third day in the sample years, then every day. Newest first."""
    days, day = [], SAMPLE_FROM
    while day <= last:
        days.append(day)
        day = min(day + timedelta(3), FULL_FROM) if day < FULL_FROM else day + timedelta(1)
    return days[::-1]


def aggregate(lines, day: date) -> tuple[dict, list[tuple]]:
    """Country-pair totals of one GDELT 1.0 file. Pairs are unordered, GDELT three-letter codes."""
    pairs: dict[tuple, list] = defaultdict(lambda: [0] * 7 + [defaultdict(lambda: [0, 0, 0])])
    events = 0
    for line in lines:
        row = line.rstrip("\n").split("\t")
        if len(row) < 58:
            continue
        a, b = row[7], row[17]
        if not a or not b or a == b:
            continue
        try:
            happened = date(int(row[1][:4]), int(row[1][4:6]), int(row[1][6:8]))
            quad, articles, tone = int(row[29]), int(row[33]), float(row[34])
        except ValueError:
            continue
        if not 0 <= (day - happened).days <= MAX_AGE or not 1 <= quad <= 4:
            continue
        events += 1
        cell = pairs[(a, b) if a < b else (b, a)]
        cell[0] += 1
        cell[quad] += 1
        cell[5] += articles
        cell[6] += tone * articles
        story = cell[7][row[57]]
        story[0] += 1
        story[1] += 1 if quad <= 2 else -1
        story[2] |= quad == 4
    rows = []
    for (a, b), (n, q1, q2, q3, q4, articles, tone, stories) in sorted(pairs.items()):
        balance = sum(s[1] / s[0] for s in stories.values())
        conflict = sum(s[2] for s in stories.values())
        rows.append((day.isoformat(), a, b, n, q1, q2, q3, q4, len(stories), round(balance, 4),
                     conflict, articles, round(tone, 2)))
    total = {"events": events, "stories": sum(r[8] for r in rows),
             "balance": round(sum(r[9] for r in rows), 4)}
    return total, rows


def checksums(client: Client) -> dict[str, str]:
    text = client.get(f"{GDELT}/md5sums").text
    return {name: md5 for md5, name in (x.split() for x in text.splitlines() if len(x.split()) == 2)}


def collect(data: Path, last: date | None = None, client: Client | None = None) -> dict:
    """Fetch the day files we do not have. One at a time, only totals are kept."""
    client = client or Client(spacing=0.4)
    db = database(data)
    last = last or date.fromisoformat(utcnow()[:10]) - timedelta(days=1)
    old = (last - timedelta(days=30)).isoformat()  # a broken old file is not asked for again
    have = {d for d, status in db.execute("SELECT day, status FROM day")
            if status == "ok" or (status == "failed" and d < old)}
    published = checksums(client)
    result = {"added": 0, "missing": [], "failed": []}
    for day in wanted_days(last):
        key = day.isoformat()
        if key in have:
            continue
        name = f"{day:%Y%m%d}.export.CSV.zip"
        if name not in published:
            result["missing"].append(key)
            with db:
                db.execute("INSERT OR IGNORE INTO day VALUES (?,?,?,NULL,NULL,NULL)",
                           (key, "missing", utcnow()))
            continue
        try:
            body = client.get(f"{GDELT}/{name}").content
            if hashlib.md5(body).hexdigest() != published[name]:
                raise ValueError("checksum differs")
            with zipfile.ZipFile(io.BytesIO(body)) as z, z.open(z.namelist()[0]) as f:
                total, rows = aggregate(io.TextIOWrapper(f, "utf-8", errors="replace"), day)
        except (httpx.HTTPError, ValueError, zipfile.BadZipFile) as exc:
            result["failed"].append(f"{key}: {type(exc).__name__} {str(exc).splitlines()[0]}")
            with db:
                db.execute("INSERT OR REPLACE INTO day VALUES (?,?,?,NULL,NULL,NULL)",
                           (key, "failed", utcnow()))
            continue
        with db:
            db.executemany(f"INSERT OR REPLACE INTO pair_day VALUES ({','.join('?' * 13)})", rows)
            db.execute("INSERT OR REPLACE INTO day VALUES (?,?,?,?,?,?)",
                       (key, "ok", utcnow(), total["events"], total["stories"], total["balance"]))
        result["added"] += 1
    db.close()
    return result


# ---------------------------------------------------------------- countries

# ISO2: name, GDELT code, other names used by the USGS and OFAC files
COUNTRIES = {
    "US": ("United States", "USA"), "CN": ("China", "CHN"), "CA": ("Canada", "CAN"),
    "MX": ("Mexico", "MEX"), "JP": ("Japan", "JPN"), "DE": ("Germany", "DEU"),
    "KR": ("South Korea", "KOR", "Korea, Republic of", "Korea, South"), "TW": ("Taiwan", "TWN"),
    "VN": ("Vietnam", "VNM"), "IN": ("India", "IND"), "IE": ("Ireland", "IRL"),
    "GB": ("United Kingdom", "GBR"), "FR": ("France", "FRA"), "IT": ("Italy", "ITA"),
    "CH": ("Switzerland", "CHE"), "NL": ("Netherlands", "NLD"), "ES": ("Spain", "ESP"),
    "BE": ("Belgium", "BEL"), "SE": ("Sweden", "SWE"), "NO": ("Norway", "NOR"),
    "DK": ("Denmark", "DNK"), "PL": ("Poland", "POL"), "HU": ("Hungary", "HUN"),
    "RO": ("Romania", "ROM"), "GR": ("Greece", "GRC"), "TR": ("Turkey", "TUR"),
    "RU": ("Russia", "RUS"), "UA": ("Ukraine", "UKR"), "KZ": ("Kazakhstan", "KAZ"),
    "AZ": ("Azerbaijan", "AZE"), "AM": ("Armenia", "ARM"), "IL": ("Israel", "ISR"),
    "IR": ("Iran", "IRN"), "IQ": ("Iraq", "IRQ"), "SA": ("Saudi Arabia", "SAU"),
    "AE": ("United Arab Emirates", "ARE"), "QA": ("Qatar", "QAT"), "KW": ("Kuwait", "KWT"),
    "OM": ("Oman", "OMN"), "BH": ("Bahrain", "BHR"), "LB": ("Lebanon", "LBN"),
    "SY": ("Syria", "SYR"), "YE": ("Yemen", "YEM"),
    "PS": ("Palestinian territories", "PSE", "West Bank", "Region: Gaza", "Palestinian"),
    "EG": ("Egypt", "EGY"), "MA": ("Morocco", "MAR"), "ZA": ("South Africa", "ZAF"),
    "NG": ("Nigeria", "NGA"), "DZ": ("Algeria", "DZA"), "LY": ("Libya", "LBY"),
    "CD": ("DR Congo", "COD", "Congo (Kinshasa)", "Congo, Democratic Republic of the"),
    "AU": ("Australia", "AUS"), "NZ": ("New Zealand", "NZL"), "ID": ("Indonesia", "IDN"),
    "MY": ("Malaysia", "MYS"), "TH": ("Thailand", "THA"), "SG": ("Singapore", "SGP"),
    "PH": ("Philippines", "PHL"), "KH": ("Cambodia", "KHM"), "BD": ("Bangladesh", "BGD"),
    "PK": ("Pakistan", "PAK"), "AF": ("Afghanistan", "AFG"),
    "KP": ("North Korea", "PRK", "Korea, North"), "BR": ("Brazil", "BRA"),
    "AR": ("Argentina", "ARG"), "CL": ("Chile", "CHL"), "PE": ("Peru", "PER"),
    "CO": ("Colombia", "COL"), "VE": ("Venezuela", "VEN"), "CU": ("Cuba", "CUB"),
    "PA": ("Panama", "PAN"),
}
EU_MEMBERS = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV",
    "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"}
CODE = {v[1]: k for k, v in COUNTRIES.items()} | {"EUR": "EU"}
ALIAS = {name: k for k, v in COUNTRIES.items() for name in (v[0], *v[2:])}
NAME = {k: v[0] for k, v in COUNTRIES.items()} | {"EU": "European Union"}

# Minerals shown, as (USGS commodity, start of USGS detail, label)
MINERALS = [
    ("Aluminum", "Smelter production", "aluminium (smelters)"),
    ("Antimony", "Mine production", "antimony (mines)"),
    ("Bauxite", "Bauxite, mine production", "bauxite (mines)"),
    ("Chromium", "Mine production", "chromium (mines)"),
    ("Cobalt", "Mine production", "cobalt (mines)"),
    ("Copper", "Mine production", "copper (mines)"),
    ("Copper", "Refinery production", "copper (refined)"),
    ("Fluorspar", "Mine production", "fluorspar (mines)"),
    ("Gallium", "Primary production", "gallium (primary)"),
    ("Gold", "Mine production", "gold (mines)"),
    ("Graphite (Natural)", "Mine production", "graphite (mines)"),
    ("Helium", "Helium Production", "helium"),
    ("Neon", "Rare gases production", "neon"),
    ("Indium", "Refinery production", "indium (refined)"),
    ("Iron And Steel", "Raw steel", "steel"),
    ("Iron Ore", "Mine production: Usable ore", "iron ore (mines)"),
    ("Lead", "Mine production", "lead (mines)"),
    ("Lithium", "Mine production", "lithium (mines)"),
    ("Magnesium Metal", "Smelter production", "magnesium (smelters)"),
    ("Manganese", "Mine production", "manganese (mines)"),
    ("Molybdenum", "Mine production", "molybdenum (mines)"),
    ("Nickel", "Mine production", "nickel (mines)"),
    ("Niobium (Columbium)", "Mine production", "niobium (mines)"),
    ("Nitrogen (Fixed)—Ammonia", "Plant production", "ammonia"),
    ("Palladium", "Mine production: Palladium", "palladium (mines)"),
    ("Platinum", "Mine production: Platinum", "platinum (mines)"),
    ("Phosphate Rock", "Mine production", "phosphate rock (mines)"),
    ("Potash", "Mine production", "potash (mines)"),
    ("Rare Earths", "Mine production", "rare earths (mines)"),
    ("Silicon", "Silicon metal", "silicon metal"),
    ("Silver", "Mine production", "silver (mines)"),
    ("Tin", "Mine production", "tin (mines)"),
    ("Titanium Sponge Metal", "Titanium sponge metal production", "titanium sponge"),
    ("Tungsten", "Mine production", "tungsten (mines)"),
    ("Vanadium", "Mine production", "vanadium (mines)"),
    ("Zinc", "Mine production", "zinc (mines)"),
]

USGS = ("https://raw.githubusercontent.com/datasets/world-mineral-production/main/data/"
        "mineral-statistics.csv")
STEO = "https://www.eia.gov/outlooks/steo/xls/STEO_m.xlsx"


def source(url, publisher, title, published=None, retrieved=None, official=True) -> dict:
    return {"url": url, "publisher": publisher, "title": title, "published_at": published,
            "retrieved_at": retrieved, "official": official, "language": "en"}


def iso_time(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")


def fetch_references(data: Path, client: Client) -> list[str]:
    """USGS minerals (yearly edition) and the EIA outlook (monthly). A failure keeps the old file."""
    failed = []
    for name, url, days in (("usgs_minerals.csv", USGS, 30), ("eia_steo.xlsx", STEO, 5)):
        path = data / "relations" / name
        if path.exists() and time.time() - path.stat().st_mtime < days * 86400:
            continue
        try:
            path.write_bytes(client.get(url).content)
        except httpx.HTTPError as exc:
            failed.append(f"{name}: {type(exc).__name__} {exc}")
    return failed


def minerals(path: Path) -> dict[str, list[dict]]:
    """Share of world output in 2025 where a country makes at least 5 percent."""
    with path.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f)
                if r["measure"] == "Production" and r["year"] == "2025" and r["value"]]
    out = defaultdict(list)
    for commodity, start, label in MINERALS:
        part = [r for r in rows if r["commodity"] == commodity and r["detail"].startswith(start)]
        world = [float(r["value"]) for r in part if r["country"] == "World total"]
        if not world or world[0] <= 0:
            continue
        ranked = sorted((r for r in part if r["country"] not in ("World total", "Other countries")),
                        key=lambda r: -float(r["value"]))
        for rank, r in enumerate(ranked, 1):
            share = float(r["value"]) / world[0]
            if r["country"] in ALIAS and share >= 0.05:
                out[ALIAS[r["country"]]].append({
                    "resource": label, "share": round(share, 3), "rank": rank, "year": 2025,
                    "source": "usgs"})
    return out


def oil(path: Path) -> dict[str, dict]:
    """Oil and other liquids by country: 2025 average and the last month before the forecast."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    found, forecast = {}, None
    for sheet in ("3btab", "3ctab"):  # 3c last: it also has the world total and OPEC
        rows = [list(r) for r in book[sheet].iter_rows(max_row=45, values_only=True)]
        forecast = datetime.strptime(str(rows[3][0]).strip(), "%A, %B %d, %Y").date()
        months, year = [], None
        for y, m in zip(rows[2], rows[3], strict=True):
            year = int(y) if isinstance(y, (int, float)) else year
            months.append((year, m) if year else None)
        last = forecast.replace(day=1) - timedelta(days=1)
        for r in rows[5:]:
            values = {m: v for m, v in zip(months, r, strict=True)
                      if m and isinstance(v, (int, float))}
            name = str(r[1]).strip()
            y2025 = [v for (y, _), v in values.items() if y == 2025]
            now = values.get((last.year, f"{last:%b}"))
            if len(y2025) == 12 and now is not None:
                found[name] = (sum(y2025) / 12, now)
    world = found["World total"]
    return {"as_of": f"{last:%Y-%m}", "edition": forecast.isoformat(), "countries": {
        ALIAS[n]: {"mbd_2025": round(a, 2), "share_2025": round(a / world[0], 3),
                   "mbd_latest": round(b, 2), "share_latest": round(b / world[1], 3)}
        for n, (a, b) in found.items() if n in ALIAS and a / world[0] >= 0.005}}


# ---------------------------------------------------------------- trade and sanctions

BACI_DAY = "2026-01-20T00:00:00Z"  # edition 202601, when the raw file is not on this machine


def baci(base: Path, cache: Path) -> pd.DataFrame:
    """Goods trade 2024 between all countries, million dollars. The big file is read once."""
    if not cache.exists():
        codes = pd.read_csv(base / "io" / "country_codes_V202601.csv", keep_default_na=False)
        iso = dict(zip(codes["country_code"], codes["country_iso2"], strict=True)) | {490: "TW"}
        total = None
        for part in pd.read_csv(base / "io" / "BACI_HS22_Y2024_V202601.csv",
                                usecols=["i", "j", "v"], chunksize=2_000_000):
            s = part.groupby(["i", "j"])["v"].sum()
            total = s if total is None else total.add(s, fill_value=0)
        flows = total.reset_index()
        flows["from"], flows["to"] = flows["i"].map(iso), flows["j"].map(iso)
        flows["usd_m"] = (flows["v"] / 1000).round(3)
        flows[["from", "to", "usd_m"]].to_csv(cache, index=False)
    return pd.read_csv(cache, keep_default_na=False)


class Trade:
    def __init__(self, flows: pd.DataFrame) -> None:
        self.flow = {(a, b): v for a, b, v in flows.itertuples(index=False)}
        self.out = flows.groupby("from")["usd_m"].sum().to_dict()
        self.into = flows.groupby("to")["usd_m"].sum().to_dict()
        eu = EU_MEMBERS
        for (a, b), v in list(self.flow.items()):  # the EU as one trader, without inner trade
            if (a in eu) != (b in eu):
                key = ("EU", b) if a in eu else (a, "EU")
                self.flow[key] = self.flow.get(key, 0) + v
                side = self.out if a in eu else self.into
                side["EU"] = side.get("EU", 0) + v

    def pair(self, a: str, b: str) -> dict:
        ab, ba = self.flow.get((a, b), 0.0), self.flow.get((b, a), 0.0)

        def share(v, total):
            return round(v / total, 4) if total else None

        weight = {c: share(ab + ba, self.out.get(c, 0) + self.into.get(c, 0)) for c in (a, b)}
        return {"year": 2024, "a_to_b_usd_m": round(ab), "b_to_a_usd_m": round(ba),
                "a_exports_share": share(ab, self.out.get(a)),
                "b_exports_share": share(ba, self.out.get(b)),
                "a_trade_share": weight[a], "b_trade_share": weight[b]}


def us_trade(folder: Path) -> dict[str, dict]:
    table = pd.read_parquet(folder / "trade.parquet")
    names = json.loads((folder / "names.json").read_text())
    total = table[["imports", "exports"]].sum()
    out = {}
    for country, rows in table.groupby("country"):
        goods = rows.groupby("commodity")[["imports", "exports"]].sum()
        entry = {"year": 2024}
        for side in ("imports", "exports"):
            value = goods[side].sum()
            top = goods[side].nlargest(5)
            entry[side] = {
                "usd_m": round(value), "share_of_us_total": round(value / total[side], 4),
                "top": [{"good": names.get(k, k).removesuffix(" manufacturing"), "usd_m": round(v),
                         "share_of_us_total_of_this_good": round(v / whole, 3) if whole else None}
                        for k, v in top.items() if v >= 1
                        for whole in [table.loc[table["commodity"] == k, side].sum()]]}
        out[country] = entry
    return out


def sanctions(events: Path) -> dict:
    """Listed names with an address, nationality, citizenship or flag of the country."""
    db = sqlite3.connect(f"file:{events}?mode=ro", uri=True)
    now, entity = Counter(), Counter()
    seen = None
    for payload, received in db.execute(
            "SELECT payload, received_at FROM document d WHERE source='screening_list' AND version="
            "(SELECT max(version) FROM document WHERE source=d.source AND source_key=d.source_key)"):
        p = json.loads(payload)
        seen = max(seen or "", received)
        where = set(re.findall(r", ([A-Z]{2})(?=;|$)", p.get("addresses") or ""))
        for field in ("nationalities", "citizenships"):
            where |= set(re.findall(r"\b[A-Z]{2}\b", p.get(field) or ""))
        where.add(ALIAS.get(p.get("vessel_flag") or ""))
        book = now if "Treasury" in p["source"] else entity if "(EL)" in p["source"] else None
        if book is not None:
            book.update(w for w in where if w)
    last = db.execute("SELECT max(published_at) FROM document WHERE source='ofac_change'"
                      ).fetchone()[0]
    end = date.fromisoformat(last[:10])
    start = end - timedelta(days=365)
    added, removed = Counter(), Counter()
    for (payload,) in db.execute("SELECT payload FROM document WHERE source='ofac_change'"
                                 " AND published_at > ?", (start.isoformat(),)):
        p = json.loads(payload)
        if p["action"] not in ("add", "remove"):
            continue
        where = {a.get("country") for a in p["addresses"]}
        where |= {f.get("value") for f in p["features"] if f.get("type") in
                  ("Nationality Country", "Citizenship Country", "Vessel Flag")}
        (added if p["action"] == "add" else removed).update(
            {ALIAS[w] for w in where if w in ALIAS})
    db.close()
    return {"from": start.isoformat(), "to": end.isoformat(), "retrieved_at": seen, "countries": {
        c: {"ofac_names": now[c], "entity_list_names": entity[c], "ofac_added_12m": added[c],
            "ofac_removed_12m": removed[c], "ofac_net_12m": added[c] - removed[c]}
        for c in COUNTRIES}}


# ---------------------------------------------------------------- what the press reports

WINDOW, MIN_HISTORY, RECENT = 24, 12, 3
FLAG = 2.0  # a month stands out
STATUS = 1.0  # three months on average stand out


def monthly(db: sqlite3.Connection) -> tuple[pd.DataFrame, pd.DataFrame]:
    """World totals per month, and one row per pair and month. Months with few days are dropped."""
    world = pd.read_sql("SELECT substr(day,1,7) month, count(*) days, sum(stories) stories,"
                        " sum(balance) balance FROM day WHERE status='ok' GROUP BY 1", db)
    conflict = pd.read_sql("SELECT substr(day,1,7) month, sum(conflict) conflict FROM pair_day"
                           " GROUP BY 1", db)
    world = world.merge(conflict, on="month").set_index("month")
    full = [pd.Period(m).days_in_month / (1 if m >= f"{FULL_FROM:%Y-%m}" else 3)
            for m in world.index]
    world["complete"] = world["days"] >= 0.6 * np.array(full)
    pairs = pd.read_sql("SELECT substr(day,1,7) month, a, b, sum(events) events, sum(stories)"
                        " stories, sum(balance) balance, sum(conflict) conflict, sum(articles)"
                        " articles, sum(tone) tone FROM pair_day GROUP BY 1,2,3", db)
    pairs = pairs[pairs["a"].isin(CODE) & pairs["b"].isin(CODE)]
    pairs["pair"] = ["-".join(sorted((CODE[a], CODE[b])))
                     for a, b in zip(pairs["a"], pairs["b"], strict=True)]
    return world, pairs


def pair_series(rows: pd.DataFrame, world: pd.DataFrame) -> pd.DataFrame:
    """Balance, load and counts of one pair on the calendar of complete months."""
    cal = world[world["complete"]]
    s = rows.set_index("month").reindex(cal.index)[
        ["stories", "balance", "conflict", "articles", "tone"]].fillna(0.0)
    out = pd.DataFrame(index=cal.index)
    out["stories"] = s["stories"]
    out["conflict"] = s["conflict"]
    out["days"] = cal["days"]
    out["articles"] = s["articles"] / cal["days"]
    n = s["stories"].where(s["stories"] > 0)
    out["balance"] = s["balance"] / n
    out["relative"] = out["balance"] - cal["balance"] / cal["stories"]
    out["load"] = 1e4 * s["conflict"] / cal["stories"]
    out["share"] = 1e4 * s["stories"] / cal["stories"]
    out["tone"] = s["tone"] / s["articles"].where(s["articles"] > 0)
    return out


def robust_z(value: float, history: np.ndarray, floor: float) -> float:
    history = history[~np.isnan(history)]
    if len(history) < MIN_HISTORY or np.isnan(value):
        return float("nan")
    middle = np.median(history)
    spread = 1.4826 * np.median(np.abs(history - middle))
    return float((value - middle) / max(spread, floor))


def z_scores(s: pd.DataFrame, at: int, end: int) -> tuple[float, float, float, float]:
    """Month `at` against the months before `end`: minus balance, log load, attention, articles.

    Attention is the share of all stories. Articles is the raw count, the baseline of the check.
    """
    start = max(0, end - WINDOW)
    row = s.iloc[at]
    past = s.iloc[start:end]
    zb = robust_z(-row["relative"], -past["relative"].to_numpy(),
                  max(0.05, 1 / np.sqrt(max(row["stories"], 1))))
    zl = robust_z(np.log(row["load"] + 0.5), np.log(past["load"].to_numpy() + 0.5),
                  max(0.2, 1 / np.sqrt(row["conflict"] + 1)))
    za = robust_z(np.log(row["articles"] + 1), np.log(past["articles"].to_numpy() + 1), 0.2)
    zs = robust_z(np.log(row["share"] + 0.5), np.log(past["share"].to_numpy() + 0.5),
                  max(0.2, 1 / np.sqrt(row["stories"] + 1)))
    return zb, zl, zs, za


def add_strain(s: pd.DataFrame) -> pd.DataFrame:
    """Compare each month with the 24 before it. Only the past is used."""
    z = np.array([z_scores(s, i, i) for i in range(len(s))])
    s = s.copy()
    s["z_balance"], s["z_load"], s["z_attention"], s["z_articles"] = z.T
    s["strain"] = (s["z_balance"] + s["z_load"]) / 2
    return s


def status(s: pd.DataFrame) -> dict:
    """improving, stable or worsening: the last three months against the 24 before them."""
    n = len(s)
    recent = s.iloc[-RECENT:]
    if n < RECENT + MIN_HISTORY or recent["stories"].mean() < 20:
        return {"status": None, "strain_3m": None, "change_3m": None, "z_balance_3m": None,
                "z_load_3m": None, "attention_3m": None}
    z = np.array([z_scores(s, i, n - RECENT)[:3] for i in range(n - 2 * RECENT, n)])
    zb, zl, attention = np.nanmean(z[RECENT:], axis=0)
    strain = (zb + zl) / 2
    change = strain - np.nanmean(z[:RECENT, :2])  # against the three months before, same yardstick
    if strain >= STATUS and zb > 0 and zl > 0 and change > -STATUS:
        word = "worsening"
    elif strain <= -STATUS and zb < 0 and zl < 0 and change < STATUS:
        word = "improving"
    else:
        word = "stable"
    return {"status": word, "strain_3m": round(strain, 2), "change_3m": round(change, 2), "z_balance_3m": round(float(zb), 2),
            "z_load_3m": round(float(zl), 2), "attention_3m": round(float(attention), 2)}


def level(s: pd.DataFrame) -> str | None:
    recent = s.iloc[-RECENT:]
    n = recent["stories"].sum()
    if n < 60:
        return None
    balance = (recent["balance"] * recent["stories"]).sum() / n
    return "tense" if balance < 0.2 else "cooperative" if balance >= 0.5 else "mixed"


def change_points(s: pd.DataFrame, least: int = 3, penalty: float = 15.0) -> list[dict]:
    """Split the series where two flat lines fit much better than one, again and again."""
    ok = s["relative"].notna()
    t = s[ok]
    if len(t) < 4 * least:
        return []
    x = np.column_stack([-t["relative"], np.log(t["load"] + 0.5)])
    noise = np.array([1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2)
                      for d in np.diff(x, axis=0).T])
    x = x / np.maximum(noise, [0.05, 0.2])

    def cost(lo, hi):
        part = x[lo:hi]
        return ((part - part.mean(axis=0)) ** 2).sum()

    cuts, todo = [], [(0, len(x))]
    while todo:
        lo, hi = todo.pop()
        options = [(cost(lo, hi) - cost(lo, k) - cost(k, hi), k)
                   for k in range(lo + least, hi - least + 1)]
        if options and max(options)[0] > penalty:
            k = max(options)[1]
            cuts.append(k)
            todo += [(lo, k), (k, hi)]
    out = []
    edges = [0, *sorted(cuts), len(x)]
    for i in range(1, len(edges) - 1):
        before, after = slice(edges[i - 1], edges[i]), slice(edges[i], edges[i + 1])
        shift = (x[after].mean(axis=0) - x[before].mean(axis=0)).mean()
        out.append({"month": t.index[edges[i]], "direction": "worse" if shift > 0 else "better",
                    "balance_before": round(float(t["balance"].iloc[before].mean()), 2),
                    "balance_after": round(float(t["balance"].iloc[after].mean()), 2)})
    return out


RULE = ("Status compares the last three months with the 24 months before. Worsening: the mean of two"
        " robust z-scores (less cooperative reporting, more reports of material conflict) is 1 or"
        " more, both point the same way, and it has not fallen by 1 or more from the three months"
        " before. Improving: the mirror image, at -1 or less. Otherwise stable."
        " Stable can mean stable at a bad level, so read it with the level. It shows what is"
        " reported, not what happened, and it is not a probability. Two countries named in the same"
        " bad news count as conflict even if they are on the same side. Confidence is low unless"
        " strain is 2 or more and a change point in the last four months agrees.")


def confidence(st: dict, points: list[dict], months: list[str]) -> str | None:
    """medium: strain of 2 or more and a change point the same way in the last four months."""
    if st["status"] in (None, "stable"):
        return None
    way = "worse" if st["status"] == "worsening" else "better"
    late = [p for p in points if p["month"] in months[-4:] and p["direction"] == way]
    return "medium" if abs(st["strain_3m"]) >= FLAG and late else "low"


def choose_pairs(world, pairs, trade: Trade, must: list[str], count: int = 100) -> list[str]:
    """Known turning points, the 20 largest US traders, then the best mix of trade and stories."""
    recent = sorted(world.index)[-WINDOW:]
    stories = pairs[pairs["month"].isin(recent)].groupby("pair")["stories"].sum()
    eu = EU_MEMBERS | {"EU"}
    names = [p for p in stories.index if not set(p.split("-")) <= eu]
    value = pd.Series({p: sum(trade.flow.get(k, 0) for k in (tuple(p.split("-")),
                                                            tuple(p.split("-"))[::-1]))
                       for p in names})
    chosen = [p for p in dict.fromkeys(must) if p in names]
    us = value[[p for p in names if "US" in p.split("-") and "EU" not in p]]
    chosen += [p for p in us.nlargest(20).index if p not in chosen]
    rank = value.rank(ascending=False) + stories[names].rank(ascending=False)
    chosen += [p for p in rank.sort_values().index if p not in chosen]
    return chosen[:count]


# ---------------------------------------------------------------- output

def number(x, digits=2):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), digits)


def build(data: Path, base: Path, repo: Path) -> dict:
    ref = json.loads((repo / "data" / "relations_reference.json").read_text())
    folder = data / "relations"
    db = database(data)
    world, pairs = monthly(db)
    days = dict(db.execute("SELECT status, count(*) FROM day GROUP BY status").fetchall())
    missing = [d for (d,) in db.execute("SELECT day FROM day WHERE status!='ok' ORDER BY day")]
    first, last, retrieved = db.execute(
        "SELECT min(day), max(day), max(retrieved_at) FROM day WHERE status='ok'").fetchone()
    db.close()
    trade = Trade(baci(base, folder / "baci_pairs.csv"))
    with (repo / "study" / "relations" / "turning_points.csv").open() as f:
        must = [r["pair"] for r in csv.DictReader(f)]
    must += [n["pair"] for n in ref["notes"] if n["kind"] != "trade_agreement"]
    must += ["EU-US", "CN-EU", "EU-GB", "EU-RU", "EU-UA", "CN-RU"]
    chosen = choose_pairs(world, pairs, trade, must)

    src_gdelt = source(f"{GDELT}/index.html", "The GDELT Project", "GDELT 1.0 event files", last,
                       retrieved, official=False)
    src_baci = source("https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37", "CEPII",
                      "BACI, HS22, 2024, version 202601", "2026-01-20",
                      iso_time(raw) if (raw := base / "io" / "BACI_HS22_Y2024_V202601.csv").exists()
                      else BACI_DAY, official=False)
    notes = defaultdict(list)
    for n in ref["notes"]:
        notes[n["pair"]].append({k: v for k, v in n.items() if k != "pair"})
    members = {b["id"]: set(b["members"]) for b in ref["blocs"]}

    readings = ref["readings"]  # what a person found behind the numbers, shown while it is recent
    fresh = (date.fromisoformat(last) - date.fromisoformat(readings["read_at"])
             ).days <= readings["days_valid"]

    by_pair = dict(list(pairs.groupby("pair")))
    shown = [m for m in world.index[world["complete"]] if m >= "2022-01"]
    out_pairs = []
    for key in chosen:
        a, b = key.split("-")
        s = add_strain(pair_series(by_pair[key], world))
        view = s.loc[shown]
        st, points = status(s), change_points(s)
        flags = [{"month": m, "direction": "worse" if v > 0 else "better", "strain": round(v, 1)}
                 for m, v in view["strain"].items() if abs(v) >= FLAG]
        out_pairs.append({
            "id": key, "a": a, "b": b, "name": f"{NAME[a]} and {NAME[b]}",
            "evidence_class": "reported", **st, "level": level(s),
            "confidence": confidence(st, points, shown),
            "reading": readings["pairs"].get(key) if fresh and st["status"] else None,
            "stories_last_month": int(s["stories"].iloc[-1]),
            "change_points": points[-3:], "flags": flags[-6:],
            "trade": trade.pair(a, b), "shared_blocs": [k for k, v in members.items()
                                                        if a in v and b in v],
            "known": sorted(notes[key], key=lambda n: n["since"] or "", reverse=True),
            "series": {"balance": [number(v) for v in view["balance"]],
                       "load": [number(v, 1) for v in view["load"]],
                       "strain": [number(v, 1) for v in view["strain"]],
                       "attention": [number(v, 1) for v in view["z_attention"]],
                       "stories": [int(v) for v in view["stories"]]},
            "sources": [src_gdelt, src_baci]})
    out_pairs.sort(key=lambda p: -abs(p["strain_3m"] or 0))

    us, listed = us_trade(base / "impact"), sanctions(next(
        p for p in (data / "engine.db", base / "events.db") if p.exists()))
    mined, liquids = minerals(folder / "usgs_minerals.csv"), oil(folder / "eia_steo.xlsx")
    leaders, lng = ref["leaders"], ref["lng_exports_2025"]
    src_usgs = source("https://www.sciencebase.gov/catalog/item/69837e43b66b01367d7ec7c7",
                      "US Geological Survey", "Mineral Commodity Summaries 2026 data release, copy at "
                      "github.com/datasets/world-mineral-production", "2026-02-06",
                      iso_time(folder / "usgs_minerals.csv"))
    src_eia = source(STEO, "US Energy Information Administration",
                     "Short-Term Energy Outlook, tables 3b and 3c", liquids["edition"],
                     iso_time(folder / "eia_steo.xlsx"))
    src_ofac = source("https://sanctionslistservice.ofac.treas.gov/", "US Treasury, OFAC",
                      "Sanctions lists and their changes", listed["to"], listed["retrieved_at"])
    src_csl = source("https://www.trade.gov/consolidated-screening-list",
                     "US Department of Commerce", "Consolidated Screening List", None,
                     listed["retrieved_at"])
    countries = []
    for c, name in NAME.items():
        if c == "EU":
            continue
        resources = sorted(mined.get(c, []), key=lambda r: -r["share"])
        sources = [src_baci, src_ofac, src_csl] + ([src_usgs] if resources else [])
        fuel = liquids["countries"].get(c)
        if fuel:
            resources.insert(0, {"resource": "oil and other liquids", "share": fuel["share_2025"],
                                 "rank": None, "year": 2025, "source": "eia",
                                 "share_latest": fuel["share_latest"],
                                 "latest_month": liquids["as_of"]})
            sources.append(src_eia)
        if c in lng["countries"]:
            resources.insert(0, {"resource": "LNG exports", "share": lng["countries"][c]["share"],
                                 "rank": None, "year": 2025, "source": "eia"})
            sources += lng["sources"]
        countries.append({
            "iso2": c, "name": name, "evidence_class": "fact",
            "blocs": [{"id": b["id"], "since": b["members"][c]} for b in ref["blocs"]
                      if c in b["members"]],
            "former_blocs": [{"id": b["id"], "from": f["from"], "to": f["to"]}
                             for b in ref["blocs"] for f in b["former"] if f["country"] == c],
            "leaders": [{**p, "evidence_class": "reported"} for p in leaders["people"].get(c, [])],
            "resources": resources,
            "us_trade": None if c == "US" else us.get(c),
            "exports_to_us_share": None if c == "US" else trade.pair(c, "US")["a_exports_share"],
            "sanctions": listed["countries"][c],
            "pairs": [p["id"] for p in out_pairs if c in (p["a"], p["b"])],
            "sources": sources + leaders["sources"]})

    governments = [{
        "id": f"government-{c['iso2'].lower()}", "name": f"Government of {c['name']}",
        "kind": "government", "country": c["iso2"],
        "role": ", ".join(f"{p['role']}: {p['name']}" for p in c["leaders"]),
        "links": [{"to": f"bloc:{b['id']}", "kind": "member"} for b in c["blocs"]],
        "evidence_class": "reported", "sources": leaders["sources"]}
        for c in countries if c["leaders"]]
    result = {
        "generated_at": utcnow(), "version": 1, "evidence_class": "reported", "status_rule": RULE,
        "checked_at": ref["checked_at"],
        "readings": {k: readings[k] for k in ("read_at", "days_valid", "note")},
        "gdelt": {"first_day": first, "last_day": last, "days_used": days.get("ok", 0),
                  "sampling": f"Every third day from {SAMPLE_FROM} to {FULL_FROM - timedelta(1)},"
                              " every day after that.",
                  "missing_days": missing, "last_month_days": int(world["days"].iloc[-1]),
                  "dropped_months": list(world.index[~world["complete"]]),
                  "balance": "From -1 (all conflict) to 1 (all cooperation), mean over stories.",
                  "load": "Stories with material conflict per 10,000 cross-country stories.",
                  "strain": "Robust z against the 24 months before. Above 0 is worse than usual.",
                  "attention": "Robust z of the pair's share of all stories. It has no direction.",
                  "citation": "The GDELT Project, https://www.gdeltproject.org"},
        "months": shown, "world": {
            "stories_per_day": [round(world.loc[m, "stories"] / world.loc[m, "days"])
                                for m in shown],
            "balance": [number(world.loc[m, "balance"] / world.loc[m, "stories"]) for m in shown]},
        "sanctions_window": {"from": listed["from"], "to": listed["to"], "note":
                             "A name counts for a country if its address, nationality or flag is"
                             " there. One name can count for several countries."},
        "blocs": ref["blocs"], "countries": countries, "pairs": out_pairs,
        "actors": ref["actors"] + governments}
    site = data / "site"
    site.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    temporary = site / "relations.json.tmp"
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(site / "relations.json")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["collect", "build"])
    parser.add_argument("--data", type=Path, default=Path("/home/user/kgi-data/live"))
    parser.add_argument("--base", type=Path, help="folder with io/, impact/ and events.db"
                        " (default: the parent of --data)")
    args = parser.parse_args()
    if args.step == "collect":
        client = Client(spacing=0.4)
        done = collect(args.data, client=client)
        done["failed"] += fetch_references(args.data, client)
        print(f"{done['added']} days added, {len(done['missing'])} not published,"
              f" {len(done['failed'])} failed")
        for line in done["failed"]:
            print("  " + line)
        return
    result = build(args.data, args.base or args.data.parent, Path(__file__).parents[2])
    size = (args.data / "site" / "relations.json").stat().st_size
    print(f"{len(result['countries'])} countries, {len(result['pairs'])} pairs,"
          f" {len(result['actors'])} actors, {size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
