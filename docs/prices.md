# Daily prices and index membership, 2015-2024

One command downloads the pinned inputs, checks their SHA-256 and writes both tables (about 10 seconds):

    uv run python -m globalintel.prices build

`uv run python -m globalintel.prices check` prints coverage, gaps and suspicious rows again.
Data is in `/home/user/kgi-data/prices/` and must never enter this repo (see Licences).

## Tables

`daily.parquet`: `date, ticker, adj_close, close, volume, source`. Use `adj_close` for returns: it
includes dividends, splits and spin-offs, scaled to equal `close` on the last stored day. `close`
and `volume` are as traded. Volume is about 5% above Alpaca's. Rows outside membership are kept.

`members.parquet`: `ticker, start, end, listed_as, company`. A member on day D has
`start <= D < end`. `ticker` joins `daily.parquet`; `listed_as` is the symbol used at the time. A
rename gives two rows with one `ticker` (`FB` then `META`, both `META`). Dead companies whose symbol
was reused carry a suffix (`CB-201601` is the old Chubb). `prices.key_for(members, "FB",
"2021-05-03")` returns `META`. Both share classes of a company are listed. An `end` of 2025-01-01
means "still a member when the data stops". Starts are cut at 2015-01-01.

**Hold-out.** Nothing dated 2025-01-01 or later is stored. The build reads later rows only for their
split ratios, to undo them in `close`; the download is deleted afterwards.

## Sources and licences

| Input | Used for | Licence |
|---|---|---|
| github.com/fja05680/sp500, commit 6dbde3d | membership, renames | MIT |
| github.com/Johnbrick123/sp500-data, release snapshot-2026-12 | prices; which series belongs to which member | **None stated** |
| Alpaca market data (`alpaca_fill.parquet`, 170 rows) | JCI-201609 in 2016; cross-check | Alpaca terms, own use |

The price snapshot is a public download, but it repackages Yahoo (89% of rows), Tiingo (10%), Quandl
WIKI (1%) and a Kaggle archive. As far as known, Yahoo and Tiingo limit their data to personal use (terms not re-read). Treat the store as
private research data: do not publish it, and get a licence before commercial use.

Not used, on purpose:

- The snapshot's CRSP rows. CRSP is a paid product and the re-upload's MIT label is doubtful. This
  costs AGN-201503 (all) and JCI-201609 (2015).
- HexQuant and weib08 `Stocks-Daily-Price` on Hugging Face: open copies of a paid, gated dataset.

Not reachable: large Hugging Face files (their download host is refused) and the Kaggle API (rate
limited, HTTP 429).

## Quality (checked 2026-12-26)

Share of member-days with a price. 399 of 1,268,654 are missing (0.03%):

| 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|---|
| 99.75% | 99.99% | 99.99% | 99.99% | 99.99% | 99.99% | 99.99% | 99.995% | 99.998% | 99.99% |

Survivorship: 713 companies or share classes were members; 210 had left by the end of 2024. One of
the 713 has no price at all: the old Allergan, AGN-201503, a member until 2015-03-20 (54 days). The
other real hole is JCI-201609 in 2015 (252 days). The remaining 93 days are 1 to 5 days between a
takeover's last trade and its removal from the index.

Against Alpaca (`adjustment=all`), nearly every member in three windows (June 2016, Feb-Mar 2019,
Sept 2022), 28,070 daily returns: 7 differ by more than 0.5 points, 0.06% by more than 0.1 points. In
a random 30 ticker-periods (556 returns) the mean difference is 0.011 points and one return differs by
more than 0.5 points. Most small differences are rounding. Raw closes: 4 of 10,586 differ by more than
0.5%. The sample is kept in `alpaca_sample.parquet`. No Alpaca check covers 2015: its history starts
in 2016.

## Known defects

- The differences above 0.5 points: GE and WMB in March 2020, GE on 2019-02-25/26, HSY 2016-06-30, RL
  2016-06-29, MJN 2016-06-15, UA.C 2016-06-13, AIV 2019-02-21. Which side is right was not settled.
  Alpaca shows a false -49% for UAA on 2016-04-08; this store does not.
- Failed banks: SIVB and SBNY repeat their last price while halted in March 2023, so the loss shows on
  2023-03-28, after they left the index. Their later over-the-counter prices are noise.
- 39 member-days have no volume, or zero: treat them as days without a trade.
- SW starts on 2024-07-08 and AMCR on 2019-06-11, their first US listing. The earlier thin
  over-the-counter rows were dropped, so there is no estimation window before those dates.
- XLC starts 2018-06-19 and XLRE 2015-10-08: the funds did not exist before.
- `alpaca_fill.parquet` came from one manual call. Without it the build still works, and 2016 coverage
  is 99.86%.
