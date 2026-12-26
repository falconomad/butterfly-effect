"""A small table that lets the page answer "what if" questions itself. Method: docs/scenarios.md.

    python -m globalintel.whatif        # writes DATA/site/whatif.json

Every number is the effect of one standard step on one company, so the page can scale and add.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime

import numpy as np

from globalintel import impact as im

LIMIT = 1_500_000  # bytes
EU = ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT",
      "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"]
PARTNERS = {
    "CN": "China", "MX": "Mexico", "CA": "Canada", "DE": "Germany", "JP": "Japan", "VN": "Vietnam",
    "KR": "South Korea", "TW": "Taiwan", "IE": "Ireland", "IN": "India", "IT": "Italy",
    "GB": "United Kingdom", "CH": "Switzerland", "TH": "Thailand", "FR": "France",
    "MY": "Malaysia", "ID": "Indonesia", "BR": "Brazil", "SG": "Singapore", "NL": "Netherlands",
    "BE": "Belgium", "ES": "Spain", "IL": "Israel", "TR": "Turkey", "BD": "Bangladesh",
    "KH": "Cambodia", "EU_REST": "Other EU countries", "REST": "All other countries"}


def chapters(*spans: tuple[int, int]) -> list[str]:
    return [f"{n:02}" for a, b in spans for n in range(a, b + 1)]


# Every product code is in exactly one group.
COMPUTERS = ["8471", "8473", "8517", "8528"]
CHIPS = ["8541", "8542"]
GOODS = {
    "food": ("Food, drink and tobacco", chapters((1, 24)), []),
    "energy": ("Oil, gas, coal and minerals", chapters((25, 27)), []),
    "medicine": ("Medicines", ["30"], []),
    "chemicals": ("Chemicals, plastics and rubber", chapters((28, 29), (31, 40)), []),
    "wood": ("Wood, paper, stone and glass", chapters((44, 49), (68, 71)), []),
    "clothes": ("Clothes, shoes and bags", chapters((41, 43), (50, 67)), []),
    "metals": ("Metals and metal goods", chapters((72, 83)), []),
    "machines": ("Machines", ["84"], COMPUTERS),
    "computers": ("Computers, phones and screens", COMPUTERS, []),
    "electrical": ("Chips and electrical goods", ["85"], COMPUTERS),
    "vehicles": ("Cars, trucks and parts", ["87"], []),
    "other": ("Aircraft, instruments, furniture, toys and the rest",
              ["86", "88", "89", *chapters((90, 99))], []),
}
OIL = [  # the ratio of fuel to crude, and the makers' share, are those of the Hormuz event file
    {"type": "input_price", "bea": ["211000"], "users": ["324110"], "change": 0.1,
     "makers_share_low": 0.5, "makers_share": 0.6, "makers_share_high": 0.8,
     "not_makers": ["EQT", "EXE"]},
    {"type": "input_price", "bea": ["324110"], "change": 0.0643}]
STEPS = {  # id: label, unit of one step, channels, column of the result
    "oil": ("Oil price", "+10%", OIL, "profit"),
    "steel": ("Steel price", "+10%", [
        {"type": "input_price", "bea": ["331110", "331200"], "change": 0.1}], "profit"),
    "aluminium": ("Aluminium price", "+10%", [
        {"type": "input_price", "bea": ["331313", "33131B"], "change": 0.1}], "profit"),
    "copper": ("Copper price", "+10%", [
        {"type": "input_price", "bea": ["331420"], "change": 0.1},
        {"type": "input_price", "bea": ["212230"], "users": ["3314"], "change": 0.1}], "profit"),
    "rates": ("US interest rates", "+1 percentage point", [
        {"type": "interest_rate", "change": 0.01}], "profit"),
    "dollar": ("Dollar against all other currencies", "+10%", [
        {"type": "currency", "countries": ["*"], "change": 0.1}], "profit"),
    "dollar_sales": ("Dollar against all other currencies: sales", "+10%", [
        {"type": "currency", "countries": ["*"], "change": 0.1}], "sales_change"),
    "defence": ("US defence spending", "+10%", [
        {"type": "demand", "buyer": "defence", "change": 0.1,
         "stated_share": {"GD": 0.68, "NOC": 0.84, "LHX": 0.75}}], "profit"),
    "defence_sales": ("US defence spending: sales", "+10%", [
        {"type": "demand", "buyer": "defence", "change": 0.1,
         "stated_share": {"GD": 0.68, "NOC": 0.84, "LHX": 0.75}}], "sales_change"),
    "china_sales": ("Sales to China", "-10%", [
        {"type": "foreign_sales_limit", "countries": ["CN"], "share": 0.1}], "sales_at_risk"),
}
NOTES = [
    "Each figure is for one full year and one step, in millions of dollars. Two steps count twice.",
    "Add the figures of different steps. Add costs and gains, but never add lost sales to them.",
    ("The low and high figures of a duty come from the central one, times a factor per company "
     "and group of goods. The full engine gives slightly other figures: the difference, as a "
     "share of the central figure, is in `range_error`. The central figure is exact."),
    ("Not additive: when duties on a company's own product reach 10% on average, the full engine "
     "stops charging that company for imports of it. The table does not, so it shows too much "
     "cost for protected makers."),
    ("Not additive: a price rise for steel and one for aluminium each count what suppliers pass "
     "on. Together the full engine gives slightly less."),
    ("Large steps are less reliable. At high duties buyers switch to other countries, and at "
     "high prices they use less."),
    "A step can be negative: a duty that ends, or an oil price that falls.",
    "For banks the effect of interest rates is empty, because we do not estimate it.",
]


def where(country: str, partners: dict) -> dict:
    """The countries behind one line of the table."""
    if country == "EU_REST":
        return {"countries": [c for c in EU if c not in partners]}
    if country == "REST":
        return {"countries": ["*"], "exclude_countries": sorted({*partners, *EU})}
    return {"countries": [country]}


def duty_table(t: im.Tables, firms: list, cap: np.ndarray, partners: dict, goods: dict
               ) -> np.ndarray:
    """Profit effect of +10 points, $m: levels x firms x partners x goods."""
    out = np.zeros((3, len(firms), len(partners), len(goods)))
    for p, country in enumerate(partners):
        for n, (_, hs, without) in enumerate(goods.values()):
            shock = im.duty_costs(t, [where(country, partners) | {
                "type": "import_duty", "hs": hs, "exclude_hs": without, "rate": 0.1}])
            for f, firm in enumerate(firms):
                if firm.revenue > 0:
                    cost = im.company_costs(t, shock, firm, False, cap)
                    out[:, f, p, n] = -(cost["direct"] + cost["suppliers"]) * firm.revenue / 1e6
    return out


def ranges(table: np.ndarray) -> tuple[np.ndarray, dict]:
    """Low and high over central, per firm and goods, and how far that is from the engine.

    The error is measured for all goods of one partner together, against the engine's own range,
    for companies with an effect of at least $1m.
    """
    whole = table.sum(axis=2)
    middle = np.where(whole[1] != 0, whole[1], 1.0)
    factor = np.where(whole[1] != 0, whole / middle, 1.0)
    rough = (table[1] * factor[:, :, None, :]).sum(axis=3)
    exact = table.sum(axis=3)
    size = np.abs(exact[1])
    big = size >= 1
    gap = np.abs(rough - exact)[:, big] / size[big] if big.any() else np.zeros(1)
    return factor, {k: round(float(np.percentile(gap, n)), 3)
                    for k, n in (("median", 50), ("p95", 95), ("largest", 100))}


def short(value: float, digits: int = 3) -> float | int | None:
    if not np.isfinite(value):
        return None
    if abs(value) < 0.005:
        return 0
    found = round(float(f"{value:.{digits}g}"), 2)
    return int(found) if found.is_integer() else found


def build(t: im.Tables, firms: list, partners: dict = PARTNERS, goods: dict = GOODS,
          steps: dict = STEPS) -> dict:
    cap = im.import_cap(t, firms)
    table = duty_table(t, firms, cap, partners, goods)
    factor, error = ranges(table)
    rows = {}
    for f, firm in enumerate(firms):
        if firm.revenue > 0:
            rows[firm.ticker] = {
                "duty": [short(v) for v in table[1, f].ravel()],
                "range": [[short(v) for v in factor[level, f]] for level in (0, 2)], "steps": []}
    for name, (_, _, channels, column) in steps.items():
        frame, _ = im.evaluate(t, {"id": name, "channels": channels}, firms)
        for r, firm in zip(frame.to_dict("records"), firms, strict=True):
            if firm.ticker not in rows:
                continue
            key = {"profit": "profit_effect"}.get(column, column)
            values = [short(r[f"{key}_{x}_usd"] / 1e6) for x in im.LEVELS]
            unknown = name == "rates" and im.interest_cost(firm, channels[0]) is None
            rows[firm.ticker]["steps"].append(
                None if unknown else 0 if not any(values) else values)
    return {
        "version": 1, "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "unit": "millions of dollars a year; costs are negative", "evidence_class": "scenario",
        "duty_step": "+10 percentage points", "partners": list(partners.items()),
        "goods": [[k, v[0]] for k, v in goods.items()],
        "duty_layout": "duty[p * number of goods + g]; range[0][g] low and range[1][g] high factor",
        "range_error": error, "steps": [
            {"id": k, "label": v[0], "step": v[1], "shows": v[3]} for k, v in steps.items()],
        "groups": {"EU": [c for c in partners if c in EU or c == "EU_REST"]}, "notes": NOTES, "companies": rows}


def main() -> None:
    from globalintel.transmission import add_inputs, inputs

    parser = argparse.ArgumentParser()
    add_inputs(parser)
    args = parser.parse_args()
    t, firms = inputs(args)
    data = build(t, firms)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(text.encode()) > LIMIT:
        raise ValueError(f"whatif.json is {len(text.encode())} bytes, over {LIMIT}")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "whatif.json").write_text(text)
    print(f"{len(data['companies'])} companies, {len(text.encode()) / 1e6:.2f} MB, "
          f"range error {data['range_error']}")


if __name__ == "__main__":
    main()
