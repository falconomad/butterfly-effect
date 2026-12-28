# Plan: which sensitivities may the market view show?

Written on 2026-12-28, before any of these tests was run. Known before writing: a company's
sensitivity to the whole market keeps its rank over half a year (0.85), and it loosely explains who
moves more on days with a big market move (0.26). Those two numbers came from an exploratory look at
the same prices, so the market test below is a repeat, not a discovery.

## Data

- Test years: the fixed store, 2015-2024 (first estimate needs 250 sessions).
- Last check: the live table, from January 2025. It is used once, after the test years.
- Stocks: all with at least 200 of the 250 sessions before a cut-off. Sector funds are left out.
  Daily returns above 60% in size are dropped as likely data errors.
- Every 125 sessions there is a cut-off. Estimates use the 250 sessions before it, the test uses the
  125 sessions after it. No test session is used twice.

## Factors

The market is SPY. Each other factor is first cleaned of the market (regression in the 250 sessions),
and so is each stock. A sensitivity is the slope of the cleaned stock on the cleaned factor.

| Name | Daily change |
|---|---|
| market | SPY return |
| oil | WTI spot, percent; days with a price of zero or less, or a change above 25%, are dropped |
| dollar | mean percent change of the dollar in EUR, JPY, GBP, CAD, CHF, MXN. The ECB fixes at 08:15 New York time, so the change from the fix of day t to the next fix belongs to session t |
| long rates | change of the 10-year US yield, in points |
| fear | consumer staples, utilities and health care funds minus technology and consumer discretionary funds |
| defence | mean of LMT, NOC, GD, RTX, LHX, HII |
| travel | mean of CCL, RCL, NCLH, DAL, UAL, LUV, BKNG, EXPE, MAR, HLT |

A stock in the defence or travel group is left out of its own group mean.

## Pass rules, all needed

1. **Stable.** Rank correlation over stocks between the estimate and the slope in the next 125
   sessions: mean at least 0.40, and at least 0.20 in 80% of the periods.
2. **Useful.** In the next 125 sessions, take the fifth of days with the largest cleaned factor move.
   On each, the rank correlation over stocks between (estimate x sign of the move) and the cleaned
   stock return. Mean over periods at least 0.10, above zero in 80% of the periods, and mean divided
   by its standard error over periods at least 3. For the market the stock return is not cleaned.
3. **Holds in 2025-2026.** Both means again at least 0.40 and 0.10.

Reported but not a rule: rule 2 with sector means taken out of the return (today's sectors only). It
shows if a sensitivity says more than the sector name does.

All seven are reported, passed or failed. A factor that fails is not shown and not tuned until it passes.
Rule 2 uses the factor's move of the same day. It is about who moves, and is no forecast of the move.

## How to estimate the market sensitivity

Candidates: plain slope over 120 and over 250 sessions; 250 sessions pulled towards the mean of all
stocks by each stock's own error (Vasicek); the same pulled towards the sector mean; 250 sessions with
half weight after 60 sessions. The measure is the mean squared error against the plain slope of the
next 125 sessions, test years only. The 250-session Vasicek estimate is the default. Another is
taken only if its error is at least 2% lower.

## Labels

Low, medium, high are thirds of the rank among all measured companies. Check: how often is a company
one half-year later in the same third, and how often in the opposite one? If more than 5% move from
high to low or back, the labels need a wider middle.

## Reaction of groups

Size words, fixed before looking: with the 250 sessions before the news, "nothing beyond a usual day"
is up to the size that 80% of days stay below, "clear" is above the size of 97.5% of days, "small" is
between. Check on all days of the live table: the share of "clear" should be 1.5% to 5%.
