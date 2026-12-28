# Which regions and which industries

An event can hurt a company that has nothing in the country itself. The US strike on Cuba is the
example: no S&P 500 company reports sales in Cuba, but cruise lines sail around it. Two things fill
this gap: shares by region, and rules by industry. Both give a direct economic path. Neither is a
measure of market mood, and nothing here is fitted to share prices.

## Shares by region

`data/region_sales.csv` has the share of sales, capacity (cabins, rooms) or assets that a company
reports for a region. 331 companies have a row, 206 of them for a named region and not only
"outside the US". Together with `country_sales.csv`, 355 of 503 companies now have a share outside
the US. Before, it was 163.

- `python -m globalintel.region_sales build --graph GRAPH --accounts ACCOUNTS` reads the local texts
  of the annual reports. It takes a table only when its rows add up to the total and the total is the
  revenue of the company, or at least 70% of it. About 70 facts in sentences were read by hand:
  `study/regions/read.tsv`.
- `check` looks for every quote in the filing, letter for letter. Now: 0 wrong.
- `year` is the calendar year in which the fiscal year ends.
- "… without …" in a region name means that the filing lists that country or region apart.

A random sample of 100 rows was read against the filings: 99 right. An earlier sample
had 98 right. The causes of the three errors are fixed. The table was not sampled again after that.

`data/government_sales.csv` has sales to the government for 26 companies. The column `defence` (yes,
mostly, partly, no) is our judgement and not a statement of the filing.

`region_share(ticker, region)` takes a region or a country and gives a `Share`:

| `fit` | Meaning |
|---|---|
| `exact` | The filing gives this region |
| `wider` | The filing gives only a larger region. `high` is an upper limit, not an estimate |
| `inner` | The filing gives only pieces. `low` is their sum |

`tight` is false when the larger region holds the US or everything outside it. Such a limit says
little: for Cuba, Royal Caribbean has 68% in "North America with Caribbean".

## Rules by industry

`data/industry_paths.csv` says which industries a kind of event touches. Each rule has a source and
an exact quote. `paths(kind, place, actor, target, goods, route, site, words)` returns the companies
with a sign and, where the rule needs it, the share in the region.

- `evidence`: `happened` (the company says that it took place), `could` (the company names a risk),
  `study` (an official study measured it). A `could` rule is weaker.
- `size_basis` says which number can size the effect. `none` means that only the direction is known.
- `note` says what the caller must check.

`data/sub_industries.csv` has the GICS sub-industry of each company, from Wikipedia's list of S&P 500
companies (CC BY-SA 4.0).

## Limits

- Most sources are annual reports. Companies like to list risks, so a rule shows that a path exists
  and not how strong it is. No rule was tested on history.
- The lists of tourist seas and of US allies in `industry_paths.py` are ours.
- `paths` does not look at the state of an event. A denied, ended or old event must be stopped before.
  A truce opens no rule, because no source for the way back was found.
- Fewer oil barrels and more oil barrels are both `supply`. The oil rules are for a cut.
- 148 companies still have no share outside the US. Most work only in the US. Southwest Airlines
  flies to the Caribbean but gives no split.
