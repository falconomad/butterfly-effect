# Plan: can we give a buy or sell signal for each S&P 500 company?

Written on 1 January 2027, before any result was seen. Changes after the first run are listed at the end.

## Question

On the last session of each month we give every member of the S&P 500 one label. Does a company with the
label "buy" do better in the next month than the average member, and one with "sell" worse, in years the
rules were not made from, after trading costs?

A signal is about a company **against the average member**. It does not say whether the market will rise.

## Data, all free

- Prices: the public snapshot of `docs/prices.md` without its CRSP rows, members as they were on each day,
  companies that later left or failed included. 2010 to 30 November 2026.
- Accounts: SEC company facts. A figure counts from the day after it was filed, never earlier, and with the
  value of that filing. Days of results: form 8-K, item 2.02.
- Our own world events: effects of raw material prices and currencies as in the score, with the prices known
  on that day. Duties and news can not be replayed: nobody stored what we would have said then.

A label is made with the close of the last session of the month. We "trade" at the close one session later
and look 21 sessions ahead. A company that disappears keeps its last price.

## Signs, fixed from the literature before the test

Each is a rank among the members of that day, from -1 to 1. Missing is 0.

| Group | Signs (+ means more is better) |
|---|---|
| Value | profit to price (+), cash flow to price (+) |
| Quality | gross profit to assets (+), operating profit to assets (+), profit without cash behind it (-) |
| Momentum | return of months 12 to 2 (+), the same of its sector (+) |
| Results | surprise in quarterly profit (+), price reaction to the last results (+) |
| Spending | growth of assets (-), growth of the number of shares (-) |
| Calm | swings of the last 60 sessions (-) |
| Short reversal | return of the last month (-) |

## Three ways to combine them

- **A, plain:** the mean of the seven groups. Nothing is fitted.
- **B, line:** ridge regression on all signs.
- **C, trees:** gradient boosted trees on all signs (scikit-learn, the same method as LightGBM).

B and C learn from all months whose outcome was known before the year starts, and are learned again each
year. First test year 2015. Settings are fixed: ridge strength 1000; 200 trees of depth 3, learning rate
0.03, at least 200 rows in a leaf. What they learn is the rank of the next month's return.

"Buy" is the best fifth, "sell" the worst fifth, "hold" the rest.

## Measures

- Rank correlation of signal and next return, per month. Main measure.
- Share of "buy" that beat the average member, and of "sell" that did worse, next to the share of all.
- Mean return of "buy" less "sell", after 0.1% for each side traded.
- The same for 63 sessions, for information.
- Check that must show nothing: ranks exchanged at random within each month.

## Rules

1. **Choice years, 2015 to 2024.** A way passes if its mean rank correlation has t of at least 2.4 (three ways
   tried, Holm) and buy less sell is above 0 after costs. If several pass we take the one with the highest t,
   but A wins against B or C unless they are better by 0.5 in t.
2. **Last check, January 2025 to October 2026, opened once.** It holds only 22 months, too few to prove anything
   alone. Needed: mean rank correlation above 0 and buy less sell above 0 after costs.
3. Both met: the signals are shown as "tested", with the measured hit rate. Only the first: "not confirmed".
   None: "no proven edge". The words on the page follow this, not our wishes.
4. **World events.** The price part of our score is added as an eighth group only if its own rank correlation in
   the choice years has t of at least 2. Else it stays beside the signal and never changes it.

## Round one: nothing passed (1 January 2027)

`results.json`. A: rank correlation 0.014, t 1.1, 50.1% of "buy" beat the average member against 49.6% of all.
B: 0.001. C: -0.006. After costs all three lose. The world events part has the wrong sign (-0.025, t -2.1), so it
fails rule 4. Before the run one error was corrected: Exxon Mobil files under a new number since 2026.

## Round two, written after round one and before its own run

Reason: most of a month's differences between companies come from sectors and from how strongly a company moves
with the market. Our signs do not claim to know either, so both are noise in the measure. What changes:

- The outcome is the next return less the company's market sensitivity (252 sessions before the label, pulled
  halfway to 1) times the return of SPY, and less the mean of its sector. "Buy" now means: better than its own
  sector, market moves set aside.
- Signs are ranked inside the sector. The sector's own momentum is dropped, as it is equal for all in it.
- **D, plain:** as A. **E, learned:** mean of the ranks of B and C, taught on the new outcome.

These are tries four and five, so the needed t rises to 2.6 (Holm, five tries). All else stays, also rule 2. If
nothing passes again, we stop trying on these years: each further try would sooner or later "work" by luck. The
years 2025 and 2026 then stay closed for a later idea.
