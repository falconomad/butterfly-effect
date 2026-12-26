# Test plan: China exposure and US trade and technology controls

Written 26 December 2026, before any return around a labelled event was computed. Changes after the
freeze commit are listed at the end with a reason, and every run is reported.

## Questions

1. **Reaction (primary).** When the US government first makes public a broad action that tightens
   trade or technology rules on China, do S&P 500 companies with a larger China share of sales fall
   more than others?
2. **After (secondary).** Is any of that difference still to come once kaibo could have traded?

## Events

- Candidates: `study/candidates.csv`, picked by the rule in `candidates.py` from the Federal
  Register, published 2016-01-01 to 2024-12-31. Tariff exclusions (title contains "xclusion") are
  dropped by rule: they are many, small and procedural.
- Two readers label each remaining document separately, from its text and public reports, without
  looking at stock prices or market commentary. Differences are settled by a third reading, also
  without prices. The labels are `study/events.csv`.
  - `direction`: tighten, ease, or neither (procedural, extension of status quo, not about China).
  - `breadth`: broad if it covers a class of goods, technology or investors, or restricts one of the
    largest Chinese technology companies by name (Huawei, SMIC, ZTE, Hikvision, YMTC, DJI,
    ByteDance, Tencent). Otherwise narrow.
  - `first_public`: when the specific measure was first made public by the US government, including
    a press release, speech or post, with a source. Without an earlier dated source it is the time
    the document went on public inspection, which the source gives to the minute.
- Day 0 is the first session in which the news could trade: news after 16:00 New York time counts
  for the next session.
- Events within 3 sessions of the start of an episode join it. An episode with both directions is
  left out.

## Companies and exposure

S&P 500 members at the close before day 0 with a China share of sales in the newest 10-K accepted
before that close, no more than 460 days old. Companies that give no figure are left out. They are
never counted as zero. That leaves 43 companies in 2016 and about 73 in 2024, so the result speaks
only about companies that report China sales.

## Measure

- Abnormal return: actual minus predicted from SPY, estimated on sessions -250 to -21 (at least 120).
- For each episode: the slope of the summed abnormal return on China share, in percent per 10
  percentage points of share. At least 30 companies.
- Reaction window: sessions 0 to 1. After window: sessions 2 to 20. Kaibo decides on a close and
  trades near the next one, so it could own a position from the close of session 1.
- Second model with SPY and XLK, to remove a general technology move.

## Decision rule

The primary set is **tighten, broad**. The p-value is the share of 10,000 random draws of quiet days
(same number per calendar year, more than 5 sessions from any tightening or easing event) whose
mean slope is at or below the observed one.

| Result | Reading |
| --- | --- |
| SPY model p < 0.05, and SPY+XLK model negative with p < 0.10 | Exposure explains the reaction |
| SPY model p < 0.05 only | A technology effect. China share adds nothing shown |
| Otherwise | Not shown |

Question 2 uses the same rule on the after window. It is reported whatever question 1 gives.
Everything else (all tightening, easing, single episodes) is description, not evidence.

## What the test can see

Measured on all 2,263 sessions, without the event list. Smallest mean slope found 80% of the time at
a one-sided 5% level, in percent per 10 points of China share:

| Episodes | Reaction, SPY | Reaction, SPY+XLK | After, SPY | After, SPY+XLK |
| --- | --- | --- | --- | --- |
| 15 | 0.30 | 0.22 | 0.93 | 0.62 |
| 25 | 0.24 | 0.17 | 0.72 | 0.48 |
| 40 | 0.19 | 0.13 | 0.57 | 0.38 |

A published study found about 0.45 over three days for the largest single event, 22 March 2018. So
the reaction test is worth running, and the after test can only find a large effect. A missing effect
in question 2 will not prove that there is none.

Fewer than 15 primary episodes: report "too few events" and make no claim.

## Checks

- Shuffled exposures, 500 times: the mean slope must be near zero.
- A second implementation, written from this file alone, must give the same per-episode slopes to
  within 0.02 and the same reading.
- Data from 2025-01-01 is not used in this study. It is kept for one final look.

## Freeze, 26 December 2026

Fixed before any return around a labelled event was computed:

- Companies that changed ticker were lost in the first version (39 instead of 43 in 2016). The
  second implementation found this. The normal-day table above was made before the fix.
- The candidate rule missed measures whose titles do not name China. It was widened, which added five
  documents. They have one reading, not two.
- The two readers agreed on direction for 145 of 153 documents (kappa 0.91), on breadth for 145 and
  on the first public day for 144. Both are AI readers of the same kind, so they can share mistakes,
  and they may know from training how some events ended. How each difference was settled is in the
  `settled` column of `events.csv`.
- 38 episodes in the primary set. 40 random quiet days gave the same slopes in both implementations,
  to within 0.012.
