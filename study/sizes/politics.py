"""US trade after sanctions, trade agreements and coups. See docs/event-sizes.md.

    uv run python study/sizes/politics.py FOLDER     # the folder of measure.py

Rules set before any result was seen: 12 months from the month after the event, against the 12 months before it,
less the middle change of all countries. At least 50 million dollars a year before. The year before that is a
check: a fall that had already begun is not the work of the event.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from measure import FLOOR, against_the_rest, fetch, middle, trade

# US executive orders by day of signature, from the Federal Register. The first of its sort for a country, then
# another only if five years have passed. Broad: against the government or against trade, by the title.
BROAD = """1994-05 Haiti; 1995-05 Iran; 1997-05 Burma; 1997-11 Sudan; 1998-06 Serbia and Montenegro; 2003-07 Burma
2004-05 Syria; 2004-07 Liberia; 2006-10 Sudan; 2011-02 Libya; 2011-08 Syria; 2012-02 Iran; 2017-08 Venezuela
2018-08 Iran; 2022-03 Russia"""
# Against single persons and firms.
PERSONS = """2003-03 Zimbabwe; 2006-02 Cote d'Ivoire; 2006-06 Belarus; 2006-10 Democratic Republic of Congo
2007-08 Lebanon; 2010-04 Somalia; 2012-05 Republic of Yemen; 2014-03 Russia; 2014-04 South Sudan
2014-05 Central African Republic; 2015-03 Venezuela; 2015-11 Burundi; 2018-11 Nicaragua; 2019-07 Mali
2021-02 Burma; 2021-04 Russia; 2021-08 Belarus; 2021-09 Ethiopia; 2023-05 Sudan"""
# Presidential proclamations "To Implement ...", Federal Register. Month in which duties began to fall.
DEALS = """2004-01 Chile; 2004-01 Singapore; 2005-01 Australia; 2006-01 Morocco; 2006-03 El Salvador; 2006-04 Honduras
2006-04 Nicaragua; 2006-07 Guatemala; 2006-08 Bahrain; 2007-03 Dominican Republic; 2009-01 Costa Rica
2009-01 Oman; 2009-02 Peru; 2012-03 Korea, South; 2012-05 Colombia; 2012-10 Panama"""
# Successful coups since 1990: Powell and Thyne, Global Instances of Coups, version of August 2026.
COUPS = """1991-02 Thailand; 1991-03 Mali; 1991-04 Lesotho; 1991-09 Haiti; 1992-01 Algeria; 1992-04 Afghanistan
1992-04 Sierra Leone; 1993-11 Nigeria; 1994-04 Rwanda; 1994-07 Gambia; 1994-08 Lesotho; 1995-06 Qatar
1996-01 Sierra Leone; 1996-01 Niger; 1996-07 Burundi; 1997-05 Sierra Leone; 1997-07 Cambodia; 1999-04 Niger
1999-04 Comoros; 1999-05 Guinea-Bissau; 1999-10 Pakistan; 1999-12 Cote d'Ivoire; 2000-05 Fiji
2003-03 Central African Republic; 2003-07 Sao Tome and Principe; 2003-09 Guinea-Bissau; 2005-02 Togo
2005-08 Mauritania; 2006-09 Thailand; 2006-12 Fiji; 2008-08 Mauritania; 2008-12 Guinea; 2009-03 Madagascar
2009-06 Honduras; 2010-02 Niger; 2011-02 Egypt; 2012-02 Maldives; 2012-03 Mali; 2012-04 Guinea-Bissau
2013-07 Egypt; 2014-02 Ukraine; 2014-05 Thailand; 2014-10 Burkina Faso; 2017-11 Zimbabwe; 2019-04 Sudan
2020-08 Mali; 2021-02 Burma; 2021-04 Chad; 2021-05 Mali; 2021-09 Guinea; 2021-10 Sudan; 2022-01 Burkina Faso
2022-09 Burkina Faso; 2023-07 Niger; 2023-08 Gabon; 2024-08 Bangladesh"""


def cases(text: str) -> list[tuple[pd.Period, str]]:
    parts = [p.strip().split(" ", 1) for p in text.replace("\n", ";").split(";") if p.strip()]
    return [(pd.Period(month, "M"), land) for month, land in parts]


def main() -> None:
    folder = Path(sys.argv[1])
    fetch(folder)
    flows = trade(folder)
    end = flows["both"].index[flows["both"].sum(axis=1) > 0].max()
    for kind, text in (("broad sanctions", BROAD), ("persons only", PERSONS), ("trade agreement", DEALS),
                       ("coup", COUPS)):
        for name, flow in flows.items():
            told = []
            for label, start in (("year before", -12), ("first year", 1), ("second year", 13)):
                found = []
                for t, land in cases(text):
                    if land not in flow or t + start + 11 > end:
                        continue
                    base = flow.loc[t - 24:t - 13] if start < 0 else flow.loc[t - 12:t - 1]
                    change = against_the_rest(flow.loc[t + start:t + start + 11].sum(), base.sum(), FLOOR)
                    if pd.notna(change[land]):
                        found.append((change[land], land))
                told.append(f"{label} {middle(*map(list, zip(*found, strict=True)))}")
            print(f"{kind:16} {name:11} " + "; ".join(told))


if __name__ == "__main__":
    main()
