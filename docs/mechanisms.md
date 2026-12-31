# How events reach companies: every mechanism, and what the engine does with it

State: 31 December 2026, score version 8. `Counted` means that it moves the score. `Shown` means that the site or
the API tells it, without a number in the score. `Missing` means that the engine does not have it. No mechanism is
counted only because two companies are linked: each needs the named good, place or partner of a filing or of
official statistics.

| Mechanism | Hurts | Helps | State | Rests on |
| --- | --- | --- | --- | --- |
| **Trade** | | | | |
| Import duty | who buys the goods abroad | makers of the same goods in the US | Cost counted. The gain only for steel and aluminium, else noted | duty rate × imports of the industry; 2025 costs that 30 companies stated: median ratio 1.00 |
| Duty of another country on US goods | who sells there | nobody named | Counted, only sellers | sales share of filings |
| Export limit of the US | who sells the good there | nobody named | Counted for measures with a file | sales share of filings |
| Export limit of another country on a good | who uses the good | who makes it | Counted since version 8 | materials named in filings or energy use of the industry |
| Trade agreement | nobody named | who sells or buys there | Counted, half size | past trade: +2% |
| Trade moves to other countries | | | Missing | figures assume that buyers stay, so costs are too high |
| Quotas | | | Missing as an own rule | |
| **Supply** | | | | |
| War, coup, unrest at a place | who sells, owns or makes there | none | Counted | 47 wars: trade -14% in the first year |
| Disaster at a place | the same | none | Counted, a quarter | no effect left in the trade of 12 months |
| A named supplier or customer is hit | its partner | none, on purpose | Counted, one step | a loss there is documented; that a gain is passed on is not |
| Shortage of a good | who uses it | who makes it: noted in measures, counted in news | Counted | named good and a real event |
| Stocks of goods and other sources | | | Missing | stocks are known for 298 companies, but not how long they last per good |
| **Commodities** | | | | |
| Oil, gas, copper, aluminium, gold, maize, coffee | users | makers | Counted, by the price against a year ago | official or World Bank prices |
| Power cuts and power prices | | | Shown only as news | |
| **Money** | | | | |
| US interest rates | who has floating debt or debt due soon | who holds cash | Counted | debt and cash of filings; 75% of cash earns interest is an assumption |
| Currency | who sells abroad when the dollar rises | the same when it falls | Counted | 494 companies: 0.83 of a move shows in sales |
| Credit conditions, liquidity, bank failures | | | Missing | |
| **Demand** | | | | |
| Less travel, less spending in a region | cruise lines, airlines and similar | | Direction shown, counted where a filing gives the share | published studies, `industry_paths.csv` |
| Government spending and contracts | | who sells to the government | Shown for 25 companies with a share | |
| Consumer or business demand in the US | | | Missing | |
| **Rules** | | | | |
| Sanctions on a country | who trades there | none | Counted, a full embargo three times | past trade: -15% |
| Sanctions on single firms or persons | | | Counted at a tenth | judgement; the data do not settle it |
| Fine or settlement of one company | that company | none | Counted, one fifth a year | amount stated in several headlines |
| Lawsuit, ban, investigation or hack of one company | that company | none | Direction shown | no size known |
| New rules for a whole industry | | | Missing | |
| **Transport** | | | | |
| Freight rates | who imports by sea | none | Counted, by the rate against a year ago | freight index |
| A closed strait or canal | | | Counted only through freight and oil prices | so that it is not counted twice |
| Ports, railways, pipelines | | | Counted only as a place abroad | an outage inside the US reaches no company |
| **Labour** | | | | |
| Strikes, wages, migration rules | | | Missing | |

## Rules against counting twice

1. Where a price is measured, the news about it adds nothing.
2. A measure with a file of its own replaces the news about it.
3. A storyline counts once per rule and place. Repeated news fades.
4. The step from partner to partner counts only if the event does not reach the company itself.

## Why gains are not passed on to partners

A supplier that loses a plant stops deliveries, and customers lose about 2 points of sales growth when the part is hard to replace
(`data/mechanisms.csv`). A supplier that earns more does not have to give
anything to its customers. Without evidence for a size we leave it out. This makes scores a little too low where
partners do well. It is one reason why most scores are below 50.

## What a replay of 40 past events showed

Of 37 events that the engine understood, 14 reached a company through the news alone (`study/replay`). The others work
through prices (rates, oil, freight), or they belong to one of the lines marked `Missing`. The largest holes are
damage inside the US (Colonial Pipeline, Baltimore), bank failures and rules for a whole industry.
