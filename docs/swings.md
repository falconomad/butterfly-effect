# Exchange rates and raw material prices

Some news reaches US companies only through a price: a rate decision of the ECB through the euro, a mine
strike through copper. We cannot measure the effect of such a story by itself. We can measure the price.
`src/globalintel/swings.py` compares it with a year ago and makes one event from it, with real figures.

```
python -m globalintel.swings --data DATA      # writes DATA/swings/*.json, part of the daily run
```

| Event | Source | Compared |
| --- | --- | --- |
| US dollar against 11 currencies | European Central Bank, reference rates | Last 30 days with the same days a year ago |
| Copper, aluminium, gold, maize, coffee | World Bank, "Pink Sheet" (CC BY 4.0) | Last 3 months with the same months a year ago |
| US natural gas | EIA, Henry Hub | Last 30 days with the same days a year ago |

The smallest and largest change in the window are the low and the high case. A material that moved less than
5% gives no event. A series older than 100 days gives none either. Nothing is forecast.

News about these prices, and about interest rates of other central banks, is tied to the event by the rules in
`data/event_measures.csv` and is not counted a second time. That link says "it works through this price". It does
not say that the story caused the change.

## What a company gets

- **Currency.** Sales there x part in local money x change x usual margin (`docs/impact.md`). A stronger dollar
  is a loss. Costs in the same country move too, so these sales are worth less but are not lost.
- **Where it sells.** First its sales by country in the filing. Else its sales in a region, spread over the
  countries like US exports. Else US exports of its industry, with a range from zero to twice that.
- **Materials.** Makers earn the change, users pay it, and their customers pay part of it.

## The part in local money

| Goods | Low | Central | High |
| --- | --- | --- | --- |
| Oil, metals, chips, storage, chip tools, aircraft | 0% | 10% | 30% |
| Software, data, computers, network gear | 20% | 50% | 80% |
| All other | 50% | 80% | 100% |

These are our judgement. What supports them: 96% of US exports are invoiced in dollars
([BLS, 2025](https://www.bls.gov/opub/mlr/2025/article/the-role-of-foreign-currencies-in-bls-import-and-export-price-indexes.htm)),
but large companies sell most of it through their own firms abroad, in local money. Western Digital and Sandisk write
that their prices are "substantially U.S. dollar denominated" (annual reports,
[1](https://investor.wdc.com/static-files/f97228d0-28c2-4360-8fed-f8ddfa15020e),
[2](https://investor.sandisk.com/static-files/11d54418-0d36-4853-955a-72db293e1da6)).

## Checked against real sales

`study/currency` compares the growth of quarterly sales since 2012 (SEC, 494 companies, 60 quarters) with the move of
the currencies where each company sells. Sector and quarter are taken out. The rule was fixed before the first look.
The number is the part of a currency's move that shows in sales. The engine assumes 0.8 for most goods.

| Companies | Measured | 95% range |
| --- | --- | --- |
| All | 0.83 | 0.54 to 1.12 |
| Most goods (we assume 0.8) | 1.02 | 0.63 to 1.46 |
| Software, computers (0.5) | 0.10 | -0.53 to 0.75 |
| Oil, metals, chips (0.1) | 0.54 | -0.27 to 1.23 |
| Only those whose filing gives the euro share | 0.18 | -0.79 to 0.86 |
| Check: the currency move of the next year | -0.11 | -0.47 to 0.27 |

- Over all companies the figure fits our assumption, and the check gives nothing, as it should.
- The small groups are too uncertain to say anything. We did not change the values after seeing them.
- It tests sales. Profit is tested below. The shares by country are those of today, used for all years.

## Checked against reported profit

`study/profit` asks whether the effect we work out shows in operating income. For each quarter since 2011 it takes
the real price moves, works out the effect with the engine, and compares it with the change in operating income as a
part of sales (SEC, 415 companies, 64 quarters). Sector and quarter are taken out. The rule was fixed before the
first look. 1 would mean that the engine is right on average, 0 that it says nothing.

| Part | Measured | 95% range | Same with prices of the next year | Verdict |
| --- | --- | --- | --- | --- |
| Everything in one number | 0.32 | 0.22 to 0.46 | -0.07 (-0.17 to 0.02) | direction shown, size not |
| Makers of oil, gas, copper, fertiliser | 0.34 | 0.24 to 0.48 | -0.09 (-0.19 to 0.00) | direction shown, size not |
| Users of materials | -0.53 | -1.10 to 0.19 | 0.79 (-0.05 to 1.31) | **not shown** |
| Currencies | 1.66 | 0.99 to 2.26 | -0.37 (-1.31 to 0.51) | supported |

- **Makers.** By our rule the effect is too large. But the rule cuts changes in profit at 30% of sales, and makers
  often pass that. We saw this afterwards: with a cut at 100% the figure is 0.77, with one at 300% it is 1.14. So the
  size is open. There are only 8 such companies with quarterly figures. Many oil companies do not report this line.
- **Users.** Higher material prices do not show as lower profit. In 2020 and 2021 demand and prices fell and rose
  together, which turns the sign. Without these two years, and with the cut at 100%, the figure is 0.45, still unproven. Companies may also raise
  their prices. Read the cost of users as what they must cope with, not as what they will lose.
- **Currencies.** The sign and rough size hold, with a wide range.
- We did not change the score after this. The result does not give a better number, only less certainty about users.
- Industries, shares and margins are those of today. Companies that left the index are missing.
- This tests prices. It says nothing about the effect of news.

## Left out, and why

| What | Why |
| --- | --- |
| Soybeans | Those who buy them, mills, sell oil and meal at new prices too. The table would show a loss of 3 to 6% of sales that they do not have |
| Cocoa, sugar, cotton | The industry tables mix them with other crops |
| Beef, wheat, rice | The world price of beef is not that of US cattle. Maize stands for all grain |
| Iron ore, coal | These are world prices. We have not checked that US steel makers and power plants pay them |
| Gas in Europe and Japan | We have no figures of what each company buys or sells at these prices |
| Gas sales of oil companies | We have no share of gas in their sales. Only EQT and Expand Energy get an effect |
| Power and gas utilities | Regulators let them pass fuel costs on |
| Ball and the aluminium price | Its [annual report](https://investors.ball.com/sec-filings/all-sec-filings/content/0001104659-26-017410/0001104659-26-017410.pdf) says that most contracts pass it on |
| Oil and fertiliser | They have their own events in `shocks/` |

## Limits

- The cost of those who use a material is not shown in their profits (see above).
- Hedges, contracts and price rises are not known. They delay or shrink the effect.
- A company with costs abroad and sales in dollars gains when the dollar rises. That is not counted.
- The figures say what prices did. They do not say that a news story did it.
