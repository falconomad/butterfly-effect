# Market data, alerts and price reactions

Three modules. Data goes to `DATA` (default `/home/user/kgi-data/live`), never into this repo.

    uv run python -m globalintel.markets collect --data DATA     # about 2 minutes, network
    uv run python -m globalintel.markets site --data DATA        # writes site/series.json
    uv run python -m globalintel.prices_daily ingest FILE...     # saved Alpaca answers
    uv run python -m globalintel.reactions site --data DATA      # writes site/reactions.json

## Series

`series.parquet` has `series_id, date, value, received_at`. When a source changes a value, a new row
is added and the old one stays. `received_at` of the first load is the day we loaded the history, not
the day the value was published. Values before 2010 are not stored.

| Source | Series | Delay | Terms |
| --- | --- | --- | --- |
| EIA history pages | Brent, WTI, Henry Hub gas, jet fuel, diesel, petrol | 2 to 8 days | US government work |
| ECB reference rates | Euro in dollars; the dollar in 10 currencies, worked out from two ECB rates | same day | Free with credit |
| Federal Reserve H.15 | Treasury yields: 3 months, 2, 5, 10, 30 years; 10 minus 2 | 1 to 3 days | US government work |
| World Bank Pink Sheet | 27 monthly prices: metals, food, fertiliser, coal, gas | early next month | See below |
| IMF PortWatch | Ships a day through 10 straits and canals; tankers for three | about a week | IMF data terms: free with credit |
| BLS API without key | Consumer prices, core prices, unemployment, jobs | 2 weeks | US government work |

- The Pink Sheet file states no licence. Other World Bank data is CC BY 4.0. Some of its prices come
  from third parties, so check before selling the data.
- The Pink Sheet address changes about once a year. When it does, the job reports an error or the
  series turn stale: set `PINK` in `markets.py` to the new link.
- PortWatch counts come from ship transponders. Ships that switch them off are missed, which matters
  in the Strait of Hormuz. Recent counts get revised, so the last 120 days are read again each time.
- BLS allows 25 requests a day for each address. When others have used them, the job says so and
  keeps the old values.
- Not used: FRED (terms), treasury.gov and api.eia.gov (not reachable from here; the same yields and
  prices come from the Fed and the EIA pages).

`series.json` keeps 400 days, or 10 years for monthly series. `changes` are over 1, 5 and 20
observations, or 1, 3 and 12 months. `change_unit` is `percent`, or `points` for rates. `stale` means
older than the source's usual delay: EIA 10 days, ECB 6, Fed 7, PortWatch 16, World Bank 75, BLS 85.
`calendar` has the next 120 days: Fed and ECB decisions, and BEA releases (GDP, income and spending,
trade, profits). BLS dates are missing because its schedule page is not reachable from here.

## Alerts

- **Unusual move.** The latest 5-day or 20-day change, minus the middle of all such changes in the
  last two years, divided by their robust spread (1.4826 x median absolute deviation). Flagged at 3
  or more. Monthly series use 1 and 3 months against five years, because two years are only 24
  values. `z` is cut at 10: a price that hardly ever moved has almost no spread.
- **Ships down.** The mean of the last 14 days is at least 20% below the same weekdays 52 weeks
  earlier. One year after a closure this rule goes quiet although traffic is still low. Bab el-Mandeb
  and Suez have been low since early 2024, so read the level too.
- Stale series raise no alert. Prices have fat tails, so 3 is passed more often than a normal curve
  suggests. An alert says "look here", not why.

## Prices after 2024

The study's store (`docs/prices.md`) ends on 2024-12-31 and stays closed. Later prices sit apart in
`/home/user/kgi-data/prices_live/daily.parquet` (`date, ticker, adj_close, volume, received_at`).

The free route is the Alpaca connector in a Claude session, read-only:

1. `prices_daily symbols` prints the ticker lists and the start date. The start must be the last
   stored day.
2. For each list call `get_stock_bars` with `timeframe=1Day`, `adjustment=all`, `limit=10000`. An
   answer this large is saved to a file by itself.
3. `prices_daily ingest FILE...`. Repeating a file is harmless.

100 tickers and 20 days are 2,000 bars, so one update of all 515 tickers takes 6 calls. No order,
account or position tool is ever needed. A plain scheduled job cannot do this: it has no connector.

`adjustment=all` rescales the past after every dividend and split. So new rows are first brought to
the stored scale on the last shared day. A ticker is refused if that day is missing, or if returns on
shared days differ by more than 2 points. Today's bar is left out until 16:15 New York time.

Alpaca's prices are for own use. They must not be published, and neither must a price series made
from them.

## Reactions

For each file in `shocks/` with a result in `impact/results`: the 20 companies with the largest
central estimate, in percent of revenue. If an event has no profit effect, sales at risk are used.

- **Day 0** is the first session that could trade on the news (`study.day_zero`). The shock files
  have no hour. For the two events of spring 2025 announced after the close, `AFTER_CLOSE` moves day
  0 to the next session and names the source. Others may be a day off.
- **Abnormal return**: return minus what SPY predicts, estimated on sessions -250 to -21 (at least
  120). `group_against_sector` uses the sector fund instead.
- **Group number**: equal weights, with the sign we expected. Above zero: prices moved as expected.
  `expected_losers` and `expected_gainers` are plain returns, without the sign.
- **Standard error**: from the daily series of the whole group before the event. If the stocks move
  together, that series is jumpy and the error is large. The error of the estimated line is included.
  It assumes ordinary days: in April 2025 the true error was larger.
- **All stocks**: rank correlation between estimate and abnormal return. Above zero: larger expected
  losses went with larger falls. `ordinary_spread` is the spread of the same number in windows of
  that length before the event. For 60 days there are too few windows to say.
- **Swing and volume**: against the middle or spread of the estimation days; 1 is normal.
- **Before the event**: the group's abnormal return over 20 and 5 days before. `already_moving_before`
  says yes when the 20-day number is at least 2 standard errors from zero.
- **`reading`** always uses the 5-day window, so that no window is picked after seeing the results.

**Held back.** The study keeps 2025 and later for one final test of China exposure. Events that are
only about China (MATCH Act, beef) are therefore not computed. The broad tariffs also cover China,
and their results are shown as description only. Anyone who has read them has seen something related
to the final test. Say so when that test is run.

**Limits.** Other news fell in the same days, and several events overlap (28 February to 12 March
2026). Only today's index members are measured. The company figures are recent, so for 2022 they use
later knowledge. About 1 in 20 numbers looks unusual by chance. This is what prices did, not proof of
cause.

One event by hand:

    uv run python -m globalintel.reactions event --date 2022-02-24 --up CF,MOS --down GIS,KHC,SJM
