"""Builds the 2018-2019 US tariff events as shock files, and the 2017 trade table they need.

    python study/hypotheses/build_2018.py shocks    # writes study/hypotheses/shocks/*.json
    python study/hypotheses/build_2018.py trade     # needs BACI_HS17 2017, writes trade.parquet

The rates and dates come from the Federal Register's own records. The product codes do NOT: the
annexes could not be read from this machine (the text pages ask for a human check, and the official
copy at govinfo.gov is blocked). GROUPS is our approximation by four- and six-digit heading. `check`
compares the 2017 imports it covers with the totals that the US government gave for each list.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pandas as pd

from globalintel import impact

HERE = Path(__file__).parent
DATA = Path("/home/user/kgi-data")
OFFICIAL = {"1": 34.0, "2": 16.0, "3": 200.0, "4A": 112.0}  # $bn a year; 4A as commonly quoted
FR = "https://www.federalregister.gov/documents/"


def span(first: int, last: int) -> list[str]:
    return [f"{n:0{4 if first >= 100 else 2}d}" for n in range(first, last + 1)]


# The longest matching prefix decides. "-" means on none of the four lists (list 4B or free).
GROUPS = {
    "1": [*span(8401, 8408), *span(8410, 8413), "8416", "8417", "8419", "8420", *span(8422, 8431),
          *span(8432, 8442), *span(8444, 8449), *span(8452, 8466), "8468", "847170", *span(8474, 8484), "8487",
          "8501", "8502", "8503", "8505", "8514", "8515", "8526", "8530", "8532", "8533", "8535",
          "8536", "8537", "8538", "8540", "8541", "8545", "8546", "8547", "8701", "8702", "8703",
          "8704", "8705", "8709", "8710", "88", "89", "9001", "9002", *span(9005, 9008),
          *span(9010, 9016), "9018", "9020", "9022", *span(9024, 9033)],
    "2": ["3403", "3811", *span(3901, 3917), *span(3919, 3921), "7308", "7614", "8486", "854140",
          "8542", "86", "8711"],
    "3": [*span(2, 24), *span(25, 29), *span(31, 40), "41", "42", "43", "44", "45", "46", "47",
          "48", *span(50, 60), "65", "68", "69", "70", *span(72, 76), *span(78, 81), "82", "83",
          "8409", "8414", "8415", "8418", "8421", "8467", "847150", "847180", "847190", "8472",
          "8473", "8504", "8506", "8507", "8508", "8511", "8512", "851762", "851770", "8531",
          "8534", "8539", "8543", "8544", "8548", "8706", "8707", "8708", "8712", "8714", "8716",
          "9401", "9403", "940410", "940421", "940429", "9405", "9406"],
    "4A": ["3924", "61", "62", "63", "6401", "640391", "640399", "6404", "6405", "6406", "66", "67",
           "6911", "6912", "7013", "71", "7323", "7615", "8211", "8212", "8213", "8214", "8215",
           "8450", "8451", "8470", "8509", "8510", "8513", "8516", "8518", "8519", "8521", "8522",
           "8523", "8525", "8527", "852871", "852872", "8529", "9003", "9004", "9017", "9019",
           "91", "92", "93", "940430", "940490", "9506", "9507", "96", "49", "97"],
    "-": ["8443", "30", "950510", "2844", "8517", "8471", "9503", "9504", "95", "8528", "6402", "6403"],
}
METALS = {
    "steel": (["7206", "7207", "7208", "7209", "721", "722", "7301", "7302", "7304", "7305", "7306"],
              ["AR", "AU", "BR", "KR"]),
    "aluminium": (["7601", "7604", "7605", "7606", "7607", "7608", "7609"], ["AR", "AU"]),
}


def assign(hs6: pd.Series) -> pd.Series:
    """List of each six-digit code by its longest prefix; '-' when none."""
    table = {p: name for name, prefixes in GROUPS.items() for p in prefixes}
    return hs6.map(lambda c: next((table[c[:n]] for n in (6, 4, 2) if c[:n] in table), "-"))


def channel(name: str, rate: float, note: str) -> dict:
    own = GROUPS[name]
    others = [p for k, v in GROUPS.items() if k != name for p in v]
    # A longer prefix of another list takes codes out, unless one of ours is longer still.
    out = [p for p in others if any(p.startswith(o) and p != o for o in own)]
    return {"type": "import_duty", "countries": ["CN"], "hs": own, "exclude_hs": out,
            "rate": round(rate, 4), "note": note}


def metals(north: float) -> list[dict]:
    """Section 232. `north`: share of the year in which Canada and Mexico paid."""
    out = []
    for metal, rate in (("steel", 0.25), ("aluminium", 0.10)):
        codes, free = METALS[metal]
        near = ["CA", "MX"]
        out.append({"type": "import_duty", "countries": ["*"], "exclude_countries": free + near,
                    "hs": codes, "rate": rate, "note": f"Section 232, {metal}"})
        out.append({"type": "import_duty", "countries": near, "hs": codes,
                    "rate": round(rate * north, 4),
                    "note": f"Section 232, {metal}, Canada and Mexico: {north:.0%} of the year"})
    return out


SOURCES = {
    "1": ("2018/06/20/2018-13248", "25% on list 1 from 6 July 2018."),
    "2": ("2018/08/16/2018-17709", "25% on list 2 from 23 August 2018."),
    "3": ("2018/09/21/2018-20610", "10% on list 3 from 24 September 2018."),
    "3b": ("2019/05/09/2019-09681", "List 3 raised from 10% to 25% on 10 May 2019."),
    "4": ("2019/08/20/2019-17865", "List 4 split in two: 4A from 1 September 2019."),
    "4b": ("2019/08/30/2019-18838", "Rate on list 4A set at 15% from 1 September 2019."),
    "s": ("2018/03/15/2018-05478", "Section 232 duty on steel. Only title and date were read."),
    "a": ("2018/03/15/2018-05477", "Section 232 duty on aluminium. Only title and date were read."),
    "n": ("2019/05/23/2019-11002", "May 2019 change for steel. Only title and date were read."),
}
COMMON = [
    "Product codes are OUR approximation by heading, not the official annex, which could not be read.",
    "Built for 2017 trade in the HS 2017 product list. Do not run it on the 2024 trade table.",
    ("Metal codes, the 25% and 10% rates and the exempt countries are from general knowledge, "
     "because the text of the proclamations could not be read here."),
    ("Quotas, product exclusions, refunds, the extra duty on Turkey, washing machines and solar "
     "panels (Section 201) and foreign retaliation are left out."),
]


def event(name: str, title: str, first: str, channels: list, keys: str, extra: list) -> dict:
    links = {"b": "3b", "c": "4b"}
    used = [SOURCES[links.get(k, k)] for k in keys]
    return {"id": name, "title": title, "summary": title + ". For backtests only.", "status": "ended",
            "first_public": first, "as_of": "2026-12-26",
            "sources": [{"url": FR + u, "what it shows": w} for u, w in used],
            "assumptions": extra + COMMON, "confidence": "low on product codes, high on China rates",
            "channels": channels}


def events() -> list[dict]:
    one, two = channel("1", 0.25, "List 1"), channel("2", 0.25, "List 2")
    up = (129 * 0.10 + 236 * 0.25) / 365
    late = 0.15 * 122 / 365
    return [
        event("backtest-lists-1-2-2018", "Section 301 duties of 25% on China lists 1 and 2",
              "2018-06-15", [one, two], "12", ["A full year of both lists."]),
        event("backtest-july-2018", "China list 1 and the metal duties, as of July 2018",
              "2018-03-01", [one, *metals(1.0)], "1sa",
              ["A full year of what was in force at the end of July 2018."]),
        event("backtest-late-2018", "China lists 1 to 3 and the metal duties, end of 2018",
              "2018-03-01", [one, two, channel("3", 0.10, "List 3"), *metals(1.0)], "123sa",
              ["A full year of the rates in force at the end of 2018."]),
        event("backtest-2019", "China lists 1 to 4A and the metal duties, average of 2019",
              "2018-03-01",
              [one, two, channel("3", up, "List 3, average of 2019"),
               channel("4A", late, "List 4A, average of 2019"), *metals(139 / 365)], "123b4csan",
              [("Rates are averages over the days of 2019: list 3 at 10% for 129 days and 25% for "
                "236, list 4A at 15% for 122 days, metals from Canada and Mexico for 139 days.")]),
        event("backtest-china-2019", "China lists 1 to 4A alone, average of 2019", "2018-06-15",
              [one, two, channel("3", up, "List 3, average of 2019"),
               channel("4A", late, "List 4A, average of 2019")], "123b4c",
              ["The same as backtest-2019 without the metal duties."]),
    ]


def trade(source: Path, out: Path) -> None:
    """2017 imports and exports split to industries with the engine's own functions."""
    table = impact.naics_to_bea(impact.sheet(DATA / "io/ImpDet.xlsx", "NAICS Codes"))
    codes = pd.read_csv(DATA / "io/country_codes_V202601.csv", keep_default_na=False)
    codes = codes.set_index("country_code")["country_iso2"]
    codes[490] = "TW"
    raw = pd.read_csv(source, dtype={"k": str})
    old = impact.load(DATA / "impact")
    frames = []
    for side, mine, other, target in (("imports", "j", "i", old.imports_total),
                                      ("exports", "i", "j", old.exports_total)):
        part = raw[raw[mine] == 842]
        part = pd.DataFrame({"hs6": part["k"].str.zfill(6), "country": part[other].map(codes),
                             "value": part["v"] / 1000})
        book = "impconcord22" if side == "imports" else "expconcord22"
        weights = impact.hs_weights(impact.sheet(DATA / f"io/{book}.xlsx", book), table)
        weights["2716"] = {"221100": 1.0}
        weights |= {k: {v: 1.0} for k, v in impact.PRODUCTS.items()}
        weights["854140"] = {impact.SOLAR: 1.0}  # HS 2017 code for solar cells and LEDs
        flat = pd.DataFrame([(h, k, w) for h in part["hs6"].unique()
                             for k, w in weights.get(h, weights.get(h[:4], {})).items()],
                            columns=["hs6", "commodity", "weight"])
        joined = part.merge(flat, on="hs6", how="left")
        lost = joined.loc[joined["commodity"].isna(), "value"].sum() / part["value"].sum()
        print(f"{side} 2017: ${part['value'].sum() / 1000:.0f}bn, not mapped {lost:.2%}")
        joined = joined.dropna(subset=["commodity", "country"])
        joined[side] = joined["value"] * impact.settle(
            joined, pd.Series(target, index=old.c).clip(lower=0))
        frames.append(joined.set_index(["hs6", "country", "commodity"])[side])
    out.mkdir(parents=True, exist_ok=True)
    pd.concat(frames, axis=1).fillna(0.0).reset_index().to_parquet(out / "trade.parquet")
    for name in ("tables.npz", "names.json"):
        shutil.copy(DATA / "impact" / name, out / name)


def check(tables: Path) -> pd.DataFrame:
    """2017 imports from China in each list, against the official totals, $bn."""
    t = pd.read_parquet(tables / "trade.parquet")
    china = t[t["country"] == "CN"].groupby("hs6")["imports"].sum() / 1000
    ours = china.groupby(assign(china.index.to_series())).sum()
    return pd.DataFrame({"ours": ours, "official": pd.Series(OFFICIAL)}).round(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["shocks", "trade", "check"])
    parser.add_argument("--source", type=Path, default=DATA / "backtest/io/us2017.csv")
    parser.add_argument("--tables", type=Path, default=DATA / "backtest/tables2017")
    args = parser.parse_args()
    if args.command == "trade":
        trade(args.source, args.tables)
    elif args.command == "shocks":
        for e in events():
            (HERE / "shocks" / f"{e['id']}.json").write_text(
                json.dumps(e, indent=1, ensure_ascii=False) + "\n")
    else:
        print(check(args.tables))


if __name__ == "__main__":
    main()
