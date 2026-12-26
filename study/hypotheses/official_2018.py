"""Second version of the 2018-2019 tariff events: product lists from the official annexes.

    python study/hypotheses/official_2018.py lists    # writes lists_2018.csv from the annexes
    python study/hypotheses/official_2018.py shocks   # writes shocks/official-*.json
    python study/hypotheses/official_2018.py check    # against the official totals and version one

The annexes are scans in the Federal Register with a machine-read text layer, taken from
www.govinfo.gov (PDF, `pdftotext -layout`) and kept in kgi-data/backtest/official. Annex A holds
the binding list and Annex B repeats it with descriptions. Both are read and compared.

Tariff lines have eight digits and the trade data has six. Each six-digit product gets the share
of its lines that is on a list. All lines of lists 1 to 4B together stand for "its lines".
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd
from build_2018 import OFFICIAL, assign

HERE = Path(__file__).parent
DATA = Path("/home/user/kgi-data/backtest")
NOTICES = {"1": "2018-13248", "2": "2018-17709", "3": "2018-20610", "4": "2019-17865"}
STATED = {"1": 818, "2": 279, "3": 5745}  # number of lines that each notice states
# Read by hand where the text layer lost the last digits of a line; Annex B has it in full.
BY_HAND = {"1": ["9033.00.90"]}
# Notice 2018-21303: new wood codes from 1 October 2018, and two fish codes taken off the list.
WOOD_OUT = """4401.10.00 4403.92.00 4407.10.01 4412.32.32 4401.39.40 4403.99.00 4407.99.01
4412.32.57 4403.10.00 4406.10.00 4412.32.06 4403.20.00 4406.90.00 4412.32.26""".split()  # noqa: SIM905
WOOD_IN = """4401.11.00 4401.12.00 4401.39.41 4401.40.00 4403.11.00 4403.12.00 4403.21.00 4403.22.00
4403.23.00 4403.24.00 4403.25.00 4403.26.00 4403.93.00 4403.94.00 4403.95.00 4403.96.00 4403.97.00
4403.98.00 4403.99.01 4406.11.00 4406.12.00 4406.91.00 4406.92.00 4407.11.00 4407.12.00 4407.19.05
4407.19.06 4407.19.10 4407.96.00 4407.97.00 4407.99.02 4412.33.06 4412.33.26 4412.33.32 4412.33.57
4412.34.26 4412.34.32 4412.34.57""".split()  # noqa: SIM905
FISH_OUT = ["0304.81.10", "0304.81.50"]
# Proclamation 9705, clause 1: 7206.10 to 7216.50, 7216.99 to 7301.10, 7302.10, 7302.40 to
# 7302.90, 7304.10 to 7306.90. Proclamation 9704, clause 1: the aluminium headings, and castings
# under 7616.99.51.60 and .70, which are too small a part of 761699 to count here.
STEEL = [*(str(n) for n in range(7206, 7216)), *(f"7216{n}" for n in (10, 21, 22, 31, 32, 33, 40, 50, 99)),
         *(str(n) for n in range(7217, 7230)), "730110", "730210", "730240", "730290", "7304", "7305",
         "7306"]
ALUMINIUM = ["7601", "7604", "7605", "7606", "7607", "7608", "7609"]


def annexes(number: str) -> dict[str, str]:
    text = (DATA / "official" / f"{number}.txt").read_text()
    marks = [(m.start(), m[1]) for m in re.finditer(r"^\s*ANNEX\s?([A-D])\s*$", text, re.MULTILINE)]
    ends = [m[0] for m in marks[1:]] + [len(text)]
    out: dict[str, str] = defaultdict(str)
    for (start, name), end in zip(marks, ends, strict=True):
        out[name] += text[start:end]
    return out


def codes(text: str) -> tuple[set[str], set[str]]:
    """Whole eight-digit lines, and lines of which only ten-digit parts are named."""
    whole = set(re.findall(r"(?<![\d.])(\d{4}\.\d{2}\.\d{2})(?![\d.])", text))
    part = set(re.findall(r"(?<![\d.])(\d{4}\.\d{2}\.\d{2})\d{2}(?![\d.])", text))
    part |= set(re.findall(r"(?<![\d.])(\d{4}\.\d{2}\.\d{2})\.\d{2}(?![\d.])", text))
    drop = ("98", "99")
    return ({c for c in whole if not c.startswith(drop)},
            {c for c in part if not c.startswith(drop)})


def lists() -> list[dict]:
    rows = []
    for name, number in NOTICES.items():
        text = annexes(number)
        for label, binding, repeat in ([(name, "A", "B")] if name != "4" else
                                       [("4A", "A", "B"), ("4B", "C", "D")]):
            whole, part = codes(text[binding])
            # Such a line is also named without its last digits where its parts are introduced.
            whole = (whole | set(BY_HAND.get(label, []))) - part
            again = codes(text[repeat])
            print(f"list {label}: {len(whole)} whole and {len(part)} partial lines, stated "
                  f"{STATED.get(label, 'nothing')}; not in the second annex: "
                  f"{sorted((whole | part) - again[0] - again[1])}")
            if label == "3":
                whole = whole - set(WOOD_OUT) - set(FISH_OUT) | set(WOOD_IN)
            rows += [{"hts8": c, "list": label, "part": int(c in part)} for c in sorted(whole | part)]
    return rows


def shares() -> pd.DataFrame:
    """Share of the lines of each six-digit product on each list.

    A line named on several lists is divided equally among them. One that is on a list only in part
    counts half.
    """
    table = pd.read_csv(HERE / "lists_2018.csv", dtype=str)
    table["hs6"] = table["hts8"].str.replace(".", "").str[:6]
    # Refined oil is one group in the trade data.
    table.loc[table["hts8"].str.startswith("2710"), "hs6"] = "271000"
    named = table.groupby("hts8")["list"].transform("nunique")
    table["weight"] = 1 / named.where((named > 1) | (table["part"] == "0"), 2)
    lines = table.groupby("hs6")["hts8"].nunique()
    return table.groupby(["hs6", "list"])["weight"].sum().unstack(fill_value=0).div(lines, axis=0)


def china(rates: dict[str, float]) -> list[dict]:
    """One channel per rate, so that no two channels cover the same product."""
    table = shares()
    total = sum(table[name] * rate for name, rate in rates.items()).round(3)
    out = []
    for rate, group in total[total > 0].groupby(total):
        hs = sorted("2710" if c == "271000" else c for c in group.index)
        out.append({"type": "import_duty", "countries": ["CN"], "hs": hs, "rate": float(rate)})
    return out


def metals(north: float, turkey: float) -> list[dict]:
    """north: share of the year in which Canada and Mexico paid. turkey: average rate on steel."""
    near, out = ["CA", "MX"], []
    for codes_, rate, free in ((STEEL, 0.25, ["AR", "AU", "BR", "KR"]), (ALUMINIUM, 0.10, ["AR", "AU"])):
        special = ["TR"] if codes_ is STEEL else []
        out.append({"type": "import_duty", "countries": ["*"], "hs": codes_, "rate": rate,
                    "exclude_countries": free + near + special})
        out.append({"type": "import_duty", "countries": near, "hs": codes_,
                    "rate": round(rate * north, 4)})
        if special:
            out.append({"type": "import_duty", "countries": special, "hs": codes_,
                        "rate": round(turkey, 4)})
    return out


GOV = "https://www.govinfo.gov/content/pkg/FR-"
SOURCES = {
    "1": ("2018-06-20/pdf/2018-13248.pdf", "List 1: 818 lines, 25% from 6 July 2018."),
    "2": ("2018-08-16/pdf/2018-17709.pdf", "List 2: 279 lines, 25% from 23 August 2018."),
    "3": ("2018-09-21/pdf/2018-20610.pdf", "List 3: 5,745 lines, 10% from 24 September 2018."),
    "3c": ("2018-09-28/pdf/2018-21303.pdf", "List 3: new wood codes, two fish codes removed."),
    "3b": ("2019-05-09/pdf/2019-09681.pdf", "List 3 raised to 25% on 10 May 2019."),
    "4": ("2019-08-20/pdf/2019-17865.pdf", "List 4A from 1 September 2019; list 4B was never charged."),
    "4b": ("2019-08-30/pdf/2019-18838.pdf", "Rate on list 4A set at 15%."),
    "s": ("2018-03-15/pdf/2018-05478.pdf", "Steel: codes and 25%."),
    "a": ("2018-03-15/pdf/2018-05477.pdf", "Aluminium: codes and 10%."),
    "n": ("2019-05-23/pdf/2019-11002.pdf", "Steel: all exempt countries by date, and Turkey's 50%."),
    "q": ("2018-06-05/pdf/2018-12137.pdf", "Aluminium: only Argentina and Australia exempt from June."),
}
COMMON = [
    "Second version. Product codes are the official annexes, read from the Federal Register.",
    "Built for 2017 trade in the HS 2017 product list. Do not run it on the 2024 trade table.",
    ("Lists are at eight digits and trade at six. A product with some of its lines on a list pays "
     "that share of the rate. Lines count equally, whatever their trade."),
    ("Quotas, product exclusions, refunds, washing machines and solar panels (Section 201) and "
     "foreign retaliation are left out."),
]


def event(name: str, title: str, first: str, channels: list, keys: list, extra: list) -> dict:
    return {"id": name, "title": title, "summary": title + ". For backtests only.", "status": "ended",
            "first_public": first, "as_of": "2026-12-26",
            "sources": [{"url": GOV + SOURCES[k][0], "what it shows": SOURCES[k][1]} for k in keys],
            "assumptions": extra + COMMON, "confidence": "high on codes and rates",
            "channels": channels}


def events() -> list[dict]:
    up = (129 * 0.10 + 236 * 0.25) / 365
    late = 0.15 * 122 / 365
    turkey = (140 * 0.50 + 225 * 0.25) / 365
    full = {"1": 0.25, "2": 0.25, "3": up, "4A": late}
    third = ["1", "2", "3", "3c", "3b", "4", "4b"]
    return [
        event("official-july-2018", "China list 1 and the metal duties, as of July 2018",
              "2018-03-01", china({"1": 0.25}) + metals(1.0, 0.25), ["1", "s", "a", "q"],
              ["A full year of what was in force at the end of July 2018."]),
        event("official-late-2018", "China lists 1 to 3 and the metal duties, end of 2018",
              "2018-03-01", china({"1": 0.25, "2": 0.25, "3": 0.10}) + metals(1.0, 0.50),
              ["1", "2", "3", "3c", "s", "a", "n", "q"],
              ["A full year of the rates in force at the end of 2018."]),
        event("official-2019", "China lists 1 to 4A and the metal duties, average of 2019",
              "2018-03-01", china(full) + metals(139 / 365, turkey), [*third, "s", "a", "n", "q"],
              [("Rates are averages over the days of 2019: list 3 at 10% for 129 days and 25% for "
                "236, list 4A at 15% for 122 days, metals from Canada and Mexico for 139 days, "
                "Turkish steel at 50% for 140 days.")]),
        event("official-china-2019", "China lists 1 to 4A alone, average of 2019", "2018-06-15",
              china(full), third, ["The same as official-2019 without the metal duties."]),
    ]


def check() -> None:
    t = pd.read_parquet(DATA / "tables2017/trade.parquet")
    value = t[t["country"] == "CN"].groupby("hs6")["imports"].sum() / 1000
    table = shares().reindex(value.index).fillna(0)
    first = value.groupby(assign(value.index.to_series())).sum()
    print(pd.DataFrame({"stated": pd.Series(OFFICIAL), "version 1": first,
                        "version 2": table.mul(value, axis=0).sum()}).round(1))
    print(f"off every list: ${(value * (1 - table.sum(axis=1))).sum():.0f}bn of ${value.sum():.0f}bn")
    whole = (table > 0).sum(axis=1).le(1) & table.sum(axis=1).round(6).isin([0, 1])
    print(f"on one list with all lines, or on none: {value[whole].sum() / value.sum():.0%} of value")
    old = assign(value.index.to_series())
    main = table.assign(none=1 - table.sum(axis=1)).idxmax(axis=1).replace({"none": "-", "4B": "-"})
    print(f"same list as in version 1: {value[old == main].sum() / value.sum():.0%} of value")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["lists", "shocks", "check"])
    command = parser.parse_args().command
    if command == "lists":
        with (HERE / "lists_2018.csv").open("w", newline="") as file:
            out = csv.DictWriter(file, ["hts8", "list", "part"], lineterminator="\n")
            out.writeheader()
            out.writerows(lists())
    elif command == "shocks":
        for e in events():
            path = HERE / "shocks" / f"{e['id']}.json"
            path.write_text(json.dumps(e, indent=1, ensure_ascii=False) + "\n")
            print(e["id"], len(e["channels"]), "channels")
    else:
        check()


if __name__ == "__main__":
    main()
