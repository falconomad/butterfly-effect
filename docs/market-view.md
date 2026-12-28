# Market view: how sensitive, and what prices did

Extra information next to the score. It is **never part of the score**, it does not show that the news
was the cause, and it is no forecast.

    uv run python -m globalintel.market_view build --data DATA             # words and ranks
    uv run python -m globalintel.market_view build --data DATA --numbers   # percents, own use only
    uv run python -m globalintel.market_view symbols                       # tickers a file needs

It reads the daily table (`DATA/../prices_live/daily.parquet`), `series.parquet`, `site/events.json` and
the files in `DATA/market_prices/`. It writes `DATA/site/market_view.json`. It asks no website for
anything, so it can run unattended. Without prices it writes states, not numbers.

## Output

    companies.TICKER.reaction = {"sensitivity": "high", "rank": 95, "as_of": "2026-12-24",
                                 "others": {"calm": 9, "long_rates": 93, "travel": 7}}
    events.ID.reaction = {"state", "from", "to", "groups": [{"name", "n", "change",
                          "against_market", "usual", "size", "direction"}], "note", "other_events"}

A missing field means: hide it. `change`, `against_market` and `usual` are there only with `--numbers`
(see Terms). A group has its own `from` if it had no price just before the news.

| `state` | Meaning | Has groups |
|---|---|---|
| `done` | the first close with 2 hours of trading after the news has passed; the result no longer changes | yes |
| `so_far` | part of that time has passed | yes |
| `too_early` | less than 30 minutes of trading since the news | no |
| `market_closed` | no trading since the news; `opens` says when it opens | no |
| `no_prices` | there was trading but we have no prices of it | no |

## Sensitivity

How strongly a company swings when the whole market (SPY) moves: the slope over the last 250 sessions,
pulled towards the mean of all companies when it is uncertain. At least 200 sessions are needed. `rank` is
0 (least) to 100 (most). Low, medium and high are thirds. Older than 90 days: left out.

The plan was written first (`study/market_view/PLAN.md`); all numbers are in `results.json`. "Stable" is the
rank correlation of the estimate with the next half-year. "Useful" is the rank correlation with who moved
more on the days of the largest factor moves, in that next half-year. Needed: 0.40 and 0.10.

| Sensitivity | Stable 2016-24 | Useful 2016-24 | Stable 2025-26 | Useful 2025-26 | Result |
|---|---|---|---|---|---|
| Market | 0.71 | 0.29 | 0.85 | 0.42 | passed |
| Calm: rises when money moves from bold to calm shares | 0.65 | 0.28 | 0.76 | 0.29 | passed |
| Travel group | 0.55 | 0.20 | 0.55 | 0.16 | passed |
| Long US interest rates | 0.50 | 0.19 | 0.55 | 0.15 | passed |
| Oil | 0.39 | 0.15 | 0.36 | 0.12 | **failed**, not stable enough |
| Defence group | 0.36 | 0.12 | 0.41 | 0.10 | **failed**, not stable enough |
| Dollar | 0.14 | 0.03 | -0.12 | -0.03 | **failed** |

- The other three are measured after the market is taken out. High `long_rates`: does better than the market
  explains when yields rise. They overlap with each other and are partly the sector: with sector means
  taken out, "useful" falls to 0.18, 0.15 and 0.13 in the test years.
- "Calm" is built from sector funds that hold many of these same companies, which flatters it.
- The last check has only three half-years. The market row repeats something seen before the plan.
- A company stays in its third for 62% of half-years. It jumps from high to low or back in 4%.
- The stocks of the test years include companies that later left the index. The last check has today's
  members only.
- Even the best number (0.42) leaves most of the differences between companies unexplained. The rank says
  who tends to swing more, not which way the market will go.

## Reaction

- **Start.** The last price in the hour before the news. If the market was closed and there was no such
  price: the last close, for the group and for the market alike. Then the time since that close is included.
- **End.** The newest price in regular hours, at most the first close with 2 hours of trading after the
  news. The rule is fixed, so nobody can pick a nicer end.
- **Against the market** is the group's change minus that of SPY. Companies in a group count equally. A group
  needs half of its members.
- **Usual** is the size that 8 of 10 days stay below, from the 250 sessions before the news. For more than
  one session it grows with the square root. A part of a day is compared with a full day.
- **Size.** `usual`: nothing beyond a usual day. `small`: beyond it. `clear`: beyond 97.5% of days. Both the
  plain difference and the difference after the group's own sensitivity must pass. Otherwise chip makers
  look hit by every piece of news on a bad day.
- Checked on 249 ordinary sessions: 4.1% of group results were "clear" (planned: 1.5% to 5%). With 16
  groups, **37% of all days have at least one clear group**. So one clear group proves little.
- Events in the same period share the same result. `other_events` counts them.
- `first_public` is the first report that we found. The market may have known earlier.
- With daily prices only, news during a session includes the hours before it. The note says so.
- Trading days follow NYSE rules. Closures at short notice (such as 2025-01-09) are not known in advance.
  An event in such a gap gets `no_prices`.

Earlier look at 26 days with a sudden jump in war news since 2021: the news did not tell the direction or
the size of market moves. So this page reports what was measured and expects nothing.

## Price files from any source

Put files in `DATA/market_prices/`, in the form that `prices_daily` reads:

    {"bars": {"SPY": [{"t": "2026-12-28T14:30:00Z", "c": 1.0, "v": 1}]}, "next_page_token": null}

`t` is the **start** of a bar and `c` its last price. Bars of 1 minute to 1 hour, best 15 minutes, with one
adjustment for the whole file. It should reach back to the last close before the news. Daily bars are
ignored here: they go to `prices_daily ingest`. The two sources are never mixed in one change.
Keep this folder private, like the daily table.

## Terms, read on 2026-12-28

This is a reading of public pages, not legal advice. Texts were read through a page reader, partly as
stored copies.

| Source, free | Private use | Percent changes on a public page |
|---|---|---|
| [Alpaca](https://files.alpaca.markets/disclosures/library/Alpaca+-+Market+Data+-+Master+Services+Agreement.pdf) | Allowed: "solely for your personal, non-commercial purposes" (6b) | **Not established, treat as no.** No redistribution, also "derived, delayed or reformatted". Own work that cannot be used to work out or replace the data is free to use (6c); a fund's percent change can give the price back |
| [Twelve Data](https://support.twelvedata.com/en/articles/18932660-how-you-can-use-the-data), Basic | Allowed | **No.** Showing even signals or scores to outsiders needs a paid business plan |
| [Tiingo](https://app.tiingo.com/tos/) | Allowed: "for internal consumption only" | **Not established.** Redistribution needs permission. Derived products have their own conditions |
| [MarketData.app](https://www.marketdata.app/terms) | Allowed, non-professional | **Not established.** No limit of its own on derived data, but exchange rules may apply |
| [Alpha Vantage](https://alphavantage.co/terms_of_service) | Allowed, non-commercial | **Not established**: no clause. Giving others access counts as commercial |
| [IEX](https://www.iexexchange.io/resources/trading/fee-schedule), direct | Free download, one day late | Delayed IEX data may be passed on and is free of IEX fees. The [separate terms](https://www.iexexchange.io/products/market-data-connectivity) of the download were not read. **The best lead**, but the files are very large and IEX is only a small part of trading |

- Alpaca support says it plainly: ["you cannot redistribute Alpaca API data"](https://alpaca.markets/support/redistribute-alpaca-api).
  Free accounts get data of all exchanges [if it is at least 15 minutes old](https://docs.alpaca.markets/us/docs/market-data-faq).
- Alpaca's clause 9(i) also limits passing its data to an AI tool that may keep it or train on it. Whether
  its own connector in a Claude session is fine is not established. A plain script with a key avoids it.
- So the default output has no percents. Ranks and words such as "clear, down" cannot be turned back into
  prices. By our reading they are own work under Alpaca's 6(c), but no one at Alpaca has confirmed it.
- `reactions.json` has percent moves from the same prices. The same question applies to it.

**What is reachable.** From this container no price website is on the allowed list: Stooq, Yahoo, Nasdaq,
Cboe, Alpaca's data address, Alpha Vantage, Tiingo, Twelve Data, Finnhub, MarketData.app and others were
refused. Only the Alpaca connector of a Claude session gives prices, and a plain job has no connector. A
GitHub runner normally has open internet, but this was **not tested**. It would need a free key as a
repository secret, and must not store prices in this public repo or in public logs or artifacts.

**To run without anyone:** a private machine or a private repo, a small script with a free key that saves
bars to `DATA/market_prices/`, then `build`. That script is not written: it needs an account decision.
