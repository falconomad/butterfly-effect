# Check of the country-pair measure: plan

Written 26 December 2026, before any monthly value was computed. Changes are listed at the end.

## Question

Does the measure in `geopolitics.py` move in the months when a relation is known to have turned, and
does it do so better than simply counting articles?

## Measure

GDELT 1.0 daily event files. A story is one source address naming one country pair on one day.

- `balance`: share of a pair's events that are cooperative minus the share that are conflict, averaged
  over stories, from -1 to 1. The same figure for all country pairs together is subtracted.
- `load`: stories with material conflict (GDELT class 4) per 10,000 cross-country stories.
- Each month is compared with the 24 months before it (at least 12): (value - median) / (1.4826 x MAD),
  with a floor under the spread. `strain` is the mean of the z of load and the z of minus balance.
- A month is flagged worse if strain is 2 or more, better if -2 or less.

Only earlier months are used, so a flag in the past could have been raised at that time.

## Turning points, chosen before looking

In `turning_points.csv`. A hit is a flag in the right direction in the named month or the next one.
Everything else is a miss. Months without GDELT files (14 June to 1 July 2025) stay in the list.

## Comparison

- Baseline: robust z of the raw article count of the pair, same window, same threshold of 2. It has no
  direction, so it gets credit for any rise, for worse and for better.
- Fair comparison: hits depend on how often a method raises flags. So we also report how often each
  method flags an ordinary pair and two-month window, and hits at an equal number of flags.

## Changes

- 26 December 2026, before the first calculation: load is compared as its logarithm, because it can
  rise tenfold and would otherwise drown the balance. The floor under the spread is the larger of a
  fixed value (0.05 for balance, 0.2 for log load) and the sampling error of the month
  (1/sqrt(stories), 1/sqrt(conflict stories + 1)), so that pairs with few stories do not flag by chance.
  The article count of the baseline is compared as its logarithm too, with a floor of 0.2.
- After the first result: the share of all stories (`attention`) was added to the output, and a second
  look combines it with strain. It was thought of after seeing the hits, so it proves nothing.
- After reading the stories behind the current statuses: `confidence` and `readings` were added, and a
  status is withheld when strain has already turned back by 1 or more. The flags tested here are unchanged.
- The plan and the list were saved before the first calculation but not committed to git then.
