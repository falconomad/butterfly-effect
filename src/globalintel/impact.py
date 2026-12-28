"""What an event costs or puts at risk for each S&P 500 company. Method: docs/impact.md.

This is accounting, not a price forecast. Every figure is gross: before companies raise prices,
change suppliers or get refunds.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import geo

LEVELS = ("low", "central", "high")
SUPPLIER_PASS = (0.0, 0.5, 1.0)  # share of suppliers' extra cost that they pass on
CUSTOMS_SHARE = (0.5, 0.75, 1.0)  # customs value of goods / cost of sales of importers and shops
UNKNOWN_US_SHARE = (0.5, 0.75, 1.0)  # share of the business in the US when no filing figure exists
UNDISCLOSED = (0.0, 1.0, 2.0)  # country sales against the industry average when not disclosed
PASSES_ON = "passes goods or transport on at cost: that part is not counted as its own"
SHELTERED = "makes goods that compete with the taxed imports: a possible gain is not counted"
METALS = ("3311", "3312", "3313")  # steel, steel products and aluminium in the BEA codes
# How far the price of US-made metal rises per point of duty. Central: the US International Trade
# Commission found +2.4% for steel under the 25% duty of 2018 and +1.6% for aluminium under 10%
# (publication 5405, March 2023). It is not measured for other goods, so they get no gain.
HOME_RISE = (0.0, 0.1, 0.3)
METAL_GAIN = "US metal prices rise with the duty: gain of the makers after an official study of 2018"
FUEL = "324110"
STATED_FUEL = "fuel cost as the company reported it"
KINDS = ("import_duty", "export_limit", "foreign_sales_limit", "input_price", "freight",
         "supply_loss", "interest_rate", "currency", "demand")
# pass_through: distributors and agents whose suppliers or customers carry the cost by contract.
ROLES = ("producer", "service", "importer", "reseller", "pass_through")
SOLAR = "33441S"  # solar panels and LEDs: in BEA's chip industry, but not chips
# Product codes that the official list or our balancing puts in the wrong industry.
PRODUCTS = {"854142": SOLAR, "854143": SOLAR, "847330": "334118", "852351": "334112"}
SHELTER = 0.10  # average duty on its own product that counts as protection
MIN_MARGIN = 0.02  # below this, a percent of operating income says nothing
# Census trade codes that combine several NAICS industries.
TRADE_CODES = {
    "11211X": "1121A0", "1123XX": "112300", "31131X": "311300", "31135X": "311300",
    "31181X": "311810", "33641X": "336411", "910000": "S00401", "930000": "S00402",
    "331314": "331313",
}
# Goods that mostly fly or do not travel in containers: no sea freight unless a file says so.
NOT_BY_SEA = ["27", "30", "71", "88", "89", "8703", "8471", "8473", "8517", "8523", "8541", "8542"]
COVER_MONTHS = (3.0, 1.5, 0.5)  # months that stocks last, from the mild case to the hard case
ESSENTIAL = (0.5, 1.0, 1.0)  # output lost per unit of a missing input that has no stand-in
REPLACEABLE = (0.0, 0.1, 0.3)  # the same where the input can be left out or swapped
NEXT_STEP = (0.0, 0.5, 1.0)  # share of a supplier's lost output that its customers also lose
MIN_INPUT = 0.001  # an industry that spends less of its sales on the good does not depend on it
MIN_PART = 0.01  # the same for goods of suppliers that are short
MADE_THERE = (0.5, 0.75, 1.0)  # a link says that a product is made there, without a share
REPRICED = (0.5, 1.0, 1.0)  # share of the year that debt due within 12 months pays the new rate
FLOATING = (0.0, 0.05, 0.15)  # share of the later debt that floats
DUE_UNKNOWN = (0.0, 0.07, 0.14)  # share of debt due within a year when not reported
CASH_EARNS = (1.0, 0.75, 0.5)  # share of cash and short papers whose interest follows the key rate
IN_LOCAL_MONEY = (0.5, 0.8, 1.0)  # share of sales abroad that is not priced in dollars
IN_DOLLARS = (0.0, 0.1, 0.3)  # the same for goods that the whole world prices in dollars
DOLLAR_GOODS = ("11", "21", "324", "3252", "331", "334112", "334413", "333242", "3364")
IN_PART = (0.2, 0.5, 0.8)  # the same for software, data, computers and network gear: some of each
PART_GOODS = ("334111", "3342", "511200", "518", "519", "523", "5415", "5418")
MARGIN_KEPT = (0.5, 1.0, 2.0)  # profit lost or won per dollar of sales, times the usual margin
# What a store or wholesaler sells, as BEA commodity prefixes. Others: all consumer goods.
SHELVES = {
    "441": ("3361", "3362", "3363", "326210"), "4231": ("3361", "3362", "3363", "326210"),
    "445": ("11", "311", "312"), "4244": ("11", "311", "312"),
    "446": ("3254", "3256"), "4242": ("3254",), "447": ("324",), "4247": ("324",),
    "448": ("315", "316", "314", "339910"),
    "444": ("321", "327", "332", "337", "3255", "3331", "3352", "3351", "3261"),
    "4234": ("334", "3391", "3333"), "4236": ("334", "335"), "4238": ("333", "332", "3363"),
}


def text(value) -> str:
    return str(value).strip()


@dataclass
class Tables:
    """Aligned arrays. c: commodities, j: industries, k: countries."""

    c: list[str]
    j: list[str]
    use: np.ndarray  # c x j, all inputs, $m
    imported: np.ndarray  # c x j, imported inputs, $m
    make: np.ndarray  # j x c, $m
    output: np.ndarray  # j, $m
    consumer: np.ndarray  # c, consumer purchases
    consumer_imported: np.ndarray  # c
    imports_total: np.ndarray  # c, 2017 imports in the BEA tables
    exports_total: np.ndarray  # c, 2017 exports in the BEA tables
    trade: pd.DataFrame  # hs6, country, commodity, imports, exports in $m, 2024
    names: dict[str, str] = field(default_factory=dict)
    # Domestic purchases by final buyer, $m: buyer -> c. Only the `demand` channel needs it.
    buyers: dict[str, np.ndarray] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.ci = {x: n for n, x in enumerate(self.c)}
        self.ji = {x: n for n, x in enumerate(self.j)}
        self.trade_c = self.trade["commodity"].map(self.ci).to_numpy()
        self.bundles: dict[str, np.ndarray] = {}
        x = np.where(self.output > 0, self.output, np.inf)
        self.b_all = self.use / x
        self.b_imp = np.clip(self.imported, 0, None) / x
        self.b_dom = np.clip(self.b_all - self.b_imp, 0, None)
        made = self.make.sum(axis=0)
        self.market = np.divide(self.make, made, out=np.zeros_like(self.make), where=made > 0)
        self.mix = self.make / x[:, None]  # share of each commodity in an industry's output
        with np.errstate(divide="ignore", invalid="ignore"):
            share = self.consumer_imported / self.consumer
            everyone = self.imports_total / (made + self.imports_total)
        # Goods that households hardly buy themselves, such as taps: the share of all US supply.
        rare = self.consumer < 0.01 * (made + self.imports_total)
        self.consumer_import_share = np.clip(np.nan_to_num(np.where(rare, everyone, share)), 0, 1)

    def reached(self, demand: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Output of each industry, $m, that a change in domestic purchases (c) calls for.

        The first figure is what the buyers order. The second adds orders to suppliers.
        """
        first = self.market @ demand
        chain = np.eye(len(self.j)) - self.market @ self.b_dom
        return first, np.linalg.solve(chain, first)

    def price(self, direct: np.ndarray, fixed: np.ndarray | None = None) -> np.ndarray:
        """Leontief price model: cost per dollar of output, per industry, if all is passed on.

        direct is the first-round cost. `fixed` marks commodities whose own price is set by the
        event, so that they are not raised a second time through their producers.
        """
        market = self.market if fixed is None else self.market * ~fixed
        inputs = self.b_dom.T @ market.T
        return np.linalg.solve(np.eye(len(self.j)) - inputs, direct)


# ------------------------------------------------------------------ building the tables


def sheet(path: Path, name: str = "2017") -> list[tuple]:
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True)
    return list(book[name].iter_rows(values_only=True))


def matrix(rows: list[tuple]) -> pd.DataFrame:
    head = next(n for n, r in enumerate(rows) if text(r[0]) == "Code")
    columns = [text(v) for v in rows[head]]
    body = [r for r in rows[head + 1 :] if r[0] is not None]
    frame = pd.DataFrame(
        [[pd.to_numeric(v, errors="coerce") for v in r[2:]] for r in body],
        index=[text(r[0]) for r in body], columns=columns[2:], dtype=float,
    )
    return frame.loc[:, ~frame.columns.isin(["None"])].fillna(0.0)


def expand(ranges: str) -> list[str]:
    """'32192-9, 3211' -> 32192 ... 32199, 3211."""
    out = []
    for part in re.split(r"[,\s]+", ranges.replace("*", "")):
        if match := re.fullmatch(r"(\d+)(\d)-(\d)", part):
            stem, first, last = match.groups()
            out += [f"{stem}{n}" for n in range(int(first), int(last) + 1)]
        elif part.isdigit():
            out.append(part)
    return out


def naics_to_bea(rows: list[tuple]) -> dict[str, str]:
    out = dict(TRADE_CODES)
    for row in rows:
        if row[3] and row[4] and row[6] and not text(row[3]).startswith("23"):
            for code in expand(text(row[6])):
                out.setdefault(code, text(row[3]))
    return out


def lookup(naics: str, table: dict[str, str]) -> str | None:
    for size in range(len(naics), 2, -1):
        if naics[:size] in table:
            return table[naics[:size]]
    return None


def hs_weights(rows: list[tuple], table: dict[str, str]) -> dict[str, dict[str, float]]:
    """HS6 and HS4 -> BEA commodity shares. Ten-digit codes under one heading count equally."""
    head = [text(v).lower() for v in rows[0]]
    hs, naics = head.index("commodity"), head.index("naics")
    found: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for row in rows[1:]:
        if row[hs] and (code := lookup(text(row[naics]), table)):
            for size in (6, 4):
                found[text(row[hs]).zfill(10)[:size]][code] += 1
    return {k: {c: n / sum(v.values()) for c, n in v.items()} for k, v in found.items()}


def settle(joined: pd.DataFrame, target: pd.Series, rounds: int = 12) -> pd.Series:
    """Split each HS6 among its commodities so that commodity totals move towards `target`.

    Only HS6 codes that span several commodities change. Country and HS6 totals stay as traded.
    """
    weight = joined["weight"].copy()
    value, commodity = joined["value"], joined["commodity"]
    flow = [joined["hs6"], joined["country"]]
    want = target.reindex(commodity.unique()).fillna(0.0)
    want *= value.mul(weight).sum() / want.sum()
    for _ in range(rounds):
        have = value.mul(weight).groupby(commodity).sum()
        step = np.sqrt((want + 1) / (have + 1)).clip(0.2, 5)
        weight *= commodity.map(step)
        weight /= weight.groupby(flow).transform("sum")
    return weight


def us_trade(io: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """US imports and exports by HS6 and country, $m, from BACI."""
    # NA is Namibia. BACI lists Taiwan as "Other Asia, nes", without a two-letter code.
    codes = pd.read_csv(io / "country_codes_V202601.csv", keep_default_na=False)
    codes = codes.set_index("country_code")["country_iso2"]
    codes[490] = "TW"
    parts = {"i": [], "j": []}
    source = io / "BACI_HS22_Y2024_V202601.csv"
    for chunk in pd.read_csv(source, dtype={"k": str}, usecols=list("ijkv"), chunksize=2_000_000):
        for side, found in parts.items():
            found.append(chunk[chunk[side] == 842])
    exports, imports = pd.concat(parts["i"]), pd.concat(parts["j"])

    def tidy(frame: pd.DataFrame, partner: str) -> pd.DataFrame:
        return pd.DataFrame({"hs6": frame["k"].str.zfill(6), "country": frame[partner].map(codes),
                             "value": frame["v"] / 1000})

    return tidy(imports, "i"), tidy(exports, "j")


def build(io: Path, out: Path) -> dict:
    use = matrix(sheet(io / "IOUse_Before_Redefinitions_PRO_2017_Detail.xlsx"))
    imp = matrix(sheet(io / "ImpDet.xlsx"))
    make = matrix(sheet(io / "IOMake_Before_Redefinitions_2017_Detail.xlsx"))
    use.loc[SOLAR] = imp.loc[SOLAR] = 0.0
    c = [x for x in imp.index if x in use.index]
    j = [x for x in make.index if x in use.columns]
    rows = sheet(io / "IOUse_Before_Redefinitions_PRO_2017_Detail.xlsx")
    names = {text(r[0]): text(r[1]) for r in rows[6:] if r[0]}
    names |= {text(a): text(b) for a, b in zip(rows[5][2:], rows[4][2:], strict=True) if a}
    table = naics_to_bea(sheet(io / "ImpDet.xlsx", "NAICS Codes"))
    imports, exports = us_trade(io)
    frames, lost = [], {}
    final = [x for x in imp.columns if x.startswith("F") and x not in ("F04000", "F05000")]
    bought = imp.loc[c, j].sum(axis=1) + imp.loc[c, final].sum(axis=1)
    for side, frame, book, target in (("imports", imports, "impconcord22", bought),
                                      ("exports", exports, "expconcord22", use.loc[c, "F04000"])):
        weights = hs_weights(sheet(io / f"{book}.xlsx", book), table)
        weights["2716"] = {"221100": 1.0}  # electricity
        weights |= {k: {v: 1.0} for k, v in PRODUCTS.items()}
        # BACI has a few six-digit codes that US lists do not use, such as 271000: use the heading.
        flat = pd.DataFrame([(h, k, w) for h in frame["hs6"].unique()
                             for k, w in weights.get(h, weights.get(h[:4], {})).items()],
                            columns=["hs6", "commodity", "weight"])
        joined = frame.merge(flat, on="hs6", how="left")
        lost[side] = {"total": frame["value"].sum(),
                      "unmapped": joined.loc[joined["commodity"].isna(), "value"].sum()}
        joined = joined.dropna(subset=["commodity", "country"])
        joined[side] = joined["value"] * settle(joined, target.clip(lower=0))
        frames.append(joined.set_index(
            ["hs6", "country", "commodity"])[side])
    trade = pd.concat(frames, axis=1).fillna(0.0).reset_index()
    out.mkdir(parents=True, exist_ok=True)
    trade.to_parquet(out / "trade.parquet")
    np.savez_compressed(
        out / "tables.npz", c=np.array(c), j=np.array(j), use=use.loc[c, j], imported=imp.loc[c, j],
        make=make.loc[j].reindex(columns=c, fill_value=0.0), output=make.loc[j, "T008"],
        consumer=use.loc[c, "F01000"], consumer_imported=imp.loc[c, "F01000"].clip(lower=0),
        imports_total=bought, exports_total=use.loc[c, "F04000"].clip(lower=0),
    )
    (out / "names.json").write_text(json.dumps(names, indent=0))
    return lost


BUYERS = {  # name in the event files -> columns of the BEA use table
    "consumer": ["F01000"], "investment": ["F02E00", "F02N00", "F02R00", "F02S00"],
    "exports": ["F04000"], "defence": ["F06C00", "F06E00", "F06N00", "F06S00"],
    "federal_civil": ["F07C00", "F07E00", "F07N00", "F07S00"],
    "state_local": ["F10C00", "F10E00", "F10N00", "F10S00"],
}
# Government buys through its own BEA industry. What that industry orders counts as its purchase.
OFFICES = {"defence": ["S00500"], "federal_civil": ["S00600"],
           "state_local": ["GSLGE", "GSLGH", "GSLGO"]}


def build_buyers(io: Path, out: Path) -> None:
    """Domestic purchases by final buyer, $m, for the `demand` channel."""
    use = matrix(sheet(io / "IOUse_Before_Redefinitions_PRO_2017_Detail.xlsx"))
    imp = matrix(sheet(io / "ImpDet.xlsx"))
    z = np.load(out / "tables.npz")
    c = [str(x) for x in z["c"]]
    use, imp = use.reindex(c, fill_value=0.0), imp.reindex(c, fill_value=0.0)
    found = {}
    for name, columns in BUYERS.items():
        columns = columns + OFFICES.get(name, [])
        bought = use[columns].clip(lower=0).sum(axis=1)
        if name != "exports":  # what is exported is made here
            bought -= imp.reindex(columns=columns, fill_value=0.0).clip(lower=0).sum(axis=1)
        for office in OFFICES.get(name, []):  # its own pay is not an order to anyone
            if office in c:
                bought[office] = 0.0
        found[name] = bought.clip(lower=0).to_numpy()
    np.savez_compressed(out / "buyers.npz", **found)


def load(folder: Path) -> Tables:
    z = np.load(folder / "tables.npz")
    arrays = {k: z[k].astype(float) for k in z.files if k not in ("c", "j")}
    names = json.loads((folder / "names.json").read_text())
    extra = folder / "buyers.npz"
    if extra.exists():
        held = np.load(extra)
        arrays["buyers"] = {k: held[k].astype(float) for k in held.files}
    return Tables([str(x) for x in z["c"]], [str(x) for x in z["j"]], **arrays,
                  trade=pd.read_parquet(folder / "trade.parquet"), names=names)


# ------------------------------------------------------------------ shocks


def levels(channel: dict, key: str) -> np.ndarray:
    """Low, central and high of a channel's number. One number alone stands for all three."""
    middle = float(channel[key])
    return np.array([float(channel.get(f"{key}_low", middle)), middle,
                     float(channel.get(f"{key}_high", middle))])


def starts(column: pd.Series, prefixes: list) -> np.ndarray:
    if "*" in prefixes:
        return np.ones(len(column), dtype=bool)
    if not prefixes:
        return np.zeros(len(column), dtype=bool)
    found, values = pd.factorize(column)  # few different codes, many rows: test each code once
    wanted = tuple(map(str, prefixes))
    return np.array([str(v).startswith(wanted) for v in values], dtype=bool)[found]


def covers(trade: pd.DataFrame, channel: dict) -> np.ndarray:
    """Rows of the trade table that a channel hits."""
    wanted = channel["countries"]
    mask = np.ones(len(trade), dtype=bool) if "*" in wanted else (
        trade["country"].isin(wanted).to_numpy())
    mask = mask & ~trade["country"].isin(channel.get("exclude_countries", [])).to_numpy()
    mask &= starts(trade["hs6"], channel.get("hs", ["*"]))
    mask &= ~starts(trade["hs6"], channel.get("exclude_hs", []))
    return mask & starts(trade["commodity"], channel.get("bea", ["*"]))


def by_commodity(t: Tables, values: np.ndarray) -> np.ndarray:
    """Sum trade rows to commodities. values: levels x rows."""
    return np.array([np.bincount(t.trade_c, row, minlength=len(t.c)) for row in np.atleast_2d(values)])


def divide(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.divide(a, b, out=np.zeros(np.broadcast(a, b).shape), where=b > 0)


# ------------------------------------------------------------------ companies


@dataclass
class Company:
    ticker: str
    name: str
    revenue: float  # dollars, nan if missing
    cost: float
    income: float
    segments: list[tuple[str, str, float]]  # role, BEA code, weight
    us_share: float | None
    country_sales: dict[str, float]  # ISO2 -> share of revenue
    note: str = ""
    us_range: tuple | None = None  # low, central, high when the US share is only roughly known
    imported: tuple | None = None  # share of its US goods that is imported, as the company said
    made_in: dict[str, tuple] = field(default_factory=dict)  # ISO2 -> share of its goods made there
    debt: dict = field(default_factory=dict)  # total, due_1y in dollars; bank: True or False
    fuel: float | None = None  # fuel bill as a share of revenue, from its annual report
    region_sales: list = field(default_factory=list)  # (share of revenue, its countries), without the US


def bundle(t: Tables, code: str) -> np.ndarray:
    """Weights of the goods a trader sells: consumer purchases of the goods on its shelves."""
    if code not in t.bundles:
        t.bundles[code] = shelf_goods(t, code)
    return t.bundles[code]


def shelf_goods(t: Tables, code: str) -> np.ndarray:
    goods = np.array([x[0] in "123" and not x.startswith(("23", "22", "21311", "2132"))
                      for x in t.c])
    if code in t.ci and goods[t.ci[code]]:
        goods = np.array([x == code for x in t.c])
    else:
        prefix = next((p for n in (4, 3) if (p := SHELVES.get(code[:n]))), None)
        shelf = goods & np.array([bool(prefix) and x.startswith(prefix or ()) for x in t.c])
        goods = shelf if shelf.any() else goods
    weight = np.where(goods, t.consumer, 0.0)
    if weight.sum() == 0:
        weight = goods.astype(float)
    return weight / weight.sum()


def three(value: float | None, unknown: tuple) -> np.ndarray:
    return np.array(unknown if value is None or not np.isfinite(value) else (value,) * 3)


def sea_share(trade: pd.DataFrame, channel: dict) -> np.ndarray:
    """Share of each trade row that comes by sea: one number, or numbers by product code."""
    given = channel.get("sea_share", 1.0)
    if not isinstance(given, dict):
        return np.full(len(trade), float(given))
    out = np.full(len(trade), float(given.get("*", 1.0)))
    for code in sorted((k for k in given if k != "*"), key=len):
        out[starts(trade["hs6"], [code])] = float(given[code])
    return out


def duty_costs(t: Tables, channels: list[dict]) -> dict:
    """Extra cost per dollar, levels x commodities or industries, of all duties of an event.

    `freight` works the same way: the extra cost is a share of the value that comes by sea.
    """
    added = np.zeros((3, len(t.trade)))
    for channel in channels:
        if channel["type"] == "freight":
            channel = {"exclude_hs": NOT_BY_SEA} | channel
            added += levels(channel, "rate")[:, None] * covers(t.trade, channel) * sea_share(
                t.trade, channel)
        else:
            added += levels(channel, "rate")[:, None] * covers(t.trade, channel)
    paid = by_commodity(t, added * t.trade["imports"].to_numpy())
    rate = divide(paid, by_commodity(t, t.trade["imports"].to_numpy()))
    # Buyers of US-made metal pay the rise that its makers gain. Metal works sell to each other,
    # so they are left out as buyers.
    metals = np.array([k.startswith(METALS) for k in t.c])
    makers = np.array([k.startswith(METALS) for k in t.j])
    rise = np.zeros_like(rate) if channels and channels[0]["type"] == "freight" else (
        rate * metals * np.array(HOME_RISE)[:, None])
    direct = rate @ t.b_imp + rise @ t.b_dom * ~makers
    full = np.array([t.price(row) for row in direct])
    return {"rate": rate, "direct": direct, "indirect": full - direct, "duty": paid.sum(axis=1),
            "domestic": full @ t.market, "gain": rise @ t.mix.T,
            "set": np.zeros(len(t.c), dtype=bool), "not_makers": set()}


def price_costs(t: Tables, channels: list[dict]) -> dict:
    """The same for world price changes. Makers of the good gain, users pay."""
    rate, sold = np.zeros((3, len(t.c))), np.zeros((3, len(t.c)))
    direct, not_makers, own, passes_on = np.zeros((3, len(t.j))), set(), {}, set()
    for channel in channels:
        hit = starts(pd.Series(t.c), channel["bea"])
        change = levels(channel, "change")[:, None] * hit
        users = starts(pd.Series(t.j), channel.get("users", ["*"]))
        direct += change @ t.b_all * users
        rate += change
        share = levels(channel, "makers_share") if "makers_share" in channel else np.ones(3)
        sold += change * share[:, None]
        not_makers |= set(channel.get("not_makers", []))
        passes_on |= set(channel.get("passes_on", []))
        for ticker, part in channel.get("makers_share_of", {}).items():
            own[ticker] = own.get(ticker, 0) + change * part @ t.mix.T
    fixed = (rate != 0).any(axis=0)
    full = np.array([t.price(row, fixed) for row in direct])
    return {"rate": rate, "direct": direct, "indirect": full - direct, "duty": np.zeros(3),
            "domestic": np.where(fixed, 0.0, full @ t.market), "gain": sold @ t.mix.T,
            "set": fixed, "not_makers": not_makers, "own_gain": own,
            "passes_on": passes_on}


def us_part(company: Company) -> np.ndarray:
    return three(company.us_share, company.us_range or UNKNOWN_US_SHARE)


def cost_ratio(company: Company) -> float:
    ratio = company.cost / company.revenue if company.revenue > 0 else np.nan
    return ratio if np.isfinite(ratio) and 0 < ratio <= 1.5 else 0.7


def imported_goods(t: Tables, company: Company, role: str, code: str, weight: float) -> np.ndarray:
    """Imported goods an importer or shop buys, levels x commodities, per dollar of cost of sales."""
    goods = bundle(t, code)
    if role == "importer":
        return weight * np.tile(goods, (3, 1))
    abroad = goods * t.consumer_import_share
    if company.imported and abroad.sum() > 0:
        everything = sum(w for r, c, w in company.segments if r == "reseller")
        average = sum(w * float(bundle(t, c) @ t.consumer_import_share)
                      for r, c, w in company.segments if r == "reseller") / everything
        scale = np.array(company.imported)[:, None] / average
        return weight * np.minimum(abroad * scale, goods)
    return weight * np.tile(abroad, (3, 1))


def import_cap(t: Tables, companies: list[Company]) -> np.ndarray:
    """Factor per commodity that keeps all companies together within actual US imports."""
    bought = np.zeros(len(t.c))
    for company in companies:
        if not company.revenue > 0:
            continue
        scale = us_part(company)[1] * CUSTOMS_SHARE[1] * cost_ratio(company) * company.revenue
        for role, code, weight in company.segments:
            if role in ("importer", "reseller"):
                bought += scale * imported_goods(t, company, role, code, weight)[1]
    actual = 1e6 * by_commodity(t, t.trade["imports"].to_numpy())[0]
    return np.where(bought > actual, divide(actual, bought), 1.0)


def company_costs(t: Tables, s: dict, company: Company, world: bool, cap: np.ndarray | float = 1.0
                  ) -> dict[str, np.ndarray]:
    """Low, central, high as shares of revenue: direct cost, suppliers' cost, gain.

    world: the change hits the whole business (a world price), not only its US part (a duty).
    """
    out = {k: np.zeros(3) for k in ("direct", "suppliers", "gain")}
    for segment in company.segments:
        for key, value in segment_costs(t, s, company, segment, world, cap).items():
            out[key] += value
    return out


def segment_costs(t: Tables, s: dict, company: Company, segment: tuple, world: bool,
                  cap: np.ndarray | float = 1.0) -> dict[str, np.ndarray]:
    """The part of company_costs that comes from one line of business."""
    out = {k: np.zeros(3) for k in ("direct", "suppliers", "gain")}
    role, code, weight = segment
    ratio, us = cost_ratio(company), np.ones(3) if world else us_part(company)
    # A factory's duty follows what it makes in the US, which can exceed what it sells there.
    plants = np.array([us[0], us[1], (1 + us[2]) / 2])
    passed = np.array(SUPPLIER_PASS)
    if company.ticker in s.get("passes_on", ()):  # its contracts hand the change to its customers
        return out
    if role in ("producer", "service"):
        n = t.ji.get(code)
        if n is None:
            raise KeyError(f"{company.ticker}: {code} is not a BEA industry")
        direct = s["direct"][:, n]
        if not world and role == "producer" and code in t.ci:
            own = s["rate"][:, t.ci[code]]
            if own[1] >= SHELTER:  # buys less abroad of the very good that the duty protects
                direct = direct - own * t.b_imp[t.ci[code], n]
        if world and company.fuel is not None and FUEL in t.ci:
            # The company's own fuel bill takes the place of the average of its industry.
            c = t.ci[FUEL]
            direct = direct + s["rate"][:, c] * (company.fuel - t.b_all[c, n])
        share = plants if role == "producer" else us
        out["direct"] += weight * share * direct
        out["suppliers"] += weight * share * s["indirect"][:, n] * passed
        if company.ticker not in s["not_makers"]:
            gain = s.get("own_gain", {}).get(company.ticker, s["gain"])
            out["gain"] += weight * share * gain[:, n]
    elif role in ("importer", "reseller"):
        rate = s["rate"] * ~s["set"] * cap  # a trader sells a good at its new world price
        goods = imported_goods(t, company, role, code, weight)
        out["direct"] += us * np.array(CUSTOMS_SHARE) * ratio * (goods * rate).sum(axis=1)
        if role == "reseller":
            home = weight * bundle(t, code) - goods
            out["suppliers"] += us * ratio * (home * s["domestic"]).sum(axis=1) * passed
    return out


def shelter(t: Tables, shock: dict, company: Company) -> bool:
    """Whether a good part of what the company makes competes with imports that pay the duty."""
    made = sum((w * t.mix[t.ji[c]] for role, c, w in company.segments
                if role == "producer" and c in t.ji), np.zeros(len(t.c)))
    made = made * np.array([not k.startswith(METALS) for k in t.c])  # metal makers do get a gain
    return float(made @ shock["rate"][1]) >= SHELTER


def sales_limit(t: Tables, channel: dict) -> dict:
    """Per commodity: share of US exports to the countries that is covered, and its value."""
    hit = covers(t.trade, channel)
    there = covers(t.trade, {k: channel[k] for k in ("countries", "exclude_countries")
                             if k in channel})
    exports = t.trade["exports"].to_numpy()
    covered = by_commodity(t, exports * hit)[0]
    share = divide(covered, by_commodity(t, exports * there)[0])
    if channel["type"] == "foreign_sales_limit" and channel.get("bea"):
        share = starts(pd.Series(t.c), channel["bea"]).astype(float)
    # Share of 2024 exports that is covered, times exports per dollar of US output (both 2017).
    part = divide(covered, by_commodity(t, exports)[0])
    per_dollar = np.minimum(part * divide(t.exports_total, t.make.sum(axis=0)), 1.0)
    servicing = bool(channel.get("servicing"))
    return {"per_dollar": per_dollar, "servicing": servicing, "not_makers": set(channel.get("not_makers", [])),
            "share": share, "covered": covered, "severity": levels(channel, "share"),
            "limited": channel["type"] == "export_limit" or bool(channel.get("bea")),
            "countries": channel["countries"], "stated": channel.get("stated_share")}


def company_sales(t: Tables, limit: dict, company: Company) -> tuple[np.ndarray, str]:
    """Sales at risk as shares of revenue, and where the figure comes from."""
    if limit["stated"] is not None:  # a product that only named companies sell there
        value = limit["stated"].get(company.ticker, 0.0) * limit["severity"]
        return value, "company filing" if value.any() else "none"
    own = [company.country_sales[k] for k in limit["countries"] if k in company.country_sales]
    touched = average = 0.0
    if company.ticker in limit["not_makers"]:
        return np.zeros(3), "none"
    for role, code, weight in company.segments:
        if role in ("service", "reseller", "pass_through"):
            touched += 0.0 if limit["limited"] else weight
            continue
        made = t.mix[t.ji[code]] if code in t.ji else np.zeros(len(t.c))
        if code in t.ci and (role == "importer" or code not in t.ji):
            made = np.eye(len(t.c))[t.ci[code]]
        touched += weight * (float(made @ limit["share"]) if limit["limited"] else 1.0)
        average += weight * float(made @ limit["per_dollar"])
    if limit["servicing"] and touched >= 0.25:  # the maker's service work is blocked as well
        touched += sum(w for role, _, w in company.segments if role == "service")
    if own:
        return min(sum(own), 1.0) * min(touched, 1.0) * limit["severity"], "company filing"
    return np.minimum(average * np.array(UNDISCLOSED), 1.0) * limit["severity"], "industry estimate"


def margin(company: Company) -> float:
    """Operating profit per dollar of sales; 0 when it is a loss or not known."""
    found = company.income / company.revenue if company.revenue > 0 else np.nan
    return float(found) if np.isfinite(found) and found > 0 else 0.0


def supply_loss(t: Tables, channel: dict) -> dict:
    """Share of a year's supply that is missing, and which industries stop for want of it.

    lost: the good itself, levels x commodities, as a share of what the US imports.
    risk: output at risk of each industry, levels x industries, first and next step.
    world: share of world supply that is missing, for goods that are put together abroad.
    """
    hit = covers(t.trade, channel)
    imports = t.trade["imports"].to_numpy()
    listed = by_commodity(t, imports * hit)[0]
    part = divide(listed, by_commodity(t, imports)[0])  # the countries' share of imports
    if "import_share" in channel:  # trade data often shows the last stop, not the maker
        goods = covers(t.trade, {"countries": ["*"]} | {
            k: channel[k] for k in ("hs", "exclude_hs", "bea") if k in channel})
        within = divide(by_commodity(t, imports * goods)[0], by_commodity(t, imports)[0])
        part = np.where(listed > 0, within * levels(channel, "import_share")[:, None], 0.0)
    else:
        part = np.tile(part, (3, 1))
    cover = levels(channel, "cover_months") if "cover_months" in channel else np.array(COVER_MONTHS)
    time = np.clip(levels(channel, "months") - cover, 0, 12) / 12
    swap = levels(channel, "substitution") if "substitution" in channel else np.zeros(3)
    severity = levels(channel, "share") * (1 - swap) * time
    lost = part * severity[:, None]
    world = lost
    if "world_share" in channel:
        world = np.where(listed > 0, 1.0, 0.0) * (levels(channel, "world_share") * severity)[:, None]
    # Share of an industry's use of the good that is missing: imported part, and that only.
    from_abroad = divide(t.b_imp, t.b_all)
    direct = "reliance" in channel  # small goods that the tables do not show: users are named
    names = pd.Series(t.j)
    essential, soft = starts(names, channel["users"]), starts(names, channel.get("soft_users", []))
    need = np.where(essential, np.array(ESSENTIAL)[:, None],
                    np.where(soft, np.array(REPLACEABLE)[:, None], 0.0))
    depends = t.b_all >= MIN_INPUT
    own = np.array([c == j for c in t.c for j in t.j]).reshape(len(t.c), len(t.j))
    depends &= ~own  # makers of the good do not stop for want of it
    if direct:
        first = need * (severity * levels(channel, "reliance") * (
            levels(channel, "import_share") if "import_share" in channel else part.max(axis=1))
        )[:, None]
    else:
        first = np.array([(from_abroad * depends * row[:, None]).max(axis=0)
                          for row in lost]) * need
    # Next step: the scarcest part that comes from a home supplier which is itself short.
    parts = (t.b_dom >= MIN_PART) & ~own
    second = np.zeros_like(first)
    for n, row in enumerate(first):
        short = row @ t.market
        reach = (parts * divide(t.b_dom, t.b_all) * short[:, None]).max(axis=0)
        second[n] = np.maximum(reach * NEXT_STEP[n] * need[n], row) - row
    return {"lost": lost, "world": world, "first": first, "second": second, "severity": severity,
            "countries": channel["countries"], "made_there": channel.get("made_there", {}),
            "need": need, "direct": direct, "value": listed * severity[:, None],
            "hit": listed > 0, "not_makers": set(channel.get("not_makers", []))}


def made_abroad(t: Tables, s: dict, code: str) -> np.ndarray:
    """Output at risk of a product put together abroad that needs the missing good inside."""
    n = t.ji.get(code)
    if n is None:
        return np.zeros(3)
    inside = ((t.b_all[:, n] >= MIN_INPUT) | s["direct"]) & s["hit"]
    return (s["world"] * inside).max(axis=1) * s["need"][:, n]


def segment_supply(t: Tables, s: dict, company: Company, segment: tuple
                   ) -> tuple[np.ndarray, np.ndarray, str]:
    """Sales at risk from a lost supply, first and next step, as shares of revenue."""
    role, code, weight = segment
    none, source = np.zeros(3), "industry estimate"
    if company.ticker in s["not_makers"]:
        return none, none, source
    if role in ("producer", "service"):
        n = t.ji[code]
        return weight * s["first"][:, n], weight * s["second"][:, n], source
    if role == "importer":
        stated = s["made_there"].get(company.ticker)
        if stated is not None:
            return weight * np.array(stated) * s["severity"], none, "company link"
        if code in t.ci and s["hit"][t.ci[code]]:
            own = s["lost"][:, t.ci[code]]
            linked = [company.made_in[k] for k in s["countries"] if k in company.made_in]
            if linked:
                own = np.minimum(np.sum(linked, axis=0), 1.0) * s["severity"]
                source = "company link"
            return weight * own, none, source
        return weight * made_abroad(t, s, code), none, source
    if not code.startswith(("1", "2", "3", "42", "44", "45")):  # freight agents sell no goods
        return none, none, source
    goods = bundle(t, code)
    abroad = goods * t.consumer_import_share
    return weight * (abroad * s["lost"]).sum(axis=1), none, source


def interest_cost(company: Company, channel: dict) -> np.ndarray | None:
    """Extra interest paid less extra interest earned on cash in a full year, dollars. Best case for
    a rise first. None if the debt is not known or it is a bank."""
    total, due = company.debt.get("total", np.nan), company.debt.get("due_1y", np.nan)
    if company.debt.get("bank") or not np.isfinite(total):
        return None
    soon = np.array(DUE_UNKNOWN) * total if not np.isfinite(due) else np.full(3, min(due, total))
    later = np.clip(total - soon, 0, None)
    cash = company.debt.get("cash", 0.0) * np.array(CASH_EARNS)
    return levels(channel, "change") * (soon * REPRICED + later * FLOATING - cash)


def partner_shares(t: Tables, channel: dict) -> np.ndarray:
    """Per commodity: share of US exports that goes to the countries of a channel."""
    exports = t.trade["exports"].to_numpy()
    there = covers(t.trade, {k: channel[k] for k in ("countries", "exclude_countries")
                             if k in channel})
    return divide(by_commodity(t, exports * there)[0], by_commodity(t, exports)[0])


def region_part(t: Tables, channel: dict, company: Company, shares: np.ndarray) -> float:
    """Share of sales in the countries of a channel, from the sales in a region that a company reports.

    The region is spread over its countries like US exports of all goods. The smallest region that
    holds the countries counts."""
    wanted, best = set(channel["countries"]), None
    for share, members in company.region_sales:
        if wanted <= members and (best is None or len(members) < len(best[1])):
            best = share, members
    if best is None:
        return 0.0
    exports = t.trade.groupby("country")["exports"].sum()
    region = float(exports[exports.index.isin(best[1])].sum())
    return best[0] * float(exports[exports.index.isin(wanted)].sum()) / region if region else 0.0


def currency_change(t: Tables, channel: dict, company: Company, shares: np.ndarray
                    ) -> tuple[np.ndarray, str]:
    """Change in sales after translation, as shares of revenue. A stronger dollar is a loss."""
    priced = sum((w * np.array(IN_DOLLARS if c.startswith(DOLLAR_GOODS) and r != "service"
                               and r != "reseller" else IN_PART if c.startswith(PART_GOODS)
                               else IN_LOCAL_MONEY)
                  for r, c, w in company.segments), np.zeros(3))
    move = (1 / (1 + levels(channel, "change")) - 1) * priced
    known = [company.country_sales[k] for k in channel["countries"] if k in company.country_sales]
    broad = region_part(t, channel, company, shares)
    if known or broad:
        return min(max(sum(known), broad), 1.0) * move, "company filing"
    # The US share is a filing figure or an estimate with its own range.
    abroad = 1 - us_part(company)[::-1]  # low case: least business abroad
    if "*" in channel["countries"]:
        return abroad * move, ("industry estimate" if company.us_share is None
                               else "company filing")
    average = everyone = 0.0
    total = t.trade["exports"].sum()
    for role, code, weight in company.segments:
        made = t.mix[t.ji[code]] if role == "producer" and code in t.ji else None
        if role == "importer" and code in t.ci:
            made = np.eye(len(t.c))[t.ci[code]]
        sold = made * by_commodity(t, t.trade["exports"].to_numpy())[0] if made is not None else None
        if sold is not None and sold.sum() > 0:
            average += weight * float((made @ shares) / made.sum())
        else:
            average += weight * channel["_all_goods"]
        everyone += weight
    share = average / everyone if everyone and total else 0.0
    return np.minimum(abroad * share * np.array(UNDISCLOSED), abroad) * move, "industry estimate"


def demand_change(t: Tables, channel: dict) -> dict[str, np.ndarray]:
    """Relative change in each industry's sales, levels x industries: orders, then suppliers."""
    buyer = channel["buyer"]
    if buyer not in t.buyers:
        raise ValueError(f"no purchases by {buyer!r}: run `impact buyers` to build that table")
    bought = t.buyers[buyer] * starts(pd.Series(t.c), channel.get("bea", ["*"]))
    first, whole = t.reached(bought)
    change = levels(channel, "change")[:, None]
    size = np.where(t.output > 0, t.output, np.inf)
    return {"first": change * first / size, "second": change * (whole - first) / size,
            "value": change[:, 0] * bought.sum(), "change": change[:, 0],
            "stated": channel.get("stated_share", {})}


def evaluate(t: Tables, event: dict, companies: list[Company]) -> tuple[pd.DataFrame, dict]:
    kinds = defaultdict(list)
    for channel in event["channels"]:
        if channel["type"] not in KINDS:
            raise ValueError(f"unknown type {channel['type']!r}")
        kinds[channel["type"]].append(channel)
    costs = [(duty_costs(t, kinds[k]), False) for k in ("import_duty", "freight") if kinds[k]]
    if kinds["input_price"]:
        costs.append((price_costs(t, kinds["input_price"]), True))
    limits = [sales_limit(t, c) for c in kinds["export_limit"] + kinds["foreign_sales_limit"]]
    losses = [supply_loss(t, c) for c in kinds["supply_loss"]]
    orders = [demand_change(t, c) for c in kinds["demand"]]
    moves = []
    for channel in kinds["currency"]:
        exports = t.trade["exports"].to_numpy()
        there = covers(t.trade, {"countries": channel["countries"]})
        everything = float((exports * there).sum() / exports.sum()) if exports.sum() else 0.0
        moves.append((channel | {"_all_goods": everything}, partner_shares(t, channel)))
    by_border = kinds["import_duty"] or kinds["freight"]
    rows, cap = [], import_cap(t, companies)
    for company in companies:
        parts = {k: np.zeros(3) for k in ("direct", "suppliers", "gain", "sales_at_risk")}
        evidence = set()
        sales_change, seen, earns = np.zeros(3), bool(orders or moves), margin(company)
        translated = np.zeros(3)
        fuel_used = metal_gain = False
        for shock, world in costs:
            found = company_costs(t, shock, company, world, cap)
            metal_gain |= not world and bool(found["gain"].any())
            fuel_used |= (world and company.fuel is not None and FUEL in t.ci
                          and bool(shock["rate"][:, t.ci[FUEL]].any()))
            for key, value in found.items():
                parts[key] += value
            if any(v.any() for v in found.values()):
                evidence.add("industry estimate")
        for limit in limits:
            value, source = company_sales(t, limit, company)
            parts["sales_at_risk"] += value
            if value.any():
                evidence.add(source)
        for loss in losses:
            for segment in company.segments:
                first, second, source = segment_supply(t, loss, company, segment)
                parts["sales_at_risk"] += first + second
                if (first + second).any():
                    evidence.add(source)
        notes = [company.note] if company.note else []
        if fuel_used:
            notes.append(STATED_FUEL)
            evidence.add("company filing")
        if metal_gain:
            notes.append(METAL_GAIN)
        for channel in kinds["interest_rate"]:
            extra = interest_cost(company, channel)
            if company.debt.get("bank"):
                notes.append("bank or lender: the effect on its net interest income is not estimated")
            elif extra is None:
                notes.append("debt not known: extra interest not estimated")
            elif company.revenue > 0:
                # A fall in rates is a gain, a rise is a cost.
                parts["direct"] += np.clip(extra, 0, None) / company.revenue
                parts["gain"] += np.clip(-extra, 0, None) / company.revenue
                if extra.any():
                    evidence.add("company filing")
                if not np.isfinite(company.debt.get("due_1y", np.nan)):
                    notes.append("debt due within a year not reported: 7% assumed, 0 to 14%")
        for channel, shares in moves:
            value, source = currency_change(t, channel, company, shares)
            sales_change += value
            translated += value
            if value.any():
                evidence.add(source)
        for order in orders:
            if company.ticker in order["stated"]:  # its own share of sales to this buyer
                sales_change += order["stated"][company.ticker] * order["change"]
                evidence.add("company filing")
                continue
            for role, code, weight in company.segments:
                if role in ("producer", "service"):
                    n = t.ji[code]
                    value = weight * us_part(company) * (order["first"] + order["second"])[:, n]
                    sales_change += value
                    if value.any():
                        evidence.add("industry estimate")
        if seen:
            # Translated sales are not lost: costs in that country move with them.
            parts["sales_at_risk"] += np.clip(translated - sales_change, 0, None)
            won = sales_change * earns * np.array(MARGIN_KEPT)
            parts["direct"] += np.clip(-won, 0, None)
            parts["gain"] += np.clip(won, 0, None)
            if sales_change.any() and not earns:
                notes.append("no operating profit known: only the change in sales is estimated")
        parts["sales_at_risk"] = np.minimum(parts["sales_at_risk"], 1.0)
        profit = parts["gain"] - parts["direct"] - parts["suppliers"]
        if company.us_share is None and (by_border or kinds["demand"] or kinds["currency"]):
            notes.append("US share of the business only roughly known: range used"
                         if company.us_range else "US share of the business not known: range used")
        if not company.cost > 0 and any(r in ("importer", "reseller")
                                        for r, *_ in company.segments) and not (
                kinds["interest_rate"] and not costs):
            notes.append("cost of sales missing: 70% of revenue assumed")
        if any(r == "pass_through" for r, *_ in company.segments) and costs:
            notes.append(PASSES_ON)
        if company.imported and by_border:
            notes.append("import share of its goods as the company or the press stated it")
        if any(shelter(t, shock, company) for shock, world in costs if not world):
            notes.append(SHELTERED)
        row = {"event": event["id"], "ticker": company.ticker, "company": company.name}
        for n, level in enumerate(LEVELS):
            row[f"profit_effect_{level}_pct_revenue"] = 100 * profit[n]
            row[f"profit_effect_{level}_usd"] = profit[n] * company.revenue
            row[f"profit_effect_{level}_pct_operating_income"] = (
                100 * profit[n] * company.revenue / company.income
                if company.income > MIN_MARGIN * company.revenue else np.nan)
            row[f"sales_at_risk_{level}_pct_revenue"] = 100 * parts["sales_at_risk"][n]
            row[f"sales_at_risk_{level}_usd"] = parts["sales_at_risk"][n] * company.revenue
        if seen:
            for n, level in enumerate(LEVELS):
                row[f"sales_change_{level}_usd"] = sales_change[n] * company.revenue
        for key, name in (("direct", "direct_cost"), ("suppliers", "supplier_cost"),
                          ("gain", "gain")):
            row[f"{name}_central_usd"] = parts[key][1] * company.revenue
            row[f"{name}_central_pct_revenue"] = 100 * parts[key][1]
        row["evidence"] = " and ".join(sorted(evidence)) or "no link found"
        row["note"] = "; ".join(notes)
        rows.append(row)
    paid = {k: 1e6 * float(duty_costs(t, kinds[k])["duty"][1]) if kinds[k] else 0.0
            for k in ("import_duty", "freight")}
    return pd.DataFrame(rows), {"duty_usd": paid["import_duty"], "freight_usd": paid["freight"]}


# ------------------------------------------------------------------ input files


def first(row, *names, default=np.nan):
    for name in names:
        if name in row and pd.notna(row[name]) and row[name] != "":
            return row[name]
    return default


def read_links(path: Path) -> dict[str, dict[str, tuple]]:
    """ticker -> country -> share of its goods made there, from the links file if there is one."""
    found: dict[str, dict[str, tuple]] = defaultdict(dict)
    if not path.exists():
        return found
    for r in pd.read_csv(path, dtype=str, keep_default_na=False).to_dict("records"):
        place = r.get("to", "")
        if (r.get("status") != "not named again" and r.get("kind") in ("made_in", "contract_manufacturer") and place.startswith("country:")
                and r.get("confidence") != "low"
                and r.get("link") in ("confirmed_direct", "confirmed_indirect", "")):
            share = r.get("share", "")
            found[r["from"]][place[8:]] = (float(share),) * 3 if share else MADE_THERE
    return found


def read_debt(path: Path | None) -> dict[str, dict]:
    if not path or not path.exists():
        return {}
    return {r["ticker"]: {"total": float(first(r, "total_debt")), "due_1y": float(
        first(r, "debt_due_1y")), "bank": r.get("bank") == "yes",
        "cash": float(first(r, "cash", default=0.0))}
        for r in pd.read_csv(path, dtype={"ticker": str, "bank": str},
                             keep_default_na=False, na_values=[""]).to_dict("records")}


def read_regions(path: Path) -> dict[str, list[tuple[float, frozenset]]]:
    """Sales by region from filings, for regions with a list of members in data/geo and without the US."""
    held = defaultdict(list)
    if path.exists():
        for r in pd.read_csv(path, keep_default_na=False).to_dict("records"):
            if r["what"] != "sales":
                continue
            try:
                members = frozenset(geo.region_members(r["region"]))
            except ValueError:
                continue  # such as "Rest of world"
            if "US" not in members:
                held[r["ticker"]].append((float(r["share"]), members))
    return dict(held)


def read_companies(accounts: Path, mapping: Path, us_sales: Path | None, exposures: Path | None,
                   debt: Path | None = None) -> list[Company]:
    held = pd.read_csv(accounts, dtype={"ticker": str}).set_index("ticker")
    added = mapping.parent / "accounts_added.csv"  # revenue read by hand from company releases
    if added.exists():
        for r in pd.read_csv(added).to_dict("records"):
            if r["ticker"] in held.index and pd.isna(held.at[r["ticker"], "revenue"]):
                held.at[r["ticker"], "revenue"] = r["revenue"]
    segments = defaultdict(list)
    for row in pd.read_csv(mapping, dtype=str).to_dict("records"):
        role = row["role"].strip()
        if role not in ROLES:
            raise ValueError(f"{row['ticker']}: unknown role {role!r}")
        weight = float(first(row, "weight", "share", default=1))
        segments[row["ticker"]].append((role, first(row, "bea_code", "bea", "code"), weight))
    share, rough = {}, {}
    if us_sales and us_sales.exists():
        frame = pd.read_csv(us_sales)
        for r in frame.to_dict("records"):
            share[r["ticker"]] = first(r, "us_share")
            if pd.notna(r.get("us_low")):
                rough[r["ticker"]] = (r["us_low"], (r["us_low"] + r["us_high"]) / 2, r["us_high"])
    china = {}
    if exposures and exposures.exists():
        frame = pd.read_parquet(exposures).sort_values("accepted_at")
        # The newest figure stands for later filings that give none, if it is not too old.
        recent = frame["accepted_at"] >= frame["accepted_at"].max() - pd.Timedelta(days=1100)
        newest = frame[recent & (frame["class"] == "measured")].drop_duplicates("ticker", keep="last")
        china = {r.ticker: (r.china_share, r.accepted_at.year) for r in newest.itertuples()}
    sales = {k: {"CN": v[0]} for k, v in china.items()}
    folder = mapping.parent
    if (folder / "country_sales.csv").exists():
        for r in pd.read_csv(folder / "country_sales.csv", keep_default_na=False).to_dict("records"):
            sales.setdefault(r["ticker"], {})[r["country"]] = float(r["share"])
            if r["country"] == "CN":
                china[r["ticker"]] = (float(r["share"]), r["fiscal_year"])
    imported = {}
    if (folder / "import_shares.csv").exists():
        for r in pd.read_csv(folder / "import_shares.csv").to_dict("records"):
            if r.get("used") == "yes":
                imported[r["ticker"]] = (r["use_low"], r["use_central"], r["use_high"])
    fuel = {}
    if (folder / "fuel_costs.csv").exists():
        for r in pd.read_csv(folder / "fuel_costs.csv").dropna(subset=["fuel_cost_usd"]).to_dict("records"):
            fuel[r["ticker"]] = r["fuel_cost_usd"] / r["revenue_usd"]
    regions = read_regions(folder / "region_sales.csv")
    made_in, owed = read_links(folder / "links.csv"), read_debt(debt)
    companies = []
    for ticker in sorted(set(held.index) | set(segments)):
        row = held.loc[ticker].to_dict() if ticker in held.index else {}
        parts, notes = segments.get(ticker, []), []
        total = sum(w for *_, w in parts)
        if not parts:
            notes.append("no industry assigned")
        if not np.isfinite(float(first(row, "revenue"))):
            notes.append("accounts missing: percent of revenue only")
        if ticker in china:
            notes.append(f"China share of sales from {china[ticker][1]}")
        found = share.get(ticker)
        companies.append(Company(
            ticker, str(first(row, "company", "name", default=ticker)),
            float(first(row, "revenue")), float(first(row, "cost_of_sales", "cost_of_revenue")),
            float(first(row, "operating_income")),
            [(r, c, w / total) for r, c, w in parts], None if found is None or pd.isna(found) else float(found),
            sales.get(ticker, {}), "; ".join(notes),
            rough.get(ticker), imported.get(ticker), made_in.get(ticker, {}), owed.get(ticker, {}),
            fuel.get(ticker), regions.get(ticker, [])))
    return companies


def run(args: argparse.Namespace) -> None:
    t = load(args.tables)
    companies = read_companies(args.accounts, args.mapping, args.us_sales, args.exposures, args.debt)
    args.out.mkdir(parents=True, exist_ok=True)
    files = sorted(args.shocks.glob("*.json"))
    if args.prune and files:
        for old in args.out.glob("*.csv"):
            if old.stem not in {p.stem for p in files}:
                old.unlink()
    for path in files:
        event = json.loads(path.read_text())
        frame, totals = evaluate(t, event, companies)
        frame.to_csv(args.out / f"{event['id']}.csv", index=False, float_format="%.6g")
        net = frame["profit_effect_central_usd"].sum() / 1e9
        risk = frame["sales_at_risk_central_usd"].sum() / 1e9
        freight = totals["freight_usd"] / 1e9
        print(f"{event['id']}: {len(frame)} companies, duty on 2024 trade "
              f"${totals['duty_usd'] / 1e9:.1f}bn, "
              + (f"extra freight ${freight:.1f}bn, " if freight else "")
              + f"profit effect ${net:.1f}bn, sales at risk ${risk:.1f}bn")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["tables", "buyers", "run"])
    data = Path("/home/user/kgi-data")
    parser.add_argument("--io", type=Path, default=data / "io")
    parser.add_argument("--tables", type=Path, default=data / "impact")
    parser.add_argument("--accounts", type=Path, default=data / "impact/accounts.csv")
    parser.add_argument("--exposures", type=Path, default=data / "exposures/exposures.parquet")
    parser.add_argument("--debt", type=Path, default=data / "live/debt.csv")
    parser.add_argument("--mapping", type=Path, default=Path("data/mapping.csv"))
    parser.add_argument("--us-sales", type=Path, default=Path("data/us_sales.csv"))
    parser.add_argument("--shocks", type=Path, default=Path("shocks"))
    parser.add_argument("--out", type=Path, default=data / "impact/results")
    parser.add_argument("--prune", action="store_true",
                        help="remove results of events that no longer have a file")
    args = parser.parse_args()
    if args.command == "tables":
        for side, v in build(args.io, args.tables).items():
            print(f"{side}: ${v['total'] / 1000:.0f}bn, not mapped {v['unmapped'] / v['total']:.2%}")
        build_buyers(args.io, args.tables)
    elif args.command == "buyers":
        build_buyers(args.io, args.tables)
    else:
        run(args)


if __name__ == "__main__":
    main()
