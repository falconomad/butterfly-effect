# Impact numbers: what an event costs each S&P 500 company

The engine turns an event into dollars per company with government statistics and company filings. It does not forecast prices. All figures are gross: before companies raise prices, change suppliers, or get refunds.

## Commands

```
python -m globalintel.impact tables                # once: builds the tables from the raw files
python -m globalintel.impact buyers                # once: who buys what at the end (channel demand)
python -m globalintel.debt                         # debt per company (channel interest_rate)
python -m globalintel.impact run --out results     # one CSV per file in shocks/
```

## Data

| Source | Used for |
| --- | --- |
| BEA input-output tables 2017, about 400 industries, before redefinitions, producers' prices | What each industry buys, and how much of it is imported |
| CEPII BACI 2024 (Etalab Open Licence 2.0: name BACI and CEPII) | US trade by product and country |
| Census concordance 2022 | Product codes to industries |
| SEC XBRL frames (data.sec.gov) | Debt, and the part due within a year |
| Company accounts and China sales shares from SEC filings | Dollars per company |

Product codes that span several industries are split so that industry totals move towards the BEA import table. BACI holds oil products only as `271000`.

## Input files

| File | Content |
| --- | --- |
| `accounts.csv` | Yearly accounts from SEC filings, built by `globalintel.accounts` (kept outside the repository) |
| `data/accounts_added.csv` | Revenue read by hand where the filings data has none |
| `data/mapping.csv` | Industries of each company: `ticker, bea_code, weight, role`. Weights are scaled to 1 |
| `data/us_sales.csv` | `us_share`, or `us_low` and `us_high` when only roughly known. `basis` says whether it is a filing, an older filing or our estimate |
| `data/import_shares.csv` | Imported share of goods in the words of the company or the press. Only rows with `used` = yes count; the `use_` columns are our reading of it |
| `data/country_sales.csv` | Newer sales shares by country, over the filing data |
| `shocks/*.json` | The events. Format: `docs/shocks.md` |

| `data/links.csv` | Optional. Rows of kind `made_in` or `contract_manufacturer` to a country say where a product is made. Low confidence is ignored |
| `DATA/debt.csv` | `ticker, total_debt, debt_due_1y, cash, interest_expense, as_of, bank, tags`. Empty means not reported |

Channels: `import_duty`, `input_price`, `export_limit`, `foreign_sales_limit`, and the five below. Countries are ISO2 codes. `input_price` also accepts `users` (who pays), `makers_share` (part of the makers' sales that is this product) `makers_share_of` (the same for one ticker), `not_makers` and `passes_on` (tickers whose contracts hand the change to customers). Sales limits accept `servicing`, `not_makers` and `stated_share` (ticker: share of its sales that is covered; all other companies get nothing).

## Method

1. The duty rate of a commodity is the added duty divided by all US imports of it, from every country. Channels of one event add up.
2. Direct cost of an industry: its imported inputs per dollar of output, times those rates.
3. Suppliers' cost: the same cost passed down the US supply chain (Leontief price model).

| Role | Direct cost |
| --- | --- |
| producer, service | Industry rate times US revenue |
| importer (designs here, makes abroad) | Rate of its good times customs value |
| reseller | Rate times the imported share of the goods it sells, times customs value. A stated import share replaces the average |
| pass_through (drug distributors, freight agents) | None: suppliers or customers carry it |

- All companies together cannot import more of a good than the US does. Above that, each is scaled down.
- A maker of a protected good pays nothing for imports of that same good. Its possible gain is noted, not counted, except for steel and aluminium.
- Steel and aluminium: US-made metal gets dearer by 0.1 point per point of average duty (0 to 0.3). Its makers gain that, its US buyers pay it. The central figure follows the US International Trade Commission: [+2.4% for steel under the 25% duty of 2018, +1.6% for aluminium under 10%](https://usitc.gov/press_room/news_release/2023/er0315_63679.htm). The 0.3 is our assumption.
- Fuel: 12 airlines, cruise lines, railways and carriers use the fuel bill from their own annual report (`data/fuel_costs.csv`) in place of the 2017 industry average. Hedges are not counted.
- Solar panels and LEDs are kept apart from chips.
- A world price change hits the whole business, not only the US part. Resellers sell at the new price, so they show no direct effect.

## Five more channels

All results of these channels are inference. The assumed numbers are constants at the top of `impact.py`.

| Channel | What it says | Needs |
| --- | --- | --- |
| `freight` | Dearer sea freight, as a share of the value of goods (`rate`). Worked out like a duty, but no duty is paid. `sea_share` gives the part that comes by sea, by product code. Without a list, goods that mostly fly are left out | |
| `supply_loss` | Imports of a good are missing for some months | `share`, `months`, `users` |
| `interest_rate` | Rates change by `change` (0.01 is one percentage point) | `DATA/debt.csv` |
| `currency` | The dollar rises by `change` against the money of `countries`, or `*` for all | |
| `demand` | One `buyer` changes its orders by `change`: `consumer`, `investment`, `exports`, `defence`, `federal_civil`, `state_local` | `buyers.npz` |

**Supply loss.** Sales at risk = share of the good that is missing x (months minus stocks) / 12 x how much the user needs it.

- The missing share is the country's share of imports, times the imported part of what an industry uses. `import_share` replaces the trade figure when the last stop is not the maker.
- `users` are industries that cannot sell without the good. `soft_users` can mostly do without it. All others count as zero, because the BEA tables spread small purchases in odd ways: they show chips bought by drink makers.
- Makers of the good do not stop. Their gain from scarcity is not counted.
- Customers of a supplier that is short lose sales too, for one step only.
- `made_there` in the file, or a row in `data/links.csv`, says how much of a company's product is made there. This replaces the trade share.
- `world_share` is used for products put together abroad. `reliance` is used for small goods that the tables do not show, such as magnets.

**Interest.** Extra interest = change x (debt due within a year + a small floating part of the rest). Banks and lenders get no figure: we do not estimate what they earn on loans. Interest earned on cash and short-term investments is taken off: 75% of it follows the key rate (50 to 100%), which is our judgement. A company with more cash than debt due gains from a rise. Lending arms such as those of car makers pass part of it on.

**Currency.** Sales abroad x the part priced in local money x the change in value (`docs/swings.md`). Known shares of a country or a region are used. If there are none, the company's industry is spread like US exports, from zero to twice that. These sales are worth less, not lost, so they are not in sales at risk. A stronger dollar lowers sales. Profit changes with the usual margin.

**Demand.** The order goes first to the industries that make the goods, then through the BEA tables to their suppliers. `stated_share` replaces this for a company that reports its share of sales to the buyer. Imported goods are left out. A rise in sales is in the columns `sales_change_*`, not in sales at risk.

| Unknown | Low | Central | High |
| --- | --- | --- | --- |
| Months that stocks last | 3 | 1.5 | 0.5 |
| Output lost per unit of an essential input that is missing | 50% | 100% | 100% |
| The same for an input that can be replaced | 0% | 10% | 30% |
| Part of a supplier's lost output that its customers lose | 0% | 50% | 100% |
| Product share made in a country, when a link gives none | 50% | 75% | 100% |
| Part of the year that debt due soon pays the new rate | 50% | 100% | 100% |
| Later debt that floats | 0% | 5% | 15% |
| Debt due within a year, when not reported | 0% | 7% | 14% |
| Sales abroad priced in local money | 50% | 80% | 100% |
| The same for oil, metals, chips, storage, chip tools, aircraft | 0% | 10% | 30% |
| The same for software, data, computers, network gear | 20% | 50% | 80% |
| Profit change per dollar of sales, against the usual margin | 0.5 | 1 | 2 |

Support for the choices is in `data/mechanisms.csv`. Most are our judgement, not measured values. None of the five channels has been compared with reported company figures.

## Low, central, high

These are stated assumptions, not measured error margins.

| Unknown | Low | Central | High |
| --- | --- | --- | --- |
| Suppliers pass on their cost | 0% | 50% | 100% |
| US share of the business, when not known at all | 50% | 75% | 100% |
| US factories of a producer | as its US sales | as its US sales | halfway to 100% |
| Customs value over cost of sales | 50% | 75% | 100% |
| Sales in the country, when not disclosed, against the industry average | 0 | 1 | 2 times |

## Output

One row per ticker. Profit effects (gain minus cost) and sales at risk are separate and must not be added: lost sales are not lost profit. A negative profit effect is a loss. Each comes in dollars and in percent of revenue. Profit effects also come in percent of operating income, left empty for companies with an operating loss, a margin under 2% or no figure. `evidence` is `company filing`, `industry estimate`, both, or `no link found`. `no link found` does not mean that the company is safe. `note` names missing data.

## Compared with what companies reported

`python -m globalintel.impact_check RESULTS` compares the August 2025 event with the tariff costs that companies stated for a full year (`data/reported_costs.csv`), before their own counter-measures where they said so.

| 30 companies | |
| --- | --- |
| Median of our figure over theirs | 1.00 |
| Between half and double | 23 |
| Between a third and three times | 27 |
| Reported figure inside our range | 20 |
| Rank correlation in dollars | 0.71 (company size alone: 0.67) |
| Rank correlation in percent of revenue | 0.69 |

- Many reported figures cover part of a year, or do not say whether they are before counter-measures.
- Method and inputs were corrected after a separate review, before the final comparison but after a first look at it. So this is not a blind test.
- The April 2025 plan compares badly: our median is 0.34 of the reported figure. Companies then counted duties on China of up to 145%, which that event file does not contain.
- The model's duty for August 2025 is $456bn a year on 2024 trade. Actual collections were about $30bn a month in September 2025, including older duties. Buyers switched, claimed exemptions or bought less. Real costs are therefore lower than these gross figures.

## Checks

- Duty over all users equals the duty on imports: exact by construction on 2024 trade. A 10% duty on all goods from China gives $45.5bn on $455bn of imports. On the 2017 volumes of the BEA table it is $31.6bn, because imports grew.
- Input shares match BEA's published direct requirements table to 0.0001 on average. The largest single difference is 0.17, for a few industries that BEA treats differently.
- BEA's total requirements table could not be downloaded, so the supply-chain step was not compared with it. An accounting identity was checked instead: value added plus imports, traced through the chain, equals 1.000 for every industry.
- Import values by industry, 2017 against 2024: correlation 0.96 of logs.
- A small case is worked out by hand in `tests/test_impact.py`.

## Known limits

- Alphabet, Fox and News Corp are listed twice, once per share class, each with the full accounts. Sums over all stocks count them twice.
- Industry averages give pure defence firms too little and civil firms too much of a rise in defence orders, unless the file states a share.
- A supply loss does not count higher prices, lost growth of cloud companies, or lost sales in the country.

- Input shares are from 2017, and an industry average hides large differences between companies.
- BEA assumes that all users of a good import the same share of it.
- Duties on imported machinery and buildings (investment, not running cost) are left out.
- US producers who gain from less foreign competition get no gain in `import_duty`, except steel and aluminium.
- Costs of factories abroad, retaliation unless added as a shock, and currency moves are left out.
- A company's China sales share is the newest figure in filings of about three years up to 2024, and only for China. `note` gives the filing year.
- Factories: duty on a producer follows its US sales, because we have no figure for US production. Exporters such as Caterpillar are understated.
- The same product can count twice, at its importer and at the shop. Do not read the sum as a national cost.
- An oil price shock should list crude (`211000`) and fuels (`324110`) together. With crude alone, refiners and integrated oil companies show a cost without the higher price of their products.
- Some detailed codes are uncertain, such as recorded media, diagnostics and semiconductor machinery.
