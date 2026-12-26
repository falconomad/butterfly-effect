# Results: China exposure and US trade and technology controls, 2016 to 2024

Run on 26 December 2026 after the freeze commit `29975f8`. All runs are listed. Slopes are percent of
abnormal return per 10 percentage points of China share of sales. Negative means that companies with
more China sales did worse.

## Answer

**Not shown.** Companies with more China sales did somewhat worse in the two days after broad
tightening, but not clearly enough for the rule set beforehand. The hint of a later drift does not
survive a fairer check. Nothing here supports a trading rule for kaibo.

## Primary set: 38 episodes of broad tightening

| Question | Model | Mean slope | p | Rule |
| --- | --- | --- | --- | --- |
| Reaction, sessions 0 to 1 | SPY | -0.13 | 0.051 | below 0.05: narrowly missed |
| Reaction, sessions 0 to 1 | SPY and XLK | -0.06 | 0.117 | below 0.10: missed |
| After, sessions 2 to 20 | SPY | -0.31 | 0.045 | below 0.05: met |
| After, sessions 2 to 20 | SPY and XLK | -0.20 | 0.059 | below 0.10: met |

- Half of the 38 episodes had a negative reaction slope. The median is -0.02, so a few large episodes
  carry the mean: 15 May 2020 (Huawei chip rule), 7 August 2020 (TikTok and WeChat orders) and
  7 October 2022 (advanced chip controls).
- With 38 episodes the test finds an effect of about 0.19 four times in five. A real effect near 0.13
  is easily missed, so this is not proof that there is none.
- Shuffled exposures gave a mean slope of 0.00, as they should.

## Why the "after" result is not accepted

It meets the frozen rule, and the rule was too lenient. The windows are 19 sessions long and many
episodes are closer together than that, so they share the same returns. The random quiet days in the
comparison are spread out and do not. These checks were made after seeing the result:

| Check | SPY | SPY and XLK |
| --- | --- | --- |
| Whole calendar shifted in time, which keeps the overlap | p = 0.11 | p = 0.12 |
| Only the 21 episodes that start more than 20 sessions after the one before | -0.14 | +0.01 |
| 2018 to 2021 | about -0.63 | about -0.30 |
| 2022 to 2024 | +0.39 | +0.01 |

The same shift test gives p = 0.044 and 0.16 for the reaction. That does not change its reading.

## Description only

| Set | Episodes | Reaction, SPY | After, SPY |
| --- | --- | --- | --- |
| All tightening | 58 | -0.10 (p 0.060) | -0.27 (p 0.029) |
| Broad easing | 5 | +0.05 | -0.23 |

The "after" figure for all tightening has the same overlap problem.

## Checks

- The second implementation gives the same slope for every episode to within 0.01, the same p-values
  to within 0.02 and the same reading.
- Nothing from 2025 onwards was used.

## Limits

- Only 43 to 73 companies a year state a China sales share. Large ones with China sales are missing
  because their figure could not be read safely (`docs/exposures.md`).
- China sales are one kind of exposure. Companies that import from China are not measured at all.
- A two-day window cannot separate the action from other news on those days.
- Some evening release times are approximate. The event labels come from AI readers.
- Prices come from a repackaged free source. See `docs/prices.md` for the checks against Alpaca.

## Runs

| Command | Output |
| --- | --- |
| `globalintel.study run`, once | `results.json` |
| `study/replicate.py`, once | `results_second.json` |
| `study/followup.py`, once, after seeing the result | `followup.json` |
