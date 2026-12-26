# Which events tend to follow which: plan

Written 26 December 2026, before any link was counted. Changes are listed at the end.

## Data

- `gdelt_pairs.db`: conflict stories per country pair and day. 1,457 days are in the table and 1,437
  have data. From 2021 to 2023 only every third day was read. Missing: 2022-11-10, 2023-03-22 and
  14 June to 1 July 2025.
- The 100 pairs tracked in `relations.json`. That list was made in December 2026 with knowledge of what
  had happened since. This helps the pairs, not a particular link between two of them.
- `series.parquet`: daily fuel prices, daily ship counts, monthly commodity prices.

## Time

Blocks of three days from 1 January 2021. Each block has one read day until 2023 and three after.
A window is the nine blocks after a block: up to 28 days after its first day. Learning: windows that end
in 2024 or before. Check: windows that start in 2025 or later. The check is run once, after the list of
learned links is saved.

## Jump

- Load: material-conflict stories of a pair divided by all cross-country stories in the block. This takes
  out the volume of world news. Compared as a logarithm.
- Score: (value - median) / spread over the 60 blocks (180 days) before. At least 40 must have data.
  Spread is the largest of 1.4826 x MAD, 0.3, and the counting error 1/sqrt(expected stories + 1).
- From each score the middle score of all tracked pairs in that block is taken away. This removes what
  is common to all.
- Jump: score of 3 or more and at least 5 conflict stories (changed to 2 and 3, see the end).
- Start: a jump after nine blocks (27 days) without one. So windows of one pair do not overlap.

## Test A: pair to pair

For each start in X at which Y was quiet in the same block and the nine before: does Y jump in the nine
blocks after? Windows with fewer than 7 of 9 blocks are left out. At least 8 such starts in learning.

Base rate: how often Y jumps after any quiet block, times how busy that window was for all other pairs
(their share that jumps, against its mean; X and Y left out). A crisis that lifts everything therefore
raises the base rate too. The p-value is the chance of at least as many hits given these rates.

## Test B: pair or country to price or ships

Causes: the 100 pairs, and the countries (all conflict stories that name the country with another one).
Outcomes: daily fuel prices (Brent, WTI, Henry Hub, diesel, petrol, jet fuel), 13 ship counts, up and
down apart. Second family: monthly prices of commodities.

- Change: value 28 days after the block against the last value in the block. Ships: means of 7 days.
- Clear move: outside the 10th or 90th percentile of the same change in the two years before.
- Left out: starts where the 28 days before already had a clear move the same way.
- Monthly: the month after the start's month against that month, with five years before it.
- Base rate: how often it happens after any such block, in blocks where as many pairs jump (busiest
  quarter of the period against the rest). The larger of this and the plain rate is used.

## What counts

Three families: A, B daily, B monthly. In learning a link needs all of:
- q of 0.05 or less (Benjamini-Hochberg within its family),
- lift of 1.5 or more (observed share over base rate),
- p of 0.01 or less when the starts of X are shifted around the calendar (all shifts). This keeps the
  clustering of both series.

In the check it needs at least 5 starts, lift of 1.5 or more, and q of 0.10 or less among the links that
were carried over. Otherwise it is dropped and listed as not confirmed.

Placebo: the whole learning step on 20 random shifts of all causes. It shows how many links chance gives.

## A general pattern

One question on all pairs together, because single links have few cases: after a start in any pair, do
pairs that share a country with it jump more often than their base rate? Pairs that share none are the
comparison. Hits minus expected hits are summed per calendar month, and the months are the sample
(one-sided t-test, p of 0.05 or less in learning and in check). It is kept apart from the links.

## Changes

- 26 December 2026, after counting starts only in the learning period, before any "followed by" was
  counted: with a score of 3 and 5 stories no pair had 8 starts, so nothing could be tested. The limit
  for a jump is now a score of 2 and 3 stories (about three times the usual share for a small pair).
  37 of 100 pairs and 45 of 72 countries then have 8 starts. No other limit was changed.
