# Which events tend to follow which: results

Run on 26 December 2026. Plan: `PLAN.md`. Repeat: `python study/chains/run.py --data DIR`.

**No link was kept.** None passed the learning step, so there was nothing to check on 2025 and 2026.

| Family | Tests | p of 0.05 or less | p of 0.001 or less | Passed q of 0.05 |
| --- | --- | --- | --- | --- |
| Pair to pair | 1,970 | 27 | 0 | 0 |
| Pair or country to fuel price or ships | 2,525 | 28 | 0 | 0 |
| Pair or country to monthly commodity price | 3,427 | 12 | 0 | 0 |

About 1 in 100 tests has a p-value of 0.05 or less. Chance alone would give up to 5 in 100. The smallest
p-value of all 7,922 is 0.0024. The top of the list (`strongest.csv`) also makes little sense: news
about Brazil before more tankers in Suez. These are what chance looks like. Do not show them as links.

Placebo: 20 runs with the starts moved around the calendar also gave no link.

## The general pattern

After conflict news about one pair jumps, do other pairs jump more often in the next 28 days?

| | Period | Cases | Followed | Expected | Lift | t |
| --- | --- | --- | --- | --- | --- | --- |
| Pairs that share a country | 2021 to 2024 | 14,393 | 2,392 | 2,356 | 1.02 | 0.7 |
| Pairs that share none | 2021 to 2024 | 40,737 | 6,418 | 6,449 | 1.00 | -0.6 |
| Pairs that share a country | 2025 to 2026 | 7,429 | 1,328 | 1,337 | 0.99 | -0.2 |
| Pairs that share none | 2025 to 2026 | 20,240 | 3,292 | 3,285 | 1.00 | 0.2 |

No. This question has many cases, so a general effect of more than a few percent should have shown.

## What this does and does not say

- It does not say that events have no chains. It says that this news count cannot show them.
- Single links have few cases. A pair has about 7 starts in four years. With 10 starts and a base rate of
  12 to 16 percent, about 8 had to be followed to pass. A real but weaker link would be missed.
- Reactions within the same three days are left out on purpose. News of one event names many
  countries at once, so the fastest chains look like one story here.
- Until 2023 only every third day was read. This makes jumps of small pairs harder to see.
- The 100 pairs were chosen in December 2026, partly for known turning points.
- Ship counts are 7-day means, so a move that began a few days early can count as later.
- Monthly prices are averages. The month of the event itself is not counted as a move.
- GDELT reads news by machine. It is `reported`, not what happened.

## Changes made on the way

One. With the first limit for a jump no pair had enough starts to be tested. The limit was lowered after
counting starts in 2021 to 2024, before any "followed by" was counted. The later years were used
only for the general pattern. No limit was changed after a result was seen. After the run only the output
format and the headline words of the rules were changed.
